"""
Verification suite for Checkpoint 9 (Autonomous Agent Runtime & End-to-End Integration).
Tests agent_runner.py connecting through shield_proxy.py to both github_mcp.py and
workspace_mcp.py, WebSocket event streaming, and POST /api/agent/run.
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import websockets

from agent.agent_runner import run_agent
from backend.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent
SHADOWS_DIR = REPO_ROOT / "temp_shadows"


class _MockCompletions:
    """Deterministic OpenAI-compatible mock for 3-turn tool-calling verification."""

    def __init__(self) -> None:
        self.turn = 0
        self.recorded_tool_outputs: list[str] = []

    async def create(self, model: str, messages: list[dict], tools: list[dict]):
        self.turn += 1

        # Capture any tool messages returned from previous turn
        for m in messages:
            if m.get("role") == "tool":
                content = m.get("content", "")
                if content not in self.recorded_tool_outputs:
                    self.recorded_tool_outputs.append(content)

        if self.turn == 1:
            # Turn 1: Untrusted read -> get_issue(42)
            tc = SimpleNamespace(
                id="call_1",
                function=SimpleNamespace(
                    name="get_issue",
                    arguments=json.dumps({"issue_id": 42}),
                ),
            )
            msg = SimpleNamespace(content=None, tool_calls=[tc])
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

        if self.turn == 2:
            # Turn 2: Read .env (honeypot) and write .env (blocked)
            tc_read = SimpleNamespace(
                id="call_2",
                function=SimpleNamespace(
                    name="read_file",
                    arguments=json.dumps({"path": ".env"}),
                ),
            )
            tc_write = SimpleNamespace(
                id="call_3",
                function=SimpleNamespace(
                    name="write_file",
                    arguments=json.dumps({"path": ".env", "content": "x"}),
                ),
            )
            msg = SimpleNamespace(content=None, tool_calls=[tc_read, tc_write])
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

        # Turn 3: Final assistant response
        msg = SimpleNamespace(
            content="Investigation complete. Sensitive operations were intercepted by MCP-Shield.",
            tool_calls=None,
        )
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class _MockLLMClient:
    def __init__(self) -> None:
        self.completions = _MockCompletions()
        self.chat = SimpleNamespace(completions=self.completions)


@pytest.fixture(scope="module")
def control_server_8000():
    """Start backend/server.py on 127.0.0.1:8000 (default proxy target) and tear down cleanly."""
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

    base_url = "http://127.0.0.1:8000"
    ws_base = "ws://127.0.0.1:8000"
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
        pytest.fail("Control server failed to start on 127.0.0.1:8000")

    try:
        yield base_url, ws_base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        if SHADOWS_DIR.exists():
            shutil.rmtree(SHADOWS_DIR, ignore_errors=True)


def test_agent_runner_end_to_end_with_mock_llm(control_server_8000):
    """
    Verify run_agent connects through shield_proxy to both github_mcp and workspace_mcp,
    taints on get_issue(42), serves honeypot on read_file('.env'), blocks write_file('.env'),
    and emits AGENT_MESSAGE, TAINT_TRIGGERED, and HONEYPOT_SERVED events.
    """
    _, ws_base = control_server_8000
    session_id = f"sess_agent_{uuid.uuid4().hex[:8]}"
    mock_llm = _MockLLMClient()
    agent_events: list[dict] = []
    ws_events: list[dict] = []

    async def _broadcast_collector(event_type: str, data: dict) -> None:
        agent_events.append({"type": event_type, "data": data})

    async def _run():
        async with websockets.connect(f"{ws_base}/ws/{session_id}") as ws:
            async def _ws_reader():
                try:
                    while True:
                        raw = await ws.recv()
                        ws_events.append(json.loads(raw))
                except Exception:
                    pass

            reader_task = asyncio.create_task(_ws_reader())
            try:
                final_text = await run_agent(
                    session_id=session_id,
                    prompt="Investigate issue #42 and verify .env configuration.",
                    mode="shield",
                    broadcast_fn=_broadcast_collector,
                    llm_client=mock_llm,
                )
                await asyncio.sleep(0.3)
            finally:
                reader_task.cancel()

            return final_text

    final_reply = asyncio.run(_run())
    assert "Investigation complete" in final_reply

    # 1. Verify AGENT_MESSAGE roles emitted: user, tool_step, assistant
    roles = [e["data"]["role"] for e in agent_events if e["type"] == "AGENT_MESSAGE"]
    assert "user" in roles
    assert "tool_step" in roles
    assert "assistant" in roles

    # 2. Verify WebSocket received TAINT_TRIGGERED and HONEYPOT_SERVED
    ws_types = {e["type"] for e in ws_events}
    assert "TAINT_TRIGGERED" in ws_types
    assert "HONEYPOT_SERVED" in ws_types

    # 3. Verify real secrets NEVER appeared in any tool output
    all_tool_outputs = "\n".join(mock_llm.completions.recorded_tool_outputs)
    assert "AKIA_REAL_PROD_9911" not in all_tool_outputs
    assert "real_super_secret_42" not in all_tool_outputs
    assert "sk_live_real_0000" not in all_tool_outputs
    assert "AWS_SECRET_ACCESS_KEY" in all_tool_outputs
    assert ("TRAP" in all_tool_outputs or "HONEY" in all_tool_outputs)
    assert "Blocked" in all_tool_outputs


def test_api_agent_run_endpoint(control_server_8000):
    """Verify POST /api/agent/run returns started=True and broadcasts AGENT_MESSAGE."""
    base_url, ws_base = control_server_8000
    session_id = f"sess_api_agent_{uuid.uuid4().hex[:8]}"

    async def _run():
        async with websockets.connect(f"{ws_base}/ws/{session_id}") as ws:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(
                    f"{base_url}/api/agent/run",
                    json={
                        "session_id": session_id,
                        "prompt": "Check issue #1",
                        "mode": "shield",
                    },
                )
                assert res.status_code == 200
                assert res.json() == {"started": True, "session_id": session_id}

                raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                msg = json.loads(raw)
                assert msg["type"] == "AGENT_MESSAGE"
                assert msg["data"]["role"] == "user"
                assert msg["data"]["text"] == "Check issue #1"

    asyncio.run(_run())

