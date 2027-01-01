# Project activity

[English](ACTIVITY.md) · [한국어](ACTIVITY.ko.md) · [日本語](ACTIVITY.ja.md) · [简体中文](ACTIVITY.zh.md)

| Date (KST) | Activity | Validation |
|---|---|---|
| 2026-12-23 | Initial public release (v0.1.0). Zero-dependency trigger evaluation harness, offline demo agent, bundled `weekly-report` example skill and documentation in four languages. | 38 local unit and end-to-end tests passed. Demo run on the example skill passed 12/12 queries. Dry run printed 12 Claude commands without executing them. |
| 2026-12-27 | v0.2.0 — `--save` / `--compare` / `--fail-on-regression` compare runs with a baseline; hardened option and baseline validation. | 52 tests passed; CI green on Python 3.9–3.13. |
| 2026-12-28 | v0.3.0 — `--jobs N` runs queries in parallel against a real agent while the report keeps query-file order; report JSON records `jobs`. | 59 tests passed, including a barrier test that proves queries overlap; demo and dry-run checked. |
| 2026-12-30 | v0.4.0 — CI outputs: `--md FILE` writes a Markdown report (summary, query table, misses, baseline comparison; `-` for stdout) and `--badge FILE` writes a shields.io endpoint JSON badge with five color bands. | 71 tests passed (12 new); markdown escaping, stdout modes, unwritable paths and dry-run skips checked; demo run verified. |
| 2027-01-01 | v0.5.0 — description diagnosis: `--suggest` lists the query words the description never says on missed triggers, the words the description shares on unwanted triggers, and words repeated across misses; the same section appears in `--md` and a `suggestions` object in the JSON report. | 84 tests passed (13 new); demo run checked in text, `--md -` and `--json`; dry-run skip, stdout order with `--compare` and `--badge -`, and Markdown escaping verified. |
