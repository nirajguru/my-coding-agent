import base64
from unittest.mock import MagicMock, patch, PropertyMock
import pytest
from github import GithubException

from src.github_client import GitHubClient, _should_include, _priority_sort


class TestShouldInclude:
    def test_python_file_included(self):
        assert _should_include("src/app.py") is True

    def test_node_modules_excluded(self):
        assert _should_include("node_modules/lodash/index.js") is False

    def test_pycache_excluded(self):
        assert _should_include("src/__pycache__/app.cpython-312.pyc") is False

    def test_image_excluded(self):
        assert _should_include("assets/logo.png") is False

    def test_svg_excluded(self):
        assert _should_include("static/icon.svg") is False

    def test_root_file_included(self):
        assert _should_include("README.md") is True

    def test_dotgit_excluded(self):
        assert _should_include(".git/config") is False


class TestPrioritySort:
    def test_readme_comes_first(self):
        paths = ["src/auth.py", "README.md", "app.py"]
        sorted_paths = _priority_sort(paths)
        assert sorted_paths[0] == "README.md"

    def test_app_before_generic(self):
        paths = ["zzz.py", "app.py"]
        sorted_paths = _priority_sort(paths)
        assert sorted_paths[0] == "app.py"


class TestGitHubClientUpsertFile:
    def _make_client(self):
        with patch("src.github_client.Github"):
            client = GitHubClient("fake-token")
        return client

    def test_upsert_creates_when_not_found(self):
        client = self._make_client()
        repo = MagicMock()
        not_found = GithubException(404, {"message": "Not Found"}, None)
        repo.get_contents.side_effect = not_found

        client.upsert_file(repo, "main", "new.py", "content", "msg")
        repo.create_file.assert_called_once()
        repo.update_file.assert_not_called()

    def test_upsert_updates_when_exists(self):
        client = self._make_client()
        repo = MagicMock()
        existing = MagicMock()
        existing.sha = "abc123"
        repo.get_contents.return_value = existing

        client.upsert_file(repo, "main", "existing.py", "new content", "msg")
        repo.update_file.assert_called_once()
        repo.create_file.assert_not_called()

    def test_delete_file_skips_404(self):
        client = self._make_client()
        repo = MagicMock()
        repo.get_contents.side_effect = GithubException(404, {"message": "Not Found"}, None)

        client.delete_file(repo, "main", "gone.py", "msg")
        repo.delete_file.assert_not_called()
