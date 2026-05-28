import json
import logging
import os

import boto3

from src.code_generator import CodeGenerator
from src.copilot_client import CopilotClient
from src.github_client import GitHubClient
from src.pr_creator import PRCreator
from src.utils import parse_github_url, validate_input

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

_secrets_client = boto3.client("secretsmanager")
_token_cache: dict[str, str] = {}


def _get_github_token() -> str:
    secret_name = os.environ["GITHUB_SECRET_NAME"]
    if secret_name not in _token_cache:
        response = _secrets_client.get_secret_value(SecretId=secret_name)
        secret = json.loads(response["SecretString"])
        _token_cache[secret_name] = secret["token"]
    return _token_cache[secret_name]


def handler(event: dict, context) -> dict:
    try:
        error = validate_input(event)
        if error:
            return _err("INVALID_INPUT", error)

        description: str = event["description"].strip()
        repo_url: str = event["repo_url"].strip()
        base_branch: str | None = event.get("base_branch")
        branch_prefix: str = event.get("branch_prefix", "ai-agent/")
        model: str = event.get("model", os.environ.get("DEFAULT_MODEL", "gpt-4o"))
        draft_pr: bool = bool(event.get("draft_pr", True))

        try:
            owner, repo_name = parse_github_url(repo_url)
        except ValueError as e:
            return _err("INVALID_INPUT", str(e))

        try:
            token = _get_github_token()
        except Exception as e:
            logger.error("Failed to retrieve GitHub token: %s", e)
            return _err("INTERNAL_ERROR", "Could not retrieve GitHub credentials")

        github_client = GitHubClient(token)
        copilot_client = CopilotClient(github_pat=token)
        code_generator = CodeGenerator(copilot_client)
        pr_creator = PRCreator(github_client)

        try:
            repo, resolved_branch, repo_context = github_client.fetch_repo_context(
                owner, repo_name, base_branch
            )
        except RuntimeError as e:
            logger.error("Repo fetch failed: %s", e)
            return _err("REPO_ACCESS_ERROR", str(e))

        try:
            file_changes = code_generator.generate(repo_context, description, model)
        except Exception as e:
            logger.error("Code generation failed: %s", e)
            return _err("GENERATION_ERROR", str(e))

        try:
            result = pr_creator.create_pr(
                repo=repo,
                file_changes=file_changes,
                description=description,
                base_branch=resolved_branch,
                branch_prefix=branch_prefix,
                draft=draft_pr,
            )
        except Exception as e:
            logger.error("PR creation failed: %s", e)
            return _err("PR_CREATION_ERROR", str(e))

        return {"status": "success", **result}

    except Exception:
        logger.exception("Unexpected error in handler")
        return _err("INTERNAL_ERROR", "An unexpected error occurred")


def _err(error_type: str, message: str) -> dict:
    return {"status": "error", "error_type": error_type, "message": message}
