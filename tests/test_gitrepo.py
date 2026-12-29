from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from neriguard import check, cli, gitrepo, subjects
from neriguard.gitrepo import GitError, Reader, Repository, run_git

from .fair_cases import ONE, tests
from .repo import Repo
from .worthless_cases import BASE, KOTLIN_TEST


RUN, START = subprocess.run, subprocess.Popen


@contextmanager
def broken(command):
    """Stands in for the processes of git while one command cannot read its objects."""
    def run(arguments, **options):
        return subprocess.CompletedProcess(arguments, 128, b"", b"fatal: unable to read tree") if command in arguments else RUN(arguments, **options)

    def start(arguments, **options):
        # Ends at once, like git with a broken repository
        return START([sys.executable, "-c", ""] if command in arguments else arguments, **options)

    with patch.object(subprocess, "run", run), patch.object(gitrepo, "Popen", start):
        yield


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

    def test_single_files_come_from_one_process(self):
        started = []
        with patch.object(gitrepo, "Popen", lambda *arguments, **options: started.append(START(*arguments, **options)) or started[-1]):
            repository = Repository(self.repo.root, self.repo.base, self.repo.commits["delete a test"])
            for path, text in BASE.items():
                self.assertEqual(text, repository.whole(self.repo.base, path))
            self.assertIsNone(repository.whole(self.repo.base, "nobody/has/this 12.kt"))
            self.assertIsNone(repository.whole(self.repo.base, KOTLIN_TEST.rpartition("/")[0]), "a folder is no file")
            self.assertEqual(BASE[next(iter(BASE))], repository.whole(self.repo.commits["delete a test"], next(iter(BASE))), "the answers still belong to the questions")
            self.assertEqual(1, len(started))
            Reader.end_all()
            self.assertEqual(0, started[0].returncode)
            unchanged = next(path for path in BASE if (self.repo.commits["delete a test"], path) not in repository.cache)
            self.assertEqual(BASE[unchanged], repository.whole(self.repo.commits["delete a test"], unchanged), "the next question starts a new one")
        del repository
        self.assertEqual(0, started[-1].returncode, "it ends together with the repository")

    def test_no_git_process_outlives_a_command(self):
        """On Windows nobody could delete the folder."""
        started, kept = [], []
        with patch.object(gitrepo, "Popen", lambda *arguments, **options: started.append(START(*arguments, **options)) or started[-1]), \
                patch.object(check, "together", lambda repository, *_: kept.append(repository) or []), redirect_stdout(io.StringIO()), patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
            cli.main(["check", "--root", str(self.repo.root), "--base", self.repo.base, "--head", self.repo.commits["delete a test"], "--exact-base"])
        self.assertEqual(([0], 1), ([one.returncode for one in started], len(kept)))

    def test_a_search_without_a_result_is_no_error(self):
        repository = Repository(self.repo.root, self.repo.base, self.repo.base)
        self.assertEqual([], repository.lines_with("nobodyHasThisWord"))
        self.assertEqual("", run_git(self.repo.root, "grep", "nobodyHasThisWord", self.repo.base, nothing=1))
        with self.assertRaises(GitError):
            run_git(self.repo.root, "grep", "-E", "(", self.repo.base, nothing=1)


if __name__ == "__main__":
    unittest.main()
