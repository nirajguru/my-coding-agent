import base64
import logging
from github import Github, GithubException

logger = logging.getLogger(__name__)

_SKIP_DIRS = frozenset({
    "node_modules", ".git", "__pycache__", ".venv", "venv",
    "dist", "build", ".next", ".mypy_cache", ".pytest_cache",
})
_SKIP_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg",
    ".woff", ".woff2", ".ttf", ".eot", ".pdf",
    ".zip", ".tar", ".gz", ".exe", ".bin", ".pyc",
})
_MAX_FILE_BYTES = 50 * 1024   # 50 KB per file
_MAX_TOTAL_BYTES = 400 * 1024  # 400 KB total context
_MAX_FILES = 5000

_PRIORITY_NAMES = {
    "readme": 0, "requirements": 1, "setup": 1,
    "pyproject": 1, "package": 1, "app": 2, "main": 2, "index": 2,
}


class GitHubClient:
    def __init__(self, token: str):
        self._gh = Github(token)

    def fetch_repo_context(
        self, owner: str, repo_name: str, base_branch: str | None = None
    ) -> tuple:
        try:
            repo = self._gh.get_repo(f"{owner}/{repo_name}")
        except GithubException as e:
            msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
            raise RuntimeError(f"Cannot access repo {owner}/{repo_name}: {msg}") from e

        resolved_branch = base_branch or repo.default_branch

        try:
            tree = repo.get_git_tree(resolved_branch, recursive=True)
        except GithubException as e:
            msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
            raise RuntimeError(f"Cannot read tree for branch '{resolved_branch}': {msg}") from e

        file_paths = [
            item.path for item in tree.tree
            if item.type == "blob" and _should_include(item.path)
        ]
        if len(file_paths) > _MAX_FILES:
            logger.warning("Repo has %d files; truncating to %d for context", len(file_paths), _MAX_FILES)
            file_paths = file_paths[:_MAX_FILES]

        context: dict[str, str] = {}
        total_bytes = 0
        for path in _priority_sort(file_paths):
            if total_bytes >= _MAX_TOTAL_BYTES:
                logger.warning("Reached 400 KB context cap at %d files", len(context))
                break
            try:
                content_file = repo.get_contents(path, ref=resolved_branch)
                if content_file.size > _MAX_FILE_BYTES:
                    continue
                decoded = base64.b64decode(content_file.content).decode("utf-8", errors="replace")
                context[path] = decoded
                total_bytes += len(decoded.encode("utf-8"))
            except Exception as e:
                logger.debug("Skipping %s: %s", path, e)

        return repo, resolved_branch, {"files": context, "file_tree": file_paths}

    def get_branch_sha(self, repo, branch: str) -> str:
        ref = repo.get_git_ref(f"heads/{branch}")
        return ref.object.sha

    def create_branch(self, repo, branch_name: str, base_sha: str) -> None:
        try:
            repo.create_git_ref(ref=f"refs/heads/{branch_name}", sha=base_sha)
        except GithubException as e:
            msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
            raise RuntimeError(f"Failed to create branch '{branch_name}': {msg}") from e

    def delete_branch(self, repo, branch_name: str) -> None:
        try:
            repo.get_git_ref(f"heads/{branch_name}").delete()
        except Exception as e:
            logger.warning("Could not delete branch '%s': %s", branch_name, e)

    def upsert_file(self, repo, branch: str, path: str, content: str, message: str) -> None:
        encoded = content.encode("utf-8")
        try:
            existing = repo.get_contents(path, ref=branch)
            repo.update_file(path, message, encoded, existing.sha, branch=branch)
        except GithubException as e:
            if e.status == 404:
                repo.create_file(path, message, encoded, branch=branch)
            else:
                msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
                raise RuntimeError(f"Failed to upsert '{path}': {msg}") from e

    def delete_file(self, repo, branch: str, path: str, message: str) -> None:
        try:
            existing = repo.get_contents(path, ref=branch)
            repo.delete_file(path, message, existing.sha, branch=branch)
        except GithubException as e:
            if e.status != 404:
                msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
                raise RuntimeError(f"Failed to delete '{path}': {msg}") from e

    def open_pr(self, repo, title: str, body: str, head: str, base: str, draft: bool):
        try:
            return repo.create_pull(title=title, body=body, head=head, base=base, draft=draft)
        except GithubException as e:
            msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
            raise RuntimeError(f"Failed to open PR: {msg}") from e


def _should_include(path: str) -> bool:
    parts = path.split("/")
    if any(p in _SKIP_DIRS for p in parts[:-1]):
        return False
    ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return ext not in _SKIP_EXTENSIONS


def _priority_sort(paths: list[str]) -> list[str]:
    def key(p: str) -> tuple[int, str]:
        name = p.rsplit("/", 1)[-1].lower().split(".")[0]
        return (_PRIORITY_NAMES.get(name, 9), p)
    return sorted(paths, key=key)
