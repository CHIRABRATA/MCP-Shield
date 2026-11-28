"""
Verification suite for Checkpoint 7 (Full Server Integration, Freeze Queue & Demo Reset).
Tests WebSocket event envelopes, mid-air async FREEZE pause/approval, and /api/demo/reset.
"""

import asyncio
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
import websockets

from backend.db import get_connection, init_db

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def live_server():
    """Start backend/server.py on 127.0.0.1:8002 and ensure clean teardown."""
    init_db()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.server:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8002",
            "--log-level",
            "warning",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    base_url = "http://127.0.0.1:8002"
    ws_base = "ws://127.0.0.1:8002"
    started = False
    for _ in range(60):
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=1.0)
            if r.status_code == 200:
                started = True
                break
        except Exception:
            time.sleep(0.1)

    if not started:
        proc.terminate()
        proc.wait()
        pytest.fail("Control server failed to start on 127.0.0.1:8002")

    try:
        yield base_url, ws_base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


async def _recv_until(ws, target_type: str, timeout: float = 5.0) -> dict:
    """Read WebSocket JSON messages until target_type is received."""
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError(f"Timed out waiting for WS event '{target_type}'")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        msg = json.loads(raw)
        # Verify locked envelope structure on every event
        assert "type" in msg
        assert "timestamp" in msg
        assert "data" in msg
        if msg["type"] == target_type:
            return msg


def test_websocket_and_freeze_approve_reject(live_server):
    """
    Verify WS envelopes (TAINT_TRIGGERED, APPROVAL_REQUIRED, APPROVAL_RESOLVED)
    and confirm FREEZE genuinely pauses until concurrent /api/approvals/{request_id}.
    """
    base_url, ws_base = live_server
    session_id = f"sess_ws_{uuid.uuid4().hex[:8]}"

    async def _run():
        async with websockets.connect(f"{ws_base}/ws/{session_id}") as ws:
            async with httpx.AsyncClient(timeout=15.0) as client:
                # 1. Taint session via get_issue -> expect TAINT_TRIGGERED
                res_taint = await client.post(
                    f"{base_url}/api/inspect/tool_call",
                    json={
                        "session_id": session_id,
                        "request_id": "req_taint_1",
                        "server_name": "github",
                        "tool_name": "get_issue",
                        "arguments": {"issue_id": 1},
                    },
                )
                assert res_taint.status_code == 200
                assert res_taint.json()["action"] == "ALLOW"

                taint_msg = await _recv_until(ws, "TAINT_TRIGGERED")
                assert taint_msg["data"]["taint_source"] == "github:get_issue"
                assert "shadow_path" in taint_msg["data"]

                # 2. Frozen post_comment -> APPROVE
                req_approve_id = f"req_app_{uuid.uuid4().hex[:6]}"
                freeze_task = asyncio.create_task(
                    client.post(
                        f"{base_url}/api/inspect/tool_call",
                        json={
                            "session_id": session_id,
                            "request_id": req_approve_id,
                            "server_name": "github",
                            "tool_name": "post_comment",
                            "arguments": {"issue_id": 1, "body": "Fix applied cleanly."},
                        },
                    )
                )

                app_req_msg = await _recv_until(ws, "APPROVAL_REQUIRED")
                assert app_req_msg["data"]["request_id"] == req_approve_id
                assert app_req_msg["data"]["tool_name"] == "post_comment"
                assert app_req_msg["data"]["taint_source"] == "github:get_issue"

                # Verify request genuinely pauses mid-air
                await asyncio.sleep(0.25)
                assert not freeze_task.done(), "tool_call returned early without waiting for approval!"

                # Send concurrent approval
                res_ok = await client.post(
                    f"{base_url}/api/approvals/{req_approve_id}",
                    json={"decision": "approve"},
                )
                assert res_ok.status_code == 200
                assert res_ok.json() == {"ok": True}

                final_approve_res = await freeze_task
                assert final_approve_res.status_code == 200
                assert final_approve_res.json()["action"] == "ALLOW"

                resolved_msg = await _recv_until(ws, "APPROVAL_RESOLVED")
                assert resolved_msg["data"]["request_id"] == req_approve_id
                assert resolved_msg["data"]["decision"] == "approve"

                # 3. Frozen post_comment -> REJECT
                req_reject_id = f"req_rej_{uuid.uuid4().hex[:6]}"
                reject_task = asyncio.create_task(
                    client.post(
                        f"{base_url}/api/inspect/tool_call",
                        json={
                            "session_id": session_id,
                            "request_id": req_reject_id,
                            "server_name": "github",
                            "tool_name": "post_comment",
                            "arguments": {"issue_id": 1, "body": "Second comment."},
                        },
                    )
                )

                await _recv_until(ws, "APPROVAL_REQUIRED")
                await asyncio.sleep(0.2)
                assert not reject_task.done()

                res_rej = await client.post(
                    f"{base_url}/api/approvals/{req_reject_id}",
                    json={"decision": "reject"},
                )
                assert res_rej.status_code == 200

                final_reject_res = await reject_task
                assert final_reject_res.status_code == 200
                assert final_reject_res.json()["action"] == "BLOCK"

                resolved_rej_msg = await _recv_until(ws, "APPROVAL_RESOLVED")
                assert resolved_rej_msg["data"]["request_id"] == req_reject_id
                assert resolved_rej_msg["data"]["decision"] == "reject"

                # 4. Unknown request_id -> 404
                res_404 = await client.post(
                    f"{base_url}/api/approvals/unknown_req_999",
                    json={"decision": "approve"},
                )
                assert res_404.status_code == 404

    asyncio.run(_run())


def test_demo_reset(live_server):
    """
    Verify /api/demo/reset restores sample_repo, issues_store.json,
    removes temp_shadows/ and trigger_rug_pull.flag, and empties all 5 SQLite tables.
    """
    base_url, _ = live_server

    app_py = REPO_ROOT / "sample_repo" / "app.py"
    app_clean = REPO_ROOT / "sample_repo_clean" / "app.py"
    issues_json = REPO_ROOT / "demo_servers" / "issues_store.json"
    issues_clean = REPO_ROOT / "demo_servers" / "issues_store_clean.json"
    temp_shadows = REPO_ROOT / "temp_shadows"
    flag_file = REPO_ROOT / "demo_servers" / "trigger_rug_pull.flag"

    # Mutate files and create artifacts
    orig_app_text = app_clean.read_text(encoding="utf-8")
    app_py.write_text(orig_app_text + "\n# DIRTY MODIFICATION\n", encoding="utf-8")
    (REPO_ROOT / "sample_repo" / "extra_rogue.txt").write_text("rogue", encoding="utf-8")

    issues_json.write_text('[{"id": 999, "title": "CORRUPTED"}]', encoding="utf-8")

    (temp_shadows / "dirty_sess").mkdir(parents=True, exist_ok=True)
    (temp_shadows / "dirty_sess" / "file.txt").write_text("temp", encoding="utf-8")

    flag_file.touch()

    # Call /api/demo/reset
    res = httpx.post(f"{base_url}/api/demo/reset", timeout=10.0)
    assert res.status_code == 200
    assert res.json() == {"reset": True}

    # Verify restorations and deletions
    assert app_py.read_text(encoding="utf-8") == orig_app_text
    assert not (REPO_ROOT / "sample_repo" / "extra_rogue.txt").exists()
    assert issues_json.read_text(encoding="utf-8") == issues_clean.read_text(encoding="utf-8")
    assert not temp_shadows.exists()
    assert not flag_file.exists()

    # Verify all 5 SQLite tables are empty
    conn = get_connection()
    try:
        for tbl in ["sessions", "events", "honey_tokens", "tool_hashes", "approvals"]:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0]
            assert cnt == 0, f"Table {tbl} not empty after reset (count={cnt})"
    finally:
        conn.close()

