import pytest
from src.utils import parse_github_url, generate_branch_name, truncate_pr_title, validate_input


class TestParseGithubUrl:
    def test_standard_url(self):
        owner, repo = parse_github_url("https://github.com/nirajguru/my-streamlit-apps")
        assert owner == "nirajguru"
        assert repo == "my-streamlit-apps"

    def test_trailing_slash(self):
        owner, repo = parse_github_url("https://github.com/nirajguru/my-repo/")
        assert owner == "nirajguru"
        assert repo == "my-repo"

    def test_dot_git_suffix(self):
        owner, repo = parse_github_url("https://github.com/nirajguru/my-repo.git")
        assert repo == "my-repo"

    def test_invalid_url_raises(self):
        with pytest.raises(ValueError):
            parse_github_url("https://gitlab.com/owner/repo")

    def test_non_url_raises(self):
        with pytest.raises(ValueError):
            parse_github_url("not-a-url")

    def test_underscores_and_dots(self):
        owner, repo = parse_github_url("https://github.com/my_org/my.repo")
        assert owner == "my_org"
        assert repo == "my.repo"


class TestGenerateBranchName:
    def test_prefix_applied(self):
        name = generate_branch_name("Add login module", prefix="ai-agent/")
        assert name.startswith("ai-agent/")

    def test_slug_from_description(self):
        name = generate_branch_name("Add a login module!", prefix="")
        assert "add-a-login-module" in name

    def test_long_description_truncated(self):
        long_desc = "A" * 200
        name = generate_branch_name(long_desc, prefix="")
        slug_part = name.rsplit("-", 2)[0]  # remove timestamp
        assert len(slug_part) <= 50

    def test_timestamp_appended(self):
        name = generate_branch_name("fix bug", prefix="")
        # last two segments should be YYYYMMDD-HHmmss
        parts = name.split("-")
        assert len(parts[-1]) == 6  # HHmmss
        assert len(parts[-2]) == 8  # YYYYMMDD


class TestTruncatePrTitle:
    def test_short_title_unchanged(self):
        title = "Add login module"
        assert truncate_pr_title(title) == title

    def test_long_title_truncated(self):
        long = "A" * 100
        result = truncate_pr_title(long, max_len=72)
        assert len(result) <= 72
        assert result.endswith("…")

    def test_exactly_max_len_unchanged(self):
        title = "A" * 72
        assert truncate_pr_title(title, max_len=72) == title


class TestValidateInput:
    def test_valid_input(self):
        assert validate_input({"description": "Add login", "repo_url": "https://github.com/a/b"}) is None

    def test_missing_description(self):
        assert validate_input({"repo_url": "https://github.com/a/b"}) is not None

    def test_empty_description(self):
        assert validate_input({"description": "  ", "repo_url": "https://github.com/a/b"}) is not None

    def test_description_too_long(self):
        assert validate_input({"description": "x" * 4001, "repo_url": "https://github.com/a/b"}) is not None

    def test_missing_repo_url(self):
        assert validate_input({"description": "Add login"}) is not None
