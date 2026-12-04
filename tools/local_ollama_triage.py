#!/usr/bin/env python3
"""VRAM & RAM safe local Ollama triage runner (pure Python 3 stdlib)."""

from __future__ import annotations

import argparse
import csv
import ctypes
import io
import json
import os
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TASK_DIRECTIVES: dict[str, str] = {
    "log": (
        "Analyze the compiler, build, or runtime log lines below. "
        "List root causes, file/line references, and minimal next fixes concisely."
    ),
    "diff": (
        "Review the code diff below for defects, rule violations, and missing guards. "
        "Respond concisely."
    ),
    "json": (
        "Validate, normalize, or transform the structured JSON/data below cleanly "
        "without inventing fields."
    ),
    "summary": (
        "Summarize the provided context concisely with key technical facts, "
        "constraints, and open items."
    ),
    "refactor": (
        "Perform an isolated single-file refactor or helper function update following "
        "the instruction. Output clean, complete code for the target scope only."
    ),
}

TRACEBACK_START_RE = re.compile(r"(?i)Traceback \(most recent call last\):")
TRACEBACK_FRAME_RE = re.compile(r'^\s+File\s+"[^"]+",\s+line\s+\d+')
PY_EXCEPTION_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)\b\s*:")
BLENDER_LOCATION_RE = re.compile(r"^\s*Location:\s+\S+:\d+")
PROGRESS_LINE_RE = re.compile(r"^\s*\[\d+/\d+\]\s+")
ZERO_DIAG_TOKEN_RE = re.compile(
    r"(?i)\b0\s+(?:warning|error)(?:\(s\)|s\b|\b)|"
    r"\b(?:warning|error)(?:\(s\)|s)?\s*[:=]\s*0(?=$|\s*[,;.)\]/])"
)

ERROR_PRIORITY_RE = re.compile(
    r"(?i)\b(errors?|fatal|failed|exception|unresolved|assert|ensure|traceback|"
    r"segmentation fault|access violation)\b|"
    r"\b(C\d{4}|LNK\d{4}|MSB\d{4}|E\d{4}|TS\d{4})\b|"
    r"\b[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)\b\s*:|"
    r"^\s*Location:\s+\S+:\d+"
)
LOG_FILTER_RE = re.compile(
    r"(?i)\b(errors?|warnings?|warn|fatal|failed|exception|unresolved|assert|ensure|traceback|"
    r"segmentation fault|access violation)\b|"
    r"\b(C\d{4}|LNK\d{4}|MSB\d{4}|E\d{4}|TS\d{4})\b|"
    r"\b[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)\b\s*:|"
    r"^\s*Location:\s+\S+:\d+"
)

DEFAULT_MAX_LOG_LINES = 80
DEFAULT_NO_MATCH_TAIL_LINES = 15
DEFAULT_MAX_REFACTOR_LINES = 250
CHARS_PER_TOKEN_BUDGET = 2.0


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _configure_stdio() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _print_json(data: dict[str, Any]) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def resolve_config_path(config_arg: str | None) -> Path:
    """Resolve explicit --config or default tools/triage_config.json -> example fallback."""
    if config_arg:
        return Path(config_arg).expanduser().resolve()
    script_dir = Path(__file__).resolve().parent
    local_cfg = script_dir / "triage_config.json"
    if local_cfg.is_file():
        return local_cfg
    return script_dir / "triage_config.example.json"


def load_config(config_path: Path) -> dict[str, Any]:
    """Load and validate JSON triage configuration."""
    if not config_path.is_file():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict) or not data["profiles"]:
        raise ValueError(f"Invalid triage config (missing non-empty 'profiles'): {config_path}")
    return data


def _read_linux_meminfo_gb() -> dict[str, float]:
    mem_total_kb = 0
    mem_avail_kb = 0
    mem_free_kb = 0
    buffers_kb = 0
    cached_kb = 0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) < 2:
                    continue
                key = parts[0].rstrip(":")
                try:
                    val_kb = int(parts[1])
                except ValueError:
                    continue
                if key == "MemTotal":
                    mem_total_kb = val_kb
                elif key == "MemAvailable":
                    mem_avail_kb = val_kb
                elif key == "MemFree":
                    mem_free_kb = val_kb
                elif key == "Buffers":
                    buffers_kb = val_kb
                elif key == "Cached":
                    cached_kb = val_kb
    except OSError:
        return {"free_ram_gb": 0.0, "total_ram_gb": 0.0}

    avail_kb = mem_avail_kb if mem_avail_kb > 0 else (mem_free_kb + buffers_kb + cached_kb)
    kb_per_gib = float(1024**2)
    return {
        "free_ram_gb": round(avail_kb / kb_per_gib, 2),
        "total_ram_gb": round(mem_total_kb / kb_per_gib, 2),
    }


def _read_macos_mem_gb() -> dict[str, float]:
    gib = float(1024**3)
    total_gb = 0.0
    free_gb = 0.0
    try:
        res_total = subprocess.run(
            ["sysctl", "-n", "hw.memsize"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if res_total.returncode == 0:
            total_bytes = int((res_total.stdout or "0").strip())
            total_gb = round(total_bytes / gib, 2)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass

    try:
        res_vm = subprocess.run(
            ["vm_stat"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if res_vm.returncode == 0:
            out = res_vm.stdout or ""
            page_size = 4096
            ps_match = re.search(r"page size of (\d+) bytes", out)
            if ps_match:
                page_size = int(ps_match.group(1))
            avail_pages = 0
            for label in ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"):
                m = re.search(rf"{re.escape(label)}:\s+(\d+)\.", out)
                if m:
                    avail_pages += int(m.group(1))
            free_gb = round((avail_pages * page_size) / gib, 2)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass

    return {"free_ram_gb": free_gb, "total_ram_gb": total_gb}


def get_memory_info_gb() -> dict[str, float]:
    """Read free and total physical RAM in GiB across Windows, Linux, and macOS."""
    if sys.platform == "win32" and hasattr(ctypes, "windll"):
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            gib = float(1024**3)
            return {
                "free_ram_gb": round(stat.ullAvailPhys / gib, 2),
                "total_ram_gb": round(stat.ullTotalPhys / gib, 2),
            }
        return {"free_ram_gb": 0.0, "total_ram_gb": 0.0}
    if sys.platform.startswith("linux"):
        return _read_linux_meminfo_gb()
    if sys.platform == "darwin":
        return _read_macos_mem_gb()
    return {"free_ram_gb": 0.0, "total_ram_gb": 0.0}


def _normalize_proc_key(name: str) -> str:
    cleaned = Path(name.strip()).name.lower()
    if cleaned.endswith(".exe"):
        cleaned = cleaned[:-4]
    return cleaned


def _check_tcp_port(host: str, port: int, timeout: float = 0.15) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _detect_windows_gpu_processes(
    watched_map: dict[str, str],
    keywords: list[str],
    port_matched_names: set[str],
) -> list[str]:
    active: list[str] = []
    seen: set[str] = set()

    try:
        res = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        reader = csv.reader(io.StringIO(res.stdout or ""))
        for row in reader:
            if not row:
                continue
            raw_img = row[0].strip()
            key = _normalize_proc_key(raw_img)
            if key in watched_map and raw_img not in seen:
                seen.add(raw_img)
                active.append(raw_img)
    except (OSError, subprocess.SubprocessError):
        pass

    remaining_kw = [kw for kw in keywords if kw.lower() not in port_matched_names]
    if remaining_kw:
        ps_cmd = '(Get-CimInstance Win32_Process -Filter "Name=\'python.exe\'").CommandLine'
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            cmdline_blob = (res.stdout or "").lower()
            for kw in remaining_kw:
                if kw.lower() in cmdline_blob:
                    label = f"{kw} (python.exe)"
                    if label not in seen:
                        seen.add(label)
                        active.append(label)
        except (OSError, subprocess.SubprocessError):
            pass

    return active


def _detect_posix_gpu_processes(
    watched_map: dict[str, str],
    keywords: list[str],
    port_matched_names: set[str],
) -> list[str]:
    active: list[str] = []
    seen: set[str] = set()
    remaining_kw = [kw for kw in keywords if kw.lower() not in port_matched_names]

    try:
        res = subprocess.run(
            ["ps", "-eo", "comm=,args="],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        for line in (res.stdout or "").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split(None, 1)
            comm = parts[0]
            args = parts[1] if len(parts) > 1 else comm
            key = _normalize_proc_key(comm)
            if key in watched_map:
                label = watched_map[key]
                if label not in seen:
                    seen.add(label)
                    active.append(label)
            args_lower = args.lower()
            for kw in remaining_kw:
                if kw.lower() in args_lower and "local_ollama_triage" not in args_lower:
                    label = f"{kw} ({Path(comm).name})"
                    if label not in seen:
                        seen.add(label)
                        active.append(label)
    except (OSError, subprocess.SubprocessError):
        pass

    return active


def detect_gpu_busy(config: dict[str, Any]) -> list[str]:
    """Detect configured GPU-heavy processes and active GPU service ports."""
    watched_raw = config.get("gpu_heavy_processes", [])
    watched_map: dict[str, str] = {}
    for entry in watched_raw:
        if isinstance(entry, str) and entry.strip():
            watched_map[_normalize_proc_key(entry)] = entry.strip()

    keywords = [
        kw.strip()
        for kw in config.get("gpu_busy_cmdline_keywords", [])
        if isinstance(kw, str) and kw.strip()
    ]

    port_hits: list[str] = []
    port_matched_names: set[str] = set()
    for item in config.get("gpu_busy_ports", []):
        if not isinstance(item, dict):
            continue
        host = str(item.get("host", "127.0.0.1"))
        try:
            port = int(item.get("port", 0))
        except (TypeError, ValueError):
            continue
        name = str(item.get("name", f"port-{port}")).strip()
        if port > 0 and _check_tcp_port(host, port):
            port_hits.append(f"{name} ({host}:{port})")
            port_matched_names.add(name.lower())

    if sys.platform == "win32":
        proc_hits = _detect_windows_gpu_processes(watched_map, keywords, port_matched_names)
    else:
        proc_hits = _detect_posix_gpu_processes(watched_map, keywords, port_matched_names)

    return proc_hits + port_hits


def load_raw_input(input_arg: str | None) -> tuple[str, str]:
    """Load input text from a file path, '-' (stdin), or empty if omitted."""
    if input_arg is None:
        return "", "none"
    if input_arg == "-":
        return sys.stdin.read(), "stdin"
    p = Path(input_arg)
    if not p.is_file():
        raise FileNotFoundError(f"Input file not found: {input_arg}")
    return p.read_text(encoding="utf-8", errors="replace"), str(p)


def _is_zero_diag_summary(line: str) -> bool:
    """Return True when a line only reports zero errors/warnings and no other diagnostic."""
    if not ZERO_DIAG_TOKEN_RE.search(line):
        return False
    stripped = ZERO_DIAG_TOKEN_RE.sub("", line)
    return not LOG_FILTER_RE.search(stripped)


def _filter_log_lines(
    lines: list[str],
    max_log_lines: int,
    no_match_tail_lines: int = DEFAULT_NO_MATCH_TAIL_LINES,
) -> tuple[list[str], list[str]]:
    """Filter log lines, preserving Python/Blender tracebacks and head+tail errors."""
    priority_indices: list[int] = []
    secondary_indices: list[int] = []
    warnings: list[str] = []

    in_traceback = False
    expect_code_line = False

    for idx, ln in enumerate(lines):
        if TRACEBACK_START_RE.search(ln):
            in_traceback = True
            expect_code_line = False
            priority_indices.append(idx)
            continue

        if in_traceback:
            if TRACEBACK_FRAME_RE.match(ln):
                priority_indices.append(idx)
                expect_code_line = True
                continue
            if expect_code_line and ln.startswith((" ", "\t")) and ln.strip():
                priority_indices.append(idx)
                expect_code_line = False
                continue
            expect_code_line = False
            if ln.startswith((" ", "\t")) and ln.strip():
                priority_indices.append(idx)
                continue
            if PY_EXCEPTION_RE.search(ln):
                priority_indices.append(idx)
                in_traceback = False
                continue
            in_traceback = False

        if _is_zero_diag_summary(ln):
            continue
        if ERROR_PRIORITY_RE.search(ln) or BLENDER_LOCATION_RE.match(ln):
            priority_indices.append(idx)
        elif LOG_FILTER_RE.search(ln):
            secondary_indices.append(idx)

    total_matched = len(priority_indices) + len(secondary_indices)
    if total_matched > 0:
        if total_matched <= max_log_lines:
            chosen_indices = sorted(set(priority_indices) | set(secondary_indices))
        elif len(priority_indices) > max_log_lines:
            # Keep initial root-cause errors (head) and final cascading/exit errors (tail).
            head_count = max(1, max_log_lines // 4)
            tail_count = max_log_lines - head_count
            kept_priority = priority_indices[:head_count] + (
                priority_indices[-tail_count:] if tail_count > 0 else []
            )
            chosen_indices = sorted(set(kept_priority))
            warnings.append(
                f"Log matched {total_matched} diagnostic lines (max {max_log_lines}); "
                f"kept first {head_count} and last {tail_count} error/traceback line(s)."
            )
        else:
            kept_priority = list(priority_indices)
            remaining = max_log_lines - len(kept_priority)
            kept_secondary = secondary_indices[-remaining:] if remaining > 0 else []
            chosen_indices = sorted(set(kept_priority) | set(kept_secondary))
            warnings.append(
                f"Log matched {total_matched} diagnostic lines (max {max_log_lines}); "
                f"kept {len(kept_priority)} error/traceback line(s) and {len(kept_secondary)} recent warning(s)."
            )
        return [lines[i] for i in chosen_indices], warnings

    fallback_cap = min(max_log_lines, max(1, no_match_tail_lines))
    non_empty = [ln for ln in lines if ln.strip()]
    meaningful = [
        ln
        for ln in non_empty
        if not PROGRESS_LINE_RE.match(ln) and not _is_zero_diag_summary(ln)
    ]
    pool = meaningful if meaningful else non_empty
    kept = pool[-fallback_cap:]
    if len(pool) > fallback_cap or len(meaningful) < len(non_empty):
        warnings.append(
            f"No explicit error/warning lines matched; kept last {len(kept)} non-progress line(s)."
        )
    return kept, warnings


def _trim_to_char_budget(text: str, max_chars: int, preserve_tail: bool = False) -> str:
    """Trim text to max_chars; preserve head+tail for logs or head for diffs/summaries."""
    if len(text) <= max_chars:
        return text

    if preserve_tail:
        marker = "\n... [trimmed to fit context budget] ...\n"
        if max_chars <= len(marker) + 32:
            tail = text[-max_chars:]
            first_nl = tail.find("\n")
            if 0 <= first_nl <= max_chars // 2:
                return tail[first_nl + 1 :]
            return tail
        budget = max_chars - len(marker)
        head_budget = max(1, budget // 4)
        tail_budget = budget - head_budget
        head = text[:head_budget]
        last_nl = head.rfind("\n")
        if last_nl >= head_budget // 2:
            head = head[:last_nl]
        tail = text[-tail_budget:]
        first_nl = tail.find("\n")
        if 0 <= first_nl <= tail_budget // 2:
            tail = tail[first_nl + 1 :]
        return f"{head}{marker}{tail}"

    snippet = text[:max_chars]
    last_nl = snippet.rfind("\n")
    if last_nl >= max_chars // 2:
        return snippet[:last_nl]
    return snippet


def prepare_input(
    raw_text: str,
    task: str,
    max_log_lines: int = DEFAULT_MAX_LOG_LINES,
    max_refactor_lines: int = DEFAULT_MAX_REFACTOR_LINES,
    max_input_chars: int | None = None,
    no_match_tail_lines: int = DEFAULT_NO_MATCH_TAIL_LINES,
) -> tuple[str, dict[str, Any], list[str]]:
    """Apply task-specific input guardrails (log filtering, refactor caps, and char budget)."""
    lines = raw_text.splitlines()
    original_lines = len(lines)
    original_chars = len(raw_text)
    warnings: list[str] = []

    if task == "log":
        kept, log_warnings = _filter_log_lines(
            lines,
            max_log_lines,
            no_match_tail_lines=no_match_tail_lines,
        )
        warnings.extend(log_warnings)
        processed = "\n".join(kept)
    elif task == "refactor":
        if original_lines > max_refactor_lines:
            msg = (
                f"WARNING: --task refactor input has {original_lines} lines "
                f"(max {max_refactor_lines}); trimming to first {max_refactor_lines} lines."
            )
            warnings.append(msg)
            print(msg, file=sys.stderr)
            processed = "\n".join(lines[:max_refactor_lines])
        else:
            processed = raw_text
    else:
        processed = raw_text

    if max_input_chars and max_input_chars > 0 and len(processed) > max_input_chars:
        pre_chars = len(processed)
        processed = _trim_to_char_budget(
            processed,
            max_input_chars,
            preserve_tail=(task == "log"),
        )
        msg = (
            f"WARNING: --task {task} input ({pre_chars} chars, ~{pre_chars // 4} est tokens) "
            f"exceeded context budget ({max_input_chars} chars); trimmed to {len(processed)} chars."
        )
        warnings.append(msg)
        print(msg, file=sys.stderr)

    processed_lines = len(processed.splitlines()) if processed else 0
    processed_chars = len(processed)
    stats = {
        "original_lines": original_lines,
        "processed_lines": processed_lines,
        "original_chars": original_chars,
        "processed_chars": processed_chars,
        "est_tokens_before": original_chars // 4,
        "est_tokens_after": processed_chars // 4,
        "trimmed": processed_lines < original_lines or processed_chars < original_chars,
    }
    return processed, stats, warnings


def build_prompt(task: str, user_prompt: str, processed_input: str) -> str:
    directive = TASK_DIRECTIVES[task]
    parts = [f"[TASK: {task.upper()}]\n{directive}"]
    if user_prompt.strip():
        parts.append(f"[INSTRUCTION]\n{user_prompt.strip()}")
    if processed_input.strip():
        parts.append(f"[INPUT]\n{processed_input}")
    return "\n\n".join(parts)


def call_ollama_generate(endpoint: str, payload: dict[str, Any], timeout: int) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="VRAM & RAM safe local Ollama triage runner (pure Python stdlib)."
    )
    ap.add_argument(
        "--config",
        default=None,
        help="Path to triage config JSON (defaults to tools/triage_config.json or triage_config.example.json)",
    )
    ap.add_argument(
        "--model",
        default=None,
        help="Profile key from config['profiles'] (e.g. 'small' or 'coder')",
    )
    ap.add_argument(
        "--task",
        choices=["log", "diff", "json", "summary", "refactor"],
        default="summary",
        help="Triage task type",
    )
    ap.add_argument(
        "--input",
        default=None,
        help="Input file path or '-' for stdin (optional when --dry-run)",
    )
    ap.add_argument("--prompt", default="", help="Short instruction for the model")
    ap.add_argument(
        "--cpu-fallback",
        action="store_true",
        help="Run on CPU (num_gpu=0) if GPU is busy and sufficient free RAM is available",
    )
    ap.add_argument(
        "--filter-only",
        action="store_true",
        help="Apply local filtering/guardrails and return JSON without GPU checks or calling Ollama",
    )
    ap.add_argument(
        "--max-chars",
        type=int,
        default=None,
        help="Override max input character budget (0 disables char cap)",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect GPU/RAM, trim input, and print JSON payload without calling Ollama",
    )
    ap.add_argument(
        "--ollama-url",
        default=None,
        help="Override Ollama base URL from config",
    )
    ap.add_argument(
        "--timeout",
        type=int,
        default=None,
        help="Override HTTP request timeout in seconds",
    )
    return ap.parse_args()


def main() -> int:
    _configure_stdio()
    args = parse_args()

    try:
        config_path = resolve_config_path(args.config)
        config = load_config(config_path)
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError) as exc:
        _print_json({"status": "config_error", "error": str(exc)})
        return 1

    profiles: dict[str, Any] = config["profiles"]
    profile_key = args.model or str(config.get("default_profile") or next(iter(profiles)))
    if profile_key not in profiles:
        _print_json(
            {
                "status": "config_error",
                "error": f"Unknown model profile '{profile_key}'. Available: {sorted(profiles.keys())}",
            }
        )
        return 1

    profile = profiles[profile_key]
    ollama_url = str(args.ollama_url or config.get("ollama_url", "http://127.0.0.1:11434")).rstrip("/")
    timeout = int(args.timeout or config.get("request_timeout_sec", 300))
    limits = config.get("limits", {})
    max_log_lines = int(limits.get("max_log_lines", DEFAULT_MAX_LOG_LINES))
    no_match_tail_lines = int(limits.get("no_match_tail_lines", DEFAULT_NO_MATCH_TAIL_LINES))
    max_refactor_lines = int(limits.get("max_refactor_lines", DEFAULT_MAX_REFACTOR_LINES))
    num_ctx = int(profile.get("num_ctx", 8192))

    if args.max_chars is not None:
        max_input_chars: int | None = args.max_chars if args.max_chars > 0 else None
    elif "max_input_chars" in limits and limits["max_input_chars"] is not None:
        cfg_max_chars = int(limits["max_input_chars"])
        max_input_chars = cfg_max_chars if cfg_max_chars > 0 else None
    elif args.filter_only:
        max_input_chars = None
    else:
        max_input_chars = int(num_ctx * CHARS_PER_TOKEN_BUDGET)

    try:
        raw_text, input_source = load_raw_input(args.input)
    except (FileNotFoundError, OSError) as exc:
        _print_json({"status": "error", "error": str(exc)})
        return 1

    processed_input, input_stats, warnings = prepare_input(
        raw_text,
        args.task,
        max_log_lines=max_log_lines,
        max_refactor_lines=max_refactor_lines,
        max_input_chars=max_input_chars,
        no_match_tail_lines=no_match_tail_lines,
    )
    input_stats["source"] = input_source

    if args.filter_only:
        _print_json(
            {
                "status": "ok",
                "execution_mode": "filter_only",
                "task": args.task,
                "config_path": str(config_path),
                "input_stats": input_stats,
                "warnings": warnings,
                "response": processed_input,
            }
        )
        return 0

    active_processes = detect_gpu_busy(config)
    mem = get_memory_info_gb()
    min_free_ram_gb = float(profile.get("min_free_ram_gb", 8.0))

    options: dict[str, Any] = {
        "num_ctx": num_ctx,
        "temperature": float(profile.get("temperature", 0.1)),
    }
    execution_mode = "gpu"
    endpoint = f"{ollama_url}/api/generate"

    def _build_payload(opts: dict[str, Any]) -> dict[str, Any]:
        # Always enforce keep_alive=0 and stream=False regardless of config overrides.
        return {
            "model": str(profile["model"]),
            "prompt": build_prompt(args.task, args.prompt, processed_input),
            "keep_alive": 0,
            "stream": False,
            "options": opts,
        }

    if active_processes:
        if not args.cpu_fallback:
            if args.dry_run:
                _print_json(
                    {
                        "status": "dry_run_gpu_busy",
                        "would_exit_code": 2,
                        "profile": profile_key,
                        "config_path": str(config_path),
                        "active_processes": active_processes,
                        "free_ram_gb": mem["free_ram_gb"],
                        "total_ram_gb": mem["total_ram_gb"],
                        "action": "defer_to_cloud_or_retry_with_cpu_fallback",
                        "input_stats": input_stats,
                        "warnings": warnings,
                        "endpoint": endpoint,
                        "payload": _build_payload(options),
                    }
                )
                return 0
            _print_json(
                {
                    "status": "gpu_busy",
                    "active_processes": active_processes,
                    "free_ram_gb": mem["free_ram_gb"],
                    "total_ram_gb": mem["total_ram_gb"],
                    "action": "defer_to_cloud_or_retry_with_cpu_fallback",
                }
            )
            return 2

        if mem["free_ram_gb"] < min_free_ram_gb:
            if args.dry_run:
                cpu_opts = dict(options)
                cpu_opts["num_gpu"] = 0
                _print_json(
                    {
                        "status": "dry_run_ram_insufficient",
                        "would_exit_code": 3,
                        "profile": profile_key,
                        "config_path": str(config_path),
                        "active_processes": active_processes,
                        "free_ram_gb": mem["free_ram_gb"],
                        "required_ram_gb": min_free_ram_gb,
                        "action": "defer_to_cloud",
                        "input_stats": input_stats,
                        "warnings": warnings,
                        "endpoint": endpoint,
                        "payload": _build_payload(cpu_opts),
                    }
                )
                return 0
            _print_json(
                {
                    "status": "ram_insufficient",
                    "active_processes": active_processes,
                    "free_ram_gb": mem["free_ram_gb"],
                    "required_ram_gb": min_free_ram_gb,
                    "action": "defer_to_cloud",
                }
            )
            return 3

        options["num_gpu"] = 0
        execution_mode = "cpu_fallback"

    payload = _build_payload(options)

    if args.dry_run:
        _print_json(
            {
                "status": "dry_run",
                "profile": profile_key,
                "execution_mode": execution_mode,
                "config_path": str(config_path),
                "active_processes": active_processes,
                "free_ram_gb": mem["free_ram_gb"],
                "total_ram_gb": mem["total_ram_gb"],
                "input_stats": input_stats,
                "warnings": warnings,
                "endpoint": endpoint,
                "payload": payload,
            }
        )
        return 0

    try:
        result = call_ollama_generate(endpoint, payload, timeout)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        _print_json(
            {
                "status": "ollama_error",
                "endpoint": endpoint,
                "model": profile["model"],
                "error": str(exc),
                "action": "defer_to_cloud",
            }
        )
        return 1

    _print_json(
        {
            "status": "ok",
            "profile": profile_key,
            "execution_mode": execution_mode,
            "model": profile["model"],
            "active_processes": active_processes,
            "free_ram_gb": mem["free_ram_gb"],
            "input_stats": input_stats,
            "warnings": warnings,
            "prompt_eval_count": result.get("prompt_eval_count"),
            "eval_count": result.get("eval_count"),
            "response": result.get("response", ""),
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
