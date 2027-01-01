"""Tests for skilltrigger. Standard library only; no model calls are made."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import skilltrigger as st  # noqa: E402

EXAMPLE = ROOT / "examples" / "weekly-report"

SKILL_MD = """---
name: {name}
description: >
  Analyse CSV and tabular data files — summary statistics, derived columns,
  charts, cleaning. Use when the user has a CSV, TSV or Excel file and wants
  to explore or transform it, even if they don't say "CSV".
---

# Body
"""

FAKE_AGENT = r'''
import json, sys
query = sys.argv[1]
skill = sys.argv[2]
trigger_words = ("trigger", "magic", "spreadsheet")
hit = any(w in query.lower() for w in trigger_words)
content = [{"type": "text", "text": "ok"}]
if hit:
    content.append({"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": skill}})
print(json.dumps({"type": "result", "messages": [{"role": "assistant", "content": content}]}))
'''


def write_skill(base: Path, name: str = "csv-analysis") -> Path:
    skill = base / name
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(SKILL_MD.format(name=name), encoding="utf-8")
    return skill


class FrontmatterTests(unittest.TestCase):
    def test_folded_description(self):
        fields = st.parse_frontmatter(SKILL_MD.format(name="csv-analysis"))
        self.assertEqual(fields["name"], "csv-analysis")
        self.assertIn("Even if".lower(), fields["description"].lower())
        self.assertIn("Analyse CSV and tabular data files", fields["description"])
        self.assertNotIn("\n", fields["description"])

    def test_quoted_and_literal(self):
        text = "---\nname: 'my-skill'\ndescription: |\n  Line one\n  Line two\nlicense: MIT\n---\nbody\n"
        fields = st.parse_frontmatter(text)
        self.assertEqual(fields["name"], "my-skill")
        self.assertEqual(fields["description"], "Line one\nLine two")
        self.assertEqual(fields["license"], "MIT")

    def test_plain_value_with_colon(self):
        text = '---\nname: a\ndescription: "Use when: the user asks"\n---\n'
        self.assertEqual(st.parse_frontmatter(text)["description"], "Use when: the user asks")

    def test_missing_frontmatter(self):
        with self.assertRaises(st.SkillError):
            st.parse_frontmatter("# just markdown\n")

    def test_unclosed_frontmatter(self):
        with self.assertRaises(st.SkillError):
            st.parse_frontmatter("---\nname: a\ndescription: b\n")


class LoadTests(unittest.TestCase):
    def test_load_skill_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = write_skill(Path(tmp))
            data = st.load_skill(skill)
            self.assertEqual(data["name"], "csv-analysis")
            self.assertTrue(data["description"])

    def test_load_skill_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(st.SkillError):
                st.load_skill(Path(tmp))

    def test_load_skill_missing_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "x"
            d.mkdir()
            (d / "SKILL.md").write_text("---\nname: x\n---\nbody\n", encoding="utf-8")
            with self.assertRaises(st.SkillError):
                st.load_skill(d)

    def test_example_skill_is_valid_spec_shape(self):
        data = st.load_skill(EXAMPLE)
        self.assertEqual(data["name"], "weekly-report")
        self.assertLessEqual(len(data["name"]), 64)
        self.assertLessEqual(len(data["description"]), 1024)
        self.assertGreater(len(data["description"]), 40)

    def test_load_queries_ok(self):
        queries = st.load_queries(EXAMPLE / "eval_queries.json")
        self.assertGreaterEqual(len(queries), 10)
        positives = [q for q in queries if q["should_trigger"]]
        negatives = [q for q in queries if not q["should_trigger"]]
        self.assertGreaterEqual(len(positives), 5)
        self.assertGreaterEqual(len(negatives), 4)

    def test_load_queries_rejects_bad_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ("{}", "[]", '[{"query": "x"}]', '[{"query": "", "should_trigger": true}]',
                        '[{"query": "x", "should_trigger": "yes"}]',
                        '[{"query": "x", "should_trigger": true, "split": "test"}]'):
                p = Path(tmp) / "q.json"
                p.write_text(bad, encoding="utf-8")
                with self.assertRaises(st.QueryError, msg=bad):
                    st.load_queries(p)

    def test_load_queries_missing_file(self):
        with self.assertRaises(st.QueryError):
            st.load_queries(Path("/nonexistent/eval_queries.json"))


class CommandTests(unittest.TestCase):
    def test_query_stays_one_argument(self):
        argv = st.build_command("agent run {query} --json", 'a "q"; rm -rf / && echo $HOME')
        self.assertEqual(argv[:2], ["agent", "run"])
        self.assertEqual(argv[-1], "--json")
        self.assertEqual(argv[2], 'a "q"; rm -rf / && echo $HOME')

    def test_missing_placeholder_appends_query(self):
        argv = st.build_command("agent ask", "hello")
        self.assertEqual(argv, ["agent", "ask", "hello"])

    def test_empty_template(self):
        with self.assertRaises(st.RunnerError):
            st.build_command("   ", "x")


class DetectionTests(unittest.TestCase):
    def _doc(self, content):
        return json.dumps({"type": "result", "messages": [{"role": "assistant", "content": content}]})

    def test_claude_hit(self):
        doc = self._doc([{"type": "tool_use", "name": "Skill", "input": {"skill": "csv-analysis"}}])
        self.assertTrue(st.detect_claude_trigger(doc, "csv-analysis"))

    def test_claude_other_skill_is_miss(self):
        doc = self._doc([{"type": "tool_use", "name": "Skill", "input": {"skill": "other"}}])
        self.assertFalse(st.detect_claude_trigger(doc, "csv-analysis"))

    def test_claude_plain_text_is_miss(self):
        doc = self._doc([{"type": "text", "text": "csv-analysis looks relevant"}])
        self.assertFalse(st.detect_claude_trigger(doc, "csv-analysis"))

    def test_claude_nested_and_case_insensitive(self):
        doc = json.dumps({"events": [{"payload": {"content": [
            {"type": "tool_use", "name": "skill", "input": {"skillName": "CSV-Analysis"}}]}}]})
        self.assertTrue(st.detect_claude_trigger(doc, "csv-analysis"))

    def test_claude_non_json_is_unknown(self):
        self.assertIsNone(st.detect_claude_trigger("plain text output", "csv-analysis"))

    def test_regex(self):
        self.assertTrue(st.detect_regex('..."skill": "csv-analysis"...', r'"skill":\s*"csv-analysis"'))
        self.assertFalse(st.detect_regex("nothing here", r"csv-analysis"))

    def test_demo_is_deterministic(self):
        a = [st.detect_demo("weekly report please", "weekly report update status", "weekly-report", r, 7)
             for r in (1, 2, 3)]
        b = [st.detect_demo("weekly report please", "weekly report update status", "weekly-report", r, 7)
             for r in (1, 2, 3)]
        self.assertEqual(a, b)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.skill = write_skill(base)
        self.agent = base / "fake_agent.py"
        self.agent.write_text(FAKE_AGENT, encoding="utf-8")
        self.queries = base / "q.json"
        rows = [
            {"query": "make a chart from my spreadsheet", "should_trigger": True, "split": "train"},
            {"query": "trigger the analysis", "should_trigger": True, "split": "validation"},
            {"query": "write a fibonacci function", "should_trigger": False, "split": "train"},
            {"query": "fix the css layout", "should_trigger": False, "split": "validation"},
        ]
        self.queries.write_text(json.dumps(rows), encoding="utf-8")
        self.cmd = f"{sys.executable} {self.agent} {{query}} csv-analysis"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *extra, queries=None):
        argv = [str(self.skill), "-q", str(queries or self.queries), "--cmd", self.cmd,
                "--runs", "3", "--json", *extra]
        proc = subprocess.run([sys.executable, str(ROOT / "skilltrigger.py"), *argv],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return proc

    def test_all_pass(self):
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        s = report["summary"]
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["passed"], 4)
        self.assertEqual(s["false_negatives"], 0)
        self.assertEqual(s["false_positives"], 0)
        first = report["queries"][0]
        self.assertEqual(first["triggers"], 3)
        self.assertEqual(first["trigger_rate"], 1.0)
        self.assertTrue(first["passed"])

    def test_mislabeled_query_fails_with_exit_1(self):
        rows = [
            {"query": "make a chart from my spreadsheet", "should_trigger": True},
            {"query": "write a fibonacci function", "should_trigger": True},  # wrong on purpose
        ]
        p = Path(self.tmp.name) / "q2.json"
        p.write_text(json.dumps(rows), encoding="utf-8")
        proc = self.run_cli(queries=p)
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"]["false_negatives"], 1)
        self.assertEqual(report["summary"]["passed"], 1)

    def test_fail_under_allows_partial_pass(self):
        rows = [{"query": "trigger it", "should_trigger": True},
                {"query": "write a fibonacci function", "should_trigger": True}]
        p = Path(self.tmp.name) / "q3.json"
        p.write_text(json.dumps(rows), encoding="utf-8")
        proc = self.run_cli("--fail-under", "0.5", queries=p)
        self.assertEqual(proc.returncode, 0)

    def test_split_filter(self):
        proc = self.run_cli("--split", "validation")
        report = json.loads(proc.stdout)
        self.assertEqual(report["split"], "validation")
        self.assertEqual(report["summary"]["total"], 2)
        self.assertTrue(all(q["split"] == "validation" for q in report["queries"]))

    def test_dry_run_makes_no_calls(self):
        proc = self.run_cli("--dry-run")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("fake_agent.py", proc.stdout)
        self.assertIn("4 queries × 3 runs", proc.stdout)

    def test_regex_detection(self):
        text_agent = Path(self.tmp.name) / "text_agent.py"
        text_agent.write_text(
            "import sys\nprint('used skill csv-analysis' if 'spreadsheet' in sys.argv[1] else 'none')\n",
            encoding="utf-8")
        cmd = f"{sys.executable} {text_agent} {{query}}"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(self.skill), "-q", str(self.queries),
             "--cmd", cmd, "--regex", "csv-analysis", "--runs", "1", "--json"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        report = json.loads(proc.stdout)
        self.assertEqual(report["queries"][0]["triggers"], 1)
        self.assertEqual(report["queries"][2]["triggers"], 0)

    def test_bad_regex_exits_2(self):
        proc = self.run_cli("--regex", "([")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Invalid --regex", proc.stderr)

    def test_missing_skill_exits_2(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), self.tmp.name, "-q", str(self.queries)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("No SKILL.md", proc.stderr)

    def test_missing_command_exits_2(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(self.skill), "-q", str(self.queries),
             "--cmd", "definitely-not-a-real-binary-xyz {query}"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not found", proc.stderr)

    def test_bad_options_exit_2(self):
        for flag in (["--runs", "0"], ["--threshold", "0"], ["--fail-under", "1.5"]):
            proc = self.run_cli(*flag)
            self.assertEqual(proc.returncode, 2, flag)

    def test_non_claude_output_counts_as_parse_error(self):
        noisy = Path(self.tmp.name) / "noisy.py"
        noisy.write_text("print('I did not use any skill')\n", encoding="utf-8")
        cmd = f"{sys.executable} {noisy}"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(self.skill), "-q", str(self.queries),
             "--cmd", cmd, "--runs", "1", "--json"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"]["parse_errors"], 4)


class DemoAndTableTests(unittest.TestCase):
    def test_demo_json_report(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE), "--agent", "demo", "--json"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertIn(proc.returncode, (0, 1))
        report = json.loads(proc.stdout)
        self.assertEqual(report["skill"]["name"], "weekly-report")
        self.assertEqual(report["summary"]["total"], 12)

    def test_table_renders_failures_and_hints(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE), "--agent", "demo",
             "--seed", "11"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL", proc.stdout)
        self.assertIn("false negatives", proc.stdout)
        self.assertIn("Hint:", proc.stdout)
        self.assertIn("demo agent is a local stand-in", proc.stdout)

    def test_table_passes_on_clean_seed(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE), "--agent", "demo",
             "--seed", "7"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Passed 12/12", proc.stdout)


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "previous.json"

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE),
                               "--agent", "demo", *args], capture_output=True, text=True)

    def row(self, query, hits, expected=True):
        return {"query": query, "triggers": hits, "runs": 3, "should_trigger": expected,
                "passed": (hits >= 2) == expected}

    def changes(self):
        old = [self.row(q, n) for q, n in zip("abcd", [0, 3, 1, 2])]
        new = [self.row(q, n) for q, n in zip("abce", [2, 0, 1, 3])]
        return st.compare_reports({"queries": new}, {"queries": old})

    def test_status_and_rates(self):
        rows = self.changes()["queries"]
        self.assertEqual([r["status"] for r in rows],
                         ["improved", "regressed", "same", "new", "removed"])
        self.assertEqual(rows[0]["delta"], 0.6667)
        self.assertEqual(rows[1]["delta"], -1)
        self.assertIsNone(rows[-1]["current_rate"])
        self.assertFalse(rows[3]["flipped"])

    def test_counts_and_fallback(self):
        c = self.changes()
        for key in ("improved", "regressed", "fixed", "broken", "new", "removed"):
            self.assertEqual(c[key], 1)
        self.assertEqual(c["regressed_queries"], ["b"])
        self.assertEqual(c["baseline_pass_rate"], 0.5)
        self.assertEqual(c["pass_rate_delta"], 0)

    def test_duplicates_fifo(self):
        old = {"queries": [self.row("x", n) for n in (3, 0, 1)]}
        new = {"queries": [self.row("x", 2)] * 2}
        rows = st.compare_reports(new, old)["queries"]
        self.assertEqual([r["status"] for r in rows], ["regressed", "improved", "removed"])

    def test_negative_expectation(self):
        c = st.compare_reports({"queries": [self.row("x", 0, False)]},
                               {"queries": [self.row("x", 1, False)]})
        self.assertEqual((c["improved"], c["fixed"]), (1, 0))

    def test_render_changes(self):
        output = st.render_comparison(self.changes())
        for part in ("Improved", "Regressed", "0/3 → 2/3 (FAIL→PASS)", "3/3 → 0/3 (PASS→FAIL)"):
            self.assertIn(part, output)

    def test_save_json(self):
        p = self.cli("--save", self.path, "--json")
        self.assertEqual(p.returncode, 0)
        report = json.loads(p.stdout)
        self.assertNotIn("comparison", report)
        self.assertEqual(self.path.read_bytes(),
                         (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())

    def test_dry_run_skips_files(self):
        p = self.cli("--dry-run", "--save", self.path, "--compare", self.path,
                     "--fail-on-regression")
        self.assertEqual(p.returncode, 0)
        self.assertFalse(self.path.exists())

    def test_save_errors(self):
        for path in (self.path / "missing", self.path.parent):
            p = self.cli("--save", path)
            self.assertEqual(p.returncode, 2)
            self.assertIn("skilltrigger:", p.stderr)
        self.assertFalse(self.path.exists())

    def test_demo_round_trip(self):
        saved = self.cli("--save", self.path)
        self.assertEqual(saved.stdout, self.cli().stdout)
        p = self.cli("--compare", self.path, "--fail-on-regression")
        self.assertEqual(p.returncode, 0)
        self.assertTrue(p.stdout.startswith(saved.stdout))
        for part in ("previous.json", "Baseline demo: yes", "No change since baseline."):
            self.assertIn(part, p.stdout)

    def test_json_comparison(self):
        self.cli("--save", self.path)
        p = self.cli("--json", "--compare", self.path, "--save", self.path)
        self.assertEqual(json.loads(p.stdout)["comparison"]["regressed"], 0)
        self.assertEqual(json.loads(self.path.read_bytes()), json.loads(p.stdout))

    def test_regression_exit(self):
        query_file = self.path.with_name("queries.json")
        row = self.row("xyz", 3)
        query_file.write_text(json.dumps([row]))
        self.path.write_text(json.dumps({"tool": "skilltrigger", "queries": [row]}))
        self.assertEqual(self.cli("-q", query_file, "--fail-on-regression",
                                  "--fail-under", "0").returncode, 0)
        self.assertEqual(self.cli("-q", query_file, "--compare", self.path).returncode, 1)
        args = ("--compare", self.path, "-q", query_file, "--fail-under", "0")
        self.assertEqual(self.cli(*args).returncode, 0)
        self.assertEqual(self.cli(*args, "--fail-on-regression").returncode, 1)

    def test_invalid_baselines(self):
        row = self.row("x", 1)
        valid = json.dumps({"tool": "skilltrigger", "queries": [row]}).encode()
        self.path.write_bytes(valid.ljust(st.MAX_BASELINE_BYTES))
        self.assertEqual(self.cli("--compare", self.path).returncode, 0)
        for raw in (b"{", b"[]", b'{"tool":"other","queries":[]}', b"\xff",
                    b'{"tool":"skilltrigger","queries":{}}', b"[" * 2000,
                    b'{"tool":"skilltrigger","queries":[]}', valid.ljust(st.MAX_BASELINE_BYTES + 1)):
            self.path.write_bytes(raw)
            self.assert_invalid()
        for field, value in (("runs", 0), ("runs", True), ("query", 0), ("passed", 1),
                             ("should_trigger", None), ("triggers", 4), ("triggers", 1.0)):
            self.path.write_text(json.dumps({"tool": "skilltrigger", "queries": [
                dict(row, **{field: value})]}))
            self.assert_invalid()

    def assert_invalid(self):
        p = self.cli("--compare", self.path)
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stderr.startswith("skilltrigger:"), p.stderr)
        self.assertNotIn("Traceback", p.stderr)

    def test_non_regular_baseline(self):
        self.path.mkdir()
        self.assert_invalid()

    def test_bad_command(self):
        for args in (("--cmd", "'"), ("--cmd", " ", "--dry-run")):
            p = subprocess.run([sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE),
                                *args], capture_output=True, text=True)
            self.assertEqual(p.returncode, 2)
            self.assertNotIn("Traceback", p.stderr)


class ParallelJobsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.skill = write_skill(base)
        self.agent = base / "fake_agent.py"
        self.agent.write_text(FAKE_AGENT, encoding="utf-8")
        self.queries = base / "q.json"
        rows = [
            {"query": "make a chart from my spreadsheet", "should_trigger": True},
            {"query": "trigger the analysis", "should_trigger": True},
            {"query": "write a fibonacci function", "should_trigger": False},
            {"query": "fix the css layout", "should_trigger": False},
        ]
        self.queries.write_text(json.dumps(rows), encoding="utf-8")
        self.cmd = f"{sys.executable} {self.agent} {{query}} csv-analysis"

    def run_cli(self, *extra):
        return subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(self.skill), "-q", str(self.queries),
             "--cmd", self.cmd, "--runs", "2", "--json", *extra],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_jobs_keeps_order_and_results(self):
        one = self.run_cli("--jobs", "1")
        four = self.run_cli("--jobs", "4")
        self.assertEqual(four.returncode, one.returncode)
        self.assertEqual(four.returncode, 0, four.stderr)
        a, b = json.loads(one.stdout), json.loads(four.stdout)
        self.assertEqual(a.pop("jobs"), 1)
        self.assertEqual(b.pop("jobs"), 4)
        self.assertEqual(a, b)

    def test_jobs_zero_exits_2(self):
        proc = self.run_cli("--jobs", "0")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--jobs must be 1 or more", proc.stderr)

    def test_jobs_dry_run_mentions_jobs(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE), "--dry-run", "--jobs", "3"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("jobs: 3", proc.stdout)
        self.assertIn("12 queries × 3 runs", proc.stdout)

    def test_jobs_table_header(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE), "--agent", "demo",
             "--jobs", "3"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertIn("Jobs: 3", proc.stdout)

    def test_jobs_demo_result_is_unchanged(self):
        base = [sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE), "--agent", "demo", "--json"]
        one = json.loads(subprocess.run(base, capture_output=True, text=True).stdout)
        four = json.loads(subprocess.run(base + ["--jobs", "4"], capture_output=True, text=True).stdout)
        self.assertEqual(one.pop("jobs"), 1)
        self.assertEqual(four.pop("jobs"), 4)
        self.assertEqual(one, four)

    def test_queries_run_concurrently(self):
        import threading
        barrier = threading.Barrier(4, timeout=10)
        real_run_once = st.run_once

        def fake_run_once(argv, cwd, timeout):
            barrier.wait()
            return 0, st._claude_like_output("csv-analysis", True), ""

        st.run_once = fake_run_once
        try:
            report = st.evaluate(
                skill={"name": "csv-analysis", "description": "csv analysis", "dir": "."},
                queries=[{"query": f"query {i}", "should_trigger": True} for i in range(4)],
                agent="claude", template=None, regex=None, runs=1, threshold=0.5,
                timeout=1, cwd=None, seed=7, jobs=4)
        finally:
            st.run_once = real_run_once
        self.assertEqual(report["jobs"], 4)
        self.assertEqual([row["query"] for row in report["queries"]],
                         [f"query {i}" for i in range(4)])
        self.assertEqual(report["summary"]["passed"], 4)
        self.assertEqual(report["summary"]["parse_errors"], 0)

    def test_jobs_one_runs_sequentially(self):
        calls = []
        real_run_once = st.run_once

        def fake_run_once(argv, cwd, timeout):
            calls.append(argv)
            return 0, st._claude_like_output("csv-analysis", True), ""

        st.run_once = fake_run_once
        try:
            report = st.evaluate(
                skill={"name": "csv-analysis", "description": "csv analysis", "dir": "."},
                queries=[{"query": "a", "should_trigger": True}, {"query": "b", "should_trigger": True}],
                agent="claude", template=None, regex=None, runs=1, threshold=0.5,
                timeout=1, cwd=None, seed=7, jobs=1)
        finally:
            st.run_once = real_run_once
        self.assertEqual(len(calls), 2)
        self.assertEqual(report["jobs"], 1)


class ExampleScriptTests(unittest.TestCase):
    def test_commit_digest_help(self):
        proc = subprocess.run(
            [sys.executable, str(EXAMPLE / "scripts" / "commit_digest.py"), "--help"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.returncode, 0)

    def test_commit_digest_outside_git_is_clean_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(EXAMPLE / "scripts" / "commit_digest.py"), "--days", "7"],
                cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("Not inside a Git repository", proc.stderr)


class MarkdownAndBadgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.md = self.dir / "report.md"
        self.badge = self.dir / "badge.json"
        self.baseline = self.dir / "previous.json"

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE),
                               "--agent", "demo", "--seed", "11", "--fail-under", "0", *args],
                              capture_output=True, text=True)

    def test_markdown_report_structure(self):
        p = self.cli("--md", "-")
        self.assertEqual(p.returncode, 0)
        out = p.stdout
        self.assertTrue(out.startswith("## skilltrigger · `weekly-report`"))
        self.assertIn("**9/12 passed (75%)** · false negatives 1 · false positives 2", out)
        self.assertIn("Agent `demo` · runs 3 · threshold 0.50", out)
        self.assertIn("| # | Expect | Rate | Result | Query |", out)
        self.assertIn("| 1 | yes | 1/3 | FAIL |", out)
        self.assertIn("Should have triggered but did not", out)
        self.assertIn("Triggered but should not have", out)
        self.assertNotIn("---\n", out)
        self.assertTrue(out.endswith("\n"))
        self.assertFalse(out.endswith("\n\n"))

    def test_markdown_file_leaves_terminal_table(self):
        plain = self.cli()
        p = self.cli("--md", self.md)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout, plain.stdout)
        text = self.md.read_text(encoding="utf-8")
        self.assertIn("## skilltrigger · `weekly-report`", text)
        self.assertTrue(text.endswith("\n"))

    def test_dry_run_skips_md_and_badge(self):
        p = self.cli("--dry-run", "--md", self.md, "--badge", self.badge)
        self.assertEqual(p.returncode, 0)
        self.assertFalse(self.md.exists())
        self.assertFalse(self.badge.exists())

    def test_md_stdout_conflicts_with_json(self):
        p = self.cli("--md", "-", "--json")
        self.assertEqual(p.returncode, 2)
        self.assertIn("pick one", p.stderr)

    def test_unwritable_paths_exit_2(self):
        for flag in ("--md", "--badge"):
            for path in (self.dir / "missing" / "x", self.dir):
                p = self.cli(flag, path)
                self.assertEqual(p.returncode, 2)
                self.assertIn("skilltrigger:", p.stderr)
                self.assertNotIn("Traceback", p.stderr)

    def test_badge_file(self):
        p = self.cli("--badge", self.badge)
        self.assertEqual(p.returncode, 0)
        data = json.loads(self.badge.read_text(encoding="utf-8"))
        self.assertEqual(data, {"schemaVersion": 1, "label": "skilltrigger",
                                "message": "9/12 · 75%", "color": "yellowgreen"})
        self.assertEqual(self.badge.read_text(encoding="utf-8"),
                         json.dumps(data, ensure_ascii=False) + "\n")

    def test_badge_stdout_follows_table(self):
        p = self.cli("--badge", "-")
        self.assertEqual(p.returncode, 0)
        self.assertIn("Passed 9/12", p.stdout)
        self.assertEqual(json.loads(p.stdout.strip().splitlines()[-1])["schemaVersion"], 1)

    def test_md_and_badge_stdout_keep_order(self):
        p = self.cli("--md", "-", "--badge", "-")
        self.assertEqual(p.returncode, 0)
        lines = p.stdout.strip().splitlines()
        self.assertEqual(json.loads(lines[-1])["message"], "9/12 · 75%")
        self.assertTrue(lines[0].startswith("## skilltrigger"))

    def test_markdown_includes_comparison(self):
        self.cli("--save", self.baseline)
        p = self.cli("--compare", self.baseline, "--md", "-")
        self.assertEqual(p.returncode, 0)
        self.assertIn("### Compared with baseline", p.stdout)
        self.assertIn("`previous.json`", p.stdout)
        self.assertIn("pass rate 75.0% → 75.0% (+0.00 pp)", p.stdout)
        self.assertIn("improved 0 · regressed 0 · new 0 · removed 0", p.stdout)

    def test_markdown_escapes_pipes_and_newlines(self):
        report = {"skill": {"name": "x|y"}, "agent": "demo", "runs": 1, "threshold": 0.5,
                  "jobs": 1, "split": "all",
                  "queries": [{"query": "left | right\nnext", "should_trigger": True,
                               "triggers": 1, "runs": 1, "passed": True}],
                  "summary": {"total": 1, "passed": 1, "failed": 0, "pass_rate": 1.0,
                              "false_negatives": 0, "false_positives": 0,
                              "false_negative_queries": [], "false_positive_queries": [],
                              "parse_errors": 0, "timeouts": 0}}
        out = st.render_markdown(report)
        self.assertIn("`x\\|y`", out)
        self.assertIn("| 1 | yes | 1/1 | PASS | left \\| right next |", out)
        self.assertIn("false negatives 0 · false positives 0", out)

    def test_markdown_shows_jobs_and_split(self):
        report = {"skill": {"name": "s"}, "agent": "claude", "runs": 3, "threshold": 0.5,
                  "jobs": 4, "split": "validation",
                  "queries": [],
                  "summary": {"total": 0, "passed": 0, "failed": 0, "pass_rate": 0.0,
                              "false_negatives": 0, "false_positives": 0,
                              "false_negative_queries": [], "false_positive_queries": [],
                              "parse_errors": 2, "timeouts": 1}}
        out = st.render_markdown(report)
        self.assertIn("Agent `claude` · runs 3 · threshold 0.50 · jobs 4 · split `validation`", out)
        self.assertIn("parse errors 2 · timeouts 1", out)
        self.assertNotIn("Demo agent", out)

    def test_badge_color_bands(self):
        for rate, color in ((1.0, "brightgreen"), (0.9, "green"), (0.89, "yellowgreen"),
                            (0.75, "yellowgreen"), (0.74, "yellow"), (0.5, "yellow"),
                            (0.49, "orange"), (0.25, "orange"), (0.24, "red"), (0.0, "red")):
            self.assertEqual(st.badge_color(rate), color)


class SuggestTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def cli(self, *args, seed="11"):
        return subprocess.run([sys.executable, str(ROOT / "skilltrigger.py"), str(EXAMPLE),
                               "--agent", "demo", "--seed", seed, "--fail-under", "0", *args],
                              capture_output=True, text=True)

    def test_build_suggestions_words(self):
        skill = {"name": "s", "description": "Analyse CSV data with charts and spreadsheet formulas."}
        report = {"queries": [
            {"query": "Make a dashboard from my sales figures", "should_trigger": True, "passed": False},
            {"query": "dashboard for quarterly revenue", "should_trigger": True, "passed": False},
            {"query": "review the csv export", "should_trigger": False, "passed": False},
            {"query": "untouched query words", "should_trigger": True, "passed": True},
        ]}
        s = st.build_suggestions(skill, report)
        self.assertEqual(s["description_chars"], len(skill["description"]))
        self.assertEqual(s["description_words"], 6)
        self.assertEqual([m["query"] for m in s["false_negatives"]],
                         ["Make a dashboard from my sales figures", "dashboard for quarterly revenue"])
        self.assertEqual(s["false_negatives"][0]["missing_words"], ["dashboard", "figures", "sales"])
        self.assertEqual(s["false_negatives"][0]["overlap_words"], [])
        self.assertEqual(s["false_positives"], [{"query": "review the csv export", "shared_words": ["csv"]}])
        self.assertEqual(s["repeated_missing_words"], [{"word": "dashboard", "missed_queries": 2}])

    def test_build_suggestions_skips_filler(self):
        skill = {"name": "s", "description": "Analyse CSV data."}
        report = {"queries": [{"query": "please put together and send the pipeline before today",
                              "should_trigger": True, "passed": False}]}
        s = st.build_suggestions(skill, report)
        self.assertEqual(s["false_negatives"][0]["missing_words"], ["pipeline"])

    def test_cli_text_diagnosis(self):
        p = self.cli("--suggest")
        self.assertEqual(p.returncode, 0)
        out = p.stdout
        self.assertIn("Description diagnosis", out)
        self.assertIn("Description: 23 content words, 335 characters", out)
        self.assertIn("missing: repo", out)
        self.assertIn("shared: report", out)
        self.assertIn("shared: pull", out)
        self.assertLess(out.index("Passed 9/12"), out.index("Description diagnosis"))
        self.assertTrue(out.endswith("\n"))

    def test_diagnosis_absent_without_flag(self):
        plain = self.cli()
        self.assertNotIn("Description diagnosis", plain.stdout)
        report = json.loads(self.cli("--json").stdout)
        self.assertNotIn("suggestions", report)

    def test_json_includes_suggestions(self):
        p = self.cli("--suggest", "--json")
        self.assertEqual(p.returncode, 0)
        suggestions = json.loads(p.stdout)["suggestions"]
        self.assertEqual(suggestions["description_words"], 23)
        self.assertEqual(suggestions["description_chars"], 335)
        self.assertEqual(suggestions["false_negatives"][0]["missing_words"], ["repo"])
        self.assertEqual(suggestions["false_negatives"][0]["overlap_words"],
                         ["manager", "report", "weekly"])
        self.assertEqual([row["shared_words"] for row in suggestions["false_positives"]],
                         [["report"], ["pull"]])
        self.assertEqual(suggestions["repeated_missing_words"], [])

    def test_markdown_section(self):
        p = self.cli("--suggest", "--md", "-")
        self.assertEqual(p.returncode, 0)
        out = p.stdout
        self.assertIn("### Description diagnosis", out)
        self.assertIn("Description: 23 content words, 335 characters.", out)
        self.assertIn("| Query | Missing words | Already shared |", out)
        self.assertIn("| repo | manager, report, weekly |", out)
        self.assertIn("| Write a monthly report of Q4 revenue from this CSV. | report |", out)
        self.assertIn("| Can you review this pull request and tell me whether the retry logic is right? | pull |", out)
        self.assertTrue(out.endswith("\n"))
        self.assertFalse(out.endswith("\n\n"))

    def test_clean_run_says_nothing_to_diagnose(self):
        p = self.cli("--suggest", seed="3")
        self.assertEqual(p.returncode, 0)
        self.assertIn("No missed or unwanted triggers to diagnose.", p.stdout)
        md = self.cli("--suggest", "--md", "-", seed="3")
        self.assertIn("### Description diagnosis", md.stdout)
        self.assertIn("No missed or unwanted triggers to diagnose.", md.stdout)

    def test_badge_stays_last_with_suggest(self):
        p = self.cli("--suggest", "--badge", "-")
        self.assertEqual(p.returncode, 0)
        lines = p.stdout.strip().splitlines()
        self.assertEqual(json.loads(lines[-1])["message"], "9/12 · 75%")
        self.assertIn("Description diagnosis", p.stdout)
        self.assertLess(p.stdout.index("Description diagnosis"),
                        p.stdout.index('{"schemaVersion": 1, "label": "skilltrigger"'))

    def test_suggest_follows_comparison(self):
        baseline = self.dir / "baseline.json"
        self.assertEqual(self.cli("--save", str(baseline)).returncode, 0)
        p = self.cli("--suggest", "--compare", str(baseline))
        self.assertEqual(p.returncode, 0)
        out = p.stdout
        self.assertLess(out.index("Pass rate:"), out.index("Description diagnosis"))

    def test_dry_run_has_no_diagnosis(self):
        p = self.cli("--suggest", "--dry-run")
        self.assertEqual(p.returncode, 0)
        self.assertNotIn("Description diagnosis", p.stdout)

    def test_empty_word_lists_explained(self):
        skill = {"name": "s", "description": "Analyse csv data with charts."}
        report = {"queries": [
            {"query": "analyse csv data with charts", "should_trigger": True, "passed": False},
            {"query": "deploy kubernetes cluster", "should_trigger": False, "passed": False},
        ]}
        s = st.build_suggestions(skill, report)
        self.assertEqual(s["false_negatives"][0]["missing_words"], [])
        self.assertEqual(s["false_positives"][0]["shared_words"], [])
        text = st.render_suggestions(s)
        self.assertIn("missing: none", text)
        self.assertIn("shared: none", text)
        md = "\n".join(st._markdown_suggestions(s))
        self.assertIn("state the goal plainly", md)
        self.assertIn("add a short boundary", md)

    def test_repeated_words_rendered(self):
        skill = {"name": "s", "description": "Analyse csv data."}
        report = {"queries": [
            {"query": "build a dashboard", "should_trigger": True, "passed": False},
            {"query": "dashboard layout", "should_trigger": True, "passed": False},
        ]}
        s = st.build_suggestions(skill, report)
        text = st.render_suggestions(s)
        self.assertIn("Repeated across misses: dashboard (2)", text)
        self.assertIn("pasting the exact words", text)
        md = "\n".join(st._markdown_suggestions(s))
        self.assertIn("**Repeated across misses:** dashboard (2)", md)

    def test_markdown_escapes_suggestions(self):
        suggestions = {"description_words": 1, "description_chars": 3,
                       "false_negatives": [{"query": "left | right\nnext", "missing_words": ["a|b"],
                                             "overlap_words": []}],
                       "false_positives": [{"query": "pipe | neg", "shared_words": []}],
                       "repeated_missing_words": []}
        md = "\n".join(st._markdown_suggestions(suggestions))
        self.assertIn("| left \\| right next | a\\|b |", md)
        self.assertIn("| pipe \\| neg | none — add a short boundary", md)


if __name__ == "__main__":
    unittest.main()
