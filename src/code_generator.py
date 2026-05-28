import json
import logging
import re
from dataclasses import dataclass, field

from .copilot_client import CopilotClient

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are a senior software engineer implementing code changes in an existing repository.

You will receive:
1. The repository file tree
2. The content of key source files
3. A description of the requested changes

Respond with ONLY a valid JSON object — no markdown fences, no prose outside the JSON — in this exact structure:
{
  "files": [
    {
      "operation": "create" | "modify" | "delete",
      "path": "relative/path/from/repo/root.py",
      "content": "full file content as a string (omit for delete)"
    }
  ],
  "summary": "One-paragraph summary of what was changed and why"
}

Rules:
- Preserve existing code style, indentation, and conventions.
- Only change what is strictly necessary to fulfil the request.
- Provide COMPLETE file content for create/modify (not diffs or snippets).
- Do not include binary files.
- The JSON must be parseable by json.loads() with no surrounding text.\
"""

_RETRY_PROMPT = (
    "Your previous response was not valid JSON. "
    "Reply with ONLY the JSON object — no markdown, no explanations, nothing outside the braces."
)


@dataclass
class FileChange:
    operation: str  # "create" | "modify" | "delete"
    path: str
    content: str = field(default="")


class CodeGenerator:
    def __init__(self, copilot_client: CopilotClient):
        self._client = copilot_client

    def generate(
        self, repo_context: dict, description: str, model: str
    ) -> tuple[list[FileChange], str]:
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(repo_context, description)},
        ]
        raw = self._client.chat(messages, model)
        try:
            return _parse_response(raw)
        except ValueError:
            logger.warning("Initial parse failed; retrying with strict prompt")
            messages += [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": _RETRY_PROMPT},
            ]
            raw2 = self._client.chat(messages, model)
            return _parse_response(raw2)


def _build_user_prompt(repo_context: dict, description: str) -> str:
    file_tree = repo_context.get("file_tree", [])
    files = repo_context.get("files", {})

    tree_str = "\n".join(file_tree[:200])
    files_str = "".join(
        f"\n### {path}\n```\n{content}\n```\n" for path, content in files.items()
    )
    return (
        f"## Change Request\n{description}\n\n"
        f"## Repository File Tree\n```\n{tree_str}\n```\n"
        f"## File Contents\n{files_str}"
    )


def _parse_response(raw: str) -> tuple[list[FileChange], str]:
    text = raw.strip()
    # Strip markdown fences in case the model added them despite instructions
    text = re.sub(r"^```(?:json)?\s*\n?", "", text)
    text = re.sub(r"\n?```$", "", text).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"Model response is not valid JSON: {e}") from e

    if not isinstance(data.get("files"), list):
        raise ValueError("Response JSON missing 'files' list")

    changes: list[FileChange] = []
    for item in data["files"]:
        op = str(item.get("operation", "")).lower()
        path = str(item.get("path", "")).strip()
        if op not in ("create", "modify", "delete"):
            logger.warning("Unknown operation %r for %r; skipping", op, path)
            continue
        if not path:
            logger.warning("File entry missing 'path'; skipping")
            continue
        content = item.get("content", "") if op != "delete" else ""
        changes.append(FileChange(operation=op, path=path, content=content))

    summary = str(data.get("summary", "AI-generated changes"))
    return changes, summary
