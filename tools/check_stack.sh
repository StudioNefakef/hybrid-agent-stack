#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

if [[ -f "$SCRIPT_DIR/triage_config.json" ]]; then
  CONFIG_PATH="$SCRIPT_DIR/triage_config.json"
else
  CONFIG_PATH="$SCRIPT_DIR/triage_config.example.json"
fi

TRIAGE_SCRIPT="$SCRIPT_DIR/local_ollama_triage.py"
FAIL_COUNT=0

if command -v python3 >/dev/null 2>&1; then
  PY_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PY_BIN="python"
else
  echo "[FAIL] Python 3 not found on PATH."
  exit 1
fi

echo "=== Hybrid Agent Stack Health Check (POSIX) ==="

if [[ ! -f "$CONFIG_PATH" ]]; then
  echo "[FAIL] Missing triage config at $CONFIG_PATH"
  exit 1
fi
echo "[OK]   Loaded config: $CONFIG_PATH"

OLLAMA_URL="$("$PY_BIN" - "$CONFIG_PATH" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    cfg = json.load(fh)
print(str(cfg.get("ollama_url", "http://127.0.0.1:11434")).rstrip("/"))
PY
)"

DEFAULT_PROFILE="$("$PY_BIN" - "$CONFIG_PATH" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    cfg = json.load(fh)
profiles = cfg.get("profiles", {})
print(cfg.get("default_profile") or (next(iter(profiles)) if profiles else "small"))
PY
)"

# 1. Ollama API + Configured Models
if command -v curl >/dev/null 2>&1; then
  TAGS_JSON="$(curl -fsS --max-time 3 "$OLLAMA_URL/api/tags" 2>/dev/null || true)"
  if [[ -n "$TAGS_JSON" ]]; then
    "$PY_BIN" - "$CONFIG_PATH" "$OLLAMA_URL" "$TAGS_JSON" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    cfg = json.load(fh)
url = sys.argv[2]
tags = json.loads(sys.argv[3])
installed = {m.get("name", "") for m in tags.get("models", []) if isinstance(m, dict)}
print(f"[OK]   Ollama API reachable ({url}) - {len(installed)} model(s)")
for name, prof in cfg.get("profiles", {}).items():
    model = prof.get("model", "")
    if model in installed:
        print(f"[OK]   Profile '{name}' model present: {model}")
    else:
        print(f"[WARN] Profile '{name}' model missing: {model} (run: ollama pull {model})")
PY
  else
    echo "[WARN] Ollama API unreachable at $OLLAMA_URL"
  fi
else
  echo "[WARN] curl not found; skipping Ollama API reachability check"
fi

# 2. GPU Contention Scan + RAM Availability
"$PY_BIN" - "$SCRIPT_DIR" "$CONFIG_PATH" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from local_ollama_triage import detect_gpu_busy, get_memory_info_gb, load_config

cfg = load_config(Path(sys.argv[2]))
busy = detect_gpu_busy(cfg)
if not busy:
    print("[OK]   GPU clear (no configured heavy GPU apps active)")
else:
    print(f"[WARN] GPU busy with: {', '.join(busy)}")

mem = get_memory_info_gb()
states = []
for name, prof in cfg.get("profiles", {}).items():
    min_ram = float(prof.get("min_free_ram_gb", 8.0))
    states.append(f"{name}={'OK' if mem['free_ram_gb'] >= min_ram else 'LOW'}")
print(f"[OK]   RAM: {mem['free_ram_gb']} GiB free / {mem['total_ram_gb']} GiB total (CPU fallback: {', '.join(states)})")
PY

# 3. RULES.md Line Count (<= 100)
RULES_PATH=""
for candidate in \
  "$REPO_ROOT/RULES.md" \
  "$REPO_ROOT/.ai_orchestrator/RULES.md" \
  "$REPO_ROOT/CLAUDE.md" \
  "$REPO_ROOT/templates/RULES.template.md"; do
  if [[ -f "$candidate" ]]; then
    RULES_PATH="$candidate"
    break
  fi
done

if [[ -n "$RULES_PATH" ]]; then
  RULE_LINES="$(wc -l < "$RULES_PATH" | tr -d ' ')"
  if [[ "$RULE_LINES" -le 100 ]]; then
    echo "[OK]   Rules line count ($RULES_PATH): $RULE_LINES / 100"
  else
    echo "[FAIL] Rules file exceeds 100 lines ($RULES_PATH): $RULE_LINES"
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
else
  echo "[WARN] No RULES.md, CLAUDE.md, or RULES.template.md found"
fi

# 4. local_ollama_triage.py Dry-Run Smoke Test
if [[ -f "$TRIAGE_SCRIPT" ]]; then
  DRY_OUT="$("$PY_BIN" "$TRIAGE_SCRIPT" --config "$CONFIG_PATH" --model "$DEFAULT_PROFILE" --task summary --dry-run 2>&1)"
  DRY_RC=$?
  if [[ $DRY_RC -eq 0 ]] && echo "$DRY_OUT" | grep -qE '"keep_alive":[[:space:]]*0'; then
    echo "[OK]   local_ollama_triage.py --dry-run exited 0 with keep_alive=0"
  else
    echo "[FAIL] local_ollama_triage.py --dry-run failed (exit=$DRY_RC)"
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
else
  echo "[FAIL] Missing $TRIAGE_SCRIPT"
  FAIL_COUNT=$((FAIL_COUNT + 1))
fi

# 5. NotebookLM MCP / uvx Availability
if command -v uvx >/dev/null 2>&1; then
  echo "[OK]   uvx found: $(command -v uvx)"
else
  echo "[WARN] uvx not found on PATH (install uv from https://docs.astral.sh/uv/ for notebooklm-mcp-cli)"
fi

if command -v notebooklm-mcp >/dev/null 2>&1; then
  echo "[OK]   notebooklm-mcp binary found: $(command -v notebooklm-mcp)"
else
  echo "[INFO] notebooklm-mcp not installed globally (runs via uvx --from notebooklm-mcp-cli==0.16.10 notebooklm-mcp)"
fi

VERIFY_MCP_SCRIPT="$SCRIPT_DIR/verify_mcp_tools.py"
MCP_SNIPPET="$REPO_ROOT/templates/mcp_config.snippet.json"
if command -v uvx >/dev/null 2>&1 && [[ -f "$VERIFY_MCP_SCRIPT" ]] && [[ -f "$MCP_SNIPPET" ]]; then
  if MCP_OUT="$("$PY_BIN" "$VERIFY_MCP_SCRIPT" --config "$MCP_SNIPPET" 2>&1)"; then
    echo "$MCP_OUT"
  else
    echo "[FAIL] MCP 5-tool verification failed: $MCP_OUT"
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
elif [[ -f "$VERIFY_MCP_SCRIPT" ]]; then
  echo "[INFO] Skipping live MCP 5-tool verification (uvx or templates/mcp_config.snippet.json missing)"
fi

if [[ $FAIL_COUNT -gt 0 ]]; then
  echo ""
  echo "Health check completed with $FAIL_COUNT failure(s)."
  exit 1
fi

echo ""
echo "Health check complete."
exit 0
