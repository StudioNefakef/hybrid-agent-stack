# Global Hybrid Agent Rules (Keep <= 100 Lines)

## 1. Three-Tier Routing Policy
Route every unit of work to the lowest-cost layer capable of handling it accurately:

1. **Tier 1 — NotebookLM MCP (Static Knowledge)**
   - Use `notebook_query` / `source_describe` for engine specs, API contracts, architecture notes, and large design docs.
   - Never ask the cloud model to memorize or re-read multi-megabyte reference files when a NotebookLM source covers them.
2. **Tier 2 — Local Ollama Triage (`tools/local_ollama_triage.py`)**
   - Route noisy compiler/runtime logs (`--task log`), code diffs (`--task diff`), JSON transforms (`--task json`), file summaries (`--task summary`), and isolated single-file refactors (`--task refactor`) to local Ollama first.
   - Use `--filter-only` for deterministic log/diff filtering with zero GPU usage when heavy GPU apps are active or verbatim error lines are preferred over an LLM summary.
   - Keep `--task log` <= 80 filtered lines and `--task refactor` <= 250 lines.
3. **Tier 3 — Cloud Coding Agent**
   - Reserve cloud tokens for multi-file architecture, cross-module refactors, final edits, and test verification using distilled outputs from Tiers 1 and 2.

## 2. VRAM & RAM Safety Rules
- Every Ollama call MUST enforce `"keep_alive": 0` and `"stream": false` so GPU memory is freed immediately after inference.
- Never bypass `tools/local_ollama_triage.py` with raw background Ollama calls while heavy GPU tools are open.
- **Exit `2` (`gpu_busy`)**: A configured GPU-heavy process or port is active. Either re-run with `--cpu-fallback` or defer the task to the cloud agent.
- **Exit `3` (`ram_insufficient`)**: Free system RAM is below `min_free_ram_gb` for CPU fallback. Do not force local inference; defer immediately to the cloud agent.

## 3. NotebookLM MCP Fallback Rule
- If NotebookLM MCP returns an auth/session error, call `refresh_auth` **at most once**.
- If `refresh_auth` fails or NotebookLM MCP is unavailable, **do not stall or loop**: log a concise note for the user, fall back to local repository files and official docs, and never fabricate API signatures or thresholds.

## 4. Security & Secret Hygiene
- Never commit or echo `.env`, `.env.*` (except example templates), credential files (`cookies.json`, `auth_tokens.json`, `credentials.json`, `secrets.json`), or local configs (`tools/triage_config.json`, `triage_config.local.json`, `mcp_config.local.json`).
- Always use `<REDACTED>` placeholders in shared snippets and documentation.

## 5. Progressive Skill Routing Table
Load the matching `SKILL.md` only when the task touches its domain:

| Domain / Trigger | Skill Path | NotebookLM Alias |
| :--- | :--- | :--- |
| `<DOMAIN_1>` (e.g., networking, replication) | `<SKILLS_DIR>/<skill-1>/SKILL.md` | `<NOTEBOOK_ALIAS>` |
| `<DOMAIN_2>` (e.g., build, packaging, QA) | `<SKILLS_DIR>/<skill-2>/SKILL.md` | `<NOTEBOOK_ALIAS>` |
| `<DOMAIN_3>` (e.g., API, database, migrations) | `<SKILLS_DIR>/<skill-3>/SKILL.md` | `<NOTEBOOK_ALIAS>` |

## 6. Verification Before Reporting Done
- Run project unit tests / build checks after edits and report exact command results.
- Never claim a test, build, or health check passed unless executed after the final edit.
