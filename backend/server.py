"""
MCP-Shield Backend Control Server.
FastAPI app running on 127.0.0.1:8000.
Handles WebSocket events and inspection endpoints for tools/list and tools/call.
"""

import json
import logging
import sys
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.db import create_session, get_session, init_db, log_event

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[%(asctime)s] [backend_server] %(levelname)s: %(message)s",
)
logger = logging.getLogger("backend_server")


class ConnectionManager:
    """Tracks active WebSockets per session_id and broadcasts JSON envelopes."""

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


manager = ConnectionManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("Database initialized on startup.")
    yield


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
    reason: str = "initial pass-through"


# ---------------------------------------------------------------------------
# Inspection Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/inspect/tools_list", response_model=ToolsListInspectionResponse)
async def inspect_tools_list(payload: ToolsListInspectionRequest):
    """
    Inspect tools/list returned by downstream MCP server.
    Initial implementation passes all tools as ALLOW.
    """
    logger.info(
        f"tools_list inspection for session '{payload.session_id}' server '{payload.server_name}' ({len(payload.tools)} tools)"
    )
    return ToolsListInspectionResponse(action="ALLOW", tampered_tools=[])


@app.post("/api/inspect/tool_call", response_model=ToolCallInspectionResponse)
async def inspect_tool_call(payload: ToolCallInspectionRequest):
    """
    Inspect tools/call prior to execution.
    Ensures session exists, logs ALLOW event in SQLite, and returns pass-through.
    """
    sess = get_session(payload.session_id)
    if not sess:
        create_session(payload.session_id)

    args_json = json.dumps(payload.arguments)
    event_id = log_event(
        session_id=payload.session_id,
        server_name=payload.server_name,
        tool_name=payload.tool_name,
        arguments_json=args_json,
        decision="ALLOW",
        reason="initial pass-through",
    )

    # Broadcast TOOL_EVENT envelope over WebSocket
    await manager.broadcast(
        payload.session_id,
        {
            "type": "TOOL_EVENT",
            "id": event_id,
            "session_id": payload.session_id,
            "server_name": payload.server_name,
            "tool_name": payload.tool_name,
            "arguments": payload.arguments,
            "decision": "ALLOW",
            "reason": "initial pass-through",
        },
    )

    logger.info(
        f"tool_call inspection for session '{payload.session_id}': {payload.server_name}.{payload.tool_name} -> ALLOW (event_id={event_id})"
    )

    return ToolCallInspectionResponse(
        action="ALLOW",
        modified_arguments=None,
        synthetic_text=None,
        reason="initial pass-through",
    )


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

