"""sync_mcp.py — 渲染 mcp.json 事实源到各 harness 原生 MCP 配置。

用法:
    uv run --no-project python scripts/sync_mcp.py [--write] [--repo-root PATH]

默认 --check（干跑，只报差异）。退出码: 0 无差异 / 1 有差异 / 2 错误。
目标端: zcode(config.json)、dsh-web、dsh-desktop(cordis.patch.yml)、antigravity(mcp_config.json)、gembridge(mcp_hub.json)。
占位符 ${NAME} 解析顺序: 环境变量 > ~/.agent-extensions/secrets.json。key 永不入库。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SECRETS_PATH = Path.home() / ".agent-extensions" / "secrets.json"
VALID_TARGETS = {"zcode", "dsh-web", "dsh-desktop", "antigravity", "gembridge"}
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
    if not isinstance(raw, dict):
        raise SyncError("mcp.json must be a JSON object")
    servers = raw.get("servers")
    if not isinstance(servers, dict) or not servers:
        raise SyncError("mcp.json must contain a non-empty 'servers' object")
    for name, entry in servers.items():
        if not isinstance(entry, dict):
            raise SyncError(f"server {name}: entry must be a JSON object")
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


def _zcode_shape(entry: dict) -> dict:
    return {k: v for k, v in entry.items() if k != "targets"}


def _antigravity_shape(entry: dict) -> dict:
    return {k: v for k, v in entry.items() if k not in ("targets", "type")}


def _gembridge_shape(entry: dict) -> dict:
    if entry["type"] == "http":
        return {
            "transport": "http",
            "url": entry["url"],
            "headers": dict(entry.get("headers") or {}),
            "enabled": True,
            "mode": "catalog",
        }
    return {
        "transport": "stdio",
        "command": entry["command"],
        "args": list(entry.get("args") or []),
        "env": dict(entry.get("env") or {}),
        "enabled": True,
        "mode": "catalog",
    }


def render_gembridge(canon: dict, secrets: dict) -> dict:
    """{"servers": {name: {transport, ... , enabled, mode}}} for GemBridge mcp_hub.json."""
    servers = {name: _gembridge_shape(e) for name, e in _for_target(canon, secrets, "gembridge")}
    return {"servers": servers}


def render_zcode(canon: dict, secrets: dict) -> dict:
    """{name: {type, command/args/env | url/headers}} for zcode config.json."""
    return {name: _zcode_shape(e) for name, e in _for_target(canon, secrets, "zcode")}


def render_antigravity(canon: dict, secrets: dict) -> dict:
    """{"mcpServers": {name: {command/args/env | url/headers}}} — no type key."""
    servers = {name: _antigravity_shape(e) for name, e in _for_target(canon, secrets, "antigravity")}
    return {"mcpServers": servers}


def _yaml_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _dsh_entry_lines(name: str, entry: dict) -> list[str]:
    lines = [f"    - id: mcp-{name}",
             "      name: '@deepseek-ai/dsh-mcp-client'",
             "      config:"]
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


def render_dsh_entries(canon: dict, secrets: dict, profile: str) -> list[str]:
    """4-space-indented YAML entry lines for a DSH profile's insert list."""
    lines: list[str] = []
    for name, entry in _for_target(canon, secrets, profile):
        lines.extend(_dsh_entry_lines(name, entry))
    return lines


def render_all(canon: dict, secrets: dict) -> tuple[dict[str, object], dict[str, str]]:
    """Resolve placeholders per server so the error can name each offender.

    NOTE: errors is NOT a per-server degradation signal — main() aborts the
    whole run when errors is non-empty, and `payloads` must never be consumed
    in that state (a managed-but-unrendered server would look "deselected"
    and get deleted from target configs).
    """
    resolved: dict[str, dict] = {}
    errors: dict[str, str] = {}
    for name, entry in canon["servers"].items():
        try:
            resolved[name] = resolve_placeholders(entry, secrets)
        except SyncError as exc:
            errors[name] = str(exc)
    zcode: dict = {}
    agy: dict = {}
    gb: dict = {}
    dsh: dict[str, list[str]] = {"dsh-web": [], "dsh-desktop": []}
    for name, entry in resolved.items():
        targets = entry.get("targets", [])
        if "zcode" in targets:
            zcode[name] = _zcode_shape(entry)
        if "antigravity" in targets:
            agy[name] = _antigravity_shape(entry)
        if "gembridge" in targets:
            gb[name] = _gembridge_shape(entry)
        for profile in ("dsh-web", "dsh-desktop"):
            if profile in targets:
                dsh[profile].extend(_dsh_entry_lines(name, entry))
    payloads = {
        "zcode": zcode,
        "dsh-web": dsh["dsh-web"],
        "dsh-desktop": dsh["dsh-desktop"],
        "antigravity": {"mcpServers": agy},
        "gembridge": {"servers": gb},
    }
    return payloads, errors


DEFAULT_PATHS = {
    "zcode": Path.home() / ".zcode" / "cli" / "config.json",
    "dsh-web": Path.home() / ".dsh" / "profiles" / "web" / "cordis.patch.yml",
    "dsh-desktop": Path.home() / ".dsh" / "profiles" / "desktop" / "cordis.patch.yml",
    "antigravity": Path.home() / ".gemini" / "config" / "mcp_config.json",
    "gembridge": Path.home() / ".local-agent-gateway" / "mcp_hub.json",
}


def main(argv: list[str] | None = None, *, paths: dict[str, Path] | None = None,
         secrets: dict | None = None) -> int:
    """--check (default) reports diffs and exits 1 when changes are pending;
    --write applies them. Exit 2 on errors (bad canonical source, unresolved
    placeholders, unreadable targets) — --write never writes on error.
    """
    parser = argparse.ArgumentParser(description="Sync mcp.json to harness MCP configs")
    parser.add_argument("--write", action="store_true", help="apply changes (default: dry run)")
    parser.add_argument("--repo-root", default=str(REPO), help="directory holding mcp.json")
    args = parser.parse_args(argv)
    try:
        canon = load_canonical(Path(args.repo_root))
        secrets = load_secrets() if secrets is None else secrets
    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    managed = set(canon["servers"])
    payloads, errors = render_all(canon, secrets)
    for name, msg in sorted(errors.items()):
        print(f"error: server {name}: {msg}", file=sys.stderr)
    if errors:
        if args.write:
            print("error: --write refused (unresolved placeholders); nothing written",
                  file=sys.stderr)
        return 2
    target_paths = paths if paths is not None else DEFAULT_PATHS
    apply_args = [
        (apply_zcode, target_paths["zcode"], payloads["zcode"]),
        (apply_dsh, target_paths["dsh-web"], payloads["dsh-web"]),
        (apply_dsh, target_paths["dsh-desktop"], payloads["dsh-desktop"]),
        (apply_antigravity, target_paths["antigravity"], payloads["antigravity"]),
        (apply_gembridge, target_paths["gembridge"], payloads["gembridge"]),
    ]
    try:
        # 预检：write 前先全端干跑一遍，任一端不可读/损坏则整体拒绝，不留部分落盘
        for fn, path, payload in apply_args:
            fn(path, payload, managed, write=False)
        texts = []
        for fn, path, payload in apply_args:
            texts.append(fn(path, payload, managed, write=args.write))
    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    changed = False
    for name, text in zip(("zcode", "dsh-web", "dsh-desktop", "antigravity", "gembridge"), texts):
        if text:
            print(f"{name}: {text}")
            changed = True
        else:
            print(f"{name}: up to date")
    return 1 if (changed and not args.write) else 0


# ---------------------------------------------------------------------------
# Appliers (read target file, compute changes, optionally write atomically)
# ---------------------------------------------------------------------------


def atomic_write(path: Path, text: str) -> None:
    """Backup current content to <path>.bak-mcp-sync, then tmp + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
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

    begin_count = lines.count(DSH_BEGIN)
    end_count = lines.count(DSH_END)
    if begin_count > 1 or end_count > 1 or begin_count != end_count:
        raise SyncError(
            f"corrupted marker block in {path}: begin={begin_count} end={end_count}"
        )
    if begin_count == 1:
        begin_idx = lines.index(DSH_BEGIN)
        end_idx = lines.index(DSH_END)
        if begin_idx >= end_idx:
            raise SyncError(
                f"corrupted marker block in {path}: end marker precedes begin marker"
            )
        has_markers = True
    else:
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
    if "\n".join(out) + "\n" == raw:
        raw_bytes = path.read_bytes()
        changes = (
            ["normalize CRLF/BOM"]
            if (b"\r" in raw_bytes or raw_bytes.startswith(b"\xef\xbb\xbf"))
            else []
        )
    else:
        changes = [action]
    if changes and write:
        atomic_write(path, "\n".join(out) + "\n")
    return "\n".join(changes)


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
    return "\n".join(changes)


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
    return "\n".join(changes)


_GB_HTTP_KEYS = ("transport", "url", "headers", "enabled", "mode")
_GB_STDIO_KEYS = ("transport", "command", "args", "env", "enabled", "mode")
_GB_HTTP_ONLY = ("url", "headers", "allow_private_http", "allow_private_network")
_GB_STDIO_ONLY = ("command", "args", "env", "cwd")


def apply_gembridge(path: Path, rendered: dict, managed: set[str], write: bool) -> str:
    """Merge managed servers into ~/.local-agent-gateway/mcp_hub.json.

    Preserves GemBridge runtime metadata (cached_tools, read_only, etc.) on
    managed servers and leaves unmanaged servers untouched.
    """
    if path.exists() and path.stat().st_size > 0:
        try:
            cfg = json.loads(path.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, OSError) as exc:
            raise SyncError(f"target config unreadable: {path}: {exc}")
        if not isinstance(cfg, dict):
            raise SyncError(f"gembridge config must be a JSON object: {path}")
    else:
        cfg = {}
    servers = cfg.get("servers")
    if servers is None:
        servers = {}
    elif not isinstance(servers, dict):
        raise SyncError(f"gembridge config 'servers' must be a JSON object: {path}")

    desired_servers: dict[str, dict] = rendered["servers"]
    changes: list[str] = []
    for name, desired in desired_servers.items():
        existing = servers.get(name)
        keys = _GB_HTTP_KEYS if desired["transport"] == "http" else _GB_STDIO_KEYS
        if not isinstance(existing, dict) or any(existing.get(k) != desired.get(k) for k in keys):
            changes.append(f"set {name}")
    for name in servers:
        if name in managed and name not in desired_servers:
            changes.append(f"remove {name} (deselected)")

    if changes and write:
        new_servers = {
            k: v for k, v in servers.items() if not (k in managed and k not in desired_servers)
        }
        for name, desired in desired_servers.items():
            existing = new_servers.get(name)
            merged = dict(existing) if isinstance(existing, dict) else {}
            if merged.get("transport") and merged.get("transport") != desired["transport"]:
                drop_keys = _GB_STDIO_ONLY if desired["transport"] == "http" else _GB_HTTP_ONLY
                for dk in drop_keys:
                    merged.pop(dk, None)
            merged.update(desired)
            new_servers[name] = merged
        cfg["servers"] = new_servers
        atomic_write(path, _json_dumps(cfg))
    return "\n".join(changes)


if __name__ == "__main__":
    sys.exit(main())
