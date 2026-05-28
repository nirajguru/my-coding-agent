import json
from unittest.mock import MagicMock
import pytest
from src.code_generator import CodeGenerator, FileChange, _parse_response


class TestParseResponse:
    def _make_raw(self, files, summary="Changes applied"):
        return json.dumps({"files": files, "summary": summary})

    def test_create_operation(self):
        raw = self._make_raw([{"operation": "create", "path": "auth/login.py", "content": "# login"}])
        changes, summary = _parse_response(raw)
        assert len(changes) == 1
        assert changes[0].operation == "create"
        assert changes[0].path == "auth/login.py"
        assert changes[0].content == "# login"

    def test_delete_operation_has_no_content(self):
        raw = self._make_raw([{"operation": "delete", "path": "old.py"}])
        changes, _ = _parse_response(raw)
        assert changes[0].content == ""

    def test_modify_operation(self):
        raw = self._make_raw([{"operation": "modify", "path": "app.py", "content": "new content"}])
        changes, _ = _parse_response(raw)
        assert changes[0].operation == "modify"

    def test_strips_markdown_fences(self):
        raw = "```json\n" + json.dumps({"files": [], "summary": "ok"}) + "\n```"
        changes, summary = _parse_response(raw)
        assert changes == []
        assert summary == "ok"

    def test_invalid_json_raises(self):
        with pytest.raises(ValueError, match="not valid JSON"):
            _parse_response("not json at all")

    def test_missing_files_key_raises(self):
        with pytest.raises(ValueError, match="missing 'files'"):
            _parse_response(json.dumps({"summary": "oops"}))

    def test_unknown_operation_skipped(self):
        raw = self._make_raw([
            {"operation": "rename", "path": "foo.py"},
            {"operation": "create", "path": "bar.py", "content": "x"},
        ])
        changes, _ = _parse_response(raw)
        assert len(changes) == 1
        assert changes[0].path == "bar.py"

    def test_missing_path_skipped(self):
        raw = self._make_raw([{"operation": "create", "content": "x"}])
        changes, _ = _parse_response(raw)
        assert changes == []

    def test_summary_defaults_when_absent(self):
        raw = json.dumps({"files": []})
        _, summary = _parse_response(raw)
        assert summary == "AI-generated changes"


class TestCodeGenerator:
    def _make_generator(self, response_json: dict):
        client = MagicMock()
        client.chat.return_value = json.dumps(response_json)
        return CodeGenerator(client), client

    def test_generate_returns_file_changes(self):
        gen, client = self._make_generator({
            "files": [{"operation": "create", "path": "x.py", "content": "pass"}],
            "summary": "Added x.py",
        })
        changes, summary = gen.generate(
            repo_context={"files": {}, "file_tree": []},
            description="Add x module",
            model="gpt-4o",
        )
        assert len(changes) == 1
        assert summary == "Added x.py"
        client.chat.assert_called_once()

    def test_generate_retries_on_invalid_json(self):
        client = MagicMock()
        valid = json.dumps({
            "files": [{"operation": "create", "path": "y.py", "content": ""}],
            "summary": "retry worked",
        })
        client.chat.side_effect = ["not json", valid]
        gen = CodeGenerator(client)
        changes, _ = gen.generate({}, "do something", "gpt-4o")
        assert len(changes) == 1
        assert client.chat.call_count == 2

    def test_generate_raises_after_two_failures(self):
        client = MagicMock()
        client.chat.side_effect = ["bad1", "bad2"]
        gen = CodeGenerator(client)
        with pytest.raises(ValueError):
            gen.generate({}, "do something", "gpt-4o")
