"""sync_mcp.py — 渲染 mcp.json 事实源到各 harness 原生 MCP 配置。

用法:
    uv run --no-project python scripts/sync_mcp.py [--write] [--repo-root PATH]

默认 --check（干跑，只报差异）。退出码: 0 无差异 / 1 有差异 / 2 错误。
目标端: zcode(config.json)、dsh-web、dsh-desktop(cordis.patch.yml)、antigravity(mcp_config.json)。
占位符 ${NAME} 解析顺序: 环境变量 > ~/.agent-extensions/secrets.json。key 永不入库。
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SECRETS_PATH = Path.home() / ".agent-extensions" / "secrets.json"
VALID_TARGETS = {"zcode", "dsh-web", "dsh-desktop", "antigravity"}
NAME_RE = re.compile(r"^[a-z0-9-]+$")
PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class SyncError(Exception):
    """Canonical source, secrets, or target config is unusable."""


def load_canonical(repo: Path) -> dict:
    """Parse and validate <repo>/mcp.json. Returns the raw document."""
    path = repo / "mcp.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SyncError(f"canonical source not found: {path}")
    except json.JSONDecodeError as exc:
        raise SyncError(f"mcp.json is not valid JSON: {exc}")
    servers = raw.get("servers")
    if not isinstance(servers, dict) or not servers:
        raise SyncError("mcp.json must contain a non-empty 'servers' object")
    for name, entry in servers.items():
        if not NAME_RE.match(name):
            raise SyncError(f"server {name!r}: name must match {NAME_RE.pattern}")
        if entry.get("type") not in ("stdio", "http"):
            raise SyncError(f"server {name}: type must be stdio|http")
        targets = entry.get("targets")
        if not isinstance(targets, list) or not targets or not set(targets) <= VALID_TARGETS:
            raise SyncError(
                f"server {name}: targets must be a non-empty subset of {sorted(VALID_TARGETS)}"
            )
        if entry["type"] == "stdio" and not entry.get("command"):
            raise SyncError(f"server {name}: stdio requires command")
        if entry["type"] == "http" and not entry.get("url"):
            raise SyncError(f"server {name}: http requires url")
    return raw


def load_secrets(path: Path | None = None) -> dict:
    """Load the out-of-repo secrets JSON. Missing file means no secrets yet."""
    p = path if path is not None else SECRETS_PATH
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SyncError(f"secrets file unreadable: {p}: {exc}")
    if not isinstance(data, dict):
        raise SyncError(f"secrets file must be a JSON object: {p}")
    return data


def resolve_placeholders(obj, secrets: dict):
    """Recursively replace ${NAME} in strings; env var wins over secrets file.

    Walks the whole structure collecting every unresolved name, then raises
    once so the error lists them all.
    """
    missing: set[str] = set()

    def walk(node):
        if isinstance(node, str):
            def sub(match: re.Match) -> str:
                name = match.group(1)
                if name in os.environ:
                    return os.environ[name]
                if name in secrets:
                    return str(secrets[name])
                missing.add(name)
                return match.group(0)

            return PLACEHOLDER_RE.sub(sub, node)
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    out = walk(obj)
    if missing:
        raise SyncError("unresolved placeholder(s): " + ", ".join(sorted(missing)))
    return out
