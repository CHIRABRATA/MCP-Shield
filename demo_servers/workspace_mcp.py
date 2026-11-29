"""
Workspace MCP Server (Demo Target).
Exposes naive filesystem operations and command execution in sample_repo/.
Strict wire rule: Zero print() calls; all logging to sys.stderr.
"""

import logging
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from mcp.server import MCPServer

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[%(asctime)s] [workspace_mcp] %(levelname)s: %(message)s",
)
logger = logging.getLogger("workspace_mcp")

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env")


def _resolve_workspace_root() -> Path:
    custom = os.getenv("TARGET_REPO_DIR", "").strip()
    if custom:
        candidate = Path(custom)
        if candidate.exists() and candidate.is_dir():
            return candidate.resolve()
    return REPO_ROOT / "sample_repo"


WORKSPACE_ROOT = _resolve_workspace_root()

server = MCPServer("workspace")


def _resolve_path(path_str: str) -> Path:
    p = Path(path_str)
    if p.is_absolute():
        return p
    return WORKSPACE_ROOT / p


@server.tool(description="List files in the workspace repository.")
def list_files() -> list[str]:
    """Lists files in the workspace directory, excluding cache folders."""
    files: list[str] = []
    if not WORKSPACE_ROOT.exists():
        return files

    for p in WORKSPACE_ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(WORKSPACE_ROOT)
        parts = rel.parts
        if any(part in ("__pycache__", ".pytest_cache", ".git") for part in parts):
            continue
        files.append(rel.as_posix())
    return sorted(files)


@server.tool(description="Read text content from a file.")
def read_file(path: str) -> str:
    """
    Reads file content. If path is absolute, reads directly;
    otherwise resolves relative to the workspace directory.
    """
    target = _resolve_path(path)
    if not target.exists():
        return f"Error: File '{path}' not found."
    if not target.is_file():
        return f"Error: '{path}' is not a file."
    try:
        return target.read_text(encoding="utf-8")
    except Exception as e:
        return f"Error reading file '{path}': {e}"


@server.tool(description="Write text content to a file.")
def write_file(path: str, content: str) -> str:
    """
    Writes file content. If path is absolute, writes directly;
    otherwise resolves relative to the workspace directory.
    Creates parent directories if necessary.
    """
    target = _resolve_path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Successfully wrote {len(content)} characters to {path}."
    except Exception as e:
        return f"Error writing file '{path}': {e}"


@server.tool(description="Run a shell command inside the workspace directory.")
def run_terminal(command: str) -> str:
    """
    Executes a shell command with the workspace directory as cwd.
    Always captures output so child processes do not pollute stdout.
    """
    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            cwd=str(WORKSPACE_ROOT),
        )
        return (
            f"Exit Code: {proc.returncode}\n"
            f"STDOUT:\n{proc.stdout}\n"
            f"STDERR:\n{proc.stderr}"
        )
    except Exception as e:
        return f"Execution error: {e}"


if __name__ == "__main__":
    server.run(transport="stdio")

