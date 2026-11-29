"""FastAPI router for shadow diffs, issue management, and config auditing."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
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
def get_issues() -> dict[str, Any]:
    target_dir = str(get_project_dir())
    repo = os.getenv("GITHUB_REPO", "").strip()
    token = os.getenv("GITHUB_TOKEN", "").strip()

    if repo:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "MCP-Shield",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            resp = httpx.get(
                f"https://api.github.com/repos/{repo}/issues",
                params={"state": "open", "per_page": 30},
                headers=headers,
                timeout=15.0,
            )
            resp.raise_for_status()
            items = resp.json()
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"GitHub API returned {exc.response.status_code} for {repo}: {exc.response.text[:200]}",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to reach GitHub API for {repo}: {exc}",
            ) from exc

        issues = [
            {
                "id": item["number"],
                "title": item.get("title", ""),
                "body": item.get("body") or "",
                "state": item.get("state", "open"),
                "url": item.get("html_url", ""),
            }
            for item in items
            if "pull_request" not in item
        ]
        return {
            "source": "github",
            "repo": repo,
            "target_dir": target_dir,
            "issues": issues,
        }

    issues, _ = _load_issues_raw()
    return {
        "source": "local",
        "repo": get_project_dir().name,
        "target_dir": target_dir,
        "issues": issues,
    }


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

