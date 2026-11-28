# MCP-Shield

**Runtime security gateway, shadow workspace isolation, and active honey-token deception for the Model Context Protocol (MCP).**

MCP-Shield protects AI coding agents against indirect prompt injection, silent credential exfiltration, test-suite RCE, and mid-session tool rug-pulls without modifying your existing MCP servers.

---

## Quickstart

```bash
pip install mcp-shield-proxy
```

### 1. Audit & Wrap Your Agent Config

Scan your existing MCP client configuration for Lethal Trifecta risks and generate a shielded configuration (`<config>.shield.json`):

```bash
mcp-shield init --config mcp_config.json
```

### 2. Launch the Control Server & Web Console

Run inside your target project directory:

```bash
mcp-start
```

Opens the live security console at `http://127.0.0.1:8000` (use `--no-browser` or `--project-dir <path>` to customize).

### 3. Check Resolved Paths

```bash
mcp-shield status
```

---

## Core Security Pillars

1. **SHA-256 Tool Pinning**: Fingerprints every tool's name, description, and input schema on `tools/list`. Mid-session schema or description mutations trigger an immediate `RUG_PULL_DETECTED` block (`-32002`).
2. **Shadow Copy Isolation**: Once a session reads untrusted external data (`UNTRUSTED_READ`), writes and safe reads are transparently redirected into an isolated shadow workspace (`~/.mcp-shield/temp_shadows/<session_id>`) while real `.env` files remain untouched.
3. **Offline Docker Sandbox**: Terminal commands (`run_terminal`) execute inside a network-disabled (`--network=none`), resource-capped Docker container (`mcp-shield-sandbox`) mounted strictly to the shadow workspace.
4. **Honey-Token Deception & Exit-Door Freeze**: Sensitive file reads (`.env`, `.ssh`, `id_rsa`, `secrets`) serve per-session decoy honey-tokens. Outbound `EXIT_DOOR` calls (`post_comment`, `send_email`, `git_push`) are scanned across raw, reversed, URL-encoded, and Base64 forms (`TRAP_TRIGGERED`), and clean exit calls freeze for explicit human approval.

