# Release history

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
