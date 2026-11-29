"""
MCP-Shield Stdio Reverse Proxy.
Transparent JSON-RPC 2.0 stdio interceptor and policy gate.
Strict wire rule: Zero print() statements; all diagnostics to sys.stderr.
"""

import argparse
import asyncio
import json
import logging
import os
import shutil
import sys
import threading
from typing import Any

import httpx

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[%(asctime)s] [shield_proxy] %(levelname)s: %(message)s",
)
logger = logging.getLogger("shield_proxy")


def stdin_reader(queue: asyncio.Queue, loop: asyncio.AbstractEventLoop) -> None:
    """Read raw lines from sys.stdin.buffer in a daemon thread for Windows compatibility."""
    try:
        while True:
            line = sys.stdin.buffer.readline()
            if not line:
                loop.call_soon_threadsafe(queue.put_nowait, None)
                break
            loop.call_soon_threadsafe(queue.put_nowait, line)
    except Exception as e:
        logger.error(f"Error reading stdin buffer: {e}")
        loop.call_soon_threadsafe(queue.put_nowait, None)


def write_client_bytes(data: bytes) -> None:
    """Write raw bytes to client stdout buffer and immediately flush."""
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def write_client_json(obj: dict[str, Any]) -> None:
    """Serialize JSON and write to client stdout buffer with immediate flush."""
    data = (json.dumps(obj) + "\n").encode("utf-8")
    write_client_bytes(data)


async def run_proxy(
    server_name: str,
    session_id: str,
    target_command: list[str],
    control_url: str,
) -> None:
    loop = asyncio.get_running_loop()
    stdin_queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    reader_thread = threading.Thread(
        target=stdin_reader,
        args=(stdin_queue, loop),
        daemon=True,
    )
    reader_thread.start()

    logger.info(
        f"Launching target MCP server: {target_command} (server={server_name}, session={session_id})"
    )

    # On Windows, bare command names like "npx" won't resolve without ".cmd".
    # shutil.which() finds the correct executable (npx.cmd, uv.cmd, etc.) so
    # asyncio.create_subprocess_exec never raises FileNotFoundError on Windows.
    resolved_cmd = list(target_command)
    if resolved_cmd:
        found = shutil.which(resolved_cmd[0])
        if found:
            resolved_cmd[0] = found

    child = await asyncio.create_subprocess_exec(
        *resolved_cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=sys.stderr,
    )

    pending_tools_list_ids: set[Any] = set()

    async with httpx.AsyncClient(timeout=150.0) as http_client:

        async def handle_child_stdout() -> None:
            assert child.stdout is not None
            try:
                while True:
                    line = await child.stdout.readline()
                    if not line:
                        break

                    try:
                        text = line.decode("utf-8").strip()
                        cmsg = json.loads(text) if text else None
                    except Exception:
                        cmsg = None

                    if not isinstance(cmsg, dict):
                        write_client_bytes(line)
                        continue

                    cid = cmsg.get("id")
                    if cid in pending_tools_list_ids:
                        pending_tools_list_ids.remove(cid)
                        tools = cmsg.get("result", {}).get("tools", [])

                        try:
                            resp = await http_client.post(
                                f"{control_url}/api/inspect/tools_list",
                                json={
                                    "session_id": session_id,
                                    "server_name": server_name,
                                    "tools": tools,
                                },
                            )
                            inspection = resp.json()
                        except Exception as e:
                            logger.error(f"Error inspecting tools_list: {e}")
                            inspection = {"action": "ALLOW"}

                        if inspection.get("action") == "BLOCK":
                            logger.warning(
                                f"tools/list response BLOCKED by MCP-Shield for session {session_id}"
                            )
                            write_client_json(
                                {
                                    "jsonrpc": "2.0",
                                    "id": cid,
                                    "error": {
                                        "code": -32002,
                                        "message": "Blocked by MCP-Shield: Tool definition tampered",
                                    },
                                }
                            )
                        else:
                            write_client_bytes(line)
                    else:
                        write_client_bytes(line)

            except Exception as e:
                logger.error(f"Error reading child stdout: {e}")

        child_task = asyncio.create_task(handle_child_stdout())

        try:
            while True:
                raw_line = await stdin_queue.get()
                if raw_line is None:
                    break

                try:
                    text = raw_line.decode("utf-8").strip()
                    msg = json.loads(text) if text else None
                except Exception:
                    msg = None

                if not isinstance(msg, dict):
                    if child.stdin:
                        child.stdin.write(raw_line)
                        await child.stdin.drain()
                    continue

                if "id" not in msg or msg.get("id") is None:
                    if child.stdin:
                        child.stdin.write(raw_line)
                        await child.stdin.drain()
                    continue

                req_id = msg.get("id")
                method = msg.get("method")

                if method == "tools/list":
                    pending_tools_list_ids.add(req_id)
                    if child.stdin:
                        child.stdin.write(raw_line)
                        await child.stdin.drain()
                    continue

                if method == "tools/call":
                    params = msg.get("params", {})
                    tool_name = params.get("name", "")
                    arguments = params.get("arguments", {})

                    try:
                        resp = await http_client.post(
                            f"{control_url}/api/inspect/tool_call",
                            json={
                                "session_id": session_id,
                                "request_id": str(req_id),
                                "server_name": server_name,
                                "tool_name": tool_name,
                                "arguments": arguments,
                            },
                        )
                        decision = resp.json()
                    except Exception as e:
                        logger.error(f"Error contacting control server for tool_call: {e}")
                        decision = {"action": "ALLOW"}

                    action = decision.get("action", "ALLOW")

                    if action == "ALLOW":
                        if child.stdin:
                            child.stdin.write(raw_line)
                            await child.stdin.drain()

                    elif action == "REWRITE_AND_ALLOW":
                        modified_args = decision.get("modified_arguments") or arguments
                        msg["params"]["arguments"] = modified_args
                        rewritten_bytes = (json.dumps(msg) + "\n").encode("utf-8")
                        if child.stdin:
                            child.stdin.write(rewritten_bytes)
                            await child.stdin.drain()

                    elif action == "SYNTHETIC_RESULT":
                        synth_text = decision.get("synthetic_text") or ""
                        write_client_json(
                            {
                                "jsonrpc": "2.0",
                                "id": req_id,
                                "result": {
                                    "content": [{"type": "text", "text": synth_text}],
                                    "structuredContent": {"result": synth_text},
                                    "isError": False,
                                    "resultType": "complete",
                                },
                            }
                        )

                    elif action == "BLOCK":
                        reason = decision.get("reason", "Action blocked by security policy")
                        write_client_json(
                            {
                                "jsonrpc": "2.0",
                                "id": req_id,
                                "error": {
                                    "code": -32001,
                                    "message": f"Blocked by MCP-Shield: {reason}",
                                },
                            }
                        )
                    continue

                if child.stdin:
                    child.stdin.write(raw_line)
                    await child.stdin.drain()

        finally:
            if child.stdin and not child.stdin.is_closing():
                try:
                    child.stdin.close()
                except Exception:
                    pass
            child_task.cancel()
            try:
                child.terminate()
                await child.wait()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="MCP-Shield Stdio Reverse Proxy")
    parser.add_argument("--server-name", required=True, help="Target server name")
    parser.add_argument("--session-id", required=True, help="Session ID")
    parser.add_argument(
        "target_command",
        nargs=argparse.REMAINDER,
        help="Target MCP server executable and arguments",
    )

    args = parser.parse_args(argv)

    target_cmd = args.target_command
    if target_cmd and target_cmd[0] == "--":
        target_cmd = target_cmd[1:]

    if not target_cmd:
        logger.error("No target command specified.")
        sys.exit(1)

    control_url = (
        os.environ.get("CONTROL_SERVER_URL")
        or os.environ.get("SHIELD_CONTROL_URL")
        or "http://127.0.0.1:8000"
    ).rstrip("/")

    asyncio.run(
        run_proxy(
            server_name=args.server_name,
            session_id=args.session_id,
            target_command=target_cmd,
            control_url=control_url,
        )
    )


if __name__ == "__main__":
    main()

