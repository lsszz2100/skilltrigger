<div align="center">

# skilltrigger

**你的 Agent Skill 真的被触发了吗？量一量。**

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-15803D)](../LICENSE)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-555555)](../skilltrigger.py)
[![Tests: 84](https://img.shields.io/badge/tests-84%20passing-15803D)](../tests/test_skilltrigger.py)
[![Listed in awesome-claude-code-toolkit](https://img.shields.io/badge/awesome--claude--code--toolkit-listed-6b4fbb.svg)](https://github.com/rohitg00/awesome-claude-code-toolkit)
[![Featured on DevShelf](https://img.shields.io/badge/Featured%20on-DevShelf-blueviolet?style=flat-square&logo=googlechrome&logoColor=white)](https://devshelf.ritualdev.in/)
[![GitHub stars](https://img.shields.io/github/stars/lsszz2100/skilltrigger?style=social)](https://github.com/lsszz2100/skilltrigger/stargazers)

[English](../README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh.md)

</div>

技能只有被智能体加载才会生效。启动时，智能体只读取每个技能的 `name` 和 `description`（渐进式披露
第 1 层），所以触发完全压在描述上。描述含糊，技能就闲置；描述过宽，就会在错误的请求上触发。

`skilltrigger` 把一批带标签的查询发给智能体，统计技能被调用的次数，并按查询输出触发率和
PASS/FAIL。它把 Agent Skills 文档描述的那套评估循环搬进了一个零依赖文件。

## 快速开始

```sh
pipx install git+https://github.com/lsszz2100/skilltrigger
cd my-skill/          # 含 SKILL.md 和 eval_queries.json 的目录
skilltrigger .
```

不安装、不调用模型，只预览报告格式：

```sh
python3 skilltrigger.py examples/weekly-report --agent demo --seed 11
```

```text
Skill: weekly-report   Queries: 12   Runs each: 3   Threshold: 0.50
Agent: demo
Note: demo agent is a local stand-in. No model was called; treat these numbers as a format preview only.

 #  Expect  Rate   Result  Query
------------------------------------------------------------------------
 1  yes     1/3    FAIL  Can you put together my weekly report from the repo? I need t…
 ...
Passed 9/12 (75%) · false negatives 1 · false positives 2
```

用真实的 Claude Code CLI 运行（会消耗你自己的额度）：

```sh
skilltrigger examples/weekly-report              # 执行 claude -p "<查询>" --output-format json
skilltrigger examples/weekly-report --jobs 4      # 同时运行 4 条查询
skilltrigger my-skill --json --fail-under 0.9    # 适合 CI 的报告
skilltrigger my-skill --dry-run                  # 只打印将要执行的命令
skilltrigger my-skill --suggest                   # 对失败查询做逐词描述诊断
```

## 评估文件

技能目录下的 `eval_queries.json`（或用 `-q PATH` 指定）是与 Agent Skills 文档相同格式的 JSON 数组：

```json
[
  { "query": "Can you put together my weekly report from the repo? I need it for my 1:1.", "should_trigger": true },
  { "query": "Generate a changelog for v2.4.0 from the commits since the last tag.", "should_trigger": false }
]
```

- 大约 20 条：**应当触发**的 8–10 条，**不应触发**的 8–10 条。
- 最有价值的负例是**近似的干扰项**，它们和技能共享用词但要做别的事（`changelog from commits` 与
  `weekly report from commits`）。
- 正例要混用正式和口语说法，并加入不直接点出领域的请求。
- 可选的 `"split": "train"` / `"validation"` 标签可以让你在 `--split train` 上调优，再用验证集检查，
  避免对查询过拟合。

## 触发如何判定

| 智能体 | 调用方式 | 判定 |
| --- | --- | --- |
| Claude Code | 默认：`claude -p {query} --output-format json` | JSON 中存在名为 `Skill` 的 tool_use，其输入是此技能名 |
| 其他 CLI | `--cmd 'my-agent run {query}'` | 用 `--regex '"skill": "my-skill"'` 匹配其 stdout |

查询作为单个参数传递，不经过 shell。`{query}` 在已切分的参数内部替换，所以查询里的引号和 shell
符号会原样保留为字符。模板中没有 `{query}` 时，查询会追加为最后一个参数。

## 选项

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `-q, --queries PATH` | `<skill>/eval_queries.json` | 评估查询文件 |
| `--agent claude\|demo` | `claude` | Claude Code CLI 或离线替身 |
| `--cmd TEMPLATE` | — | 其他智能体的命令模板 |
| `--regex PATTERN` | — | 用 stdout 正则代替 Claude JSON 判定 |
| `--runs N` | `3` | 每条查询运行次数 |
| `--jobs N` | `1` | 同时运行最多 N 条查询（可选，报告顺序仍与查询文件一致） |
| `--threshold X` | `0.5` | 应触发者 ≥ X、不应触发者 < X 为通过 |
| `--timeout SEC` | `180` | 单次超时 |
| `--cwd DIR` | 当前目录 | 智能体命令的工作目录 |
| `--split all\|train\|validation` | `all` | 只运行带该 split 标签的查询 |
| `--fail-under X` | `1.0` | 通过率低于 X 时以代码 1 退出 |
| `--save FILE` | — | 保存 JSON 报告（`--dry-run` 时不保存） |
| `--compare FILE` | — | 与已保存的报告比较（最大 5 MB） |
| `--fail-on-regression` | 关 | 配合 `--compare` 使用，任一查询表现退步时以代码 1 退出 |
| `--md FILE` | — | 保存 Markdown 报告（`-` 则代替表格输出到 stdout，`--dry-run` 时跳过） |
| `--badge FILE` | — | 保存 shields.io endpoint JSON 徽章（`-` 则输出在表格之后） |
| `--suggest` | 关 | 增加描述诊断：漏触发查询中缺失的词、拉入误触发查询的共享词、在多条查询中重复的词（`--dry-run` 时跳过） |
| `--json` | 关 | 输出 JSON 报告 |
| `--dry-run` | 关 | 只打印要执行的命令 |
| `--seed N` | `7` | demo 智能体的确定性抽取种子 |

**退出码：** `0` 全部通过（或通过率 ≥ `--fail-under`），`1` 未达标，`2` 技能、查询文件、选项或命令
无法使用。

**并行运行。** 各条查询相互独立，而一次真实智能体调用可能需要一分钟。`--jobs 4` 会同时运行 4 条查询，
报告仍保持查询文件的顺序；同一条查询的多次运行依旧依次进行。离线 demo 智能体忽略 `--jobs`，抽取
顺序不变。

## 比较两次运行结果

修改技能前先保存基准报告，修改后再运行评估。下面的示例在相同条件下运行了两次离线演示。

```bash
skilltrigger examples/weekly-report --agent demo --save baseline.json
skilltrigger examples/weekly-report --agent demo --compare baseline.json --fail-on-regression
```

```text
Baseline: baseline.json
Baseline demo: yes
Pass rate: 100.00% → 100.00% (+0.00 pp)
New: 0 · Removed: 0
No change since baseline.
```

## CI 报告：Markdown 摘要与徽章

两个输出可以直接放进 CI 页面 —— GitHub Actions 任务摘要和 README 徽章，不需要第二个工具。

```sh
skilltrigger my-skill --md "$GITHUB_STEP_SUMMARY" --badge badge.json --fail-under 0.9
cat badge.json
# {"schemaVersion": 1, "label": "skilltrigger", "message": "18/20 · 90%", "color": "green"}
```

- `--md FILE` 写出 Markdown 报告：摘要行、逐条查询表、漏触发与误触发的查询；带 `--compare` 时还包括与基准的差值及发生变化的查询表。`--md -` 用该报告代替终端表格输出到 stdout（不能与 `--json` 同时使用）。
- `--badge FILE` 写出 shields.io endpoint JSON（schemaVersion 1）。在 README 中用 `https://img.shields.io/endpoint?url=<badge.json 的 raw URL>` 显示。颜色区间：100% brightgreen，≥ 90% green，≥ 75% yellowgreen，≥ 50% yellow，≥ 25% orange，其余 red。
- 与 `--save` 一样，两个文件输出在 `--dry-run` 时跳过；路径无法写入时以代码 2 退出。

## 描述诊断：`--suggest`

PASS/FAIL 表告诉你哪些查询失败；`--suggest` 进一步逐词说明原因。它把每条失败的查询与 `description` 已经在用的词放在一起对照。

```sh
skilltrigger examples/weekly-report --agent demo --seed 11 --suggest --fail-under 0
```

```text
Description diagnosis
  Description: 23 content words, 335 characters
  Missed triggers (1) — words the query uses that the description never says:
    - Can you put together my weekly report from the repo? I need to send it to my manager befo…
        missing: repo
  Unwanted triggers (2) — words shared with the description that pulled the query in; name that topic as out of scope:
    - Write a monthly report of Q4 revenue from this CSV.
        shared: report
    - Can you review this pull request and tell me whether the retry logic is right?
        shared: pull
```

- **漏触发的查询**列出查询中的实词（小写、至少 3 个字母或数字、去掉常见词和口语废话）里描述从未出现的词 —— 上例中查询的 `repo` 对应描述里的 `repository`。在两条以上查询中重复的词会单独列在 `Repeated across misses:` 一行：那是应当以类别写进描述的话题，而不是照抄的词。
- **误触发的查询**列出描述已经与查询共享的词。重叠处就是该写边界的地方（“不把 CSV 变成营收报告”）。
- 如果一条漏触发查询的词在描述里全都有，会显示 `missing: none` —— 词已经有了，把目标写清楚（“Use when ...”），不必再加词。
- `--md FILE` / `--md -` 会增加一个 `### Description diagnosis` 小节（两张小表）；`--suggest --json` 会在报告中加入 `suggestions` 对象：`description_words`、`description_chars`、`false_negatives`（各含 `missing_words`、`overlap_words`）、`false_positives`（各含 `shared_words`）和 `repeated_missing_words`。
- 词表使用与 demo 智能体相同的小写分词器，因此韩语、日语、中文查询大多得到空列表；字数和词数照常显示。
- 诊断输出在表格和基准比较之后、`--badge -` 行之前，`--dry-run` 时跳过。

## 它所在的循环

1. 写 20 条带标签的查询。
2. 运行，读两份清单：没触发的（描述太窄）和误触发的（太宽）。
3. 修改描述：给漏掉的补上用户目标和他们的说法；给误触发的加上边界说明。不要把失败查询的词照搬，
   而是描述那类任务。
4. 在 train 上迭代，按 validation 挑最好的一版，再用几条新查询确认。官方文档给出的经验是约五轮。

方法来源：Agent Skills 文档的 Optimizing skill descriptions 与
[开放规范](https://github.com/agentskills/agentskills/tree/main/docs/skill-creation)。

## 它不是什么

- **不是输出质量评估器。** 它只回答"技能是否触发"，不回答"答案好不好"。
- **不是安全扫描器。** 第三方技能安装前请另行检查。
- **demo 智能体只是替身。** 它对词的重叠做哈希来模拟触发率，对真实模型不构成任何结论；demo 报告
  始终标注为预览。
- **样本小会有噪声。** 每条 3 次能分开 0/3 和 3/3，分不开 1/3 和 2/3。临界查询请调大 `--runs`。
- 判定依赖于智能体如何报告工具调用。Claude Code 判定遵循官方文档的 JSON 形态，其他智能体请用
  `--regex` 适配。

⭐ 如果它帮助你让技能在该触发时触发，欢迎给仓库点个 [Star](https://github.com/lsszz2100/skilltrigger/stargazers)，也欢迎 Issue 和建议。

[许可](../LICENSE) · [变更记录](../CHANGELOG.md) · [安全](../SECURITY.md) · [活动记录](ACTIVITY.md)
