"""Lethal Trifecta MCP configuration auditor and shield_proxy snippet generator."""

from __future__ import annotations

import json
import re
from typing import Any

_UNTRUSTED_KEYWORDS: tuple[str, ...] = (
    "github",
    "gitlab",
    "issue",
    "jira",
    "linear",
    "slack",
    "discord",
    "reddit",
    "email",
    "gmail",
    "outlook",
    "web",
    "fetch",
    "puppeteer",
    "playwright",
    "browser",
    "rss",
    "confluence",
    "search",
)

_PRIVATE_KEYWORDS: tuple[str, ...] = (
    "filesystem",
    "workspace",
    "file",
    "files",
    "repo",
    "git",
    "memory",
    "notion",
    "postgres",
    "postgresql",
    "sqlite",
    "mysql",
    "mongo",
    "mongodb",
    "redis",
    "db",
    "database",
    "env",
    "secret",
    "secrets",
    "vault",
    "1password",
    "aws",
    "gcp",
    "azure",
    "ssh",
    "drive",
    "gdrive",
)

_EGRESS_KEYWORDS: tuple[str, ...] = (
    "github",
    "gitlab",
    "slack",
    "discord",
    "email",
    "gmail",
    "send",
    "post",
    "push",
    "terminal",
    "bash",
    "shell",
    "exec",
    "cmd",
    "powershell",
    "docker",
    "curl",
    "http",
    "webhook",
    "ssh",
    "deploy",
)


def _extract_servers(config_json: dict[str, Any]) -> tuple[str, dict[str, dict[str, Any]]]:
    if isinstance(config_json.get("mcpServers"), dict):
        return "mcpServers", {
            k: v for k, v in config_json["mcpServers"].items() if isinstance(v, dict)
        }
    if isinstance(config_json.get("servers"), dict):
        return "servers", {
            k: v for k, v in config_json["servers"].items() if isinstance(v, dict)
        }
    direct = {
        k: v
        for k, v in config_json.items()
        if isinstance(v, dict) and any(field in v for field in ("command", "args", "url"))
    }
    return "mcpServers", direct


def _server_tokens(name: str, server_cfg: dict[str, Any]) -> set[str]:
    parts: list[str] = [name]
    for key in ("command", "url", "description", "type"):
        val = server_cfg.get(key)
        if isinstance(val, str):
            parts.append(val)
    args = server_cfg.get("args")
    if isinstance(args, list):
        parts.extend(str(item) for item in args)
    env = server_cfg.get("env")
    if isinstance(env, dict):
        parts.extend(str(k) for k in env.keys())
    return set(re.findall(r"[a-z0-9]+", " ".join(parts).lower()))


def _matches_any(tokens: set[str], keywords: tuple[str, ...]) -> bool:
    return any(kw in tokens for kw in keywords)


def _build_wrapped_snippet(container_key: str, servers: dict[str, dict[str, Any]]) -> str:
    wrapped_servers: dict[str, dict[str, Any]] = {}
    for name, cfg in servers.items():
        command = cfg.get("command")
        args = cfg.get("args") if isinstance(cfg.get("args"), list) else []

        if isinstance(command, str) and command.strip():
            already_wrapped = any("shield_proxy.py" in str(item) for item in [command, *args])
            if already_wrapped:
                wrapped_servers[name] = dict(cfg)
            else:
                new_cfg: dict[str, Any] = {
                    "command": "python",
                    "args": [
                        "proxy/shield_proxy.py",
                        "--server-name",
                        name,
                        "--session-id",
                        "default",
                        "--",
                        command,
                        *[str(a) for a in args],
                    ],
                }
                if isinstance(cfg.get("env"), dict):
                    new_cfg["env"] = cfg["env"]
                if isinstance(cfg.get("cwd"), str):
                    new_cfg["cwd"] = cfg["cwd"]
                wrapped_servers[name] = new_cfg
        else:
            wrapped_servers[name] = dict(cfg)

    return json.dumps({container_key: wrapped_servers}, indent=2)


def audit_config(config_json: dict[str, Any]) -> dict[str, Any]:
    """Analyze an MCP config for the Lethal Trifecta and return a wrapped snippet."""
    container_key, servers = _extract_servers(config_json)

    untrusted: list[str] = []
    private: list[str] = []
    egress: list[str] = []

    for name, cfg in servers.items():
        tokens = _server_tokens(name, cfg)
        if _matches_any(tokens, _UNTRUSTED_KEYWORDS):
            untrusted.append(name)
        if _matches_any(tokens, _PRIVATE_KEYWORDS):
            private.append(name)
        if _matches_any(tokens, _EGRESS_KEYWORDS):
            egress.append(name)

    legs_present = sum(bool(leg) for leg in (untrusted, private, egress))
    if legs_present == 3:
        risk_level = "CRITICAL"
    elif legs_present == 2:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    risky_combos: list[str] = []
    if untrusted and private and egress:
        risky_combos.append(
            f"Lethal Trifecta: Untrusted input ({', '.join(untrusted)}) + "
            f"Private data ({', '.join(private)}) + "
            f"External egress/exec ({', '.join(egress)}) enables indirect prompt injection exfiltration."
        )
    if untrusted and private:
        risky_combos.append(
            f"Data Exposure Pair: Untrusted input ({', '.join(untrusted)}) can steer the agent "
            f"to read private data ({', '.join(private)})."
        )
    if private and egress:
        risky_combos.append(
            f"Exfiltration Pair: Private data ({', '.join(private)}) paired with external "
            f"egress/exec ({', '.join(egress)}) risks silent secret leakage."
        )
    if untrusted and egress:
        risky_combos.append(
            f"Hijack Execution Pair: Untrusted input ({', '.join(untrusted)}) paired with "
            f"external egress/exec ({', '.join(egress)}) risks unauthorized outbound actions or RCE."
        )

    return {
        "risk_level": risk_level,
        "legs": {
            "untrusted": untrusted,
            "private": private,
            "egress": egress,
        },
        "risky_combos": risky_combos,
        "wrapped_snippet": _build_wrapped_snippet(container_key, servers),
    }
