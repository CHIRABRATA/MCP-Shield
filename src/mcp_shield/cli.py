"""CLI entrypoints for MCP-Shield (`mcp-start` and `mcp-shield`)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from mcp_shield import auditor, proxy
from mcp_shield.config import (
    get_data_dir,
    get_db_path,
    get_policy_path,
    get_project_dir,
)


def start_dashboard(argv: list[str] | None = None) -> None:
    """Entrypoint for `mcp-start` dashboard and control server."""
    parser = argparse.ArgumentParser(
        prog="mcp-start",
        description="Start the MCP-Shield Control Server and Web Console",
    )
    parser.add_argument(
        "--project-dir",
        default=".",
        help="Target workspace directory to protect (default: current directory)",
    )
    parser.add_argument("--port", type=int, default=8000, help="Server port (default: 8000)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the web browser",
    )
    args = parser.parse_args(argv)

    os.environ["MCP_SHIELD_PROJECT_DIR"] = str(Path(args.project_dir).resolve())

    if not args.no_browser:
        url = f"http://{args.host}:{args.port}"
        timer = threading.Timer(1.2, webbrowser.open, args=[url])
        timer.daemon = True
        timer.start()

    uvicorn.run("mcp_shield.server:app", host=args.host, port=args.port)


def _cmd_init(config_path: str, output_path: str | None = None) -> int:
    src = Path(config_path).resolve()
    if not src.exists():
        sys.stderr.write(f"Error: Config file not found: {src}\n")
        return 1

    try:
        config_data = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"Error: Invalid JSON in {src}: {exc}\n")
        return 1

    report = auditor.audit_config(config_data)
    sys.stdout.write(f"MCP-Shield Risk Level: {report['risk_level']}\n")
    for combo in report.get("risky_combos", []):
        sys.stdout.write(f"  - {combo}\n")

    dest = (
        Path(output_path).resolve()
        if output_path
        else src.with_name(f"{src.stem}.shield{src.suffix}")
    )
    dest.write_text(report["wrapped_snippet"] + "\n", encoding="utf-8")
    sys.stdout.write(f"Wrapped MCP configuration written to: {dest}\n")
    return 0


def _cmd_status() -> int:
    sys.stdout.write("MCP-Shield Configuration Status\n")
    sys.stdout.write(f"  project_dir : {get_project_dir()}\n")
    sys.stdout.write(f"  data_dir    : {get_data_dir()}\n")
    sys.stdout.write(f"  db_path     : {get_db_path()}\n")
    sys.stdout.write(f"  policy_path : {get_policy_path()}\n")
    return 0


def main(argv: list[str] | None = None) -> None:
    """Entrypoint for `mcp-shield` CLI (`proxy`, `init`, `status`)."""
    parser = argparse.ArgumentParser(
        prog="mcp-shield",
        description="MCP-Shield CLI: runtime proxy, config auditor, and status",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    proxy_parser = subparsers.add_parser(
        "proxy",
        help="Wrap an MCP stdio server through MCP-Shield",
    )
    proxy_parser.add_argument("--server-name", required=True, help="Target server name")
    proxy_parser.add_argument("--session-id", required=True, help="Security session ID")
    proxy_parser.add_argument(
        "target_command",
        nargs=argparse.REMAINDER,
        help="Target MCP server command (prefix with --)",
    )

    init_parser = subparsers.add_parser(
        "init",
        help="Audit an agent MCP JSON config and generate a shielded config",
    )
    init_parser.add_argument("--config", required=True, help="Path to MCP config JSON file")
    init_parser.add_argument(
        "--output",
        default=None,
        help="Optional output path (defaults to <config>.shield.json)",
    )

    subparsers.add_parser(
        "status",
        help="Print resolved project_dir, data_dir, db_path, and policy_path",
    )

    args = parser.parse_args(argv)

    if args.subcommand == "proxy":
        proxy_argv = ["--server-name", args.server_name, "--session-id", args.session_id]
        proxy_argv.extend(args.target_command)
        proxy.main(proxy_argv)
    elif args.subcommand == "init":
        sys.exit(_cmd_init(args.config, args.output))
    elif args.subcommand == "status":
        sys.exit(_cmd_status())

