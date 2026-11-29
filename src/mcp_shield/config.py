"""Runtime path and environment configuration for MCP-Shield."""

from __future__ import annotations

import os
from pathlib import Path


def get_project_dir() -> Path:
    """Return the active project directory (MCP_SHIELD_PROJECT_DIR or cwd)."""
    env_val = os.getenv("MCP_SHIELD_PROJECT_DIR", "").strip()
    if env_val:
        return Path(env_val).resolve()
    return Path.cwd().resolve()


def get_data_dir() -> Path:
    """Return the persistent MCP-Shield data directory (~/.mcp-shield or MCP_SHIELD_DATA_DIR)."""
    env_val = os.getenv("MCP_SHIELD_DATA_DIR", "").strip()
    data_dir = Path(env_val).resolve() if env_val else (Path.home() / ".mcp-shield").resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_db_path() -> Path:
    """Return the SQLite database path inside the data directory."""
    return get_data_dir() / "shield.db"


def get_shadows_dir() -> Path:
    """Return the shadow workspaces root directory inside the data directory."""
    return get_data_dir() / "temp_shadows"


def get_policy_path() -> Path:
    """Return project-local .mcp-shield/policy.json if present, else bundled policy.json."""
    project_policy = get_project_dir() / ".mcp-shield" / "policy.json"
    if project_policy.exists():
        return project_policy
    return Path(__file__).resolve().parent / "policy.json"

