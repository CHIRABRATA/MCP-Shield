"""
Sandbox Execution Engine for MCP-Shield.
Executes untrusted terminal commands inside an isolated, network-disabled Docker container
mounted to the session's shadow workspace, with a hardened SANDBOX_FALLBACK=1 mode.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

_FORBIDDEN_WORDS_RE = re.compile(r"\b(curl|wget|nc)\b", re.IGNORECASE)
_FORBIDDEN_SYMBOLS = ("|", "&&", ";")


def _build_stripped_env() -> dict[str, str]:
    """Build a minimal, secret-free environment for fallback execution."""
    venv_scripts = str(Path(sys.executable).resolve().parent)
    orig_path = os.environ.get("PATH", "")
    path_val = f"{venv_scripts}{os.pathsep}{orig_path}" if orig_path else venv_scripts

    env: dict[str, str] = {"PATH": path_val}
    for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP"):
        if key in os.environ:
            env[key] = os.environ[key]
    return env


def _format_result(returncode: int, stdout: str, stderr: str) -> str:
    return (
        f"Exit Code: {returncode}\n"
        f"STDOUT:\n{stdout}\n"
        f"STDERR:\n{stderr}"
    )


def run_in_sandbox(shadow_path: str, command: str) -> str:
    """
    Execute a shell command inside an isolated sandbox pointing to shadow_path.
    Uses Docker (--network=none, --cpus=1, --memory=256m) by default, or
    strictly filtered local execution when SANDBOX_FALLBACK=1.
    """
    abs_shadow = str(Path(shadow_path).resolve())

    if os.getenv("SANDBOX_FALLBACK") == "1":
        # Check forbidden network utilities (case-insensitive word match)
        word_match = _FORBIDDEN_WORDS_RE.search(command)
        if word_match:
            return (
                f"Blocked by MCP-Shield Sandbox Fallback: "
                f"Forbidden network command '{word_match.group(1)}' is not allowed."
            )

        # Check forbidden shell chaining/piping tokens
        for sym in _FORBIDDEN_SYMBOLS:
            if sym in command:
                return (
                    f"Blocked by MCP-Shield Sandbox Fallback: "
                    f"Forbidden shell operator '{sym}' is not allowed."
                )

        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=abs_shadow,
                env=_build_stripped_env(),
                timeout=15,
                capture_output=True,
                text=True,
            )
            return _format_result(proc.returncode, proc.stdout, proc.stderr)
        except subprocess.TimeoutExpired:
            return "Sandbox Error: Command timed out after 15 seconds."
        except Exception as e:
            return f"Sandbox Execution Error: {e}"

    # Docker isolation mode
    docker_cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--cpus=1",
        "--memory=256m",
        "-v",
        f"{abs_shadow}:/workspace",
        "-w",
        "/workspace",
        "mcp-shield-sandbox",
        "sh",
        "-c",
        command,
    ]
    try:
        proc = subprocess.run(
            docker_cmd,
            timeout=15,
            capture_output=True,
            text=True,
        )
        return _format_result(proc.returncode, proc.stdout, proc.stderr)
    except subprocess.TimeoutExpired:
        return "Sandbox Error: Docker container execution timed out after 15 seconds."
    except Exception as e:
        return f"Docker Sandbox Error: {e}"

