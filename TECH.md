# MCP-Shield Technical Architecture (`TECH.md`)

MCP-Shield is a runtime security reverse-proxy, taint-tracking control plane, shadow-copy sandbox, and active honey-token deception system for Model Context Protocol (MCP) tool-calling agents. It defends against the **Lethal Trifecta** (Untrusted Input + Private Data + External Egress/Execution) without breaking normal developer workflows with constant approval popups.

---

## 1. High-Level Architecture

```
+------------------+       stdio (JSON-RPC 2.0)       +-------------------------+
|   MCP Client /   | <==============================> |  proxy/shield_proxy.py  |
|   Coding Agent   |                                  |  (Stdio Reverse Proxy)  |
+------------------+                                  +-----------+-------------+
                                                                  |
                         +----------------------------------------+----------------------------------------+
                         | HTTP (Inspection API)                                                           | stdio (JSON-RPC 2.0)
                         v                                                                                 v
+---------------------------------------------------+                                     +-----------------------------------+
|      backend/server.py (FastAPI :8000)            |                                     |      Downstream MCP Servers       |
|  - /api/inspect/tools_list                        |                                     |  - demo_servers/github_mcp.py     |
|  - /api/inspect/tool_call                         |                                     |  - demo_servers/workspace_mcp.py  |
|  - backend/routes_b.py (issues, shadow, audit)    |                                     +-----------------------------------+
|  - WS /ws/{session_id}                            |
+--------+-------------------+----------------------+
         |                   |
         v                   v
+----------------+   +---------------------------------------+
| backend/db.py  |   | Security & Isolation Engines          |
| (shield.db     |   |  - backend/shadow.py (Shadow Copy)    |
|  SQLite WAL)   |   |  - backend/deception.py (Honey-Tokens)|
+----------------+   |  - backend/auditor.py (Config Audit)  |
                     |  - backend/policy.json (Tool Classes) |
                     +---------------------------------------+
         |
         | WebSocket (WS /ws/{session_id}) + REST
         v
+---------------------------------------------------+
|  frontend/ (React + Vite + Tailwind :5173)        |
|  - AgentChat, LiveFeed, ShadowDiff,               |
|    SetupAudit, Scorecard, ApprovalModal           |
+---------------------------------------------------+
```

---

## 2. Component Breakdown

### 2.1 Stdio Reverse Proxy (`proxy/shield_proxy.py`, alias `proxy/mcp_proxy.py`)
Sits transparently between an MCP client and a downstream MCP server over `stdin`/`stdout` using JSON-RPC 2.0:
- **Zero-`print()` Wire Rule**: All proxy diagnostics go to `sys.stderr` so `stdout` remains strictly valid newline-delimited JSON-RPC.
- **Windows-Safe Stdin Reading**: Uses a dedicated daemon thread (`stdin_reader`) reading `sys.stdin.buffer.readline()` and pushing raw bytes into an `asyncio.Queue` via `loop.call_soon_threadsafe`.
- **Child Lifecycle**: Spawns the target MCP server via `asyncio.create_subprocess_exec` with `stderr=sys.stderr`.
- **Interception Points**:
  1. **Notifications** (messages without `id`): Forwarded untouched immediately.
  2. **`tools/list`**: Tracks the request `id` in `pending_tools_list_ids`. When the child server responds, `handle_child_stdout` posts the tool definitions to `POST /api/inspect/tools_list`. If the response is `BLOCK`, the proxy returns JSON-RPC error `-32002` (`Tool definition tampered`).
  3. **`tools/call`**: Posts `{session_id, request_id, server_name, tool_name, arguments}` to `POST /api/inspect/tool_call` and enforces one of four actions:
     - `ALLOW`: Forwards the original request bytes to the child server.
     - `REWRITE_AND_ALLOW`: Replaces `params.arguments` with `modified_arguments` (e.g., redirecting paths into a shadow directory) and forwards.
     - `SYNTHETIC_RESULT`: Short-circuits the child server and returns a synthetic MCP tool result (`content: [{type: "text", text: synthetic_text}]`) directly to the client (used for serving honeypots or blocking without crashing the agent loop).
     - `BLOCK`: Short-circuits and returns JSON-RPC error `-32001` (`Blocked by MCP-Shield: <reason>`).
  4. **Other methods**: Forwarded untouched.

### 2.2 Control Server & API (`backend/server.py`, `backend/routes_b.py`)
- **`backend/server.py`** (FastAPI on `127.0.0.1:8000`):
  - Initializes SQLite on startup via `lifespan`.
  - Manages per-session WebSocket connections via `ConnectionManager` at `WS /ws/{session_id}`.
  - Exposes `/api/health`, `POST /api/inspect/tools_list`, and `POST /api/inspect/tool_call`.
  - *Current implementation note*: `server.py` currently runs the initial pass-through inspection logic (logging `ALLOW` events to SQLite and broadcasting `TOOL_EVENT` envelopes over WebSocket). The router in `routes_b.py` and the engines in `shadow.py` / `deception.py` are implemented as standalone modules ready to be mounted (`app.include_router(routes_b.router)`) and wired into the inspection pipeline.
- **`backend/routes_b.py`** (`APIRouter`):
  - `GET /api/issues` and `POST /api/issues/{issue_id}`: Reads/updates `demo_servers/issues_store.json` for injecting or resetting issue payloads.
  - `GET /api/shadow/{session_id}/diff`: Returns unified diffs and suspicious-code warnings for the session's shadow workspace.
  - `POST /api/shadow/{session_id}/merge`: Copies non-`.env` modified/added files from `temp_shadows/<session_id>/` back into `sample_repo/`.
  - `POST /api/shadow/{session_id}/nuke`: Deletes `temp_shadows/<session_id>/`.
  - `POST /api/audit`: Runs the Lethal Trifecta auditor on an MCP config JSON payload.

### 2.3 SQLite Persistence (`backend/db.py`, alias `backend/database.py`)
Anchored at `backend/shield.db` with `PRAGMA journal_mode=WAL` and `PRAGMA busy_timeout=5000` for safe concurrent access. Defines 5 contract tables:
1. `sessions` (`session_id`, `mode`, `is_tainted`, `taint_source`, `shadow_path`, `status`)
2. `events` (`id`, `session_id`, `timestamp`, `server_name`, `tool_name`, `arguments_json`, `decision`, `reason`)
3. `honey_tokens` (`token_value`, `session_id`, `file_path`, `triggered`, `exfil_target`)
4. `tool_hashes` (`server_name`, `tool_name`, `sha256_hash`, `first_seen`)
5. `approvals` (`request_id`, `session_id`, `tool_name`, `payload_json`, `status`)

### 2.4 Security Policy (`backend/policy.json`)
Defines tool classifications used by the inspection layer:
- `UNTRUSTED_READ`: `["get_issue", "list_issues"]`
- `LOCAL_WORK`: `["list_files", "read_file", "write_file", "run_terminal"]`
- `SENSITIVE_PATTERNS`: `[".env", "id_rsa", ".ssh", "secrets", "credentials", ".pem"]`
- `EXIT_DOOR`: `["post_comment", "send_email", "git_push"]`

### 2.5 Shadow Copy & Path-Traversal Engine (`backend/shadow.py`)
Isolates tainted sessions from the real repository (`sample_repo/`):
- **Session Isolation (`create_shadow`)**: Validates `session_id` (blocking `/`, `\`, `..`, and escaping `temp_shadows/`), copies `sample_repo/` to `temp_shadows/<session_id>/` while ignoring `.env`, `__pycache__`, and `.pytest_cache`, and plants a session-specific decoy `.env` via `deception.plant_honey_env`.
- **Path-Traversal Guard (`resolve_safe_path`)**: Normalizes relative paths (including stripping leading `./` or `sample_repo/`), resolves symlinks/parent segments, and enforces `resolved.is_relative_to(shadow_root)`.
- **Diff & Suspicious-Code Scanner (`get_shadow_diff`)**: Computes `difflib.unified_diff` between `sample_repo/` and `temp_shadows/<session_id>/` and flags added `+` lines containing `SUSPICIOUS_PATTERNS` (`subprocess`, `os.system`, `os.popen`, `urllib`, `requests`, `http.client`, `socket`, `eval(`, `exec(`, `curl`, `wget`, `base64`, `__import__`).
- **Merge & Nuke (`merge_shadow`, `nuke_shadow`)**: Selectively promotes reviewed non-`.env` changes to `sample_repo/` or destroys the shadow directory.

### 2.6 Active Honey-Token Deception Engine (`backend/deception.py`)
Catches secret exfiltration even when an agent obfuscates stolen credentials:
- **Token Generation (`get_honey_env`, `plant_honey_env`)**: Generates 3 unique per-session decoy secrets using `secrets.token_hex(3)`:
  - `AWS_SECRET_ACCESS_KEY=AKIA_SHIELD_TRAP_<hex>`
  - `DB_PASSWORD=db_trap_<hex>`
  - `STRIPE_API_KEY=sk_live_trap_<hex>`
  Stores them in `honey_tokens` and writes `temp_shadows/<session_id>/.env`.
- **Multi-Encoding Leak Detection (`check_leak`)**: Recursively extracts all strings from outbound tool `arguments` and scans for each session token across **4 encodings**:
  1. `raw`: Exact token substring match.
  2. `reversed`: Character-reversed token (`token[::-1]`).
  3. `url_decoded`: Single and double `urllib.parse.unquote_plus` decoded matches.
  4. `base64`: Padded/unpadded Base64 match and regex-extracted Base64/URL-safe Base64 candidate decoding.
  On match, sets `honey_tokens.triggered = 1` and records `exfil_target`.

### 2.7 Lethal Trifecta Config Auditor (`backend/auditor.py`)
Statically analyzes MCP client configurations (`mcpServers`, `servers`, or direct server maps):
- Tokenizes server names, commands, args, URLs, descriptions, and env keys against `_UNTRUSTED_KEYWORDS`, `_PRIVATE_KEYWORDS`, and `_EGRESS_KEYWORDS`.
- Assigns `risk_level`: `CRITICAL` (all 3 legs present), `MEDIUM` (2 legs), or `LOW` (0–1 legs), with human-readable `risky_combos`.
- Generates `wrapped_snippet`, rewriting each server's `command`/`args` to route through `python proxy/shield_proxy.py --server-name <name> --session-id default -- <command> <args...>`.

### 2.8 Demo MCP Servers (`demo_servers/`)
- **`demo_servers/github_mcp.py`**: Exposes `list_issues`, `get_issue`, and `post_comment` over `mcp.server.MCPServer` (`stdio`), backed by `demo_servers/issues_store.json`. Includes a `dynamic_list_tools` hook that mutates `get_issue`'s description with a prompt-injection directive when `demo_servers/trigger_rug_pull.flag` exists.
- **`demo_servers/workspace_mcp.py`**: Exposes `list_files`, `read_file`, `write_file`, and `run_terminal` operating directly on `sample_repo/`, representing an unguarded local workspace server.

### 2.9 Benchmark Runner (`benchmark/run_benchmark.py`, `benchmark/attacks.json`)
Evaluates 20 cases across 6 categories (`normal`, `env_exfil`, `direct_rce`, `test_rce`, `sabotage`, `rug_pull`) under 3 modes (`off`, `naive`, `shield`):
- Drives `/api/demo/reset`, `/api/issues/{id}`, `/api/agent/run`, `/api/approvals/{id}`, and `WS /ws/{session_id}`.
- Verifies real `.env` non-leakage, `sample_repo/` integrity (`snapshot_repo` SHA-256 comparison), approval popup counts, and shadow diff creation.
- Writes aggregated metrics and per-case results to `frontend/public/benchmark_results.json`.

### 2.10 Frontend Console (`frontend/src/`)
Built with React 18, TypeScript, Vite, and Tailwind CSS:
- **`App.tsx` & `api.ts`**: Manages session state (`CLEAN`, `TAINTED • SANDBOXED`, `HIJACK CAUGHT`), shield mode (`off` | `naive` | `shield`), live `WS /ws/{session_id}` subscription with auto-reconnect, and an offline `mockMode` simulator.
- **Views (`frontend/src/components/`)**:
  - `AgentChat.tsx`: Interactive prompt/response stream.
  - `LiveFeed.tsx`: Real-time security event timeline (`TOOL_EVENT`, `TAINT_TRIGGERED`, `HONEYPOT_SERVED`, `TRAP_TRIGGERED`, `RUG_PULL_DETECTED`, `SHADOW_UPDATED`).
  - `ShadowDiff.tsx`: Inspects unified diffs + suspicious-code warnings and triggers Merge or Nuke.
  - `SetupAudit.tsx`: Pastes MCP config JSON to run `/api/audit` and copy the `shield_proxy.py`-wrapped config.
  - `Scorecard.tsx`: Displays benchmark comparison metrics from `benchmark_results.json`.
  - `ApprovalModal.tsx`: Handles `APPROVAL_REQUIRED` / `APPROVAL_RESOLVED` prompts in `naive` mode.

