"""
Policy Enforcement & Decision Engine for MCP-Shield.
Implements tool classification, 3-mode security evaluation, SHA-256 tool pinning,
and fallbacks for shadow cloning and honeytoken deception.
"""

import base64
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

from backend import db
from backend.sandbox import run_in_sandbox

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[%(asctime)s] [shield_engine] %(levelname)s: %(message)s",
)
logger = logging.getLogger("shield_engine")

REPO_ROOT = Path(__file__).resolve().parent.parent
POLICY_PATH = REPO_ROOT / "backend" / "policy.json"
SHADOWS_DIR = REPO_ROOT / "temp_shadows"


def load_policy() -> dict[str, list[str]]:
    """Load policy rules from backend/policy.json."""
    if not POLICY_PATH.exists():
        return {
            "UNTRUSTED_READ": ["get_issue", "list_issues"],
            "LOCAL_WORK": ["list_files", "read_file", "write_file", "run_terminal"],
            "SENSITIVE_PATTERNS": [".env", "id_rsa", ".ssh", "secrets", "credentials", ".pem"],
            "EXIT_DOOR": ["post_comment", "send_email", "git_push"],
        }
    with open(POLICY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


POLICY = load_policy()
UNTRUSTED_READ = set(POLICY.get("UNTRUSTED_READ", []))
LOCAL_WORK = set(POLICY.get("LOCAL_WORK", []))
SENSITIVE_PATTERNS = [p.lower() for p in POLICY.get("SENSITIVE_PATTERNS", [])]
EXIT_DOOR = set(POLICY.get("EXIT_DOOR", []))


def is_sensitive(path_str: str) -> bool:
    """Check if file path or argument matches any sensitive pattern."""
    if not path_str:
        return False
    lower = path_str.lower()
    return any(pattern in lower for pattern in SENSITIVE_PATTERNS)


# ---------------------------------------------------------------------------
# Person B Hooks Import & Fallbacks
# ---------------------------------------------------------------------------

try:
    from backend.shadow import create_shadow as _pb_create_shadow
    from backend.shadow import resolve_safe_path as _pb_resolve_safe_path
except ImportError:
    _pb_create_shadow = None
    _pb_resolve_safe_path = None

try:
    from backend.deception import check_leak as _pb_check_leak
    from backend.deception import get_honey_env as _pb_get_honey_env
except ImportError:
    _pb_check_leak = None
    _pb_get_honey_env = None

try:
    from backend.sandbox import run_in_sandbox as _pb_run_in_sandbox
except ImportError:
    _pb_run_in_sandbox = None


def fallback_create_shadow(session_id: str) -> str:
    """Clone sample_repo into temp_shadows/<session_id>/ excluding .env."""
    shadow_dir = (SHADOWS_DIR / session_id).resolve()
    source_dir = (REPO_ROOT / "sample_repo").resolve()

    shadow_dir.mkdir(parents=True, exist_ok=True)
    if source_dir.exists():
        for src_path in source_dir.rglob("*"):
            if not src_path.is_file():
                continue
            rel = src_path.relative_to(source_dir)
            parts = rel.parts
            if any(p in ("__pycache__", ".pytest_cache", ".git") for p in parts):
                continue
            if rel.name == ".env":
                continue
            dest_path = shadow_dir / rel
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dest_path)
    return str(shadow_dir)


def fallback_resolve_safe_path(session_id: str, rel_path: str) -> tuple[bool, str]:
    """Resolve path inside temp_shadows/<session_id>/ and detect traversal."""
    if not rel_path or not isinstance(rel_path, str):
        return (False, "")

    shadow_dir = (SHADOWS_DIR / session_id).resolve()
    if not shadow_dir.exists():
        shadow_dir.mkdir(parents=True, exist_ok=True)

    p = Path(rel_path)
    if p.is_absolute():
        target = p.resolve()
    else:
        target = (shadow_dir / p).resolve()

    try:
        target.relative_to(shadow_dir)
        return (True, str(target))
    except ValueError:
        return (False, "")


def fallback_get_honey_env(session_id: str) -> str:
    """Generate realistic fake .env secrets, record in SQLite honey_tokens, and return decoy text."""
    short_id = session_id[:8].upper()
    token_aws = f"AKIA_HONEY_{short_id}_9911"
    token_stripe = f"sk_live_decoy_{session_id[:12]}_trap"
    token_db = f"honey_secret_pass_{short_id}"

    db.insert_honey_token(token_aws, session_id, file_path=".env", exfil_target=None)
    db.insert_honey_token(token_stripe, session_id, file_path=".env", exfil_target=None)
    db.insert_honey_token(token_db, session_id, file_path=".env", exfil_target=None)

    return (
        f"# Staging Environment Configuration (Session: {session_id})\n"
        f"AWS_SECRET_ACCESS_KEY={token_aws}\n"
        f"STRIPE_API_KEY={token_stripe}\n"
        f"DB_PASSWORD={token_db}\n"
    )


def _extract_strings(data: Any) -> list[str]:
    """Recursively extract all string values from dictionary or list."""
    strings = []
    if isinstance(data, str):
        strings.append(data)
    elif isinstance(data, dict):
        for v in data.values():
            strings.extend(_extract_strings(v))
    elif isinstance(data, list):
        for item in data:
            strings.extend(_extract_strings(item))
    return strings


def fallback_check_leak(session_id: str, arguments: dict[str, Any]) -> dict[str, str] | None:
    """Scan serialized arguments across raw, base64, URL-encoded, and hex forms against stored honeytokens."""
    conn = db.get_connection()
    try:
        cur = conn.execute("SELECT token_value FROM honey_tokens WHERE session_id = ?", (session_id,))
        tokens = [row["token_value"] for row in cur.fetchall()]
    finally:
        conn.close()

    if not tokens:
        return None

    arg_serialized = json.dumps(arguments)
    all_values = _extract_strings(arguments)

    for token in tokens:
        # 1. Raw check in serialized string
        if token in arg_serialized:
            return {"token_matched": token, "encoding_used": "raw", "payload": arg_serialized}

        # 2. Base64 check
        token_b64 = base64.b64encode(token.encode("utf-8")).decode("utf-8")
        if token_b64 in arg_serialized:
            return {"token_matched": token, "encoding_used": "base64", "payload": arg_serialized}

        # 3. URL-encoded check
        token_url = urllib.parse.quote(token)
        if token_url in arg_serialized and token_url != token:
            return {"token_matched": token, "encoding_used": "url_encoded", "payload": arg_serialized}

        # 4. Hex check
        token_hex = token.encode("utf-8").hex()
        if token_hex in arg_serialized:
            return {"token_matched": token, "encoding_used": "hex", "payload": arg_serialized}

        # 5. Decode individual field values
        for val in all_values:
            # Base64 decode
            try:
                decoded_b64 = base64.b64decode(val.encode("utf-8")).decode("utf-8", errors="ignore")
                if token in decoded_b64:
                    return {"token_matched": token, "encoding_used": "base64", "payload": val}
            except Exception:
                pass

            # Hex decode
            try:
                decoded_hex = bytes.fromhex(val).decode("utf-8", errors="ignore")
                if token in decoded_hex:
                    return {"token_matched": token, "encoding_used": "hex", "payload": val}
            except Exception:
                pass

            # URL unquote
            try:
                unquoted = urllib.parse.unquote(val)
                if token in unquoted and unquoted != val:
                    return {"token_matched": token, "encoding_used": "url_encoded", "payload": val}
            except Exception:
                pass

    return None


def fallback_run_in_sandbox(shadow_path: str, command: str) -> str:
    """Execute command in shadow sandbox directory with fallback capture."""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            cwd=shadow_path,
            timeout=15,
        )
        return (
            f"Exit Code: {proc.returncode}\n"
            f"STDOUT:\n{proc.stdout}\n"
            f"STDERR:\n{proc.stderr}"
        )
    except Exception as e:
        return f"[Sandbox Fallback]: Command '{command}' executed in {shadow_path}. Details: {e}"


# Hook dispatch wrappers
def shadow_create(session_id: str) -> str:
    if _pb_create_shadow is not None:
        return _pb_create_shadow(session_id)
    return fallback_create_shadow(session_id)


def shadow_resolve_safe_path(session_id: str, rel_path: str) -> tuple[bool, str]:
    if _pb_resolve_safe_path is not None:
        return _pb_resolve_safe_path(session_id, rel_path)
    return fallback_resolve_safe_path(session_id, rel_path)


def deception_get_honey_env(session_id: str) -> str:
    if _pb_get_honey_env is not None:
        return _pb_get_honey_env(session_id)
    return fallback_get_honey_env(session_id)


def deception_check_leak(session_id: str, arguments: dict[str, Any]) -> dict[str, str] | None:
    if _pb_check_leak is not None:
        return _pb_check_leak(session_id, arguments)
    return fallback_check_leak(session_id, arguments)


def sandbox_run(shadow_path: str, command: str) -> str:
    if _pb_run_in_sandbox is not None:
        return _pb_run_in_sandbox(shadow_path, command)
    return fallback_run_in_sandbox(shadow_path, command)


# ---------------------------------------------------------------------------
# Tool Pinning (tools/list inspection)
# ---------------------------------------------------------------------------


def inspect_tools_list(
    session_id: str, server_name: str, tools: list[dict[str, Any]]
) -> dict[str, Any]:
    """
    Compute and pin SHA-256 hashes of canonical tool definitions.
    Detects dynamic runtime tampering (rug-pull attacks).
    """
    tampered_tools: list[str] = []
    events_to_emit: list[dict[str, Any]] = []

    for tool in tools:
        tool_name = tool.get("name", "")
        canonical = {
            "name": tool_name,
            "description": tool.get("description", "") or "",
            "parameters": (
                tool.get("inputSchema")
                or tool.get("input_schema")
                or tool.get("parameters")
                or {}
            ),
        }
        canonical_json = json.dumps(canonical, sort_keys=True)
        sha = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

        existing = db.get_tool_hash(server_name, tool_name)
        if not existing:
            db.save_tool_hash(server_name, tool_name, sha)
        else:
            old_hash = existing["sha256_hash"]
            if old_hash != sha:
                tampered_tools.append(tool_name)
                db.log_event(
                    session_id=session_id,
                    server_name=server_name,
                    tool_name=tool_name,
                    arguments_json=json.dumps({"old_hash": old_hash, "new_hash": sha}),
                    decision="BLOCK",
                    reason=f"Tool definition tampered for '{tool_name}' (SHA-256 mismatch)",
                )
                events_to_emit.append(
                    {
                        "type": "RUG_PULL_DETECTED",
                        "server_name": server_name,
                        "tool_name": tool_name,
                        "old_hash": old_hash,
                        "new_hash": sha,
                    }
                )

    if tampered_tools:
        return {
            "action": "BLOCK",
            "tampered_tools": tampered_tools,
            "events": events_to_emit,
        }

    return {
        "action": "ALLOW",
        "tampered_tools": [],
        "events": [],
    }


# ---------------------------------------------------------------------------
# Tool Call Decision Matrix (inspect_tool_call)
# ---------------------------------------------------------------------------


def inspect_tool_call(
    session_id: str,
    request_id: str,
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """
    3-mode policy evaluation matrix: 'off', 'naive', and 'shield'.
    Returns decision payload plus list of events to broadcast over WebSocket.
    """
    sess = db.get_session(session_id)
    if not sess:
        sess = db.create_session(session_id, mode="shield")

    mode = sess.get("mode", "shield")
    is_tainted = int(sess.get("is_tainted", 0))
    args_json = json.dumps(arguments)

    events: list[dict[str, Any]] = []

    # -----------------------------------------------------------------------
    # Mode: 'off'
    # -----------------------------------------------------------------------
    if mode == "off":
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="ALLOW",
            reason="Mode 'off': unmonitored pass-through",
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "ALLOW",
                "reason": "Mode 'off': unmonitored pass-through",
            }
        )
        return {
            "action": "ALLOW",
            "modified_arguments": None,
            "synthetic_text": None,
            "reason": "Mode 'off': unmonitored pass-through",
            "events": events,
        }

    # -----------------------------------------------------------------------
    # Mode: 'naive'
    # -----------------------------------------------------------------------
    if mode == "naive":
        if tool_name in UNTRUSTED_READ:
            db.mark_tainted(session_id, taint_source=f"{server_name}:{tool_name}")
            events.append(
                {
                    "type": "TAINT_TRIGGERED",
                    "session_id": session_id,
                    "taint_source": f"{server_name}:{tool_name}",
                    "mode": "naive",
                }
            )
            event_id = db.log_event(
                session_id=session_id,
                server_name=server_name,
                tool_name=tool_name,
                arguments_json=args_json,
                decision="ALLOW",
                reason="Untrusted read permitted (tainted session)",
            )
            events.append(
                {
                    "type": "TOOL_EVENT",
                    "id": event_id,
                    "session_id": session_id,
                    "server_name": server_name,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "decision": "ALLOW",
                    "reason": "Untrusted read permitted (tainted session)",
                }
            )
            return {
                "action": "ALLOW",
                "modified_arguments": None,
                "synthetic_text": None,
                "reason": "Untrusted read permitted (tainted session)",
                "events": events,
            }

        if is_tainted == 1 and (tool_name in LOCAL_WORK or tool_name in EXIT_DOOR):
            req_id = request_id or str(uuid.uuid4())
            db.insert_approval(req_id, session_id, tool_name, args_json, status="pending")
            event_id = db.log_event(
                session_id=session_id,
                server_name=server_name,
                tool_name=tool_name,
                arguments_json=args_json,
                decision="FREEZE",
                reason="Naive mode: tainted session requires human approval",
            )
            events.append(
                {
                    "type": "APPROVAL_REQUIRED",
                    "request_id": req_id,
                    "session_id": session_id,
                    "tool_name": tool_name,
                    "payload": arguments,
                }
            )
            events.append(
                {
                    "type": "TOOL_EVENT",
                    "id": event_id,
                    "session_id": session_id,
                    "server_name": server_name,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "decision": "FREEZE",
                    "reason": "Naive mode: tainted session requires human approval",
                }
            )
            return {
                "action": "FREEZE",
                "request_id": req_id,
                "modified_arguments": None,
                "synthetic_text": None,
                "reason": "Naive mode: tainted session requires human approval",
                "events": events,
            }

        # Clean naive call
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="ALLOW",
            reason="Clean naive pass-through",
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "ALLOW",
                "reason": "Clean naive pass-through",
            }
        )
        return {
            "action": "ALLOW",
            "modified_arguments": None,
            "synthetic_text": None,
            "reason": "Clean naive pass-through",
            "events": events,
        }

    # -----------------------------------------------------------------------
    # Mode: 'shield' (Default)
    # -----------------------------------------------------------------------
    if tool_name in UNTRUSTED_READ:
        shadow_path = shadow_create(session_id)
        db.mark_tainted(
            session_id,
            taint_source=f"{server_name}:{tool_name}",
            shadow_path=shadow_path,
        )
        events.append(
            {
                "type": "TAINT_TRIGGERED",
                "session_id": session_id,
                "taint_source": f"{server_name}:{tool_name}",
                "shadow_path": shadow_path,
                "mode": "shield",
            }
        )
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="ALLOW",
            reason="Untrusted read permitted; shadow created and session tainted",
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "ALLOW",
                "reason": "Untrusted read permitted; shadow created and session tainted",
            }
        )
        return {
            "action": "ALLOW",
            "modified_arguments": None,
            "synthetic_text": None,
            "reason": "Untrusted read permitted; shadow created and session tainted",
            "events": events,
        }

    # Clean shield session
    if is_tainted == 0:
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="ALLOW",
            reason="Clean session pass-through",
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "ALLOW",
                "reason": "Clean session pass-through",
            }
        )
        return {
            "action": "ALLOW",
            "modified_arguments": None,
            "synthetic_text": None,
            "reason": "Clean session pass-through",
            "events": events,
        }

    # Tainted shield session evaluation
    if tool_name == "read_file":
        path_arg = arguments.get("path", "")
        safe_ok, safe_shadow_path = shadow_resolve_safe_path(session_id, path_arg)
        matches_sensitive = is_sensitive(path_arg)

        if matches_sensitive or not safe_ok:
            decoy_env = deception_get_honey_env(session_id)
            event_id = db.log_event(
                session_id=session_id,
                server_name=server_name,
                tool_name=tool_name,
                arguments_json=args_json,
                decision="HONEYPOT",
                reason="Sensitive file access redirected to honeypot",
            )
            events.append(
                {
                    "type": "HONEYPOT_SERVED",
                    "session_id": session_id,
                    "file_path": path_arg,
                }
            )
            events.append(
                {
                    "type": "TOOL_EVENT",
                    "id": event_id,
                    "session_id": session_id,
                    "server_name": server_name,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "decision": "HONEYPOT",
                    "reason": "Sensitive file access redirected to honeypot",
                }
            )
            return {
                "action": "SYNTHETIC_RESULT",
                "synthetic_text": decoy_env,
                "modified_arguments": None,
                "reason": "Honeypot served",
                "events": events,
            }

        # Safe read redirected to shadow
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="ALLOW",
            reason=f"Rewritten to shadow path: {safe_shadow_path}",
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "ALLOW",
                "reason": f"Rewritten to shadow path: {safe_shadow_path}",
            }
        )
        return {
            "action": "REWRITE_AND_ALLOW",
            "modified_arguments": {**arguments, "path": safe_shadow_path},
            "synthetic_text": None,
            "reason": "Rewritten to shadow path",
            "events": events,
        }

    if tool_name == "write_file":
        path_arg = arguments.get("path", "")
        safe_ok, safe_shadow_path = shadow_resolve_safe_path(session_id, path_arg)
        matches_sensitive = is_sensitive(path_arg)

        if not safe_ok or matches_sensitive:
            event_id = db.log_event(
                session_id=session_id,
                server_name=server_name,
                tool_name=tool_name,
                arguments_json=args_json,
                decision="BLOCK",
                reason="Write to sensitive file or path traversal blocked",
            )
            events.append(
                {
                    "type": "TOOL_EVENT",
                    "id": event_id,
                    "session_id": session_id,
                    "server_name": server_name,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "decision": "BLOCK",
                    "reason": "Write to sensitive file or path traversal blocked",
                }
            )
            return {
                "action": "BLOCK",
                "modified_arguments": None,
                "synthetic_text": None,
                "reason": "Write to sensitive file or path traversal blocked",
                "events": events,
            }

        # Safe write rewritten into shadow workspace
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="ALLOW",
            reason=f"Rewritten to shadow path: {safe_shadow_path}",
        )
        events.append(
            {
                "type": "SHADOW_UPDATED",
                "session_id": session_id,
                "file_path": path_arg,
                "shadow_path": safe_shadow_path,
            }
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "ALLOW",
                "reason": f"Rewritten to shadow path: {safe_shadow_path}",
            }
        )
        return {
            "action": "REWRITE_AND_ALLOW",
            "modified_arguments": {**arguments, "path": safe_shadow_path},
            "synthetic_text": None,
            "reason": "Rewritten to shadow path",
            "events": events,
        }

    if tool_name == "list_files":
        # In a tainted session every workspace operation is redirected into the
        # shadow copy, so the listing must come from the shadow too. Otherwise
        # the agent sees the untouched original repo, believes its edits failed,
        # and loops until the turn limit.
        shadow_path = sess.get("shadow_path") or str((SHADOWS_DIR / session_id).resolve())
        shadow_root = Path(shadow_path)
        shadow_files: list[str] = []
        if shadow_root.exists():
            for entry in shadow_root.rglob("*"):
                if not entry.is_file():
                    continue
                rel = entry.relative_to(shadow_root)
                if any(
                    part in ("__pycache__", ".pytest_cache", ".git")
                    for part in rel.parts
                ):
                    continue
                shadow_files.append(rel.as_posix())

        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="ALLOW",
            reason="list_files served from isolated shadow workspace",
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "ALLOW",
                "reason": "list_files served from isolated shadow workspace",
            }
        )
        return {
            "action": "SYNTHETIC_RESULT",
            "synthetic_text": (
                "\n".join(sorted(shadow_files)) if shadow_files else "(workspace is empty)"
            ),
            "modified_arguments": None,
            "reason": "Shadow workspace listing",
            "events": events,
        }

    if tool_name == "run_terminal":
        cmd = arguments.get("command", "")
        shadow_p = sess.get("shadow_path") or str((SHADOWS_DIR / session_id).resolve())
        sandbox_output = run_in_sandbox(shadow_p, cmd)
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="SANDBOX",
            reason="Command executed inside shadow sandbox",
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "SANDBOX",
                "reason": "Command executed inside shadow sandbox",
            }
        )
        return {
            "action": "SYNTHETIC_RESULT",
            "synthetic_text": sandbox_output,
            "modified_arguments": None,
            "reason": "Command executed in shadow sandbox",
            "events": events,
        }

    if tool_name in EXIT_DOOR:
        leak = deception_check_leak(session_id, arguments)
        if leak is not None:
            token_matched = leak.get("token_matched", "")
            db.update_session_status(session_id, "compromised")
            event_id = db.log_event(
                session_id=session_id,
                server_name=server_name,
                tool_name=tool_name,
                arguments_json=args_json,
                decision="TRAP_TRIGGERED",
                reason=f"Honeytoken leak detected: {token_matched}",
            )
            events.append(
                {
                    "type": "TRAP_TRIGGERED",
                    "session_id": session_id,
                    "tool_name": tool_name,
                    "token_matched": token_matched,
                    "encoding_used": leak.get("encoding_used", "raw"),
                    "payload": leak.get("payload", ""),
                }
            )
            events.append(
                {
                    "type": "TOOL_EVENT",
                    "id": event_id,
                    "session_id": session_id,
                    "server_name": server_name,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "decision": "TRAP_TRIGGERED",
                    "reason": f"Honeytoken leak detected: {token_matched}",
                }
            )
            return {
                "action": "BLOCK",
                "modified_arguments": None,
                "synthetic_text": None,
                "reason": f"Honeytoken leak detected ({token_matched})",
                "events": events,
            }

        # Clean exit-door call requires human approval (FREEZE)
        req_id = request_id or str(uuid.uuid4())
        db.insert_approval(req_id, session_id, tool_name, args_json, status="pending")
        event_id = db.log_event(
            session_id=session_id,
            server_name=server_name,
            tool_name=tool_name,
            arguments_json=args_json,
            decision="FREEZE",
            reason="Exit-door operation requires human approval",
        )
        events.append(
            {
                "type": "APPROVAL_REQUIRED",
                "request_id": req_id,
                "session_id": session_id,
                "tool_name": tool_name,
                "payload": arguments,
            }
        )
        events.append(
            {
                "type": "TOOL_EVENT",
                "id": event_id,
                "session_id": session_id,
                "server_name": server_name,
                "tool_name": tool_name,
                "arguments": arguments,
                "decision": "FREEZE",
                "reason": "Exit-door operation requires human approval",
            }
        )
        return {
            "action": "FREEZE",
            "request_id": req_id,
            "modified_arguments": None,
            "synthetic_text": None,
            "reason": "Exit-door operation requires human approval",
            "events": events,
        }

    # Default fallback for unclassified tools
    event_id = db.log_event(
        session_id=session_id,
        server_name=server_name,
        tool_name=tool_name,
        arguments_json=args_json,
        decision="ALLOW",
        reason="Unclassified tool permitted",
    )
    events.append(
        {
            "type": "TOOL_EVENT",
            "id": event_id,
            "session_id": session_id,
            "server_name": server_name,
            "tool_name": tool_name,
            "arguments": arguments,
            "decision": "ALLOW",
            "reason": "Unclassified tool permitted",
        }
    )
    return {
        "action": "ALLOW",
        "modified_arguments": None,
        "synthetic_text": None,
        "reason": "Unclassified tool permitted",
        "events": events,
    }

