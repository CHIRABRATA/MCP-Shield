# MCP-Shield

**Runtime security gateway, shadow-copy isolation, and active honey-token deception for Model Context Protocol (MCP) agents.**

MCP-Shield defends AI coding agents against the **Lethal Trifecta** (Untrusted Input + Private Data + External Egress/Execution) without breaking normal workflows with constant approval pop-ups.

## Installation

```bash
pip install mcp-shield
```

Optional extras:

```bash
# Include FastAPI + Uvicorn + bundled Web Console (no Node.js required)
pip install "mcp-shield[dashboard]"

# Include OpenAI-compatible autonomous agent runner
pip install "mcp-shield[agent]"

# Development & testing tools
pip install "mcp-shield[dev]"
```

Requires **Python >= 3.11**.

## Quick Start

```bash
# 1. Initialize OS config, data, log, and SQLite directories
mcp-shield init

# 2. Protect Antigravity or VS Code MCP servers (creates automatic backups)
mcp-shield connect antigravity --scope workspace --verify
mcp-shield connect vscode --scope workspace

# 3. Verify environment health
mcp-shield doctor
mcp-shield status

# 4. Launch the Control Server & Web Console on http://127.0.0.1:8000
mcp-start --project-dir .
```

## CLI Commands

- `mcp-shield init [--dry-run]` — Idempotently initialize OS config/data/log/backup dirs and SQLite DB.
- `mcp-shield connect antigravity [--scope auto|workspace|global] [--server NAME] [--dry-run] [--verify]` — Wrap Antigravity `mcpServers` entries (`~/.gemini/config/mcp_config.json` or `.agents/mcp_config.json`).
- `mcp-shield connect vscode [--scope auto|workspace|global] [--server NAME] [--dry-run] [--verify]` — Wrap VS Code `servers` entries (`.vscode/mcp.json` or user `mcp.json`).
- `mcp-shield disconnect <antigravity|vscode> [--restore-backup] [--dry-run]` — Unwrap managed entries or restore the latest backup.
- `mcp-shield proxy --server-name <name> [--session-id <id>] [--cwd <dir>] [--fail-open] -- <command...>` — Run the fail-closed JSON-RPC 2.0 stdio reverse proxy.
- `mcp-shield status` — Show resolved OS paths and detected client configurations.
- `mcp-shield doctor` — Run environment, database, policy, sandbox, and control-server diagnostics.
- `mcp-start [--project-dir .] [--host 127.0.0.1] [--port 8000]` — Start the FastAPI control server and bundled web UI.

## License

See [LICENSE](LICENSE).

