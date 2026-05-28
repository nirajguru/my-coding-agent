import re
import unicodedata
from datetime import datetime, timezone


_GITHUB_URL_RE = re.compile(
    r"^https://github\.com/(?P<owner>[a-zA-Z0-9_.-]+)/(?P<repo>[a-zA-Z0-9_.-]+?)(?:\.git)?/?$"
)
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def parse_github_url(url: str) -> tuple[str, str]:
    m = _GITHUB_URL_RE.match(url.strip())
    if not m:
        raise ValueError(f"Not a valid GitHub HTTPS URL: {url!r}")
    return m.group("owner"), m.group("repo")


def generate_branch_name(description: str, prefix: str = "ai-agent/") -> str:
    slug = description.lower()
    slug = unicodedata.normalize("NFKD", slug).encode("ascii", "ignore").decode()
    slug = _SLUG_RE.sub("-", slug).strip("-")[:50]
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{prefix}{slug}-{timestamp}"


def truncate_pr_title(description: str, max_len: int = 72) -> str:
    title = description.strip()
    if len(title) <= max_len:
        return title
    return title[: max_len - 1].rstrip() + "…"


def validate_input(event: dict) -> str | None:
    if not isinstance(event.get("description"), str) or not event["description"].strip():
        return "'description' must be a non-empty string"
    if len(event["description"]) > 4000:
        return "'description' must be 4000 characters or fewer"
    if not isinstance(event.get("repo_url"), str) or not event["repo_url"].strip():
        return "'repo_url' must be a non-empty string"
    return None
