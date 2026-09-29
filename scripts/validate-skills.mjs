#!/usr/bin/env node
// Validate that every manifest in this repository lists the same skill inventory.
//
// Sources of truth: skills/<name>/SKILL.md frontmatter, skills.json,
// .claude-plugin/marketplace.json, .codex-plugin/plugin.json, package.json.
// Any one of them drifting from the others fails this check.

import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const problems = []
const fail = (message) => problems.push(message)

const NAME_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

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
    }
    for (const name of skills.keys()) {
      if (!listed.has(name)) fail(`skills.json: 漏登记 ${name}`)
    }
  }
}

// 3. .claude-plugin/marketplace.json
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
      if (plugin.source !== './') fail(`marketplace.json: ${plugin.name} 的 source 必须是 "./"（清单只引用本仓）`)
      if (plugin.version) fail(`marketplace.json: ${plugin.name} 不应写 version（本仓走 commit SHA，见 README 版本策略）`)
      const listed = Array.isArray(plugin.skills) ? plugin.skills : []
      if (listed.length === 0) fail(`marketplace.json: ${plugin.name} 的 skills 为空，装它的人拿不到任何技能`)
      for (const rel of listed) {
        if (typeof rel !== 'string' || !rel.startsWith('./skills/')) {
          fail(`marketplace.json: ${plugin.name} 的 skills 项必须以 ./skills/ 开头 — ${rel}`)
          continue
        }
        const name = rel.slice('./skills/'.length).replace(/\/$/, '')
        if (!skills.has(name)) fail(`marketplace.json: ${plugin.name} 引用了不存在的技能 ${name}`)
        if (covered.has(name)) fail(`marketplace.json: 技能 ${name} 被多个插件条目重复引用`)
        covered.add(name)
      }
    }
    for (const name of skills.keys()) {
      if (!covered.has(name)) fail(`marketplace.json: 技能 ${name} 没有被任何插件条目收录`)
    }
  }
}

// 4. .codex-plugin/plugin.json
const codex = readJson('.codex-plugin/plugin.json')
if (codex !== undefined) {
  if (!codex.name || !NAME_RE.test(codex.name)) fail('codex plugin.json: name 必须是非空 kebab-case')
  if (codex.skills !== './skills/') fail(`codex plugin.json: skills 必须是 "./skills/"，当前为 ${JSON.stringify(codex.skills)}`)
  const prompts = codex.interface?.defaultPrompt
  if (prompts !== undefined) {
    if (!Array.isArray(prompts) || prompts.length > 3) fail('codex plugin.json: interface.defaultPrompt 最多 3 条')
    else {
      for (const prompt of prompts) {
        if (typeof prompt !== 'string' || prompt.length > 128) fail('codex plugin.json: defaultPrompt 每条必须 ≤128 字符')
      }
    }
  }
}

// 5. package.json
const pkg = readJson('package.json')
if (pkg !== undefined && !(Array.isArray(pkg.skills) && pkg.skills.includes('./skills'))) {
  fail('package.json: skills 字段必须包含 "./skills"')
}

const scope = `${skills.size} 个技能 / ${marketplace?.plugins?.length ?? 0} 个插件条目`
if (problems.length > 0) {
  console.error(`✗ 校验失败（${scope}）`)
  for (const problem of problems) console.error(`  - ${problem}`)
  process.exit(1)
}
console.log(`✓ 校验通过（${scope}）`)
