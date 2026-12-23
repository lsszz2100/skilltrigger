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


if __name__ == "__main__":
    unittest.main()
