# NotebookLM MCP Setup Guide

Connecting **NotebookLM** as a read-only Model Context Protocol (MCP) server lets your coding agent query large, static project documentation on demand without pasting megabytes of specs into every cloud prompt.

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

Run the CLI login flow once so `notebooklm-mcp-cli` caches your browser session locally:

```bash
uvx --from notebooklm-mcp-cli nlm login
```

With cached CLI/browser auth, **do not add an `"env"` block** to your MCP config. Leave `"env"` omitted (as in [templates/mcp_config.snippet.json](mcp_config.snippet.json))—otherwise placeholder values like `"<REDACTED>"` will override your active cached session and cause authentication errors.

---

## 3. Add the Minimal-Tool Snippet to Your IDE

Merge [templates/mcp_config.snippet.json](mcp_config.snippet.json) into your IDE's **local** MCP config file:

| IDE / Agent | Local MCP Config Path |
| :--- | :--- |
| **Antigravity** | `%USERPROFILE%\.gemini\config\mcp_config.json` (Windows) or `~/.gemini/config/mcp_config.json` (Linux/macOS) |
| **Cursor** | `~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project-local, gitignore if it contains secrets) |
| **Claude Code** | `~/.claude.json` or `.mcp.json` |
| **Windsurf** | `~/.codeium/windsurf/mcp_config.json` |

---

## 4. Alternative: Manual Environment-Variable Auth

Only if you cannot use `nlm login` (for example, in a headless container) and must inject session values explicitly, add an `"env"` block inside your **private, untracked** local MCP config—never in a committed file:

```json
"env": {
  "NOTEBOOKLM_COOKIES": "<REDACTED>",
  "NOTEBOOKLM_CSRF_TOKEN": "<REDACTED>",
  "NOTEBOOKLM_SESSION_ID": "<REDACTED>"
}
```

Replace every `"<REDACTED>"` value with your own session strings locally. If you switch back to `nlm login` later, delete the entire `"env"` block so placeholder or stale values do not override the cached session.

---

## 5. Why `disabledTools` Matters (Schema Token Savings & Client Compatibility)

MCP servers inject every enabled tool's JSON schema into **every** agent turn. Leaving 40+ write, media-generation, sharing, and management tools enabled wastes thousands of cloud tokens per turn and increases the risk of accidental notebook mutations.

[templates/mcp_config.snippet.json](mcp_config.snippet.json) includes `"disabledTools"` so your coding agent keeps **only 5 read-only & auth recovery tools**:

1. `notebook_list` — Discover available notebooks and aliases.
2. `notebook_describe` — Read notebook summary and source index.
3. `notebook_query` — Ask grounded questions against notebook sources.
4. `source_describe` — Inspect an individual source's summary and topics.
5. `refresh_auth` — Recover once if a session expires mid-task.

> **Client Compatibility Note:** `disabledTools` is supported by clients such as Antigravity, while other MCP clients (for example, certain versions of Cursor, Claude Code, or Windsurf) may ignore `disabledTools` or reject unrecognized JSON keys. If your client does not support `disabledTools` in `mcp_config`, remove that key from the JSON and disable all write/media tools through your IDE's MCP settings UI or tool allowlist (`alwaysAllow` / per-tool checkboxes) so only the 5 tools above remain enabled.

---

## 6. Storing Notebook Aliases Safely

- Do **not** commit real notebook IDs (`<YOUR_NOTEBOOK_ID>`) into public repos.
- Map human-readable aliases (e.g., `architecture-docs`, `engine-specs`) locally via `nlm alias` or in your untracked local config, and reference only the alias in shared `SKILL.md` files.

---

## 7. Troubleshooting

- **Auth expired or `"<REDACTED>"` error (`401` / `403`)**: Check that no `"env"` block with `"<REDACTED>"` is overriding `nlm login`, run `refresh_auth` once, or re-run `uvx --from notebooklm-mcp-cli nlm login` in your terminal.
- **`uvx` not found in IDE**: Restart your IDE after installing `uv`, or specify the full path to `uvx` in `"command"` inside your **local** MCP config only.
- **High token overhead**: Verify in your IDE's MCP tool list that only the 5 read-only/auth tools are active.
