#!/usr/bin/env node
// Validate the pure-marketplace shape of this repository (2026-10-26 整改).
//
// 形态：纯市场仓——根目录只有市场清单，不放任何插件级声明；
// 每个技能目录是一个独立插件（自带 .zcode-plugin/plugin.json）。
// Sources of truth: skills/<name>/SKILL.md frontmatter, skills.json,
// .claude-plugin/marketplace.json, skills/<name>/.zcode-plugin/plugin.json,
// skills/<name>/.antigravity-plugin/plugin.json. 其中 description 在除 SKILL.md
// 外的四处清单中必须逐字一致（分区 6；SKILL.md 的是触发式描述，不参与比较）；
// displayName 只在 marketplace listing 与 .antigravity-plugin 两处成对出现、必须
// 一致（分区 7）——zcode 的展示名读 listing.displayName、缺失时退化为主名，
// .zcode-plugin/plugin.json 官方清单无此字段，不写。
// version 在 .zcode-plugin 与 .antigravity-plugin 两处必须逐字全等（分区 8）。

import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const problems = []
const fail = (message) => problems.push(message)

const NAME_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
const VERSION_RE = /^\d+\.\d+\.\d+$/

// 描述一致性收集：同一技能的 description 在四处清单中各存一份，来源 key 见分区 6
const descriptions = new Map()

function recordDescription(name, source, value) {
  if (!descriptions.has(name)) descriptions.set(name, {})
  descriptions.get(name)[source] = value
}

// 展示名收集：displayName 只在 marketplace listing 与 .antigravity-plugin 两处成对出现，见分区 7
const displayNames = new Map()

function recordDisplayName(name, source, value) {
  if (!displayNames.has(name)) displayNames.set(name, {})
  displayNames.get(name)[source] = value
}

// 版本号收集：version 在 .zcode-plugin 与 .antigravity-plugin 两处必须一致，见分区 8
const versions = new Map()

function recordVersion(name, source, value) {
  if (!versions.has(name)) versions.set(name, {})
  versions.get(name)[source] = value
}

function readJson(rel) {
  const path = join(root, rel)
  if (!existsSync(path)) {
    fail(`${rel}: 缺少文件`)
    return undefined
  }
  try {
    return JSON.parse(readFileSync(path, 'utf8'))
  } catch (error) {
    fail(`${rel}: JSON 解析失败 — ${error.message}`)
    return undefined
  }
}

// Parse the single-line-scalar frontmatter this repository's template mandates.
function frontmatter(rel) {
  const lines = readFileSync(join(root, rel), 'utf8').split('\n')
  if (lines[0].replace(/\r$/, '') !== '---') {
    fail(`${rel}: 首行必须是 ---`)
    return undefined
  }
  const end = lines.findIndex((line, index) => index > 0 && line.replace(/\r$/, '') === '---')
  if (end < 0) {
    fail(`${rel}: frontmatter 没有结束的 ---`)
    return undefined
  }
  const data = {}
  for (const raw of lines.slice(1, end)) {
    const line = raw.replace(/\r$/, '')
    if (line.trim() === '') continue
    const match = /^([A-Za-z][A-Za-z0-9_-]*):\s?(.*)$/.exec(line)
    if (match === null) {
      fail(`${rel}: 不支持的前言写法（本仓只允许单行标量）— ${line}`)
      continue
    }
    data[match[1]] = match[2].replace(/^["']|["']$/g, '').trim()
  }
  return data
}

// 1. skills/<name>/SKILL.md
const skillsDir = join(root, 'skills')
const directories = existsSync(skillsDir)
  ? readdirSync(skillsDir).filter((name) => statSync(join(skillsDir, name)).isDirectory())
  : []
if (directories.length === 0) fail('skills/: 没有任何技能目录')

const skills = new Map()
for (const name of directories) {
  const rel = `skills/${name}/SKILL.md`
  if (!existsSync(join(root, rel))) {
    fail(`${rel}: 缺少 SKILL.md`)
    continue
  }
  const data = frontmatter(rel)
  if (data === undefined) continue
  if (!NAME_RE.test(name)) fail(`skills/${name}: 目录名不是 kebab-case`)
  if (!data.name) fail(`${rel}: frontmatter 缺少 name`)
  else if (data.name !== name) fail(`${rel}: name "${data.name}" 必须等于目录名 "${name}"`)
  if (!data.description) fail(`${rel}: frontmatter 缺少 description`)
  else if (data.description.length > 1024) fail(`${rel}: description 超过 1024 字符`)
  skills.set(name, data.description)
}

// 2. skills.json
const index = readJson('skills.json')
if (index !== undefined) {
  if (!Array.isArray(index.skills)) fail('skills.json: skills 必须是数组')
  else {
    const listed = new Set()
    for (const entry of index.skills) {
      if (!entry?.name || !entry?.path) {
        fail('skills.json: 每个条目都需要 name 与 path')
        continue
      }
      if (listed.has(entry.name)) fail(`skills.json: 重复条目 ${entry.name}`)
      listed.add(entry.name)
      if (!skills.has(entry.name)) fail(`skills.json: ${entry.name} 在 skills/ 下不存在`)
      if (!existsSync(join(root, entry.path))) fail(`skills.json: path 不存在 — ${entry.path}`)
      if (typeof entry.description !== 'string' || entry.description.trim() === '') {
        fail(`skills.json: ${entry.name} 缺少 description（机器可读清单的技能简介）`)
      } else {
        recordDescription(entry.name, 'skillsJson', entry.description)
      }
    }
    for (const name of skills.keys()) {
      if (!listed.has(name)) fail(`skills.json: 漏登记 ${name}`)
    }
  }
}

// 3. .claude-plugin/marketplace.json — 每技能恰好一条，source 指技能目录
const marketplace = readJson('.claude-plugin/marketplace.json')
if (marketplace !== undefined) {
  if (!marketplace.name) fail('marketplace.json: 缺少 name')
  if (!marketplace.owner?.name) fail('marketplace.json: 缺少 owner.name')
  if (!Array.isArray(marketplace.plugins) || marketplace.plugins.length === 0) {
    fail('marketplace.json: plugins 必须是非空数组')
  } else {
    const covered = new Set()
    for (const plugin of marketplace.plugins) {
      if (!plugin?.name || !plugin?.source) {
        fail('marketplace.json: 每个插件都需要 name 与 source')
        continue
      }
      if (!NAME_RE.test(plugin.name)) fail(`marketplace.json: 插件名 ${plugin.name} 不是 kebab-case`)
      const expected = `./skills/${plugin.name}`
      if (plugin.source !== expected) fail(`marketplace.json: ${plugin.name} 的 source 必须是 "${expected}"（纯市场仓：一技能一插件一目录）`)
      if (plugin.version) fail(`marketplace.json: ${plugin.name} 不应写 version（本仓走 commit SHA，见 README 版本策略）`)
      if (plugin.skills !== undefined && JSON.stringify(plugin.skills) !== '["./"]') {
        fail(`marketplace.json: ${plugin.name} 的 skills 若写必须是 ["./"]（插件根即技能目录）`)
      }
      if (!skills.has(plugin.name)) fail(`marketplace.json: 引用了不存在的技能 ${plugin.name}`)
      if (typeof plugin.description !== 'string' || plugin.description.trim() === '') {
        fail(`marketplace.json: ${plugin.name} 缺少 description（市场列表条目文案）`)
      } else {
        recordDescription(plugin.name, 'marketplace', plugin.description)
      }
      if (typeof plugin.displayName !== 'string' || plugin.displayName.trim() === '') {
        fail(`marketplace.json: ${plugin.name} 缺少 displayName（市场列表展示名，zcode 读 listing.displayName，缺失时退化为主名）`)
      } else {
        recordDisplayName(plugin.name, 'marketplace', plugin.displayName)
      }
      if (covered.has(plugin.name)) fail(`marketplace.json: 技能 ${plugin.name} 被重复收录`)
      covered.add(plugin.name)
    }
    for (const name of skills.keys()) {
      if (!covered.has(name)) fail(`marketplace.json: 技能 ${name} 没有被任何插件条目收录`)
    }
  }
}

// 4. 每技能目录的插件级清单 — zcode 与 antigravity GUI 详情与 install 解析的依据，必须带 version
for (const name of skills.keys()) {
  const relZcode = `skills/${name}/.zcode-plugin/plugin.json`
  const pluginZcode = readJson(relZcode)
  if (pluginZcode !== undefined) {
    if (pluginZcode.name !== name) fail(`${relZcode}: name "${pluginZcode.name}" 必须等于目录名 "${name}"`)
    if (typeof pluginZcode.version !== 'string' || !VERSION_RE.test(pluginZcode.version)) {
      fail(`${relZcode}: 必须写 semver version（GUI 详情页读它，缺省显示 0.0.0）`)
    } else {
      recordVersion(name, 'zcode', pluginZcode.version)
    }
    if (pluginZcode.skills !== undefined && JSON.stringify(pluginZcode.skills) !== '["./"]') {
      fail(`${relZcode}: skills 若写必须是 ["./"]`)
    }
    if (typeof pluginZcode.description !== 'string' || pluginZcode.description.trim() === '') {
      fail(`${relZcode}: 缺少 description（zcode GUI 详情页文案）`)
    } else {
      recordDescription(name, 'zcode', pluginZcode.description)
    }
  }

  const relAgy = `skills/${name}/.antigravity-plugin/plugin.json`
  const pluginAgy = readJson(relAgy)
  if (pluginAgy !== undefined) {
    if (pluginAgy.name !== name) fail(`${relAgy}: name "${pluginAgy.name}" 必须等于目录名 "${name}"`)
    if (typeof pluginAgy.version !== 'string' || !VERSION_RE.test(pluginAgy.version)) {
      fail(`${relAgy}: 必须写 semver version（Antigravity 详情页读它）`)
    } else {
      recordVersion(name, 'antigravity', pluginAgy.version)
    }
    if (typeof pluginAgy.description !== 'string' || pluginAgy.description.trim() === '') {
      fail(`${relAgy}: 缺少 description（Antigravity 详情页文案）`)
    } else {
      recordDescription(name, 'antigravity', pluginAgy.description)
    }
    if (typeof pluginAgy.displayName !== 'string' || pluginAgy.displayName.trim() === '') {
      fail(`${relAgy}: 缺少 displayName（Antigravity 详情页展示名）`)
    } else {
      recordDisplayName(name, 'antigravity', pluginAgy.displayName)
    }
  }
}

// 5. 纯市场仓红线：根目录不得有任何插件级声明（否则 GUI 渲染出幽灵条目）
if (existsSync(join(root, '.codex-plugin/plugin.json'))) fail('.codex-plugin/plugin.json: 纯市场仓禁止根插件声明（曾致 GUI 幽灵条目，2026-10-26 移除）')
const pkg = readJson('package.json')
if (pkg !== undefined && pkg.skills !== undefined) fail('package.json: 纯市场仓禁止 skills 字段（根声明）')

// 6. 描述一致性 — 同一技能的 description 在四处清单中必须逐字全等
// （SKILL.md frontmatter 的 description 是触发式描述，另一风格，不参与比较；
//   缺失/为空已在上面各分区报错，这里只比较四处齐全的技能。）
const DESC_SOURCES = [
  ['skillsJson', 'skills.json'],
  ['marketplace', '.claude-plugin/marketplace.json'],
  ['zcode', 'skills/<name>/.zcode-plugin/plugin.json'],
  ['antigravity', 'skills/<name>/.antigravity-plugin/plugin.json'],
]
for (const [name, values] of descriptions) {
  if (DESC_SOURCES.some(([key]) => values[key] === undefined)) continue
  const reference = values.skillsJson
  const divergent = DESC_SOURCES.filter(([key]) => values[key] !== reference)
  if (divergent.length === 0) continue
  const listing = DESC_SOURCES
    .map(([key, label]) => `    ${label.replaceAll('<name>', name)}: ${JSON.stringify(values[key])}`)
    .join('\n')
  fail(`描述不一致 ${name}：同一技能的 description 在四处清单中必须逐字全等 —\n${listing}`)
}

// 7. 展示名一致性 — displayName 在 marketplace listing 与 .antigravity-plugin 两处必须逐字全等
// （缺失/为空已在分区 3、4 报错，这里只比较两处齐全的技能。）
for (const [name, values] of displayNames) {
  if (values.marketplace === undefined || values.antigravity === undefined) continue
  if (values.marketplace === values.antigravity) continue
  fail(`展示名不一致 ${name}：marketplace.json 的 displayName 必须与 .antigravity-plugin/plugin.json 逐字全等 —\n    .claude-plugin/marketplace.json: ${JSON.stringify(values.marketplace)}\n    skills/${name}/.antigravity-plugin/plugin.json: ${JSON.stringify(values.antigravity)}`)
}

// 8. 版本号一致性 — .zcode-plugin 与 .antigravity-plugin 的 version 必须逐字全等
// （缺失/格式错已在分区 4 报错，这里只比较两处齐全的技能。）
for (const [name, values] of versions) {
  if (values.zcode === undefined || values.antigravity === undefined) continue
  if (values.zcode === values.antigravity) continue
  fail(`版本不一致 ${name}：.zcode-plugin 与 .antigravity-plugin 的 version 必须一致 —\n    skills/${name}/.zcode-plugin/plugin.json: ${JSON.stringify(values.zcode)}\n    skills/${name}/.antigravity-plugin/plugin.json: ${JSON.stringify(values.antigravity)}`)
}

const scope = `${skills.size} 个技能 / ${marketplace?.plugins?.length ?? 0} 个插件条目`
if (problems.length > 0) {
  console.error(`✗ 校验失败（${scope}）`)
  for (const problem of problems) console.error(`  - ${problem}`)
  process.exit(1)
}
console.log(`✓ 校验通过（${scope}）`)
