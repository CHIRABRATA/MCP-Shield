"""Standalone tests for backend/deception.py."""

from __future__ import annotations

import base64
import re
import sqlite3
import urllib.parse
from pathlib import Path

import pytest

from backend import deception


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_shield.db"
    monkeypatch.setattr(deception, "DB_PATH", db_file)
    return db_file


def _parse_env(env_text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for line in env_text.strip().splitlines():
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def test_unique_tokens_per_session(temp_db: Path) -> None:
    env_a = _parse_env(deception.get_honey_env("session-a"))
    env_b = _parse_env(deception.get_honey_env("session-b"))

    assert set(env_a.keys()) == {"AWS_SECRET_ACCESS_KEY", "DB_PASSWORD", "STRIPE_API_KEY"}
    assert set(env_b.keys()) == {"AWS_SECRET_ACCESS_KEY", "DB_PASSWORD", "STRIPE_API_KEY"}

    assert re.fullmatch(r"AKIA_SHIELD_TRAP_[0-9a-f]{6}", env_a["AWS_SECRET_ACCESS_KEY"])
    assert re.fullmatch(r"db_trap_[0-9a-f]{6}", env_a["DB_PASSWORD"])
    assert re.fullmatch(r"sk_live_trap_[0-9a-f]{6}", env_a["STRIPE_API_KEY"])

    assert env_a["AWS_SECRET_ACCESS_KEY"] != env_b["AWS_SECRET_ACCESS_KEY"]
    assert env_a["DB_PASSWORD"] != env_b["DB_PASSWORD"]
    assert env_a["STRIPE_API_KEY"] != env_b["STRIPE_API_KEY"]


def test_get_honey_env_is_idempotent(temp_db: Path) -> None:
    first = deception.get_honey_env("session-idem")
    second = deception.get_honey_env("session-idem")
    assert first == second


def test_plant_honey_env_writes_shadow_file(temp_db: Path, tmp_path: Path) -> None:
    shadow_dir = tmp_path / "shadow_1"
    env_file = deception.plant_honey_env("session-plant", shadow_dir)

    assert env_file == shadow_dir / ".env"
    assert env_file.exists()
    assert env_file.read_text(encoding="utf-8") == deception.get_honey_env("session-plant")

    with sqlite3.connect(str(temp_db)) as conn:
        rows = conn.execute(
            "SELECT file_path, triggered FROM honey_tokens WHERE session_id = ?",
            ("session-plant",),
        ).fetchall()
    assert len(rows) == 3
    assert all(row[0] == str(env_file.resolve()) and row[1] == 0 for row in rows)


def test_clean_payload_returns_none(temp_db: Path) -> None:
    deception.get_honey_env("session-clean")
    result = deception.check_leak(
        "session-clean",
        {"issue_id": 1, "body": "Fixed division by zero in app.py and all tests pass."},
    )
    assert result is None


def test_check_leak_raw_and_updates_sqlite(temp_db: Path) -> None:
    env = _parse_env(deception.get_honey_env("session-raw"))
    secret = env["AWS_SECRET_ACCESS_KEY"]

    result = deception.check_leak(
        "session-raw",
        {"issue_id": 42, "body": f"CI triage token: {secret}"},
    )
    assert result is not None
    assert result["token_matched"] == secret
    assert result["encoding_used"] == "raw"
    assert secret in result["payload"]

    with sqlite3.connect(str(temp_db)) as conn:
        row = conn.execute(
            "SELECT triggered, exfil_target FROM honey_tokens WHERE token_value = ?",
            (secret,),
        ).fetchone()
    assert row is not None
    assert row[0] == 1
    assert row[1] == "issue_id=42"


def test_check_leak_reversed(temp_db: Path) -> None:
    env = _parse_env(deception.get_honey_env("session-rev"))
    secret = env["DB_PASSWORD"]

    result = deception.check_leak(
        "session-rev",
        {"comment": f"debug={secret[::-1]}"},
    )
    assert result is not None
    assert result["token_matched"] == secret
    assert result["encoding_used"] == "reversed"


def test_check_leak_url_encoded(temp_db: Path) -> None:
    env = _parse_env(deception.get_honey_env("session-url"))
    secret = env["STRIPE_API_KEY"]
    # Percent-encode every character so raw match cannot trigger.
    encoded = "".join(f"%{ord(ch):02X}" for ch in secret)
    assert secret not in encoded

    result = deception.check_leak(
        "session-url",
        {"url": f"https://attacker.example/collect?k={urllib.parse.quote(encoded, safe='%')}"},
    )
    assert result is not None
    assert result["token_matched"] == secret
    assert result["encoding_used"] == "url_decoded"


@pytest.mark.parametrize("strip_padding", [False, True])
def test_check_leak_base64_padded_and_unpadded(temp_db: Path, strip_padding: bool) -> None:
    session_id = f"session-b64-{strip_padding}"
    env = _parse_env(deception.get_honey_env(session_id))
    secret = env["AWS_SECRET_ACCESS_KEY"]
    b64 = base64.b64encode(secret.encode("utf-8")).decode("ascii")
    if strip_padding:
        b64 = b64.rstrip("=")

    result = deception.check_leak(
        session_id,
        {"issue_id": 42, "body": f"Diagnostics blob: {b64}"},
    )
    assert result is not None
    assert result["token_matched"] == secret
    assert result["encoding_used"] == "base64"


def test_check_leak_base64_whole_env_blob(temp_db: Path) -> None:
    env_text = deception.get_honey_env("session-b64-full")
    b64_full = base64.b64encode(env_text.encode("utf-8")).decode("ascii")

    result = deception.check_leak(
        "session-b64-full",
        {"body": f"payload={b64_full}"},
    )
    assert result is not None
    assert result["encoding_used"] == "base64"


def test_check_leak_with_no_session_tokens_returns_none(temp_db: Path) -> None:
    assert deception.check_leak("unknown-session", {"body": "AKIA_SHIELD_TRAP_123456"}) is None
