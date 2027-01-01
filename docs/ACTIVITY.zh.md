# 活动记录

[English](ACTIVITY.md) · [한국어](ACTIVITY.ko.md) · [日本語](ACTIVITY.ja.md) · [简体中文](ACTIVITY.zh.md)

- 2026-12-23: 首次公开发布（v0.1.0）。零依赖的触发评估工具、离线 demo 智能体、`weekly-report` 示例技能以及四种语言的文档。本地单元与端到端测试 38 项全部通过。示例技能的 demo 运行 12/12 通过。dry-run 在不执行的情况下打印了 12 条 Claude 命令。
- 2026-12-27: v0.2.0。用 `--save`、`--compare`、`--fail-on-regression` 与基准报告比较，并加强选项与基准校验。测试 52 项通过，CI（Python 3.9–3.13）通过。
- 2026-12-28: v0.3.0。`--jobs N` 并行运行针对真实智能体的查询，报告顺序仍与查询文件一致，报告 JSON 记录 `jobs`。测试 59 项通过（含证明并发执行的屏障测试）。
- 2026-12-30: v0.4.0。CI 输出 — `--md FILE` 写出 Markdown 报告（摘要、查询表、漏触发、与基准比较；`-` 则输出到 stdout），`--badge FILE` 写出 shields.io endpoint JSON 徽章（五档颜色）。测试 71 项通过（新增 12 项），验证 Markdown 转义、stdout 模式、写入失败和 dry-run 跳过。
- 2027-01-01: v0.5.0。描述诊断 — `--suggest` 在漏触发查询下列出描述从未出现的查询词，在误触发查询下列出描述与其共享的词，以及跨多条查询重复的词；同样内容进入 `--md` 小节和 JSON 报告的 `suggestions` 对象。测试 84 项通过（新增 13 项）。
