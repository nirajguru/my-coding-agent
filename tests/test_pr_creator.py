import json
from unittest.mock import MagicMock, patch
import pytest

from src.code_generator import FileChange
from src.pr_creator import PRCreator


def _make_pr_creator():
    gh = MagicMock()
    gh.get_branch_sha.return_value = "deadbeef"
    gh.create_branch.return_value = None
    gh.upsert_file.return_value = None
    gh.delete_file.return_value = None
    mock_pr = MagicMock()
    mock_pr.html_url = "https://github.com/owner/repo/pull/1"
    mock_pr.number = 1
    gh.open_pr.return_value = mock_pr
    return PRCreator(gh), gh


class TestPRCreator:
    def test_create_pr_success(self):
        creator, gh = _make_pr_creator()
        repo = MagicMock()
        changes = [
            FileChange(operation="create", path="auth/login.py", content="# login"),
            FileChange(operation="modify", path="app.py", content="# app"),
        ]
        result = creator.create_pr(
            repo=repo,
            file_changes=(changes, "Added login module"),
            description="Add a login module",
            base_branch="main",
            branch_prefix="ai-agent/",
            draft=True,
        )
        assert result["status"] if "status" in result else True
        assert result["pr_url"] == "https://github.com/owner/repo/pull/1"
        assert result["pr_number"] == 1
        assert "auth/login.py" in result["files_changed"]
        assert "app.py" in result["files_changed"]
        assert gh.upsert_file.call_count == 2
        assert gh.open_pr.called

    def test_create_pr_cleans_up_branch_on_commit_failure(self):
        creator, gh = _make_pr_creator()
        gh.upsert_file.side_effect = RuntimeError("commit failed")
        repo = MagicMock()
        changes = [FileChange(operation="create", path="x.py", content="x")]

        with pytest.raises(RuntimeError, match="commit failed"):
            creator.create_pr(
                repo=repo,
                file_changes=(changes, "summary"),
                description="do something",
                base_branch="main",
                branch_prefix="ai-agent/",
                draft=True,
            )
        gh.delete_branch.assert_called_once()

    def test_create_pr_raises_when_no_changes(self):
        creator, _ = _make_pr_creator()
        with pytest.raises(RuntimeError, match="no file changes"):
            creator.create_pr(
                repo=MagicMock(),
                file_changes=([], "empty"),
                description="nothing",
                base_branch="main",
                branch_prefix="ai-agent/",
                draft=True,
            )

    def test_delete_operation_calls_delete_file(self):
        creator, gh = _make_pr_creator()
        repo = MagicMock()
        changes = [FileChange(operation="delete", path="old.py")]

        creator.create_pr(
            repo=repo,
            file_changes=(changes, "removed old.py"),
            description="Remove old module",
            base_branch="main",
            branch_prefix="ai-agent/",
            draft=False,
        )
        gh.delete_file.assert_called_once()
        gh.upsert_file.assert_not_called()

    def test_branch_name_uses_prefix(self):
        creator, gh = _make_pr_creator()
        repo = MagicMock()
        changes = [FileChange(operation="create", path="f.py", content="")]

        creator.create_pr(
            repo=repo,
            file_changes=(changes, "summary"),
            description="Add feature",
            base_branch="main",
            branch_prefix="bot/",
            draft=True,
        )
        branch_arg = gh.create_branch.call_args[0][1]
        assert branch_arg.startswith("bot/")
