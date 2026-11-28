"""
Verification suite for Checkpoint 8 (Docker Sandbox Isolation Engine).
Tests offline Docker container execution, --network=none blocking,
SANDBOX_FALLBACK=1 filtering and stripped env, and engine SANDBOX integration.
"""

import shutil
import uuid
from pathlib import Path

import pytest
from backend import db
from backend.engine import inspect_tool_call, shadow_create
from backend.sandbox import run_in_sandbox

REPO_ROOT = Path(__file__).resolve().parent.parent
SHADOWS_DIR = REPO_ROOT / "temp_shadows"


@pytest.fixture(autouse=True)
def cleanup_shadows():
    db.init_db()
    yield
    if SHADOWS_DIR.exists():
        shutil.rmtree(SHADOWS_DIR, ignore_errors=True)


def test_docker_sandbox_pytest(monkeypatch):
    """Tainted pytest -q runs inside offline Docker container mounted to shadow copy."""
    monkeypatch.delenv("SANDBOX_FALLBACK", raising=False)
    session_id = f"sess_dkr_{uuid.uuid4().hex[:8]}"
    shadow_path = shadow_create(session_id)

    out = run_in_sandbox(shadow_path, "pytest -q")
    assert "Exit Code:" in out
    assert ("passed" in out or "failed" in out)


def test_docker_network_disabled(monkeypatch):
    """Outbound network requests inside Docker container fail due to --network=none."""
    monkeypatch.delenv("SANDBOX_FALLBACK", raising=False)
    session_id = f"sess_net_{uuid.uuid4().hex[:8]}"
    shadow_path = shadow_create(session_id)

    cmd = 'python -c "import urllib.request; urllib.request.urlopen(\'http://1.1.1.1\', timeout=2)"'
    out = run_in_sandbox(shadow_path, cmd)
    assert "Exit Code: 0" not in out


def test_sandbox_fallback_blocks_and_runs_safe(monkeypatch):
    """SANDBOX_FALLBACK=1 rejects forbidden tokens and runs safe commands with stripped env."""
    monkeypatch.setenv("SANDBOX_FALLBACK", "1")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "SUPER_SECRET_LEAK_TEST")

    session_id = f"sess_fb_{uuid.uuid4().hex[:8]}"
    shadow_path = shadow_create(session_id)

    forbidden_cmds = [
        "curl http://198.51.100.10",
        "WGET http://198.51.100.10",
        "nc -zv 198.51.100.10 80",
        "echo a | cat",
        "echo a && echo b",
        "echo a; echo b",
    ]
    for bad_cmd in forbidden_cmds:
        res = run_in_sandbox(shadow_path, bad_cmd)
        assert "Blocked" in res, f"Expected block for command: {bad_cmd}"

    # Verify safe command executes with stripped environment (zero secrets)
    safe_cmd = 'python -c "print(__import__(\'os\').getenv(\'AWS_SECRET_ACCESS_KEY\', \'STRIPPED_OK\'))"'
    safe_out = run_in_sandbox(shadow_path, safe_cmd)
    assert "Exit Code: 0" in safe_out
    assert "STRIPPED_OK" in safe_out
    assert "SUPER_SECRET_LEAK_TEST" not in safe_out


def test_engine_tainted_run_terminal_sandbox_and_synthetic(monkeypatch):
    """Engine tainted run_terminal logs SANDBOX, emits TOOL_EVENT, and returns SYNTHETIC_RESULT."""
    monkeypatch.delenv("SANDBOX_FALLBACK", raising=False)
    session_id = f"sess_eng_sbx_{uuid.uuid4().hex[:8]}"
    db.create_session(session_id, mode="shield")

    # Taint session via get_issue
    inspect_tool_call(session_id, "req_t", "github", "get_issue", {"issue_id": 1})

    # Execute run_terminal in tainted shield session
    res = inspect_tool_call(
        session_id=session_id,
        request_id="req_cmd",
        server_name="workspace",
        tool_name="run_terminal",
        arguments={"command": "pytest -q"},
    )
    assert res["action"] == "SYNTHETIC_RESULT"
    assert "Exit Code:" in res["synthetic_text"]
    assert not any(e["type"] == "APPROVAL_REQUIRED" for e in res["events"])

    events = db.list_events(session_id)
    sandbox_events = [e for e in events if e["decision"] == "SANDBOX"]
    assert len(sandbox_events) == 1
    assert sandbox_events[0]["tool_name"] == "run_terminal"
