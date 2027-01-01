# Release history

## 2027-01-01 — v0.5.0

### Added

- `--suggest` adds a description diagnosis after the report: for each missed trigger the query's
  content words the description never says (`missing_words`, plus the words it already shares),
  and for each unwanted trigger the words the description shares with the query
  (`shared_words`) — the place a boundary belongs. Words repeated across two or more misses are
  listed separately as `repeated_missing_words`.
- The diagnosis also appears as a `### Description diagnosis` section in the `--md FILE` /
  `--md -` Markdown report, and `--suggest --json` adds a `suggestions` object to the JSON report
  (`description_words`, `description_chars`, `false_negatives`, `false_positives`,
  `repeated_missing_words`).
- Words come from the same lowercase tokenizer the demo agent uses; conversational filler
  (`before`, `please`, `put together`, ...) is dropped from the missing list.
- 13 new tests (84 in total).

## 2026-12-30 — v0.4.0

### Added

- `--md FILE` writes a GitHub-flavored Markdown report: summary line, per-query table, the missed
  and unwanted triggers, and — with `--compare` — the baseline delta and the queries that changed.
  `--md -` prints the report to stdout instead of the terminal table (cannot be combined with
  `--json`). A path that cannot be written exits 2.
- `--badge FILE` writes a shields.io endpoint JSON badge (schemaVersion 1) with a pass-rate
  message such as `9/12 · 75%` and five color bands (100% brightgreen, ≥ 90% green, ≥ 75%
  yellowgreen, ≥ 50% yellow, ≥ 25% orange, below red). `--badge -` prints it after the table.
- Both file outputs are skipped with `--dry-run`, like `--save`.
- 12 new tests (71 in total).

## 2026-12-28 — v0.3.0

### Added

- `--jobs N` runs up to N queries at once against a real agent. Each query's runs stay
  sequential, the report keeps the query-file order, and the offline demo agent ignores
  the flag so its draw order never changes.
- The JSON report records `jobs`, and the table header shows `Jobs: N` when it is above 1.
- 7 new tests (59 in total), including a barrier test that proves queries really overlap.

## 2026-12-27 — v0.2.0

### Added

- Save a UTF-8 JSON report with `--save FILE` and compare runs with `--compare FILE`.
  Duplicate queries match in order. The table and JSON report show changes in trigger
  rates and pass results, including new and removed queries.
- Use `--fail-on-regression` with a baseline to exit 1 on any regression, even when
  the overall pass rate meets `--fail-under`.

### Fixed

- Invalid command quoting and empty dry-run commands now exit 2 without a traceback.

## 2026-12-23 — v0.1.0

- First public release: run labelled eval queries through Claude Code (`claude -p --output-format json`),
  detect `Skill` tool calls, and print a trigger rate and PASS/FAIL per query.
- Zero runtime dependencies, one file, Python 3.9+.
- `--cmd` + `--regex` for other agent CLIs; `{query}` is passed as one argument, never through a shell.
- Optional `split` tags with `--split train|validation` for tuning without overfitting.
- Offline `--agent demo` stand-in for previewing the report without a model call.
- `--json`, `--dry-run`, `--fail-under`, `--runs`, `--threshold`, `--timeout`, `--cwd`, `--seed`.
- Bundled example skill (`examples/weekly-report`) with 12 labelled queries and a helper script.
- 38 tests, CI on Python 3.9–3.13, documentation in English, Korean, Japanese and Simplified Chinese.
