# -*- coding: utf-8 -*-
"""agent-extensions 统一升级入口（2026-10-25 起取代手工流程，详见 personal-agent-extensions 的 agent-extensions-upgrade 技能）。

用法（PowerShell / Git Bash；路径锚定 __file__，与当前目录无关）：
    uv run --no-project python "E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/agent-extensions-upgrade/scripts/update-sources.py"                          # 全部（含 antigravity）
    uv run --no-project python "E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/agent-extensions-upgrade/scripts/update-sources.py" openai-plugins antigravity   # 指定目标

覆盖：
  上游克隆（fetch + 落后统计 + ff-only merge，失败即停该仓库不硬来）：
    openai-plugins          → 装完后 zcode marketplace update
    binance-skills-hub      → pull 后再生成根级 marketplace.json + 幂等补齐并同步 plugin.json 版本，然后 zcode marketplace update
    claude-plugins-official → 只服务 dsh/Antigravity（无 zcode 市场刷新）
    cloudflare-skills       → 官方仓（纯技能：Antigravity 仅 skills.json 挂载且 plugins.json 排除内置 MCP，dsh 直引，zcode 走 ~/.zcode/skills/ 联接）
    shadcn-ui               → 官方稀疏克隆（仅 skills/shadcn），服务 dsh/Antigravity，zcode 走 ~/.zcode/skills/ 联接
    supabase-agent-skills   → 官方稀疏克隆（仅 skills/supabase-postgres-best-practices），服务 dsh/Antigravity，zcode 走 ~/.zcode/skills/ 联接
    superpowers             → pull 后 zcode marketplace update
    byob                    → 跨端 MCP 实体（upstream/main）；有新提交时提示按需重建并重载扩展
    deepseek-web-plugin     → 跨端 MCP 实体 + zcode 市场刷新（allow-ahead）
  自建仓库：
    obsidian-agent-skills     → allow-ahead + zcode marketplace update
    personal-agent-extensions → 未提交检查 + validator + zcode marketplace update & plugins update
  Antigravity 只读核验（antigravity）：
    校验 ~/.gemini/config/{plugins.json, skills.json, mcp_config.json} 挂载路径与本地入口，并可选连本地 LS 核对实时版本。
  GemBridge 精选技能镜像同步（gembridge）：
    若检测到 ~/.local-agent-gateway/gateway.env，调用 sync_gembridge.py --write 刷新精选镜像。
纯 stdlib，无第三方依赖。清扫类操作（reset/checkout --/clean）本脚本一律不做；ff-only 失败留给人工裁决。
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[4]  # scripts/ → 技能目录 → skills/ → personal-agent-extensions → agent-extensions
ZCODE = r"C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd"
_UNSET = object()

# name: (path, zcode_marketplace or None, extra flags)
REPOS = {
    "openai-plugins": ("openai-plugins", "openai-plugins", []),
    "binance-skills-hub": ("binance-skills-hub", "binance-skills-hub", ["regen-manifest"]),
    "claude-plugins-official": ("claude-plugins-official", None, []),
    "cloudflare-skills": ("cloudflare-skills", None, []),
    "shadcn-ui": ("shadcn-ui", None, []),
    "supabase-agent-skills": ("supabase-agent-skills", None, []),
    "superpowers": ("superpowers", "superpowers-dev", []),
    # 自研仓库在 agent-extensions 外（../），allow-ahead：本地领先 origin 属正常开发态，警告但继续刷新
    "obsidian-agent-skills": ("../obsidian-agent-skills", "obsidian-agent-skills", ["allow-ahead"]),
    "personal-agent-extensions": ("personal-agent-extensions", "personal-agent-extensions", ["self-built"]),
    "byob": ("../byob", None, ["byob-post-hint"]),
    "deepseek-web-plugin": ("../deepseek-web-plugin", "deepseek-web-plugin", ["allow-ahead"]),
}


def git(repo: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def zcode(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["cmd", "/c", ZCODE, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def sync_upstream(
    name: str,
    repo: pathlib.Path,
    allow_ahead: bool = False,
    post_update_hint: str | None = None,
) -> bool:
    """fetch + ff-only merge。返回是否成功（含 already up to date）。"""
    up = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if up.returncode != 0:
        print(f"  ✗ 无上游跟踪分支: {up.stderr.strip()[:120]}")
        return False
    remote = up.stdout.strip().split("/", 1)[0]
    if (r := git(repo, "fetch", remote)).returncode != 0:
        print(f"  ✗ fetch 失败: {r.stderr.strip()[:200]}")
        return False
    counts = git(repo, "rev-list", "--count", "--left-only", "HEAD...@{u}")
    if counts.returncode != 0:
        print(f"  ✗ 无上游跟踪分支: {counts.stderr.strip()[:120]}")
        return False
    ahead = counts.stdout.strip() or "0"
    if ahead != "0":
        if allow_ahead:
            print(f"  · 本地领先 {remote} {ahead} 个提交（开发态，正常），按本地内容刷新")
        else:
            print(f"  ✗ 本地领先上游 {ahead} 个提交（有本地改动或分叉），跳过，人工裁决")
            return False
    behind = git(repo, "rev-list", "--count", "HEAD..@{u}").stdout.strip()
    if behind == "0":
        print("  · 已是最新")
        return True
    log = git(repo, "log", "--oneline", "HEAD..@{u}").stdout.strip().splitlines()
    print(f"  · 落后 {behind} 个提交:")
    for line in log[:5]:
        print(f"      {line}")
    if len(log) > 5:
        print(f"      ... 共 {len(log)} 条")
    if (m := git(repo, "merge", "--ff-only", "@{u}")).returncode != 0:
        print(f"  ✗ ff-only 合并失败: {m.stderr.strip()[:200]}，跳过，人工裁决")
        return False
    print(f"  ✓ 已快进到 {git(repo, 'log', '-1', '--oneline').stdout.strip()}")
    if post_update_hint:
        print(f"  ⚠ {post_update_hint}")
    return True


def _file_uri_to_path(uri: str) -> pathlib.Path | None:
    if not uri.startswith("file://"):
        return None
    parsed = urllib.parse.urlparse(uri)
    raw = urllib.parse.unquote(parsed.path)
    if parsed.netloc and not re.match(r"^[A-Za-z]:", raw):
        raw = f"//{parsed.netloc}{raw}"
    elif re.match(r"^/[A-Za-z]:", raw):
        raw = raw[1:]
    return pathlib.Path(raw)


def _read_disk_plugin_version(plugin_dir: pathlib.Path) -> str | None:
    for rel in (
        pathlib.Path(".antigravity-plugin") / "plugin.json",
        pathlib.Path(".claude-plugin") / "plugin.json",
        pathlib.Path("plugin.json"),
    ):
        manifest = plugin_dir / rel
        if manifest.is_file():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except Exception:
                continue
            ver = data.get("version") if isinstance(data, dict) else None
            if isinstance(ver, str) and ver.strip():
                return ver.strip()
    return None


def check_antigravity(
    config_dir: pathlib.Path | None = None,
    ls_address: str | None = None,
    csrf_token: str | None | object = _UNSET,
) -> bool:
    """只读核验 Antigravity 的 live 挂载路径、本地 MCP 入口与可选 LS 实时状态。"""
    cfg_dir = config_dir if config_dir is not None else (pathlib.Path.home() / ".gemini" / "config")
    addr = ls_address if ls_address is not None else (os.environ.get("ANTIGRAVITY_LS_ADDRESS") or "localhost:5387")
    token = (os.environ.get("ANTIGRAVITY_CSRF_TOKEN") or None) if csrf_token is _UNSET else csrf_token
    if not cfg_dir.exists():
        print(f"  · 未检测到 Antigravity 配置目录 ({cfg_dir})，跳过")
        return True

    ok = True
    for fname in ("plugins.json", "skills.json"):
        cfg_file = cfg_dir / fname
        if not cfg_file.exists():
            continue
        try:
            data = json.loads(cfg_file.read_text(encoding="utf-8"))
            entries = data.get("entries", [])
            if not isinstance(entries, list):
                raise ValueError("entries 必须为列表")
        except Exception as exc:
            print(f"  ✗ {fname} 解析失败: {exc}")
            ok = False
            continue
        missing = []
        for entry in entries:
            raw_path = entry.get("path") if isinstance(entry, dict) else None
            if not isinstance(raw_path, str) or not raw_path or not pathlib.Path(raw_path).exists():
                missing.append(str(raw_path))
        if missing:
            print(f"  ✗ {fname}: {len(missing)} 条挂载路径不存在: {', '.join(missing)}")
            ok = False
        else:
            print(f"  ✓ {fname}: {len(entries)} 条挂载路径全部存在")

    mcp_file = cfg_dir / "mcp_config.json"
    if mcp_file.exists():
        try:
            mcp_data = json.loads(mcp_file.read_text(encoding="utf-8"))
            servers = mcp_data.get("mcpServers", {})
            if not isinstance(servers, dict):
                raise ValueError("mcpServers 必须为对象")
        except Exception as exc:
            print(f"  ✗ mcp_config.json 解析失败: {exc}")
            ok = False
        else:
            mcp_errors = []
            local_count = 0
            remote_count = 0
            for srv_name, srv in servers.items():
                if not isinstance(srv, dict):
                    continue
                if srv.get("url") or srv.get("serverUrl"):
                    remote_count += 1
                    continue
                local_count += 1
                cmd = srv.get("command")
                if isinstance(cmd, str) and ("/" in cmd or "\\" in cmd or re.match(r"^[A-Za-z]:", cmd)):
                    if not pathlib.Path(cmd).exists():
                        mcp_errors.append(f"{srv_name}.command={cmd}")
                args = srv.get("args", [])
                if isinstance(args, list):
                    for arg in args:
                        if isinstance(arg, str) and re.match(r"^[A-Za-z]:[\\/]|^/", arg):
                            if not pathlib.Path(arg).exists():
                                mcp_errors.append(f"{srv_name}.arg={arg}")
            if mcp_errors:
                print(f"  ✗ mcp_config.json: 缺失本地路径 ({', '.join(mcp_errors)})")
                ok = False
            else:
                print(f"  ✓ mcp_config.json: {local_count} 个本地 MCP 入口全部存在，{remote_count} 个远端服务")

    plugins_subdir = cfg_dir / "plugins"
    standalone = (
        sorted(d.name for d in plugins_subdir.iterdir() if d.is_dir() and not d.name.startswith("."))
        if plugins_subdir.is_dir()
        else []
    )
    if standalone:
        print(f"  · 本地独立插件目录 ({len(standalone)}): {', '.join(standalone)}")
    else:
        print("  · 本地独立插件目录为空（全部走 live 挂载）")

    if token:
        req = urllib.request.Request(
            f"http://{addr}/exa.language_server_pb.LanguageServerService/GetAllPlugins",
            data=b"{}",
            headers={"Content-Type": "application/json", "x-codeium-csrf-token": str(token)},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=3) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            print("  · Antigravity LS 未在线或不可达，跳过实时 RPC 核对（静态校验已完成）")
        else:
            live_plugins = payload.get("plugins", []) if isinstance(payload, dict) else []
            highlights = []
            drifts = []
            for lp in live_plugins:
                if not isinstance(lp, dict):
                    continue
                pname = lp.get("name", "")
                lver = lp.get("version") or ""
                if pname in {"superpowers", "obsidian-agent-skills", "agent-extensions-upgrade"}:
                    highlights.append(f"{pname}={lver or '?'}")
                pdir = _file_uri_to_path(lp.get("path", ""))
                if pdir is not None and lver:
                    dver = _read_disk_plugin_version(pdir)
                    if dver and dver != lver:
                        drifts.append(f"{pname}: LS={lver} vs 磁盘={dver}")
            summary = f"（{', '.join(highlights)}）" if highlights else ""
            print(f"  ✓ LS 实时挂载 {len(live_plugins)} 个插件{summary}")
            for drift in drifts:
                print(f"  ⚠ LS 实时版本漂移 {drift}")
    else:
        print("  · 未设置 ANTIGRAVITY_CSRF_TOKEN，跳过 LS 实时 RPC 核对")

    return ok


def regen_binance_manifest(repo: pathlib.Path) -> None:
    """再生成根级 marketplace.json（skills/*/*/ 全量）+ 幂等补每个技能目录的 .zcode-plugin/plugin.json。"""
    old = set()  # 首次运行（清单尚不存在）也保持 set 语义，否则 names - old 直接 TypeError
    mf = repo / "marketplace.json"
    if mf.exists():
        try:
            old = {p["name"] for p in json.loads(mf.read_text(encoding="utf-8")).get("plugins", [])}
        except Exception:
            pass
    plugins = []
    for md in sorted(repo.glob("skills/*/*/SKILL.md")):
        text = md.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^description:\s*\|?\s*$(.*?)^\w", text, re.M | re.S)
        lines = [l.strip(" -") for l in (m.group(1) if m else "").splitlines() if l.strip()]
        entry = {
            "name": md.parent.name,
            "source": "./" + md.parent.relative_to(repo).as_posix(),
            "description": (lines[0][:120] if lines else md.parent.name),
        }
        vm = re.search(r"^\s*version:\s*['\"]?([\w.]+)", text, re.M)  # 上游 frontmatter 的真实版本（带缩进的嵌套字段），让 GUI/update 可见
        if vm:
            entry["version"] = vm.group(1)
        plugins.append(entry)
    mf.write_text(json.dumps({"name": "binance-skills-hub", "plugins": plugins}, indent=2, ensure_ascii=False), encoding="utf-8")
    names = {p["name"] for p in plugins}
    synced = []
    for p in plugins:  # 纯合集目录缺插件级清单会 install 后报 plugin_manifest_not_found，全量幂等补齐；version 必须写——GUI 详情页读的是这份清单，缺省显示 0.0.0
        pj = repo / p["source"].lstrip("./") / ".zcode-plugin" / "plugin.json"
        pj.parent.mkdir(exist_ok=True)
        entry = {"name": p["name"]}
        if "version" in p:
            entry["version"] = p["version"]
        entry["skills"] = ["./"]
        if not pj.exists():
            pj.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
        else:
            try:
                cur = json.loads(pj.read_text(encoding="utf-8"))
            except Exception:
                cur = None
            if not isinstance(cur, dict):
                pj.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")  # 损坏清单按生成物重建
            elif "version" in entry and cur.get("version") != entry["version"]:
                prev = cur.get("version")
                cur["version"] = entry["version"]  # 上游 bump 后清单滞后会让 plugins update 误报 already up to date（按版本号比较）
                pj.write_text(json.dumps(cur, indent=2) + "\n", encoding="utf-8")
                synced.append(f"{p['name']} {prev or '?'}→{entry['version']}")
    added = names - old
    removed = old - names
    print(f"  ✓ 清单 {len(plugins)} 条（新增 {sorted(added) or '无'}，移除 {sorted(removed) or '无'}），plugin.json 已确保齐全" + (f"，版本同步 {len(synced)} 处: {', '.join(synced)}" if synced else ""))


def sync_gembridge_curated(
    env_file: pathlib.Path | None = None,
    sync_script: pathlib.Path | None = None,
    extra_args: list[str] | None = None,
) -> bool:
    """若本机存在 GemBridge gateway.env，则联动执行 sync_gembridge.py --write 刷新精选技能镜像。"""
    env_path = env_file if env_file is not None else (pathlib.Path.home() / ".local-agent-gateway" / "gateway.env")
    if not env_path.is_file():
        print(f"  · 未检测到 GemBridge 配置 ({env_path})，跳过")
        return True
    script_path = (
        sync_script
        if sync_script is not None
        else (ROOT / "personal-agent-extensions" / "scripts" / "sync_gembridge.py")
    )
    if not script_path.is_file():
        print(f"  ✗ 未找到 sync_gembridge.py ({script_path})")
        return False
    cmd = [sys.executable, str(script_path), "--write", "--env-file", str(env_path), *(extra_args or [])]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = (proc.stdout or proc.stderr).strip().splitlines()
    summary = lines[-1] if lines else f"exit {proc.returncode}"
    print(f"  {'✓' if proc.returncode == 0 else '✗'} {summary}")
    return proc.returncode == 0


def main() -> int:
    valid_targets = list(REPOS) + ["antigravity", "gembridge"]
    targets = sys.argv[1:] or valid_targets
    unknown = [t for t in targets if t not in valid_targets]
    if unknown:
        print(f"未知仓库: {unknown}；可用: {valid_targets}")
        return 2
    failed = []
    for name in targets:
        print(f"\n== {name} ==")
        if name == "antigravity":
            if not check_antigravity():
                failed.append(name)
            continue
        if name == "gembridge":
            if not sync_gembridge_curated():
                failed.append(name)
            continue
        rel, market, flags = REPOS[name]
        repo = ROOT / rel
        if "self-built" in flags:
            dirty = git(repo, "status", "--short").stdout.strip()
            if dirty:
                print(f"  ⚠ 有未提交变更（自建仓库请先 commit；本次仍刷新市场）:\n      " + "\n      ".join(dirty.splitlines()[:5]))
            v = subprocess.run(["node", str(repo / "scripts" / "validate-skills.mjs")], cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace")
            print(f"  {'✓' if v.returncode == 0 else '✗'} validator: {(v.stdout or v.stderr).strip().splitlines()[-1] if (v.stdout or v.stderr).strip() else '?'}")
            if v.returncode != 0:
                failed.append(name)
                continue
        else:
            hint = (
                "byob 有新提交；若含代码/扩展变更，请在 repo 目录运行 bun install && bun run setup 并在 chrome://extensions 重新加载扩展"
                if "byob-post-hint" in flags
                else None
            )
            if not sync_upstream(name, repo, allow_ahead="allow-ahead" in flags, post_update_hint=hint):
                failed.append(name)
                continue
            if "regen-manifest" in flags:
                regen_binance_manifest(repo)
        if market:
            r = zcode("plugins", "marketplace", "update", market)
            ok = r.returncode == 0 and "Updated marketplace" in r.stdout
            tail = (r.stdout or r.stderr).strip().splitlines()
            print(f"  {'✓' if ok else '✗'} zcode marketplace update: {tail[-1] if tail else '?'}")
            if not ok:
                failed.append(name)
                continue
            inst = json.loads(pathlib.Path(r"C:\Users\Wilbu\.zcode\cli\plugins\installed_plugins.json").read_text(encoding="utf-8"))
            for p in (inst if isinstance(inst, list) else inst.get("plugins", [])):
                if p.get("marketplace") == market:
                    u = zcode("plugins", "update", p["id"])
                    msg = (u.stdout or u.stderr).strip().splitlines()
                    print(f"      · {p['id']}: {msg[-1] if msg else '?'}")
    print(f"\n{'✗ 失败: ' + ', '.join(failed) if failed else '✓ 全部完成'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
