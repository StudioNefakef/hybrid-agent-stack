"""Unit tests for tools/init_wizard.py."""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import init_wizard as wizard  # noqa: E402


class TestInitWizard(unittest.TestCase):
    def test_discover_presets_finds_generic_and_stack_presets(self) -> None:
        presets = wizard.discover_presets()
        for expected in ("generic", "unreal-cpp", "godot-gdscript", "web-fullstack"):
            self.assertIn(expected, presets)
            self.assertTrue(presets[expected].is_file())

    def test_pick_best_installed_model_matches_exact_and_role_hints(self) -> None:
        installed = ["mistral:7b", "qwen2.5-coder:7b"]
        self.assertEqual(
            wizard.pick_best_installed_model(["llama3.1:8b", "qwen2.5-coder:14b"], "llama3.1:8b", "small"),
            "llama3.1:8b",
        )
        self.assertEqual(
            wizard.pick_best_installed_model(installed, "qwen2.5-coder:14b", "coder"),
            "qwen2.5-coder:7b",
        )
        self.assertEqual(
            wizard.pick_best_installed_model([], "llama3.1:8b", "small"),
            "llama3.1:8b",
        )

    def test_non_interactive_dry_run_offline_does_not_write_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "triage_config.json"
            buf = io.StringIO()
            with (
                mock.patch.object(wizard, "fetch_ollama_models", return_value=(False, [], "offline")),
                mock.patch.object(wizard, "get_memory_info_gb", return_value={"free_ram_gb": 16.0, "total_ram_gb": 32.0}),
                mock.patch.object(
                    sys,
                    "argv",
                    ["init_wizard.py", "--preset", "generic", "--non-interactive", "--dry-run", "--output", str(out_path)],
                ),
                redirect_stdout(buf),
            ):
                rc = wizard.main()
            self.assertEqual(rc, 0)
            self.assertFalse(out_path.exists())
            self.assertIn('"keep_alive": 0', buf.getvalue())

    def test_clean_directory_bootstrap_with_preset_file_and_copied_preset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "tools").mkdir()
            for fname in ("local_ollama_triage.py", "triage_config.example.json", "init_wizard.py"):
                shutil.copy2(TOOLS_DIR / fname, tdir / "tools" / fname)

            # 1. Passing --preset-file without local presets/ directory
            res_pf = subprocess.run(
                [
                    sys.executable,
                    str(tdir / "tools" / "init_wizard.py"),
                    "--preset",
                    "unreal-cpp",
                    "--preset-file",
                    str(REPO_ROOT / "presets" / "unreal-cpp" / "triage_config.json"),
                    "--non-interactive",
                    "--dry-run",
                ],
                cwd=tdir,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(res_pf.returncode, 0, res_pf.stderr)
            self.assertIn("Selected preset : unreal-cpp", res_pf.stdout)

            # 2. Passing --preset after copying presets/unreal-cpp/triage_config.json
            (tdir / "presets" / "unreal-cpp").mkdir(parents=True)
            shutil.copy2(
                REPO_ROOT / "presets" / "unreal-cpp" / "triage_config.json",
                tdir / "presets" / "unreal-cpp" / "triage_config.json",
            )
            res_cp = subprocess.run(
                [
                    sys.executable,
                    str(tdir / "tools" / "init_wizard.py"),
                    "--preset",
                    "unreal-cpp",
                    "--non-interactive",
                    "--dry-run",
                ],
                cwd=tdir,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(res_cp.returncode, 0, res_cp.stderr)
            self.assertIn("Selected preset : unreal-cpp", res_cp.stdout)

    def test_unknown_preset_exits_1_with_hint(self) -> None:
        res = subprocess.run(
            [
                sys.executable,
                str(TOOLS_DIR / "init_wizard.py"),
                "--preset",
                "nonexistent-stack",
                "--non-interactive",
                "--dry-run",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(res.returncode, 1)
        self.assertIn("--preset-file", res.stderr)


if __name__ == "__main__":
    unittest.main()
