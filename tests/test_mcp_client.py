import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from mcp_client import MCPError, IrysBlackboardMCPClient, _safe_environment, tool_argument_template


class DummyProcess:
    def __init__(self, code=None):
        self.code = code
    def poll(self):
        return self.code


def test_safe_environment_does_not_inherit_api_keys(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-secret")
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-secret")
    env = _safe_environment(tmp_path)
    assert "OPENAI_API_KEY" not in env
    assert "GEMINI_API_KEY" not in env
    assert env["BLACKBOARD_PROJECT_DIR"] == str(tmp_path.resolve())
    assert env["npm_config_registry"] == "https://registry.npmjs.org/"
    assert env["npm_config_ignore_scripts"] == "true"
    assert Path(env["npm_config_userconfig"]).read_text(encoding="utf-8").find("ignore-scripts=true") >= 0


def test_tool_argument_template_uses_only_required_fields():
    tool = {
        "inputSchema": {
            "type": "object",
            "required": ["board", "limit", "enabled", "tags"],
            "properties": {
                "board": {"type": "string"},
                "limit": {"type": "integer"},
                "enabled": {"type": "boolean"},
                "tags": {"type": "array"},
                "optional": {"type": "string"},
            },
        }
    }
    assert tool_argument_template(tool) == {
        "board": "", "limit": 0, "enabled": False, "tags": []
    }


def test_call_tool_only_uses_advertised_tool():
    client = IrysBlackboardMCPClient(Path("."))
    client.tools = [{"name": "bb_open"}]
    client._request = lambda method, params: {"ok": True}  # type: ignore[method-assign]
    assert client.call_tool("bb_open", {}) == {"ok": True}
    with pytest.raises(MCPError, match="not advertised"):
        client.call_tool("not_real", {})


def test_call_tool_requires_object_arguments():
    client = IrysBlackboardMCPClient(Path("."))
    client.tools = [{"name": "bb_open"}]
    with pytest.raises(MCPError, match="JSON object"):
        client.call_tool("bb_open", [])  # type: ignore[arg-type]


def test_large_tool_output_is_not_rendered():
    client = IrysBlackboardMCPClient(Path("."))
    client.tools = [{"name": "bb_export"}]
    client._request = lambda method, params: {"payload": "x" * (1_000_100)}  # type: ignore[method-assign]
    result = client.call_tool("bb_export", {})
    assert result["isError"] is True
    assert "display limit" in result["content"][0]["text"]


def test_stdio_mcp_handshake_tool_discovery_and_call(monkeypatch, tmp_path):
    import textwrap
    import mcp_client

    server_script = tmp_path / "fake_mcp_server.py"
    server_script.write_text(textwrap.dedent('''\
        import json, sys
        for line in sys.stdin:
            msg = json.loads(line)
            method = msg.get("method")
            request_id = msg.get("id")
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-irys", "version": "test"}}
            elif method == "tools/list":
                result = {"tools": [{"name": "bb_open", "description": "Open a board", "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}]}
            elif method == "tools/call":
                result = {"content": [{"type": "text", "text": "board created: " + msg["params"]["arguments"]["name"]}]}
            else:
                continue
            if request_id is not None:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}) + "\\n")
                sys.stdout.flush()
    '''), encoding="utf-8")

    monkeypatch.setattr(mcp_client, "_command_for_platform", lambda: [sys.executable, "-u", str(server_script)])
    client = IrysBlackboardMCPClient(tmp_path / "board-data", startup_timeout=4, request_timeout=4)
    try:
        tools = client.connect()
        assert client.server_info["name"] == "fake-irys"
        assert [tool["name"] for tool in tools] == ["bb_open"]
        result = client.call_tool("bb_open", {"name": "demo"})
        assert "board created: demo" in result["content"][0]["text"]
    finally:
        client.close()
    assert not client.is_running
