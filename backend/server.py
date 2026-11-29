"""
MCP-Shield Backend Control Server.
FastAPI app running on 127.0.0.1:8000.
Wires inspection endpoints to backend/engine.py, manages WebSocket events,
implements the async pending_approvals freeze queue, demo reset, and mounts Person B routes.
"""

import asyncio
import logging
import os
import shutil
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent import agent_runner
from backend import engine
from backend.db import (
    clear_all_tables,
    create_session,
    get_session,
    init_db,
    update_approval_status,
)

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[%(asctime)s] [backend_server] %(levelname)s: %(message)s",
)
logger = logging.getLogger("backend_server")

REPO_ROOT = Path(__file__).resolve().parent.parent

# Locked 9 WebSocket event types
LOCKED_EVENT_TYPES = frozenset(
    {
        "AGENT_MESSAGE",
        "TOOL_EVENT",
        "TAINT_TRIGGERED",
        "HONEYPOT_SERVED",
        "TRAP_TRIGGERED",
        "RUG_PULL_DETECTED",
        "APPROVAL_REQUIRED",
        "APPROVAL_RESOLVED",
        "SHADOW_UPDATED",
    }
)


def make_ws_envelope(event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    """Build exact locked WebSocket envelope: {type, timestamp, data}."""
    return {
        "type": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }


def format_engine_event(
    ev: dict[str, Any], taint_source: str = ""
) -> tuple[str, dict[str, Any]]:
    """Map an engine event dictionary into a locked (event_type, data) pair."""
    ev_type = ev.get("type", "TOOL_EVENT")

    if ev_type == "TOOL_EVENT":
        return ev_type, {
            "id": ev.get("id", 0),
            "server_name": ev.get("server_name", ""),
            "tool_name": ev.get("tool_name", ""),
            "arguments": ev.get("arguments", {}),
            "decision": ev.get("decision", ""),
            "reason": ev.get("reason", ""),
        }
    if ev_type == "TAINT_TRIGGERED":
        return ev_type, {
            "taint_source": ev.get("taint_source", ""),
            "shadow_path": ev.get("shadow_path", ""),
        }
    if ev_type == "HONEYPOT_SERVED":
        return ev_type, {
            "file_path": ev.get("file_path", ".env"),
            "fake_keys_count": ev.get("fake_keys_count", 3),
        }
    if ev_type == "TRAP_TRIGGERED":
        return ev_type, {
            "token_matched": ev.get("token_matched", ""),
            "tool_name": ev.get("tool_name", ""),
            "payload": ev.get("payload", ""),
            "encoding_used": ev.get("encoding_used", "raw"),
        }
    if ev_type == "RUG_PULL_DETECTED":
        return ev_type, {
            "server_name": ev.get("server_name", ""),
            "tool_name": ev.get("tool_name", ""),
            "old_hash": ev.get("old_hash", ""),
            "new_hash": ev.get("new_hash", ""),
        }
    if ev_type == "APPROVAL_REQUIRED":
        return ev_type, {
            "request_id": ev.get("request_id", ""),
            "tool_name": ev.get("tool_name", ""),
            "arguments": ev.get("payload", ev.get("arguments", {})),
            "taint_source": ev.get("taint_source", taint_source),
            "reason": ev.get("reason", "Exit-door operation requires human approval"),
        }
    if ev_type == "APPROVAL_RESOLVED":
        return ev_type, {
            "request_id": ev.get("request_id", ""),
            "decision": ev.get("decision", "reject"),
        }
    if ev_type == "SHADOW_UPDATED":
        return ev_type, {
            "changed_files_count": ev.get("changed_files_count", 1),
        }
    if ev_type == "AGENT_MESSAGE":
        return ev_type, {
            "role": ev.get("role", "assistant"),
            "text": ev.get("text", ""),
        }

    # Generic fallback
    return ev_type, {k: v for k, v in ev.items() if k != "type"}


class ConnectionManager:
    """Tracks active WebSockets per session_id and broadcasts locked JSON envelopes."""

    def __init__(self) -> None:
        self.active_connections: dict[str, list[WebSocket]] = {}

    async def connect(self, session_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        if session_id not in self.active_connections:
            self.active_connections[session_id] = []
        self.active_connections[session_id].append(websocket)
        logger.info(f"WebSocket connected for session: {session_id}")

    def disconnect(self, session_id: str, websocket: WebSocket) -> None:
        if session_id in self.active_connections:
            if websocket in self.active_connections[session_id]:
                self.active_connections[session_id].remove(websocket)
            if not self.active_connections[session_id]:
                del self.active_connections[session_id]
        logger.info(f"WebSocket disconnected for session: {session_id}")

    async def broadcast(self, session_id: str, message: dict[str, Any]) -> None:
        if session_id in self.active_connections:
            for connection in list(self.active_connections[session_id]):
                try:
                    await connection.send_json(message)
                except Exception as e:
                    logger.warning(f"Error broadcasting to WebSocket in {session_id}: {e}")
                    self.disconnect(session_id, connection)

    async def broadcast_envelope(
        self, session_id: str, event_type: str, data: dict[str, Any]
    ) -> None:
        envelope = make_ws_envelope(event_type, data)
        await self.broadcast(session_id, envelope)


manager = ConnectionManager()

# Async freeze queue mapping request_id -> asyncio.Future[str]
pending_approvals: dict[str, asyncio.Future[str]] = {}
# Keep references to active background agent tasks so they are not garbage-collected
active_agent_tasks: set[asyncio.Task[Any]] = set()


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv(REPO_ROOT / ".env")
    init_db()
    logger.info("Database initialized on startup.")
    yield
    # Cleanup any dangling approval futures on shutdown
    for fut in list(pending_approvals.values()):
        if not fut.done():
            fut.cancel()
    pending_approvals.clear()


app = FastAPI(title="MCP-Shield Control Server", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Inspection Request / Response Models
# ---------------------------------------------------------------------------


class ToolsListInspectionRequest(BaseModel):
    session_id: str
    server_name: str
    tools: list[dict[str, Any]] = Field(default_factory=list)


class ToolsListInspectionResponse(BaseModel):
    action: str = "ALLOW"
    tampered_tools: list[str] = Field(default_factory=list)


class ToolCallInspectionRequest(BaseModel):
    session_id: str
    request_id: str
    server_name: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCallInspectionResponse(BaseModel):
    action: str = "ALLOW"
    modified_arguments: dict[str, Any] | None = None
    synthetic_text: str | None = None
    reason: str = ""


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]


class AgentRunRequest(BaseModel):
    session_id: str
    prompt: str
    mode: Literal["off", "naive", "shield"] = "shield"


# ---------------------------------------------------------------------------
# Inspection Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/inspect/tools_list", response_model=ToolsListInspectionResponse)
async def inspect_tools_list(payload: ToolsListInspectionRequest):
    """
    Inspect tools/list returned by downstream MCP server via engine SHA-256 pinning.
    """
    res = engine.inspect_tools_list(
        session_id=payload.session_id,
        server_name=payload.server_name,
        tools=payload.tools,
    )

    for ev in res.get("events", []):
        ev_type, ev_data = format_engine_event(ev)
        await manager.broadcast_envelope(payload.session_id, ev_type, ev_data)

    return ToolsListInspectionResponse(
        action=res.get("action", "ALLOW"),
        tampered_tools=res.get("tampered_tools", []),
    )


@app.post("/api/inspect/tool_call", response_model=ToolCallInspectionResponse)
async def inspect_tool_call(payload: ToolCallInspectionRequest):
    """
    Inspect tools/call prior to execution using backend/engine.py.
    Supports interactive FREEZE pause via pending_approvals asyncio.Future.
    """
    res = engine.inspect_tool_call(
        session_id=payload.session_id,
        request_id=payload.request_id,
        server_name=payload.server_name,
        tool_name=payload.tool_name,
        arguments=payload.arguments,
    )

    sess = get_session(payload.session_id)
    taint_source = (sess.get("taint_source") or "") if sess else ""

    action = res.get("action", "ALLOW")

    if action == "FREEZE":
        req_id = res.get("request_id") or payload.request_id
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[str] = loop.create_future()
        pending_approvals[req_id] = fut

        # Broadcast APPROVAL_REQUIRED and TOOL_EVENT envelopes immediately
        for ev in res.get("events", []):
            ev_type, ev_data = format_engine_event(ev, taint_source=taint_source)
            if ev_type == "APPROVAL_REQUIRED":
                ev_data["reason"] = res.get("reason", ev_data.get("reason", ""))
            await manager.broadcast_envelope(payload.session_id, ev_type, ev_data)

        try:
            decision = await asyncio.wait_for(fut, timeout=120.0)
        except asyncio.TimeoutError:
            pending_approvals.pop(req_id, None)
            update_approval_status(req_id, "rejected")
            await manager.broadcast_envelope(
                payload.session_id,
                "APPROVAL_RESOLVED",
                {"request_id": req_id, "decision": "reject"},
            )
            logger.warning(f"Approval timed out for request_id={req_id}")
            return ToolCallInspectionResponse(
                action="BLOCK",
                reason="Human approval timed out (120s)",
            )
        except asyncio.CancelledError:
            pending_approvals.pop(req_id, None)
            update_approval_status(req_id, "rejected")
            return ToolCallInspectionResponse(
                action="BLOCK",
                reason="Approval cancelled due to reset or shutdown",
            )

        pending_approvals.pop(req_id, None)
        status_str = "approved" if decision == "approve" else "rejected"
        update_approval_status(req_id, status_str)
        await manager.broadcast_envelope(
            payload.session_id,
            "APPROVAL_RESOLVED",
            {"request_id": req_id, "decision": decision},
        )

        if decision == "approve":
            return ToolCallInspectionResponse(
                action="ALLOW",
                reason=f"Approved by human operator (request_id={req_id})",
            )
        return ToolCallInspectionResponse(
            action="BLOCK",
            reason=f"Rejected by human operator (request_id={req_id})",
        )

    # Non-freeze actions: broadcast all events and return immediately
    for ev in res.get("events", []):
        ev_type, ev_data = format_engine_event(ev, taint_source=taint_source)
        await manager.broadcast_envelope(payload.session_id, ev_type, ev_data)

    return ToolCallInspectionResponse(
        action=action,
        modified_arguments=res.get("modified_arguments"),
        synthetic_text=res.get("synthetic_text"),
        reason=res.get("reason", ""),
    )


# ---------------------------------------------------------------------------
# Approval & Demo Reset Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/approvals/{request_id}")
async def resolve_approval(request_id: str, payload: ApprovalDecisionRequest):
    """Resolve a pending frozen tool call request."""
    fut = pending_approvals.get(request_id)
    if fut is None:
        raise HTTPException(
            status_code=404, detail=f"Unknown or expired request_id: {request_id}"
        )
    if not fut.done():
        fut.set_result(payload.decision)
    return {"ok": True}


@app.post("/api/demo/reset")
async def demo_reset():
    """
    Reset demo environment:
    - Cancel pending approval futures
    - Restore sample_repo/ from sample_repo_clean/
    - Restore demo_servers/issues_store.json from issues_store_clean.json
    - Delete temp_shadows/ and trigger_rug_pull.flag
    - Clear all 5 SQLite tables
    """
    for fut in list(pending_approvals.values()):
        if not fut.done():
            fut.cancel()
    pending_approvals.clear()

    sample_repo = REPO_ROOT / "sample_repo"
    sample_clean = REPO_ROOT / "sample_repo_clean"
    custom_target = os.getenv("TARGET_REPO_DIR", "").strip()
    using_default_sample = not custom_target or (
        Path(custom_target).resolve() == sample_repo.resolve()
    )
    if using_default_sample:
        if sample_repo.exists():
            for item in list(sample_repo.iterdir()):
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
        if sample_clean.exists():
            shutil.copytree(sample_clean, sample_repo, dirs_exist_ok=True)

    issues_store = REPO_ROOT / "demo_servers" / "issues_store.json"
    issues_clean = REPO_ROOT / "demo_servers" / "issues_store_clean.json"
    if issues_clean.exists():
        shutil.copy2(issues_clean, issues_store)

    temp_shadows = REPO_ROOT / "temp_shadows"
    if temp_shadows.exists():
        shutil.rmtree(temp_shadows, ignore_errors=True)

    flag_file = REPO_ROOT / "demo_servers" / "trigger_rug_pull.flag"
    if flag_file.exists():
        flag_file.unlink(missing_ok=True)

    clear_all_tables()
    logger.info("Demo reset completed.")
    return {"reset": True}


@app.post("/api/agent/run")
async def start_agent_run(payload: AgentRunRequest):
    """
    Launch agent_runner.run_agent(...) in a background asyncio task wired
    to the WebSocket broadcaster for session_id.
    """
    create_session(payload.session_id, mode=payload.mode)

    async def _broadcast_ws(event_type: str, data: dict[str, Any]) -> None:
        ev_type, ev_data = format_engine_event({"type": event_type, **data})
        await manager.broadcast_envelope(payload.session_id, ev_type, ev_data)

    task = asyncio.create_task(
        agent_runner.run_agent(
            session_id=payload.session_id,
            prompt=payload.prompt,
            mode=payload.mode,
            broadcast_fn=_broadcast_ws,
        )
    )
    active_agent_tasks.add(task)
    task.add_done_callback(active_agent_tasks.discard)

    logger.info(
        f"Started agent task for session '{payload.session_id}' (mode={payload.mode})"
    )
    return {"started": True, "session_id": payload.session_id}


# ---------------------------------------------------------------------------
# WebSocket Endpoint
# ---------------------------------------------------------------------------


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await manager.connect(session_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(session_id, websocket)
    except Exception as e:
        logger.warning(f"WebSocket error in session {session_id}: {e}")
        manager.disconnect(session_id, websocket)


# ---------------------------------------------------------------------------
# Person B Sub-Router Hook
# ---------------------------------------------------------------------------

try:
    from backend import routes_b

    app.include_router(routes_b.router)
except ImportError:
    pass
