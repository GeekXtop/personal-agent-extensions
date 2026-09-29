---
name: skill-name
description: Use when <具体的触发条件与症状>。写"什么时候该用"，不要写"这个技能做什么"，更不要写流程——描述会被注入每个会话的目录，摘要化会让模型照着摘要走而不读正文。
---

# Skill Name

## Overview

这个技能解决什么问题？核心原则一到两句。

## When to Use

- 触发症状一
- 触发症状二
- **不要**用的情况

## Quick Reference

| 命令 | 作用 |
|---|---|
| `...` | ... |

## Pitfalls

1. 最容易踩的坑。

<!--
新建技能步骤：
1. 复制本文件到 skills/<name>/SKILL.md；目录名必须与 frontmatter 的 name 完全一致
2. name 只允许小写字母、数字、连字符（^[a-z0-9]+(?:-[a-z0-9]+)*$）
3. name 与 description 各占一行；本仓校验器只解析单行标量，不解析多行 YAML
4. description 长度 1～1024 字符
5. 在 skills.json 与 .claude-plugin/marketplace.json 各加一处，然后跑 npm test

本文件只是模板，不在 skills/ 下，不会被校验器或任何 harness 扫描。
-->
