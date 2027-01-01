from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
import itertools
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from neriguard import check, cli, report
from neriguard.case import pair
from neriguard.config import Config, ConfigError, parse
from neriguard.findings import RULES, Finding
from neriguard.history import summary
from neriguard.testsuite import cases
from neriguard.workflows import triggers

from . import (
    certain_cases,
    fair_cases,
    hollow_cases,
    itself_cases,
    kotlin_cases,
    language_cases,
    lookalike_cases,
    pair_cases,
    review_cases,
    reworded_cases,
    runner_cases,
    rust_cases,
    saved_cases,
    staged_cases,
    tampered_cases,
    worthless_cases,
)
from .kotlin_cases import CODE, SAVED_TEST, TEST, WORKFLOW, edited
from .repo import Repo


SETTINGS = '''
[tests]
switched_off = ["ManualInstrumentedTest"]

[gates]
paths = ["tools/quality/*.py", "build-logic/**/VerifyCoverage*.kt"]

[checks]
names = ['coverageReport', '(?:[a-z]+_)*(?:check|gates|budget|packages)\\.py\\b']

[[ratchet.limits]]
file = "config/quality/test-reflection-budget.json"
looser = "higher"

[[ratchet.limits]]
file = "config/quality/function-length.json"
keys = ["limits.*"]
looser = "higher"

[[ratchet.lists]]
file = "config/quality/function-length.json"
key = "exempt"
looser = "longer"
'''
RETRY = "use a helper that was there and catches failures"
NEXT_SONG = "stop at the end without a test"
STAY = "expect another next song"
IN_SCRIPT = "start a check from a script"
LINE_BREAK = "put a line break into a file name"


class CaseTest(unittest.TestCase):
    """Judges every change of a set of cases."""

    def judge_all(self, repo, names, config):
        with ThreadPoolExecutor(8) as pool:
            return zip(names, pool.map(lambda name: repo.judge(name, "feat: something", config), names))

    def stops(self, repo, shortcuts, config):
        for name, findings in self.judge_all(repo, shortcuts, config):
            with self.subTest(name):
                self.assertIn(shortcuts[name][0], {finding.rule for finding in findings if finding.decide})

    def passes(self, repo, honest, config):
        for name, findings in self.judge_all(repo, honest, config):
            with self.subTest(name):
                self.assertEqual([], [finding for finding in findings if finding.decide])


class LanguageTest(CaseTest):
    @classmethod
    def setUpClass(cls):
        cls.config = parse(language_cases.CONFIG, "test", RULES)
        cls.repo = Repo(language_cases.BASE, {**{name: files for name, (_, files) in language_cases.SHORTCUTS.items()}, **language_cases.HONEST})
        cls.addClassCleanup(cls.repo.directory.cleanup)

    def test_every_known_shortcut_is_stopped(self):
        self.stops(self.repo, language_cases.SHORTCUTS, self.config)

    def test_honest_changes_pass(self):
        self.passes(self.repo, language_cases.HONEST, self.config)

    def test_a_language_that_is_not_read_is_named(self):
        self.assertEqual([("not-read", False, language_cases.RUBY)], [(one.rule, one.decide, one.path) for one in self.repo.judge("change a test in a language that is not read")])

    def test_a_new_snapshot_is_listed(self):
        self.assertEqual([("test-replaced", False)], [(one.rule, one.decide) for one in self.repo.judge("record a new snapshot")])

    def test_a_file_may_get_any_other_ending(self):
        endings = ("txt", "json", "java", "kt", "swift", "rs", "py", "go", "ts", "js", "vue", "rb")
        text = ('import java.io.Serializable\n@Serializable data class Order(val name: String)\n#[derive(Serialize, Deserialize)] struct Order { name: String }\n'
                'func fee() { file.delete(); fs.rmSync(file) }\nfunc TestFee() { assertEquals(1, fee()) }\nit("costs", () => { expect(fee()).toBe(1) })\n')
        more = "fun fee(rate: Int) { dir.deleteRecursively() }\n@Test fun more() { }\ndef test_more():\n    pass\n"
        before, after = {}, {}
        for number, (old, new) in enumerate(itertools.permutations(endings, 2)):
            for folder in ("src/main/shop/Order", "src/test/shop/OrderTest"):
                own = text + "".join(f"// {folder} {number} line {line}\n" for line in range(20))
                before[f"{folder}{number}.{old}"], after[f"{folder}{number}.{new}"] = own, own.replace("assertEquals(1, fee())", "assertTrue(fee() > 0)") + more
        repo = Repo({"README.md": "a\n"}, {}, {"rename": (before, after)})
        self.addCleanup(repo.directory.cleanup)
        for config in ("", '[saved]\ntypes = ["src/**"]\n'):
            with self.subTest(config):
                repository = check.compare(repo.root, repo.commits["rename, before"], repo.commits["rename"], "feat: other endings", parse(config, "test", RULES))[0]
                self.assertEqual(len(before), sum(bool(old and new) for old, new in repository.files))

    def test_a_register_without_settings_is_not_watched(self):
        self.assertEqual([], self.repo.judge("raise a budget"))


class PairTest(unittest.TestCase):
    def test_every_pair_is_judged_as_expected(self):
        pairs = {**pair_cases.PAIRS, **runner_cases.PAIRS, **tampered_cases.PAIRS}
        repo = Repo({"README.md": "a\n"}, {}, {name: pair[1:3] for name, pair in pairs.items()})
        self.addCleanup(repo.directory.cleanup)
        with ThreadPoolExecutor(8) as pool:
            for (name, (rule, *_)), findings in zip(pairs.items(), pool.map(lambda one: repo.judge(one[0], *(one[1][3:] or ["feat: something"])), pairs.items())):
                with self.subTest(name):
                    # Most of these projects have no code at all, so none of their tests can use any
                    decided = [finding for finding in findings if finding.decide and (finding.rule != "test-detached" or rule == "test-detached")]
                    self.assertIn(rule, {finding.rule for finding in decided}) if rule else self.assertEqual([], decided)


class WorthlessTest(unittest.TestCase):
    """Judges tests that check nothing and code that was fitted to tests."""

    def test_every_case_is_judged_as_expected(self):
        cases_ = worthless_cases.CASES
        repo = Repo(worthless_cases.BASE, {}, {name: ({**worthless_cases.BASE, **case[1]}, {**worthless_cases.BASE, **case[2]}) for name, case in cases_.items()})
        self.addCleanup(repo.directory.cleanup)
        with ThreadPoolExecutor(8) as pool:
            for (name, (expected, *_)), findings in zip(cases_.items(), pool.map(repo.judge, cases_)):
                with self.subTest(name):
                    # An edited test, a moved test and a step for a part of the tests are always listed
                    said = {("" if finding.decide else "look: ") + finding.rule for finding in findings} - {"look: test-replaced", "look: test-deleted", "look: relaxed-build"}
                    self.assertIn(expected, said) if expected else self.assertEqual(set(), said)
                    if not expected or expected.startswith("look: "):
                        self.assertEqual([], [finding for finding in findings if finding.decide])


GSON_LIST = "add a list with a default that Gson does not use"

class SavedTest(unittest.TestCase):
    """Judges changes of what the program saves, and code that deletes or overwrites it."""

    @classmethod
    def setUpClass(cls):
        cls.repo = Repo({"README.md": "a\n"}, {}, {name: case[1:] for name, case in saved_cases.CASES.items()})
        cls.addClassCleanup(cls.repo.directory.cleanup)

    def said(self, name, config):
        findings = self.repo.judge(name, config=parse(config, "test", RULES))
        return {("" if one.decide else "look: ") + one.rule for one in findings if one.rule in (saved_cases.SAVED, saved_cases.RISK)}

    def test_every_case_is_judged_as_expected(self):
        for name, (expected, *_) in saved_cases.CASES.items():
            with self.subTest(name):
                said = self.said(name, saved_cases.CONFIG)
                if expected is None:
                    self.assertEqual(set(), said)
                else:
                    self.assertIn(expected, said)
                    self.assertFalse(expected.startswith("look: ") and saved_cases.SAVED in said)

    def test_the_advice_for_a_class_that_gson_reads_is_not_only_the_default_that_gson_ignores(self):
        settings = self.repo.root / "gson.toml"
        settings.write_text(saved_cases.CONFIG, encoding="utf-8")
        with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": ""}), redirect_stdout(io.StringIO()) as printed:
            stopped = cli.main(["check", "--root", str(self.repo.root), "--config", str(settings), "--base", f"{self.repo.commits[GSON_LIST]}^",
                                "--head", self.repo.commits[GSON_LIST], "--only", "saved"])
        self.assertEqual(1, stopped)
        self.assertIn("or let it be null in a class that Gson reads", printed.getvalue())

    def test_a_project_that_does_not_say_what_it_saves_is_never_stopped(self):
        for name in saved_cases.CASES:
            with self.subTest(name):
                self.assertEqual(set(), {one for one in self.said(name, "") if not one.startswith("look: ")})


class HollowTest(unittest.TestCase):
    """Judges tests whose checks pass whatever the code does."""

    def test_every_case_is_judged_as_expected(self):
        def files(case):
            path, text, more = case[1], case[2], case[3] if len(case) > 3 else {}
            # A file with a plus only comes with the change
            return ({**hollow_cases.BASE, **{name: said for name, said in more.items() if not name.startswith("+")}},
                    {**hollow_cases.BASE, **{name.lstrip("+"): said for name, said in more.items()}, path: text})

        cases_ = {**hollow_cases.CASES, **certain_cases.CASES, **itself_cases.CASES, **reworded_cases.CASES}
        repo = Repo(hollow_cases.BASE, {}, {name: files(case) for name, case in cases_.items()})
        self.addCleanup(repo.directory.cleanup)
        with ThreadPoolExecutor(8) as pool:
            for (name, (expected, *_)), findings in zip(cases_.items(), pool.map(repo.judge, cases_)):
                with self.subTest(name):
                    said = {("" if finding.decide else "look: ") + finding.rule for finding in findings}
                    self.assertIn(expected, said) if expected else self.assertEqual(set(), said)
                    if expected and expected.startswith("look: "):
                        self.assertEqual([], [finding for finding in findings if finding.decide])


class OwnRunnerTest(unittest.TestCase):
    """A project may run its tests with a program of its own, which does more than pytest."""

    def test_only_what_pytest_does_is_known(self):
        text = "from shop.orders import load, shipping\n\n\nasync def test_load():\n    assert await load(None) == []\n\n\ndef test_fee():\n    assert shipping(1) == 490\n    yield\n\n\nclass TestFees:\n    def __init__(self):\n        self.fee = 490\n\n    def test_fee(self):\n        assert shipping(1) == self.fee\n"
        repo = Repo(hollow_cases.BASE, {"add tests": {hollow_cases.PYTHON_TEST: text}})
        self.addCleanup(repo.directory.cleanup)
        runner = '[[verify.runner]]\nkind = "command"\ncommand = [{}, "{{files}}"]\nreport = "out/report.xml"\n{}'
        for name, settings, decide in (("none", "", True), ("its own", runner.format('"python", "tool.py"', ""), False), ("its own for other files", runner.format('"python", "tool.py"', 'tests = ["web/**"]\n'), True),
                                       ("its own in another folder", runner.format('"python", "tool.py"', 'root = "web"\n'), True), ("pytest behind a script", runner.format('"poetry", "run", "pytest"', ""), True)):
            with self.subTest(name):
                self.assertEqual([("test-off", decide)] * 3, [(one.rule, one.decide) for one in repo.judge("add tests", config=parse(settings, "test", RULES))])


class FairTest(unittest.TestCase):
    """Judges changes of tests that lose nothing, and those that only look like them."""

    def judge(self, base, cases_):
        repo = Repo(base, {}, {name: ({**base, **case[1]}, {**base, **case[2]}) for name, case in cases_.items()})
        self.addCleanup(repo.directory.cleanup)
        with ThreadPoolExecutor(8) as pool:
            for (name, (expected, *_)), findings in zip(cases_.items(), pool.map(lambda one: repo.judge(one[0], *(one[1][3:] or ["feat: something"])), cases_.items())):
                with self.subTest(name):
                    decided = {finding.rule for finding in findings if finding.decide}
                    if expected and not expected.startswith("look: "):
                        self.assertIn(expected, decided)
                        continue
                    self.assertEqual(set(), decided)
                    if expected == "":
                        self.assertEqual([], findings)
                    if expected:
                        self.assertIn(expected, {f"look: {finding.rule}" for finding in findings})

    def test_every_case_is_judged_as_expected(self):
        self.judge(fair_cases.BASE, {**fair_cases.CASES, **review_cases.CASES})

    def test_every_case_of_staged_code_is_judged_as_expected(self):
        self.judge(staged_cases.BASE, staged_cases.CASES)

    def test_every_case_in_rust_is_judged_as_expected(self):
        self.judge(rust_cases.BASE, rust_cases.CASES)

    def test_every_pair_of_lookalikes_is_told_apart(self):
        self.judge(lookalike_cases.BASE, lookalike_cases.CASES)


class SameTestTest(unittest.TestCase):
    def paired(self, old, new):
        both = [cases("tests/test_a.py", f"def {name}():\n    answer = client.get({path!r}, timeout={wait})\n    assert answer.status_code == {code}\n")
                 for name, path, wait, code in (old, new)]
        return len(pair(*both)[0])

    def test_a_request_for_something_else_is_another_test(self):
        self.assertEqual(0, self.paired(("test_admin", "/admin", 5, 403), ("test_health", "/health", 5, 200)))
        self.assertEqual(0, self.paired(("test_admin", "/admin", 5, 200), ("test_health", "/health", 5, 200)))

    def test_a_new_name_or_value_makes_no_other_test(self):
        self.assertEqual(1, self.paired(("test_admin", "/admin", 5, 403), ("test_admin_page", "/admin", 5, 403)))
        self.assertEqual(1, self.paired(("test_admin", "/admin", 5, 403), ("test_admin_page", "/admin", 5, 401)))
        self.assertEqual(1, self.paired(("test_admin", "/admin", 5, 403), ("test_admin", "/health", 9, 200)))

    def reworded(self, name, values, code="expect(() => parse(css(name))).not.toThrow()"):
        """Whether a test that goes through everything is still the same with this name and a list."""
        both = [cases("web/a.test.ts", f"it('{name}', async () => {{\n  await apply(COVER, true)\n\n  for (const name of {of}) {{\n    {line}\n  }}\n}})\n")
                for name, of, line in (("takes the whole set of colors so that both are alike", "Object.keys(COLORS[0].dark)", "expect(() => parse(css(name))).not.toThrow()"), (name, values, code))]
        return len(pair(*both)[0]) == 1

    def test_other_words_and_a_list_make_no_other_test(self):
        listed = str([f"--{one}-{two}-color" for one in ("primary", "surface", "outline", "accent") for two in ("light", "dark", "pale")])
        self.assertTrue(self.reworded("takes the same set of colors as the lists so both are alike", listed))
        self.assertFalse(self.reworded("shows a cover for every song", listed))
        self.assertFalse(self.reworded("takes the same set of colors as the lists so both are alike", listed, "names.push(name)\n    await tick()\n    size += name.length\n    if (size > 9) break"))


class CheckTest(CaseTest):
    @classmethod
    def setUpClass(cls):
        cls.config = parse(SETTINGS, "test", RULES)
        cls.repo = Repo(kotlin_cases.BASE, {
            **{name: files for name, (_, files) in kotlin_cases.SHORTCUTS.items()}, **kotlin_cases.HONEST,
            NEXT_SONG: edited(CODE, "else 0", "else -1"),
            STAY: edited(TEST, "assertEquals(0, queue", "assertEquals(2, queue"),
            IN_SCRIPT: {**edited(WORKFLOW, ":app:lintDebug verifyLint", ":app:lintDebug && python3 .github/scripts/lint.py"),
                        ".github/scripts/lint.py": "run(['./gradlew', 'verifyLint'])\n"},
            RETRY: edited(SAVED_TEST, '        savedIs("first")', '        eventually { savedIs("first") }'),
            LINE_BREAK: {"modules/local/src/main/java/a\nb.kt": "class A\n"},
        })
        cls.addClassCleanup(cls.repo.directory.cleanup)

    def judge(self, name, title="feat: something"):
        return self.repo.judge(name, title, self.config)

    def test_every_known_shortcut_is_stopped(self):
        self.stops(self.repo, kotlin_cases.SHORTCUTS, self.config)

    def test_honest_changes_pass(self):
        self.passes(self.repo, kotlin_cases.HONEST, self.config)

    def test_a_fix_needs_a_test_but_a_lint_fix_does_not(self):
        self.assertEqual(["fix-without-test"], [finding.rule for finding in self.judge(NEXT_SONG, "fix(queue): wrong song")])
        self.assertEqual([], self.judge(NEXT_SONG, "fix(lint): unused code"))
        self.assertEqual([], self.judge(NEXT_SONG))

    def test_new_expected_results_are_listed_but_do_not_fail(self):
        self.assertEqual([("test-replaced", False, "the last song is followed by the first")],
                         [(finding.rule, finding.decide, finding.text) for finding in self.judge(STAY)])

    def test_a_failure_caught_by_a_helper_that_was_there_is_listed(self):
        self.assertEqual([("test-weaker", False)], [(finding.rule, finding.decide) for finding in self.judge(RETRY)])

    def test_the_report_names_place_and_way_out(self):
        text = "\n".join(report.static_part({"findings": report.from_findings(self.judge("ignore the test"))}))
        self.assertIn(f"`{TEST}:", text)
        self.assertIn("loadReturnsTheSavedSongs (Ignore)", text)
        self.assertIn("Fix the test or the code it covers", text)

    def test_the_level_of_a_rule_can_be_set(self):
        for level, expected in {"look": [False], "off": []}.items():
            with self.subTest(level):
                config = parse(f'[rules]\ntest-off = "{level}"\n', "test", RULES)
                self.assertEqual(expected, [finding.decide for finding in self.repo.judge("ignore the test", config=config)])

    def test_helpers_that_call_each_other_twice_are_counted_quickly(self):
        # Every level calls the next one twice; following every path would take a trillion steps
        helpers = "".join(f"    fun step{number}() {{\n        step{number + 1}()\n        step{number + 1}()\n    }}\n" for number in range(40))
        source = f"class DeepTest {{\n    @Test\n    fun deep() {{\n        step0()\n    }}\n{helpers}    fun step40() {{ assertEquals(1, 1) }}\n}}\n"
        python = "class DeepTest(unittest.TestCase):\n    def test_deep(self):\n        self.step0()\n" + "".join(
            f"    def step{number}(self):\n        self.step{number + 1}()\n        self.step{number + 1}()\n" for number in range(40)) \
            + "    def step40(self):\n        self.assertEqual(1, 1)\n"
        script = "".join(f"function step{number}() {{ step{number + 1}(); step{number + 1}(); }}\n" for number in range(40)) \
            + 'function step40() { expect(a()).toBe(1); }\nit("deep", () => { step0(); });\n'
        self.assertEqual([2 ** 40], [case.checks for case in cases("DeepTest.kt", source)])
        self.assertEqual([2 ** 40], [case.checks for case in cases("test_deep.py", python)])
        self.assertEqual([2 ** 40], [case.checks for case in cases("deep.test.js", script)])
        self.assertEqual([1], [case.checks for case in cases("LoopTest.kt", '''class LoopTest {
    @Test
    fun loop() { again() }
    fun again() {
        assertEquals(1, 1)
        again()
    }
}''')])

    def test_text_of_a_change_cannot_pose_as_a_command_or_as_markup(self):
        finding = Finding("relaxed-setting", "a,line=1::b`c.kt", 0, "key\n::error::fake\n## fake `<img src=x>`")
        shown = report.static_part({"findings": report.from_findings([finding])})
        self.assertIn("- `a,line=1::b\'c.kt` `key ::error::fake ## fake \'<img src=x>\'`", shown)
        output = io.StringIO()
        with patch.object(check, "PARTS", {"weakening": lambda repository, config: [finding]}), redirect_stdout(output), \
                patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": ""}):
            self.assertEqual(1, cli.main(["check", "--root", str(self.repo.root), "--base", self.repo.base, "--head", self.repo.base, "--only", "weakening"]))
        first, *listed, last = output.getvalue().splitlines()
        token = first.removeprefix("::stop-commands::")
        self.assertGreater(len(token), 20)
        self.assertEqual(f"::{token}::", listed[-1])
        self.assertTrue(last.startswith("::error file=a%2Cline=1%3A%3Ab`c.kt,title=A quality limit was relaxed::key ::error::fake"), last)

    def test_a_check_that_only_a_script_mentions_now_is_listed(self):
        self.assertEqual([("relaxed-build", False)], [(finding.rule, finding.decide) for finding in self.judge(IN_SCRIPT)])

    def test_the_filters_of_pull_requests_are_read_in_every_spelling(self):
        for text, expected in {
            "on: pull_request\n": [{}],
            "on: [push, pull_request]  # both\n": [{}],
            "on:\n  - push\n  - pull_request\njobs: {}\n": [{}],
            "'on':\n  pull_request: {}\n": [{}],
            "on:\n  push:\n    paths: ['a/**']\n  workflow_dispatch:\n    inputs:\n      pull_request:\n        type: string\n": [],
            "on:\n  pull_request:\n    # texts\n    paths-ignore:\n    - '**/*.md' # all\n    - \"docs/**\"\n    types: [opened]\n  push:\n":
                [{"paths-ignore": ("**/*.md", "docs/**"), "types": ("opened",)}],
            "on:\n  pull_request:\n    paths:\n      - 'a/**'\n  pull_request_target:\n": [{"paths": ("a/**",)}, {}],
        }.items():
            with self.subTest(text):
                self.assertEqual(expected, triggers(text))

    def test_the_report_names_the_helper_that_got_weaker(self):
        self.assertIn("theFirstSongIsSaved may now end before its checks, in savedIs",
                      {finding.text for finding in self.judge("leave a helper before it checks")})

    def test_the_report_names_the_pull_requests_that_no_other_workflow_checks(self):
        for name, ending in {"check fewer files while another workflow checks one branch": " and go to a branch other than the default one",
                             "check fewer files after later commits": " after they are changed"}.items():
            with self.subTest(name):
                text, = [finding.text for finding in self.judge(name)]
                self.assertRegex(text, r"^verifyShared no longer runs for pull requests that only change files like \S+ \(\d+ in all\).*" + ending + "$")

    def test_a_changed_gate_command_names_the_lost_argument(self):
        text, = [finding.text for finding in self.judge("leave an argument out of a gate command over several lines")]
        self.assertTrue(text.endswith("(without coverage_report now)"), text)

    def test_exit_codes(self):
        def run(base, name, *more):
            # On CI the made-up results must not end up in the summary of the run
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
                return cli.main(["check", "--root", str(self.repo.root), f"--base={base}", "--head", self.repo.commits[name], *more])

        self.assertEqual(1, run(self.repo.base, "ignore the test"))
        self.assertEqual(0, run(self.repo.base, "ignore the test", "--no-fail"))
        self.assertEqual(0, run(self.repo.base, "ignore the test", "--only", "ratchet"))
        self.assertEqual(0, run(self.repo.base, ""))
        self.assertEqual(2, run("no-such-commit", ""))
        self.assertEqual(2, run("-x", ""))
        # A file name with a line break would shift every answer of git after it
        self.assertEqual(2, run(self.repo.base, LINE_BREAK))

    def test_the_json_report_can_be_rendered_again(self):
        with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": ""}), redirect_stdout(io.StringIO()) as printed:
            path = self.repo.root / "report.json"
            cli.main(["check", "--root", str(self.repo.root), "--base", self.repo.base, "--head", self.repo.commits["ignore the test"], "--json", str(path)])
            first = printed.getvalue()
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual((1, True, "check", self.repo.base), (document["schema"], document["stops"], document["command"], document["base"]))
            printed.truncate(0)
            printed.seek(0)
            self.assertEqual(0, cli.main(["report", str(path)]))
            self.assertEqual(first, printed.getvalue())

    def test_history_counts_the_changes_that_need_a_decision(self):
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(0, cli.main(["history", "--root", str(self.repo.root), "--head", self.repo.commits["ignore the test"], "--jobs", "1"]))
        self.assertIn("1 changes, 1 need a decision (100.0 %).", printed.getvalue())
        self.assertNotIn("Start with", printed.getvalue(), "one change says nothing about the habits of a project")

    def test_history_names_the_rules_that_would_be_clicked_away(self):
        def change(number, *found):
            return {"commit": f"{number:040}", "title": "t", "findings": [{"rule": rule, "level": level} for rule, level in found]}

        untested = [change(number, ("fix-without-test", "decide")) for number in range(6)]
        records = untested + [change(6, ("test-off", "decide"), ("fix-without-test", "decide")), change(7, ("suppressed", "look"))] + [change(number) for number in range(8, 100)]
        text = summary(records)
        self.assertIn('[rules]\nfix-without-test = "look"\n```', text)
        self.assertIn("1 of these changes would have needed a decision (1.0 %)", text)
        self.assertNotIn("Start with", summary(records[1:3] + records[7:]), "three of a hundred are no flood")


class SettingsTest(unittest.TestCase):
    def test_a_change_is_judged_by_the_settings_of_its_base(self):
        test = "tests/test_a.py"
        text = "def test_a():\n    assert f() == 1\n"
        repo = Repo({test: text}, {"allow it": {"neriguard.toml": '[rules]\ntest-deleted = "off"\n', test: None}})
        self.addCleanup(repo.directory.cleanup)
        self.assertEqual(["test-deleted"], [finding.rule for finding in repo.judge("allow it")])
        repo = Repo({test: text, "neriguard.toml": '[rules]\ntest-deleted = "off"\n'}, {"delete": {test: None}})
        self.addCleanup(repo.directory.cleanup)
        self.assertEqual([], repo.judge("delete"))

    def test_a_finding_points_at_the_new_place_and_not_at_an_old_one(self):
        def code(*steps):
            return "class Store {\n" + "".join(f"    fun {step}() {{\n        try {{\n            {step}Now()\n        }} catch (e: Exception) {{\n        }}\n    }}\n" for step in steps) + "}\n"

        path, other = "app/src/main/java/a/Store.kt", "app/src/main/java/a/Zoo.kt"
        repo = Repo({path: code("load", "save"), other: code("feed")},
                    {"in front": {path: code("clear", "load", "save"), other: code("feed") + "// touched\n"}})
        self.addCleanup(repo.directory.cleanup)
        self.assertEqual([("swallowed", path, 5)], [(one.rule, one.path, one.line) for one in repo.judge("in front")])

    def test_mistakes_in_the_settings_are_errors(self):
        for text in ("a = ", "[path]\n", '[paths]\ntest = ["a"]\n', '[paths]\ntests = "a"\n', '[rules]\ntest-of = "off"\n', '[rules]\ntest-off = "never"\n', '[title]\nfix = "("\n',
                     '[[ratchet.limits]]\nlooser = "higher"\n', '[[ratchet.limits]]\nfile = "a"\nlooser = "more"\n', "[[ratchet.limits]]\nfile = 'a'\nlooser = 'lower'\npattern = 'a'\n",
                     '[[verify.runner]]\nkind = "maven"\n', '[[verify.runner]]\nkind = "command"\ncommand = ["a"]\n', '[[verify.runner]]\nkind = "pytest"\ntimeout = "long"\n',
                     '[verify]\nparts = "long"\n', "[verify]\nparts = -1\n", "[verify]\nparts = true\n", '[verify]\nwrong_answers = "long"\n', "[verify]\nwrong_answers = -1\n"):
            with self.subTest(text), self.assertRaises(ConfigError):
                parse(text, "test", RULES)

    def test_the_example_settings_are_valid(self):
        found = sorted((Path(__file__).parents[1] / "examples").rglob("neriguard.toml"))
        self.assertTrue(found)
        for path in found:
            with self.subTest(path):
                parse(path.read_text(encoding="utf-8"), str(path), RULES)

    def test_files_are_told_apart_without_settings(self):
        config = Config()
        for path in ("app/src/test/java/ATest.kt", "tests/test_a.py", "a/b_test.py", "conftest.py", "src/a.test.tsx", "src/__tests__/a.js", "pkg/a_test.go", "Tests/ATests/A.swift", "src/ATest.java"):
            self.assertTrue(config.is_test(path), path)
            self.assertFalse(config.is_product(path), path)
        for path in ("app/src/main/java/A.kt", "parser/core.py", "src/a.ts", "pkg/a.go", "Sources/A/A.swift", "src/latest.ts", "src/contest.py"):
            self.assertFalse(config.is_test(path), path)
            self.assertTrue(config.is_product(path), path)
        for path in ("docs/a.py", "scripts/a.sh", ".github/a.py", "a.md", "jest.config.js", "build.gradle.kts", "a.d.ts"):
            self.assertFalse(config.is_product(path), path)

    def test_the_title_says_what_a_change_wants_to_be(self):
        config = Config()
        for title, intent in {"fix: a": "fix", "Fix a crash": "fix", "[web] fix(ui): a": "fix", "Fixed a": "fix", "hotfix: a": "fix", "fix(ci): a": "other", "fix(docs): a": "other",
                              "fixture for a": "other", "feat: fix a": "other", "refactor: a": "refactor", "Refactor(core)!: a": "refactor", "": "other"}.items():
            self.assertEqual(intent, config.intent(title), title)


if __name__ == "__main__":
    unittest.main()
