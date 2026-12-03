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
| **1. NotebookLM MCP** | Queries large static docs, engine specs, API guides, and design notes | Offloads multi-megabyte reference docs from cloud context |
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
   The wizard inspects available RAM, queries `http://127.0.0.1:11434/api/tags` for installed Ollama models, lets you choose a preset (`unreal-cpp`, `godot-gdscript`, `web-fullstack`, or `generic`), and writes `tools/triage_config.json` (gitignored).
3. **Run the stack health check**:
   - **Windows (PowerShell):**
     ```powershell
     .\tools\check_stack.ps1
     ```
   - **Linux / macOS (Bash):**
     ```bash
     bash tools/check_stack.sh
     ```
4. **Connect NotebookLM MCP** using [templates/NOTEBOOKLM_MCP_SETUP.md](templates/NOTEBOOKLM_MCP_SETUP.md) and [templates/mcp_config.snippet.json](templates/mcp_config.snippet.json).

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
4. **Input Line Guardrails**: `--task log` filters for error/warning lines (capped at `80` lines), and `--task refactor` warns and trims inputs exceeding `250` lines.

### Usage Examples

```bash
# Dry run (inspects GPU/RAM, trims input, prints payload without calling Ollama)
python tools/local_ollama_triage.py --model small --task summary --dry-run

# Filter a noisy build log to error/warning lines and triage locally
python tools/local_ollama_triage.py --model small --task log --input build.log

# Review a git diff with CPU fallback enabled if a 3D editor is open
git diff | python tools/local_ollama_triage.py --model coder --task diff --input - --cpu-fallback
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
├── tools/
│   ├── triage_config.example.json   # Config schema for models, RAM floors, GPU guards
│   ├── local_ollama_triage.py       # Pure stdlib VRAM/RAM-guarded Ollama runner
│   ├── init_wizard.py               # Interactive & non-interactive setup wizard
│   ├── check_stack.ps1              # Windows health check script
│   └── check_stack.sh               # Linux/macOS health check script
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

## Security Notice

- **Never commit credentials**: Never store browser session cookies, auth tokens, CSRF tokens, or `.env*` files in version control. Always use `<REDACTED>` placeholders in shared templates.
- **Never commit local machine configs**: Keep `tools/triage_config.json`, `triage_config.local.json`, and `mcp_config.local.json` untracked (already ignored in `.gitignore`).
- **Keep NotebookLM IDs private**: Store real notebook identifiers in your local IDE MCP configuration or private environment variables, not in public repository files.
- **Minimize MCP tool exposure**: Use `disabledTools` in your MCP config (see [templates/mcp_config.snippet.json](templates/mcp_config.snippet.json)) so agents only see read-only query/inspection tools and cannot mutate or delete notebooks.
