"""Run the tests of one version against the code of the other, and report what that shows.

New tests on the old code: a fix is only proven when one of its tests fails without it.
Old tests on the new code: every failure is behavior that changed, however the test was edited or deleted since.
A failure only counts when the same test passes where test and code belong together, so a broken or flaky test proves nothing.

The checkout is changed while this runs and put back afterwards, so it has to be clean.
"""

from dataclasses import dataclass, field
import os
from pathlib import Path
import re

from .case import pair
from .gitrepo import Repository, run_git
from .gradle import Gradle, test_scopes
from .outline import suffix
from .runners import prepare, tools
from .testsuite import SOURCES, cases


# Besides the code itself, these change what a test does
BUILD_INPUT = re.compile(r'(?:^|/)(?:src/debug|build-logic|buildSrc)/|^gradle/|\.gradle(?:\.kts)?$|(?:^|/)gradle\.properties$')
DEPENDENCIES = re.compile(r'(?:^|/)(?:requirements[\w.-]*\.(?:txt|in)|pyproject\.toml|setup\.(?:py|cfg)|(?:uv|poetry|Pipfile|package-lock|npm-shrinkwrap|yarn|pnpm-lock|bun|Cargo)\.?(?:lock|json|yaml|lockb)?|package\.json|go\.(?:mod|sum)|Cargo\.toml)$')
ALWAYS_SHIPPED = re.compile(r'(?:^|/)src/main/')
ROUNDS = 5


@dataclass
class Side:
    """What the tests of one version did on the code of the other."""
    passed: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    # Files and tests that only fit the other version
    unusable: list = field(default_factory=list)
    # Tests that also fail where test and code belong together
    unstable: list = field(default_factory=list)
    problems: list = field(default_factory=list)

    @property
    def ran(self):
        return bool(self.passed or self.failed)

    def add(self, other):
        for name in ("passed", "failed", "unusable", "unstable", "problems"):
            getattr(self, name).extend(getattr(other, name))


class Workspace:
    """Swap files of the checkout between two commits and put everything back."""

    def __init__(self, root):
        self.root, self.touched = root, set()
        self.trees = {}

    def tracked(self, commit):
        if commit not in self.trees:
            self.trees[commit] = set(run_git(self.root, "ls-tree", "-r", "--name-only", "-z", commit).split("\0")) - {""}
        return self.trees[commit]

    def swap(self, paths, commit):
        """Make these files the ones of a commit; without a commit they are removed."""
        paths = set(paths)
        self.touched |= paths
        present = paths & self.tracked(commit) if commit else set()
        # Delete before writing: when a folder became a symbolic link, old contents must not be written through it to somewhere else
        for path in sorted(paths - present, reverse=True):
            target = self.root / path
            if target.is_symlink() or target.is_file():
                target.unlink()
            for parent in target.parents:
                if parent == self.root or parent.is_symlink() or not parent.is_dir() or any(parent.iterdir()):
                    break
                parent.rmdir()
        if present:
            # git writes them, so links, executable bits and line endings are the same as after a checkout; the index stays as it is
            run_git(self.root, "--literal-pathspecs", "restore", "--worktree", f"--source={commit}", "--pathspec-from-file=-", "--pathspec-file-nul",
                    input="\0".join(sorted(present)).encode("utf-8"))

    def restore(self):
        if self.touched:
            self.swap(self.touched, "HEAD")
            self.touched.clear()


def in_the_way(root, workspace, paths):
    """Return places this check would write to although git does not know what is there."""
    present, found = workspace.tracked("HEAD"), set()
    for path in paths:
        links = [parent for parent in Path(path).parents if (root / parent).is_symlink()]
        # A link that this change replaces is fine; any other one leads the contents somewhere else
        found |= {link.as_posix() for link in links if link.as_posix() not in paths}
        if not links and path not in present and os.path.lexists(root / path) and (not (root / path).is_dir() or (root / path).is_symlink()):
            found.add(path)
    return sorted(found)


def flat(changes):
    return {path for change in changes for path in change if path}


class Verification:
    """All experiments for one change."""

    def __init__(self, root, base, title, config, logs, control=True, say=print, make=tools):
        self.root, self.title, self.config, self.control, self.say = root, title, config, control, say
        self.repository = Repository(root, base, "HEAD")
        self.base = self.repository.base
        self.workspace = Workspace(root)
        self.logs = logs
        changes = [change for change in self.repository.changes if not config.ignored(change[1] or change[0])]
        self.tests = [change for change in changes if config.is_test(change[1] or change[0])]
        self.shipped = [change for change in changes if change not in self.tests and (
            config.is_product(change[1] or change[0]) or ALWAYS_SHIPPED.search(change[1] or change[0]))]
        self.rest = [change for change in changes if change not in self.shipped and change not in self.tests]
        self.known = self.workspace.tracked("HEAD") | self.workspace.tracked(self.base)
        self.tools = make(config, root, logs, self.known, flat(self.tests))
        self.test_files = {Path(path).name for path in self.known if config.is_test(path)}
        self.runs = []
        self.new_on_old = self.old_on_new = None
        self.deleted = {"tests": 0, "failed": [], "passed": 0, "not_run": 0}
        self.not_owned = sorted(path for path in flat(self.tests) if path.endswith(SOURCES) and not any(tool.owns(path) for tool in self.tools)
                                and self.holds_tests(path))

    def holds_tests(self, path):
        text = self.repository.after(path) or self.repository.before(path) or ""
        return bool(cases(path, text, self.config.switched_off))

    def worthwhile(self):
        """Whether there is anything to compare: shipped code and tests changed together."""
        return bool(self.shipped) and any(tool.owns(path) for tool in self.tools for path in flat(self.tests)) or \
            bool(self.shipped) and any(tool.choose({new for _, new in self.tests if new})[0] for tool in self.tools)

    def record(self, experiment, tool, run):
        self.runs.append({
            "experiment": experiment, "tool": tool.name, "command": run.command, "exit_code": run.code, "seconds": round(run.seconds, 1),
            **{status: sum(one.status == status for one in run.results) for status in ("passed", "failed", "skipped", "unusable")},
            "not_compiling": sorted(run.broken), "problem": run.problem, "log": run.log})

    def experiment(self, name, paths, other):
        """Run the tests in these files with every tool."""
        side = Side()
        for tool in self.tools:
            side.add(self.with_tool(name, tool, paths, other))
        return side

    def with_tool(self, name, tool, paths, other):
        """Run the tests with one tool; those that do not compile against this version are left out and the rest runs again.

        Another test may need a helper from a file that was left out, so its version from the other commit takes its place first.
        When that does not compile either, the file goes.
        """
        remaining, replaced, side = {path for path in paths if tool.inside(path) is not None}, set(), Side()
        for _ in range(ROUNDS):
            chosen, left_out = tool.choose(remaining, side.unusable)
            if not chosen:
                return side
            self.say(f"{name}: running {sum(map(len, chosen.values())) if isinstance(chosen, dict) else len(chosen)} test {'classes' if isinstance(chosen, dict) else 'files'} with {tool.name}")
            run = tool.run(chosen, self.test_files)
            self.record(name, tool, run)
            ours = run.broken & (remaining | replaced)
            if not ours:
                break
            self.workspace.swap(ours & remaining, other)
            self.workspace.swap(ours & replaced, None)
            side.unusable += sorted(ours & remaining)
            replaced = replaced - ours | ours & remaining
            remaining -= ours
        else:
            side.problems.append(f"some tests still do not compile after {ROUNDS} attempts")
        side.passed = [one for one in run.results if one.status == "passed"]
        side.failed = [one for one in run.results if one.status == "failed"]
        side.unusable += [one.id for one in run.results if one.status == "unusable"]
        # Another module that does not compile changes nothing about the results that are there
        if run.broken - ours:
            side.problems.append(f"{len(run.broken)} other files do not compile, for example {min(run.broken)}")
        elif run.problem and (side.ran or not side.unusable):
            side.problems.append(run.problem)
        if left_out:
            side.problems.append(f"{len(left_out)} more tests use a changed test helper and were not run, for example {left_out[0]}")
        return side

    def confirm(self, name, side, paths):
        """Keep only failures of tests that pass where they belong: test and code of the same version are checked out now."""
        if not side.failed or not self.control:
            return
        wanted = {(one.place, one.id) for one in side.failed}
        fine = set()
        for tool in self.tools:
            chosen = self.only(tool, side.failed, paths)
            if chosen:
                self.say(f"{name}: running the {len(wanted)} failed tests again where they belong")
                run = tool.run(chosen, self.test_files)
                self.record(name, tool, run)
                fine |= {(one.place, one.id) for one in run.results if one.status == "passed"}
        side.unstable += [one for one in side.failed if (one.place, one.id) not in fine]
        side.failed = [one for one in side.failed if (one.place, one.id) in fine]

    @staticmethod
    def only(tool, results, paths):
        """Choose just the test classes or files that these results come from."""
        if isinstance(tool, Gradle):
            chosen = {}
            for one in results:
                if one.place in tool.modules and not one.file:
                    chosen.setdefault(one.place, set()).add(one.owner.split("$")[0])
            return {module: sorted(classes) for module, classes in chosen.items()}
        everything = tool.choose({path for path in paths if tool.inside(path) is not None})[0]
        files = {one.file for one in results if one.file}
        return everything & files if files and all(one.file for one in results if not one.place) else everything

    def run(self):
        """Do all experiments and leave the checkout as it was."""
        new_tests, old_tests = {new for _, new in self.tests if new}, {old for old, _ in self.tests if old}
        try:
            if self.shipped and new_tests:
                self.workspace.swap(flat(self.shipped), self.base)
                self.new_on_old = self.experiment("new tests on the old code", new_tests, self.base)
                if self.config.intent(self.title) == "fix":
                    self.new_on_old = self.without_everything(self.new_on_old, new_tests)
                self.workspace.restore()
                self.confirm("new tests on the new code", self.new_on_old, new_tests)
            if self.shipped and old_tests:
                # New test files go as well, or they would not compile together with the old helpers
                self.workspace.swap(flat(self.tests), self.base)
                self.old_on_new = self.experiment("old tests on the new code", old_tests, "HEAD")
                if self.old_on_new.failed and self.control:
                    self.workspace.swap(flat(self.shipped) | flat(self.inputs()), self.base)
                    # Files that were put aside because they do not compile with the new code fit the old one
                    self.workspace.swap(flat(self.tests), self.base)
                    self.confirm("old tests on the old code", self.old_on_new, old_tests)
                self.sort_deleted()
        finally:
            self.workspace.restore()

    def inputs(self):
        return [change for change in self.rest if any(path and (BUILD_INPUT.search(path) or DEPENDENCIES.search(path)) for path in change)]

    def without_everything(self, side, new_tests):
        """Judge a fix again whose tests pass on the old code: the fix may be in a library version, a build script or a submodule."""
        if not side.ran or side.failed or side.unusable or side.problems:
            return side
        submodules = [new for _, new in self.rest if new and run_git(self.root, "ls-tree", "HEAD", "--", new).startswith("160000 ")]
        if submodules:
            side.problems.append(f"the change also moves {submodules[0]}, and this check cannot put a submodule back")
            return side
        inputs = self.inputs()
        if not inputs:
            return side
        dependencies = sorted(path for path in flat(inputs) if DEPENDENCIES.search(path))
        if dependencies and not self.config.setup:
            side.problems.append(f"the change also edits {dependencies[0]}, and no setup command says how to install the old dependencies")
            return side
        self.workspace.swap(flat(inputs), self.base)
        problem = prepare(self.config, self.root, self.logs)
        if not problem:
            side = self.experiment("new tests on the old code and its old dependencies", new_tests, self.base)
        self.workspace.swap(flat(inputs), "HEAD")
        problem = problem or prepare(self.config, self.root, self.logs)
        if problem:
            side.problems.append(problem)
        return side

    def sort_deleted(self):
        """Find the deleted tests among the results of the old tests, and take the failed ones out of the other failures."""
        gone = self.deleted_tests()
        self.deleted["tests"] = len(gone)
        for owner, path, case in gone:
            failed = [one for one in self.old_on_new.failed if self.is_result_of(one, owner, path, case)]
            passed = any(self.is_result_of(one, owner, path, case) for one in self.old_on_new.passed)
            self.deleted["failed"] += failed
            self.deleted["passed"] += not failed and passed
            self.deleted["not_run"] += not failed and not passed
            self.old_on_new.failed = [one for one in self.old_on_new.failed if one not in failed]

    def deleted_tests(self):
        """Return [((place, class), path, test)] for each test that no longer exists; a renamed or moved test still does."""
        sides = []
        for commit, paths in ((self.base, [old for old, _ in self.tests]), (self.repository.head, [new for _, new in self.tests])):
            found = []
            for path in paths:
                tool = next((tool for tool in self.tools if path and tool.owns(path)), None)
                if tool:
                    text = self.repository.read(commit, path) or ""
                    # The file name need not be the class name; tests in an abstract class run in its subclasses and have no class of their own
                    scopes = test_scopes(path, text) if isinstance(tool, Gradle) else []
                    place = tool.module_of(path) if isinstance(tool, Gradle) else ""
                    found += [((place, next((name for name, first, last in scopes if first <= case.line <= last), None)), path, case)
                              for case in cases(path, text, self.config.switched_off)]
            sides.append(found)
        # Match equal names of the same class first, so that another class with a test of that name is not mistaken for it
        def key(entry):
            (place, name), path, case = entry
            return (place, name or path, case.name)
        before, after = ([entry for entry in side if key(entry) not in {key(other) for other in others}] for side, others in (sides, sides[::-1]))
        left = {id(case) for case in pair([case for _, _, case in before], [case for _, _, case in after])[1]}
        # A test that was switched off before did not say anything about the code
        return [(owner, path, case) for owner, path, case in before if id(case) in left and not case.off]

    @staticmethod
    def is_result_of(result, owner, path, case):
        place, name = owner
        if suffix(path) in (".kt", ".java"):
            # A parameterized test has [0] or similar behind its name
            prefix = rf"^{re.escape(name)}(?:\$[^.]+)?\." if name else r"\."
            return result.place == place and re.search(rf"{prefix}{re.escape(case.name)}(?:[\[(]|$)", result.id) is not None
        if result.file and result.file != path:
            return False
        if suffix(path) in (".py", ".go"):
            return re.split(r'[\[/]', result.name)[0] == case.name

        def squash(text):
            return re.sub(r'\W+', "", text)
        return squash(case.name) in (squash(result.name), squash(result.id)) or squash(result.id).endswith(squash(case.name))


def named(results):
    return [f"{one.id}: {one.message}" if one.message else one.id for one in results]


def first_lines(problems):
    return [problem.splitlines()[0] for problem in problems]


def judge(verification):
    """Return ([{kind, blocking, title, explanation, tests}], state of the regression proof)."""
    intent = verification.config.intent(verification.title)
    new_on_old, old_on_new = verification.new_on_old, verification.old_on_new
    found, proof = [], "not-a-fix" if intent != "fix" else "no-test"

    def add(kind, blocking, title, explanation, tests):
        found.append({"kind": kind, "blocking": blocking, "title": title, "explanation": explanation, "tests": tests})

    if new_on_old is not None:
        if new_on_old.failed:
            proof = "proven" if intent == "fix" else proof
            add("covered", False, "Covered", "These tests fail without the change and pass with it, so they notice when it breaks again."
                if verification.control else "These tests fail without the change, so they notice when it breaks again.", named(new_on_old.failed))
        # One that does not compile, or that fails everywhere, may be the very test that proves the fix; the others passing says nothing then
        elif new_on_old.ran and not new_on_old.problems and not new_on_old.unusable and not new_on_old.unstable:
            proof = "refuted" if intent == "fix" else proof
            add("not-covered", intent == "fix", "The changed tests also pass without the change",
                "They do not show that anything was fixed. Write a test that fails on the old code, at the place where users meet the problem.",
                [one.id for one in new_on_old.passed])
        elif new_on_old.unusable or new_on_old.problems:
            proof = "unprovable" if intent == "fix" else proof
            add("unprovable", False, "Not provable with these tests",
                "They only fit the new code, so nobody has seen them fail. A test through an entry point that already existed would prove the change.",
                first_lines(new_on_old.problems) + new_on_old.unusable)
        elif new_on_old.unstable:
            proof = "unprovable" if intent == "fix" else proof
        if new_on_old.unstable:
            add("unstable", False, "Tests that fail with and without the change", "They prove nothing until they pass on the new code.", named(new_on_old.unstable))
    if old_on_new is not None:
        if old_on_new.problems or old_on_new.unusable:
            add("incomparable", False, "The old tests could not all be compared",
                "Nobody knows whether these still pass: they only fit the old code, or something around them does not compile. "
                "Check that their new version still expects the same results.", first_lines(old_on_new.problems) + old_on_new.unusable)
        if verification.deleted["failed"]:
            add("deleted-fails", True, "Deleted tests that would fail now",
                "The behavior they describe changed or broke. Restore them, or change the expected result.", named(verification.deleted["failed"]))
        if old_on_new.failed:
            refactor = intent == "refactor"
            add("changed-behavior", refactor, "Behavior that changed", "The previous version of these tests fails on the new code. "
                + ("A refactor must not change behavior." if refactor else "Check that each change is intended."), named(old_on_new.failed))
        if old_on_new.unstable:
            add("unstable", False, "Old tests that already failed before", "They fail on the old code as well, so the change is not to blame.", named(old_on_new.unstable))
    if verification.not_owned:
        add("not-run", False, "Tests that no runner was configured for", "Add a [[verify.runner]] to neriguard.toml to compare them.", verification.not_owned)
    return found, proof
