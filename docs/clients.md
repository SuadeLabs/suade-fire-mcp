# Client setup

Every client runs the server from PyPI with [uv](https://docs.astral.sh/uv/): command `uvx`,
args `["suade-fire-mcp"]`. Nothing else to install; FIRE is bundled.

Notes:
- **Without uv:** `pip install suade-fire-mcp` into a virtualenv, and use the absolute path of
  its `suade-fire-mcp` script as the command.
- **Desktop apps** (Claude Desktop, Cursor, VS Code, Windsurf) don't inherit your shell's `PATH`.
  If the command isn't found, use its absolute path (`which uvx`).

Where a client has a project-level config file, commit it to share the setup with your team.

## Claude Code

```bash
claude mcp add fire -- uvx suade-fire-mcp
```

Add `--scope project` to write it to a shared `.mcp.json` instead.

## Claude Desktop

Settings → Developer → Edit Config opens `claude_desktop_config.json`. Add the server, then
restart the app:

```json
{
  "mcpServers": {
    "fire": { "command": "uvx", "args": ["suade-fire-mcp"] }
  }
}
```

## Cursor, Windsurf and Gemini CLI

These use the same `mcpServers` shape as Claude Desktop. Only the config file differs:

| Client | Config file |
| --- | --- |
| Cursor | `~/.cursor/mcp.json` or `.cursor/mcp.json` |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` |
| Gemini CLI | `~/.gemini/settings.json` or `.gemini/settings.json` |

## VS Code (GitHub Copilot agent mode)

Edit `.vscode/mcp.json`, or run **MCP: Open User Configuration**. VS Code uses `servers` (not
`mcpServers`), and each server needs a `type`:

```json
{
  "servers": {
    "fire": { "type": "stdio", "command": "uvx", "args": ["suade-fire-mcp"] }
  }
}
```

## OpenAI Codex (CLI and IDE extension)

Edit `~/.codex/config.toml`:

```toml
[mcp_servers.fire]
command = "uvx"
args = ["suade-fire-mcp"]
```

## Any other client

Use command `uvx` and args `["suade-fire-mcp"]`.

## Troubleshooting

- **"spawn ENOENT" / "command not found":** use the absolute path to `uvx`.
- **"no bundled FIRE data":** you installed from git or a source checkout. Install from PyPI
  instead.
- **To test without an assistant:** `npx @modelcontextprotocol/inspector uvx suade-fire-mcp`.
