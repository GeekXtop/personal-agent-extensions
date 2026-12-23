"""sync_gembridge.py — 同步本地技能根目录与上下文加载规则到 GemBridge gateway.env。

用法:
    uv run --no-project python scripts/sync_gembridge.py [--write]
        [--repo-root PATH] [--skills-json PATH] [--env-file PATH]
        [--exclude LIST] [--auto-load-context auto|on|off] [--trusted-roots LIST]

默认 --check（干跑，只报差异）。退出码: 0 无差异/写入成功 / 1 有差异 / 2 错误。
仅更新受管键（TASK_GATEWAY_AUTO_LOAD_CONTEXT、TASK_GATEWAY_SKILL_ROOTS、
可选的 TASK_GATEWAY_TRUSTED_RULE_ROOTS），绝不修改或打印 TASK_GATEWAY_TOKEN。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXCLUDES = ("cloudflare-skills", "build-web-data-visualization")
VALID_AUTO_LOAD_MODES = ("auto", "on", "off")


class SyncError(Exception):
    """Configuration or I/O error during GemBridge sync."""


def _has_direct_skill_md(skills_dir: Path) -> bool:
    """Return True if skills_dir contains at least one non-symlink child dir with SKILL.md."""
    if not skills_dir.is_dir():
        return False
    try:
        with os.scandir(skills_dir) as it:
            for entry in it:
                if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                    continue
                skill_md = Path(entry.path) / "SKILL.md"
                if skill_md.is_file() and not skill_md.is_symlink():
                    return True
    except OSError:
        return False
    return False


def _is_excluded(path: Path, excludes: tuple[str, ...]) -> bool:
    if not excludes:
        return False
    exc_low = {e.strip().lower() for e in excludes if e.strip()}
    if not exc_low:
        return False
    parts_low = {p.lower() for p in path.parts}
    return bool(parts_low & exc_low)


def discover_skill_roots(
    repo_root: Path,
    skills_json_path: Path | None,
    excludes: tuple[str, ...] = DEFAULT_EXCLUDES,
) -> list[str]:
    """Collect deduplicated skill root dirs matching GemBridge's 1-level scan rule."""
    repo_root = Path(repo_root)
    candidates: list[Path] = [
        repo_root / "skills",
        repo_root.parent / "superpowers" / "skills",
    ]
    if skills_json_path is not None and Path(skills_json_path).is_file():
        try:
            raw = json.loads(Path(skills_json_path).read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SyncError(f"skills.json unreadable: {skills_json_path}: {exc}")
        if not isinstance(raw, dict):
            raise SyncError(f"skills.json must be a JSON object: {skills_json_path}")
        entries = raw.get("entries", [])
        if not isinstance(entries, list):
            raise SyncError(f"skills.json 'entries' must be a list: {skills_json_path}")
        for ent in entries:
            if isinstance(ent, dict) and isinstance(ent.get("path"), str) and ent["path"].strip():
                candidates.append(Path(ent["path"].strip()).expanduser())

    seen: set[str] = set()
    result: list[str] = []
    for cand in candidates:
        try:
            resolved = cand.resolve(strict=False)
        except OSError:
            continue
        if _is_excluded(resolved, excludes):
            continue
        if not _has_direct_skill_md(resolved):
            continue
        norm_key = os.path.normcase(str(resolved))
        if norm_key in seen:
            continue
        seen.add(norm_key)
        result.append(str(resolved))
    return result


def _read_env_kv(lines: list[str]) -> dict[str, str]:
    kv: dict[str, str] = {}
    for line in lines:
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        kv[key.strip()] = val.strip()
    return kv


def apply_gateway_env(env_file: Path, updates: dict[str, str], write: bool) -> list[str]:
    """Update only managed keys in gateway.env, preserving token and all other lines."""
    env_file = Path(env_file)
    if not env_file.is_file():
        raise SyncError(
            f"gateway.env not found: {env_file} (run 'gembridge up' once first to initialize)"
        )
    try:
        raw = env_file.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SyncError(f"gateway.env unreadable: {env_file}: {exc}")

    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]

    out: list[str] = []
    found: set[str] = set()
    changes: list[str] = []
    key_patterns = {k: re.compile(r"^" + re.escape(k) + r"=") for k in updates}

    for line in lines:
        matched_key = None
        for k, pat in key_patterns.items():
            if pat.match(line):
                matched_key = k
                break
        if matched_key is not None:
            found.add(matched_key)
            desired_line = f"{matched_key}={updates[matched_key]}"
            if line != desired_line:
                changes.append(f"update {matched_key}")
            out.append(desired_line)
        else:
            out.append(line)

    for k, val in updates.items():
        if k not in found:
            changes.append(f"add {k}")
            out.append(f"{k}={val}")

    if changes and write:
        backup = env_file.with_suffix(env_file.suffix + ".bak-gembridge-sync")
        backup.write_bytes(env_file.read_bytes())
        tmp = env_file.with_name(env_file.name + ".tmp-gembridge-sync")
        try:
            tmp.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
            os.replace(tmp, env_file)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync local skill roots and context rules to GemBridge gateway.env")
    parser.add_argument("--write", action="store_true", help="apply changes (default: dry run)")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="path to personal-agent-extensions root")
    parser.add_argument(
        "--skills-json",
        type=Path,
        default=Path.home() / ".gemini" / "config" / "skills.json",
        help="path to Antigravity skills.json",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path.home() / ".local-agent-gateway" / "gateway.env",
        help="path to GemBridge gateway.env",
    )
    parser.add_argument(
        "--exclude",
        default=",".join(DEFAULT_EXCLUDES),
        help="comma-separated directory names to exclude",
    )
    parser.add_argument(
        "--auto-load-context",
        choices=VALID_AUTO_LOAD_MODES,
        default="auto",
        help="value for TASK_GATEWAY_AUTO_LOAD_CONTEXT",
    )
    parser.add_argument(
        "--trusted-roots",
        default=None,
        help="semicolon-separated TASK_GATEWAY_TRUSTED_RULE_ROOTS override",
    )
    args = parser.parse_args(argv)

    excludes = tuple(x.strip() for x in args.exclude.split(",") if x.strip())
    try:
        skill_roots = discover_skill_roots(args.repo_root, args.skills_json, excludes)
        if not args.env_file.is_file():
            raise SyncError(
                f"gateway.env not found: {args.env_file} (run 'gembridge up' once first to initialize)"
            )
        existing_kv = _read_env_kv(
            args.env_file.read_text(encoding="utf-8-sig").replace("\r\n", "\n").splitlines()
        )
        updates: dict[str, str] = {
            "TASK_GATEWAY_AUTO_LOAD_CONTEXT": args.auto_load_context,
            "TASK_GATEWAY_SKILL_ROOTS": ";".join(skill_roots),
        }
        if args.trusted_roots is not None:
            updates["TASK_GATEWAY_TRUSTED_RULE_ROOTS"] = args.trusted_roots
        elif not existing_kv.get("TASK_GATEWAY_TRUSTED_RULE_ROOTS"):
            ws_root = existing_kv.get("TASK_GATEWAY_WORKSPACE_ROOT", "").strip()
            if ws_root:
                updates["TASK_GATEWAY_TRUSTED_RULE_ROOTS"] = str(Path(ws_root).resolve(strict=False))

        changes = apply_gateway_env(args.env_file, updates, write=args.write)
    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if changes:
        print(f"gembridge: {', '.join(changes)} ({len(skill_roots)} skill roots)")
        return 0 if args.write else 1
    print(f"gembridge: ok ({len(skill_roots)} skill roots)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
