"""Minimal, local-only MCP stdio client for the official Irys Blackboard MCP.

Security design:
- Starts only the fixed npm package command; no user-supplied shell command.
- Uses subprocess with shell=False (including Windows cmd.exe with a constant command).
- Passes a minimal environment allowlist; API keys and unrelated environment vars are not inherited.
- Sets BLACKBOARD_PROJECT_DIR to a dedicated Proofline data subdirectory.
- Uses newline-delimited JSON-RPC over stdio and never opens a network listener.

This is not an OS sandbox: the Node process still runs with the current user's OS permissions.
Only connect after reviewing and trusting the upstream package.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
CLIENT_INFO = {"name": "proofline-local-bridge", "version": "2.0.0"}
MAX_LINE_BYTES = 4 * 1024 * 1024
MAX_TOOL_OUTPUT_CHARS = 1_000_000


class MCPError(RuntimeError):
    """Raised when the local MCP server cannot complete a protocol operation."""


def _safe_environment(project_dir: Path) -> dict[str, str]:
    """Create a small environment for npm/node without inheriting secrets."""
    allowed = (
        "PATH", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
        "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR",
    )
    env = {key: os.environ[key] for key in allowed if os.environ.get(key)}
    env["BLACKBOARD_PROJECT_DIR"] = str(project_dir.resolve())
    # Isolate npm from any user/global .npmrc that might contain registry tokens.
    clean_npm_config = project_dir / ".npmrc-proofline-clean"
    clean_npm_config.write_text(
        "registry=https://registry.npmjs.org/\n"
        "audit=true\n"
        "fund=false\n"
        "update-notifier=false\n"
        "ignore-scripts=true\n",
        encoding="utf-8",
    )
    try:
        clean_npm_config.chmod(0o600)
    except OSError:
        pass  # Windows ACLs govern access; the file contains no secrets.
    env["npm_config_userconfig"] = str(clean_npm_config)
    env["npm_config_globalconfig"] = str(clean_npm_config)
    env["npm_config_cache"] = str((project_dir / "npm-cache").resolve())
    env["npm_config_registry"] = "https://registry.npmjs.org/"
    env["npm_config_ignore_scripts"] = "true"
    env["npm_config_update_notifier"] = "false"
    env["npm_config_fund"] = "false"
    env["npm_config_audit"] = "true"
    return env


def _command_for_platform() -> list[str]:
    """Return the event-documented package command without shell interpolation."""
    if os.name == "nt":
        cmd = shutil.which("cmd.exe") or os.path.join(os.environ.get("SYSTEMROOT", r"C:\\Windows"), "System32", "cmd.exe")
        # This constant is intentionally not built from user input.
        return [cmd, "/d", "/s", "/c", "npx -y @iqidis/blackboard-mcp"]
    npx = shutil.which("npx")
    if not npx:
        raise MCPError("Node.js/npm was not found. Install Node.js 18+ and ensure npx is on PATH.")
    return [npx, "-y", "@iqidis/blackboard-mcp"]


class IrysBlackboardMCPClient:
    """One long-lived stdio session with the official Irys Blackboard MCP server."""

    def __init__(self, project_dir: str | Path, startup_timeout: float = 90.0, request_timeout: float = 45.0):
        self.project_dir = Path(project_dir).expanduser().resolve()
        self.project_dir.mkdir(parents=True, exist_ok=True)
        self.startup_timeout = startup_timeout
        self.request_timeout = request_timeout
        self.process: subprocess.Popen[bytes] | None = None
        self._stdout_queue: queue.Queue[bytes | BaseException | None] = queue.Queue()
        self._stderr_tail: deque[str] = deque(maxlen=30)
        self._reader_threads: list[threading.Thread] = []
        self._request_id = 0
        self._lock = threading.Lock()
        self.server_info: dict[str, Any] = {}
        self.tools: list[dict[str, Any]] = []

    @property
    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def connect(self) -> list[dict[str, Any]]:
        if self.is_running:
            return self.refresh_tools()
        self.project_dir.mkdir(parents=True, exist_ok=True)
        command = _command_for_platform()
        env = _safe_environment(self.project_dir)
        try:
            self.process = subprocess.Popen(
                command,
                cwd=str(self.project_dir),
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                bufsize=0,
            )
        except OSError as exc:
            self.process = None
            raise MCPError(f"Could not start the local Irys MCP process: {exc}") from exc

        self._start_reader(self.process.stdout, self._stdout_queue)
        self._start_stderr_reader(self.process.stderr)
        try:
            init = self._request("initialize", {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": CLIENT_INFO,
            }, timeout=self.startup_timeout)
            if not isinstance(init, dict):
                raise MCPError("The Irys server returned an invalid initialize response.")
            self.server_info = init.get("serverInfo") or {}
            self._notify("notifications/initialized", {})
            self.refresh_tools()
            return self.tools
        except Exception:
            self.close()
            raise

    def _start_reader(self, pipe, target: queue.Queue) -> None:
        def run() -> None:
            try:
                while True:
                    line = pipe.readline(MAX_LINE_BYTES + 1)
                    if not line:
                        target.put(None)
                        return
                    if len(line) > MAX_LINE_BYTES:
                        target.put(MCPError("MCP server emitted a line larger than the 4 MB safety limit."))
                        return
                    target.put(line)
            except BaseException as exc:  # forward pipe failures to the request loop
                target.put(exc)
        thread = threading.Thread(target=run, daemon=True, name="irys-mcp-stdout-reader")
        thread.start()
        self._reader_threads.append(thread)

    def _start_stderr_reader(self, pipe) -> None:
        def run() -> None:
            try:
                for raw in iter(pipe.readline, b""):
                    line = raw.decode("utf-8", errors="replace").rstrip()
                    if line:
                        self._stderr_tail.append(line[:1000])
            except Exception:
                return
        thread = threading.Thread(target=run, daemon=True, name="irys-mcp-stderr-reader")
        thread.start()
        self._reader_threads.append(thread)

    def _next_message(self, timeout: float) -> dict[str, Any]:
        if not self.process or self.process.poll() is not None:
            raise MCPError(self._process_failure_message())
        try:
            item = self._stdout_queue.get(timeout=timeout)
        except queue.Empty as exc:
            raise MCPError(f"Timed out waiting for the Irys MCP server ({timeout:g}s).") from exc
        if item is None:
            raise MCPError(self._process_failure_message())
        if isinstance(item, BaseException):
            raise MCPError(f"Failed reading from Irys MCP: {item}")
        try:
            value = json.loads(item.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MCPError("The Irys MCP server wrote non-JSON data to stdout. Protocol output must remain on stdout; diagnostics belong on stderr.") from exc
        if not isinstance(value, dict):
            raise MCPError("The Irys MCP server returned a non-object JSON-RPC message.")
        return value

    def _process_failure_message(self) -> str:
        code = self.process.poll() if self.process else None
        details = "\n".join(self._stderr_tail)
        suffix = f"\nServer diagnostics (stderr):\n{details}" if details else ""
        return f"The local Irys MCP process stopped (exit code: {code}).{suffix}"

    def _request(self, method: str, params: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        if not self.process or self.process.poll() is not None or self.process.stdin is None:
            raise MCPError("Irys MCP is not connected.")
        with self._lock:
            self._request_id += 1
            request_id = self._request_id
            message = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
            try:
                payload = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
                self.process.stdin.write(payload)
                self.process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise MCPError(f"Could not send request to Irys MCP: {exc}") from exc
            deadline = time.monotonic() + (timeout or self.request_timeout)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise MCPError(f"Timed out waiting for MCP method '{method}'.")
                response = self._next_message(remaining)
                # Ignore notifications or responses to unrelated request IDs.
                if response.get("id") != request_id:
                    continue
                if "error" in response:
                    err = response["error"] or {}
                    raise MCPError(f"MCP {method} failed: {err.get('message', err)}")
                result = response.get("result")
                if not isinstance(result, dict):
                    raise MCPError(f"MCP {method} returned an invalid result.")
                return result

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        if not self.process or self.process.stdin is None or self.process.poll() is not None:
            raise MCPError("Irys MCP is not connected.")
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        try:
            self.process.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
            self.process.stdin.flush()
        except OSError as exc:
            raise MCPError(f"Could not notify Irys MCP: {exc}") from exc

    def refresh_tools(self) -> list[dict[str, Any]]:
        result = self._request("tools/list", {})
        tools = result.get("tools")
        if not isinstance(tools, list):
            raise MCPError("The Irys server did not return a valid tools/list response.")
        cleaned = []
        for tool in tools:
            if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                cleaned.append(tool)
        self.tools = cleaned
        return self.tools

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in {tool.get("name") for tool in self.tools}:
            raise MCPError("That tool was not advertised by the connected Irys server.")
        if not isinstance(arguments, dict):
            raise MCPError("Tool arguments must be a JSON object.")
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        encoded = json.dumps(result, ensure_ascii=False)
        if len(encoded) > MAX_TOOL_OUTPUT_CHARS:
            return {
                "isError": True,
                "content": [{"type": "text", "text": "Tool output exceeded Proofline's 1 MB display limit and was not rendered."}],
            }
        return result

    def close(self) -> None:
        process = self.process
        self.process = None
        self.tools = []
        self.server_info = {}
        if process is None:
            return
        try:
            if process.stdin:
                process.stdin.close()
        except OSError:
            pass
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        for pipe in (process.stdout, process.stderr):
            try:
                if pipe:
                    pipe.close()
            except OSError:
                pass


def tool_argument_template(tool: dict[str, Any]) -> dict[str, Any]:
    """Build a valid-looking editable JSON skeleton from the discovered schema."""
    schema = tool.get("inputSchema") or {}
    if not isinstance(schema, dict):
        return {}
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    template: dict[str, Any] = {}
    for key, spec in properties.items():
        if key not in required or not isinstance(spec, dict):
            continue
        typ = spec.get("type")
        if typ == "string":
            template[key] = ""
        elif typ in ("integer", "number"):
            template[key] = 0
        elif typ == "boolean":
            template[key] = False
        elif typ == "array":
            template[key] = []
        elif typ == "object":
            template[key] = {}
        else:
            template[key] = None
    return template
