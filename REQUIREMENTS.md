# my-coding-agent — Requirements Document

## 1. Overview

`my-coding-agent` is an AWS Lambda function that accepts a natural-language description of desired code changes and a GitHub repository URL, then autonomously generates the code, commits it to a new branch, and opens a Pull Request.

**Example input:**
```json
{
  "description": "Add a login module with username/password authentication",
  "repo_url": "https://github.com/nirajguru/my-streamlit-apps"
}
```

**Example output:**
```json
{
  "status": "success",
  "pr_url": "https://github.com/nirajguru/my-streamlit-apps/pull/42",
  "pr_number": 42,
  "branch": "ai-agent/add-login-module-20260513-143022",
  "files_changed": ["auth/login.py", "app.py", "requirements.txt"],
  "pr_title": "Add login module with username/password authentication"
}
```

---

## 2. Architecture

```
Caller (AWS SDK invoke)
        │
        ▼
┌───────────────────────────────┐
│       AWS Lambda              │
│  Runtime: Python 3.12         │
│  Memory:  1024 MB             │
│  Timeout: 300 s               │
│                               │
│  1. Validate & parse input    │
│  2. Fetch repo context        │──► GitHub REST API (PAT)
│  3. Build prompt              │
│  4. Generate code changes     │──► GitHub Models API (PAT)
│  5. Create branch + commits   │──► GitHub REST API (PAT)
│  6. Open Pull Request         │──► GitHub REST API (PAT)
│  7. Return PR metadata        │
└───────────────────────────────┘
        │
        ▼
AWS Secrets Manager
  └── GITHUB_PAT  (used for both GitHub API and GitHub Models API)
```

---

## 3. Input / Output Specification

### 3.1 Lambda Event (input)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | Yes | Natural-language description of the desired changes |
| `repo_url` | string | Yes | Full GitHub HTTPS URL, e.g. `https://github.com/owner/repo` |
| `base_branch` | string | No | Branch to open the PR against. Defaults to the repo's default branch |
| `branch_prefix` | string | No | Prefix for the generated branch name. Default: `ai-agent/` |
| `model` | string | No | GitHub Models model ID. Default: `gpt-4o` |
| `draft_pr` | boolean | No | Open PR as draft. Default: `true` |

### 3.2 Lambda Response (output — success)

| Field | Type | Description |
|---|---|---|
| `status` | `"success"` | Terminal status |
| `pr_url` | string | Full URL of the opened PR |
| `pr_number` | integer | PR number |
| `branch` | string | Branch name created |
| `files_changed` | string[] | List of file paths modified/created |
| `pr_title` | string | Title used for the PR |

### 3.3 Lambda Response (output — error)

| Field | Type | Description |
|---|---|---|
| `status` | `"error"` | Terminal status |
| `error_type` | string | One of: `INVALID_INPUT`, `REPO_ACCESS_ERROR`, `GENERATION_ERROR`, `PR_CREATION_ERROR` |
| `message` | string | Human-readable explanation |

---

## 4. Core Workflow

### Step 1 — Validate input
- Verify `description` is non-empty and under 4000 characters.
- Parse `repo_url` with a regex to extract `owner` and `repo` name.
- Reject non-GitHub HTTPS URLs.

### Step 2 — Fetch repository context
Using the GitHub REST API:
1. Fetch the default (or specified) branch's file tree recursively.
2. Identify "important" files: entry points, config files, existing modules. Use heuristics:
   - Include all files ≤ 50 KB.
   - Skip binary files, `node_modules/`, `.git/`, `__pycache__/`, build artifacts.
   - Cap total context at **400 KB** of raw file content to stay within model token limits.
3. Collect the repo's `README.md` if present (for project overview context).

### Step 3 — Build the prompt
Construct a structured prompt for the AI:
- **System prompt**: Instructs the model to act as a senior engineer, output changes as structured JSON, and respect existing code conventions.
- **User prompt**: Contains the repo file tree, selected file contents, and the change description.
- **Output format instruction**: The model must respond with a JSON object listing file operations (`create`, `modify`, `delete`) with full file content.

### Step 4 — Generate code via GitHub Copilot Enterprise API
- Call `https://api.githubcopilot.com/chat/completions` using the OpenAI-compatible SDK.
- Authenticate with the GitHub PAT (same token used for GitHub API); the account must be covered by a Copilot Enterprise licence.
- Send required headers: `Editor-Version: vscode/1.85.0`, `Copilot-Integration-Id: vscode-chat`.
- Use model `gpt-4o` by default (configurable).
- Parse the structured JSON response into a list of file operations.
- If the model response is malformed, retry once with a stricter prompt.

### Step 5 — Create branch and commits
Using the GitHub REST API:
1. Resolve the SHA of the base branch's HEAD commit.
2. Create a new branch named `{branch_prefix}{slug}-{YYYYMMDD-HHmmss}`.
3. For each file in the generated changes:
   - Use the GitHub Contents API (`PUT /repos/{owner}/{repo}/contents/{path}`) to create or update the file.
   - Commit message per file: `"ai-agent: <action> <file path>"`.
4. If any commit fails, attempt to delete the branch and return an error.

### Step 6 — Open Pull Request
1. Generate a PR title from the change description (truncated to 72 characters).
2. Generate a PR body summarising: what changed, why, files affected, and an AI-disclosure notice.
3. Create the PR via `POST /repos/{owner}/{repo}/pulls`.
4. Return PR metadata to the caller.

---

## 5. GitHub Models API Details

| Property | Value |
|---|---|
| Base URL | `https://models.inference.ai.azure.com` |
| Endpoint | `/chat/completions` (OpenAI-compatible) |
| Auth | Bearer token — GitHub PAT (requires Copilot / GitHub Models access) |
| SDK | `openai` Python package (custom `base_url`) |
| Default model | `gpt-4o` |
| Max output tokens | 16 384 |
| Retry policy | 1 retry on 5xx or malformed JSON; exponential back-off |

> **Note:** The GitHub Copilot Enterprise internal token endpoint (`/copilot_internal/v2/token`) requires OAuth app authentication and does not accept PATs. For serverless/Lambda use cases the GitHub Models API is the supported path — it uses the same underlying models and accepts PATs directly.

---

## 6. AWS Lambda Configuration

| Property | Value |
|---|---|
| Runtime | Python 3.12 |
| Memory | 1024 MB |
| Timeout | 300 seconds |
| Ephemeral storage | 512 MB (default; no local disk writes required) |
| Deployment package | Zip with dependencies (or container image if deps exceed 50 MB) |

### 6.1 Environment Variables

| Variable | Description |
|---|---|
| `GITHUB_SECRET_NAME` | AWS Secrets Manager secret name containing the GitHub PAT |
| `DEFAULT_MODEL` | GitHub Models model ID (default: `gpt-4o`) |
| `LOG_LEVEL` | Python logging level (default: `INFO`) |

### 6.2 IAM Role (least-privilege)

The Lambda execution role requires:
```json
{
  "Effect": "Allow",
  "Action": ["secretsmanager:GetSecretValue"],
  "Resource": "arn:aws:secretsmanager:<region>:<account>:secret:GITHUB_PAT*"
}
```

### 6.3 AWS Secrets Manager Secret Format

Secret name: `my-coding-agent/github-pat` (or as set in `GITHUB_SECRET_NAME`)
```json
{ "token": "ghp_xxxxxxxxxxxxxxxxxxxx" }
```

---

## 7. Project Structure

```
my-coding-agent/
├── REQUIREMENTS.md
├── requirements.txt           # Python dependencies
├── lambda_handler.py          # Lambda entry point (handler function)
├── src/
│   ├── __init__.py
│   ├── github_client.py       # Wraps GitHub REST API (repo fetch, branch, commits, PR)
│   ├── models_client.py       # Wraps GitHub Models API (OpenAI-compatible)
│   ├── code_generator.py      # Prompt construction + AI response parsing
│   ├── pr_creator.py          # Orchestrates branch creation, commits, PR open
│   └── utils.py               # URL parsing, slug generation, validation
├── template.yaml              # AWS SAM deployment template
└── tests/
    ├── test_github_client.py
    ├── test_code_generator.py
    └── test_pr_creator.py
```

---

## 8. Security Considerations

- GitHub PAT stored exclusively in AWS Secrets Manager; never in environment variables, logs, or code.
- Lambda logs must redact any token values.
- Input `description` is passed to the AI as a user prompt — sanitise for prompt injection (strip control characters; prepend a fixed system-role boundary).
- The app only writes to branches named `ai-agent/*`, reducing blast radius of an accidental broad-permission PAT.
- Recommended PAT scopes: `repo` (or fine-grained: `Contents: Read & Write`, `Pull requests: Read & Write`, `Metadata: Read`).

---

## 9. Error Handling

| Scenario | Behaviour |
|---|---|
| Malformed / non-GitHub URL | Return `INVALID_INPUT` immediately |
| Repo not found or PAT lacks access | Return `REPO_ACCESS_ERROR` |
| Repo too large (> 5 000 files) | Truncate to most-relevant files; log warning |
| AI returns malformed JSON | Retry once; if still malformed return `GENERATION_ERROR` |
| Branch name collision | Append a random suffix and retry |
| GitHub API rate limit | Return `PR_CREATION_ERROR` with `Retry-After` hint |
| Lambda timeout approaching | Abort and return partial error before timeout |

---

## 10. Python Dependencies

```
openai>=1.30.0          # GitHub Models API (OpenAI-compatible)
PyGithub>=2.3.0         # GitHub REST API wrapper
boto3>=1.34.0           # AWS SDK (included in Lambda runtime; pin for local dev)
```

---

## 11. Deployment

Deployment via AWS SAM:
```
sam build
sam deploy --guided
```

The `template.yaml` defines:
- The Lambda function resource with the above configuration.
- A reference to the Secrets Manager secret ARN.
- The IAM execution role with least-privilege policy.

---

## 12. Out of Scope (v1)

- Running tests or linters before committing.
- Multi-round agentic loops (the agent makes one generation pass).
- Support for GitLab, Bitbucket, or private GitHub Enterprise.
- Streaming progress updates to the caller.
- A web UI or API Gateway endpoint (caller must use AWS SDK).
