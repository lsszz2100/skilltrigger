<div align="center">

# skilltrigger

**Does your Agent Skill actually trigger? Measure it.**

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-15803D)](LICENSE)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-555555)](skilltrigger.py)
[![Tests: 84](https://img.shields.io/badge/tests-84%20passing-15803D)](tests/test_skilltrigger.py)
[![Listed in awesome-claude-code-toolkit](https://img.shields.io/badge/awesome--claude--code--toolkit-listed-6b4fbb.svg)](https://github.com/rohitg00/awesome-claude-code-toolkit)
[![Featured on DevShelf](https://img.shields.io/badge/Featured%20on-DevShelf-blueviolet?style=flat-square&logo=googlechrome&logoColor=white)](https://devshelf.ritualdev.in/)
[![GitHub stars](https://img.shields.io/github/stars/lsszz2100/skilltrigger?style=social)](https://github.com/lsszz2100/skilltrigger/stargazers)

[English](README.md) · [한국어](docs/README.ko.md) · [日本語](docs/README.ja.md) · [简体中文](docs/README.zh.md)

</div>

A skill only helps when the agent activates it. At startup an agent loads only each skill's
`name` and `description` (progressive disclosure, level 1) — so the description carries the whole
load of triggering. If it is vague, the skill sits unused; if it is too broad, it fires on the
wrong tasks.

`skilltrigger` runs a set of labelled queries through your agent, counts how often the skill
was invoked, and reports a trigger rate and PASS/FAIL per query — the evaluation loop described
in the Agent Skills documentation, in one zero-dependency file.

## Quick start

```sh
pipx install git+https://github.com/lsszz2100/skilltrigger
cd my-skill/          # a directory with SKILL.md and eval_queries.json
skilltrigger .
```

No install, no model call — preview the report with the bundled offline stand-in:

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
 2  yes     3/3    PASS  what did I actually do this week — check my commits in ~/work…
 ...
 8  no      2/3    FAIL  Write a monthly report of Q4 revenue from this CSV.
 9  no      2/3    FAIL  Can you review this pull request and tell me whether the retr…
 ...

Passed 9/12 (75%) · false negatives 1 · false positives 2
  Should have triggered but did not:
    - Can you put together my weekly report from the repo? I need to send it to my manager befo…
  Triggered but should not have:
    - Write a monthly report of Q4 revenue from this CSV.
    - Can you review this pull request and tell me whether the retry logic is right?
Hint: a miss usually means the description is too narrow — add the user's goal and the words they would use ("even if they don't say ...").
Hint: an unwanted trigger usually means the description is too broad — state what the skill does not do and where it stops.
```

With the real Claude Code CLI (your own usage applies):

```sh
skilltrigger examples/weekly-report          # runs: claude -p "<query>" --output-format json
skilltrigger examples/weekly-report --jobs 4    # run 4 queries at a time
skilltrigger my-skill --json --fail-under 0.9   # CI-friendly report
skilltrigger my-skill --dry-run                  # show the exact commands, run nothing
skilltrigger my-skill --suggest                   # word-level diagnosis of failed queries
```

## The eval file

`eval_queries.json` in the skill directory (or `-q PATH`) is a JSON array in the format the
Agent Skills documentation uses:

```json
[
  { "query": "Can you put together my weekly report from the repo? I need it for my 1:1.", "should_trigger": true },
  { "query": "Generate a changelog for v2.4.0 from the commits since the last tag.", "should_trigger": false }
]
```

- Around 20 queries: 8–10 that **should** trigger and 8–10 that **should not**.
- The most useful negatives are **near-misses** — queries that share words with your skill but need
  something else (`changelog from commits` vs `weekly report from commits`).
- For positives, mix formal and casual phrasing, and include cases that do not name the domain
  directly ("my lead wants a summary of what I did this week").
- Optional `"split": "train"` or `"validation"` tags let you tune on one half and check the other
  (`--split train`). Keeping a validation set is how you avoid overfitting the description to
  the queries you tuned on.

## How a trigger is detected

| Agent | How to call it | Trigger check |
| --- | --- | --- |
| Claude Code | default: `claude -p {query} --output-format json` | JSON contains a `tool_use` entry named `Skill` whose input names this skill |
| Any other CLI | `--cmd 'my-agent run {query}'` | add `--regex '"skill": "my-skill"'` to match its stdout |

The query is passed as a single argument, never through a shell. `{query}` is replaced inside the
already-split argument list, so quotes and shell characters in a query stay inert. A command without
a `{query}` placeholder gets the query appended as its last argument.

## Options

| Flag | Default | Meaning |
| --- | --- | --- |
| `-q, --queries PATH` | `<skill>/eval_queries.json` | Eval query file |
| `--agent claude\|demo` | `claude` | Run the Claude Code CLI, or the offline stand-in |
| `--cmd TEMPLATE` | — | Command template for another agent (`{query}` placeholder) |
| `--regex PATTERN` | — | Detect a trigger by regex on stdout instead of the Claude JSON check |
| `--runs N` | `3` | Runs per query (models are nondeterministic; 3 is a sensible start) |
| `--jobs N` | `1` | Run up to N queries at once (optional; report order still follows the query file) |
| `--threshold X` | `0.5` | A should-trigger query passes at rate ≥ X; a should-not-trigger query passes below X |
| `--timeout SEC` | `180` | Time limit per run |
| `--cwd DIR` | current directory | Working directory for the agent command |
| `--split all\|train\|validation` | `all` | Only run queries tagged with this split |
| `--fail-under X` | `1.0` | Exit 1 when the pass fraction is below X |
| `--save FILE` | — | Save the JSON report unless running with `--dry-run` |
| `--compare FILE` | — | Compare with a saved report (up to 5 MB) |
| `--fail-on-regression` | off | With `--compare`, exit 1 if any query regresses |
| `--md FILE` | — | Write a Markdown report (`-` prints it to stdout instead of the table; skipped with `--dry-run`) |
| `--badge FILE` | — | Write a shields.io endpoint JSON badge (`-` prints it after the table) |
| `--suggest` | off | Add a description diagnosis: words missing from misses, words that pulled unwanted triggers in, and repeated words (skipped with `--dry-run`) |
| `--json` | off | Machine-readable report |
| `--dry-run` | off | Print the commands that would run |
| `--seed N` | `7` | Seed for the demo agent's deterministic draw |

**Exit codes:** `0` every query passed (or pass fraction ≥ `--fail-under`), `1` below that, `2` a
skill, query file, option or command could not be used.

**Parallel runs.** Queries are independent, and a real agent call can take a minute. `--jobs 4`
runs four queries at a time while the report stays in query-file order; the runs of one query still
go one after another. The offline demo agent ignores `--jobs` and draws in the same order either way.

## Compare two runs

Save a baseline before editing the skill. Repeat the evaluation after your edit. The offline demo below shows two identical runs.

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

## CI reports: Markdown summary and badge

Two outputs put a run where your CI already shows pages — a GitHub Actions job summary and a
README badge — without a second tool.

```sh
skilltrigger my-skill --md "$GITHUB_STEP_SUMMARY" --badge badge.json --fail-under 0.9
cat badge.json
# {"schemaVersion": 1, "label": "skilltrigger", "message": "18/20 · 90%", "color": "green"}
```

- `--md FILE` writes a Markdown report: a summary line, the per-query table, the missed and
  unwanted triggers, and — when `--compare` is passed — the baseline delta with the queries that
  changed. `--md -` prints that report to stdout in place of the terminal table (it cannot be
  combined with `--json`).
- `--badge FILE` writes a shields.io endpoint JSON (schemaVersion 1). Show it in a README with
  `https://img.shields.io/endpoint?url=<raw URL of badge.json>`. Color bands: 100% brightgreen,
  ≥ 90% green, ≥ 75% yellowgreen, ≥ 50% yellow, ≥ 25% orange, below that red.
- Both file outputs are skipped with `--dry-run`, like `--save`. A path that cannot be written
  exits 2.

## Description diagnosis: `--suggest`

A PASS/FAIL table tells you which queries failed; `--suggest` adds a word-level reading of why. It
compares each failed query with the words your `description` already uses.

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

- **Missed triggers** list the query's content words (lowercase, 3+ letters or digits, common words
  and conversational filler removed) that the description never says — here the query's `repo`
  against the description's `repository`. Words repeated across two or more misses are listed apart
  on a `Repeated across misses:` line: those are a category worth covering, not words to paste.
- **Unwanted triggers** list the words the description already shares with the query. That overlap
  is where the boundary belongs ("does not turn a CSV into a revenue report").
- A miss whose words all appear in the description prints `missing: none` — the wording is there, so
  state the goal plainly ("Use when ...") instead of adding more words.
- `--md FILE` / `--md -` gain a `### Description diagnosis` section (two small tables), and
  `--suggest --json` adds a `suggestions` object to the report: `description_words`,
  `description_chars`, `false_negatives` (each with `missing_words` and `overlap_words`),
  `false_positives` (each with `shared_words`) and `repeated_missing_words`.
- The word list comes from the same lowercase tokenizer the demo agent uses, so queries written in
  Korean, Japanese or Chinese mostly yield empty lists; the counts still render.
- The diagnosis prints after the table and any baseline comparison, before a `--badge -` line, and
  is skipped with `--dry-run`.

## The loop it fits in

1. Write 20 queries with labels.
2. Run. Read the two lists: misses (description too narrow) and unwanted triggers (too broad).
3. Revise the description — add the user's goal and their words for misses; add boundaries
   ("does not generate changelogs") for false triggers. Do not paste words from failed queries;
   describe the category.
4. Repeat on the train split, pick the best iteration by the validation split, then check a few
   fresh queries. The Agent Skills docs put about five iterations as the usual limit.

Sources for that method: the Agent Skills documentation —
[Optimizing skill descriptions](https://agentskills.io) and
[the open specification](https://github.com/agentskills/agentskills/tree/main/docs/skill-creation).

## What it is not

- **Not an output-quality evaluator.** It answers "did the skill fire?", not "was the answer good?".
- **Not a security scanner.** Review third-party skills before installing them.
- **The demo agent is a stand-in.** It hashes word overlap to imitate trigger rates so you can see
  the report format offline. It says nothing about a real model. Every report it produces is
  labelled as a preview.
- **Small samples are noisy.** Three runs per query separate 0/3 from 3/3 well and 1/3 from 2/3
  poorly. Raise `--runs` when a query sits near the threshold.
- Detection depends on how your agent reports tool calls. The Claude Code check follows the JSON
  shape shown in the official docs; for other agents use `--regex` on their output.

## Repository layout

```text
skilltrigger.py                      the tool, standard library only
examples/weekly-report/
  SKILL.md                           a spec-shaped example skill
  eval_queries.json                  12 labelled queries (7 should, 5 should not)
  scripts/commit_digest.py           the skill's bundled helper script
tests/test_skilltrigger.py           84 unit and end-to-end tests
docs/                                README and activity in ko / ja / zh
```

## Development

```sh
python3 -m unittest discover -s tests -v
python3 skilltrigger.py examples/weekly-report --agent demo --seed 7
```

CI runs the tests on Python 3.9–3.13 and checks that the example skill passes the demo run.
Built with no runtime dependencies so it installs anywhere Python does.

⭐ If this helps your skills trigger when they should, [star the repository](https://github.com/lsszz2100/skilltrigger/stargazers) — issues and ideas are welcome.

[License](LICENSE) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [Activity](docs/ACTIVITY.md)
