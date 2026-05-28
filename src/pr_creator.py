import logging
import random
import string

from .code_generator import FileChange
from .github_client import GitHubClient
from .utils import generate_branch_name, truncate_pr_title

logger = logging.getLogger(__name__)

_PR_BODY_TEMPLATE = """\
## Summary

{summary}

## Files Changed

{file_list}

## Change Request

> {description}

---
*This PR was generated automatically by **my-coding-agent**. Please review all changes carefully before merging.*\
"""


class PRCreator:
    def __init__(self, github_client: GitHubClient):
        self._gh = github_client

    def create_pr(
        self,
        repo,
        file_changes: tuple[list[FileChange], str],
        description: str,
        base_branch: str,
        branch_prefix: str,
        draft: bool,
    ) -> dict:
        changes, summary = file_changes
        if not changes:
            raise RuntimeError("Code generator returned no file changes")

        branch_name = self._create_unique_branch(repo, description, branch_prefix, base_branch)
        logger.info("Created branch: %s", branch_name)

        committed_paths: list[str] = []
        try:
            for change in changes:
                commit_msg = f"ai-agent: {change.operation} {change.path}"
                if change.operation == "delete":
                    self._gh.delete_file(repo, branch_name, change.path, commit_msg)
                else:
                    self._gh.upsert_file(repo, branch_name, change.path, change.content, commit_msg)
                committed_paths.append(change.path)
                logger.info("Committed %s: %s", change.operation, change.path)
        except Exception:
            logger.error("Commit failed; cleaning up branch %s", branch_name)
            self._gh.delete_branch(repo, branch_name)
            raise

        title = truncate_pr_title(description)
        file_list = "\n".join(f"- `{p}`" for p in committed_paths)
        body = _PR_BODY_TEMPLATE.format(
            summary=summary,
            file_list=file_list,
            description=description,
        )

        pr = self._gh.open_pr(
            repo=repo,
            title=title,
            body=body,
            head=branch_name,
            base=base_branch,
            draft=draft,
        )
        logger.info("Opened PR #%d: %s", pr.number, pr.html_url)

        return {
            "pr_url": pr.html_url,
            "pr_number": pr.number,
            "branch": branch_name,
            "files_changed": committed_paths,
            "pr_title": title,
        }

    def _create_unique_branch(
        self, repo, description: str, prefix: str, base_branch: str
    ) -> str:
        base_sha = self._gh.get_branch_sha(repo, base_branch)
        branch_name = generate_branch_name(description, prefix)
        try:
            self._gh.create_branch(repo, branch_name, base_sha)
            return branch_name
        except RuntimeError:
            suffix = "".join(random.choices(string.ascii_lowercase, k=6))
            branch_name = f"{branch_name}-{suffix}"
            self._gh.create_branch(repo, branch_name, base_sha)
            return branch_name
