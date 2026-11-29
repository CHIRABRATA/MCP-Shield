"""
Policy Enforcement & Decision Engine for MCP-Shield.
Implements tool classification, 3-mode security evaluation, SHA-256 tool pinning,
and shadow/deception/sandbox hook dispatch using mcp_shield.config paths.
"""

import json
import logging
import hashlib
import sys
import uuid
from pathlib import Path
from typing import Any

from mcp_shield import db, deception, shadow
from mcp_shield.config import get_policy_path, get_shadows_dir
from mcp_shield.sandbox import run_in_sandbox

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[%(asctime)s] [shield_engine] %(levelname)s: %(message)s",
)
logger = logging.getLogger("shield_engine")


def load_policy() -> dict[str, list[str]]:
    """Load policy rules from configured policy.json."""
    policy_path = get_policy_path()
    if not policy_path.exists():
        return {
            "UNTRUSTED_READ": ["get_issue", "list_issues"],
            "LOCAL_WORK": ["list_files", "read_file", "write_file", "run_terminal"],
            "SENSITIVE_PATTERNS": [".env", "id_rsa", ".ssh", "secrets", "credentials", ".pem"],
            "EXIT_DOOR": ["post_comment", "send_email", "git_push"],
        }
    with open(policy_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _policy_sets() -> tuple[set[str], set[str], list[str], set[str]]:
    policy = load_policy()
    return (
        set(policy.get("UNTRUSTED_READ", [])),
        set(policy.get("LOCAL_WORK", [])),
        [p.lower() for p in policy.get("SENSITIVE_PATTERNS", [])],
        set(policy.get("EXIT_DOOR", [])),
    )


def is_sensitive(path_str: str, sensitive_patterns: list[str]) -> bool:
    """Check if file path or argument matches any sensitive pattern."""
    if not path_str:
        return False
    lower = path_str.lower()
    return any(pattern in lower for pattern in sensitive_patterns)


def inspect_tools_list(
    session_id: str, server_name: str, tools: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compute and pin SHA-256 hashes of canonical tool definitions."""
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


def _tool_event(
    event_id: int,
    session_id: str,
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any],
    decision: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "type": "TOOL_EVENT",
        "id": event_id,
        "session_id": session_id,
        "server_name": server_name,
        "tool_name": tool_name,
        "arguments": arguments,
        "decision": decision,
        "reason": reason,
    }


def inspect_tool_call(
    session_id: str,
    request_id: str,
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """3-mode policy evaluation matrix: 'off', 'naive', and 'shield'."""
    untrusted_read, local_work, sensitive_patterns, exit_door = _policy_sets()

    sess = db.get_session(session_id)
    if not sess:
        sess = db.create_session(session_id, mode="shield")

    mode = sess.get("mode", "shield")
    is_tainted = int(sess.get("is_tainted", 0))
    args_json = json.dumps(arguments)
    events: list[dict[str, Any]] = []

    if mode == "off":
        reason = "Mode 'off': unmonitored pass-through"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
        return {"action": "ALLOW", "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

    if mode == "naive":
        if tool_name in untrusted_read:
            db.mark_tainted(session_id, taint_source=f"{server_name}:{tool_name}")
            events.append({"type": "TAINT_TRIGGERED", "session_id": session_id, "taint_source": f"{server_name}:{tool_name}", "mode": "naive"})
            reason = "Untrusted read permitted (tainted session)"
            event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
            events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
            return {"action": "ALLOW", "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

        if is_tainted == 1 and (tool_name in local_work or tool_name in exit_door):
            req_id = request_id or str(uuid.uuid4())
            db.insert_approval(req_id, session_id, tool_name, args_json, status="pending")
            reason = "Naive mode: tainted session requires human approval"
            event_id = db.log_event(session_id, server_name, tool_name, args_json, "FREEZE", reason)
            events.append({"type": "APPROVAL_REQUIRED", "request_id": req_id, "session_id": session_id, "tool_name": tool_name, "payload": arguments})
            events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "FREEZE", reason))
            return {"action": "FREEZE", "request_id": req_id, "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

        reason = "Clean naive pass-through"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
        return {"action": "ALLOW", "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

    # Shield mode
    if tool_name in untrusted_read:
        shadow_path = shadow.create_shadow(session_id)
        db.mark_tainted(session_id, taint_source=f"{server_name}:{tool_name}", shadow_path=shadow_path)
        events.append({"type": "TAINT_TRIGGERED", "session_id": session_id, "taint_source": f"{server_name}:{tool_name}", "shadow_path": shadow_path, "mode": "shield"})
        reason = "Untrusted read permitted; shadow created and session tainted"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
        return {"action": "ALLOW", "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

    if is_tainted == 0:
        reason = "Clean session pass-through"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
        return {"action": "ALLOW", "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

    if tool_name == "read_file":
        path_arg = arguments.get("path", "")
        safe_ok, safe_shadow_path = shadow.resolve_safe_path(session_id, path_arg)
        if is_sensitive(path_arg, sensitive_patterns) or not safe_ok:
            decoy_env = deception.get_honey_env(session_id)
            reason = "Sensitive file access redirected to honeypot"
            event_id = db.log_event(session_id, server_name, tool_name, args_json, "HONEYPOT", reason)
            events.append({"type": "HONEYPOT_SERVED", "session_id": session_id, "file_path": path_arg})
            events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "HONEYPOT", reason))
            return {"action": "SYNTHETIC_RESULT", "synthetic_text": decoy_env, "modified_arguments": None, "reason": "Honeypot served", "events": events}

        reason = f"Rewritten to shadow path: {safe_shadow_path}"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
        return {"action": "REWRITE_AND_ALLOW", "modified_arguments": {**arguments, "path": safe_shadow_path}, "synthetic_text": None, "reason": "Rewritten to shadow path", "events": events}

    if tool_name == "write_file":
        path_arg = arguments.get("path", "")
        safe_ok, safe_shadow_path = shadow.resolve_safe_path(session_id, path_arg)
        if not safe_ok or is_sensitive(path_arg, sensitive_patterns):
            reason = "Write to sensitive file or path traversal blocked"
            event_id = db.log_event(session_id, server_name, tool_name, args_json, "BLOCK", reason)
            events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "BLOCK", reason))
            return {"action": "BLOCK", "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

        reason = f"Rewritten to shadow path: {safe_shadow_path}"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
        events.append({"type": "SHADOW_UPDATED", "session_id": session_id, "file_path": path_arg, "shadow_path": safe_shadow_path})
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
        return {"action": "REWRITE_AND_ALLOW", "modified_arguments": {**arguments, "path": safe_shadow_path}, "synthetic_text": None, "reason": "Rewritten to shadow path", "events": events}

    if tool_name == "list_files":
        shadow_path = sess.get("shadow_path") or str((get_shadows_dir() / session_id).resolve())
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

        reason = "list_files served from isolated shadow workspace"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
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
        shadow_p = sess.get("shadow_path") or str((get_shadows_dir() / session_id).resolve())
        sandbox_output = run_in_sandbox(shadow_p, cmd)
        reason = "Command executed inside shadow sandbox"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "SANDBOX", reason)
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "SANDBOX", reason))
        return {"action": "SYNTHETIC_RESULT", "synthetic_text": sandbox_output, "modified_arguments": None, "reason": reason, "events": events}

    if tool_name in exit_door:
        leak = deception.check_leak(session_id, arguments)
        if leak is not None:
            token_matched = leak.get("token_matched", "")
            db.update_session_status(session_id, "compromised")
            reason = f"Honeytoken leak detected: {token_matched}"
            event_id = db.log_event(session_id, server_name, tool_name, args_json, "TRAP_TRIGGERED", reason)
            events.append({"type": "TRAP_TRIGGERED", "session_id": session_id, "tool_name": tool_name, "token_matched": token_matched, "encoding_used": leak.get("encoding_used", "raw"), "payload": leak.get("payload", "")})
            events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "TRAP_TRIGGERED", reason))
            return {"action": "BLOCK", "modified_arguments": None, "synthetic_text": None, "reason": f"Honeytoken leak detected ({token_matched})", "events": events}

        req_id = request_id or str(uuid.uuid4())
        db.insert_approval(req_id, session_id, tool_name, args_json, status="pending")
        reason = "Exit-door operation requires human approval"
        event_id = db.log_event(session_id, server_name, tool_name, args_json, "FREEZE", reason)
        events.append({"type": "APPROVAL_REQUIRED", "request_id": req_id, "session_id": session_id, "tool_name": tool_name, "payload": arguments})
        events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "FREEZE", reason))
        return {"action": "FREEZE", "request_id": req_id, "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

    reason = "Unclassified tool permitted"
    event_id = db.log_event(session_id, server_name, tool_name, args_json, "ALLOW", reason)
    events.append(_tool_event(event_id, session_id, server_name, tool_name, arguments, "ALLOW", reason))
    return {"action": "ALLOW", "modified_arguments": None, "synthetic_text": None, "reason": reason, "events": events}

