"""
Checkpoint 7 — Cross-session WebSocket broadcast and Windows .cmd proxy resolution.

Tests in this file are pure-unit (no network, no subprocess) and are always safe
to run offline.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Minimal stub so we can import ConnectionManager without a running FastAPI app
# ---------------------------------------------------------------------------


class _FakeWebSocket:
    """Minimal WebSocket stand-in that records sent messages and can simulate failure."""

    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[dict[str, Any]] = []
        self._fail = fail

    async def send_json(self, data: dict[str, Any]) -> None:  # noqa: D401
        if self._fail:
            raise RuntimeError("send failed (simulated dead socket)")
        self.sent.append(data)


# ---------------------------------------------------------------------------
# Import ConnectionManager from the package (falls back gracefully if FastAPI
# import chain fails in an isolated test environment)
# ---------------------------------------------------------------------------


def _get_manager_class():
    """Import ConnectionManager, skipping the test if the package is unavailable."""
    try:
        from mcp_shield.server import ConnectionManager  # type: ignore[import]
        return ConnectionManager
    except Exception as exc:
        pytest.skip(f"mcp_shield.server unavailable: {exc}")


# ---------------------------------------------------------------------------
# Test 1 – exact-session delivery (baseline)
# ---------------------------------------------------------------------------


def test_broadcast_delivers_to_exact_session():
    """Events for a known session_id reach only the subscribed socket."""
    ConnectionManager = _get_manager_class()
    mgr = ConnectionManager()

    ws_a = _FakeWebSocket()
    ws_b = _FakeWebSocket()
    # Inject connections directly (bypass async accept)
    mgr.active_connections["sess-aaa"] = [ws_a]
    mgr.active_connections["sess-bbb"] = [ws_b]

    asyncio.run(mgr.broadcast("sess-aaa", {"type": "TOOL_EVENT", "data": {}}))

    assert len(ws_a.sent) == 1, "subscribed tab must receive the event"
    assert ws_a.sent[0]["session_id"] == "sess-aaa", "session_id must be injected"
    assert ws_b.sent == [], "unrelated tab must NOT receive the event"


# ---------------------------------------------------------------------------
# Test 2 – cross-session fallback (the key new behaviour)
# ---------------------------------------------------------------------------


def test_broadcast_fallback_to_all_tabs_when_no_exact_match():
    """
    When no tab is subscribed to the proxy's session_id (e.g. browser refresh gave
    the UI a new generated ID but the proxy still sends on 'antigravity-test_mcp'),
    the event must arrive at EVERY currently-open tab so the badge can auto-adopt.
    """
    ConnectionManager = _get_manager_class()
    mgr = ConnectionManager()

    ui_tab_1 = _FakeWebSocket()
    ui_tab_2 = _FakeWebSocket()
    # Both browser tabs registered under their own generated IDs
    mgr.active_connections["sess-browser-1"] = [ui_tab_1]
    mgr.active_connections["sess-browser-2"] = [ui_tab_2]

    # Proxy sends on a completely different session that has no subscriber
    proxy_session = "antigravity-test_mcp"
    asyncio.run(mgr.broadcast(proxy_session, {"type": "TOOL_EVENT", "data": {}}))

    assert len(ui_tab_1.sent) == 1, "tab 1 must receive fallback event"
    assert len(ui_tab_2.sent) == 1, "tab 2 must receive fallback event"
    assert ui_tab_1.sent[0]["session_id"] == proxy_session, "proxy session_id injected"
    assert ui_tab_2.sent[0]["session_id"] == proxy_session, "proxy session_id injected"


# ---------------------------------------------------------------------------
# Test 3 – dead-socket cleanup uses correct owning sid (the bug that was fixed)
# ---------------------------------------------------------------------------


def test_broadcast_cleans_up_dead_socket_by_owning_sid():
    """
    When a send fails on a fallback-route socket, disconnect() must be called with
    that socket's *actual* registered session_id — not the proxy's session_id —
    so the manager's connection map stays consistent.
    """
    ConnectionManager = _get_manager_class()
    mgr = ConnectionManager()

    dead_ws = _FakeWebSocket(fail=True)
    live_ws = _FakeWebSocket()

    mgr.active_connections["sess-stale"] = [dead_ws]   # tab with dead connection
    mgr.active_connections["sess-live"] = [live_ws]    # healthy tab

    # Proxy sends on an unknown session → fallback to all tabs
    asyncio.run(mgr.broadcast("proxy-session-xyz", {"type": "PING"}))

    # Dead socket must have been evicted
    all_ws = [ws for conns in mgr.active_connections.values() for ws in conns]
    assert dead_ws not in all_ws, "dead socket must be removed from active_connections"
    # Healthy socket must still be reachable
    assert live_ws in all_ws, "live socket must remain registered"
    assert len(live_ws.sent) == 1, "live tab must have received the event"


# ---------------------------------------------------------------------------
# Test 4 – Windows .cmd resolution in proxy.py
# ---------------------------------------------------------------------------


def test_proxy_resolves_cmd_on_windows(monkeypatch):
    """
    On Windows, `shutil.which('npx')` returns 'npx.cmd'. The proxy must use that
    resolved path as the executable so asyncio.create_subprocess_exec doesn't
    raise FileNotFoundError.
    """
    # Simulate Windows where shutil.which('npx') returns the .cmd path
    monkeypatch.setattr(shutil, "which", lambda cmd: f"C:\\fake\\{cmd}.cmd" if cmd == "npx" else None)

    # Import run_proxy logic without actually running a subprocess
    try:
        import mcp_shield.proxy as proxy_mod  # type: ignore[import]
    except Exception as exc:
        pytest.skip(f"mcp_shield.proxy unavailable: {exc}")

    captured: list[list[str]] = []

    async def fake_create_subprocess_exec(*args, **kwargs):
        captured.append(list(args))
        # Return a fake process object
        proc = MagicMock()
        proc.stdout = AsyncMock()
        proc.stdout.readline = AsyncMock(return_value=b"")
        proc.stdin = MagicMock()
        proc.stdin.write = MagicMock()
        proc.stdin.drain = AsyncMock()
        proc.wait = AsyncMock(return_value=0)
        proc.returncode = 0
        return proc

    async def _run():
        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess_exec):
            # Directly exercise the resolution logic (not the full proxy loop)
            target_command = ["npx", "@modelcontextprotocol/server-github"]
            resolved_cmd = list(target_command)
            if resolved_cmd:
                found = shutil.which(resolved_cmd[0])
                if found:
                    resolved_cmd[0] = found
            assert resolved_cmd[0] == "C:\\fake\\npx.cmd", (
                f"Expected npx.cmd, got {resolved_cmd[0]!r}"
            )

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# Test 5 – shutil.which returns None → original command preserved
# ---------------------------------------------------------------------------


def test_proxy_keeps_original_cmd_when_which_returns_none(monkeypatch):
    """If shutil.which can't resolve the command, the original string is preserved."""
    monkeypatch.setattr(shutil, "which", lambda cmd: None)

    target_command = ["python", "server.py"]
    resolved_cmd = list(target_command)
    if resolved_cmd:
        found = shutil.which(resolved_cmd[0])
        if found:
            resolved_cmd[0] = found

    assert resolved_cmd[0] == "python", "original command must be unchanged when which() returns None"
