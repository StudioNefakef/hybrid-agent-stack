#!/usr/bin/env python3
"""Verify that the configured NotebookLM MCP server exposes only the expected 5 tools."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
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

    try:
        assert proc.stdin is not None and proc.stdout is not None

        def send(msg: dict[str, Any]) -> None:
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()

        def read_response(target_id: int) -> dict[str, Any]:
            # Skip notifications or blank lines until the matching JSON-RPC response arrives.
            for _ in range(50):
                line = proc.stdout.readline()
                if not line:
                    stderr_out = proc.stderr.read() if proc.stderr else ""
                    raise RuntimeError(f"MCP server closed stdout unexpectedly: {stderr_out.strip()}")
                line = line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if parsed.get("id") == target_id:
                    return parsed
            raise TimeoutError(f"Did not receive JSON-RPC response id={target_id}")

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
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools_resp = read_response(2)
        if "error" in tools_resp:
            raise RuntimeError(f"MCP tools/list failed: {tools_resp['error']}")

        raw_tools = tools_resp.get("result", {}).get("tools", [])
        return sorted(str(t.get("name", "")) for t in raw_tools if isinstance(t, dict) and t.get("name"))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=min(timeout_sec, 3.0))
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)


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
