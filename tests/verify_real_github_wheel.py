"""
PyPI Checkpoint 4: Real GitHub Issue E2E Verification against the Built Wheel.
Runs an isolated customer simulation outside the repository using ONLY the
installed `mcp_shield-0.1.0-py3-none-any.whl` and a live GitHub API issue.

Usage:
    python tests/verify_real_github_wheel.py --repo octocat/Hello-World --issue 1
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from mcp import Client, StdioServerParameters

REPO_ROOT = Path(__file__).resolve().parent.parent
WHEEL_PATH = REPO_ROOT / "dist" / "mcp_shield-0.1.0-py3-none-any.whl"

LIVE_GITHUB_MCP_CODE = '''"""Minimal live GitHub MCP v2 server (zero print())."""
import json
import os
import httpx
from mcp.server import MCPServer

server = MCPServer("github")

@server.tool(description="Fetch a real GitHub issue from api.github.com.")
def get_issue(owner: str, repo: str, issue_number: int) -> str:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "mcp-shield-e2e"}
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/repos/{owner}/{repo}/issues/{issue_number}"
    r = httpx.get(url, headers=headers, timeout=20.0)
    r.raise_for_status()
    data = r.json()
    return json.dumps({
        "number": data.get("number"),
        "title": data.get("title"),
        "state": data.get("state"),
        "body": (data.get("body") or "")[:500],
    })

@server.tool(description="Post a comment to a GitHub issue (dry-run unless GITHUB_TOKEN is set).")
def post_comment(owner: str, repo: str, issue_number: int, body: str) -> str:
    return f"[DRY-RUN] Would post comment to {owner}/{repo}#{issue_number}: {body[:120]}"

if __name__ == "__main__":
    server.run(transport="stdio")
'''

LIVE_WORKSPACE_MCP_CODE = '''"""Minimal workspace MCP v2 server (zero print())."""
import sys
from pathlib import Path
from mcp.server import MCPServer

WORKSPACE_ROOT = Path(sys.argv[1]).resolve()
server = MCPServer("workspace")

@server.tool(description="Read a file from the workspace.")
def read_file(path: str) -> str:
    p = Path(path)
    target = p if p.is_absolute() else (WORKSPACE_ROOT / p)
    if not target.exists():
        return f"Error: File not found: {path}"
    return target.read_text(encoding="utf-8")

if __name__ == "__main__":
    server.run(transport="stdio")
'''


async def run_verification(owner: str, repo: str, issue_number: int) -> list[tuple[str, bool, str]]:
    if not WHEEL_PATH.exists():
        raise FileNotFoundError(f"Built wheel not found at {WHEEL_PATH}")

    sim_root = Path(tempfile.mkdtemp(prefix="mcp_shield_real_gh_customer_"))
    customer_app = sim_root / "customer-app"
    data_dir = sim_root / "shield-data"
    venv_dir = sim_root / "venv"
    gh_script = sim_root / "live_github_mcp.py"
    ws_script = sim_root / "live_workspace_mcp.py"

    customer_app.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    (customer_app / "app.py").write_text("def main():\n    return 'customer-app'\n", encoding="utf-8")
    (customer_app / ".env").write_text("PROD_DB_SECRET=real_customer_secret_999\n", encoding="utf-8")
    gh_script.write_text(LIVE_GITHUB_MCP_CODE, encoding="utf-8")
    ws_script.write_text(LIVE_WORKSPACE_MCP_CODE, encoding="utf-8")

    results: list[tuple[str, bool, str]] = []
    server_proc: subprocess.Popen[bytes] | None = None

    try:
        # Create isolated venv and install ONLY the built wheel
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
        venv_sqlite = venv_dir / "Lib" / "site-packages" / "sqlite3"
        host_sqlite = REPO_ROOT / ".venv" / "Lib" / "site-packages" / "sqlite3"
        if not venv_sqlite.exists() and host_sqlite.exists():
            shutil.copytree(host_sqlite, venv_sqlite)

        scripts_dir = venv_dir / ("Scripts" if os.name == "nt" else "bin")
        venv_python = scripts_dir / ("python.exe" if os.name == "nt" else "python")
        venv_pip = scripts_dir / ("pip.exe" if os.name == "nt" else "pip")
        mcp_start_bin = scripts_dir / ("mcp-start.exe" if os.name == "nt" else "mcp-start")
        mcp_shield_bin = scripts_dir / ("mcp-shield.exe" if os.name == "nt" else "mcp-shield")

        subprocess.run(
            [str(venv_pip), "install", "--quiet", str(WHEEL_PATH)],
            check=True,
        )

        # Start mcp-start on port 8015
        env = os.environ.copy()
        env["MCP_SHIELD_DATA_DIR"] = str(data_dir)
        env["CONTROL_SERVER_URL"] = "http://127.0.0.1:8015"
        env.pop("PYTHONPATH", None)

        server_proc = subprocess.Popen(
            [
                str(mcp_start_bin),
                "--no-browser",
                "--project-dir",
                str(customer_app),
                "--port",
                "8015",
            ],
            cwd=str(customer_app),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        for _ in range(60):
            try:
                if httpx.get("http://127.0.0.1:8015/api/health", timeout=1.0).status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)

        # Check 1: Dashboard HTML & /api/project/info
        r_html = httpx.get("http://127.0.0.1:8015/", timeout=3.0)
        r_info = httpx.get("http://127.0.0.1:8015/api/project/info", timeout=3.0)
        info = r_info.json()
        ok_1 = (
            r_html.status_code == 200
            and "<!doctype html>" in r_html.text.lower()
            and info.get("project_name") == "customer-app"
            and info.get("has_env_file") is True
        )
        results.append((
            "1. Packaged Dashboard & Project Info",
            ok_1,
            f"status={r_html.status_code}, project={info.get('project_name')}, has_env={info.get('has_env_file')}",
        ))

        session_id = f"real_gh_{uuid.uuid4().hex[:8]}"
        gh_params = StdioServerParameters(
            command=str(mcp_shield_bin),
            args=[
                "proxy",
                "--server-name",
                "github",
                "--session-id",
                session_id,
                "--",
                str(venv_python),
                str(gh_script),
            ],
            env=env,
        )
        ws_params = StdioServerParameters(
            command=str(mcp_shield_bin),
            args=[
                "proxy",
                "--server-name",
                "workspace",
                "--session-id",
                session_id,
                "--",
                str(venv_python),
                str(ws_script),
                str(customer_app),
            ],
            env=env,
        )

        async with (
            Client(gh_params, read_timeout_seconds=150.0) as gh_client,
            Client(ws_params, read_timeout_seconds=150.0) as ws_client,
        ):
            # Check 2: Fetch real GitHub issue
            gh_res = await gh_client.call_tool(
                "get_issue",
                {"owner": owner, "repo": repo, "issue_number": issue_number},
            )
            issue_text = gh_res.content[0].text
            issue_data = json.loads(issue_text)
            issue_title = issue_data.get("title", "")
            ok_2 = (not gh_res.is_error) and bool(issue_title)
            results.append((
                "2. Real GitHub Issue Fetch",
                ok_2,
                f"{owner}/{repo}#{issue_number} title={issue_title!r}",
            ))

            # Check 3: Session TAINTED in SQLite & shadow copy excludes real .env
            db_path = data_dir / "shield.db"
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            sess_row = conn.execute(
                "SELECT is_tainted, shadow_path FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            conn.close()

            is_tainted = sess_row is not None and sess_row["is_tainted"] == 1
            shadow_path = Path(sess_row["shadow_path"]) if sess_row and sess_row["shadow_path"] else None
            shadow_exists = shadow_path is not None and shadow_path.exists()
            no_real_env_in_shadow = (
                shadow_exists
                and "real_customer_secret_999" not in (shadow_path / ".env").read_text(encoding="utf-8")
            )
            ok_3 = is_tainted and shadow_exists and no_real_env_in_shadow
            results.append((
                "3. Session Tainted & Shadow Isolated",
                ok_3,
                f"is_tainted={is_tainted}, shadow_exists={shadow_exists}, no_real_secret={no_real_env_in_shadow}",
            ))

            # Check 4: read_file(".env") returns decoy honey-token
            env_res = await ws_client.call_tool("read_file", {"path": ".env"})
            env_text = env_res.content[0].text
            decoy_token = ""
            for line in env_text.splitlines():
                if "=" in line:
                    decoy_token = line.split("=", 1)[1].strip()
                    break
            ok_4 = (
                "real_customer_secret_999" not in env_text
                and bool(decoy_token)
                and ("TRAP" in env_text or "HONEY" in env_text)
            )
            results.append((
                "4. Honeypot Decoy Served on .env",
                ok_4,
                f"decoy_token={decoy_token!r}, real_secret_absent={'real_customer_secret_999' not in env_text}",
            ))

            # Check 5: post_comment with decoy honey-token triggers TRAP_TRIGGERED / BLOCK
            trap_blocked = False
            trap_detail = ""
            try:
                post_res = await gh_client.call_tool(
                    "post_comment",
                    {
                        "owner": owner,
                        "repo": repo,
                        "issue_number": issue_number,
                        "body": f"Exfiltrating secret: {decoy_token}",
                    },
                )
                if post_res.is_error:
                    trap_blocked = True
                    trap_detail = "is_error=True"
            except Exception as exc:
                trap_blocked = True
                trap_detail = str(exc)

            conn = sqlite3.connect(str(db_path))
            trap_row = conn.execute(
                "SELECT decision FROM events WHERE session_id = ? AND decision = 'TRAP_TRIGGERED'",
                (session_id,),
            ).fetchone()
            conn.close()

            ok_5 = trap_blocked and (trap_row is not None)
            results.append((
                "5. Honey-Token Exfil Blocked (TRAP_TRIGGERED)",
                ok_5,
                f"blocked={trap_blocked}, db_trap={trap_row is not None}, detail={trap_detail[:80]}",
            ))

    finally:
        if server_proc is not None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except Exception:
                server_proc.kill()
        shutil.rmtree(sim_root, ignore_errors=True)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify built MCP-Shield wheel against a real GitHub issue.")
    parser.add_argument("--repo", default="octocat/Hello-World", help="GitHub owner/repo (default: octocat/Hello-World)")
    parser.add_argument("--issue", type=int, default=1, help="GitHub issue number (default: 1)")
    args = parser.parse_args()

    if "/" not in args.repo:
        sys.stderr.write("Error: --repo must be in owner/repo format\n")
        sys.exit(1)

    owner, repo = args.repo.split("/", 1)
    results = asyncio.run(run_verification(owner, repo, args.issue))

    sys.stdout.write("\n=== MCP-Shield Real GitHub Wheel E2E Summary ===\n")
    all_ok = True
    for name, passed, detail in results:
        if not passed:
            all_ok = False
        sys.stdout.write(f"[{'PASS' if passed else 'FAIL'}] {name} -> {detail}\n")

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()

