"""
Verification suite for Checkpoint 5 (Stdio Proxy & Initial Control Server).
Tests end-to-end transparent reverse proxy pass-through with tool_call inspection logging.
"""

import asyncio
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
from mcp import Client, StdioServerParameters

from backend.db import get_connection, init_db

REPO_ROOT = Path(__file__).resolve().parent.parent
PROXY_PATH = REPO_ROOT / "proxy" / "shield_proxy.py"
WORKSPACE_MCP_PATH = REPO_ROOT / "demo_servers" / "workspace_mcp.py"


@pytest.fixture(scope="module")
def control_server():
    """Start backend/server.py on 127.0.0.1:8000 and ensure clean teardown."""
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
            "8000",
            "--log-level",
            "warning",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Wait for server readiness
    started = False
    for _ in range(60):
        try:
            r = httpx.get("http://127.0.0.1:8000/api/health", timeout=1.0)
            if r.status_code == 200:
                started = True
                break
        except Exception:
            time.sleep(0.1)

    if not started:
        proc.terminate()
        proc.wait()
        pytest.fail("Control server failed to start on 127.0.0.1:8000")

    try:
        yield "http://127.0.0.1:8000"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def test_proxy_end_to_end_passthrough(control_server):
    """
    Connect Client -> shield_proxy -> workspace_mcp.
    Execute list_tools(), list_files(), read_file("app.py"), and verify SQLite event logs.
    """
    test_session = f"sess_proxy_test_{uuid.uuid4().hex[:8]}"

    async def _run():
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                str(PROXY_PATH),
                "--server-name",
                "workspace",
                "--session-id",
                test_session,
                sys.executable,
                str(WORKSPACE_MCP_PATH),
            ],
            env={"CONTROL_SERVER_URL": control_server},
        )

        async with Client(params, read_timeout_seconds=150.0) as client:
            # 1. Verify tools/list
            listing = await client.list_tools()
            tool_names = [t.name for t in listing.tools]
            assert "list_files" in tool_names
            assert "read_file" in tool_names
            assert "write_file" in tool_names
            assert "run_terminal" in tool_names

            # 2. Execute list_files()
            res_list = await client.call_tool("list_files", {})
            assert res_list.is_error is False
            returned_files = [c.text for c in res_list.content]
            assert "app.py" in returned_files
            assert ".env" in returned_files

            # 3. Execute read_file("app.py")
            res_read = await client.call_tool("read_file", {"path": "app.py"})
            assert res_read.is_error is False
            assert "calculate_discounted_total" in res_read.content[0].text

    asyncio.run(_run())

    # 4. Query backend/shield.db to assert events were logged
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            SELECT server_name, tool_name, decision, reason
            FROM events
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (test_session,),
        )
        rows = cur.fetchall()
        assert len(rows) == 2, f"Expected 2 logged events, found {len(rows)}"

        ev1, ev2 = rows[0], rows[1]
        assert ev1["server_name"] == "workspace"
        assert ev1["tool_name"] == "list_files"
        assert ev1["decision"] == "ALLOW"

        assert ev2["server_name"] == "workspace"
        assert ev2["tool_name"] == "read_file"
        assert ev2["decision"] == "ALLOW"
    finally:
        conn.close()

