# Prompt 03: Agent Bootstrap Prompt (Auto-Install Into Any Repository)

Copy and paste the prompt below into your AI coding agent (**Antigravity**, **Cursor**, **Claude Code**, or **Windsurf**) inside your target project repository.

Replace `<PATH_TO_HYBRID_AGENT_STACK>` with the local path where you cloned `hybrid-agent-stack` (or paste a GitHub URL if your agent has fetch access).

---

## Copy-Paste Prompt

```text
Install the Hybrid Agent Stack (`<PATH_TO_HYBRID_AGENT_STACK>`) into this repository to minimize cloud token usage across NotebookLM MCP, Local Ollama (`keep_alive=0`), and our cloud coding workflow.

Execute these steps carefully without overwriting unrelated project files or exposing any secrets:

1. **Inspect this repository & detect the IDE**:
   - Inspect root files (`package.json`, `pyproject.toml`, `*.uproject`, `project.godot`, `Cargo.toml`, etc.) to identify the primary stack.
   - Check which IDE configuration folders exist (or ask me if ambiguous):
     - Antigravity: `.agents/skills/` and `RULES.md` (or `.agents/rules/`)
     - Cursor: `.cursor/rules/` and `.cursor/skills/`
     - Claude Code: `CLAUDE.md` and `.claude/skills/`
     - Windsurf: `.windsurfrules` (or `.windsurf/rules/`) and `.windsurf/skills/`

2. **Install core tools, MCP templates & selected preset config**:
   - Copy `tools/local_ollama_triage.py`, `tools/triage_config.example.json`, `tools/init_wizard.py`, `tools/verify_mcp_tools.py`, `tools/check_stack.ps1`, and `tools/check_stack.sh` into `./tools/` (create `./tools/` if missing).
   - Copy `templates/mcp_config.snippet.json` and `templates/NOTEBOOKLM_MCP_SETUP.md` into `./templates/` (create `./templates/` if missing) so `tools/verify_mcp_tools.py` and setup instructions work locally.
   - Select the closest preset from `presets/` (`unreal-cpp`, `godot-gdscript`, `web-fullstack`) or fall back to `generic` (`tools/triage_config.example.json`).
   - If using a domain preset, copy `<PATH_TO_HYBRID_AGENT_STACK>/presets/<detected-preset>/triage_config.json` into `./presets/<detected-preset>/triage_config.json` (or pass `--preset-file <PATH_TO_HYBRID_AGENT_STACK>/presets/<detected-preset>/triage_config.json` in Step 3).

3. **Run `init_wizard.py` non-interactively (or guide me)**:
   - Run `python tools/init_wizard.py --preset <detected-preset> --non-interactive` (or `--preset-file <PATH_TO_HYBRID_AGENT_STACK>/presets/<detected-preset>/triage_config.json --non-interactive`) to generate `tools/triage_config.json` tailored to installed Ollama models and RAM.

4. **Install rules & skills into the active IDE paths**:
   - Start from `templates/RULES.template.md` and keep the installed rules file strictly `<= 100` lines:
     - Antigravity: write `RULES.md` (or `.agents/rules/hybrid-stack.md`) and copy preset skills into `.agents/skills/<skill-name>/SKILL.md`.
     - Cursor: write `.cursor/rules/00-hybrid-stack.mdc` (with `alwaysApply: true` frontmatter) and copy preset skills into `.cursor/skills/<skill-name>/SKILL.md`.
     - Claude Code: merge/write into `CLAUDE.md` (`<= 100` lines) and copy preset skills into `.claude/skills/<skill-name>/SKILL.md`.
     - Windsurf: write `.windsurfrules` (`<= 100` lines) and copy preset skills into `.windsurf/skills/<skill-name>/SKILL.md`.

5. **Protect secrets & local configs in `.gitignore`**:
   - Ensure `.gitignore` ignores `.env`, `.env.*` (with exceptions `!.env.example`, `!.env.template`, `!.env.sample`), plus explicit local credential/config files without blocking source/test files: `cookies.txt`, `cookies.json`, `auth_tokens.json`, `credentials.json`, `secrets.json`, `secrets.yaml`, `*.pem`, `*.key`, `triage_config.local.json`, `tools/triage_config.json`, `mcp_config.local.json`, `__pycache__/`, and `*.bak`.

6. **Verify & report**:
   - Run `tools/check_stack.ps1` (Windows) or `bash tools/check_stack.sh` (Linux/macOS).
   - Run `python tools/local_ollama_triage.py --model small --task summary --dry-run` and verify `exit 0` and `"keep_alive": 0`.
   - If `uvx` and `templates/mcp_config.snippet.json` are present, run `python tools/verify_mcp_tools.py` to confirm only the 5 expected read-only/auth NotebookLM tools are exposed.
   - Summarize installed files, detected Ollama models, and point me to `templates/NOTEBOOKLM_MCP_SETUP.md` to finish connecting NotebookLM MCP (without touching my live MCP config unless I explicitly confirm).
```
