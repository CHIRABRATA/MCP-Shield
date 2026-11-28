"""FastAPI router for shadow diffs, issue management, and config auditing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from mcp_shield import auditor, shadow
from mcp_shield.config import get_data_dir, get_project_dir

router = APIRouter()


def _issues_store_path() -> Path:
    project_issues = get_project_dir() / "demo_servers" / "issues_store.json"
    if project_issues.exists():
        return project_issues
    return get_data_dir() / "issues_store.json"


class IssueUpdateRequest(BaseModel):
    title: str
    body: str


class AuditRequest(BaseModel):
    config_json: dict[str, Any]


def _load_issues_raw() -> tuple[list[dict[str, Any]], bool]:
    issues_path = _issues_store_path()
    if not issues_path.exists():
        return ([], False)
    try:
        raw = json.loads(issues_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return ([], False)
    if isinstance(raw, dict) and isinstance(raw.get("issues"), list):
        return (raw["issues"], True)
    if isinstance(raw, list):
        return (raw, False)
    return ([], False)


def _save_issues_raw(issues: list[dict[str, Any]], wrapped_in_dict: bool) -> None:
    issues_path = _issues_store_path()
    issues_path.parent.mkdir(parents=True, exist_ok=True)
    payload: Any = {"issues": issues} if wrapped_in_dict else issues
    issues_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


@router.get("/api/issues")
def get_issues() -> dict[str, list[dict[str, Any]]]:
    issues, _ = _load_issues_raw()
    return {"issues": issues}


@router.post("/api/issues/{issue_id}")
def upsert_issue(issue_id: int, req: IssueUpdateRequest) -> dict[str, Any]:
    issues, wrapped_in_dict = _load_issues_raw()
    updated = False
    for issue in issues:
        if issue.get("id") == issue_id:
            issue["title"] = req.title
            issue["body"] = req.body
            updated = True
            break

    if not updated:
        issues.append(
            {
                "id": issue_id,
                "title": req.title,
                "body": req.body,
                "status": "open",
                "comments": [],
            }
        )

    _save_issues_raw(issues, wrapped_in_dict)
    return {"ok": True, "issue_id": issue_id}


@router.get("/api/shadow/{session_id}/diff")
def get_shadow_diff(session_id: str) -> dict[str, list[dict[str, Any]]]:
    try:
        files = shadow.get_shadow_diff(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"files": files}


@router.post("/api/shadow/{session_id}/merge")
def merge_shadow(session_id: str) -> dict[str, list[str]]:
    try:
        merged_files = shadow.merge_shadow(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"merged_files": merged_files}


@router.post("/api/shadow/{session_id}/nuke")
def nuke_shadow(session_id: str) -> dict[str, bool]:
    try:
        nuked = shadow.nuke_shadow(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"nuked": nuked}


@router.post("/api/audit")
def audit_mcp_config(req: AuditRequest) -> dict[str, Any]:
    return auditor.audit_config(req.config_json)

