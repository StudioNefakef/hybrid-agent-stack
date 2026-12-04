#!/usr/bin/env python3
"""Verify that the configured NotebookLM MCP server exposes only the expected 5 tools."""

from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

EXPECTED_TOOLS = (
    "notebook_list",
    "notebook_describe",
    "notebook_query",
    "source_describe",
    "refresh_auth",
)


def _configure_stdio() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _default_snippet_path() -> Path:
    return Path(__file__).resolve().parent.parent / "templates" / "mcp_config.snippet.json"


def load_server_entry(config_path: Path, server_name: str) -> dict[str, Any]:
    if not config_path.is_file():
        raise FileNotFoundError(f"MCP config file not found: {config_path}")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    servers = data.get("mcpServers", {})
    if not isinstance(servers, dict) or server_name not in servers:
        raise ValueError(f"Server '{server_name}' not found under mcpServers in {config_path}")
    entry = servers[server_name]
    if not isinstance(entry, dict) or not entry.get("command"):
        raise ValueError(f"Invalid server entry for '{server_name}' in {config_path}")
    return entry


def _terminate_process(proc: subprocess.Popen[str], grace_sec: float) -> None:
    """Terminate child process promptly without hanging past the caller's budget."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=grace_sec)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass


def query_mcp_tools(entry: dict[str, Any], timeout_sec: float) -> list[str]:
    command = str(entry["command"])
    args = [str(a) for a in entry.get("args", [])]
    extra_env = {str(k): str(v) for k, v in (entry.get("env") or {}).items()}

    if not shutil.which(command):
        raise FileNotFoundError(f"Executable not found on PATH: {command}")

    env = os.environ.copy()
    env.update(extra_env)

    proc = subprocess.Popen(
        [command, *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )

    line_queue: queue.Queue[str | None] = queue.Queue()
    stderr_lines: deque[str] = deque(maxlen=100)

    def _read_stdout() -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                line_queue.put(line)
        except (OSError, ValueError):
            pass
        finally:
            line_queue.put(None)

    def _read_stderr() -> None:
        assert proc.stderr is not None
        try:
            for line in proc.stderr:
                stderr_lines.append(line)
        except (OSError, ValueError):
            pass

    stdout_thread = threading.Thread(target=_read_stdout, daemon=True)
    stderr_thread = threading.Thread(target=_read_stderr, daemon=True)
    stdout_thread.start()
    stderr_thread.start()

    deadline = time.monotonic() + max(0.05, float(timeout_sec))

    try:
        assert proc.stdin is not None

        def send(msg: dict[str, Any]) -> None:
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()

        def read_response(target_id: int) -> dict[str, Any]:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        f"Timed out after {timeout_sec:.2f}s waiting for MCP response id={target_id}"
                    )
                try:
                    line = line_queue.get(timeout=remaining)
                except queue.Empty as exc:
                    raise TimeoutError(
                        f"Timed out after {timeout_sec:.2f}s waiting for MCP response id={target_id}"
                    ) from exc

                if line is None:
                    # Wait only briefly for trailing stderr without blocking past deadline.
                    stderr_join = min(0.05, max(0.0, deadline - time.monotonic()))
                    if stderr_join > 0:
                        stderr_thread.join(timeout=stderr_join)
                    stderr_out = "".join(stderr_lines).strip()
                    raise RuntimeError(f"MCP server closed stdout unexpectedly: {stderr_out}")

                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if parsed.get("id") == target_id:
                    return parsed

        send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "hybrid-agent-stack-verifier", "version": "1.0"},
                },
            }
        )
        init_resp = read_response(1)
        if "error" in init_resp:
            raise RuntimeError(f"MCP initialize failed: {init_resp['error']}")

        send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})

        collected: set[str] = set()
        seen_cursors: set[str] = set()
        cursor: str | None = None
        req_id = 2

        while True:
            params: dict[str, Any] = {"cursor": cursor} if cursor else {}
            send({"jsonrpc": "2.0", "id": req_id, "method": "tools/list", "params": params})
            tools_resp = read_response(req_id)
            if "error" in tools_resp:
                raise RuntimeError(f"MCP tools/list failed: {tools_resp['error']}")

            result = tools_resp.get("result", {})
            for tool in result.get("tools", []):
                if isinstance(tool, dict) and tool.get("name"):
                    collected.add(str(tool["name"]))

            next_cursor = result.get("nextCursor")
            if not next_cursor:
                break
            next_cursor_str = str(next_cursor)
            if next_cursor_str in seen_cursors:
                raise RuntimeError(f"MCP tools/list returned duplicate nextCursor '{next_cursor_str}'")
            seen_cursors.add(next_cursor_str)
            cursor = next_cursor_str
            req_id += 1

        return sorted(collected)
    finally:
        grace = min(0.5, max(0.05, float(timeout_sec)))
        _terminate_process(proc, grace)


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Verify live NotebookLM MCP server exposes only the expected 5 read-only/auth tools."
    )
    ap.add_argument(
        "--config",
        default=str(_default_snippet_path()),
        help="Path to MCP JSON config (default: templates/mcp_config.snippet.json)",
    )
    ap.add_argument(
        "--server",
        default="notebooklm-mcp",
        help="Server key under mcpServers (default: notebooklm-mcp)",
    )
    ap.add_argument(
        "--timeout",
        type=float,
        default=15.0,
        help="Wait timeout in seconds (default: 15)",
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON",
    )
    return ap.parse_args()


def main() -> int:
    _configure_stdio()
    args = parse_args()
    expected = sorted(EXPECTED_TOOLS)

    try:
        entry = load_server_entry(Path(args.config).expanduser().resolve(), args.server)
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError) as exc:
        if args.json:
            print(json.dumps({"status": "config_error", "error": str(exc)}, indent=2))
        else:
            print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    try:
        exposed = query_mcp_tools(entry, args.timeout)
    except FileNotFoundError as exc:
        if args.json:
            print(json.dumps({"status": "missing_binary", "error": str(exc)}, indent=2))
        else:
            print(f"[WARN] {exc}", file=sys.stderr)
        return 2
    except (RuntimeError, TimeoutError, OSError, subprocess.SubprocessError) as exc:
        if args.json:
            print(json.dumps({"status": "mcp_error", "error": str(exc)}, indent=2))
        else:
            print(f"[FAIL] MCP verification error: {exc}", file=sys.stderr)
        return 1

    unexpected = sorted(set(exposed) - set(expected))
    missing = sorted(set(expected) - set(exposed))
    ok = not unexpected and not missing

    result = {
        "status": "ok" if ok else "mismatch",
        "expected_count": len(expected),
        "exposed_count": len(exposed),
        "expected_tools": expected,
        "exposed_tools": exposed,
        "unexpected_tools": unexpected,
        "missing_tools": missing,
    }

    if args.json:
        print(json.dumps(result, indent=2))
    elif ok:
        print(f"[OK]   NotebookLM MCP exposed exact {len(exposed)} tools: {', '.join(exposed)}")
    else:
        print(
            f"[FAIL] Tool filter mismatch (expected {len(expected)}, got {len(exposed)}). "
            f"Unexpected={unexpected}, Missing={missing}",
            file=sys.stderr,
        )

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
