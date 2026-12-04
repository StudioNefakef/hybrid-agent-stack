"""Unit tests for tools/local_ollama_triage.py and repository configs/templates."""

from __future__ import annotations

import io
import json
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

import local_ollama_triage as triage  # noqa: E402


class TestConfigAndTemplates(unittest.TestCase):
    def test_all_shipped_json_files_parse_and_enforce_keep_alive_zero(self) -> None:
        triage_configs = [
            TOOLS_DIR / "triage_config.example.json",
            REPO_ROOT / "presets" / "unreal-cpp" / "triage_config.json",
            REPO_ROOT / "presets" / "godot-gdscript" / "triage_config.json",
            REPO_ROOT / "presets" / "web-fullstack" / "triage_config.json",
        ]
        for cfg_path in triage_configs:
            with self.subTest(config=str(cfg_path)):
                cfg = triage.load_config(cfg_path)
                self.assertEqual(cfg.get("keep_alive"), 0)
                self.assertIn("small", cfg["profiles"])
                self.assertIn("coder", cfg["profiles"])

        snippet_path = REPO_ROOT / "templates" / "mcp_config.snippet.json"
        snippet = json.loads(snippet_path.read_text(encoding="utf-8"))
        self.assertIn("notebooklm-mcp", snippet["mcpServers"])

    def test_rules_template_line_limit(self) -> None:
        rules_path = REPO_ROOT / "templates" / "RULES.template.md"
        lines = rules_path.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 100)


class TestInputGuardrails(unittest.TestCase):
    def test_log_filters_errors_and_caps_at_80_lines(self) -> None:
        raw_lines = [f"[info] compiling unit {i}" for i in range(50)]
        raw_lines.extend(f"Module.cpp({i}): error C2039: sample error" for i in range(120))
        processed, stats, warnings = triage.prepare_input("\n".join(raw_lines), "log")
        self.assertEqual(stats["original_lines"], 170)
        self.assertEqual(stats["processed_lines"], 80)
        self.assertTrue(stats["trimmed"])
        self.assertTrue(warnings)
        self.assertNotIn("[info]", processed)

    def test_log_falls_back_to_compact_tail_when_no_error_matches(self) -> None:
        raw_lines = [f"status step {i}" for i in range(120)]
        processed, stats, warnings = triage.prepare_input("\n".join(raw_lines), "log")
        kept = processed.splitlines()
        self.assertEqual(stats["processed_lines"], 15)
        self.assertEqual(kept[0], "status step 105")
        self.assertEqual(kept[-1], "status step 119")
        self.assertTrue(warnings)

    def test_clean_successful_build_skips_progress_and_stays_compact(self) -> None:
        raw_lines = [f"[{i}/144] Compile [x64] Module.MyGame.{i:03d}.cpp" for i in range(1, 145)]
        raw_lines.extend(
            [
                "    0 Warning(s)",
                "    0 Error(s)",
                "Total errors: 0",
                "Build succeeded.",
                "Time Elapsed 00:00:12.40",
            ]
        )
        processed, stats, warnings = triage.prepare_input("\n".join(raw_lines), "log")
        self.assertLessEqual(stats["processed_lines"], 15)
        self.assertEqual(processed.splitlines(), ["Build succeeded.", "Time Elapsed 00:00:12.40"])
        self.assertTrue(warnings)

    def test_refactor_warns_and_trims_above_250_lines(self) -> None:
        raw_lines = [f"int var_{i} = {i};" for i in range(310)]
        stderr_buf = io.StringIO()
        with mock.patch.object(sys, "stderr", stderr_buf):
            processed, stats, warnings = triage.prepare_input("\n".join(raw_lines), "refactor")
        self.assertEqual(stats["processed_lines"], 250)
        self.assertTrue(stats["trimmed"])
        self.assertTrue(warnings)
        self.assertIn("WARNING:", stderr_buf.getvalue())

    def test_log_preserves_late_errors_after_150_warnings(self) -> None:
        raw_lines = [f"LogCook: Warning: Missing asset #{i}" for i in range(150)]
        raw_lines.append("Source/Game/Inventory.cpp(42): error C2039: 'MarkDirty' missing")
        raw_lines.append("BUILD FAILED: AutomationTool exiting with ExitCode=6")
        processed, stats, warnings = triage.prepare_input("\n".join(raw_lines), "log")
        kept = processed.splitlines()
        self.assertEqual(stats["processed_lines"], 80)
        self.assertTrue(warnings)
        self.assertEqual(kept[-2], "Source/Game/Inventory.cpp(42): error C2039: 'MarkDirty' missing")
        self.assertEqual(kept[-1], "BUILD FAILED: AutomationTool exiting with ExitCode=6")

    def test_log_preserves_python_blender_traceback(self) -> None:
        raw_lines = [
            "Blender 4.2 startup complete",
            "Read blend: scene.blend",
            "Error: Python: Traceback (most recent call last):",
            '  File "/scripts/export_mesh.py", line 42, in execute',
            "    bone = armature.data.bones[bone_name]",
            "KeyError: 'missing_bone'",
            "Info: Done",
        ]
        processed, stats, _ = triage.prepare_input("\n".join(raw_lines), "log")
        self.assertEqual(stats["processed_lines"], 4)
        self.assertIn("Traceback (most recent call last):", processed)
        self.assertIn('File "/scripts/export_mesh.py", line 42, in execute', processed)
        self.assertIn("armature.data.bones[bone_name]", processed)
        self.assertIn("KeyError: 'missing_bone'", processed)
        self.assertNotIn("Blender 4.2 startup complete", processed)

    def test_diff_enforces_context_budget_and_warns(self) -> None:
        huge_diff = "\n".join(
            f"+    const int32 SampleValue{i:04d} = ComputeOffset(Index + {i});" for i in range(3003)
        )
        res = subprocess.run(
            [
                sys.executable,
                str(TOOLS_DIR / "local_ollama_triage.py"),
                "--config",
                str(TOOLS_DIR / "triage_config.example.json"),
                "--model",
                "small",
                "--task",
                "diff",
                "--input",
                "-",
                "--dry-run",
            ],
            input=huge_diff,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["input_stats"]["trimmed"])
        self.assertLessEqual(data["input_stats"]["processed_chars"], 16384)
        self.assertTrue(data["warnings"])
        self.assertIn("WARNING:", res.stderr)

    def test_log_keeps_first_and_last_errors_when_over_80(self) -> None:
        raw_lines = [f"Source/Module.cpp({i}): error C2001: sample error #{i}" for i in range(120)]
        processed, stats, warnings = triage.prepare_input("\n".join(raw_lines), "log")
        kept = processed.splitlines()
        self.assertEqual(stats["processed_lines"], 80)
        self.assertTrue(warnings)
        self.assertEqual(kept[0], "Source/Module.cpp(0): error C2001: sample error #0")
        self.assertEqual(kept[-1], "Source/Module.cpp(119): error C2001: sample error #119")

    def test_log_char_budget_preserves_first_error_and_build_failed(self) -> None:
        raw_lines = [
            f"D:/Builds/MyGame/Source/Module{i:02d}.cpp({i}): error C2039: {'X' * 340}"
            for i in range(79)
        ]
        raw_lines.append("BUILD FAILED: AutomationTool exiting with ExitCode=6")
        with mock.patch.object(sys, "stderr", io.StringIO()):
            processed, stats, warnings = triage.prepare_input(
                "\n".join(raw_lines),
                "log",
                max_input_chars=16384,
            )
        self.assertTrue(stats["trimmed"])
        self.assertTrue(warnings)
        self.assertLessEqual(len(processed), 16384)
        self.assertIn("Module00.cpp(0): error C2039:", processed)
        self.assertIn("BUILD FAILED: AutomationTool exiting with ExitCode=6", processed)

    def test_log_keeps_blender_location_and_skips_zero_diag_lines(self) -> None:
        raw_lines = [
            "    0 Warning(s)",
            "    0 Error(s)",
            "0 errors, 0 warnings",
            "Total errors: 0",
            "Summary: 0 warnings, 0 errors",
            "Cook finished with 0 errors and 0 warnings.",
            "Location: /scripts/export_mesh.py:42",
            "0 warnings, 2 errors",
            "error: 0 is not a valid pointer",
            "error: 0x80004005",
        ]
        processed, stats, _ = triage.prepare_input("\n".join(raw_lines), "log")
        self.assertEqual(stats["processed_lines"], 4)
        self.assertIn("Location: /scripts/export_mesh.py:42", processed)
        self.assertIn("0 warnings, 2 errors", processed)
        self.assertIn("error: 0 is not a valid pointer", processed)
        self.assertIn("error: 0x80004005", processed)
        self.assertNotIn("0 Warning(s)", processed)
        self.assertNotIn("Total errors: 0", processed)
        self.assertNotIn("Cook finished with 0 errors and 0 warnings.", processed)

    def test_config_max_input_chars_zero_disables_char_cap(self) -> None:
        base_cfg = json.loads((TOOLS_DIR / "triage_config.example.json").read_text(encoding="utf-8"))
        base_cfg["limits"]["max_input_chars"] = 0
        huge_diff = "\n".join(f"+    int line_{i:04d} = {i};" for i in range(1200))
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "custom_triage.json"
            cfg_path.write_text(json.dumps(base_cfg), encoding="utf-8")
            res = subprocess.run(
                [
                    sys.executable,
                    str(TOOLS_DIR / "local_ollama_triage.py"),
                    "--config",
                    str(cfg_path),
                    "--model",
                    "small",
                    "--task",
                    "diff",
                    "--input",
                    "-",
                    "--dry-run",
                ],
                input=huge_diff,
                text=True,
                capture_output=True,
                check=False,
            )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertFalse(data["input_stats"]["trimmed"])
        self.assertEqual(data["input_stats"]["processed_chars"], len(huge_diff))

    def test_filter_only_skips_gpu_checks_and_returns_filtered_lines(self) -> None:
        raw_log = "\n".join(
            [
                "[1/50] Compile Module.cpp",
                "Error: Python: Traceback (most recent call last):",
                '  File "addon.py", line 10, in run',
                "    obj.missing_attr()",
                "AttributeError: 'Object' object has no attribute 'missing_attr'",
            ]
        )
        out = io.StringIO()
        with (
            mock.patch.object(triage, "detect_gpu_busy", side_effect=AssertionError("should not probe GPU")),
            mock.patch.object(sys, "stdin", io.StringIO(raw_log)),
            mock.patch.object(
                sys,
                "argv",
                [
                    "local_ollama_triage.py",
                    "--config",
                    str(TOOLS_DIR / "triage_config.example.json"),
                    "--task",
                    "log",
                    "--input",
                    "-",
                    "--filter-only",
                ],
            ),
            redirect_stdout(out),
        ):
            rc = triage.main()
        self.assertEqual(rc, 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["execution_mode"], "filter_only")
        self.assertIn("AttributeError:", data["response"])
        self.assertNotIn("Compile Module.cpp", data["response"])


class TestVramAndRamGuards(unittest.TestCase):
    def test_subprocess_dry_run_enforces_keep_alive_zero(self) -> None:
        cfg_path = TOOLS_DIR / "triage_config.example.json"
        res = subprocess.run(
            [
                sys.executable,
                str(TOOLS_DIR / "local_ollama_triage.py"),
                "--config",
                str(cfg_path),
                "--model",
                "small",
                "--task",
                "summary",
                "--dry-run",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["payload"]["keep_alive"], 0)
        self.assertIs(data["payload"]["stream"], False)

    def _run_main_with_args(self, argv: list[str]) -> tuple[int, dict[str, object]]:
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["local_ollama_triage.py", *argv]), redirect_stdout(out):
            rc = triage.main()
        return rc, json.loads(out.getvalue())

    def test_gpu_busy_without_cpu_fallback_exits_2(self) -> None:
        cfg = str(TOOLS_DIR / "triage_config.example.json")
        with (
            mock.patch.object(triage, "detect_gpu_busy", return_value=["UnrealEditor"]),
            mock.patch.object(triage, "get_memory_info_gb", return_value={"free_ram_gb": 16.0, "total_ram_gb": 32.0}),
        ):
            rc, data = self._run_main_with_args(["--config", cfg, "--model", "small", "--task", "summary"])
        self.assertEqual(rc, 2)
        self.assertEqual(data["status"], "gpu_busy")
        self.assertEqual(data["active_processes"], ["UnrealEditor"])

    def test_gpu_busy_with_cpu_fallback_insufficient_ram_exits_3(self) -> None:
        cfg = str(TOOLS_DIR / "triage_config.example.json")
        with (
            mock.patch.object(triage, "detect_gpu_busy", return_value=["blender"]),
            mock.patch.object(triage, "get_memory_info_gb", return_value={"free_ram_gb": 3.5, "total_ram_gb": 16.0}),
        ):
            rc, data = self._run_main_with_args(
                ["--config", cfg, "--model", "small", "--task", "summary", "--cpu-fallback"]
            )
        self.assertEqual(rc, 3)
        self.assertEqual(data["status"], "ram_insufficient")

    def test_gpu_busy_with_cpu_fallback_and_enough_ram_sets_num_gpu_zero(self) -> None:
        cfg = str(TOOLS_DIR / "triage_config.example.json")
        with (
            mock.patch.object(triage, "detect_gpu_busy", return_value=["blender"]),
            mock.patch.object(triage, "get_memory_info_gb", return_value={"free_ram_gb": 18.0, "total_ram_gb": 32.0}),
        ):
            rc, data = self._run_main_with_args(
                ["--config", cfg, "--model", "small", "--task", "summary", "--cpu-fallback", "--dry-run"]
            )
        self.assertEqual(rc, 0)
        self.assertEqual(data["execution_mode"], "cpu_fallback")
        self.assertEqual(data["payload"]["options"]["num_gpu"], 0)
        self.assertEqual(data["payload"]["keep_alive"], 0)


if __name__ == "__main__":
    unittest.main()
