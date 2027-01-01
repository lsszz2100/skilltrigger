#!/usr/bin/env python3
"""skilltrigger — measure whether an Agent Skill actually triggers.

An Agent Skill only helps when the agent activates it. Agents decide activation
from the skill's ``name`` and ``description`` (progressive disclosure, level 1),
so the description carries the whole load.

This tool runs a set of labelled queries through your agent, counts how often
the skill was invoked, and reports a trigger rate per query with a pass/fail
result. It is a zero-dependency implementation of the evaluation loop described
in the Agent Skills documentation ("Optimizing skill descriptions" and
"Evaluating skills").

Standard library only. Python 3.9+.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

__version__ = "0.5.0"

DEFAULT_RUNS = 3
DEFAULT_THRESHOLD = 0.5
DEFAULT_TIMEOUT = 180.0

# The Claude Code invocation recommended by the Agent Skills documentation.
CLAUDE_TEMPLATE = "claude -p {query} --output-format json"

# Words too common to say anything about what a skill does.
STOPWORDS = {
    "about", "after", "again", "also", "and", "any", "are", "asked", "asks",
    "but", "can", "could", "does", "doesn", "done", "each", "even", "for",
    "from", "get", "give", "given", "has", "have", "help", "helps", "here",
    "how", "into", "its", "just", "like", "make", "more", "most", "need",
    "not", "one", "only", "other", "our", "out", "over", "own", "per",
    "please", "same", "say", "says", "should", "some", "such", "than",
    "that", "the", "their", "them", "then", "there", "these", "they",
    "this", "those", "through", "too", "under", "use", "used", "user",
    "uses", "using", "very", "want", "wants", "was", "way", "were", "what",
    "when", "where", "which", "while", "who", "will", "with", "without",
    "would", "you", "your", "skill", "skills",
}


class SkillError(Exception):
    """The skill directory or its SKILL.md could not be read."""


class QueryError(Exception):
    """The eval query file is missing or malformed."""


class RunnerError(Exception):
    """The agent command could not be started."""


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        inner = value[1:-1]
        if value[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\n", "\n")
        return inner
    return value


def parse_frontmatter(text: str) -> Dict[str, str]:
    """Read the top-level scalar fields of a SKILL.md YAML frontmatter.

    Only what this tool needs: ``name`` and ``description``. Handles plain
    values, quoted values and the folded (``>``) / literal (``|``) block
    scalars that descriptions commonly use. Unknown fields are ignored.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SkillError("SKILL.md must start with a YAML frontmatter block (---).")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise SkillError("SKILL.md frontmatter is not closed with ---.")

    fields: Dict[str, str] = {}
    i = 1
    while i < end:
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line[0] in (" ", "\t"):
            # Continuation of a field we do not need, or stray indentation.
            i += 1
            continue
        if ":" not in line:
            i += 1
            continue
        key, _, rest = line.partition(":")
        key = key.strip()
        rest = rest.strip()
        if rest in (">", "|", ">-", "|-", ">+", "|+"):
            block: List[str] = []
            i += 1
            while i < end and (lines[i].strip() == "" or lines[i][0] in (" ", "\t")):
                block.append(lines[i].strip())
                i += 1
            joiner = " " if rest.startswith(">") else "\n"
            fields[key] = joiner.join(part for part in block if part != "")
            continue
        fields[key] = _strip_quotes(rest)
        i += 1
    return fields


def load_skill(skill_dir: Path) -> Dict[str, str]:
    """Load name and description from ``<skill_dir>/SKILL.md``."""
    skill_dir = skill_dir.resolve()
    path = skill_dir / "SKILL.md"
    if not path.is_file():
        raise SkillError(f"No SKILL.md found in {skill_dir}")
    fields = parse_frontmatter(path.read_text(encoding="utf-8"))
    name = fields.get("name", "").strip()
    description = fields.get("description", "").strip()
    if not name:
        raise SkillError("SKILL.md frontmatter has no 'name' field.")
    if not description:
        raise SkillError("SKILL.md frontmatter has no 'description' field.")
    return {"name": name, "description": description, "dir": str(skill_dir)}


def load_queries(path: Path) -> List[Dict[str, Any]]:
    """Load eval queries: a JSON list of {query, should_trigger[, split]}."""
    if not path.is_file():
        raise QueryError(f"Query file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise QueryError(f"Query file is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise QueryError("Query file must be a JSON array of {query, should_trigger} objects.")
    queries: List[Dict[str, Any]] = []
    for idx, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise QueryError(f"Query #{idx} must be an object.")
        query = item.get("query")
        should = item.get("should_trigger")
        if not isinstance(query, str) or not query.strip():
            raise QueryError(f"Query #{idx} has no non-empty 'query' string.")
        if not isinstance(should, bool):
            raise QueryError(f"Query #{idx} needs a boolean 'should_trigger'.")
        entry: Dict[str, Any] = {"query": query, "should_trigger": should}
        split = item.get("split")
        if split is not None:
            if split not in ("train", "validation"):
                raise QueryError(
                    f"Query #{idx} has split={split!r}; use \"train\" or \"validation\"."
                )
            entry["split"] = split
        queries.append(entry)
    if not queries:
        raise QueryError("Query file is empty.")
    return queries


def build_command(template: str, query: str) -> List[str]:
    """Turn a command template into an argv list with the query kept in one argument.

    ``{query}`` is replaced inside the already-split argument, so spaces, quotes
    and shell characters in the query never reach a shell. If the template has
    no placeholder the query is appended as the last argument.
    """
    try:
        argv = shlex.split(template)
    except ValueError as exc:
        raise RunnerError("Invalid quoting in --cmd.") from exc
    if not argv:
        raise RunnerError("Agent command template is empty.")
    replaced = False
    out: List[str] = []
    for arg in argv:
        if "{query}" in arg:
            out.append(arg.replace("{query}", query))
            replaced = True
        else:
            out.append(arg)
    if not replaced:
        out.append(query)
    return out


def detect_claude_trigger(stdout: str, skill_name: str) -> Optional[bool]:
    """Return True/False, or None when the output is not the expected JSON.

    Matches the Claude Code ``-p --output-format json`` shape: a tool_use entry
    named ``Skill`` whose input names this skill. The whole document is walked
    so the same check works whichever list (``messages`` or a variant) holds it.
    """
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None
    wanted = skill_name.strip().lower()

    def walk(node: Any) -> bool:
        if isinstance(node, dict):
            if str(node.get("type", "")).lower() == "tool_use":
                tool = str(node.get("name", "")).lower()
                if tool in ("skill", "skills"):
                    payload = node.get("input") or node.get("arguments") or {}
                    if isinstance(payload, dict):
                        for key in ("skill", "skill_name", "name", "skillName"):
                            value = payload.get(key)
                            if isinstance(value, str) and value.strip().lower() == wanted:
                                return True
            return any(walk(v) for v in node.values())
        if isinstance(node, list):
            return any(walk(v) for v in node)
        return False

    return walk(doc)


def detect_regex(stdout: str, pattern: str) -> bool:
    try:
        return re.search(pattern, stdout) is not None
    except re.error as exc:
        raise RunnerError(f"Invalid --regex pattern: {exc}") from exc


def _tokens(text: str) -> Set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9-]{2,}", text.lower()) if w not in STOPWORDS}


def detect_demo(query: str, description: str, skill_name: str, run: int, seed: int) -> bool:
    """Offline stand-in for a real agent. No model call is made.

    A deterministic heuristic over description/query word overlap plus a
    seeded pseudo-random draw, so the report shows realistic trigger rates
    (including partial rates such as 2/3) without spending anything.
    It is for trying the tool and its report format, not for judging a skill.
    """
    overlap = len(_tokens(description) & _tokens(query))
    digest = hashlib.sha256(f"{seed}:{skill_name}:{query}:{run}".encode("utf-8")).hexdigest()
    draw = int(digest[:8], 16) % 100
    if overlap >= 3:
        return draw < 88
    if overlap == 2:
        return draw < 70
    if overlap == 1:
        return draw < 25
    return False


def _claude_like_output(skill_name: str, triggered: bool) -> str:
    """A minimal Claude Code style JSON document for the demo agent."""
    if triggered:
        content = [
            {"type": "text", "text": "I'll use the skill for this."},
            {"type": "tool_use", "id": "toolu_demo", "name": "Skill",
             "input": {"skill": skill_name}},
        ]
    else:
        content = [{"type": "text", "text": "Answering directly."}]
    return json.dumps({"type": "result", "messages": [{"role": "assistant", "content": content}]})


def run_once(argv: Sequence[str], cwd: Optional[str], timeout: float) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            list(argv),
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout:g}s"
    except FileNotFoundError as exc:
        raise RunnerError(f"Agent command not found: {argv[0]} ({exc})") from exc
    except OSError as exc:
        raise RunnerError(f"Could not run the agent command: {exc}") from exc
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def evaluate(
    skill: Dict[str, str],
    queries: List[Dict[str, Any]],
    agent: str,
    template: Optional[str],
    regex: Optional[str],
    runs: int,
    threshold: float,
    timeout: float,
    cwd: Optional[str],
    seed: int,
    jobs: int = 1,
) -> Dict[str, Any]:
    skill_name = skill["name"]
    use_claude_detect = agent == "claude" and not regex

    def run_query(entry: Dict[str, Any]) -> Tuple[Dict[str, Any], int, int]:
        triggers = 0
        notes: List[str] = []
        parse_errors = 0
        timeouts = 0
        for run in range(1, runs + 1):
            if agent == "demo":
                hit = detect_demo(entry["query"], skill["description"], skill_name, run, seed)
                triggers += 1 if hit else 0
                continue
            argv = build_command(template or CLAUDE_TEMPLATE, entry["query"])
            code, out, err = run_once(argv, cwd, timeout)
            if code == 124:
                timeouts += 1
                notes.append(err)
                continue
            if code != 0 and not out.strip():
                notes.append(f"exit {code}: {(err.strip().splitlines() or ['no output'])[0][:120]}")
                continue
            if regex:
                hit = detect_regex(out, regex)
            else:
                detected = detect_claude_trigger(out, skill_name) if use_claude_detect else None
                if detected is None:
                    parse_errors += 1
                    notes.append("output was not Claude JSON; run with --regex to match text instead")
                    hit = False
                else:
                    hit = detected
            triggers += 1 if hit else 0

        rate = triggers / runs if runs else 0.0
        if entry["should_trigger"]:
            passed = rate >= threshold
        else:
            passed = rate < threshold
        row: Dict[str, Any] = {
            "query": entry["query"],
            "should_trigger": entry["should_trigger"],
            "triggers": triggers,
            "runs": runs,
            "trigger_rate": round(rate, 4),
            "passed": passed,
        }
        if "split" in entry:
            row["split"] = entry["split"]
        if notes:
            row["notes"] = sorted(set(notes))
        return row, parse_errors, timeouts

    # Queries are independent, so a real agent can run several at once. The
    # offline demo agent costs nothing and stays sequential so its draw order is
    # identical whatever --jobs says. pool.map keeps the query-file order.
    if jobs > 1 and agent != "demo" and len(queries) > 1:
        with ThreadPoolExecutor(max_workers=min(jobs, len(queries))) as pool:
            outcomes = list(pool.map(run_query, queries))
    else:
        outcomes = [run_query(entry) for entry in queries]

    results: List[Dict[str, Any]] = []
    parse_errors = 0
    timeouts = 0
    for row, query_parse_errors, query_timeouts in outcomes:
        results.append(row)
        parse_errors += query_parse_errors
        timeouts += query_timeouts

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    false_negatives = [r["query"] for r in results if r["should_trigger"] and not r["passed"]]
    false_positives = [r["query"] for r in results if (not r["should_trigger"]) and not r["passed"]]
    report: Dict[str, Any] = {
        "tool": "skilltrigger",
        "version": __version__,
        "skill": {"name": skill_name, "dir": skill["dir"],
                  "description_chars": len(skill["description"])},
        "agent": agent,
        "runs": runs,
        "threshold": threshold,
        "jobs": jobs,
        "queries": results,
        "summary": {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": round(passed / total, 4) if total else 0.0,
            "false_negatives": len(false_negatives),
            "false_positives": len(false_positives),
            "false_negative_queries": false_negatives,
            "false_positive_queries": false_positives,
            "parse_errors": parse_errors,
            "timeouts": timeouts,
        },
    }
    return report


def _short(text: str, width: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"


def render_table(report: Dict[str, Any]) -> str:
    skill = report["skill"]
    lines: List[str] = []
    lines.append(f"Skill: {skill['name']}   Queries: {len(report['queries'])}   "
                 f"Runs each: {report['runs']}   Threshold: {report['threshold']:.2f}"
                 + (f"   Jobs: {report['jobs']}" if report.get("jobs", 1) > 1 else ""))
    lines.append(f"Agent: {report['agent']}")
    if report["agent"] == "demo":
        lines.append("Note: demo agent is a local stand-in. No model was called; "
                     "treat these numbers as a format preview only.")
    lines.append("")
    header = f"{'#':>2}  {'Expect':<6}  {'Rate':<5}  {'Result':<4}  Query"
    lines.append(header)
    lines.append("-" * max(len(header) + 30, 72))
    for i, row in enumerate(report["queries"], start=1):
        expect = "yes" if row["should_trigger"] else "no"
        rate = f"{row['triggers']}/{row['runs']}"
        result = "PASS" if row["passed"] else "FAIL"
        lines.append(f"{i:>2}  {expect:<6}  {rate:<5}  {result:<4}  {_short(row['query'], 62)}")
        for note in row.get("notes", []):
            lines.append(f"    {'':<29}  ! {_short(note, 70)}")
    s = report["summary"]
    lines.append("")
    lines.append(f"Passed {s['passed']}/{s['total']} ({s['pass_rate'] * 100:.0f}%) · "
                 f"false negatives {s['false_negatives']} · false positives {s['false_positives']}")
    if s["false_negative_queries"]:
        lines.append("  Should have triggered but did not:")
        for q in s["false_negative_queries"]:
            lines.append(f"    - {_short(q, 90)}")
    if s["false_positive_queries"]:
        lines.append("  Triggered but should not have:")
        for q in s["false_positive_queries"]:
            lines.append(f"    - {_short(q, 90)}")
    if s["false_negatives"]:
        lines.append("Hint: a miss usually means the description is too narrow — add the user's "
                     "goal and the words they would use (\"even if they don't say ...\").")
    if s["false_positives"]:
        lines.append("Hint: an unwanted trigger usually means the description is too broad — "
                     "state what the skill does not do and where it stops.")
    if s["parse_errors"]:
        lines.append("Hint: some runs printed something other than Claude JSON. For another "
                     "agent, pass --regex to match its output text.")
    return "\n".join(lines) + "\n"


MAX_BASELINE_BYTES = 5 * 1024 * 1024


def _pass_rate(report: Dict[str, Any]) -> float:
    if "summary" in report:
        summary = report["summary"]
        rate = summary.get("pass_rate") if isinstance(summary, dict) else None
        if type(rate) not in (int, float) or not 0 <= rate <= 1:
            raise RunnerError("Invalid report summary.pass_rate.")
        return rate
    rows = report["queries"]
    if not rows:
        raise RunnerError("Cannot calculate pass rate without queries.")
    return round(sum(row["passed"] for row in rows) / len(rows), 4)


def _validate_baseline(data: Any) -> None:
    if not isinstance(data, dict) or data.get("tool") != "skilltrigger":
        raise RunnerError("Expected a skilltrigger baseline report.")
    rows = data.get("queries")
    if not isinstance(rows, list) or not rows:
        raise RunnerError("Baseline needs a non-empty queries array.")
    for i, row in enumerate(rows, 1):
        if (not isinstance(row, dict) or not isinstance(row.get("query"), str)
                or type(row.get("runs")) is not int or type(row.get("triggers")) is not int
                or row["runs"] <= 0 or not 0 <= row["triggers"] <= row["runs"]
                or type(row.get("should_trigger")) is not bool
                or type(row.get("passed")) is not bool):
            raise RunnerError(f"Invalid baseline query #{i}.")
        row["query"].encode("utf-8")
    _pass_rate(data)


def _parse_integer(value: str) -> int:
    # Bound conversion cost on Python versions without an integer digit limit.
    if len(value) > 4300:
        raise ValueError("Oversized JSON integer")
    return int(value)


def _reject_constant(value: str) -> None:
    raise ValueError("Invalid JSON number")


def load_baseline(path: Path) -> Dict[str, Any]:
    try:
        if not path.is_file():
            raise RunnerError("--compare requires a regular file.")
        with path.open("rb") as stream:
            raw = stream.read(MAX_BASELINE_BYTES + 1)
        if len(raw) > MAX_BASELINE_BYTES:
            raise RunnerError("Baseline exceeds 5 MB.")
        data = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant,
                          parse_int=_parse_integer)
        _validate_baseline(data)
        return data
    except OSError as exc:
        raise RunnerError(f"Cannot read baseline: {exc.strerror}.") from exc
    except (ValueError, RecursionError) as exc:
        raise RunnerError("Invalid UTF-8 JSON baseline.") from exc


def _compare_query(old: Optional[Dict[str, Any]], new: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    def rate(row):
        return row["triggers"] / row["runs"] if row and row["runs"] else None

    before, after = rate(old), rate(new)
    flipped = bool(old and new and old["passed"] != new["passed"])
    delta = None
    if not old or not new:
        status = "new" if new else "removed"
    elif before is None or after is None:
        raise RunnerError("Cannot compare a query with zero runs.")
    else:
        delta = round(after - before, 4)
        if flipped:
            status = "improved" if new["passed"] else "regressed"
        elif before == after:
            status = "same"
        else:
            better = (after > before) == new["should_trigger"]
            status = "improved" if better else "regressed"
    return {"query": (new or old)["query"], "baseline_rate": before, "current_rate": after,
            "delta": delta, "status": status, "flipped": flipped,
            "baseline_count": f"{old['triggers']}/{old['runs']}" if old else None,
            "current_count": f"{new['triggers']}/{new['runs']}" if new else None}


def compare_reports(current: Dict[str, Any], baseline: Dict[str, Any]) -> Dict[str, Any]:
    remaining = dict(enumerate(baseline["queries"]))
    indices = defaultdict(deque)
    for index, row in remaining.items():
        indices[row["query"]].append(index)
    changes = []
    for row in current["queries"]:
        queue = indices[row["query"]]
        old = remaining.pop(queue.popleft()) if queue else None
        changes.append(_compare_query(old, row))
    changes.extend(_compare_query(row, None) for row in remaining.values())

    before, after = _pass_rate(baseline), _pass_rate(current)
    counts = Counter(row["status"] for row in changes)
    flips = Counter(row["status"] for row in changes if row["flipped"])
    return {
        "baseline_demo": baseline.get("agent") == "demo",
        "baseline_pass_rate": before, "current_pass_rate": after,
        "pass_rate_delta": round(after - before, 4),
        "improved": counts["improved"], "regressed": counts["regressed"],
        "fixed": flips["improved"], "broken": flips["regressed"],
        "new": counts["new"], "removed": counts["removed"],
        "regressed_queries": [r["query"] for r in changes if r["status"] == "regressed"],
        "queries": changes,
    }


def render_comparison(comparison: Dict[str, Any]) -> str:
    c = comparison
    lines = [f"\nBaseline: {_short(c.get('baseline_file', 'previous report'), 90)}",
             f"Baseline demo: {'yes' if c['baseline_demo'] else 'no'}",
             f"Pass rate: {c['baseline_pass_rate']:.2%} → {c['current_pass_rate']:.2%} "
             f"({c['pass_rate_delta'] * 100:+.2f} pp)",
             f"New: {c['new']} · Removed: {c['removed']}"]
    for status, flip in (("improved", "FAIL→PASS"), ("regressed", "PASS→FAIL")):
        if c[status]:
            lines.append(f"{status.title()} ({c[status]}):")
            for row in c["queries"]:
                if row["status"] == status:
                    suffix = f" ({flip})" if row["flipped"] else ""
                    lines.append(f"  {_short(row['query'], 70)}: "
                                 f"{row['baseline_count']} → {row['current_count']}{suffix}")
    if not any(c[key] for key in ("improved", "regressed", "new", "removed", "pass_rate_delta")):
        lines.append("No change since baseline.")
    # Keep terminal escape sequences from untrusted filenames out of the table.
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", "", "\n".join(lines)) + "\n"


SUGGEST_REPEAT_LIMIT = 12

# Conversational filler that survives STOPWORDS. Harmless in a query, but too
# generic to suggest adding to a description, so the diagnosis skips it.
SUGGEST_FILLER = {
    "actually", "already", "before", "being", "could", "doing", "done", "earlier",
    "enough", "every", "give", "going", "know", "later", "look", "maybe", "might",
    "must", "okay", "pretty", "put", "quite", "rather", "really", "right", "said",
    "send", "since", "soon", "something", "still", "take", "tell", "thing", "things",
    "think", "today", "together", "tomorrow", "tonight", "typing", "wondering",
}


def _md_cell(text: Any) -> str:
    """One line of untrusted text that is safe inside a Markdown table cell."""
    flat = " ".join(str(text).split())
    flat = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", flat)
    return flat.replace("|", "\\|")


def render_markdown(report: Dict[str, Any]) -> str:
    """A GitHub-flavored Markdown report for CI step summaries and PR comments."""
    skill = report["skill"]
    s = report["summary"]
    lines: List[str] = []
    lines.append(f"## skilltrigger · `{_md_cell(skill['name'])}`")
    lines.append("")
    summary = (f"**{s['passed']}/{s['total']} passed ({s['pass_rate'] * 100:.0f}%)** · "
               f"false negatives {s['false_negatives']} · false positives {s['false_positives']}")
    if s["parse_errors"]:
        summary += f" · parse errors {s['parse_errors']}"
    if s["timeouts"]:
        summary += f" · timeouts {s['timeouts']}"
    lines.append(summary)
    lines.append("")
    details = (f"Agent `{_md_cell(report['agent'])}` · runs {report['runs']} · "
               f"threshold {report['threshold']:.2f}")
    if report.get("jobs", 1) > 1:
        details += f" · jobs {report['jobs']}"
    if report.get("split", "all") != "all":
        details += f" · split `{_md_cell(report['split'])}`"
    lines.append(details)
    if report["agent"] == "demo":
        lines.append("")
        lines.append("> Demo agent: no model was called; treat these numbers as a format preview only.")
    lines.append("")
    lines.append("| # | Expect | Rate | Result | Query |")
    lines.append("| ---: | :---: | :---: | :---: | --- |")
    for i, row in enumerate(report["queries"], start=1):
        expect = "yes" if row["should_trigger"] else "no"
        rate = f"{row['triggers']}/{row['runs']}"
        result = "PASS" if row["passed"] else "FAIL"
        lines.append(f"| {i} | {expect} | {rate} | {result} | {_md_cell(row['query'])} |")
    lines.append("")
    if s["false_negative_queries"]:
        lines.append("**Should have triggered but did not**")
        lines.append("")
        for query in s["false_negative_queries"]:
            lines.append(f"- {_md_cell(query)}")
        lines.append("")
    if s["false_positive_queries"]:
        lines.append("**Triggered but should not have**")
        lines.append("")
        for query in s["false_positive_queries"]:
            lines.append(f"- {_md_cell(query)}")
        lines.append("")
    comparison = report.get("comparison")
    if isinstance(comparison, dict):
        c = comparison
        lines.append("### Compared with baseline")
        lines.append("")
        lines.append(f"`{_md_cell(c.get('baseline_file', 'baseline'))}` · "
                     f"pass rate {c['baseline_pass_rate'] * 100:.1f}% → "
                     f"{c['current_pass_rate'] * 100:.1f}% "
                     f"({c['pass_rate_delta'] * 100:+.2f} pp) · improved {c['improved']} · "
                     f"regressed {c['regressed']} · new {c['new']} · removed {c['removed']}")
        changed = [row for row in c["queries"]
                   if row["status"] in ("improved", "regressed")]
        if changed:
            lines.append("")
            lines.append("| Change | Before | After | Query |")
            lines.append("| --- | :---: | :---: | --- |")
            for row in changed:
                label = row["status"]
                if row["flipped"]:
                    label += " (FAIL→PASS)" if row["status"] == "improved" else " (PASS→FAIL)"
                lines.append(f"| {label} | {row['baseline_count']} | {row['current_count']} | "
                             f"{_md_cell(row['query'])} |")
        lines.append("")
    suggestions = report.get("suggestions")
    if isinstance(suggestions, dict):
        lines.extend(_markdown_suggestions(suggestions))
    return "\n".join(lines).rstrip("\n") + "\n"


def _markdown_suggestions(suggestions: Dict[str, Any]) -> List[str]:
    lines: List[str] = ["### Description diagnosis", ""]
    lines.append(f"Description: {suggestions['description_words']} content words, "
                 f"{suggestions['description_chars']} characters.")
    lines.append("")
    misses = suggestions["false_negatives"]
    unwanted = suggestions["false_positives"]
    if not misses and not unwanted:
        lines.append("No missed or unwanted triggers to diagnose.")
        lines.append("")
        return lines
    if misses:
        lines.append("**Missed triggers — words the query uses that the description never says**")
        lines.append("")
        lines.append("| Query | Missing words | Already shared |")
        lines.append("| --- | --- | --- |")
        for item in misses:
            missing = ", ".join(item["missing_words"]) or "none — state the goal plainly (\"Use when ...\")"
            shared = ", ".join(item["overlap_words"]) or "—"
            lines.append(f"| {_md_cell(item['query'])} | {_md_cell(missing)} | {_md_cell(shared)} |")
        lines.append("")
    if unwanted:
        lines.append("**Unwanted triggers — words shared with the description; name that topic as out of scope**")
        lines.append("")
        lines.append("| Query | Shared words |")
        lines.append("| --- | --- |")
        for item in unwanted:
            shared = ", ".join(item["shared_words"]) or "none — add a short boundary (\"does not ...\")"
            lines.append(f"| {_md_cell(item['query'])} | {_md_cell(shared)} |")
        lines.append("")
    if misses:
        repeated = suggestions["repeated_missing_words"]
        if repeated:
            listed = ", ".join(f"{_md_cell(item['word'])} ({item['missed_queries']})" for item in repeated)
            lines.append(f"**Repeated across misses:** {listed} — cover that category in the description "
                         "rather than pasting the exact words.")
            lines.append("")
    return lines


def build_suggestions(skill: Dict[str, str], report: Dict[str, Any]) -> Dict[str, Any]:
    """Diagnose the failed queries against the words the description uses.

    A missed trigger points at what the description never says: the content
    words the query uses that the description lacks. An unwanted trigger points
    at the opposite — the words the query shares with the description, which
    is where a boundary ("does not ...") belongs. Words come from the same
    lowercase tokenizer the demo agent uses (3+ letters or digits, common
    words removed), so non-Latin queries mostly yield an empty word list.
    """
    description_words = _tokens(skill["description"])
    misses: List[Dict[str, Any]] = []
    unwanted: List[Dict[str, Any]] = []
    miss_counts: Counter = Counter()
    for row in report["queries"]:
        if row["passed"]:
            continue
        words = _tokens(row["query"])
        if row["should_trigger"]:
            missing = sorted(words - description_words - SUGGEST_FILLER)
            for word in missing:
                miss_counts[word] += 1
            misses.append({"query": row["query"], "missing_words": missing,
                           "overlap_words": sorted(words & description_words)})
        else:
            unwanted.append({"query": row["query"],
                             "shared_words": sorted(words & description_words)})
    repeated = [{"word": word, "missed_queries": count}
                for word, count in sorted(miss_counts.items(), key=lambda kv: (-kv[1], kv[0]))
                if count >= 2][:SUGGEST_REPEAT_LIMIT]
    return {
        "description_chars": len(skill["description"]),
        "description_words": len(description_words),
        "false_negatives": misses,
        "false_positives": unwanted,
        "repeated_missing_words": repeated,
    }


def render_suggestions(suggestions: Dict[str, Any]) -> str:
    """A plain-text description diagnosis for the terminal report."""
    lines: List[str] = ["", "Description diagnosis",
                        f"  Description: {suggestions['description_words']} content words, "
                        f"{suggestions['description_chars']} characters"]
    misses = suggestions["false_negatives"]
    unwanted = suggestions["false_positives"]
    if not misses and not unwanted:
        lines.append("  No missed or unwanted triggers to diagnose.")
        return "\n".join(lines) + "\n"
    if misses:
        lines.append(f"  Missed triggers ({len(misses)}) — words the query uses that the "
                     "description never says:")
        for item in misses:
            lines.append(f"    - {_short(item['query'], 90)}")
            if item["missing_words"]:
                lines.append(f"        missing: {_short(', '.join(item['missing_words']), 100)}")
            else:
                lines.append("        missing: none — every content word already appears in the "
                             "description; state this goal plainly (\"Use when ...\")")
    if unwanted:
        lines.append(f"  Unwanted triggers ({len(unwanted)}) — words shared with the description "
                     "that pulled the query in; name that topic as out of scope:")
        for item in unwanted:
            lines.append(f"    - {_short(item['query'], 90)}")
            if item["shared_words"]:
                lines.append(f"        shared: {_short(', '.join(item['shared_words']), 100)}")
            else:
                lines.append("        shared: none — add a short boundary (\"does not ...\")")
    if misses:
        repeated = suggestions["repeated_missing_words"]
        if repeated:
            listed = ", ".join(f"{item['word']} ({item['missed_queries']})" for item in repeated)
            lines.append(f"  Repeated across misses: {listed}")
            lines.append("  Cover that category in the description rather than pasting the exact words.")
    return "\n".join(lines) + "\n"


def badge_color(pass_rate: float) -> str:
    """Shields.io color for a pass fraction."""
    if pass_rate >= 1.0:
        return "brightgreen"
    if pass_rate >= 0.9:
        return "green"
    if pass_rate >= 0.75:
        return "yellowgreen"
    if pass_rate >= 0.5:
        return "yellow"
    if pass_rate >= 0.25:
        return "orange"
    return "red"


def render_badge(report: Dict[str, Any]) -> Dict[str, Any]:
    """A shields.io endpoint JSON (schemaVersion 1) for the pass rate."""
    s = report["summary"]
    return {
        "schemaVersion": 1,
        "label": "skilltrigger",
        "message": f"{s['passed']}/{s['total']} · {s['pass_rate'] * 100:.0f}%",
        "color": badge_color(s["pass_rate"]),
    }


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="skilltrigger",
        description="Measure whether an Agent Skill actually triggers, per labelled query.",
    )
    p.add_argument("skill_dir", nargs="?", default=".",
                   help="Skill directory containing SKILL.md (default: current directory).")
    p.add_argument("-q", "--queries", default=None,
                   help="Eval queries JSON (default: <skill_dir>/eval_queries.json).")
    p.add_argument("--agent", choices=("claude", "demo"), default="claude",
                   help="Agent preset: claude (run the Claude Code CLI) or demo "
                        "(offline stand-in that calls no model). Default: claude.")
    p.add_argument("--cmd", dest="template", default=None,
                   help="Command template for another agent; {query} is the prompt. "
                        "Example: --cmd 'my-agent run {query}'")
    p.add_argument("--regex", default=None,
                   help="Decide a trigger by matching this regular expression against the "
                        "agent's stdout instead of the Claude JSON check.")
    p.add_argument("--runs", type=int, default=DEFAULT_RUNS,
                   help=f"Runs per query (default: {DEFAULT_RUNS}).")
    p.add_argument("--jobs", type=int, default=1,
                   help="Run up to N queries at once (default: 1, one query at a time). "
                        "Report order still follows the query file.")
    p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                   help=f"Trigger-rate threshold (default: {DEFAULT_THRESHOLD}).")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                   help=f"Seconds per run (default: {DEFAULT_TIMEOUT:g}).")
    p.add_argument("--cwd", default=None,
                   help="Working directory for the agent command (default: current directory).")
    p.add_argument("--split", choices=("all", "train", "validation"), default="all",
                   help="Only run queries tagged with this split in the query file.")
    p.add_argument("--seed", type=int, default=7,
                   help="Seed for the demo agent's deterministic draw (default: 7).")
    p.add_argument("--fail-under", type=float, default=1.0,
                   help="Exit 1 when the pass fraction is below this (default: 1.0, all pass).")
    p.add_argument("--save", metavar="FILE", help="Save the JSON report.")
    p.add_argument("--compare", metavar="FILE", help="Compare with a previous JSON report.")
    p.add_argument("--fail-on-regression", action="store_true",
                   help="Exit 1 if any compared query regresses.")
    p.add_argument("--md", metavar="FILE",
                   help="Write a Markdown report to FILE (use - for stdout instead of the table). "
                        "Useful for a GitHub Actions step summary.")
    p.add_argument("--badge", metavar="FILE",
                   help="Write a shields.io endpoint JSON badge to FILE (use - for stdout).")
    p.add_argument("--suggest", action="store_true",
                   help="Add a description diagnosis: words missing from missed triggers, "
                        "words that pulled unwanted triggers in, and words repeated across misses.")
    p.add_argument("--json", action="store_true", help="Print the report as JSON.")
    p.add_argument("--dry-run", action="store_true",
                   help="Print the commands that would run, without running them.")
    p.add_argument("--version", action="version", version=f"skilltrigger {__version__}")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        skill = load_skill(Path(args.skill_dir))
        query_path = Path(args.queries) if args.queries else Path(args.skill_dir) / "eval_queries.json"
        queries = load_queries(query_path)
    except (SkillError, QueryError) as exc:
        print(f"skilltrigger: {exc}", file=sys.stderr)
        return 2

    if args.split != "all":
        tagged = [q for q in queries if q.get("split") == args.split]
        if not tagged:
            print(f"skilltrigger: no queries tagged split={args.split!r} in {query_path}. "
                  "Add \"split\": \"train\" or \"validation\" to the entries.", file=sys.stderr)
            return 2
        queries = tagged

    if args.runs < 1:
        print("skilltrigger: --runs must be 1 or more.", file=sys.stderr)
        return 2
    if args.jobs < 1:
        print("skilltrigger: --jobs must be 1 or more.", file=sys.stderr)
        return 2
    if not (0.0 < args.threshold <= 1.0):
        print("skilltrigger: --threshold must be above 0 and at most 1.", file=sys.stderr)
        return 2
    if not (0.0 <= args.fail_under <= 1.0):
        print("skilltrigger: --fail-under must be between 0 and 1.", file=sys.stderr)
        return 2
    if args.md == "-" and args.json:
        print("skilltrigger: --md - and --json both write to stdout; pick one.", file=sys.stderr)
        return 2

    if args.dry_run:
        if args.agent == "demo":
            print(f"[dry-run] demo agent (offline, no model call) · skill={skill['name']} · "
                  f"{len(queries)} queries × {args.runs} runs")
            return 0
        template = args.template or CLAUDE_TEMPLATE
        try:
            for q in queries:
                print(shlex.join(build_command(template, q["query"])))
        except RunnerError as exc:
            print(f"skilltrigger: {exc}", file=sys.stderr)
            return 2
        detect = f"regex: {args.regex}" if args.regex else "Claude JSON tool_use Skill check"
        print(f"[dry-run] skill={skill['name']} · {len(queries)} queries × {args.runs} runs · "
              f"detection: {detect}" + (f" · jobs: {args.jobs}" if args.jobs > 1 else ""))
        return 0

    if args.agent == "demo" and (args.template or args.regex):
        print("skilltrigger: --cmd and --regex are for a real agent; leave them off with --agent demo.",
              file=sys.stderr)
        return 2

    try:
        baseline = load_baseline(Path(args.compare)) if args.compare is not None else None
        report = evaluate(
            skill=skill,
            queries=queries,
            agent=args.agent,
            template=args.template,
            regex=args.regex,
            runs=args.runs,
            threshold=args.threshold,
            timeout=args.timeout,
            cwd=args.cwd,
            seed=args.seed,
            jobs=args.jobs,
        )
    except RunnerError as exc:
        print(f"skilltrigger: {exc}", file=sys.stderr)
        return 2

    report["split"] = args.split

    if baseline is not None:
        report["comparison"] = compare_reports(report, baseline)
        report["comparison"]["baseline_file"] = Path(args.compare).name

    if args.suggest:
        report["suggestions"] = build_suggestions(skill, report)

    if args.json or args.save is not None:
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.save is not None:
            try:
                Path(args.save).write_text(payload, encoding="utf-8")
            except OSError as exc:
                print(f"skilltrigger: cannot save report: {exc.strerror}", file=sys.stderr)
                return 2
    markdown_text = render_markdown(report)
    outputs: List[Tuple[Optional[str], str, str]] = []
    if args.md is not None and args.md != "-":
        outputs.append((args.md, markdown_text, "Markdown report"))
    if args.badge is not None and args.badge != "-":
        badge_text = json.dumps(render_badge(report), ensure_ascii=False) + "\n"
        outputs.append((args.badge, badge_text, "badge"))
    for path, content, label in outputs:
        try:
            Path(path).write_text(content, encoding="utf-8")
        except OSError as exc:
            print(f"skilltrigger: cannot write {label}: {exc.strerror}", file=sys.stderr)
            return 2

    if args.json:
        sys.stdout.write(payload)
    elif args.md == "-":
        sys.stdout.write(markdown_text)
        if args.badge == "-":
            sys.stdout.write(json.dumps(render_badge(report), ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(render_table(report))
        if baseline is not None:
            sys.stdout.write(render_comparison(report["comparison"]))
        if args.suggest:
            sys.stdout.write(render_suggestions(report["suggestions"]))
        if args.badge == "-":
            sys.stdout.write(json.dumps(render_badge(report), ensure_ascii=False) + "\n")

    if args.fail_on_regression and baseline is not None and report["comparison"]["regressed"]:
        return 1
    s = report["summary"]
    if s["total"] == 0 or s["pass_rate"] < args.fail_under:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
