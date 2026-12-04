# Hybrid Agent Stack

An open-source, IDE-agnostic starter kit that cuts cloud LLM token usage by routing work across three specialized layers: **NotebookLM MCP** for static reference documentation, **Local Ollama** (with `keep_alive=0` and VRAM/RAM contention guards) for noisy logs/diffs/summaries, and your **Cloud Coding Agent** for multi-file architecture and final code edits.

## Architecture

```mermaid
flowchart LR
    NLM["NotebookLM MCP (Static Docs and Specs)"] --> OLL["Local Ollama (keep_alive=0, VRAM/RAM Guard)"]
    OLL --> CLOUD["Cloud Coding Agent (Antigravity, Cursor, Claude Code, Windsurf)"]
    NLM -. "Lean grounded facts" .-> CLOUD
```

| Layer | Role | Token & Hardware Impact |
| :--- | :--- | :--- |
| **1. NotebookLM MCP *(optional)*** | Queries large static docs, engine specs, API guides, and design notes | Offloads multi-megabyte reference docs; omit if you prefer local-only triage without Google auth |
| **2. Local Ollama Triage** | Pre-processes compiler logs, git diffs, JSON payloads, and single-file summaries | Zero cloud tokens; `keep_alive=0` immediately frees VRAM after every call |
| **3. Cloud Coding Agent** | Multi-file reasoning, complex refactoring, architecture, and verification | Sees only high-signal distilled inputs and concise rules |

---

## 3-Minute Quick Start

### Option A: CLI Setup Wizard

1. **Clone or copy this repository** into a local directory (or inside your project's `tools/` folder).
2. **Generate your local triage config** (pure Python 3 stdlib, zero pip installs):
   ```bash
   python tools/init_wizard.py
   ```
   The wizard inspects available RAM, queries `http://127.0.0.1:11434/api/tags` for installed Ollama models, lets you choose a preset (`unreal-cpp`, `godot-gdscript`, `web-fullstack` from `presets/`, or the built-in `generic` fallback from `tools/triage_config.example.json`), and writes `tools/triage_config.json` (gitignored).
3. **Run the stack health check**:
   - **Windows (PowerShell):**
     ```powershell
     .\tools\check_stack.ps1
     ```
   - **Linux / macOS (Bash):**
     ```bash
     bash tools/check_stack.sh
     ```
4. **Optional — Connect NotebookLM MCP** using [templates/NOTEBOOKLM_MCP_SETUP.md](templates/NOTEBOOKLM_MCP_SETUP.md) and [templates/mcp_config.snippet.json](templates/mcp_config.snippet.json) (requires third-party Google session auth; skip this step to use Local Ollama + Rules/Skills standalone).

### Option B: Agent Bootstrap Prompt Flow

If you already have an AI coding agent open in your repository:

1. Open [prompts/03_agent_bootstrap.md](prompts/03_agent_bootstrap.md) and copy the prompt.
2. Paste it into your coding agent (Antigravity, Cursor, Claude Code, or Windsurf).
3. The agent will inspect your project stack, copy `tools/` and the best-matching preset, install rules and skills into your IDE's native directories, run `init_wizard.py`, verify `.gitignore` protections, and run the health check script.

---

## VRAM & RAM Contention Protection

Running a local 8B–14B model alongside heavy GPU applications (Unreal Engine, Unity, Godot, Blender, ComfyUI, Adobe Premiere Pro, After Effects, DaVinci Resolve) can cause out-of-memory crashes or severe viewport stutter. `tools/local_ollama_triage.py` prevents contention automatically:

1. **Immediate Unload (`keep_alive: 0`)**: Every `/api/generate` payload hardcodes `"keep_alive": 0` and `"stream": false`, instructing Ollama to evict weights from VRAM immediately after generating the response.
2. **GPU-Heavy Process & Port Guard (Exit `2`)**: Before calling Ollama, the script scans active processes (`tasklist` on Windows, `ps` on Linux/macOS) against `gpu_heavy_processes` and probes `gpu_busy_ports` (e.g., ComfyUI on `127.0.0.1:8188`). If any are active and `--cpu-fallback` is not passed, it returns structured JSON (`"status": "gpu_busy"`) and exits `2` so the agent defers cleanly to the cloud or requests CPU fallback.
3. **RAM-Guarded CPU Fallback (Exit `3`)**: When `--cpu-fallback` is passed during GPU contention, the script checks free physical RAM (`GlobalMemoryStatusEx` on Windows, `/proc/meminfo` on Linux, `vm_stat` on macOS) against the profile's `min_free_ram_gb`. If free RAM is below threshold, it returns `"status": "ram_insufficient"` and exits `3`; otherwise it injects `"num_gpu": 0` to run strictly on CPU.
4. **Input & Context-Budget Guardrails**:
   - `--task log` preserves full Python/Blender tracebacks (`Traceback`, `File "...", line N`, `Location: file:line`, and exception lines such as `KeyError`/`AttributeError`/`NameError`), skips clean-build noise (`0 Warning(s)`, `Total errors: 0`), keeps **head + tail** errors (first 25% root-cause errors + last 75% cascading/final `BUILD FAILED` lines within the `80`-line budget), and caps clean error-free builds to the last `15` non-progress summary lines.
   - `--task refactor` warns and trims inputs exceeding `250` lines.
   - `diff`, `json`, `summary`, and oversized inputs enforce a character budget (`num_ctx * 2.0` chars, reserving headroom for the model's response; disable via `--max-chars 0` or `limits.max_input_chars: 0`). For `--task log`, oversized char budgets trim the middle to keep both the first error and final `BUILD FAILED`.
5. **Deterministic `--filter-only` Mode (Zero GPU / Zero Hallucination)**: Pass `--filter-only` to run only local log/traceback filtering and size guardrails with **zero** Ollama calls, **zero** GPU contention checks, and **zero** LLM hallucination risk—ideal when a 3D/AI editor holds VRAM or when you want verbatim filtered diagnostics sent straight to the cloud agent.

### Usage Examples

```bash
# Deterministic filter-only mode (no Ollama, no GPU check, zero hallucination risk)
python tools/local_ollama_triage.py --task log --input build.log --filter-only

# Dry run (inspects GPU/RAM, trims input, prints payload without calling Ollama)
python tools/local_ollama_triage.py --model small --task summary --dry-run

# Filter a noisy build log to error/warning lines and summarize locally
python tools/local_ollama_triage.py --model small --task log --input build.log

# Review a git diff with CPU fallback enabled if a 3D editor is open
git diff | python tools/local_ollama_triage.py --model coder --task diff --input - --cpu-fallback
```

### Measured Example: Before & After (Live Local Run)

Measured on Windows 11 with `llama3.1:8b` (`keep_alive: 0`) running on a 162-line anonymized Unreal Engine 5 `UnrealBuildTool` + `Cook` log:

| Stage | Payload Size | Local Ollama Tokens (`llama3.1:8b`) | What Passes Forward |
| :--- | :--- | :--- | :--- |
| **1. Raw Build & Cook Log** | `162` lines (`8,656` chars) | — (never sent to model) | `144` `[x/144] Compile` progress lines + `5` diagnostic/status lines |
| **2. Local Filter (`--task log`)** | `5` lines (`892` chars) | — (local regex filter) | Only `C2039`, `C4996`, `LNK2019`, `LogCook Warning`, `BUILD FAILED` |
| **3. Local Ollama Summary** | `25` lines (`1,379` chars) | `277` prompt / `356` output | Structured root causes, file/line refs, and next fixes sent to cloud |

> **Accounting note:** `277` prompt / `356` output are local `llama3.1:8b` tokenizer counts from this single UE5 log example. In this run, character volume sent to the cloud dropped from `8,656` chars (raw log) to `892` chars with `--filter-only` (verbatim diagnostics, zero model latency or hallucination risk) or `1,379` chars (local `8B` summary). Results vary by log verbosity, local model (`small` 8B vs. `coder` 14B), and your target cloud model's tokenizer—benchmark directly on your own logs with:
> ```bash
> python tools/local_ollama_triage.py --model coder --task log --input path/to/your_build.log
> ```

**Before (excerpt from 162-line raw log):**

```text
[1/144] Compile [x64] Module.MyGame.001.cpp
... (142 more compile progress lines) ...
[144/144] Compile [x64] Module.MyGame.144.cpp
D:\Builds\MyGame\Source\MyGame\Net\InventoryComponent.cpp(142): error C2039: 'MarkItemDirty': is not a member of 'FInventoryList'
D:\Builds\MyGame\Source\MyGame\Player\MyPlayerController.cpp(88): warning C4996: 'GetInputAnalogKeyState': Use EnhancedInputComponent instead...
D:\Builds\MyGame\Source\MyGame\UI\InventoryWidget.cpp(57): error LNK2019: unresolved external symbol ... GetSlotCount ...
LogCook: Warning: Unable to find package for cooking /Game/Maps/UnusedScratchTest.umap. Instigator: DefaultGame.ini
BUILD FAILED: AutomationTool exiting with ExitCode=6 (Error_Unknown)
```

**After (condensed excerpt from the 25-line local `llama3.1:8b` summary sent to the cloud coding agent):**

```text
Error 1: Missing member function `MarkItemDirty` in `FInventoryList` -> InventoryComponent.cpp(142)
Warning 2: Deprecated `GetInputAnalogKeyState` -> MyPlayerController.cpp(88) (use EnhancedInputComponent)
Error 3: Unresolved external symbol `GetSlotCount` in `UInventoryComponent` -> InventoryWidget.cpp(57)
LogCook Warning: Missing package `/Game/Maps/UnusedScratchTest.umap` (DefaultGame.ini)
BUILD FAILED: AutomationTool ExitCode=6
```

---

## Supported IDEs

| IDE / Agent | Rules Location | Modular Skills Location | MCP Config Location |
| :--- | :--- | :--- | :--- |
| **Antigravity** | `.agents/rules/` or `RULES.md` | `.agents/skills/<skill-name>/SKILL.md` | `%USERPROFILE%\.gemini\config\mcp_config.json` (Win)<br>`~/.gemini/config/mcp_config.json` (Linux/macOS) |
| **Cursor** | `.cursor/rules/*.mdc` | `.cursor/skills/<skill-name>/SKILL.md` | `.cursor/mcp.json` or `~/.cursor/mcp.json` |
| **Claude Code** | `CLAUDE.md` | `.claude/skills/<skill-name>/SKILL.md` | `.mcp.json` or `~/.claude.json` |
| **Windsurf** | `.windsurfrules` or `.windsurf/rules/` | `.windsurf/skills/<skill-name>/SKILL.md` | `~/.codeium/windsurf/mcp_config.json` |

---

## Repository Structure

```text
hybrid-agent-stack/
├── LICENSE
├── README.md
├── .gitignore
├── .github/
│   └── workflows/
│       └── ci.yml                   # Cross-platform unittest + POSIX script CI
├── tools/
│   ├── triage_config.example.json   # Built-in 'generic' config schema & GPU guards
│   ├── local_ollama_triage.py       # Pure stdlib VRAM/RAM-guarded Ollama runner
│   ├── init_wizard.py               # Interactive & non-interactive setup wizard
│   ├── verify_mcp_tools.py          # Live JSON-RPC check for the 5-tool MCP filter
│   ├── check_stack.ps1              # Windows health check script
│   └── check_stack.sh               # Linux/macOS health check script
├── tests/
│   ├── test_triage.py               # Guardrail, config, and exit-code unit tests
│   ├── test_init_wizard.py          # Preset discovery and clean-bootstrap tests
│   └── test_verify_mcp_tools.py     # Timeout, pagination, and mismatch unit tests
├── prompts/
│   ├── 01_notebooklm_research.md    # Parameterized Deep Research prompt
│   ├── 02_notebooklm_synthesis.md   # Synthesize RULES.md + SKILL.md from sources
│   └── 03_agent_bootstrap.md        # Zero-friction agent self-install prompt
├── templates/
│   ├── RULES.template.md            # Lean <= 100-line global constitution
│   ├── SKILL.template.md            # Progressive-disclosure skill template
│   ├── mcp_config.snippet.json      # Minimal-tool NotebookLM MCP config snippet
│   └── NOTEBOOKLM_MCP_SETUP.md      # Auth & token-saving MCP setup guide
└── presets/
    ├── unreal-cpp/                  # UE5 C++ config + net-replication & qa-shipping skills
    ├── godot-gdscript/              # Godot 4.x config + godot-core skill
    └── web-fullstack/               # Node/TS/Python config + api-backend skill
```

---

## Running Automated Tests

All tests use Python 3's standard library (`unittest` + `unittest.mock`) and run offline without requiring a live Ollama or NotebookLM instance:

```bash
python -m unittest discover -s tests -v
```

---

## Security Notice

- **Unofficial NotebookLM MCP (`notebooklm-mcp-cli`)**: Google does not provide an official NotebookLM MCP server. `notebooklm-mcp-cli` is a third-party, community-maintained package that authenticates using your Google account session cookies. Review the pinned package (`notebooklm-mcp-cli==0.16.10`) and what credentials it requests before logging in—or skip Layer 1 completely and run Layers 2 & 3 standalone.
- **Never commit credentials**: Never commit `.env`, `.env.*` (except example templates via `!.env.example`, `!.env.template`, `!.env.sample`), credential files (`cookies.json`, `auth_tokens.json`, `credentials.json`, `secrets.json`), or key files (`*.pem`, `*.key`). `.gitignore` protects env files while keeping source files, tests, and `.env.example` tracked. Always use `<REDACTED>` placeholders in shared docs.
- **Never commit local machine configs**: Keep `tools/triage_config.json`, `triage_config.local.json`, and `mcp_config.local.json` untracked (already ignored in `.gitignore`).
- **Keep NotebookLM IDs private**: Store real notebook identifiers in your local IDE MCP configuration or private environment variables, not in public repository files.
- **Enforce server-side MCP tool filtering**: [templates/mcp_config.snippet.json](templates/mcp_config.snippet.json) pins `notebooklm-mcp-cli==0.16.10` and sets `NOTEBOOKLM_DISABLED_GROUPS` + `NOTEBOOKLM_ENABLED_TOOLS` on the server so only 5 read-only/auth tools are exposed across any MCP client. Verify it anytime with `python tools/verify_mcp_tools.py`.
