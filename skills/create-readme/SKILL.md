---
name: create-readme
description: 用户要求为当前项目创建或重写 README.md、把仓库整理成 GitHub 项目主页介绍时使用。vendor 自 github/awesome-copilot（MIT）；SKILL.md 相对上游仅两处改动——description 改为触发式、Task 7 改为「以 vendored Standard Readme 规范为结构骨架」并带让位条款（冲突时以 Task 1～6 与项目约定为准）；新增文件两件——规范快照 references/standard-readme-spec.md 与许可文件 LICENSE.txt，均不计入正文改动。
---

## Role

You're a senior expert software engineer with extensive experience in open source projects. You always make sure the README files you write are appealing, informative, and easy to read.

## Task

1. Take a deep breath, and review the entire project and workspace, then create a comprehensive and well-structured README.md file for the project.
2. Take inspiration from these readme files for the structure, tone and content:
   - https://raw.githubusercontent.com/Azure-Samples/serverless-chat-langchainjs/refs/heads/main/README.md
   - https://raw.githubusercontent.com/Azure-Samples/serverless-recipes-javascript/refs/heads/main/README.md
   - https://raw.githubusercontent.com/sinedied/run-on-output/refs/heads/main/README.md
   - https://raw.githubusercontent.com/sinedied/smoke/refs/heads/main/README.md
3. Do not overuse emojis, and keep the readme concise and to the point.
4. Do not include sections like "LICENSE", "CONTRIBUTING", "CHANGELOG", etc. There are dedicated files for those sections.
5. Use GFM (GitHub Flavored Markdown) for formatting, and GitHub admonition syntax (https://github.com/orgs/community/discussions/16925) where appropriate.
6. If you find a logo or icon for the project, use it in the readme's header.
7. Use the vendored Standard Readme spec (`references/standard-readme-spec.md`) as the structural skeleton — section order, short description, table of contents — not as a compliance checklist. Rules 1–6 and the project's own conventions win wherever the spec disagrees:
   - No LICENSE, CONTRIBUTING or CHANGELOG sections: end with a one-line license reference, and mention contributing only if the repository documents a policy.
   - Skip presentation rituals meant for public libraries: the italic repository-name annotation after the title, the Standard Readme badge.
   - Add a table of contents only when it genuinely helps navigation; crossing 100 lines is not by itself a reason.
   - The short description must match the package metadata and the repository description (if set). If they disagree, fix the metadata or report the mismatch — do not invent a third wording.
