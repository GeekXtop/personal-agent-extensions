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


# ---------------------------------------------------------------------------
# Per-target renderers (pure functions; no filesystem access)
# ---------------------------------------------------------------------------


def _for_target(canon: dict, secrets: dict, target: str) -> list[tuple[str, dict]]:
    """[(name, resolved_entry)] in canonical order, filtered by target."""
    resolved = resolve_placeholders(canon["servers"], secrets)
    return [(n, e) for n, e in resolved.items() if target in e.get("targets", [])]


def render_zcode(canon: dict, secrets: dict) -> dict:
    """{name: {type, command/args/env | url/headers}} for zcode config.json."""
    out: dict = {}
    for name, entry in _for_target(canon, secrets, "zcode"):
        shaped = {k: v for k, v in entry.items() if k != "targets"}
        out[name] = shaped
    return out


def render_antigravity(canon: dict, secrets: dict) -> dict:
    """{"mcpServers": {name: {command/args/env | url/headers}}} — no type key."""
    servers: dict = {}
    for name, entry in _for_target(canon, secrets, "antigravity"):
        shaped = {k: v for k, v in entry.items() if k not in ("targets", "type")}
        servers[name] = shaped
    return {"mcpServers": servers}


def _yaml_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def render_dsh_entries(canon: dict, secrets: dict, profile: str) -> list[str]:
    """4-space-indented YAML entry lines for a DSH profile's insert list."""
    lines: list[str] = []
    for name, entry in _for_target(canon, secrets, profile):
        lines.append(f"    - id: mcp-{name}")
        lines.append("      name: '@deepseek-ai/dsh-mcp-client'")
        lines.append("      config:")
        if entry["type"] == "stdio":
            lines.append("        transport: stdio")
            lines.append(f"        serverName: {name}")
            lines.append(f"        command: {_yaml_quote(entry['command'])}")
            args = ", ".join(_yaml_quote(a) for a in entry["args"])
            lines.append(f"        args: [ {args} ]")
            env = entry.get("env") or {}
            if env:
                lines.append("        env:")
                for k, v in env.items():
                    lines.append(f"          {k}: {_yaml_quote(str(v))}")
        else:
            lines.append("        transport: streamable-http")
            lines.append(f"        serverName: {name}")
            lines.append(f"        url: {entry['url']}")
            headers = entry.get("headers") or {}
            if headers:
                lines.append("        headers:")
                for k, v in headers.items():
                    lines.append(f"          {k}: {_yaml_quote(str(v))}")
    return lines


# ---------------------------------------------------------------------------
# Appliers (read target file, compute changes, optionally write atomically)
# ---------------------------------------------------------------------------


def atomic_write(path: Path, text: str) -> None:
    """Backup current content to <path>.bak-mcp-sync, then tmp + os.replace."""
    backup = path.with_suffix(path.suffix + ".bak-mcp-sync")
    if path.exists():
        backup.write_bytes(path.read_bytes())
    tmp = path.with_name(path.name + ".tmp-mcp-sync")
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _diff_summary(target: str, changes: list[str]) -> str:
    return "\n".join(f"{target}: {c}" for c in changes)


# ---------------------------------------------------------------------------
# DSH (cordis.patch.yml) — marker-block managed region
# ---------------------------------------------------------------------------

DSH_BEGIN = (
    "# >>> mcp-sync:managed:begin (generated by scripts/sync_mcp.py; "
    "hand edits will be overwritten)"
)
DSH_END = "# <<< mcp-sync:managed:end"
_ITEM_RE = re.compile(r"^    - id: mcp-([a-z0-9-]+)\s*$")
_ITEM_BODY_RE = re.compile(r"^      ")
_ITEM_COMMENT_RE = re.compile(r"^    #")


def _read_dsh_lines(path: Path) -> tuple[str, list[str]]:
    try:
        raw = path.read_text(encoding="utf-8-sig")  # swallow BOM if any
    except FileNotFoundError:
        raise SyncError(f"target config not found: {path}")
    except OSError as exc:
        raise SyncError(f"target config unreadable: {path}: {exc}")
    return raw, raw.split("\n")


def apply_dsh(path: Path, entry_lines: list[str], managed: set[str], write: bool) -> str:
    """Own the marker-delimited region of a DSH profile's insert list.

    First run: hand-written managed entries (and their attached comment lines)
    are swept wherever they sit, and the marker block is inserted at the first
    swept position. Later runs: everything between the markers is replaced
    wholesale. Unmanaged entries and comments are byte-identical.
    """
    raw, lines = _read_dsh_lines(path)
    trailing_empty = bool(lines) and lines[-1] == ""
    if trailing_empty:
        lines = lines[:-1]

    try:
        begin_idx = lines.index(DSH_BEGIN)
        end_idx = lines.index(DSH_END)
        has_markers = begin_idx < end_idx
    except ValueError:
        has_markers = False
        begin_idx = end_idx = -1
    marker_span = set(range(begin_idx, end_idx + 1)) if has_markers else set()

    # Sweep managed entry blocks (with directly-attached comments) outside markers.
    remove: set[int] = set()
    swept = 0
    for i, line in enumerate(lines):
        m = _ITEM_RE.match(line)
        if not m or m.group(1) not in managed:
            continue
        if i in marker_span:
            continue
        start = i
        while start - 1 >= 0 and _ITEM_COMMENT_RE.match(lines[start - 1]):
            start -= 1
        end = i + 1
        while end < len(lines) and _ITEM_BODY_RE.match(lines[end]):
            end += 1
        remove.update(range(start, end))
        swept += 1

    if has_markers:
        insert_at = begin_idx
        action = "replace managed block"
    elif remove:
        insert_at = min(remove)
        action = "insert managed block"
    else:
        for i, line in enumerate(lines):
            if line.startswith("- insert:"):
                insert_at = i + 1
                break
        else:
            raise SyncError(f"no marker block, managed entry, or '- insert:' list in {path}")
        action = "insert managed block"

    block = [DSH_BEGIN] + list(entry_lines) + [DSH_END]
    out: list[str] = []
    inserted = False
    for i, line in enumerate(lines):
        if i == insert_at and not inserted:
            out.extend(block)
            inserted = True
        if i in marker_span or i in remove:
            continue
        out.append(line)
    if not inserted:
        out.extend(block)

    if swept:
        action += f", swept {swept} stray entr{'y' if swept == 1 else 'ies'}"
    changes = [] if ("\n".join(out) + "\n" == raw) else [action]
    if changes and write:
        atomic_write(path, "\n".join(out) + "\n")
    return _diff_summary(path.name, changes)


def _json_dumps(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SyncError(f"target config not found: {path}")
    except (json.JSONDecodeError, OSError) as exc:
        raise SyncError(f"target config unreadable: {path}: {exc}")


def apply_zcode(path: Path, rendered: dict, managed: set[str], write: bool) -> str:
    """Merge managed server entries into zcode config.json mcp.servers.

    Unmanaged keys are never touched; managed names missing from `rendered`
    (deselected via targets) are removed. `managed` is the full canonical
    server-name set, so the applier can tell deselected from unmanaged.
    """
    cfg = _read_json(path)
    servers = cfg.get("mcp", {}).get("servers", {})
    changes: list[str] = []
    for name, entry in rendered.items():
        if servers.get(name) != entry:
            changes.append(f"set {name}")
    for name in servers:
        if name in managed and name not in rendered:
            changes.append(f"remove {name} (deselected)")
    if changes and write:
        new_servers = {k: v for k, v in servers.items() if not (k in managed and k not in rendered)}
        new_servers.update(rendered)
        cfg.setdefault("mcp", {})["servers"] = new_servers
        atomic_write(path, _json_dumps(cfg))
    return _diff_summary("zcode", changes)


def apply_antigravity(path: Path, rendered: dict, managed: set[str], write: bool) -> str:
    """Rewrite ~/.gemini/config/mcp_config.json's mcpServers map."""
    if path.exists() and path.stat().st_size > 0:
        cfg = _read_json(path)
        if not isinstance(cfg, dict):
            raise SyncError(f"antigravity config must be a JSON object: {path}")
    else:
        cfg = {}
    servers = cfg.get("mcpServers", {})
    changes: list[str] = []
    for name, entry in rendered["mcpServers"].items():
        if servers.get(name) != entry:
            changes.append(f"set {name}")
    for name in servers:
        if name in managed and name not in rendered["mcpServers"]:
            changes.append(f"remove {name} (deselected)")
    if changes and write:
        new_servers = {
            k: v for k, v in servers.items() if not (k in managed and k not in rendered["mcpServers"])
        }
        new_servers.update(rendered["mcpServers"])
        cfg["mcpServers"] = new_servers
        atomic_write(path, _json_dumps(cfg))
    return _diff_summary("antigravity", changes)
