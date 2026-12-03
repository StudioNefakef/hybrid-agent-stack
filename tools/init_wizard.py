#!/usr/bin/env python3
"""Interactive and CI-friendly setup wizard for tools/triage_config.json (stdlib only)."""

from __future__ import annotations

import argparse
import copy
import json
import platform
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from local_ollama_triage import get_memory_info_gb  # noqa: E402


def fetch_ollama_models(ollama_url: str, timeout: float = 2.5) -> tuple[bool, list[str], str | None]:
    """Query Ollama /api/tags and return (reachable, model_names, error_message)."""
    endpoint = f"{ollama_url.rstrip('/')}/api/tags"
    try:
        req = urllib.request.Request(endpoint, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = [
            str(item.get("name", "")).strip()
            for item in data.get("models", [])
            if isinstance(item, dict) and item.get("name")
        ]
        return True, models, None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return False, [], str(exc)


def discover_presets() -> dict[str, Path]:
    """Return available preset configs mapped by preset name."""
    presets: dict[str, Path] = {}
    example_cfg = TOOLS_DIR / "triage_config.example.json"
    if example_cfg.is_file():
        presets["generic"] = example_cfg

    for presets_dir in (REPO_ROOT / "presets", TOOLS_DIR / "presets"):
        if presets_dir.is_dir():
            for child in sorted(presets_dir.iterdir()):
                cfg = child / "triage_config.json"
                if child.is_dir() and cfg.is_file() and child.name not in presets:
                    presets[child.name] = cfg
    return presets


def pick_best_installed_model(
    installed: list[str],
    preferred_default: str,
    role: str,
) -> str:
    """Choose a sensible installed model for 'small' or 'coder' if exact match is absent."""
    if not installed:
        return preferred_default
    if preferred_default in installed:
        return preferred_default

    if role == "coder":
        coder_hints = ("qwen2.5-coder", "deepseek-coder", "codellama", "coder", "14b", "7b")
        for hint in coder_hints:
            for name in installed:
                if hint in name.lower():
                    return name
    else:
        small_hints = ("llama3.1:8b", "llama3.2", "qwen2.5:7b", "mistral", "8b", "7b", "3b")
        for hint in small_hints:
            for name in installed:
                if hint in name.lower():
                    return name

    return installed[0]


def _prompt_choice(label: str, options: list[str], default: str) -> str:
    print(f"\n{label}")
    for idx, opt in enumerate(options, start=1):
        marker = " (default)" if opt == default else ""
        print(f"  {idx}. {opt}{marker}")
    raw = input(f"Select [1-{len(options)}] or press Enter for '{default}': ").strip()
    if not raw:
        return default
    if raw.isdigit():
        pos = int(raw)
        if 1 <= pos <= len(options):
            return options[pos - 1]
    if raw in options:
        return raw
    print(f"Unrecognized selection '{raw}'; using '{default}'.")
    return default


def _prompt_model(role: str, installed: list[str], suggested: str) -> str:
    if installed:
        print(f"\nInstalled Ollama models: {', '.join(installed)}")
    else:
        print(f"\nOllama offline or no models installed. Suggested {role} model: {suggested}")
    raw = input(f"Enter '{role}' model name [Enter for '{suggested}']: ").strip()
    return raw or suggested


def build_config(
    base_cfg: dict[str, Any],
    ollama_url: str,
    small_model: str,
    coder_model: str,
    extra_processes: list[str],
) -> dict[str, Any]:
    """Create final config dictionary with keep_alive=0 enforced."""
    cfg = copy.deepcopy(base_cfg)
    cfg["ollama_url"] = ollama_url.rstrip("/")
    cfg["keep_alive"] = 0

    profiles = cfg.setdefault("profiles", {})
    small_prof = profiles.setdefault("small", {"num_ctx": 8192, "temperature": 0.1, "min_free_ram_gb": 7.0})
    coder_prof = profiles.setdefault("coder", {"num_ctx": 32768, "temperature": 0.1, "min_free_ram_gb": 14.0})
    small_prof["model"] = small_model
    coder_prof["model"] = coder_model

    if extra_processes:
        existing = [str(p) for p in cfg.get("gpu_heavy_processes", [])]
        existing_lower = {p.lower() for p in existing}
        for proc in extra_processes:
            if proc.strip() and proc.strip().lower() not in existing_lower:
                existing.append(proc.strip())
                existing_lower.add(proc.strip().lower())
        cfg["gpu_heavy_processes"] = existing

    return cfg


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Setup wizard for Hybrid Agent Stack local Ollama triage configuration."
    )
    ap.add_argument(
        "--preset",
        default=None,
        help="Preset name (e.g. generic, unreal-cpp, godot-gdscript, web-fullstack)",
    )
    ap.add_argument(
        "--preset-file",
        default=None,
        help="Explicit path to a preset triage_config.json file (works without a local presets/ dir)",
    )
    ap.add_argument("--small-model", default=None, help="Override small triage model name")
    ap.add_argument("--coder-model", default=None, help="Override coder triage model name")
    ap.add_argument(
        "--ollama-url",
        default="http://127.0.0.1:11434",
        help="Ollama API base URL (default http://127.0.0.1:11434)",
    )
    ap.add_argument(
        "--output",
        default=str(TOOLS_DIR / "triage_config.json"),
        help="Output config path (default tools/triage_config.json)",
    )
    ap.add_argument(
        "--non-interactive",
        action="store_true",
        help="Run without prompting using detected defaults or --preset flags",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview generated configuration without writing to disk",
    )
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    presets = discover_presets()
    if not presets:
        print("ERROR: No preset or triage_config.example.json found.", file=sys.stderr)
        return 1

    mem = get_memory_info_gb()
    reachable, installed_models, ollama_err = fetch_ollama_models(args.ollama_url)

    print("=== Hybrid Agent Stack Setup Wizard ===")
    print(f"OS           : {platform.system()} ({platform.release()})")
    print(f"System RAM   : {mem['free_ram_gb']} GiB free / {mem['total_ram_gb']} GiB total")
    if reachable:
        print(f"Ollama API   : reachable at {args.ollama_url} ({len(installed_models)} model(s) found)")
    else:
        print(f"Ollama API   : unreachable at {args.ollama_url} ({ollama_err})")

    preset_names = list(presets.keys())
    default_preset = args.preset if args.preset in presets else ("generic" if "generic" in presets else preset_names[0])

    if args.preset_file:
        preset_path = Path(args.preset_file).expanduser().resolve()
        if not preset_path.is_file():
            print(f"ERROR: Preset file not found: {preset_path}", file=sys.stderr)
            return 1
        chosen_preset = args.preset or preset_path.parent.name
        chosen_preset_path = preset_path
    else:
        if args.preset and args.preset not in presets:
            print(
                f"ERROR: Unknown preset '{args.preset}'. Available: {', '.join(preset_names)}. "
                "Copy presets/<name>/triage_config.json into your project or pass --preset-file <path>.",
                file=sys.stderr,
            )
            return 1

        if args.non_interactive:
            chosen_preset = default_preset
        else:
            chosen_preset = _prompt_choice("Available presets:", preset_names, default_preset)
        chosen_preset_path = presets[chosen_preset]

    base_cfg = json.loads(chosen_preset_path.read_text(encoding="utf-8"))
    profiles = base_cfg.get("profiles", {})
    preset_small = str(profiles.get("small", {}).get("model", "llama3.1:8b"))
    preset_coder = str(profiles.get("coder", {}).get("model", "qwen2.5-coder:14b"))

    suggested_small = args.small_model or pick_best_installed_model(installed_models, preset_small, "small")
    suggested_coder = args.coder_model or pick_best_installed_model(installed_models, preset_coder, "coder")

    extra_processes: list[str] = []
    if args.non_interactive:
        small_model = suggested_small
        coder_model = suggested_coder
    else:
        small_model = _prompt_model("small", installed_models, suggested_small)
        coder_model = _prompt_model("coder", installed_models, suggested_coder)
        extra_raw = input(
            "\nExtra GPU-heavy process names to guard (comma-separated, or Enter to skip): "
        ).strip()
        if extra_raw:
            extra_processes = [p.strip() for p in extra_raw.split(",") if p.strip()]

    final_cfg = build_config(
        base_cfg=base_cfg,
        ollama_url=args.ollama_url,
        small_model=small_model,
        coder_model=coder_model,
        extra_processes=extra_processes,
    )

    output_path = Path(args.output)
    missing_models = [
        m for m in (small_model, coder_model) if installed_models and m not in installed_models
    ]

    print(f"\nSelected preset : {chosen_preset}")
    print(f"Small profile   : {small_model}")
    print(f"Coder profile   : {coder_model}")
    print(f"Output path     : {output_path}")

    if not installed_models:
        print(f"Reminder        : Pull models when ready: ollama pull {small_model} && ollama pull {coder_model}")
    elif missing_models:
        pulls = " && ".join(f"ollama pull {m}" for m in missing_models)
        print(f"Reminder        : Missing model(s) in Ollama. Run: {pulls}")

    if args.dry_run:
        print("\n[DRY-RUN] Config preview (not written to disk):")
        print(json.dumps(final_cfg, indent=2))
        return 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(final_cfg, indent=2) + "\n", encoding="utf-8")
    print(f"\n[OK] Wrote {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
