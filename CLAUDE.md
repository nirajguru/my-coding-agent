# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

All commands use the project virtualenv at `.venv/`.

```bash
# Install dependencies
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest

# Run all tests
.venv/bin/pytest tests/ -v

# Run a single test file
.venv/bin/pytest tests/test_code_generator.py -v

# Run a single test
.venv/bin/pytest tests/test_code_generator.py::TestParseResponse::test_create_operation -v

# Build Lambda package (requires Docker)
AWS_PROFILE=niraj-mgmt-account SAM_CLI_TELEMETRY=0 .venv/bin/sam build --use-container

# Deploy to AWS (us-east-1, stack: my-coding-agent)
AWS_PROFILE=niraj-mgmt-account SAM_CLI_TELEMETRY=0 .venv/bin/sam deploy \
  --stack-name my-coding-agent --region us-east-1 \
  --capabilities CAPABILITY_IAM --resolve-s3 --no-confirm-changeset \
  --parameter-overrides GitHubSecretName="my-coding-agent/github-pat" DefaultModel="gpt-4o"

# Invoke the deployed Lambda
AWS_PROFILE=niraj-mgmt-account aws lambda invoke \
  --function-name my-coding-agent --region us-east-1 \
  --payload '{"description":"<change>","repo_url":"https://github.com/owner/repo"}' \
  --cli-binary-format raw-in-base64-out /tmp/out.json \
  && cat /tmp/out.json | python3 -m json.tool

# Force a cold start (flushes in-memory PAT cache after rotating the secret)
AWS_PROFILE=niraj-mgmt-account aws lambda update-function-configuration \
  --function-name my-coding-agent --region us-east-1 \
  --environment "Variables={GITHUB_SECRET_NAME=my-coding-agent/github-pat,DEFAULT_MODEL=gpt-4o,LOG_LEVEL=INFO,CACHE_BUST=<n>}"
```

## Architecture

The app is a single AWS Lambda function that takes a natural-language change description and a GitHub repo URL, generates code changes via an AI model, and opens a draft PR.

**Request flow:**

```
lambda_handler.handler()
  → validate_input()                        # src/utils.py
  → GitHubClient.fetch_repo_context()       # src/github_client.py
  → CodeGenerator.generate()               # src/code_generator.py
      → CopilotClient.chat()               # src/copilot_client.py
  → PRCreator.create_pr()                  # src/pr_creator.py
      → GitHubClient.create_branch()
      → GitHubClient.upsert_file() × N
      → GitHubClient.open_pr()
```

**Key design decisions:**

- The same GitHub classic PAT (stored in AWS Secrets Manager as `{"token": "ghp_..."}`) is used for both the GitHub REST API (via PyGithub) and the GitHub Models API (via the OpenAI SDK pointed at `https://models.inference.ai.azure.com`). The PAT must have `repo` scope and GitHub Models access.

- `lambda_handler.py` caches the PAT in a module-level dict (`_token_cache`) so warm Lambda containers skip the Secrets Manager call. After rotating the PAT in Secrets Manager, force a cold start by bumping the `CACHE_BUST` environment variable.

- `GitHubClient.fetch_repo_context()` caps context at 400 KB total / 50 KB per file and priority-sorts files (README → config → entry points → rest) to stay within model token limits. Binary files and common build dirs are skipped.

- `CodeGenerator.generate()` instructs the model to return a structured JSON object with a `files` list (each entry: `operation`, `path`, `content`). If the response isn't valid JSON it retries once with a stricter prompt before raising.

- `PRCreator.create_pr()` deletes the branch if any commit fails mid-way, preventing orphaned branches.

## Infrastructure

- **Deployed stack:** `my-coding-agent` in `us-east-1`, AWS account `525352990358`, profile `niraj-mgmt-account`.
- **Secret:** `my-coding-agent/github-pat` in AWS Secrets Manager (us-east-1).
- **SAM CLI** is installed in `.venv/` (not system-wide): use `.venv/bin/sam`.
- `template.yaml` is the SAM template. The only IAM permission granted is `secretsmanager:GetSecretValue` on the secret ARN.

## Lambda input / output

```json
// Input (all fields except description and repo_url are optional)
{
  "description": "Add a login module",
  "repo_url": "https://github.com/owner/repo",
  "base_branch": "main",
  "branch_prefix": "ai-agent/",
  "model": "gpt-4o",
  "draft_pr": true
}

// Success output
{
  "status": "success",
  "pr_url": "https://github.com/owner/repo/pull/1",
  "pr_number": 1,
  "branch": "ai-agent/add-a-login-module-20260514-120000",
  "files_changed": ["auth/login.py"],
  "pr_title": "Add a login module"
}

// Error output
{
  "status": "error",
  "error_type": "INVALID_INPUT | REPO_ACCESS_ERROR | GENERATION_ERROR | PR_CREATION_ERROR | INTERNAL_ERROR",
  "message": "..."
}
```
