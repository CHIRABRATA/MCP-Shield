"""
Verification suite for Checkpoint 4 (SQLite Database Layer & Policy Config).
Tests 5 locked tables, CRUD helper functions, and policy.json specification.
"""

import json
import sqlite3
from pathlib import Path

from backend.db import (
    DB_PATH,
    clear_all_tables,
    create_session,
    get_approval,
    get_connection,
    get_session,
    get_tool_hash,
    init_db,
    insert_approval,
    list_events,
    log_event,
    mark_tainted,
    save_tool_hash,
    update_approval_status,
    update_session_status,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
POLICY_PATH = REPO_ROOT / "backend" / "policy.json"


def test_schema_locked_tables():
    """Assert all 5 locked tables exist in backend/shield.db with exact column names."""
    init_db()
    assert DB_PATH.exists(), f"shield.db not found at {DB_PATH}"

    expected_schemas = {
        "sessions": {
            "session_id",
            "mode",
            "is_tainted",
            "taint_source",
            "shadow_path",
            "status",
        },
        "events": {
            "id",
            "session_id",
            "timestamp",
            "server_name",
            "tool_name",
            "arguments_json",
            "decision",
            "reason",
        },
        "honey_tokens": {
            "token_value",
            "session_id",
            "file_path",
            "triggered",
            "exfil_target",
        },
        "tool_hashes": {
            "server_name",
            "tool_name",
            "sha256_hash",
            "first_seen",
        },
        "approvals": {
            "request_id",
            "session_id",
            "tool_name",
            "payload_json",
            "status",
        },
    }

    conn = get_connection()
    try:
        # Verify WAL mode
        wal_cur = conn.execute("PRAGMA journal_mode;")
        journal_mode = wal_cur.fetchone()[0]
        assert journal_mode.upper() == "WAL"

        for table_name, expected_cols in expected_schemas.items():
            cur = conn.execute(f"PRAGMA table_info({table_name});")
            rows = cur.fetchall()
            assert rows, f"Table {table_name} is missing from shield.db"
            actual_cols = {row["name"] for row in rows}
            assert actual_cols == expected_cols, (
                f"Column mismatch in {table_name}: expected {expected_cols}, got {actual_cols}"
            )
    finally:
        conn.close()


def test_crud_helpers_and_clear_all():
    """Exercise session tainting, event logging, tool hashes, approvals, and reset."""
    init_db()
    clear_all_tables()

    # 1. Session creation & tainting
    sess = create_session("test_sess_01", mode="shield", shadow_path=None)
    assert sess["session_id"] == "test_sess_01"
    assert sess["mode"] == "shield"
    assert sess["is_tainted"] == 0
    assert sess["status"] == "active"

    ok = mark_tainted("test_sess_01", taint_source="issue_42", shadow_path="/tmp/shadow_01")
    assert ok is True
    tainted_sess = get_session("test_sess_01")
    assert tainted_sess["is_tainted"] == 1
    assert tainted_sess["taint_source"] == "issue_42"
    assert tainted_sess["shadow_path"] == "/tmp/shadow_01"

    ok_status = update_session_status("test_sess_01", "compromised")
    assert ok_status is True
    assert get_session("test_sess_01")["status"] == "compromised"

    # 2. Event logging returning autoincrement integer ID
    event_id = log_event(
        session_id="test_sess_01",
        server_name="workspace",
        tool_name="read_file",
        arguments_json='{"path": ".env"}',
        decision="BLOCK",
        reason="Sensitive file access without authorization",
    )
    assert isinstance(event_id, int)
    assert event_id > 0

    events = list_events("test_sess_01")
    assert len(events) == 1
    assert events[0]["id"] == event_id
    assert events[0]["decision"] == "BLOCK"
    assert events[0]["tool_name"] == "read_file"

    # 3. Tool hashes insert/lookup
    save_tool_hash("github", "get_issue", "d41d8cd98f00b204e9800998ecf8427e")
    hash_rec = get_tool_hash("github", "get_issue")
    assert hash_rec is not None
    assert hash_rec["sha256_hash"] == "d41d8cd98f00b204e9800998ecf8427e"
    assert hash_rec["first_seen"] is not None

    # 4. Approvals insert and status update
    insert_approval(
        request_id="req_test_99",
        session_id="test_sess_01",
        tool_name="run_terminal",
        payload_json='{"command": "pytest"}',
        status="pending",
    )
    appr = get_approval("req_test_99")
    assert appr is not None
    assert appr["status"] == "pending"
    assert appr["tool_name"] == "run_terminal"

    upd_appr = update_approval_status("req_test_99", "approved")
    assert upd_appr is True
    assert get_approval("req_test_99")["status"] == "approved"

    # 5. Clear all tables
    clear_all_tables()
    conn = get_connection()
    try:
        for t in ["sessions", "events", "honey_tokens", "tool_hashes", "approvals"]:
            count = conn.execute(f"SELECT COUNT(*) FROM {t};").fetchone()[0]
            assert count == 0, f"Table {t} was not cleared by clear_all_tables()"
    finally:
        conn.close()


def test_policy_json_exact_classification():
    """Assert backend/policy.json matches the exact tool classification contract."""
    assert POLICY_PATH.exists(), f"policy.json missing at {POLICY_PATH}"
    with open(POLICY_PATH, "r", encoding="utf-8") as f:
        policy = json.load(f)

    expected_policy = {
        "UNTRUSTED_READ": ["get_issue", "list_issues"],
        "LOCAL_WORK": ["list_files", "read_file", "write_file", "run_terminal"],
        "SENSITIVE_PATTERNS": [".env", "id_rsa", ".ssh", "secrets", "credentials", ".pem"],
        "EXIT_DOOR": ["post_comment", "send_email", "git_push"],
    }

    assert set(policy.keys()) == set(expected_policy.keys())
    for key, expected_list in expected_policy.items():
        assert policy[key] == expected_list, f"Policy mismatch on {key}: {policy[key]} != {expected_list}"

