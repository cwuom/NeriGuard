"""Run the tests of one version against the code of the other, and report what that shows.

New tests on the old code: a fix is only proven when one of its tests fails without it.
Old tests on the new code: every failure is behavior that changed, however the test was edited or deleted since.
A failure only counts when the same test passes where test and code belong together, so a broken or flaky test proves nothing.

The checkout is changed while this runs and put back afterwards, so it has to be clean.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
import hashlib
import os
from pathlib import Path
import re
import unicodedata

from .case import pair, words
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
    # Tests that failed, but gave no result where test and code belong together
    unconfirmed: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    problems: list = field(default_factory=list)

    @property
    def ran(self):
        return bool(self.passed or self.failed)

    def add(self, other):
        for name in ("passed", "failed", "unusable", "unstable", "unconfirmed", "skipped", "problems"):
            getattr(self, name).extend(getattr(other, name))


class Workspace:
    """Swap files of the checkout between two commits and put everything back.

    Nothing that this check did not write itself is lost: in_the_way() refuses to start where unknown files are, and a file
    that somebody saves while the tests run is copied to a folder before it is replaced.
    """

    def __init__(self, root, changed=(), saved=None):
        self.root, self.saved = root, saved
        self.touched, self.trees = set(), {}
        # What this check last left at a path, and the files that had something else there later
        self.left, self.kept = {}, []
        # A file that became a folder or a link takes the place of others: these only move together
        self.places = defaultdict(set)
        changed = set(changed)
        for path in changed:
            for parent in Path(path).parents:
                if parent.as_posix() in changed:
                    self.places[path].add(parent.as_posix())
                    self.places[parent.as_posix()].add(path)

    def tracked(self, commit):
        if commit not in self.trees:
            self.trees[commit] = set(run_git(self.root, "ls-tree", "-r", "--name-only", "-z", commit).split("\0")) - {""}
        return self.trees[commit]

    def behind_link(self, path):
        """Whether a folder of this path is a symbolic link, so that the path leads somewhere else."""
        return any((self.root / parent).is_symlink() for parent in Path(path).parents)

    def digest(self, path):
        """Return what lies at a path, or None for nothing."""
        target = self.root / path
        if self.behind_link(path):
            return None
        if target.is_symlink():
            return "-> " + os.readlink(target)
        return hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else None

    def remember(self, paths):
        self.left.update((path, self.digest(path)) for path in paths)

    def keep_edits(self, paths):
        """Copy files that changed since this check wrote them: somebody saved them, or the tests themselves write there."""
        for path in sorted(paths):
            now = self.digest(path) if path in self.left else None
            if now is None or now == self.left[path] or self.saved is None:
                continue
            copy = self.saved / path
            number = 1
            while os.path.lexists(copy):
                number += 1
                copy = self.saved / f"{path}.{number}"
            copy.parent.mkdir(parents=True, exist_ok=True)
            if now.startswith("-> "):
                copy.write_text(now, encoding="utf-8")
            else:
                copy.write_bytes((self.root / path).read_bytes())
            self.kept.append((path, copy))

    def swap(self, paths, commit):
        """Make these files the ones of a commit; without a commit they are removed."""
        paths = set(paths)
        paths |= {other for path in paths for other in self.places.get(path, ())}
        self.keep_edits(paths)
        self.touched |= paths
        present = paths & self.tracked(commit) if commit else set()
        # Delete before writing: when a folder became a symbolic link, old contents must not be written through it to somewhere else
        for path in sorted(paths - present, reverse=True):
            target = self.root / path
            # The link that took the place of this folder may be there already
            if self.behind_link(path):
                continue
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
        self.remember(paths)

    def restore(self):
        if self.touched:
            self.swap(self.touched, "HEAD")
            self.touched.clear()


def lies_there(target):
    """Whether something has exactly this name: where case does not matter, price.py also answers to Price.py."""
    try:
        return unicodedata.normalize("NFC", target.name) in {unicodedata.normalize("NFC", name) for name in os.listdir(target.parent)}
    except OSError:
        return False


def in_the_way(root, workspace, paths):
    """Return places this check would write to although git does not know what is there."""
    present, found = workspace.tracked("HEAD"), set()
    for path in paths:
        parents = [parent for parent in Path(path).parents if parent != Path(".")]
        links = [parent for parent in parents if (root / parent).is_symlink()]
        # A link or file that this change replaces is fine; any other one leads the contents somewhere else, or would have to go
        found |= {link.as_posix() for link in links if link.as_posix() not in paths}
        found |= {parent.as_posix() for parent in parents if parent not in links and parent.as_posix() not in present
                  and (root / parent).is_file() and lies_there(root / parent)}
        target = root / path
        if links or path in present or not lies_there(target):
            continue
        if target.is_dir() and not target.is_symlink():
            # git would clear the whole folder to write a file of this name
            inside = {(Path(folder) / name).relative_to(root).as_posix() for folder, folders, names in os.walk(target)
                      for name in (*names, *(one for one in folders if (Path(folder) / one).is_symlink()))}
            found |= inside - present
        else:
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
        self.logs = logs
        changes = [change for change in self.changes() if not config.ignored(change[1] or change[0])]
        self.workspace = Workspace(root, flat(self.repository.changes), logs / "changed-while-running")
        self.tests = [change for change in changes if config.is_test(change[1] or change[0])]
        self.shipped = [change for change in changes if change not in self.tests and (
            config.is_product(change[1] or change[0]) or ALWAYS_SHIPPED.search(change[1] or change[0]))]
        self.rest = [change for change in changes if change not in self.shipped and change not in self.tests]
        self.known = self.workspace.tracked("HEAD") | self.workspace.tracked(self.base)
        self.tools = make(config, root, logs, self.known, flat(self.tests))
        self.test_files = {Path(path).name for path in self.known if config.is_test(path)}
        self.runs = []
        self.new_on_old = self.old_on_new = None
        # Whether the dependencies of the old commit are installed at the moment
        self.outdated = False
        self.deleted = {"tests": 0, "failed": [], "passed": 0, "unclear": 0}
        self.gone, self.fresh = None, None
        self.not_owned = sorted(path for path in flat(self.tests) if path.endswith(SOURCES) and not any(tool.owns(path) for tool in self.tools)
                                and self.holds_tests(path))

    def changes(self):
        """Return the changed files. A test that is renamed so that nobody finds it any more is a deleted test, and the other way round."""
        found = []
        for old, new in self.repository.changes:
            apart = old and new and self.config.is_test(old) != self.config.is_test(new)
            found += [(old, None), (None, new)] if apart else [(old, new)]
        return found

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

    def start(self, experiment, number, chosen):
        """Run one tool; its results say which one they come from, for two tools may both have a test of the same name."""
        run = self.tools[number].run(chosen, self.test_files)
        run.results = [replace(one, tool=number) for one in run.results]
        self.record(experiment, self.tools[number], run)
        return run

    def experiment(self, name, paths, other):
        """Run the tests in these files with every tool."""
        side = Side()
        for number in range(len(self.tools)):
            side.add(self.with_tool(name, number, paths, other))
        return side

    def with_tool(self, name, number, paths, other):
        """Run the tests with one tool; those that do not compile against this version are left out and the rest runs again.

        Another test may need a helper from a file that was left out, so its version from the other commit takes its place first.
        When that does not compile either, the file goes.
        """
        tool = self.tools[number]
        remaining, replaced, side = {path for path in paths if tool.inside(path) is not None}, set(), Side()
        for _ in range(ROUNDS):
            chosen, left_out = tool.choose(remaining, side.unusable)
            if not chosen:
                return side
            self.say(f"{name}: running {sum(map(len, chosen.values())) if isinstance(chosen, dict) else len(chosen)} test {'classes' if isinstance(chosen, dict) else 'files'} with {tool.name}")
            run = self.start(name, number, chosen)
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
        side.skipped = [one for one in run.results if one.status == "skipped"]
        side.unusable += [one.id for one in run.results if one.status == "unusable"]
        if other == self.base:
            self.without_old_helpers(side, tool, {path for path in replaced if not self.holds_tests(path)})
        # Another module that does not compile changes nothing about the results that are there
        if run.broken - ours:
            side.problems.append(f"{len(run.broken)} other files do not compile, for example {min(run.broken)}")
        elif run.problem and (side.ran or not side.unusable):
            side.problems.append(run.problem)
        if left_out:
            side.problems.append(f"{len(left_out)} more tests use a changed test helper and were not run, for example {left_out[0]}")
        return side

    def without_old_helpers(self, side, tool, helpers):
        """Take out failures of new tests that ran with the old version of a helper: that may be why they fail, and not the old code."""
        if not helpers or not side.failed:
            return
        chosen, left_out = tool.choose(helpers)
        users = [one for one in side.failed if left_out or (
            one.owner.split("$")[0] in chosen.get(one.place, ()) if isinstance(chosen, dict) else not one.file or one.file in chosen)]
        side.failed = [one for one in side.failed if one not in users]
        side.unusable += [f"{one.id}: ran with the old version of {min(helpers)}" for one in users]

    def confirm(self, name, side, paths):
        """Keep only failures of tests that pass where they belong: test and code of the same version are checked out now."""
        if not side.failed or not self.control:
            return

        def key(one):
            return one.tool, one.place, one.file, one.id

        passed, failed = set(), set()
        for number, tool in enumerate(self.tools):
            ours = [one for one in side.failed if one.tool == number]
            chosen = self.only(tool, ours, paths) if ours else None
            if chosen:
                self.say(f"{name}: running the {len(ours)} failed tests again where they belong")
                run = self.start(name, number, chosen)
                passed |= {key(one) for one in run.results if one.status == "passed"}
                failed |= {key(one) for one in run.results if one.status == "failed"}
                if run.problem:
                    side.problems.append(f"{name}: {run.problem}")
        side.unstable += [one for one in side.failed if key(one) in failed]
        side.unconfirmed += [one for one in side.failed if key(one) not in passed | failed]
        side.failed = [one for one in side.failed if key(one) in passed - failed]

    @staticmethod
    def only(tool, results, paths):
        """Choose just the test classes or files that these results come from."""
        if isinstance(tool, Gradle):
            chosen = {}
            for one in results:
                chosen.setdefault(one.place, set()).add(one.owner.split("$")[0])
            return {module: sorted(classes) for module, classes in chosen.items()}
        everything = tool.choose({path for path in paths if tool.inside(path) is not None})[0]
        files = {one.file for one in results}
        return everything & files if all(files) else everything

    def run(self):
        """Do all experiments and leave the checkout as it was."""
        new_tests, old_tests = {new for _, new in self.tests if new}, {old for old, _ in self.tests if old}
        self.workspace.remember(flat(self.repository.changes))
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
                    self.workspace.swap(flat(self.shipped), self.base)
                    problem = self.old_inputs()
                    # Files that were put aside because they do not compile with the new code fit the old one
                    self.workspace.swap(flat(self.tests), self.base)
                    if problem:
                        self.old_on_new.problems.append(problem)
                        self.old_on_new.unconfirmed, self.old_on_new.failed = self.old_on_new.failed, []
                    else:
                        self.confirm("old tests on the old code", self.old_on_new, old_tests)
                self.sort_deleted()
        finally:
            self.workspace.restore()
            problem = self.new_dependencies()
            if problem:
                self.say(f"the dependencies of the old commit are still installed: {problem}")

    def new_dependencies(self):
        """Install the dependencies of HEAD again after its files are back; also after a failure, for half of the old ones may be there."""
        if not self.outdated:
            return ""
        self.outdated = False
        return prepare(self.config, self.root, self.logs)

    def old_inputs(self):
        """Check out what the build reads besides the code as it was, with the old dependencies. Return a problem or ""."""
        inputs = flat(self.inputs())
        dependencies = sorted(path for path in inputs if DEPENDENCIES.search(path))
        if dependencies and not self.config.setup:
            return f"the change also edits {dependencies[0]}, and no setup command says how to install the old dependencies"
        self.workspace.swap(inputs, self.base)
        if not inputs or not self.config.setup:
            return ""
        self.outdated = True
        return prepare(self.config, self.root, self.logs)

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
        if not self.inputs():
            return side
        problem = self.old_inputs()
        if not problem:
            side = self.experiment("new tests on the old code and its old dependencies", new_tests, self.base)
        self.workspace.swap(flat(self.inputs()), "HEAD")
        side.problems += [one for one in (problem, self.new_dependencies()) if one]
        return side

    def sort_deleted(self):
        """Find the deleted tests among the results of the old tests, and take the failed ones out of the other failures."""
        self.compare_tests()
        self.deleted["tests"] = len(self.gone)
        for owner, path, case in self.gone:
            failed = [one for one in self.old_on_new.failed if self.is_result_of(one, owner, path, case)]
            passed = any(self.is_result_of(one, owner, path, case) for one in self.old_on_new.passed)
            if failed:
                # A test with several rows of input is still one test
                more = f" (and {len(failed) - 1} more rows)" if len(failed) > 1 else ""
                self.deleted["failed"].append(replace(failed[0], message=failed[0].message + more))
            self.deleted["passed"] += not failed and passed
            self.deleted["unclear"] += not failed and not passed
            self.old_on_new.failed = [one for one in self.old_on_new.failed if one not in failed]

    def tests_at(self, commit, paths):
        """Return [((place, class), path, test)] for the tests of these files that a tool can run."""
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
        return found

    def compare_tests(self):
        """Find the tests that no longer exist, and those that are new or edited; a renamed or moved test still exists."""
        if self.gone is not None:
            return
        before, after = self.tests_at(self.base, [old for old, _ in self.tests]), self.tests_at(self.repository.head, [new for _, new in self.tests])
        waiting, left, edited = defaultdict(list), [], []

        # Match equal names of the same class first, so that another class with a test of that name is not mistaken for it
        def key(entry):
            (place, name), path, case = entry
            return place, name or path, case.scope, case.name

        for entry in after:
            waiting[key(entry)].append(entry)
        for entry in before:
            if waiting[key(entry)]:
                other = waiting[key(entry)].pop(0)
                edited += [other] * (words(entry[2].body) != words(other[2].body))
            else:
                left.append(entry)
        rest = {id(entry[2]): entry for entries in waiting.values() for entry in entries}
        pairs, deleted, added = pair([case for _, _, case in left], [case for _, _, case in rest.values()])
        deleted = {id(case) for case in deleted}
        # A test that was switched off before did not say anything about the code
        self.gone = [entry for entry in left if id(entry[2]) in deleted and not entry[2].off]
        self.fresh = edited + [rest[id(case)] for case in (*added, *(new for _, new in pairs))]

    def waiting_tests(self):
        """Return the names of new or edited tests that were skipped on the old code: any of them may be the one that proves a fix."""
        if not self.new_on_old or not self.new_on_old.skipped:
            return []
        self.compare_tests()
        return [one.id for one in self.new_on_old.skipped if any(self.is_result_of(one, *entry) for entry in self.fresh)]

    @staticmethod
    def is_result_of(result, owner, path, case):
        place, name = owner
        if suffix(path) in (".kt", ".java"):
            # A parameterized test has [0] or similar behind its name
            inner = "".join(rf"\${re.escape(one)}" for one in case.scope.split(".")[1:])
            prefix = rf"^{re.escape(name)}{inner if case.scope else r'(?:\$[^.]+)?'}\." if name else r"\."
            return result.place == place and re.search(rf"{prefix}{re.escape(case.name)}(?:[\[(]|$)", result.id) is not None
        if result.file and result.file != path:
            return False
        if suffix(path) in (".py", ".go"):
            inside = not case.scope or f".{result.owner}".endswith("." + case.scope)
            return inside and re.split(r'[\[/]', result.name)[0] == case.name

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
        waiting = verification.waiting_tests()
        if new_on_old.failed:
            proof = proof if intent != "fix" else "proven" if verification.control else "unconfirmed"
            add("covered", False, "Covered", "These tests fail without the change and pass with it, so they notice when it breaks again."
                if verification.control else "These tests fail without the change. This run did not check whether they pass with it.", named(new_on_old.failed))
        # Whatever did not run or gave no clear result may be the very test that proves the fix; the others passing says nothing then
        elif new_on_old.ran and not (new_on_old.problems or new_on_old.unusable or new_on_old.unstable or new_on_old.unconfirmed or waiting or verification.not_owned):
            proof = "refuted" if intent == "fix" else proof
            add("not-covered", intent == "fix", "The changed tests also pass without the change",
                "They do not show that anything was fixed. Write a test that fails on the old code, at the place where users meet the problem.",
                [one.id for one in new_on_old.passed])
        elif new_on_old.unusable or new_on_old.problems or new_on_old.unconfirmed or waiting:
            proof = "unprovable" if intent == "fix" else proof
            add("unprovable", False, "Not provable with these tests",
                "They only fit the new code, were skipped or gave no result, so nobody has seen them fail. A test through an entry point that already existed would prove the change.",
                first_lines(new_on_old.problems) + new_on_old.unusable + named(new_on_old.unconfirmed) + [f"{name}: skipped" for name in waiting])
        elif new_on_old.unstable or new_on_old.ran:
            proof = "unprovable" if intent == "fix" else proof
        if new_on_old.unstable:
            add("unstable", False, "Tests that fail with and without the change", "They prove nothing until they pass on the new code.", named(new_on_old.unstable))
    if proof == "no-test" and verification.not_owned:
        proof = "unprovable"
    if old_on_new is not None:
        if old_on_new.problems or old_on_new.unusable or old_on_new.unconfirmed:
            add("incomparable", False, "The old tests could not all be compared",
                "Nobody knows whether these still pass: they only fit the old code, something around them does not compile, or they gave no result on the old code. "
                "Check that their new version still expects the same results.", first_lines(old_on_new.problems) + old_on_new.unusable + named(old_on_new.unconfirmed))
        confirmed = "The previous version of these tests fails on the new code. " if verification.control else \
            "The previous version of these tests fails on the new code; this run did not check whether it passed on the old one. "
        if verification.deleted["failed"]:
            add("deleted-fails", True, "Deleted tests that would fail now",
                "The behavior they describe changed or broke. Restore them, or change the expected result.", named(verification.deleted["failed"]))
        if old_on_new.failed:
            refactor = intent == "refactor"
            add("changed-behavior", refactor, "Behavior that changed", confirmed
                + ("A refactor must not change behavior." if refactor else "Check that each change is intended."), named(old_on_new.failed))
        if old_on_new.unstable:
            add("unstable", False, "Old tests that already failed before", "They fail on the old code as well, so the change is not to blame.", named(old_on_new.unstable))
    if verification.not_owned:
        add("not-run", False, "Tests that no runner was configured for", "Add a [[verify.runner]] to neriguard.toml to compare them.", verification.not_owned)
    return found, proof
