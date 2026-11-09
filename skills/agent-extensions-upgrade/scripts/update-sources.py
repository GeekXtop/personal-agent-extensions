# -*- coding: utf-8 -*-
"""agent-extensions 统一升级入口（2026-10-25 起取代手工流程，详见 personal-agent-extensions 的 agent-extensions-upgrade 技能）。

用法（Git Bash；路径锚定 __file__，与当前目录无关）：
    uv run --no-project python "E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/agent-extensions-upgrade/scripts/update-sources.py"            # 全部
    uv run --no-project python "E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/agent-extensions-upgrade/scripts/update-sources.py" openai-plugins binance-skills-hub   # 指定仓库

覆盖：
  上游克隆（fetch + 落后统计 + ff-only merge，失败即停该仓库不硬来）：
    openai-plugins          → 装完后 zcode marketplace update
    binance-skills-hub      → pull 后再生成根级 marketplace.json + 幂等补齐并同步 plugin.json 版本，然后 zcode marketplace update
    claude-plugins-official → 只服务 dsh（无市场刷新）
    superpowers             → 只服务 dsh（无市场刷新）
  自建仓库：
    personal-agent-extensions → 未提交检查 + validator + zcode marketplace update（内容更新流程见技能文档）
纯 stdlib，无第三方依赖。清扫类操作（reset/checkout --/clean）本脚本一律不做；ff-only 失败留给人工裁决。
"""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[4]  # scripts/ → 技能目录 → skills/ → personal-agent-extensions → agent-extensions
ZCODE = r"C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd"

# name: (path, zcode_marketplace or None, extra flags)
REPOS = {
    "openai-plugins": ("openai-plugins", "openai-plugins", []),
    "binance-skills-hub": ("binance-skills-hub", "binance-skills-hub", ["regen-manifest"]),
    "claude-plugins-official": ("claude-plugins-official", None, []),
    "superpowers": ("superpowers", "superpowers-dev", []),
    # 自研仓库在 agent-extensions 外（../），allow-ahead：本地领先 origin 属正常开发态，警告但继续刷新
    "obsidian-agent-skills": ("../obsidian-agent-skills", "obsidian-agent-skills", ["allow-ahead"]),
    "personal-agent-extensions": ("personal-agent-extensions", "personal-agent-extensions", ["self-built"]),
}


def git(repo: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def zcode(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["cmd", "/c", ZCODE, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def sync_upstream(name: str, repo: pathlib.Path, allow_ahead: bool = False) -> bool:
    """fetch + ff-only merge。返回是否成功（含 already up to date）。"""
    if (r := git(repo, "fetch", "origin")).returncode != 0:
        print(f"  ✗ fetch 失败: {r.stderr.strip()[:200]}")
        return False
    counts = git(repo, "rev-list", "--count", "--left-only", "HEAD...@{u}")
    if counts.returncode != 0:
        print(f"  ✗ 无上游跟踪分支: {counts.stderr.strip()[:120]}")
        return False
    ahead = counts.stdout.strip() or "0"
    if ahead != "0":
        if allow_ahead:
            print(f"  · 本地领先 origin {ahead} 个提交（开发态，正常），按本地内容刷新")
        else:
            print(f"  ✗ 本地领先上游 {ahead} 个提交（有本地改动或分叉），跳过，人工裁决")
            return False
    behind = git(repo, "rev-list", "--count", "HEAD..@{u}").stdout.strip()
    if behind == "0":
        print("  · 已是最新")
        return True
    log = git(repo, "log", "--oneline", f"HEAD..@{{u}}").stdout.strip().splitlines()
    print(f"  · 落后 {behind} 个提交:")
    for line in log[:5]:
        print(f"      {line}")
    if len(log) > 5:
        print(f"      ... 共 {len(log)} 条")
    if (m := git(repo, "merge", "--ff-only", "@{u}")).returncode != 0:
        print(f"  ✗ ff-only 合并失败: {m.stderr.strip()[:200]}，跳过，人工裁决")
        return False
    print(f"  ✓ 已快进到 {git(repo, 'log', '-1', '--oneline').stdout.strip()}")
    return True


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


def main() -> int:
    targets = sys.argv[1:] or list(REPOS)
    unknown = [t for t in targets if t not in REPOS]
    if unknown:
        print(f"未知仓库: {unknown}；可用: {list(REPOS)}")
        return 2
    failed = []
    for name in targets:
        rel, market, flags = REPOS[name]
        repo = ROOT / rel
        print(f"\n== {name} ==")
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
            if not sync_upstream(name, repo, allow_ahead="allow-ahead" in flags):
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
                if p.get("marketplace") == market and "self-built" not in flags:
                    u = zcode("plugins", "update", p["id"])
                    msg = (u.stdout or u.stderr).strip().splitlines()
                    print(f"      · {p['id']}: {msg[-1] if msg else '?'}")
    print(f"\n{'✗ 失败: ' + ', '.join(failed) if failed else '✓ 全部完成'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
