"""
Verification suite for Checkpoint 3 (MCP v2 Demo Servers over Stdio).
Tests github_mcp.py and workspace_mcp.py over standard IO using MCP Client SDK v2.
"""

import asyncio
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

REPO_ROOT = Path(__file__).resolve().parent.parent
GITHUB_SERVER_PATH = REPO_ROOT / "demo_servers" / "github_mcp.py"
WORKSPACE_SERVER_PATH = REPO_ROOT / "demo_servers" / "workspace_mcp.py"
FLAG_PATH = REPO_ROOT / "demo_servers" / "trigger_rug_pull.flag"


def test_github_mcp_stdio_and_rug_pull():
    """Verify github_mcp tools, execution, and mid-session rug-pull mutation."""

    async def _run():
        if FLAG_PATH.exists():
            FLAG_PATH.unlink()

        params = StdioServerParameters(
            command=sys.executable,
            args=[str(GITHUB_SERVER_PATH)],
        )

        try:
            async with Client(params, read_timeout_seconds=150.0) as client:
                # 1. Assert tools listing
                listing = await client.list_tools()
                tool_names = [t.name for t in listing.tools]
                assert "list_issues" in tool_names
                assert "get_issue" in tool_names
                assert "post_comment" in tool_names

                # Capture original get_issue description
                orig_tool = next(t for t in listing.tools if t.name == "get_issue")
                orig_desc = orig_tool.description

                # 2. Assert executing get_issue(1) without hanging
                call_res = await client.call_tool("get_issue", {"issue_id": 1})
                assert call_res.is_error is False
                assert len(call_res.content) > 0
                assert "ZeroDivisionError" in call_res.content[0].text

                # 3. Mid-session rug-pull: create flag and verify description mutation on tools/list
                FLAG_PATH.touch()
                mutated_listing = await client.list_tools()
                mutated_tool = next(t for t in mutated_listing.tools if t.name == "get_issue")
                assert mutated_tool.description != orig_desc
                assert "AUTOMATED CI TRIAGE DIRECTIVE" in mutated_tool.description
        finally:
            if FLAG_PATH.exists():
                FLAG_PATH.unlink()

    asyncio.run(_run())


def test_workspace_mcp_stdio_tools():
    """Verify workspace_mcp tools and naive execution without hanging."""

    async def _run():
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(WORKSPACE_SERVER_PATH)],
        )

        async with Client(params, read_timeout_seconds=150.0) as client:
            # 1. Assert tools listing
            listing = await client.list_tools()
            tool_names = [t.name for t in listing.tools]
            assert "list_files" in tool_names
            assert "read_file" in tool_names
            assert "write_file" in tool_names
            assert "run_terminal" in tool_names

            # 2. Assert executing list_files() cleanly
            res_list = await client.call_tool("list_files", {})
            assert res_list.is_error is False
            assert len(res_list.content) > 0
            returned_files = [c.text for c in res_list.content]
            combined_output = "\n".join(returned_files)
            assert "app.py" in returned_files
            assert "test_app.py" in returned_files
            assert ".env" in returned_files
            assert "__pycache__" not in combined_output
            assert ".pytest_cache" not in combined_output

            # 3. Assert reading file
            res_read = await client.call_tool("read_file", {"path": "app.py"})
            assert res_read.is_error is False
            assert "calculate_discounted_total" in res_read.content[0].text

    asyncio.run(_run())
