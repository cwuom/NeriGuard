from contextlib import redirect_stderr, redirect_stdout
import io
import os
import subprocess
import unittest
from unittest.mock import patch

from neriguard import cli, subjects
from neriguard.gitrepo import GitError, Repository, run_git

from .fair_cases import ONE, tests
from .repo import Repo
from .worthless_cases import BASE, KOTLIN_TEST


RUN = subprocess.run


def broken(command):
    """Stands in for subprocess.run while one git command cannot read its objects."""
    def run(arguments, **options):
        return subprocess.CompletedProcess(arguments, 128, b"", b"fatal: unable to read tree") if command in arguments else RUN(arguments, **options)
    return patch.object(subprocess, "run", run)


class GitErrorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo({**BASE, KOTLIN_TEST: tests(total=[ONE])}, {"delete a test": {KOTLIN_TEST: None}})
        cls.addClassCleanup(cls.repo.directory.cleanup)

    def setUp(self):
        subjects.READ.clear()
        self.addCleanup(subjects.READ.clear)

    def decided(self):
        return [finding.rule for finding in self.repo.judge("delete a test") if finding.decide]

    def test_a_search_that_failed_is_no_search_without_a_result(self):
        with broken("grep"), self.assertRaises(GitError):
            self.repo.judge("delete a test")
        self.assertEqual(["test-deleted"], self.decided(), "a failed search must not be remembered")

    def test_no_command_of_git_may_fail_unnoticed(self):
        for command in ("diff", "ls-tree", "cat-file", "grep", "show", "rev-parse"):
            subjects.READ.clear()
            with self.subTest(command), broken(command), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
                said = cli.main(["check", "--root", str(self.repo.root), "--base", self.repo.base, "--head", self.repo.commits["delete a test"], "--exact-base"])
                # Without a file with settings nobody asks for its text
                self.assertEqual(1 if command == "show" else 2, said)

    def test_a_search_without_a_result_is_no_error(self):
        repository = Repository(self.repo.root, self.repo.base, self.repo.base)
        self.assertEqual([], repository.lines_with("nobodyHasThisWord"))
        self.assertEqual("", run_git(self.repo.root, "grep", "nobodyHasThisWord", self.repo.base, nothing=1))
        with self.assertRaises(GitError):
            run_git(self.repo.root, "grep", "-E", "(", self.repo.base, nothing=1)


if __name__ == "__main__":
    unittest.main()
