"""Unit tests for tools/verify_mcp_tools.py using mock stdio MCP servers."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_SCRIPT = REPO_ROOT / "tools" / "verify_mcp_tools.py"


class TestVerifyMcpTools(unittest.TestCase):
    def _write_server_and_config(self, root: Path, code: str) -> Path:
        srv = root / "mock_mcp.py"
        srv.write_text(code, encoding="utf-8")
        cfg = root / "mcp.json"
        cfg.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "notebooklm-mcp": {
                            "command": sys.executable,
                            "args": [str(srv)],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        return cfg

    def test_paginated_tools_list_collects_all_five_tools(self) -> None:
        code = (
            "import json, sys\n"
            "for line in sys.stdin:\n"
            "    line = line.strip()\n"
            "    if not line:\n"
            "        continue\n"
            "    msg = json.loads(line)\n"
            "    mid, method = msg.get('id'), msg.get('method')\n"
            "    if method == 'initialize':\n"
            "        resp = {'jsonrpc': '2.0', 'id': mid, 'result': {'protocolVersion': '2024-11-05', 'capabilities': {}}}\n"
            "    elif method == 'tools/list':\n"
            "        cursor = (msg.get('params') or {}).get('cursor')\n"
            "        if not cursor:\n"
            "            resp = {'jsonrpc': '2.0', 'id': mid, 'result': {'tools': [{'name': 'notebook_list'}, {'name': 'notebook_describe'}, {'name': 'notebook_query'}], 'nextCursor': 'page-2'}}\n"
            "        else:\n"
            "            resp = {'jsonrpc': '2.0', 'id': mid, 'result': {'tools': [{'name': 'source_describe'}, {'name': 'refresh_auth'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(resp) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg = self._write_server_and_config(Path(tmp), code)
            res = subprocess.run(
                [sys.executable, str(VERIFY_SCRIPT), "--config", str(cfg), "--timeout", "3.0", "--json"],
                text=True,
                capture_output=True,
                check=False,
            )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["exposed_count"], 5)

    def test_unexpected_tool_fails_with_mismatch(self) -> None:
        code = (
            "import json, sys\n"
            "for line in sys.stdin:\n"
            "    line = line.strip()\n"
            "    if not line:\n"
            "        continue\n"
            "    msg = json.loads(line)\n"
            "    mid, method = msg.get('id'), msg.get('method')\n"
            "    if method == 'initialize':\n"
            "        resp = {'jsonrpc': '2.0', 'id': mid, 'result': {'protocolVersion': '2024-11-05', 'capabilities': {}}}\n"
            "    elif method == 'tools/list':\n"
            "        tools = [{'name': n} for n in ('notebook_list', 'notebook_describe', 'notebook_query', 'source_describe', 'refresh_auth', 'profile')]\n"
            "        resp = {'jsonrpc': '2.0', 'id': mid, 'result': {'tools': tools}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(resp) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg = self._write_server_and_config(Path(tmp), code)
            res = subprocess.run(
                [sys.executable, str(VERIFY_SCRIPT), "--config", str(cfg), "--timeout", "3.0", "--json"],
                text=True,
                capture_output=True,
                check=False,
            )
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertEqual(data["status"], "mismatch")
        self.assertEqual(data["unexpected_tools"], ["profile"])

    def test_timeout_enforced_when_server_hangs(self) -> None:
        code = "import time\ntime.sleep(1.5)\n"
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg = self._write_server_and_config(Path(tmp), code)
            t0 = time.monotonic()
            res = subprocess.run(
                [sys.executable, str(VERIFY_SCRIPT), "--config", str(cfg), "--timeout", "0.2"],
                text=True,
                capture_output=True,
                check=False,
            )
            elapsed = time.monotonic() - t0
        self.assertEqual(res.returncode, 1)
        self.assertLess(elapsed, 0.8)

    def test_stdout_eof_does_not_block_on_open_stderr(self) -> None:
        code = (
            "import os, sys, time\n"
            "sys.stderr.write('startup diagnostic\\n')\n"
            "sys.stderr.flush()\n"
            "sys.stdout.close()\n"
            "try:\n"
            "    os.close(1)\n"
            "except OSError:\n"
            "    pass\n"
            "time.sleep(2.0)\n"
        )
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg = self._write_server_and_config(Path(tmp), code)
            t0 = time.monotonic()
            res = subprocess.run(
                [sys.executable, str(VERIFY_SCRIPT), "--config", str(cfg), "--timeout", "1.0"],
                text=True,
                capture_output=True,
                check=False,
            )
            elapsed = time.monotonic() - t0
        self.assertEqual(res.returncode, 1)
        self.assertIn("closed stdout unexpectedly", res.stderr)
        self.assertIn("startup diagnostic", res.stderr)
        self.assertLess(elapsed, 0.8)


if __name__ == "__main__":
    unittest.main()
