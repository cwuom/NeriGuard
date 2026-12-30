"""The experiments across two versions, with a fake Gradle that needs no Java."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
import tomllib
import unittest
from unittest.mock import patch

from neriguard import cli, gradle, report
from neriguard.config import Config, Runner, parse
from neriguard.evidence import WITHOUT_INSIDE, results_in_rust
from neriguard.runners import STOPPED, Result, arguments_of, execute, text_of, tools

from .repo import Folder


CODE = "modules/local/src/main/java/Queue.kt"
TESTS = "modules/local/src/test/java/"
RESULTS = "modules/local/build/test-results/testDebugUnitTest"
VERSIONS = "gradle/libs.versions.toml"
SETTINGS = """[[verify.runner]]
kind = "gradle"
project_root = "modules"
task = "testDebugUnitTest"
"""


def kotlin_test(name, *expected):
    """A fake test: it passes when the source contains every expected text, and does not compile without `needs`."""
    lines = "\n".join(f"    @Test fun t{index}() {{ check(\"{text}\") }}" for index, text in enumerate(expected))
    return f"class {name} {{\n{lines}\n}}\n"


def helper(name, expected):
    """A fake helper that holds the assertion of the tests that call it."""
    return f'fun {name}() = check("{expected}")\n'


def calling(name, called):
    return f"class {name} {{\n    @Test fun t() {{ {called}() }}\n}}\n"


class FakeGradle(unittest.TestCase):
    """A checkout and a Gradle that only looks for texts in the shipped code."""

    @classmethod
    def setUpClass(cls):
        directory = Folder()
        cls.addClassCleanup(directory.cleanup)
        cls.template = Path(directory.name) / "template"
        cls.template.mkdir()
        cls("prepare").prepare(cls.template)

    def setUp(self):
        directory = Folder()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve() / "checkout"
        shutil.copytree(self.template, self.root)
        self.runs = []

    def prepare(self, root):
        self.root = root
        self.git("init", "-q", "-b", "base")
        for setting in ("commit.gpgsign=false", "gc.auto=0", "maintenance.auto=false", "core.fsync=none"):
            self.git("config", *setting.split("="))
        self.write({"modules/local/build.gradle.kts": "", "modules/sync/build.gradle.kts": "", "neriguard.toml": SETTINGS, ".gitignore": "build/\nout.json\n", CODE: "next = wrong\nkeep = yes\n",
                    TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes")})
        self.commit()
        self.git("checkout", "-qb", "change")

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.org", *arguments],
                              check=True, capture_output=True, text=True).stdout

    def write(self, files):
        for path, text in files.items():
            target = self.root / path
            if text is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def gradle(self, command, root, log, timeout):
        """Stands in for Gradle: a test passes when the source of this moment contains the text it checks."""
        selected = {}
        for option, value in zip(command[2:], command[3:] + [""]):
            if option.endswith(":testDebugUnitTest"):
                module = option.removesuffix(":testDebugUnitTest")
                selected[module] = []
            elif option == "--tests":
                selected[module].append(value)
        self.runs.append(selected)
        shipped = {path: path.read_text(encoding="utf-8") for path in (*sorted((root / CODE).parent.glob("*.kt")), root / VERSIONS, root / "gradlew") if path.is_file()}
        code = "".join(shipped.values())
        output, failed = "", False
        # "calls x" in the shipped code does not compile without a function x
        for path, text in shipped.items():
            output += "".join(f"e: file://{path}:{number}:9 Unresolved reference '{name}'.\n" for number, line in enumerate(text.split("\n"), 1)
                              for name in re.findall(r"calls (\w+)", line) if f"fun {name}(" not in code)
        if output:
            return 1, output, 0.1
        for module, names in selected.items():
            directory = root / "modules" / module[1:]
            sources = {path: path.read_text(encoding="utf-8") for path in sorted((directory / "src/test/java").glob("*.*"))}
            helpers = re.findall(r"helper (\w+)", "".join(sources.values()))
            broken = [path for path, text in sources.items()
                      if any(name not in code and name not in helpers for name in re.findall(r"uses (\w+)", text))
                      or any(helpers.count(name) > 1 for name in re.findall(r"helper (\w+)", text))]
            if broken:
                output += "".join(f"e: file://{path}:3:5 Unresolved reference 'x'.\n" for path in broken)
                failed = True
                continue
            reports = directory / "build/test-results/testDebugUnitTest"
            reports.mkdir(parents=True, exist_ok=True)
            shared = dict(re.findall(r'^fun (\w+)\(\) = check\("([^"]+)"\)', "\n".join(
                path.read_text(encoding="utf-8") for path in sorted(root.glob("modules/*/src/test*/java/*.kt"))), re.MULTILINE))
            for name in names:
                file, whole = next((path.name, text) for path, text in sources.items() if f"class {name} " in text)
                source = whole.split(f"class {name} ")[1].split("\nclass ")[0]
                cases = []
                for test, text, called in re.findall(r'(?:fun|void) (\w+)\(\) \{ (?:check\("([^"]+)"\)|(\w+)\(\))', source):
                    text = text or shared[called]
                    failed |= text not in code
                    line = whole.count("\n", 0, whole.find(f'check("{text}")')) + 1
                    problem = "" if text in code else f'<failure message="missing {text}" type="AssertionError">at {name}.{test}({file}:{line})</failure>'
                    cases.append(f'<testcase classname="{name}" name="{test}">{problem}</testcase>')
                if "DyingTest" in name:
                    # The test process dies on the way: no report, or half of one, and Gradle fails
                    failed = True
                    (reports / "TEST-half.xml").write_text("<testsuite><testcase", encoding="utf-8")
                    continue
                # Gradle shortens long file names; only the report has the full class name
                (reports / f"TEST-{name[:3]}-Q0O{len(name)}.xml").write_text(f"<testsuite>{''.join(cases)}</testsuite>", encoding="utf-8")
        return int(failed), output, 0.1

    def base(self, files):
        """Change the version that the pull request starts from."""
        self.git("checkout", "-q", "base")
        self.write(files)
        self.commit()
        self.git("branch", "-f", "change")
        self.git("checkout", "-q", "change")

    def main(self, *more, start=None):
        """Run the command with the fake Gradle; return its exit code and keep what it printed."""
        with redirect_stdout(io.StringIO()) as printed, redirect_stderr(printed), patch.object(gradle, "execute", start or self.gradle), \
                patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": ""}):
            code = cli.main(["verify", "--root", str(self.root), "--base", "base", *more])
        self.printed = printed.getvalue()
        return code

    def judge(self, title, files, *more, start=None):
        self.write(files)
        self.commit()
        output = self.root / "out.json"
        code = self.main("--title", title, "--json", str(output), *more, start=start)
        self.assertEqual("", self.git("status", "--porcelain"), "the checkout was not put back")
        self.document = json.loads(output.read_text(encoding="utf-8"))
        return code, [finding["title"] for finding in self.document["evidence"]]


class GradleTest(FakeGradle):
    def test_a_fix_is_covered_when_its_test_fails_on_the_old_code(self):
        code, found = self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n",
                                                    TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.assertEqual((0, ["Covered"]), (code, found))
        self.assertIn("- **NewTest** (1)\n  - `t0: missing next = right`", self.printed)

    def test_a_fix_whose_test_also_passes_on_the_old_code_is_stopped(self):
        files = {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "keep = yes")}
        self.assertEqual((1, ["The changed tests also pass without the change"]), self.judge("fix: next song", files))

    def test_a_test_that_only_searches_the_source_proves_nothing(self):
        search = kotlin_test("NewTest", "next = right").replace(" }", f'; assertTrue("right" in File("{CODE}").readText()) }}', 1)
        code, found = self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": search})
        self.assertEqual((0, ["Only the wording of the source is checked"], "text-only"), (code, found, self.document["regression_proof"]))

    def test_a_test_that_also_searches_the_source_proves_what_its_failure_is_about(self):
        body = f"class NewTest {{\n    @Test fun t() {{ check(\"next = right\")\n        play()\n        val source = File(\"{CODE}\").readText()\n        assertTrue(\"right\" in source)\n    }}\n}}\n"
        cases = {"the result": (body, "proven"), "the text": (body.replace('check("next = right")', 'assertTrue(source.contains(check("next = right")))').replace("t() { assert", "t() { check(\"next = right\"); assert"), "text-only")}
        for name, (test, proof) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.base({CODE: "next = wrong\nkeep = yes\nfun play() {}\n"})
                self.judge("fix: next song", {CODE: "next = right\nkeep = yes\nfun play() {}\n", TESTS + "NewTest.kt": test})
                self.assertEqual(proof, self.document["regression_proof"])

    def test_the_same_test_does_not_stop_a_feature(self):
        files = {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "keep = yes")}
        self.assertEqual(0, self.judge("feat: next song", files)[0])

    def test_a_test_that_only_compiles_with_the_new_code_proves_nothing_but_does_not_fail(self):
        code, found = self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\nfun newHelper\n",
            TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right") + "// uses newHelper\n"})
        self.assertEqual((0, ["Not provable with these tests"]), (code, found))

    def test_tests_that_do_compile_still_run_next_to_one_that_does_not(self):
        code, found = self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\nfun newHelper\n",
            TESTS + "HelperTest.kt": kotlin_test("HelperTest", "next = right") + "// uses newHelper\n",
            TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        # The proof may come from a side effect of the change, so the report names the test that nobody has seen fail
        self.assertEqual((0, ["Covered", "New tests without a result on the old code"]), (code, found))
        self.assertEqual("proven", self.document["regression_proof"])
        self.assertEqual([TESTS + "HelperTest.kt"], self.document["evidence"][1]["tests"])
        self.assertEqual([{":local": ["HelperTest", "NewTest"]}, {":local": ["NewTest"]}], self.runs[:2])

    def test_a_passing_test_says_nothing_while_another_one_does_not_compile(self):
        code, found = self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\nfun newHelper\n",
            TESTS + "HelperTest.kt": kotlin_test("HelperTest", "next = right") + "// uses newHelper\n",
            TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes", "keep = yes")})
        self.assertEqual((0, ["Not provable with these tests"]), (code, found))
        self.assertIn("HelperTest", self.printed)

    def test_a_refactor_that_changes_an_expected_result_is_stopped(self):
        files = {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = no")}
        code, found = self.judge("refactor: tidy up", files)
        self.assertEqual((1, ["Covered", "Behavior that changed"]), (code, found))
        self.assertIn("A refactor must not change behavior.", self.printed)

    def test_a_feature_only_lists_the_behavior_it_changed(self):
        files = {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = no")}
        self.assertEqual((0, ["Covered", "Behavior that changed"]), self.judge("feat: keep less", files))

    def test_deleting_a_test_that_the_change_broke_is_stopped(self):
        code, found = self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": None})
        self.assertEqual((1, ["Deleted tests that would fail now"]), (code, found))

    def test_deleting_one_test_of_a_class_is_stopped_too(self):
        self.base({TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes", "next = wrong")})
        files = {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt":
                 kotlin_test("OldTest", "keep = yes", "next = wrong").replace('    @Test fun t0() { check("keep = yes") }\n', "")}
        self.assertEqual((1, ["The changed tests also pass without the change", "Deleted tests that would fail now"]),
                         (lambda code, found: (code, found))(*self.judge("perf: keep less", files)))
        self.assertIn("t0: missing keep = yes", self.printed)

    def test_a_helper_that_moves_to_a_new_file_does_not_keep_the_old_tests_from_running(self):
        self.base({TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes") + "// helper expected\n"})
        code, found = self.judge("refactor: tidy up", {CODE: "next = wrong\nkeep = no\n", TESTS + "Helper.kt": "// helper expected\n",
                                                       TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = no")})
        self.assertEqual((1, True), (code, "Behavior that changed" in found))

    def test_a_new_test_that_needs_a_changed_helper_does_not_keep_the_old_tests_from_running(self):
        self.base({TESTS + "Helper.kt": "// helper expected\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes") + "// uses expected\n"})
        code, found = self.judge("refactor: tidy up", {
            CODE: "next = wrong\nkeep = no\n", TESTS + "Helper.kt": "// helper replacement\n",
            TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = no") + "// uses replacement\n",
            TESTS + "NewTest.kt": kotlin_test("NewTest", "next = wrong") + "// uses replacement\n"})
        self.assertEqual((1, True), (code, "Behavior that changed" in found))

    def test_an_old_test_that_does_not_compile_is_listed_and_the_others_still_run(self):
        self.base({CODE: "next = wrong\nkeep = yes\nfun oldName\n", TESTS + "NameTest.kt": kotlin_test("NameTest", "keep = yes") + "// uses oldName\n"})
        code, found = self.judge("refactor: rename", {
            CODE: "next = wrong\nkeep = yes\nfun newName\n", TESTS + "NameHelper.kt": "// helper shared\n",
            TESTS + "NameTest.kt": kotlin_test("NameTest", "keep = yes") + "// uses newName uses shared\n",
            TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes", "next = wrong")})
        self.assertEqual((0, True), (code, "The old tests could not all be compared" in found))
        self.assertIn("NameTest.kt", self.printed)
        self.assertEqual({":local": ["OldTest"]}, self.runs[-1])

    def test_failures_count_although_another_module_does_not_compile(self):
        other = "modules/sync/src/test/java/"
        self.base({CODE: "next = wrong\nkeep = yes\nfun oldName\n", other + "Helper.kt": "// uses oldName\n",
                   other + "SyncTest.kt": kotlin_test("SyncTest", "keep = yes")})
        code, found = self.judge("refactor: tidy up", {
            CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = no"),
            other + "SyncTest.kt": kotlin_test("SyncTest", "keep = no")})
        self.assertEqual(1, code)
        self.assertEqual(["The old tests could not all be compared", "Behavior that changed"], found[-2:])

    def test_a_deleted_test_is_found_by_its_class_and_not_by_its_file(self):
        self.base({TESTS + "OldTest.kt": None, TESTS + "Checks.kt": kotlin_test("QueueTest", "keep = yes")})
        self.assertEqual((1, ["Deleted tests that would fail now"]),
                         self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "Checks.kt": None}))

    def test_a_test_with_the_name_of_a_deleted_one_is_not_taken_for_it(self):
        self.base({TESTS + "OldTest.kt": kotlin_test("OldTest", "next = wrong") + kotlin_test("KeepTest", "keep = yes")})
        code, found = self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": kotlin_test("KeepTest", "keep = no")})
        self.assertEqual((0, ["Covered", "Behavior that changed"]), (code, found))

    def test_a_deleted_test_is_not_mistaken_for_one_of_another_module(self):
        other = "modules/sync/src/test/java/"
        self.base({TESTS + "OldTest.kt": kotlin_test("SameTest", "next = wrong"), other + "SameTest.kt": kotlin_test("SameTest", "keep = yes")})
        code, found = self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": None,
                                                     other + "SameTest.kt": kotlin_test("SameTest", "keep = no")})
        self.assertEqual((0, ["Covered", "Behavior that changed"]), (code, found))

    def test_a_deleted_test_is_not_excused_by_one_of_another_module(self):
        other = "modules/sync/src/test/java/"
        self.base({TESTS + "OldTest.kt": kotlin_test("SameTest", "keep = yes"), other + "SameTest.kt": kotlin_test("SameTest", "next = ")})
        code, found = self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": None,
                                                     other + "SameTest.kt": kotlin_test("SameTest", "next = wrong")})
        self.assertEqual((1, True), (code, "Deleted tests that would fail now" in found))

    def test_a_deleted_java_test_is_found_too(self):
        java = "class JavaTest {\n    @Test\n    public void keeps() { check(\"keep = yes\"); }\n%s}\n"
        self.base({TESTS + "JavaTest.java": java % "    @Test public void next() throws Exception { }\n"})
        code, found = self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "JavaTest.java": (
            "class JavaTest {\n    @Test public void next() throws Exception { }\n}\n")})
        self.assertEqual((1, True), (code, "Deleted tests that would fail now" in found))

    def test_the_tests_that_use_a_changed_helper_are_compared(self):
        self.base({TESTS + "Helper.kt": helper("expectSong", "keep = yes"), TESTS + "OldTest.kt": calling("OldTest", "expectSong")})
        self.assertEqual((1, ["Covered", "Behavior that changed"]), self.judge("refactor: tidy up", {
            CODE: "next = wrong\nkeep = no\n", TESTS + "Helper.kt": helper("expectSong", "keep = no")}))

    def test_a_fix_is_not_covered_by_a_helper_whose_tests_also_pass_without_it(self):
        self.base({TESTS + "Helper.kt": helper("expectSong", "keep = yes"), TESTS + "OldTest.kt": calling("OldTest", "expectSong")})
        self.assertEqual((1, ["The changed tests also pass without the change"]), self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\n", TESTS + "Helper.kt": helper("expectSong", "keep = yes") + "// same\n"}))

    def test_helpers_reach_tests_through_other_helpers_and_other_modules(self):
        fixture = "modules/local/src/testFixtures/java/Fixture.kt"
        self.base({fixture: helper("expectSong", "keep = yes"), TESTS + "OldTest.kt": calling("OldTest", "expectSong"),
                   "modules/sync/build.gradle.kts": 'testImplementation(testFixtures(project(":local")))\n',
                   "modules/sync/src/test/java/Wrapper.kt": "// expectSong\nclass Wrapper\n",
                   "modules/sync/src/test/java/SyncTest.kt": calling("SyncTest", "expectSong"),
                   "modules/sync/src/test/java/WrapperTest.kt": kotlin_test("WrapperTest", "keep = ") + "// Wrapper\n",
                   "modules/sync/src/test/java/PlainTest.kt": kotlin_test("PlainTest", "keep = ")})
        self.write({CODE: "next = wrong\nkeep = no\n", fixture: helper("expectSong", "keep = no")})
        self.assertEqual((1, ["Covered", "Behavior that changed"]), self.judge("refactor: tidy up", {}))
        self.assertEqual({":local": ["OldTest"], ":sync": ["SyncTest", "WrapperTest"]}, self.runs[0])

    def test_the_tests_that_read_a_changed_test_file_are_compared(self):
        songs = "modules/local/src/test/resources/songs.json"
        self.base({songs: "[]\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes") + '// read("songs.json")\n'})
        self.judge("feat: more songs", {CODE: "next = right\nkeep = yes\n", songs: "[1]\n"})
        self.assertEqual([{":local": ["OldTest"]}] * 2, self.runs)

    def test_a_helper_that_does_not_fit_the_other_code_leaves_its_tests_out(self):
        self.base({TESTS + "Helper.kt": helper("expectSong", "keep = yes"), TESTS + "OldTest.kt": calling("OldTest", "expectSong")})
        code, found = self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\nfun newName\n", TESTS + "Helper.kt": helper("expectSong", "next = right") + "// uses newName\n"})
        self.assertEqual((0, ["Not provable with these tests"]), (code, found))
        self.assertIn("Helper.kt", self.printed)

    def test_too_many_users_of_a_helper_are_cut_and_mentioned(self):
        self.base({TESTS + "Helper.kt": helper("expectSong", "keep = yes"),
                   **{TESTS + f"A{number}Test.kt": calling(f"A{number}Test", "expectSong") for number in range(3)}})
        with patch.object(gradle, "HELPER_LIMIT", 2):
            code, found = self.judge("fix: next song", {
                CODE: "next = right\nkeep = yes\n", TESTS + "Helper.kt": helper("expectSong", "keep = yes") + "// same\n"})
        self.assertEqual((0, ["Not provable with these tests", "The old tests could not all be compared"]), (code, found))
        self.assertIn("1 more tests use a changed test helper", self.printed)

    def failures(self, kind, frame, name="t"):
        """Let Gradle run one test that fails with this error at this place, and return what counts as failed and what as unusable."""
        report = f"""<testsuite><testcase classname="org.example.QueueTest" name="{name}"><failure type="{kind}"
            message="org.example.Gone">{kind}: org.example.Gone
	at java.base/java.lang.Class.forName(Class.java:375)
	at {frame}
	at org.example.QueueTest.t(QueueTest.kt:9)</failure></testcase></testsuite>"""

        def fails(command, folder, log, timeout):
            self.write({RESULTS + "/TEST-a.xml": report})
            return 1, "", 0.1

        tool = gradle.Gradle(Runner("gradle", project_root="modules", task="testDebugUnitTest"), self.root, self.root / "build", Config(), {"modules/local/build.gradle.kts"})
        with patch.object(gradle, "execute", fails):
            results = tool.run({":local": ["org.example.QueueTest"]}, {"QueueTest.kt", "Reflection.kt"}).results
        return [one.id for one in results if one.status == "failed"], [one.id for one in results if one.status == "unusable"]

    def test_missing_code_counts_as_a_failure_unless_the_test_itself_looked_it_up_by_name(self):
        name = "org.example.QueueTest.t"
        for kind in ("java.lang.ClassNotFoundException", "java.lang.NoSuchMethodException", "java.lang.NoClassDefFoundError"):
            with self.subTest(kind):
                self.assertEqual(([name], []), self.failures(kind, "org.example.Queue.start(Queue.kt:12)"))
                self.assertEqual(([], [name]), self.failures(kind, "org.example.QueueTest.t with spaces(QueueTest.kt:8)"))
                self.assertEqual(([], [name]), self.failures(kind, "org.example.ReflectionKt.open(Reflection.kt:3)"))
        self.assertEqual(([], ["org.example.QueueTest.initializationError"]),
                         self.failures("java.lang.Exception", "org.example.Queue.start(Queue.kt:12)", "initializationError"))

    def broken_off(self, number, code, output):
        """Return a Gradle whose run of this number ends without any report."""
        def start(command, root, log, timeout):
            result = self.gradle(command, root, log, timeout)
            if len(self.runs) != number:
                return result
            for report in root.glob("modules/*/" + RESULTS.partition("/local/")[2] + "/*.xml"):
                report.unlink()
            return code, output, 0.1
        return start

    def test_a_run_that_broke_off_is_no_pass(self):
        failed = "\n* What went wrong:\n%s\n\n* Try:\n> Run with --scan\n"
        offline = failed % "Could not resolve org.example:a:1.\n  > Could not GET 'https://repo.example.org/a-1.pom'.\n     > Connect to repo.example.org:443 failed: Connection refused"
        worker = failed % "Execution failed for task ':local:testDebugUnitTest'.\n> Process 'Gradle Test Executor 1' finished with non-zero exit value %d"
        # The first run is the new test on the old code, the second the new test on the new code, the third the old test on the new code
        cases = {
            "no network for the old code": (1, 1, offline, 2, "interrupted"),
            "no network for the second look": (2, 1, offline, 2, "interrupted"),
            "no network for the old tests": (3, 1, offline, 2, "proven"),
            "killed": (1, -9, "", 2, "interrupted"),
            "killed below a shell": (1, 137, "", 2, "interrupted"),
            "a killed test process": (1, 1, worker % 137, 2, "interrupted"),
            "a full disk": (1, 1, failed % "java.io.IOException: No space left on device", 2, "interrupted"),
            "no memory": (3, 1, failed % "Execution failed for task ':local:compileDebugKotlin'.\n> Java heap space", 2, "proven"),
            "a lost daemon": (1, 1, "Gradle build daemon disappeared unexpectedly (it may have been killed or may have crashed)\n", 2, "interrupted"),
            "no Gradle at all": (1, 127, "gradlew could not be started: no such file", 2, "interrupted"),
            # The old code may be what hangs or crashes: that is an error to fix
            "the new test hangs on the old code": (1, 124, "", 0, "unprovable"),
            "the new test crashes the old code": (1, 1, worker % 134, 0, "unprovable"),
            "the new test hangs on its own code": (2, 124, "", 2, "interrupted"),
            "an old test crashes the new code": (3, 1, worker % 139, 2, "proven"),
            # None of these comes from outside
            "a test ends the process": (1, 1, worker % 1, 0, "unprovable"),
            "a file that nobody has any more": (1, 1, failed % "Could not resolve org.example:a:1.\n  > Could not GET 'https://repo.example.org/a-1.pom'. Received status code 404 from server: Not Found", 0, "unprovable"),
            "a test that prints a network error": (1, 1, "java.net.UnknownHostException: api.example.org\n" + failed % "Execution failed for task ':local:testDebugUnitTest'.\n> There were failing tests", 0, "unprovable"),
        }
        for name, (number, status, output, code, proof) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.write({TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes") + "// more\n"})
                found = self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")},
                                   start=self.broken_off(number, status, output))
                kinds = [one["kind"] for one in self.document["evidence"]]
                self.assertEqual((code, proof, code == 2), (found[0], self.document["regression_proof"], "interrupted" in kinds))
                if code == 2:
                    self.assertFalse({"unprovable", "incomparable"} & set(kinds))
                    self.assertTrue(self.document["runs"][number - 1]["interrupted"])

    def test_a_refactoring_answers_for_every_old_test_that_fails(self):
        for title, code in (("refactor: next song", 1), ("feat: next song", 0)):
            with self.subTest(title):
                self.setUp()
                # The second run of the failed test, on the old code, gives no result
                found = self.judge(title, {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = no")},
                                   start=self.broken_off(4, 1, "\n* What went wrong:\nThe build script of the old version does not fit\n"))
                self.assertEqual((code, "unconfirmed" in [one["kind"] for one in self.document["evidence"]]), (found[0], title.startswith("refactor")))
        # A test that fails on both sides is known to be no fault of the refactoring
        self.setUp()
        self.base({TESTS + "OldTest.kt": kotlin_test("OldTest", "gone")})
        self.assertEqual((0, ["The changed tests also pass without the change", "Old tests that already failed before"]),
                         self.judge("refactor: next song", {CODE: "next = wrong\nkeep = yes\nmore\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes")}))

    def test_only_a_new_or_edited_test_for_a_device_leaves_a_fix_open(self):
        device = "app/src/androidTest/java/PlayTest.kt"
        play = "import org.junit.Test\nimport shop.play\n\nclass PlayTest {\n    @Test\n    fun plays() {\n        assertEquals(1, play(2, 3))\n    }\n\n    @Test\n    fun stops() {\n        assertEquals(0, stop())\n    }\n}\n"
        cases = {
            "another import": (play, play.replace("import shop.play", "import shop.audio.play"), "refuted"),
            "another layout and a comment": (play, play.replace("play(2, 3)", "play(\n            2,\n            3,\n        )").replace("    @Test\n    fun stops", "    // Later\n    @Test\n    fun stops"), "refuted"),
            "one test less": (play, play.replace("    @Test\n    fun stops() {\n        assertEquals(0, stop())\n    }\n", ""), "refuted"),
            "the file is gone": (play, None, "refuted"),
            "another result": (play, play.replace("assertEquals(1", "assertEquals(2"), "unprovable"),
            "another text": (play.replace("stop()", 'stop("a b")'), play.replace("stop()", 'stop("a  b")'), "unprovable"),
            "another helper": (play + "\nfun stop() = 1\n", play + "\nfun stop() = 0\n", "unprovable"),
            "a new test": (play, play.replace("}\n}\n", "}\n\n    @Test\n    fun waits() {\n        assertEquals(1, wait())\n    }\n}\n"), "unprovable"),
        }
        for name, (before, after, proof) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.base({device: before})
                code, _ = self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", device: after, TESTS + "NewTest.kt": kotlin_test("NewTest", "keep = yes")})
                self.assertEqual((int(proof == "refuted"), proof), (code, self.document["regression_proof"]))

    def test_the_old_wrapper_scripts_come_back_with_the_old_build(self):
        self.base({"gradlew": "wrapper = old\n", TESTS + "WrapperTest.kt": kotlin_test("WrapperTest", "wrapper = old")})
        code, found = self.judge("refactor: next song", {CODE: "next = right\nkeep = yes\n", "gradlew": "wrapper = new\n", TESTS + "WrapperTest.kt": kotlin_test("WrapperTest", "wrapper = new")})
        self.assertEqual((1, True, False), (code, "Behavior that changed" in found, "Old tests that already failed before" in found))

    def test_a_fix_in_a_library_version_is_measured_against_the_old_version(self):
        self.base({VERSIONS: "sound = off\n"})
        self.assertEqual((0, ["Covered"]), self.judge("fix: silent playback", {
            CODE: "next = wrong\nkeep = yes\n// uses the new version\n", VERSIONS: "sound = on\n",
            TESTS + "NewTest.kt": kotlin_test("NewTest", "sound = on")}))

    def test_a_changed_version_does_not_excuse_a_test_that_proves_nothing(self):
        self.base({VERSIONS: "sound = off\n"})
        self.assertEqual((1, ["The changed tests also pass without the change"]), self.judge("fix: silent playback", {
            CODE: "next = right\nkeep = yes\n", VERSIONS: "sound = on\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "keep = yes")}))

    def test_a_fix_next_to_a_moved_submodule_cannot_be_judged(self):
        (self.root / "third-party/core").mkdir(parents=True)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.git('rev-parse', 'HEAD').strip()},third-party/core")
        self.assertEqual((0, ["Not provable with these tests"]), self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "keep = yes")}))
        self.assertIn("third-party/core", self.printed)

    @unittest.skipIf(os.name == "nt", "Windows needs a special right to create links")
    def test_nothing_is_written_through_a_link(self):
        resources = "modules/local/src/test/resources/"
        self.base({resources + "data.txt": "old\n", resources + "songs/a.txt": "old\n"})
        draft = self.root / "build/draft.txt"
        self.write({"build/draft.txt": "my draft\n", "build/songs/a.txt": "my song\n", resources + "data.txt": None, resources + "songs/a.txt": None})
        (self.root / resources / "songs").rmdir()
        (self.root / resources / "data.txt").symlink_to(draft)
        (self.root / resources / "songs").symlink_to(self.root / "build/songs")
        self.judge("feat: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.assertEqual("my draft\n", draft.read_text(encoding="utf-8"))
        self.assertEqual("my song\n", (self.root / "build/songs/a.txt").read_text(encoding="utf-8"))
        self.assertTrue((self.root / resources / "songs").is_symlink())

    @unittest.skipIf(os.name == "nt", "Windows has no such file mode")
    def test_a_new_program_stays_executable(self):
        program = self.root / "modules/local/src/main/tool.sh"
        self.write({"modules/local/src/main/tool.sh": "true\n"})
        program.chmod(0o755)
        self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.assertTrue(program.stat().st_mode & 0o100)

    @unittest.skipIf(os.name == "nt", "Windows needs a special right to create links")
    def test_a_link_that_git_does_not_know_is_left_alone(self):
        path = "modules/local/src/test/resources/songs/a.txt"
        self.base({path: "old\n"})
        self.write({path: None, CODE: "next = right\n"})
        self.commit()
        (self.root / path).parent.rmdir()
        self.write({"build/songs/other.txt": "mine\n"})
        (self.root / path).parent.symlink_to(self.root / "build/songs")
        self.assertEqual(2, self.main())
        self.assertIn("songs", self.printed)
        self.assertTrue((self.root / path).parent.is_symlink())

    def test_a_dead_test_process_proves_nothing(self):
        files = {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "keep = yes"),
                 TESTS + "DyingTest.kt": kotlin_test("DyingTest", "next = right")}
        self.assertEqual((0, ["Not provable with these tests"]), self.judge("fix: next song", files))
        self.assertIn("1 test classes gave no result, for example DyingTest", self.printed)

    def test_binary_test_files_are_swapped_but_not_read(self):
        target = self.root / "modules/local/src/test/resources/base.zip"
        target.parent.mkdir(parents=True)
        target.write_bytes(bytes(range(256)))
        code, found = self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n",
                                                    TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.assertEqual((0, ["Covered"]), (code, found))
        self.assertEqual(bytes(range(256)), target.read_bytes())

    def test_a_failure_with_an_old_helper_proves_nothing(self):
        # The new helper does not compile with the old code; with the old one the test fails whatever the code does
        self.base({TESTS + "Helper.kt": helper("expectSong", "keep = never"), TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes")})
        code, found = self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\nfun newName\n", TESTS + "Helper.kt": helper("expectSong", "keep = yes") + "// uses newName\n", TESTS + "NewTest.kt": calling("NewTest", "expectSong")})
        self.assertEqual((0, ["Not provable with these tests"], "unprovable"), (code, found, self.document["regression_proof"]))
        self.assertIn("ran with the old version of", self.printed)

    def test_a_build_in_a_folder_of_its_own_is_found(self):
        for root, module in (("backend", "backend"), ("backend", "backend/shop")):
            with self.subTest(module):
                tool = gradle.Gradle(Runner("gradle", root=root), self.root, self.root, Config(), {f"{module}/build.gradle", f"{module}/src/test/java/ATest.java"})
                self.assertEqual({"" if module == root else ":shop": module}, tool.modules)
                self.assertEqual("" if module == root else ":shop", tool.module_of(f"{module}/src/test/java/ATest.java"))

    def test_only_reports_are_cleared_before_a_run(self):
        self.write({RESULTS + "/TEST-old.xml": "<testsuite><testcase classname='NewTest' name='t0'/></testsuite>", RESULTS + "/notes.txt": "mine\n"})
        self.assertEqual((0, ["Covered"]), self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")}))
        self.assertEqual("mine\n", (self.root / RESULTS / "notes.txt").read_text(encoding="utf-8"))

    def test_a_folder_at_the_place_of_a_deleted_file_is_never_cleared(self):
        catalog = "modules/local/src/test/resources/catalog"
        self.base({catalog: "old\n"})
        self.write({catalog: None, CODE: "next = right\n"})
        self.commit()
        self.write({catalog + "/draft.json": "mine\n"})
        self.assertEqual(2, self.main())
        self.assertIn("catalog/draft.json", self.printed)
        self.assertEqual("mine\n", (self.root / catalog / "draft.json").read_text(encoding="utf-8"))

    def test_a_file_at_the_place_of_a_deleted_folder_is_never_replaced(self):
        songs = "modules/local/src/test/resources/songs"
        self.base({songs + "/a.txt": "old\n"})
        self.write({songs + "/a.txt": None, CODE: "next = right\n"})
        self.commit()
        (self.root / songs).rmdir()
        self.write({songs: "mine\n"})
        self.assertEqual(2, self.main())
        self.assertEqual("mine\n", (self.root / songs).read_text(encoding="utf-8"))

    def test_a_file_that_becomes_a_folder_is_swapped_and_put_back(self):
        songs = "modules/local/src/test/resources/songs"
        self.base({songs: "old\n"})
        self.write({songs: None})
        self.assertEqual((0, ["Covered"]), self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\n", songs + "/a.txt": "new\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")}))
        self.assertEqual("new\n", (self.root / songs / "a.txt").read_text(encoding="utf-8"))

    @unittest.skipIf(os.name == "nt", "Windows needs a special right to create links")
    def test_nothing_behind_an_old_link_is_deleted(self):
        data = "modules/local/src/test/resources/data"
        outside = self.root.parent / "outside"
        outside.mkdir()
        (outside / "a.txt").write_text("mine\n", encoding="utf-8")
        self.git("checkout", "-q", "base")
        (self.root / data).parent.mkdir(parents=True)
        (self.root / data).symlink_to(outside)
        self.commit()
        self.git("branch", "-f", "change")
        self.git("checkout", "-q", "change")
        (self.root / data).unlink()
        # The old test fails now, so the old files are put in place twice
        self.assertEqual(1, self.judge("refactor: tidy up", {CODE: "next = wrong\nkeep = no\n", data + "/a.txt": "new\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = no")})[0])
        self.assertEqual("mine\n", (outside / "a.txt").read_text(encoding="utf-8"))
        self.assertEqual("new\n", (self.root / data / "a.txt").read_text(encoding="utf-8"))

    def test_what_somebody_saves_while_the_tests_run_is_kept(self):
        mine = kotlin_test("NewTest", "next = right") + "// my new version\n"

        def start(*arguments):
            self.write({TESTS + "NewTest.kt": mine} if len(self.runs) == 1 else {})
            return self.gradle(*arguments)

        self.write({CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right"), TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = ")})
        self.commit()
        logs, output = self.root.parent / "logs", self.root.parent / "out.json"
        self.assertEqual(0, self.main("--title", "fix: next song", "--json", str(output), "--logs", str(logs), start=start))
        self.assertIn("NewTest.kt changed while the tests ran", self.printed)
        # Nobody knows which version the tests saw
        self.assertEqual("unprovable", json.loads(output.read_text(encoding="utf-8"))["regression_proof"])
        self.assertEqual(mine, (logs / "changed-while-running" / TESTS / "NewTest.kt").read_text(encoding="utf-8"))
        self.assertEqual("", self.git("status", "--porcelain"))

    def test_what_appears_in_a_folder_while_the_tests_run_is_kept(self):
        data = "modules/local/src/test/data"
        self.base({f"{data}/a.txt": "old\n"})
        (self.root / data / "a.txt").unlink()
        (self.root / data).rmdir()
        self.write({CODE: "next = right\nkeep = yes\n", data: "one file instead of a folder\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = ")})
        self.commit()

        def start(*arguments):
            if (self.root / data).is_dir():
                (self.root / data / "mine.txt").write_text("mine\n", encoding="utf-8")
            return self.gradle(*arguments)

        logs = self.root.parent / "logs"
        self.assertEqual(0, self.main("--logs", str(logs), start=start))
        self.assertEqual("one file instead of a folder\n", (self.root / data).read_text(encoding="utf-8"))
        self.assertEqual("mine\n", (logs / "changed-while-running" / data / "mine.txt").read_text(encoding="utf-8"))

    def test_a_file_at_the_place_of_a_folder_is_kept(self):
        data = "modules/local/src/test/data"
        self.write({CODE: "next = right\nkeep = yes\n", f"{data}/a.txt": "new\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = ")})
        self.commit()

        def start(*arguments):
            if not (self.root / data).exists():
                (self.root / data).write_text("mine\n", encoding="utf-8")
            return self.gradle(*arguments)

        logs = self.root.parent / "logs"
        self.assertEqual(0, self.main("--logs", str(logs), start=start))
        self.assertEqual("new\n", (self.root / data / "a.txt").read_text(encoding="utf-8"))
        self.assertEqual("mine\n", (logs / "changed-while-running" / data).read_text(encoding="utf-8"))

    def test_a_file_that_disappears_while_the_tests_run_leaves_the_proof_open(self):
        def start(*arguments):
            result = self.gradle(*arguments)
            if len(self.runs) == 1:
                (self.root / CODE).unlink()
            return result

        self.write({CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.commit()
        output = self.root.parent / "out.json"
        self.assertEqual(0, self.main("--title", "fix: next song", "--json", str(output), start=start))
        self.assertEqual("unprovable", json.loads(output.read_text(encoding="utf-8"))["regression_proof"])
        self.assertEqual("", self.git("status", "--porcelain"))

    def test_edits_that_git_was_told_to_ignore_are_never_overwritten(self):
        self.write({CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.commit()
        for option in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(option):
                self.git("update-index", option, CODE)
                self.write({CODE: "my draft\n"})
                self.assertEqual(2, self.main())
                self.assertIn(CODE, self.printed)
                self.assertEqual("my draft\n", (self.root / CODE).read_text(encoding="utf-8"))
                self.git("update-index", option.replace("--", "--no-"), CODE)

    def test_a_test_that_becomes_code_by_its_case_is_put_back(self):
        # On many machines both names are the same file, and only the second one is that of a test
        self.base({"Test_price.py": "a = 1\n"})
        self.git("mv", "Test_price.py", "middle.py")
        self.git("mv", "middle.py", "test_price.py")
        self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.assertEqual("a = 1\n", (self.root / "test_price.py").read_text(encoding="utf-8"))

    def test_a_file_that_differs_only_in_case_is_never_overwritten(self):
        if not (self.root / "NERIGUARD.toml").is_file():
            self.skipTest("upper and lower case are different files here")
        mine = self.root / TESTS / "OLDTEST.kt"
        self.write({CODE: "next = right\nkeep = yes\n", TESTS + "OldTest.kt": None, TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.commit()
        mine.write_text("my draft\n", encoding="utf-8")
        self.assertEqual(2, self.main())
        self.assertEqual("my draft\n", mine.read_text(encoding="utf-8"))

    def test_old_tests_with_the_new_version_of_a_helper_say_nothing(self):
        # The old helper needs a name that is gone, so the old test runs with the new one, which expects something else
        self.base({CODE: "next = wrong\nkeep = yes\nfun oldName\n", TESTS + "Helper.kt": helper("kept", "keep = yes") + "// uses oldName\n", TESTS + "OldTest.kt": calling("OldTest", "kept")})
        code, found = self.judge("refactor: rename", {CODE: "next = wrong\nkeep = yes\nfun newName\n", TESTS + "Helper.kt": helper("kept", "fun newName"), TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes")})
        self.assertNotIn("Behavior that changed", found)
        self.assertEqual(0, code)

    def test_a_helper_with_a_short_name_or_next_to_tests_says_nothing_either(self):
        # The old helper does not compile with the new code, and its new version expects something that the old test never asked for
        old = {CODE: "next = wrong\nkeep = yes\nfun oldName\n"}
        for name, files, changed in (
                ("a short name", {TESTS + "Helper.kt": helper("has", "keep = yes") + "// uses oldName\n"}, {TESTS + "Helper.kt": helper("has", "keep = never")}),
                ("next to a test", {TESTS + "MoreTest.kt": helper("has", "keep = yes") + "// uses oldName\n" + kotlin_test("MoreTest", "keep = ")},
                 {TESTS + "MoreTest.kt": helper("has", "keep = never") + kotlin_test("MoreTest", "keep = ")})):
            with self.subTest(name):
                self.setUp()
                self.base({**old, **files, TESTS + "OldTest.kt": calling("OldTest", "has")})
                code, found = self.judge("refactor: rename", {CODE: "next = wrong\nkeep = yes\nfun newName\n", **changed, TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes")})
                self.assertNotIn("Behavior that changed", found)
                self.assertEqual(0, code)

    def test_a_name_that_only_changes_its_case_is_not_in_the_way(self):
        self.assertEqual((0, ["Covered"]), self.judge("fix: next song", {
            CODE: "next = right\nkeep = yes\n", TESTS + "OldTest.kt": None, TESTS + "Oldtest.kt": kotlin_test("OldTest", "keep = yes"), TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")}))

    def test_a_new_file_at_the_place_of_a_deleted_one_is_never_overwritten(self):
        self.write({CODE: None, TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.commit()
        self.write({CODE: "my draft\n"})
        self.assertEqual(2, self.main())
        self.assertIn(CODE, self.printed)
        self.assertEqual("my draft\n", (self.root / CODE).read_text(encoding="utf-8"))

    def test_the_plan_says_whether_there_is_something_to_compare(self):
        def plan():
            self.assertEqual(0, self.main("--plan"))
            return self.printed.strip()

        self.write({CODE: "next = right\n"})
        self.commit()
        self.assertEqual("compare=false", plan())
        self.write({TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.commit()
        self.assertEqual("compare=true", plan())
        songs = "modules/local/src/test/resources/songs.json"
        self.base({songs: "[]\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes") + '// read("songs.json")\n'})
        self.write({CODE: "next = right\n", songs: "[1]\n"})
        self.commit()
        self.assertEqual("compare=true", plan())
        # The tests that used a deleted helper run as well, so its deletion is not "nothing to compare"
        self.base({CODE: "next = wrong\n", songs: "[2]\n"})
        self.write({CODE: "next = right\n", songs: None})
        self.commit()
        self.assertEqual("compare=true", plan())

    def test_changes_without_tests_or_without_code_need_no_run(self):
        self.assertEqual((0, []), self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n"}))
        self.assertEqual([], self.runs)

    def test_uncommitted_work_is_never_touched(self):
        self.write({CODE: "unsaved work\n"})
        self.assertEqual(2, self.main())
        self.assertEqual("unsaved work\n", (self.root / CODE).read_text(encoding="utf-8"))

    def test_the_checkout_is_put_back_when_the_check_is_stopped(self):
        def broken(*_):
            raise KeyboardInterrupt

        self.write({CODE: "next = right\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.commit()
        with self.assertRaises(KeyboardInterrupt):
            self.main(start=broken)
        self.assertEqual("next = right\n", (self.root / CODE).read_text(encoding="utf-8"))
        self.assertEqual("", self.git("status", "--porcelain"))

    def test_the_report_says_how_far_a_fix_is_proven(self):
        new = TESTS + "NewTest.kt"
        for proof, title, files in (("proven", "fix: next song", {CODE: "next = right\nkeep = yes\n", new: kotlin_test("NewTest", "next = right")}),
                                    ("refuted", "fix: next song", {CODE: "next = right\nkeep = yes\n// 2\n", new: kotlin_test("NewTest", "keep = yes")}),
                                    ("unprovable", "fix: next song", {CODE: "next = right\nkeep = yes\nfun newName\n", new: kotlin_test("NewTest", "next = right") + "// uses newName\n"}),
                                    ("no-test", "fix: next song", {CODE: "next = right\nkeep = yes\n// 4\n", new: None}),
                                    ("not-a-fix", "feat: next song", {CODE: "next = right\nkeep = yes\n// 5\n", new: kotlin_test("NewTest", "next = right")})):
            with self.subTest(proof):
                self.judge(title, files)
                self.assertEqual(proof, self.document["regression_proof"])

    def test_a_test_that_fails_with_the_fix_as_well_proves_nothing(self):
        code, found = self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = left")})
        self.assertEqual((0, ["Tests that fail with and without the change"], "unprovable"), (code, found, self.document["regression_proof"]))
        # Without the second run nobody knows
        self.write({CODE: "next = right\nkeep = yes\n// 2\n"})
        self.assertEqual((0, ["Covered"], "unconfirmed"), (*self.judge("fix: next song", {}, "--no-control"), self.document["regression_proof"]))
        self.assertIn("This run did not check whether they pass with it.", self.printed)

    def test_an_old_test_that_failed_before_is_not_blamed_on_the_change(self):
        self.base({TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes", "keep = never")})
        code, found = self.judge("refactor: tidy up", {CODE: "next = wrong\nkeep = yes\n// tidy\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes")})
        self.assertEqual((0, True), (code, "Old tests that already failed before" in found))
        self.assertNotIn("Behavior that changed", found)

    def test_deleted_tests_are_counted_with_what_they_say_now(self):
        self.base({TESTS + "OldTest.kt": kotlin_test("OldTest", "keep = yes", "next = wrong", "next = "),
                   TESTS + "OffTest.kt": kotlin_test("OffTest", "keep = yes").replace("@Test", "@Ignore @Test")})
        code, _ = self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": None, TESTS + "OffTest.kt": None})
        self.assertEqual(1, code)
        self.assertEqual({"tests": 3, "failed": ["OldTest.t0: missing keep = yes"], "passed": 2, "unclear": 0}, self.document["deleted_tests"])

    def test_without_a_second_run_nothing_is_stopped(self):
        code, found = self.judge("feat: keep less", {CODE: "next = wrong\nkeep = no\n", TESTS + "OldTest.kt": None}, "--no-control")
        self.assertEqual((0, ["Deleted tests that would fail now"]), (code, found))
        self.assertIn("This run did not check whether they passed on the old code.", self.printed)

    def test_a_class_without_a_report_leaves_the_proof_open(self):
        def start(command, *arguments):
            # Gradle ends well although it left a class out
            at = command.index("MissingTest") if "MissingTest" in command else 0
            return self.gradle(command[:at - 1] + command[at + 1:] if at else command, *arguments)

        self.write({CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "keep = yes"), TESTS + "MissingTest.kt": kotlin_test("MissingTest", "next = right")})
        self.commit()
        output = self.root.parent / "out.json"
        self.assertEqual(0, self.main("--title", "fix: next song", "--json", str(output), start=start))
        self.assertEqual("unprovable", json.loads(output.read_text(encoding="utf-8"))["regression_proof"])

    def test_the_report_lists_every_run(self):
        self.judge("fix: next song", {CODE: "next = right\nkeep = yes\n", TESTS + "NewTest.kt": kotlin_test("NewTest", "next = right")})
        self.assertEqual([("new tests on the old code", 0, 1), ("new tests on the new code", 1, 0)],
                         [(run["experiment"], run["passed"], run["failed"]) for run in self.document["runs"]])
        self.assertIn("| new tests on the old code | gradle | 0 | 1 | 0 | 0 |", report.markdown([self.document]))


# A test tool of a made-up language: a test is a line "test NAME needs TEXT", and it passes when code.txt contains the text.
# "skip NAME until TEXT" skips a test, and a file with "crash until TEXT" cannot even be loaded without it
TOOL = """import pathlib, sys
report, *files = sys.argv[1:]
code = pathlib.Path("src/code.txt").read_text() + (pathlib.Path("installed.txt").read_text() if pathlib.Path("installed.txt").is_file() else "")
cases, crashed = [], False
for file in files:
    lines = pathlib.Path(file).read_text().splitlines()
    if any(line.startswith("crash until ") and line[12:] not in code for line in lines):
        crashed = True
        continue
    for line in lines:
        if line.startswith("skip "):
            name, text = line[5:].split(" until ")
            cases.append(f'<testcase classname="{file}" name="{name}" file="{file}">{"" if text in code else "<skipped/>"}</testcase>')
        if line.startswith("test "):
            name, text = line[5:].split(" needs ")
            kind = "TypeError: x is not a function" if text.startswith("function ") else "expected"
            problem = "" if text in code else f'<failure message="{kind} {text}">at run ({file}:1:1)</failure>'
            cases.append(f'<testcase classname="{file}" name="{name}" file="{file}">{problem}</testcase>')
pathlib.Path(report).parent.mkdir(exist_ok=True)
pathlib.Path(report).write_text(f"<testsuite>{''.join(cases)}</testsuite>")
sys.exit(crashed)
"""
PYTEST_CODE = "shop/price.py"
PYTEST_TEST = "tests/test_price.py"


class CommandTest(unittest.TestCase):
    def test_a_command_that_takes_too_long_ends_with_everything_it_started(self):
        directory = Folder()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "child.py").write_text("import time\nfor _ in range(600):\n    with open('ticks', 'a') as file:\n        file.write('.')\n    time.sleep(0.05)\n", encoding="utf-8")
        (root / "tool.py").write_text("import subprocess, sys\nsubprocess.run([sys.executable, 'child.py'])\n", encoding="utf-8")
        code, said, _ = execute([sys.executable, "tool.py"], root, root / "logs/tool.log", 3)
        self.assertEqual((STOPPED, "\nstopped after 3 seconds\n"), (code, said))
        ticks = (root / "ticks").stat().st_size
        self.assertGreater(ticks, 0)
        time.sleep(0.5)
        self.assertEqual(ticks, (root / "ticks").stat().st_size)

    def test_a_tool_may_print_in_the_encoding_of_the_system(self):
        said = "Cart.java:4: \u9519\u8bef: \u627e\u4e0d\u5230\u7b26\u53f7"
        with patch("neriguard.runners.locale.getpreferredencoding", lambda _: "gbk"):
            self.assertEqual(f"{said}\n\u2713 done\n50 %\n100 %\n", text_of(f"{said}\r\n".encode("gbk") + "\u2713 done\n50 %\r100 %\n".encode()))


class ToolTest(unittest.TestCase):
    """Runs real processes: a command with a report, and pytest where it is installed."""

    def setUp(self):
        directory = Folder()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve() / "checkout"
        self.root.mkdir()
        self.git("init", "-q", "-b", "base")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.org", *arguments], check=True, capture_output=True, text=True).stdout

    def commit(self, files):
        for path, text in files.items():
            target = self.root / path
            if text is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def judge(self, title, before, after):
        self.commit(before)
        self.git("checkout", "-qb", "change")
        self.commit(after)
        output = self.root.parent / "out.json"
        with redirect_stdout(io.StringIO()) as printed, redirect_stderr(printed), patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": ""}):
            code = cli.main(["verify", "--root", str(self.root), "--base", "base", "--title", title, "--json", str(output), "--logs", str(self.root.parent / "logs")])
        self.assertEqual("", self.git("status", "--porcelain"), "the checkout was not put back")
        self.document = json.loads(output.read_text(encoding="utf-8")) if output.is_file() else {}
        return code, [finding["kind"] for finding in self.document.get("evidence", ())]

    def command(self, title, before, after, more=""):
        settings = f'''[paths]
tests = ["tests/**.test.js"]
product = ["src/**"]

[[verify.runner]]
kind = "command"
name = "made up"
command = [{json.dumps(sys.executable)}, "tool.py", "{{report}}", "{{files}}"]
report = "out/report.xml"
{more}'''
        return self.judge(title, {"neriguard.toml": settings, "tool.py": TOOL, ".gitignore": "out/\n", **before}, after)

    def test_a_command_proves_a_fix(self):
        self.assertEqual((0, ["covered"]), self.command("fix: price", {"src/code.txt": "price 1\n"}, {
            "src/code.txt": "price 2\n", "tests/a.test.js": "test price needs price 2\n"}))
        self.assertEqual("proven", self.document["regression_proof"])

    def test_a_command_finds_a_deleted_test_that_would_fail(self):
        self.assertEqual((1, ["deleted-fails"]), self.command("feat: price", {
            "src/code.txt": "price 1\n", "tests/a.test.js": 'test price needs price 1\nit("price", () => { expect(1).toBe(1) })\n'}, {
            "src/code.txt": "price 2\n", "tests/a.test.js": None}))

    def test_a_test_that_is_skipped_on_the_old_code_leaves_the_proof_open(self):
        old, new = {"src/code.txt": "price 1\n", "tests/a.test.js": "test a needs price\n"}, {"src/code.txt": "price 2\n"}
        for name, before, test, expected in (
                ("the new test", "", 'test a needs price\nskip b until price 2\nit("b", () => { expect(price()).toBe(2) })\n', (0, ["unprovable"], "unprovable")),
                ("one that was skipped before", 'skip b until price 3\nit("b", () => { expect(price()).toBe(3) })\n',
                 'test a needs price\nskip b until price 3\nit("b", () => { expect(price()).toBe(3) })\n// more\n', (1, ["not-covered"], "refuted"))):
            with self.subTest(name):
                self.setUp()
                self.assertEqual(expected, (*self.command("fix: price", {**old, "tests/a.test.js": old["tests/a.test.js"] + before}, {**new, "tests/a.test.js": test}), self.document["regression_proof"]))

    def test_a_new_test_without_a_result_leaves_the_proof_open(self):
        self.assertEqual((0, ["unprovable"]), self.command("fix: price", {"src/code.txt": "price 1\n", "tests/a.test.js": "test a needs price\n"}, {
            "src/code.txt": "price 2\n", "tests/a.test.js": 'test a needs price\nit("b", () => { expect(price()).toBe(2) })\n'}))
        self.assertEqual(["b: gave no result"], self.document["evidence"][0]["tests"])

    def test_a_test_with_values_in_its_title_is_found(self):
        self.assertEqual((1, ["not-covered"]), self.command("fix: price", {"src/code.txt": "price 1\n"}, {
            "src/code.txt": "price 2\n", "tests/a.test.js": 'test adds 1 needs price\ntest adds 2 needs price\nit.each([1, 2])("adds %i", (n) => { expect(price(n)).toBe(n) })\n'}))

    def dependencies(self, title, code, library, tests, install=""):
        """Change code, a library and a test at once; code and library are (before, after)."""
        self.setUp()
        script = f"import pathlib\ntext = pathlib.Path('requirements.txt').read_text()\n{install}\npathlib.Path('installed.txt').write_text(text)\n"
        self.commit({"README.md": "a\n"})
        (self.root / "installed.txt").write_text(library[1], encoding="utf-8")
        return self.command(title, {"src/code.txt": code[0], "install.py": script, "requirements.txt": library[0], ".gitignore": "out/\ninstalled.txt\n"},
                            {"src/code.txt": code[1], "requirements.txt": library[1], "tests/a.test.js": tests}, f"\n[verify]\nsetup = [{json.dumps(sys.executable + ' install.py')}]\n")

    def test_a_fix_is_judged_with_the_old_dependencies(self):
        # The library is the fix
        self.assertEqual((0, ["covered"]), self.dependencies("fix: price", ("code 1\n", "code 2\n"), ("lib 1\n", "lib 2\n"), "test a needs lib 2\n"))
        self.assertEqual("lib 2\n", (self.root / "installed.txt").read_text(encoding="utf-8"))
        # The old code only fails with the new library, a mix that nobody ever used
        self.assertEqual((1, ["not-covered"]), self.dependencies("fix: price", ("code 1\n", "code 2 price\n"), ("lib 1 price\n", "lib 2\n"), "test a needs price\n"))
        # The test itself needs something that only the new library has
        self.assertEqual((0, ["covered", "unprovable"]), self.dependencies("fix: price", ("code 1\n", "price 2\n"), ("lib 1\n", "lib 2 function each\n"), "test a needs price 2\ntest b needs function each\n"))

    def test_old_code_with_new_dependencies_proves_nothing(self):
        # The test fails on the old code only because the new library is there: nobody ever used the two together
        libraries, test = ("lib 1 price\n", "lib 2\n"), "test a needs price\n"
        self.assertEqual((0, ["unprovable"]), self.dependencies("fix: price", ("code 1\n", "code 2 price\n"), libraries, test, "assert text == 'lib 2\\n'"))
        self.assertEqual("unprovable", self.document["regression_proof"])
        # Without a setup command the old library cannot be installed at all
        self.setUp()
        self.commit({"README.md": "a\n"})
        (self.root / "installed.txt").write_text("lib 2\n", encoding="utf-8")
        self.assertEqual((0, ["unprovable"]), self.command("fix: price", {"src/code.txt": "code 1\n", "requirements.txt": libraries[0], ".gitignore": "out/\ninstalled.txt\n"}, {
            "src/code.txt": "code 2 price\n", "requirements.txt": libraries[1], "tests/a.test.js": test}))
        self.assertEqual("unprovable", self.document["regression_proof"])

    def test_a_new_version_of_the_project_itself_is_no_new_dependency(self):
        for name, after, expected in (("only the version", "version = \"2\"\ndependencies = []\n", ["covered"]), ("a library as well", "version = \"2\"\ndependencies = [\"b\"]\n", ["unprovable"])):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((0, expected), self.command("fix: price", {"src/code.txt": "price 1\n", "pyproject.toml": "version = \"1\"\ndependencies = []\n"}, {
                    "src/code.txt": "price 2\n", "pyproject.toml": after, "tests/a.test.js": "test price needs price 2\n"}))

    def test_every_row_of_input_needs_a_result(self):
        rows = 'it.each([1, 2, 3])("adds %i", (n) => { expect(price(n)).toBe(n) })\n'
        some = "test adds 1 needs price\ntest adds 2 needs price\n"
        self.assertEqual((0, ["unprovable"]), self.command("fix: price", {"src/code.txt": "price 1\n"}, {"src/code.txt": "price 2\n", "tests/a.test.js": some + rows}))
        self.assertEqual(["adds %i: some rows gave no result"], self.document["evidence"][0]["tests"])
        for name, tests, expected in (("some", some, (0, 1)), ("all", some + "test adds 3 needs price\n", (1, 0))):
            with self.subTest(name):
                self.setUp()
                self.command("feat: price", {"src/code.txt": "price 1\n", "tests/a.test.js": tests + rows}, {"src/code.txt": "price 2\n", "tests/a.test.js": None})
                self.assertEqual(expected, (self.document["deleted_tests"]["passed"], self.document["deleted_tests"]["unclear"]))

    def test_a_report_without_file_names_does_not_mix_up_two_files(self):
        def judged(tool):
            self.setUp()
            title = 'it("price", () => { expect(price()).toBe(1) })\n'
            old = {"src/code.txt": "price 1\n", "tests/a.test.js": "test price needs price 1\n" + title, "tests/b.test.js": "test price needs price\n" + title.replace("1", "2")}
            self.command("feat: price", {**old, "tool.py": tool}, {"src/code.txt": "price 2\n", "tests/a.test.js": None, "tests/b.test.js": None})
            return self.document["deleted_tests"]
        # The class still names the file
        found = judged(TOOL.replace(' file="{file}"', ""))
        self.assertEqual((2, 1, 1, 0), (found["tests"], len(found["failed"]), found["passed"], found["unclear"]))
        # Nothing names it: one of the two fails, and nobody knows which
        found = judged(TOOL.replace(' file="{file}"', "").replace('classname="{file}"', 'classname="suite"'))
        self.assertEqual((2, 0, 0, 2), (found["tests"], len(found["failed"]), found["passed"], found["unclear"]))

    def test_a_changed_comparison_is_an_edited_test(self):
        old = 'test a needs price\nit("b", () => { expect(price() > 1).toBe(true) })\n'
        self.assertEqual((0, ["unprovable"]), self.command("fix: price", {"src/code.txt": "price 1\n", "tests/a.test.js": old}, {
            "src/code.txt": "price 2\n", "tests/a.test.js": old.replace("() > 1", "() >= 1")}))

    def test_a_new_test_that_never_runs_leaves_the_proof_open(self):
        skipped = 'skip b until never\nit.skip("b", () => { expect(price()).toBe(2) })\n'
        for name, tests in (("next to another one", "test a needs price\n" + skipped), ("alone", skipped)):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((0, ["unprovable"]), self.command("fix: price", {"src/code.txt": "price 1\n"}, {"src/code.txt": "price 2\n", "tests/a.test.js": tests}))
                self.assertEqual("unprovable", self.document["regression_proof"])

    def test_a_setup_command_is_split_as_its_system_does(self):
        self.assertEqual(["C:\\tools\\python.exe", "-m", "pip", "a b"], arguments_of(r'C:\tools\python.exe -m pip "a b"', windows=True))
        self.assertEqual(["/opt/my tools/python", "it's", "#1"], arguments_of(r"""/opt/my\ tools/python "it's" #1""", windows=False))

    def test_the_example_of_the_documentation_selects_its_tests(self):
        text = (Path(__file__).parents[1] / "docs/configuration.md").read_text(encoding="utf-8")
        example = next(block for block in re.findall(r"```toml\n([\s\S]*?)```", text) if 'kind = "command"' in block)
        root = tomllib.loads(example)["verify"]["runner"][0]["root"]
        config = parse('[paths]\ntests = ["**/*.test.ts"]\n' + example, "neriguard.toml", ())
        tests = {f"{root}/src/price.test.ts", f"{root}/price.test.ts", "elsewhere/price.test.ts"}
        self.assertEqual({f"{root}/src/price.test.ts", f"{root}/price.test.ts"},
                         {path for path in tests if any(tool.owns(path) for tool in tools(config, self.root, self.root / "logs", tests, tests))})

    def test_the_example_for_rust_selects_its_tests(self):
        text = (Path(__file__).parents[1] / "docs/configuration.md").read_text(encoding="utf-8")
        example = next(block for block in re.findall(r"```toml\n([\s\S]*?)```", text) if '"nextest"' in block)
        config = parse(example, "neriguard.toml", ())
        tests = {"tests/shop.rs", "crates/a/tests/shop/main.rs", "src/price/tests.rs", "src/price.rs/price.rs", "src/price_test.rs"}
        self.assertEqual({"tests/shop.rs", "crates/a/tests/shop/main.rs", "src/price/tests.rs"},
                         {path for path in tests if any(tool.owns(path) for tool in tools(config, self.root, self.root / "logs", tests, tests))})

    def test_nothing_is_proven_when_the_new_dependencies_do_not_come_back(self):
        code, kinds = self.dependencies("fix: price", ("code 1\n", "code 2\n"), ("lib 1\n", "lib 2\n"), "test a needs lib 2\n", "assert text != 'lib 2\\n'")
        self.assertEqual((0, ["unprovable"], "unprovable"), (code, kinds, self.document["regression_proof"]))
        self.assertIn("failed with code 1", self.document["evidence"][0]["tests"][0])

    def test_a_deleted_test_is_not_mistaken_for_one_of_another_tool(self):
        settings = "[paths]\ntests = ['*/tests/**']\nproduct = ['*/src/**']\n" + "".join(
            f'[[verify.runner]]\nkind = "command"\nname = "{name}"\nroot = "{name}"\ncommand = [{json.dumps(sys.executable)}, "../tool.py", "{{report}}", "{{files}}"]\nreport = "out/report.xml"\n' for name in ("ios", "web"))
        title = 'it("price", () => { expect(price()).toBe(1) })\n'
        # Both tests are called tests/a.test.js.price. The one in ios is deleted and still passes, the one in web is edited and fails
        self.assertEqual(0, self.judge("feat: price", {
            "neriguard.toml": settings, "tool.py": TOOL.replace(' file="{file}"', ""), ".gitignore": "out/\n", "ios/src/code.txt": "price 1\n", "web/src/code.txt": "price 1\n",
            "ios/tests/a.test.js": "test price needs price 1\n" + title, "web/tests/a.test.js": "test price needs price 1\n" + title}, {
            "web/src/code.txt": "price 2\n", "ios/tests/a.test.js": None, "web/tests/a.test.js": "test price needs price 2\n" + title.replace("1", "2")})[0])
        self.assertEqual({"tests": 1, "failed": [], "passed": 1, "unclear": 0}, self.document["deleted_tests"])

    def test_a_file_that_the_tool_cannot_load_leaves_the_proof_open(self):
        self.assertEqual((0, ["unprovable"]), self.command("fix: price", {"src/code.txt": "price 1\n"}, {
            "src/code.txt": "price 2\n", "tests/a.test.js": "test a needs price\n", "tests/b.test.js": "crash until price 2\ntest b needs price 2\n"}))
        self.assertIn("ended with code 1 although no test in its report failed", self.document["evidence"][0]["tests"][0])

    def test_reports_that_were_there_before_are_neither_read_nor_deleted(self):
        self.root.joinpath("out").mkdir()
        mine = self.root / "out/mine.xml"
        mine.write_text("<testsuite><testcase classname='tests/a.test.js' name='price' file='tests/a.test.js'/></testsuite>", encoding="utf-8")
        known = mine.read_bytes()
        self.assertEqual((0, ["covered"]), self.command("fix: price", {"src/code.txt": "price 1\n"}, {"src/code.txt": "price 2\n", "tests/a.test.js": "test price needs price 2\n"}))
        self.assertEqual(known, mine.read_bytes())
        self.assertEqual([mine], list(self.root.glob("out/*")))

    def test_tests_of_the_same_name_do_not_vouch_for_each_other(self):
        settings = "[paths]\ntests = ['*/tests/**']\nproduct = ['*/src/**']\n" + "".join(
            f'[[verify.runner]]\nkind = "command"\nname = "{name}"\nroot = "{name}"\ncommand = [{json.dumps(sys.executable)}, "../tool.py", "{{report}}", "{{files}}"]\nreport = "out/report.xml"\n' for name in ("ios", "web"))
        # Both tests are called tests/a.test.js.price: the one in ios always fails, the one in web always passes
        self.assertEqual((0, ["unstable"]), self.judge("fix: price", {
            "neriguard.toml": settings, "tool.py": TOOL.replace(' file="{file}"', ""), ".gitignore": "out/\n", "ios/src/code.txt": "1\n", "web/src/code.txt": "1\n"}, {
            "ios/src/code.txt": "2\n", "web/src/code.txt": "2\n", "ios/tests/a.test.js": "test price needs never\n", "web/tests/a.test.js": "test price needs \n"}))
        self.assertEqual("unprovable", self.document["regression_proof"])

    def test_old_tests_are_confirmed_with_the_old_dependencies(self):
        setup = f"setup = [{json.dumps(sys.executable + ' install.py')}]\n"
        install = "import pathlib\npathlib.Path('installed.txt').write_text(pathlib.Path('requirements.txt').read_text())\n"
        before = {"src/code.txt": "price 1\n", "install.py": install, "requirements.txt": "lib 1\n", "installed.txt": "", ".gitignore": "out/\ninstalled.txt\n",
                  "tests/a.test.js": 'test a needs lib 1\nit("a", () => { expect(lib()).toBe(1) })\n'}
        after = {"src/code.txt": "price 2\n", "requirements.txt": "lib 2\n", "tests/a.test.js": None, "tests/b.test.js": "test b needs price\n"}
        for name, more, expected, installed in (("with a setup command", "\n[verify]\n" + setup, (1, True), "lib 2\n"), ("without one", "", (0, False), "lib 2\n")):
            with self.subTest(name):
                self.setUp()
                settings_first = {"installed.txt": "lib 2\n"}
                self.commit({"README.md": "a\n"})
                (self.root / "installed.txt").write_text(settings_first["installed.txt"], encoding="utf-8")
                code, kinds = self.command("feat: price", {key: text for key, text in before.items() if key != "installed.txt"}, after, more)
                self.assertEqual(expected, (code, "deleted-fails" in kinds))
                self.assertEqual(installed, (self.root / "installed.txt").read_text(encoding="utf-8"))

    def test_a_new_function_makes_a_command_unprovable(self):
        self.assertEqual((0, ["unprovable"]), self.command("fix: price", {"src/code.txt": "price 1\n"}, {
            "src/code.txt": "price 2 function cost\n", "tests/a.test.js": "test price needs function cost\n"}))

    def test_a_command_that_breaks_off_is_no_pass(self):
        ends = "import sys, os, signal\n%s\n"
        cases = {
            "without a network": (ends % "sys.exit('npm error network getaddrinfo ENOTFOUND registry.example.org')", 2),
            # Windows knows no signals
            **({} if os.name == "nt" else {"killed": (ends % "os.kill(os.getpid(), signal.SIGKILL)", 2)}),
            "with a server of its own that is not there": (ends % "sys.exit('Error: connect ECONNREFUSED 127.0.0.1:5432')", 0),
            "for a reason of its own": (ends % "sys.exit('SyntaxError: Unexpected token')", 0),
        }
        for name, (tool, code) in cases.items():
            with self.subTest(name):
                self.setUp()
                found, kinds = self.command("fix: price", {"src/code.txt": "price 1\n", "tool.py": tool}, {"src/code.txt": "price 2\n", "tests/a.test.js": "test price needs price 2\n"})
                self.assertEqual((code, ["interrupted"] if code else ["unprovable"]), (found, kinds))

    def test_dependencies_that_could_not_be_downloaded_are_no_pass(self):
        code, library, test = ("code 1\n", "code 2\n"), ("lib 1\n", "lib 2\n"), "test a needs lib 2\n"
        for name, reason, expected in (("no network", "getaddrinfo EAI_AGAIN registry.example.org", (2, ["interrupted"])), ("does not exist any more", "404 Not Found", (0, ["unprovable"]))):
            with self.subTest(name):
                self.assertEqual(expected, self.dependencies("fix: price", code, library, test, f"import sys\nsys.exit({reason!r}) if text == 'lib 1\\n' else None"))

    def test_a_command_that_does_not_start_proves_nothing(self):
        settings = '[paths]\ntests = ["tests/*.test.js"]\nproduct = ["src/**"]\n\n[[verify.runner]]\nkind = "command"\ncommand = ["no-such-program", "{files}"]\nreport = "out.xml"\n'
        self.assertEqual((2, ["interrupted"]), self.judge("fix: price", {"neriguard.toml": settings, "src/code.txt": "1"}, {"src/code.txt": "2", "tests/a.test.js": "test a needs 2\n"}))

    def test_pytest_that_is_not_installed_proves_nothing(self):
        settings = f'[paths]\ntests = ["tests/**"]\nproduct = ["shop/**"]\n\n[[verify.runner]]\nkind = "pytest"\ncommand = [{json.dumps(sys.executable)}, "-I", "-S", "-m", "pytest"]\n'
        self.assertEqual((2, ["interrupted"]), self.judge("fix: price", {"neriguard.toml": settings, PYTEST_CODE: "def price():\n    return 1\n"}, {
            PYTEST_CODE: "def price():\n    return 2\n", PYTEST_TEST: "from shop.price import price\n\n\ndef test_a():\n    assert price() == 2\n"}))

    def test_a_fix_beside_maven_runs_with_the_old_pom(self):
        self.assertEqual((0, ["covered"]), self.command("fix: price", {"src/code.txt": "price 1\n", "web/pom.xml": "lib 1\n"}, {
            "src/code.txt": "price 2\n", "web/pom.xml": "lib 2\n", "tests/a.test.js": "test price needs price 2\n"}))
        self.assertEqual("new tests on the old code and its old dependencies", self.document["runs"][0]["experiment"])

    def cargo(self, title, before, after, cases):
        """Stands in for cargo nextest: cases are (class, name, what src/price.rs needs to have so that it passes, where it fails), and a test file with "new" only compiles with new code."""
        tool = f"""import pathlib, sys
code = pathlib.Path("src/price.rs").read_text()
for file in sorted(pathlib.Path(".").glob("**/tests/*.rs")) + sorted(pathlib.Path("src").glob("**/tests.rs")):
    if "new_price" in file.read_text() and "new_price" not in code:
        sys.exit(f"\\x1b[1merror[E0425]\\x1b[0m: cannot find function `new_price` in this scope\\n  \\x1b[34m-->\\x1b[0m {{file.as_posix()}}:3:5\\n   |")
said = "".join(f'<testcase classname="{{owner}}" name="{{name}}">{{"" if needs in code else f"<failure>{{place}}</failure>"}}</testcase>' for owner, name, needs, *place in {cases!r})
pathlib.Path("out").mkdir(exist_ok=True)
pathlib.Path("out/junit.xml").write_text(f"<testsuite>{{said}}</testsuite>")
sys.exit(100 * ("<failure" in said))
"""
        settings = f'[[verify.runner]]\nkind = "command"\nname = "nextest"\ntests = ["**/tests/*.rs", "**/tests.rs"]\ncommand = [{json.dumps(sys.executable)}, "cargo.py"]\nreport = "out/junit.xml"\n'
        return self.judge(title, {"neriguard.toml": settings, "cargo.py": tool, ".gitignore": "out/\n", "Cargo.toml": "[package]\nname = \"shop\"\n", **before}, after)

    def test_a_compile_error_of_java_is_known_however_it_is_printed(self):
        """A new test that calls a new function does not compile on the old code. The tests beside it still run."""
        old, new = "class Cart {\n    int total() { return 1; }\n}\n", "class Cart {\n    int total() { return 2; }\n    int items() { return 3; }\n}\n"
        test = "import org.junit.Test;\npublic class %s {\n    @Test public void adds() { assertEquals(%s); }\n}\n"
        for name, line, language in (("javac", "{file}:4: error: cannot find symbol", "java"), ("javac in Chinese", "{file}:4: \u9519\u8bef: \u627e\u4e0d\u5230\u7b26\u53f7", "java"),
                                     ("Maven", "[ERROR] {root}/{file}:[4,9] cannot find symbol", "java"), ("Maven with Kotlin", "[ERROR] {root}/{file}: (4, 9) Unresolved reference: items", "kt"),
                                     ("newer Maven with Kotlin", "[ERROR] file://{root}/{file}:4:9 Unresolved reference 'items'.", "kt"), ("kotlinc", "{file}:4:9: error: unresolved reference: items", "kt")):
            with self.subTest(name):
                self.setUp()
                tool = f"""import pathlib, sys
sys.stdout.reconfigure(encoding="utf-8")
code, files = pathlib.Path("src/main/Cart.java").read_text(), sys.argv[1:]
for file in files:
    if "items()" in pathlib.Path(file).read_text() and "items()" not in code:
        print({line!r}.format(root=pathlib.Path.cwd().as_posix(), file=file))
        print("src/main/Cart.java:1: warning: [serial] something else")
        sys.exit(1)
said = "".join(f'<testcase classname="{{pathlib.Path(file).stem}}" name="adds">{{"" if "return 2" in code else "<failure/>"}}</testcase>' for file in files)
pathlib.Path("out").mkdir(exist_ok=True)
pathlib.Path("out/junit.xml").write_text(f"<testsuite>{{said}}</testsuite>")
sys.exit("<failure" in said)
"""
                settings = f'[[verify.runner]]\nkind = "command"\nname = "mvn"\ncommand = [{json.dumps(sys.executable)}, "mvn.py", "{{files}}"]\nreport = "out/junit.xml"\n'
                more, total = f"src/test/ItemsTest.{language}", "src/test/TotalTest.java"
                self.assertEqual((0, ["covered", "unprovable"]), self.judge("fix: price", {"neriguard.toml": settings, "mvn.py": tool, ".gitignore": "out/\n", "src/main/Cart.java": old}, {
                    "src/main/Cart.java": new, total: test % ("TotalTest", "2, new Cart().total()"), more: (test % ("ItemsTest", "3, new Cart().items()")).replace("public void adds()", "public void adds()" if language == "java" else "fun adds()")}))
                self.assertEqual([[more], []], [run["not_compiling"] for run in self.document["runs"][:2]])

    def test_tests_in_rust(self):
        old, new = "pub fn price() -> u32 {\n    1\n}\n\n#[cfg(test)]\nmod tests;\n", "pub fn price() -> u32 {\n    2\n}\n\n#[cfg(test)]\nmod tests;\n"
        test = "#[test]\nfn costs() {\n    assert_eq!(super::price(), 2);\n}\n"
        rows = "#[rstest]\n#[case(1)]\n#[case(2)]\nfn costs(#[case] times: u32) {\n    assert_eq!(super::price() * times, 2 * times);\n}\n"
        inside = old.replace("mod tests;", "mod tests {\n    #[test]\n    fn costs() {\n        assert_eq!(super::price(), 1);\n    }\n}")
        for name, title, before, after, cases_, expected, proof in (
                ("a module of its own", "fix: price", {}, {"src/price/tests.rs": test}, [("shop", "price::tests::costs", "    2")], (0, ["covered"]), "proven"),
                ("rows of input", "fix: price", {}, {"src/price/tests.rs": rows}, [("shop", "price::tests::costs::case_1", "    2"), ("shop", "price::tests::costs::case_2", "    2")], (0, ["covered"]), "proven"),
                ("a test that passes anyway", "fix: price", {}, {"src/price/tests.rs": test}, [("shop", "price::tests::costs", "price")], (1, ["not-covered"]), "refuted"),
                ("the same name in another program", "fix: price", {}, {"tests/costs.rs": test}, [("shop::other", "costs", "    2"), ("shop::costs", "costs", "price")], (0, ["covered"]), "proven"),
                ("no result", "fix: price", {}, {"tests/costs.rs": test}, [("shop::other", "costs", "price")], (0, ["unprovable"]), "unprovable"),
                ("a deleted test that would fail", "feat: price", {"tests/costs.rs": test.replace("2", "1")}, {"tests/costs.rs": None}, [("shop::costs", "costs", "    1")], (1, ["deleted-fails"]), "not-a-fix"),
                ("tests beside the code", "fix: price", {}, {"src/price.rs": inside.replace("    1", "    2").replace("), 1", "), 2")}, [("shop", "price::tests::costs", "    2")], (0, ["unprovable"]), "unprovable"),
                ("tests beside the code and a test that passes anyway", "fix: price", {}, {"src/price.rs": inside.replace("    1", "    2").replace("), 1", "), 2"), "tests/costs.rs": test},
                 [("shop::costs", "costs", "price")], (0, ["unprovable"]), "unprovable"),
                ("a test that only compiles with the new code", "fix: price", {}, {"src/price.rs": new + "pub fn new_price() {}\n", "src/price/tests.rs": test.replace("price()", "new_price()")},
                 [("shop", "price::tests::costs", "    2")], (0, ["unprovable"]), "unprovable")):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((expected, proof), (self.cargo(title, {"src/price.rs": inside if "beside" in name else old, **before}, {"src/price.rs": new, **after}, cases_), self.document["regression_proof"]))

        # The last one: nothing of a Rust file is taken back, as if it was Kotlin
        self.assertIn("no function or value in Kotlin, Java or Python", self.document["evidence"][0]["explanation"])
        self.assertNotIn(WITHOUT_INSIDE, [run["experiment"] for run in self.document["runs"]])

    def test_a_rust_test_that_reads_the_source_proves_something_where_it_runs_the_code(self):
        test = '#[test]\nfn costs() {\n    let source = include_str!("../src/price.rs");\n    assert_eq!(shop::price(), 2);\n    assert!(source.contains("    2"));\n}\n'
        for line, expected, proof in ((4, "covered", "proven"), (5, "text-only", "text-only")):
            with self.subTest(expected):
                self.setUp()
                self.cargo("fix: price", {"src/price.rs": "pub fn price() -> u32 {\n    1\n}\n"}, {"src/price.rs": "pub fn price() -> u32 {\n    2\n}\n", "tests/costs.rs": test},
                           [("shop::costs", "costs", "    2", f"panicked at tests/costs.rs:{line}:5:")])
                self.assertEqual(([expected], proof), ([one["kind"] for one in self.document["evidence"]], self.document["regression_proof"]))

    def test_a_rust_test_is_found_by_its_module_and_its_program(self):
        for path, scope, name, seen, expected in (
                ("crates/shop-core/src/price/tests.rs", "", "costs", [("shop-core", "price::tests::costs"), ("shop-ui", "price::tests::costs")], [0]),
                ("crates/shop-core/src/price/tests.rs", "", "costs", [("shop_core", "price::tests::costs"), ("shop_core", "price::tests::costs_more"), ("shop_core", "other::price::tests::costs")], [0]),
                ("src/price/tests.rs", "", "costs", [("any-name", "price::tests::costs::case_1"), ("any-name", "price::tests::costs::case_2_two")], [0, 1]),
                ("src/price/tests.rs", "", "costs", [("one", "price::tests::costs"), ("two", "price::tests::costs")], []),
                ("src/price/tests/mod.rs", "deep", "costs", [("shop", "price::tests::deep::costs"), ("shop", "price::tests::costs")], [0]),
                ("src/tests.rs", "", "costs", [("shop", "tests::costs"), ("shop", "price::tests::costs")], [0]),
                ("src/bin/tool/tests.rs", "", "costs", [("shop::bin/tool", "tests::costs"), ("shop", "tests::costs")], [0]),
                ("tests/shop.rs", "", "costs", [("app::shop", "costs"), ("app::other", "costs")], [0]),
                ("tests/shop.rs", "", "costs", [("app::other", "costs")], []),
                ("crates/a/tests/shop/cart.rs", "", "costs", [("a::shop", "cart::costs"), ("a::shop", "costs")], [0])):
            with self.subTest(path, seen=seen):
                results = [Result(owner, test, "passed") for owner, test in seen]
                entry = SimpleNamespace(path=path, case=SimpleNamespace(scope=scope, name=name))
                self.assertEqual([results[number] for number in expected], results_in_rust(entry, results))

    def test_tests_without_a_runner_are_named(self):
        self.assertEqual((0, ["not-run"]), self.judge("fix: price", {"src/price.js": "1"}, {
            "src/price.js": "2", "src/price.test.js": 'it("price", () => { expect(price()).toBe(2) })\n'}))

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_pytest(self):
        old = {PYTEST_CODE: "def price(name):\n    return 1\n", "shop/__init__.py": "", "tests/conftest.py": "import sys\nsys.path.insert(0, '.')\n",
               PYTEST_TEST: "from shop.price import price\n\n\ndef test_other():\n    assert price('b') == 1\n", ".gitignore": "__pycache__/\n"}
        better = "def price(name):\n    return 2 if name == 'a' else 1\n"
        test = old[PYTEST_TEST]
        cases = {
            "a proven fix": ("fix: price", {PYTEST_CODE: better, PYTEST_TEST: test + "\n\ndef test_a():\n    assert price('a') == 2\n"}, 0, ["covered"]),
            "a test that passes anyway": ("fix: price", {PYTEST_CODE: better, PYTEST_TEST: test + "\n\ndef test_a():\n    assert price('c') == 1\n"}, 1, ["not-covered"]),
            "a test of a new function": ("fix: price", {PYTEST_CODE: better + "\n\ndef cost():\n    return 3\n", "tests/test_cost.py": "from shop.price import cost\n\n\ndef test_cost():\n    assert cost() == 3\n"}, 0, ["unnoticed"]),
            "a test of a new argument": ("fix: price", {PYTEST_CODE: better.replace("name)", "name, more=0)"), PYTEST_TEST: test + "\n\ndef test_a():\n    assert price('a', more=1) == 2\n"}, 0, ["covered-in-part"]),
            "a test of a new argument and nothing else": ("fix: price", {PYTEST_CODE: better.replace("name)", "name, more=0)"), PYTEST_TEST: test + "\n\ndef test_a():\n    assert price('b', more=1) == 1\n"}, 1, ["not-covered"]),
            "a refactor that changes a result": ("refactor: price", {PYTEST_CODE: "def price(name):\n    return 3\n", PYTEST_TEST: test.replace("== 1", "== 3")}, 1, ["covered", "changed-behavior"]),
            "a deleted test that would fail": ("feat: price", {PYTEST_CODE: "def price(name):\n    return 3\n", PYTEST_TEST: "from shop.price import price\n"}, 1, ["deleted-fails"]),
            # Same size, and written within a second: Python must not take the compiled old file for the new one
            "a fix of the same length": ("fix: price", {PYTEST_CODE: "def price(name):\n    return 2\n", PYTEST_TEST: test.replace("== 1", "== 2")}, 0, ["covered", "changed-behavior"]),
            "a short test replaced by one of something else": ("feat: price", {PYTEST_CODE: "def price(name):\n    return 3\n", PYTEST_TEST: "from shop.price import price\n\n\ndef test_that():\n    assert price('c') == 3\n"}, 1, ["covered", "deleted-fails"]),
            "a test renamed so that nobody finds it": ("feat: price", {PYTEST_CODE: "def price(name):\n    return 3\n", PYTEST_TEST: None, "shop/old_price.py": test}, 1, ["deleted-fails"]),
            "a run that ends early": ("fix: price", {PYTEST_CODE: better, PYTEST_TEST: test + "\n\ndef test_a():\n    assert price('c') == 1\n\n\ndef test_stop():\n    import pytest\n    pytest.exit('enough')\n\n\ndef test_b():\n    assert price('a') == 2\n"}, 0, ["unprovable"]),
            "a changed helper": ("refactor: price", {PYTEST_CODE: "def price(name):\n    return 3\n", "tests/conftest.py": old["tests/conftest.py"] + "# more\n"}, 1, ["not-covered", "changed-behavior"]),
        }
        for name, (title, after, code, kinds) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.assertEqual((code, kinds), self.judge(title, old, after))

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_only_a_failure_over_behavior_proves_a_fix(self):
        start = "import inspect\nfrom pathlib import Path\nfrom shop.price import price\n\n\n"
        reads = "def test_a():\n    source = Path('shop/price.py').read_text()\n"
        shelf, other = "from pathlib import Path\n\n\ndef ready():\n    return %r in Path('shop/price.py').read_text()\n", "from tests.shelf import ready\n\n\ndef test_a():\n    assert ready()\n"
        cases = {
            "asks for the source of a function": ({}, start + "def test_a():\n    assert '2 if' in inspect.getsource(price)\n", "text-only"),
            "only edits the helper of a test": (start + "def ready():\n    return 'price' in Path('shop/price.py').read_text()\n\n\ndef test_a():\n    assert ready()\n",
                                                start + "def ready():\n    return '2 if' in Path('shop/price.py').read_text()\n\n\ndef test_a():\n    assert ready()\n", "text-only"),
            "only edits a helper in another file": ({"tests/shelf.py": shelf % "price", "tests/__init__.py": "", PYTEST_TEST: other}, {"tests/shelf.py": shelf % "2 if"}, "text-only"),
            "looks at the source and then checks a result": ({}, start + reads + "    assert 'def price' in source\n    assert price('a') == 2\n", "proven"),
            "keeps the result and checks it over several lines": ({}, start + reads + "    assert 'def price' in source\n    found = price('a')\n    assert (\n        found\n        == 2\n    )\n", "proven"),
            "checks a result and then looks at the source": ({}, start + reads + "    assert price('b') == 1\n    assert '2 if' in source\n", "text-only"),
            "looks at the source over several lines": ({}, start + reads + "    assert price('b') == 1\n    lines = [\n        line for line in source.splitlines()\n    ]\n    assert any('2 if' in line for line in lines)\n", "text-only"),
            "lets a helper look at the source": ({}, start + "def text():\n    return Path('shop/price.py').read_text()\n\n\ndef test_a():\n    assert price('b') == 1\n    assert '2 if' in text()\n", "text-only"),
            "lets a helper check the result": ({}, start + "def check(name, want):\n    assert price(name) == want\n\n\n" + reads + "    assert 'def price' in source\n    check('a', 2)\n", "proven"),
        }
        for name, (before, after, proof) in cases.items():
            with self.subTest(name):
                self.setUp()
                old = {PYTEST_CODE: "def price(name):\n    return 1\n", "shop/__init__.py": "", "tests/conftest.py": "import sys\nsys.path.insert(0, '.')\n", ".gitignore": "__pycache__/\n"}
                before, after = ({PYTEST_TEST: one} if isinstance(one, str) else one for one in (before, after))
                self.judge("fix: price", {**old, **before}, {PYTEST_CODE: "def price(name):\n    return 2 if name == 'a' else 1\n", **after})
                self.assertEqual(proof, self.document["regression_proof"])

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_pytest_files_with_a_name_from_the_settings(self):
        settings = '[paths]\ntests = ["specs/**"]\nproduct = ["shop/**"]\n\n[[verify.runner]]\nkind = "pytest"\ntests = ["specs/*_spec.py"]\n'
        test = "import sys\nsys.path.insert(0, '.')\nimport pytest\nfrom shop.price import price\n\n\ndef test_other():\n    assert price('b') == 1\n"
        old = {"neriguard.toml": settings, PYTEST_CODE: "def price(name):\n    return 1\n", "shop/__init__.py": "", "specs/price_spec.py": test, ".gitignore": "__pycache__/\n"}
        new = "\n\ndef test_a():\n    if price('a') == 1:\n        pytest.skip('not yet')\n    assert price('a') == 2\n"
        # The new test has not run on the old code, so the others passing does not refute anything
        self.assertEqual((0, ["unprovable"]), self.judge("fix: price", old, {PYTEST_CODE: "def price(name):\n    return 2 if name == 'a' else 1\n", "specs/price_spec.py": test + new}))
        self.assertEqual("unprovable", self.document["regression_proof"])

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_deleted_pytest_tests_are_told_apart_by_class_and_counted_once(self):
        guest = "class TestGuest:\n    @pytest.mark.parametrize('name', ['a', 'b'])\n    def test_price(self, name):\n        assert price(name) == 1\n\n\n"
        member = "class TestMember:\n    @pytest.mark.parametrize('name', ['m', 'n'])\n    def test_price(self, name):\n        assert price(name) == 2\n"
        start = "import pytest\nfrom shop.price import price\n\n\n"
        old = {PYTEST_CODE: "def price(name):\n    return 1 if name in 'ab' else 2\n", "shop/__init__.py": "", "tests/conftest.py": "import sys\nsys.path.insert(0, '.')\n", PYTEST_TEST: start + guest + member, ".gitignore": "__pycache__/\n"}
        self.assertEqual((1, ["not-covered", "deleted-fails"]), self.judge("feat: price", old, {PYTEST_CODE: "def price(name):\n    return 2\n", PYTEST_TEST: start + member}))
        self.assertEqual((1, 1, 0, 0), (self.document["deleted_tests"]["tests"], len(self.document["deleted_tests"]["failed"]), self.document["deleted_tests"]["passed"], self.document["deleted_tests"]["unclear"]))
        self.assertIn("(and 1 more rows)", self.document["deleted_tests"]["failed"][0])

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_a_deleted_function_is_not_mistaken_for_a_method(self):
        method = "from shop.price import price\n\n\nclass TestPrice:\n    def test_other(self):\n        assert price('b') == 1\n"
        old = {PYTEST_CODE: "def price(name):\n    return 1\n", "shop/__init__.py": "", "tests/conftest.py": "import sys\nsys.path.insert(0, '.')\n",
               PYTEST_TEST: method + "\n\ndef test_other():\n    assert price('c') == 1\n", ".gitignore": "__pycache__/\n"}
        self.assertEqual(1, self.judge("feat: price", old, {PYTEST_CODE: "def price(name):\n    return 1 if name == 'b' else 2\n", PYTEST_TEST: method})[0])
        self.assertEqual((1, 0, 0), (len(self.document["deleted_tests"]["failed"]), self.document["deleted_tests"]["passed"], self.document["deleted_tests"]["unclear"]))

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_a_deleted_test_only_passes_with_all_its_rows(self):
        start = "import sys\nimport pytest\nfrom shop.price import price\n\n\n"
        skipped = "@pytest.mark.parametrize('name', ['a', pytest.param('b', marks=pytest.mark.skipif(sys.version_info > (3,), reason='later'))])\ndef test_rows(name):\n    assert price(name) == 1\n\n\n"
        failing = "@pytest.mark.skipif(sys.platform == 'nowhere', reason='no')\ndef test_sometimes():\n    assert price('c') == 1\n"
        old = {PYTEST_CODE: "def price(name):\n    return 1\n", "shop/__init__.py": "", "tests/conftest.py": "import sys\nsys.path.insert(0, '.')\n", PYTEST_TEST: start + skipped + failing, ".gitignore": "__pycache__/\n"}
        self.assertEqual(1, self.judge("feat: price", old, {PYTEST_CODE: "def price(name):\n    return 1 if name in 'ab' else 2\n", PYTEST_TEST: None})[0])
        self.assertEqual((2, 1, 0, 1), (self.document["deleted_tests"]["tests"], len(self.document["deleted_tests"]["failed"]), self.document["deleted_tests"]["passed"], self.document["deleted_tests"]["unclear"]))


if __name__ == "__main__":
    unittest.main()
