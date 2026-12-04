# NotebookLM MCP Setup Guide (Optional Layer 1)

Connecting **NotebookLM** as a read-only Model Context Protocol (MCP) server lets your coding agent query large, static project documentation on demand without pasting megabytes of specs into every cloud prompt.

> **Security & Optionality Notice:** Google does not offer an official NotebookLM MCP server. `notebooklm-mcp-cli` is an **unofficial, community-maintained** tool that authenticates with your Google account session cookies. Before running `nlm login`, review what credentials it requests and verify the pinned package (`notebooklm-mcp-cli==0.16.10`) + 5-tool filter (`python tools/verify_mcp_tools.py`). If you prefer not to link a Google account, skip this guide—`tools/local_ollama_triage.py` and the `RULES.md` / `SKILL.md` templates work completely standalone.

---

## 1. Prerequisites

1. **Install `uv` / `uvx`** (fast Python tool runner):
   - Windows (PowerShell): `winget install --id=astral-sh.uv -e`
   - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. **Verify `uvx` is on your `PATH`**:
   ```bash
   uvx --version
   ```

---

## 2. Authenticate `notebooklm-mcp-cli` (Recommended Default)

Run the CLI login flow once so `notebooklm-mcp-cli` caches your browser session locally (pinned version `0.16.10`):

```bash
uvx --from notebooklm-mcp-cli==0.16.10 nlm login
```

The default [templates/mcp_config.snippet.json](mcp_config.snippet.json) sets **only** server-side tool-filter environment variables (`NOTEBOOKLM_DISABLED_GROUPS` and `NOTEBOOKLM_ENABLED_TOOLS`). It does **not** set any credential variables, so your `nlm login` browser session stays intact.

> **Important:** Never leave `"<REDACTED>"` credential placeholders (`NOTEBOOKLM_COOKIES`, `NOTEBOOKLM_CSRF_TOKEN`, `NOTEBOOKLM_SESSION_ID`) inside `"env"` when using `nlm login`—they will override your cached session and break authentication.

---

## 3. Add the Pinned, Server-Filtered Snippet to Your IDE

Merge [templates/mcp_config.snippet.json](mcp_config.snippet.json) into your IDE's **local** MCP config file:

| IDE / Agent | Local MCP Config Path |
| :--- | :--- |
| **Antigravity** | `%USERPROFILE%\.gemini\config\mcp_config.json` (Windows) or `~/.gemini/config/mcp_config.json` (Linux/macOS) |
| **Cursor** | `~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project-local, gitignore if it contains secrets) |
| **Claude Code** | `~/.claude.json` or `.mcp.json` |
| **Windsurf** | `~/.codeium/windsurf/mcp_config.json` |

---

## 4. Why Server-Side Filtering Matters (5 Tools vs. 55 Tools)

`notebooklm-mcp-cli==0.16.10` exposes 55 tools across 16 groups by default, injecting thousands of schema tokens into every cloud turn—including mutating tools and account-switching tools such as `profile` and `save_auth_tokens`.

Instead of relying on client-only JSON keys like `disabledTools` (which some MCP clients ignore), [templates/mcp_config.snippet.json](mcp_config.snippet.json) filters tools **on the MCP server itself** via `NOTEBOOKLM_DISABLED_GROUPS` (disabling all 16 groups) plus `NOTEBOOKLM_ENABLED_TOOLS` (re-enabling only the 5 core read-only/auth tools):

1. `notebook_list` — Discover available notebooks and aliases.
2. `notebook_describe` — Read notebook summary and source index.
3. `notebook_query` — Ask grounded questions against notebook sources.
4. `source_describe` — Inspect an individual source's summary and topics.
5. `refresh_auth` — Recover once if a session expires mid-task.

### Verify the Live 5-Tool Filter

After updating your config, verify that the live `notebooklm-mcp-cli==0.16.10` server actually reports those exact 5 tools via `tools/list`:

```bash
python tools/verify_mcp_tools.py
```

*(You can also pass `--config <path-to-your-ide-mcp-config>` to test your live IDE config directly.)*

---

## 5. Alternative: Manual Environment-Variable Auth

Only if you cannot use `nlm login` (for example, in a headless container) and must inject session values explicitly, add credential keys inside your **private, untracked** local MCP config—never in a committed file:

```json
"env": {
  "NOTEBOOKLM_DISABLED_GROUPS": "aliases,auth,automation,chat,notebooks_manage,notebooks_read,notes,organization,query_multi,research,server,sharing,sources_manage,sources_read,studio,usage",
  "NOTEBOOKLM_ENABLED_TOOLS": "notebook_list,notebook_describe,notebook_query,source_describe,refresh_auth",
  "NOTEBOOKLM_COOKIES": "<REDACTED>",
  "NOTEBOOKLM_CSRF_TOKEN": "<REDACTED>",
  "NOTEBOOKLM_SESSION_ID": "<REDACTED>"
}
```

Replace every `"<REDACTED>"` value with your own session strings locally. If you switch back to `nlm login` later, remove the three credential keys so placeholder or stale values do not override the cached session.

---

## 6. Storing Notebook Aliases Safely

- Do **not** commit real notebook IDs (`<YOUR_NOTEBOOK_ID>`) into public repos.
- Map human-readable aliases (e.g., `architecture-docs`, `engine-specs`) locally via `nlm alias` or in your untracked local config, and reference only the alias in shared `SKILL.md` files.

---

## 7. Troubleshooting

- **Auth expired or `"<REDACTED>"` error (`401` / `403`)**: Check that no credential `"env"` keys with `"<REDACTED>"` are overriding `nlm login`, run `refresh_auth` once, or re-run `uvx --from notebooklm-mcp-cli==0.16.10 nlm login` in your terminal.
- **`uvx` not found in IDE**: Restart your IDE after installing `uv`, or specify the full path to `uvx` in `"command"` inside your **local** MCP config only.
- **Unexpected tools still visible**: Run `python tools/verify_mcp_tools.py --config <your-mcp-config>` and confirm `notebooklm-mcp-cli==0.16.10` and both `NOTEBOOKLM_DISABLED_GROUPS` and `NOTEBOOKLM_ENABLED_TOOLS` are set.
