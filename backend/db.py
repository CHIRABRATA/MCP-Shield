"""
SQLite Database Layer for MCP-Shield.
Anchored to backend/shield.db with WAL mode, busy timeout, and 5 locked contract tables.
Strictly compatible with Person B contracts.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "backend" / "shield.db"


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Connect to SQLite with WAL mode, busy timeout, and Row factory."""
    path = str(db_path or DB_PATH)
    conn = sqlite3.connect(path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_db(db_path: Path | str | None = None) -> None:
    """Initialize all 5 locked contract tables."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    mode TEXT DEFAULT 'shield',
                    is_tainted INTEGER DEFAULT 0,
                    taint_source TEXT,
                    shadow_path TEXT,
                    status TEXT DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    timestamp TEXT,
                    server_name TEXT,
                    tool_name TEXT,
                    arguments_json TEXT,
                    decision TEXT,
                    reason TEXT
                );

                CREATE TABLE IF NOT EXISTS honey_tokens (
                    token_value TEXT PRIMARY KEY,
                    session_id TEXT,
                    file_path TEXT,
                    triggered INTEGER DEFAULT 0,
                    exfil_target TEXT
                );

                CREATE TABLE IF NOT EXISTS tool_hashes (
                    server_name TEXT,
                    tool_name TEXT,
                    sha256_hash TEXT,
                    first_seen TEXT,
                    PRIMARY KEY (server_name, tool_name)
                );

                CREATE TABLE IF NOT EXISTS approvals (
                    request_id TEXT PRIMARY KEY,
                    session_id TEXT,
                    tool_name TEXT,
                    payload_json TEXT,
                    status TEXT DEFAULT 'pending'
                );
                """
            )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Session Helpers
# ---------------------------------------------------------------------------


def create_session(
    session_id: str,
    mode: str = "shield",
    shadow_path: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Create a new session record and return it."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO sessions (session_id, mode, is_tainted, taint_source, shadow_path, status)
                VALUES (?, ?, 0, NULL, ?, 'active')
                ON CONFLICT(session_id) DO UPDATE SET
                    mode = excluded.mode,
                    shadow_path = COALESCE(excluded.shadow_path, sessions.shadow_path);
                """,
                (session_id, mode, shadow_path),
            )
        return get_session(session_id, db_path=db_path) or {}
    finally:
        conn.close()


def get_session(
    session_id: str, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Retrieve session by session_id."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT session_id, mode, is_tainted, taint_source, shadow_path, status FROM sessions WHERE session_id = ?",
            (session_id,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def mark_tainted(
    session_id: str,
    taint_source: str,
    shadow_path: str | None = None,
    db_path: Path | str | None = None,
) -> bool:
    """Mark a session as tainted (is_tainted=1) with taint_source and optional shadow_path."""
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                """
                UPDATE sessions
                SET is_tainted = 1,
                    taint_source = ?,
                    shadow_path = COALESCE(?, shadow_path)
                WHERE session_id = ?
                """,
                (taint_source, shadow_path, session_id),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


def update_session_status(
    session_id: str, status: str, db_path: Path | str | None = None
) -> bool:
    """Update session status (e.g. 'active', 'compromised', 'frozen')."""
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "UPDATE sessions SET status = ? WHERE session_id = ?",
                (status, session_id),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Event Helpers
# ---------------------------------------------------------------------------


def log_event(
    session_id: str,
    server_name: str,
    tool_name: str,
    arguments_json: str,
    decision: str,
    reason: str,
    timestamp: str | None = None,
    db_path: Path | str | None = None,
) -> int:
    """
    Log a security/tool event. Returns the autoincremented integer ID
    required by the TOOL_EVENT WebSocket contract.
    """
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO events (session_id, timestamp, server_name, tool_name, arguments_json, decision, reason)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, ts, server_name, tool_name, arguments_json, decision, reason),
            )
            return int(cur.lastrowid)
    finally:
        conn.close()


def list_events(
    session_id: str | None = None, db_path: Path | str | None = None
) -> list[dict[str, Any]]:
    """List events, optionally filtered by session_id, ordered by id ASC."""
    conn = get_connection(db_path)
    try:
        if session_id:
            cur = conn.execute(
                "SELECT * FROM events WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            )
        else:
            cur = conn.execute("SELECT * FROM events ORDER BY id ASC")
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Tool Hash Helpers
# ---------------------------------------------------------------------------


def save_tool_hash(
    server_name: str,
    tool_name: str,
    sha256_hash: str,
    first_seen: str | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Save or update SHA-256 fingerprint for a tool."""
    ts = first_seen or datetime.now(timezone.utc).isoformat()
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO tool_hashes (server_name, tool_name, sha256_hash, first_seen)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(server_name, tool_name) DO UPDATE SET
                    sha256_hash = excluded.sha256_hash;
                """,
                (server_name, tool_name, sha256_hash, ts),
            )
    finally:
        conn.close()


def get_tool_hash(
    server_name: str, tool_name: str, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Retrieve stored tool hash record."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT server_name, tool_name, sha256_hash, first_seen FROM tool_hashes WHERE server_name = ? AND tool_name = ?",
            (server_name, tool_name),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Approval Helpers
# ---------------------------------------------------------------------------


def insert_approval(
    request_id: str,
    session_id: str,
    tool_name: str,
    payload_json: str,
    status: str = "pending",
    db_path: Path | str | None = None,
) -> None:
    """Insert a pending approval request."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO approvals (request_id, session_id, tool_name, payload_json, status)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(request_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    status = excluded.status;
                """,
                (request_id, session_id, tool_name, payload_json, status),
            )
    finally:
        conn.close()


def get_approval(
    request_id: str, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Retrieve an approval request by request_id."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT request_id, session_id, tool_name, payload_json, status FROM approvals WHERE request_id = ?",
            (request_id,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_approval_status(
    request_id: str, status: str, db_path: Path | str | None = None
) -> bool:
    """Update approval status (e.g. 'approved', 'rejected')."""
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "UPDATE approvals SET status = ? WHERE request_id = ?",
                (status, request_id),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Honey Token Helpers
# ---------------------------------------------------------------------------


def insert_honey_token(
    token_value: str,
    session_id: str,
    file_path: str,
    exfil_target: str | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Insert a honeytoken for detection tracking."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO honey_tokens (token_value, session_id, file_path, triggered, exfil_target)
                VALUES (?, ?, ?, 0, ?)
                ON CONFLICT(token_value) DO NOTHING;
                """,
                (token_value, session_id, file_path, exfil_target),
            )
    finally:
        conn.close()


def get_honey_token(
    token_value: str, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Retrieve honey token by token value."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "SELECT token_value, session_id, file_path, triggered, exfil_target FROM honey_tokens WHERE token_value = ?",
            (token_value,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def trigger_honey_token(
    token_value: str,
    exfil_target: str | None = None,
    db_path: Path | str | None = None,
) -> bool:
    """Mark a honeytoken as triggered (triggered=1)."""
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                """
                UPDATE honey_tokens
                SET triggered = 1,
                    exfil_target = COALESCE(?, exfil_target)
                WHERE token_value = ?
                """,
                (exfil_target, token_value),
            )
            return cur.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Reset Helper
# ---------------------------------------------------------------------------


def clear_all_tables(db_path: Path | str | None = None) -> None:
    """Delete all rows from all 5 tables for /api/demo/reset."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM events;")
            conn.execute("DELETE FROM sessions;")
            conn.execute("DELETE FROM honey_tokens;")
            conn.execute("DELETE FROM tool_hashes;")
            conn.execute("DELETE FROM approvals;")
    finally:
        conn.close()

