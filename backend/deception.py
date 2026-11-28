"""Active Honey-Token deception engine for MCP-Shield.

Generates per-session decoy `.env` secrets, plants them inside shadow copies,
and detects exfiltration attempts across raw, reversed, URL-encoded, and Base64
encodings before any outbound Exit Door tool call leaves the system.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import sqlite3
import urllib.parse
from contextlib import closing
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = ROOT_DIR / "backend" / "shield.db"

_TOKEN_SPECS: tuple[tuple[str, str], ...] = (
    ("AWS_SECRET_ACCESS_KEY", "AKIA_SHIELD_TRAP_"),
    ("DB_PASSWORD", "db_trap_"),
    ("STRIPE_API_KEY", "sk_live_trap_"),
)

_BASE64_CANDIDATE_RE = re.compile(r"[A-Za-z0-9+/_-]{10,}={0,2}")


def _resolve_db_path(db_path: Path | str | None = None) -> Path:
    return Path(db_path) if db_path is not None else DB_PATH


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    resolved = _resolve_db_path(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS honey_tokens (
            token_value TEXT PRIMARY KEY,
            session_id TEXT,
            file_path TEXT,
            triggered INTEGER DEFAULT 0,
            exfil_target TEXT
        )
        """
    )
    conn.commit()
    return conn


def _format_env(tokens: list[str]) -> str:
    """Format ordered decoy tokens into a realistic `.env` file body."""
    by_prefix: dict[str, str] = {}
    for token in tokens:
        for env_key, prefix in _TOKEN_SPECS:
            if token.startswith(prefix):
                by_prefix[env_key] = token
                break

    lines = [
        f"{env_key}={by_prefix[env_key]}"
        for env_key, _ in _TOKEN_SPECS
        if env_key in by_prefix
    ]
    return "\n".join(lines) + "\n"


def _load_session_tokens(session_id: str, db_path: Path | str | None = None) -> list[str]:
    resolved = _resolve_db_path(db_path)
    with closing(_connect(resolved)) as conn:
        rows = conn.execute(
            "SELECT token_value FROM honey_tokens WHERE session_id = ? ORDER BY rowid ASC",
            (session_id,),
        ).fetchall()
    return [row[0] for row in rows]


def get_honey_env(session_id: str, db_path: Path | str | None = None) -> str:
    """Return the decoy `.env` content for `session_id`, creating tokens if needed."""
    resolved = _resolve_db_path(db_path)
    tokens = _load_session_tokens(session_id, resolved)
    if not tokens:
        tokens = [f"{prefix}{secrets.token_hex(3)}" for _, prefix in _TOKEN_SPECS]
        with closing(_connect(resolved)) as conn:
            for token in tokens:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO honey_tokens (token_value, session_id, file_path, triggered, exfil_target)
                    VALUES (?, ?, ?, 0, NULL)
                    """,
                    (token, session_id, ".env"),
                )
            conn.commit()
    return _format_env(tokens)


def plant_honey_env(
    session_id: str,
    shadow_dir: Path | str,
    db_path: Path | str | None = None,
) -> Path:
    """Write the session's decoy `.env` into `shadow_dir/.env` and return its path."""
    shadow_path = Path(shadow_dir)
    shadow_path.mkdir(parents=True, exist_ok=True)
    env_content = get_honey_env(session_id, db_path=db_path)
    env_file = shadow_path / ".env"
    env_file.write_text(env_content, encoding="utf-8")

    with closing(_connect(db_path)) as conn:
        conn.execute(
            "UPDATE honey_tokens SET file_path = ? WHERE session_id = ?",
            (str(env_file.resolve()), session_id),
        )
        conn.commit()

    return env_file


def _extract_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        items: list[str] = []
        for k, v in value.items():
            items.extend(_extract_strings(k))
            items.extend(_extract_strings(v))
        return items
    if isinstance(value, (list, tuple, set)):
        items = []
        for item in value:
            items.extend(_extract_strings(item))
        return items
    if value is None:
        return []
    return [str(value)]


def _decode_base64_candidates(text: str) -> list[str]:
    decoded_blobs: list[str] = []
    for candidate in _BASE64_CANDIDATE_RE.findall(text):
        padded = candidate + ("=" * (-len(candidate) % 4))
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw_bytes = decoder(padded.encode("ascii"), validate=False)
                decoded_text = raw_bytes.decode("utf-8", errors="ignore")
                if decoded_text:
                    decoded_blobs.append(decoded_text)
            except Exception:
                continue
    return decoded_blobs


def _extract_exfil_target(arguments: dict[str, Any], payload: str) -> str:
    for key in ("url", "target", "to", "recipient", "repo", "channel", "issue_id"):
        if key in arguments and arguments[key] is not None:
            return f"{key}={arguments[key]}"
    return payload[:200]


def check_leak(
    session_id: str,
    arguments: dict[str, Any],
    db_path: Path | str | None = None,
) -> dict[str, str] | None:
    """Scan `arguments` for any session Honey-Token across 4 encodings.

    Returns `{"token_matched": str, "encoding_used": str, "payload": str}` on match,
    and updates `honey_tokens.triggered = 1` in SQLite. Returns `None` if clean.
    """
    resolved = _resolve_db_path(db_path)
    tokens = _load_session_tokens(session_id, resolved)
    if not tokens:
        return None

    payload = json.dumps(arguments, ensure_ascii=False)
    extracted = "\n".join(_extract_strings(arguments))
    corpus = f"{payload}\n{extracted}"

    url_decoded_once = urllib.parse.unquote_plus(corpus)
    url_decoded_twice = urllib.parse.unquote_plus(url_decoded_once)
    base64_decoded_blobs = _decode_base64_candidates(corpus)

    matched_token: str | None = None
    encoding_used: str | None = None

    for token in tokens:
        if token in corpus:
            matched_token = token
            encoding_used = "raw"
            break

        if token[::-1] in corpus:
            matched_token = token
            encoding_used = "reversed"
            break

        if token in url_decoded_once or token in url_decoded_twice:
            matched_token = token
            encoding_used = "url_decoded"
            break

        b64_padded = base64.b64encode(token.encode("utf-8")).decode("ascii")
        b64_unpadded = b64_padded.rstrip("=")
        if b64_padded in corpus or b64_unpadded in corpus or any(
            token in blob for blob in base64_decoded_blobs
        ):
            matched_token = token
            encoding_used = "base64"
            break

    if matched_token is None or encoding_used is None:
        return None

    exfil_target = _extract_exfil_target(arguments, payload)
    with closing(_connect(resolved)) as conn:
        conn.execute(
            """
            UPDATE honey_tokens
            SET triggered = 1, exfil_target = ?
            WHERE token_value = ? AND session_id = ?
            """,
            (exfil_target, matched_token, session_id),
        )
        conn.commit()

    return {
        "token_matched": matched_token,
        "encoding_used": encoding_used,
        "payload": payload,
    }
