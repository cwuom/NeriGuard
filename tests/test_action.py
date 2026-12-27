"""The script of action.yml, run as GitHub would run it, on a pull request whose base has moved on."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest

from .repo import CLEAN


ACTION = Path(__file__).parents[1] / "action.yml"
TEST = "def test_a():\n    assert f() == 1\n"


@unittest.skipIf(os.name == "nt", "the paths of this test are those of a Unix shell")
class ActionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.folder = Path(directory.name)
        cls.origin = cls.folder / "origin"
        cls.origin.mkdir()
        cls.git(cls.origin, "init", "-q", "-b", "main")
        cls.git(cls.origin, "config", "uploadpack.allowAnySHA1InWant", "true")
        cls.commits = {}
        cls.commit("fork", {"tests/test_a.py": TEST, "a.py": "def f():\n    return 1\n"})
        cls.git(cls.origin, "checkout", "-qb", "change")
        cls.commit("head", {"tests/test_a.py": TEST.replace("def test_a", "@pytest.mark.skip\ndef test_a")})
        cls.git(cls.origin, "checkout", "-q", "main")
        # The base goes on: these files are no part of the pull request
        cls.commit("base", {"b.py": "def g():\n    return 1\n"})
        cls.git(cls.origin, "checkout", "-q", "--detach")
        cls.git(cls.origin, "merge", "-q", "--no-ff", "-m", "merge", "change")
        cls.commits["merge"] = cls.git(cls.origin, "rev-parse", "HEAD").strip()
        # Stands in for the API of GitHub, which knows the common ancestor of a shallow checkout
        (cls.folder / "bin").mkdir()
        (cls.folder / "bin/gh").write_text(f"#!/bin/sh\necho \"$@\" >> '{cls.folder}/asked'\necho {cls.commits['fork']}\n", encoding="utf-8")
        (cls.folder / "bin/gh").chmod(0o755)

    @staticmethod
    def git(root, *arguments):
        return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *arguments],
                              check=True, capture_output=True, text=True, env=CLEAN).stdout

    @classmethod
    def commit(cls, name, files):
        for path, text in files.items():
            (cls.origin / path).parent.mkdir(exist_ok=True)
            (cls.origin / path).write_text(text, encoding="utf-8")
        cls.git(cls.origin, "add", "-A")
        cls.git(cls.origin, "commit", "-qm", name)
        cls.commits[name] = cls.git(cls.origin, "rev-parse", "HEAD").strip()

    def act(self, checkout, command, shallow=False, **more):
        """Run the action in a new checkout; return its exit code and report."""
        root = Path(tempfile.mkdtemp(dir=self.folder))
        self.git(root, "init", "-q")
        self.git(root, "remote", "add", "origin", self.origin.as_uri())
        self.git(root, "fetch", "-q", *(["--depth=1"] if shallow else []), "origin", *([self.commits[checkout]] if shallow else self.commits.values()))
        self.git(root, "checkout", "-q", "--detach", self.commits[checkout])
        script = textwrap.dedent(ACTION.read_text(encoding="utf-8").split("      run: |\n")[1])
        environment = {
            **CLEAN, "PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}", "GUARD_COMMAND": command, "GUARD_CONFIG": "", "GUARD_BASE": self.commits["base"], "GUARD_CHOSEN_BASE": "", "GUARD_HEAD": self.commits["head"],
            "GUARD_FAIL": "true", "GUARD_JSON": str(root / "report.json"), "GUARD_PYTHON": sys.executable, "GUARD_PATH": str(ACTION.parent), "NERIGUARD_TITLE": "feat: a", "GH_TOKEN": "t",
            "REPOSITORY": "a/b", "SERVER": "https://github.com", "GITHUB_OUTPUT": str(root / "output"), "GITHUB_ACTIONS": "", "GITHUB_STEP_SUMMARY": "", **more}
        done = subprocess.run(["bash", "-c", script], cwd=root, env=environment, capture_output=True, text=True)
        report = root / "report.json"
        self.assertTrue(report.is_file() or done.returncode == 2, done.stderr)
        return done.returncode, json.loads(report.read_text(encoding="utf-8")) if report.is_file() else done.stderr

    def compared(self, report):
        names = {commit: name for name, commit in self.commits.items()}
        return names[report["base"]], names[report["head"]]

    def test_the_static_check_compares_with_the_common_ancestor(self):
        for shallow in (False, True):
            with self.subTest(shallow=shallow):
                code, report = self.act("base", "check", shallow)
                self.assertEqual((1, ("fork", "head"), ["test-off"]), (code, self.compared(report), [one["rule"] for one in report["findings"]]))
        self.assertIn(f"compare/{self.commits['base']}...{self.commits['head']}", (self.folder / "asked").read_text(encoding="utf-8"))

    def test_the_tests_run_against_what_the_checkout_was_made_from(self):
        for checkout, base in (("head", "fork"), ("merge", "base")):
            for shallow in (False, True):
                with self.subTest(checkout, shallow=shallow):
                    code, report = self.act(checkout, "verify", shallow)
                    self.assertEqual((0, (base, checkout)), (code, self.compared(report)))

    def test_a_chosen_base_wins_over_the_parent_of_a_merge(self):
        # The change is measured from the common ancestor, as in every other pull request
        self.assertEqual(("fork", "merge"), self.compared(self.act("merge", "verify", GUARD_BASE=self.commits["fork"], GUARD_CHOSEN_BASE=self.commits["fork"])[1]))

    def test_an_ancestor_from_a_part_of_the_history_is_not_trusted(self):
        # The pull request already contains a newer version of its base, but the checkout does not know that merge
        for name, base in (("shallow", True), ("complete", False)):
            with self.subTest(name):
                (self.folder / "asked").unlink(missing_ok=True)
                self.act("base", "check", shallow=base)
                self.assertEqual(base, (self.folder / "asked").is_file())

    def test_wrong_inputs_are_named(self):
        self.assertEqual(2, self.act("head", "look")[0])
        code, error = self.act("head", "check", GUARD_BASE="")
        self.assertEqual((2, True), (code, "set the base input" in error))


if __name__ == "__main__":
    unittest.main()
