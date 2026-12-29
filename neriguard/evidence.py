"""Run the tests of one version against the code of the other, and report what that shows.

New tests on the old code: a fix is only proven when one of its tests fails without it.
Old tests on the new code: every failure is behavior that changed, however the test was edited or deleted since.
New tests that do not compile on the old code: they run on the new code without what is inside of its changed functions.
A failure only counts when the same test passes where test and code belong together, so a broken or flaky test proves nothing.

The checkout is changed while this runs and put back afterwards, so it has to be clean.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
import hashlib
from itertools import chain
import os
from pathlib import Path
import re
import time
import unicodedata

from .blame import fails_over_behavior
from .case import SOMETIMES, pair
from .gitrepo import Repository, run_git
from .gradle import Gradle, test_scopes
from .indifferent import CONTROL, WRONG_ANSWERS, WrongAnswers
from .interrupted import MAY_BE_THE_ERROR, NO_START
from .outline import suffix
from .parts import Mixture
from .runners import prepare, tools
from .rust import file_of
from .testsuite import JVM, SOURCES, cases
from .worthless import Judge, chunks_of, masked_like


INSTALLING = "installing the dependencies"
WITHOUT_INSIDE = "new tests without the inside of the change"
# Besides the code itself, these change what a test does
BUILD_INPUT = re.compile(r'(?:^|/)(?:src/debug|build-logic|buildSrc|\.mvn)/|^gradle/|\.gradle(?:\.kts)?$|(?:^|/)(?:gradle\.properties|pom\.xml|(?:gradlew|mvnw)(?:\.(?:bat|cmd))?)$')
DEPENDENCIES = re.compile(r'(?:^|/)(?:requirements[\w.-]*\.(?:txt|in)|pyproject\.toml|setup\.(?:py|cfg)|(?:uv|poetry|Pipfile|package-lock|npm-shrinkwrap|yarn|pnpm-lock|bun|Cargo)\.?(?:lock|json|yaml|lockb)?|package\.json|go\.(?:mod|sum)|Cargo\.toml)$')
OWN_VERSION = re.compile(r'\s*["\']?version["\']?\s*[:=]')
ALWAYS_SHIPPED = re.compile(r'(?:^|/)src/main/')
ROUNDS = 5
# A report without file names may still name the file in the class of a test
FILE_NAME = re.compile(r'(?<![\w./\\-])[\w./\\-]*\.(?:[cm]?[jt]sx?|go|swift)\b')
WORDS = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|\w+|[^\w\s]')
# What a title of a test with a table leaves open: "adds %i", "adds $a", "adds ${a}"
PLACEHOLDER = re.compile(r'%[a-zA-Z%#]|\$\{[^}]*\}|\$[\w.]+')


class Everywhere:
    """Holds the name of every file: in a mixture of two versions, something that is missing says nothing, wherever it is missing."""

    def __contains__(self, name):
        return True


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
    # Every result of the last run, whatever became of it
    seen: list = field(default_factory=list)
    problems: list = field(default_factory=list)

    @property
    def ran(self):
        return bool(self.passed or self.failed)

    def add(self, other):
        for name in ("passed", "failed", "unusable", "unstable", "unconfirmed", "seen", "problems"):
            getattr(self, name).extend(getattr(other, name))

    def distrust(self, problem):
        """Take back every failure: something went wrong around the tests."""
        self.problems.append(problem)
        self.unconfirmed, self.failed = self.unconfirmed + self.failed, []


@dataclass(frozen=True)
class Place:
    """A test and where a tool finds it."""
    tool: int
    place: str
    # The class of a Kotlin or Java test; tests in an abstract class run in its subclasses and have none of their own
    owner: str | None
    path: str
    case: object
    # Whether it is the only test of its class with a table of input
    only_table: bool = False


class Workspace:
    """Swap files of the checkout between two commits and put everything back.

    Nothing that this check did not write itself is lost: in_the_way() refuses to start where unknown files are, and a file
    that somebody saves while the tests run is copied to a folder before it is replaced.
    """

    def __init__(self, root, changed=(), saved=None):
        self.root, self.saved = root, saved
        self.touched, self.trees = set(), {}
        # Files that are neither the old nor the new version now
        self.mixed = set()
        # What this check last left at a path, and the files that had something else there later
        self.left, self.kept = {}, []
        # A file that became a folder or a link takes the place of others: these only move together
        self.places = defaultdict(set)
        # Files that disappeared while the tests ran: putting them back must not make that forgotten
        self.vanished = set()
        changed = set(changed)
        # Where upper and lower case are the same file, Price.py cannot go without price.py
        spelled = defaultdict(set)
        for path in changed:
            spelled[path.casefold()].add(path)
        for names in spelled.values():
            if len(names) > 1 and len({(one.stat().st_dev, one.stat().st_ino) for one in map(Path(root).joinpath, names) if one.exists()}) == 1 \
                    and all((Path(root) / name).exists() for name in names):
                for name in names:
                    self.places[name] |= names - {name}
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

    def edited(self):
        """Return the files that no longer are what this check left there."""
        return sorted(self.vanished | {path for path, _ in self.kept} | {path for path, known in self.left.items() if self.digest(path) != known})

    def keep_edits(self, paths):
        """Copy files that changed since this check wrote them: somebody saved them, or the tests themselves write there."""
        for path in sorted(paths):
            now = self.digest(path) if path in self.left else None
            if now is not None and now != self.left[path]:
                self.keep(path, now)
            elif now is None and self.left.get(path) is not None:
                self.vanished.add(path)

    def keep_inside(self, folder):
        """Copy what appeared in a folder since the start: git clears the folder to put a file in its place."""
        if (self.root / folder).is_dir() and not (self.root / folder).is_symlink() and not self.behind_link(folder):
            for path in sorted(one.relative_to(self.root).as_posix() for one in (self.root / folder).rglob("*") if one.is_symlink() or one.is_file()):
                self.keep(path, self.digest(path) or "-> " + os.readlink(self.root / path))

    def keep(self, path, now):
        if self.saved is None:
            return
        copy, number = self.saved / path, 1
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
        for path in sorted(present):
            self.keep_inside(path)
            # Everything that this check knows is gone by now: a file at the place of a folder is somebody's, and git would replace it
            for parent in Path(path).parents:
                if (self.root / parent).is_file() and not self.behind_link(parent) and parent.as_posix() not in {name for name, _ in self.kept}:
                    self.keep(parent.as_posix(), self.digest(parent))
        if present:
            # git writes them, so links, executable bits and line endings are the same as after a checkout; the index stays as it is
            run_git(self.root, "--literal-pathspecs", "restore", "--worktree", f"--source={commit}", "--pathspec-from-file=-", "--pathspec-file-nul",
                    input="\0".join(sorted(present)).encode("utf-8"))
        self.remember(paths)

    def write(self, texts):
        """Put these texts at their paths; what an earlier call wrote elsewhere becomes the version of HEAD again."""
        self.swap(self.mixed - set(texts), "HEAD")
        self.keep_edits(texts)
        self.touched |= set(texts)
        self.mixed = set(texts)
        for path, text in texts.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text, encoding="utf-8", newline="")
        self.remember(texts)

    def free(self, path):
        """Whether a file that is gone could come back: nothing else has its place, or the place of a folder above it."""
        return not self.behind_link(path) and not os.path.lexists(self.root / path) and not any((self.root / parent).is_file() for parent in Path(path).parents)

    def restore(self):
        self.mixed = set()
        if self.touched:
            self.swap(self.touched, "HEAD")
            self.touched.clear()


def lies_there(root, path, known):
    """Whether something is at a path that git does not know. Where case does not matter, price.py also answers to a Price.py, which is fine if git has that one."""
    target = root / path
    try:
        names = {unicodedata.normalize("NFC", name) for name in os.listdir(target.parent)} if os.path.lexists(target) else set()
    except OSError:
        return False
    name = unicodedata.normalize("NFC", target.name)
    spelled = [name] if name in names else [one for one in names if one.casefold() == name.casefold()]
    return bool(spelled) and not any((Path(path).parent / one).as_posix() in known for one in spelled)


def in_the_way(root, workspace, paths):
    """Return places this check would write to although git does not know what is there."""
    present, found = workspace.tracked("HEAD"), set()
    for path in paths:
        parents = [parent for parent in Path(path).parents if parent != Path(".")]
        links = [parent for parent in parents if (root / parent).is_symlink()]
        # A link or file that this change replaces is fine; any other one leads the contents somewhere else, or would have to go
        found |= {link.as_posix() for link in links if link.as_posix() not in paths}
        found |= {parent.as_posix() for parent in parents if parent not in links and parent.as_posix() not in present
                  and (root / parent).is_file() and lies_there(root, parent, present)}
        target = root / path
        if links or path in present or not lies_there(root, path, present):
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
        # The dependencies are not just another file: they have to be installed after a swap
        self.shipped = [change for change in changes if change not in self.tests and not DEPENDENCIES.search(change[1] or change[0]) and (
            config.is_product(change[1] or change[0]) or ALWAYS_SHIPPED.search(change[1] or change[0]))]
        self.rest = [change for change in changes if change not in self.shipped and change not in self.tests]
        self.known = self.workspace.tracked("HEAD") | self.workspace.tracked(self.base)
        self.tools = make(config, root, logs, self.known, flat(self.tests))
        self.test_paths = {path for path in self.known if config.is_test(path)}
        self.test_files = {Path(path).name for path in self.test_paths}
        self.runs, self.interrupted = [], []
        self.new_on_old = self.old_on_new = None
        # The new tests on the new code without the inside of its changes, and what was taken out
        self.taken_out, self.mixture = None, None
        self.noticed, self.unnoticed = [], []
        # The tests that fail without the part that was found
        self.witnesses = []
        self.no_parts = ""
        # Whether the dependencies of the old commit are installed at the moment
        self.outdated = False
        self.deleted = {"tests": 0, "failed": [], "passed": 0, "unclear": 0}
        self.gone, self.fresh, self.added = None, None, []
        self.always_shipped = ALWAYS_SHIPPED
        # The new tests while the functions that they call give wrong answers
        self.wrong = WrongAnswers(self)
        # How many tests of the changed files have the same name, at both commits
        self.names, self.new_names = Counter(), Counter()
        self.not_owned = sorted(path for path in flat(self.tests) if path.endswith(SOURCES) and not any(tool.owns(path) for tool in self.tools)
                                and self.holds_tests(path))
        # Only a test that is new or asks something else can be the one that shows the fix
        self.untried = [new for old, new in self.tests if new in self.not_owned and self.says(self.repository.after(new), new) - self.says(self.repository.before(old), old)]
        self.beside = self.tests_beside_the_code()

    def changes(self):
        """Return the changed files. A test that is renamed so that nobody finds it any more is a deleted test, and the other way round."""
        found = []
        for old, new in self.repository.changes:
            apart = old and new and self.config.is_test(old) != self.config.is_test(new)
            found += [(old, None), (None, new)] if apart else [(old, new)]
        return found

    def holds_tests(self, path):
        text = self.repository.after(path) or self.repository.before(path) or ""
        return bool(cases(path, text, self.config.switched_off, self.config.collected(path)))

    def tests_beside_the_code(self):
        """Return the files whose new or edited tests stand next to the code. Files are swapped as a whole, so these tests never meet the other version of it."""
        if not any(path.endswith(".rs") for path in flat(self.shipped)):
            return []
        apart = Repository(self.root, self.base, "HEAD", mixed=self.config.mixed)
        return sorted(file_of(new) for old, new in apart.changes if new and file_of(new) != new and not self.config.ignored(new) and self.says(apart.after(new), new) - self.says(apart.before(old), old))

    def says(self, text, path):
        """Return the tests of a file and what else stands around them, without imports, comments and the layout."""
        found = cases(path, text, self.config.switched_off, self.config.collected(path)) if text else []
        pieces = [one.text for one in chunks_of(path, text, found)] if text else []
        return Counter([(one.scope, one.name, wording(path, one.head), wording(path, one.body)) for one in found] + [wording(path, piece) for piece in pieces if piece.strip()])

    def worthwhile(self):
        """Whether there is anything to run: shipped code and tests changed together, or new tests call functions that can give wrong answers. In doubt there is."""
        if not self.shipped:
            return bool(self.config.wrong_answers and self.control and self.wrong.worthwhile())
        if any(tool.owns(path) for tool in self.tools for path in flat(self.tests)):
            return True
        # Which tests used a helper that is gone can only be seen in the old version, which is not checked out here
        return any(new is None for _, new in self.tests) or any(tool.choose({new for _, new in self.tests})[0] for tool in self.tools)

    def broke_off(self, experiment, tool, reason):
        """Keep in mind that nobody knows what this run would have said. Return why, or "" when that is a result as well."""
        old = experiment.startswith("new tests on the old code")
        # Without the change the tests may hang or crash, and a tool that only comes with the change is not there yet
        if not reason or old and (reason in MAY_BE_THE_ERROR or reason == NO_START and experiment.endswith("old dependencies")):
            return ""
        # These have their own limit of time, and without an answer everything is as if nobody had asked
        if experiment in (WITHOUT_INSIDE, WRONG_ANSWERS, CONTROL):
            return reason
        self.interrupted.append((experiment, f"{experiment}: {tool} {reason}"))
        return reason

    def record(self, experiment, tool, run):
        self.runs.append({
            "experiment": experiment, "tool": tool.name, "command": run.command, "exit_code": run.code, "seconds": round(run.seconds, 1),
            **{status: sum(one.status == status for one in run.results) for status in ("passed", "failed", "skipped", "unusable")},
            "not_compiling": sorted(run.broken), "problem": run.problem,
            "interrupted": self.broke_off(experiment, tool.name, run.interrupted), "log": run.log})

    def start(self, experiment, number, chosen, limit=None):
        """Run one tool; its results say which one they come from, for two tools may both have a test of the same name."""
        tool = self.tools[number]
        settings = tool.settings
        try:
            if limit is not None:
                tool.settings = replace(settings, timeout=max(1, min(settings.timeout, int(limit))))
            run = tool.run(chosen, self.test_files if limit is None else Everywhere())
        finally:
            tool.settings = settings
        run.results = [replace(one, tool=number) for one in run.results]
        self.record(experiment, tool, run)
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
        side.seen = run.results
        side.unusable += [one.id for one in run.results if one.status == "unusable"]
        # Only Gradle compiles a whole folder at once, so that a file with tests may lend its functions to others
        self.without_foreign_helpers(side, tool, {path for path in replaced if isinstance(tool, Gradle) or not self.holds_tests(path)}, "old" if other == self.base else "new")
        # Another module that does not compile changes nothing about the results that are there
        if run.broken - ours:
            side.problems.append(f"{len(run.broken)} other files do not compile, for example {min(run.broken)}")
        elif run.problem and (side.ran or not side.unusable):
            side.problems.append(run.problem)
        if left_out:
            side.problems.append(f"{len(left_out)} more tests use a changed test helper and were not run, for example {left_out[0]}")
        return side

    @staticmethod
    def without_foreign_helpers(side, tool, helpers, version):
        """Take out failures of tests that ran with the other version of a helper: that may be why they fail, and not the code."""
        if not helpers or not side.failed:
            return
        chosen, left_out = tool.users(helpers)
        users = [one for one in side.failed if left_out or (
            one.owner.split("$")[0] in chosen.get(one.place, ()) if isinstance(chosen, dict) else not one.file or one.file in chosen)]
        side.failed = [one for one in side.failed if one not in users]
        side.unusable += [f"{one.id}: ran with the {version} version of {min(helpers)}" for one in users]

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
        problem = ""
        try:
            if self.shipped and new_tests:
                self.new_on_old = self.on_the_old_code(new_tests)
                problem = self.restore()
                if problem:
                    self.new_on_old.distrust(problem)
                else:
                    self.confirm("new tests on the new code", self.new_on_old, new_tests)
                    if self.open_for_lack_of_code():
                        self.take_out(new_tests)
            if self.shipped and old_tests:
                # Nothing that runs with the wrong dependencies can be trusted
                self.old_on_new = Side(problems=[problem]) if problem else self.on_the_new_code(old_tests)
        finally:
            problem = self.restore()
            if problem:
                self.say(f"the dependencies of the old commit are still installed: {problem}")
                side = self.old_on_new or self.new_on_old
                if side is not None and problem not in side.problems:
                    side.problems.append(f"the dependencies of the old commit are still installed: {problem}")
        edited = self.workspace.edited()
        for side in (self.new_on_old, self.taken_out, self.old_on_new) if edited else ():
            if side is not None:
                side.distrust(f"{edited[0]} changed while the tests ran, so nobody knows which version they saw")
        if self.old_on_new is not None:
            self.sort_deleted()
        if self.config.wrong_answers and self.control and not edited and not problem:
            self.answer_wrongly()

    def answer_wrongly(self):
        """Ask whether the new tests notice wrong answers. Whatever goes wrong on the way, the other results stay."""
        try:
            self.wrong.run()
        except Exception as error:
            # This part reads code of any kind. A mistake in it must not cost what the others found, and nobody may take it for an answer
            self.wrong.fail(error)
        finally:
            self.restore()
        edited = self.workspace.edited()
        if edited:
            self.wrong = WrongAnswers(self)
            self.say(f"{WRONG_ANSWERS}: {edited[0]} changed while the tests ran, so nobody knows which version they saw")

    def restore(self):
        """Put the files of HEAD back, then its dependencies: setup commands may read any file. Return a problem or ""."""
        self.workspace.restore()
        problem = self.install() if self.outdated else ""
        self.outdated = bool(problem)
        return problem

    def on_the_old_code(self, new_tests):
        """Run the new tests without the change. Other changes only take back the shipped code; for a fix, the version of a library or a build script may be the fix."""
        name, problem = "new tests on the old code", ""
        fix = self.config.intent(self.title) == "fix"
        self.workspace.swap(flat(self.shipped), self.base)
        if fix and self.inputs():
            problem = self.old_inputs()
            if not problem:
                side = self.experiment(f"{name} and its old dependencies", new_tests, self.base)
                if side.failed or side.ran and not (side.unusable or side.problems):
                    return self.with_submodules(side)
                problem = "the new tests do not run with the old dependencies"
            # They may need a library that only the new version has
            wrong = self.restore()
            if wrong:
                return Side(problems=[wrong])
            self.workspace.swap(flat(self.shipped), self.base)
        side = self.experiment(name, new_tests, self.base)
        if problem and side.ran:
            # Old code with new dependencies is a mix that nobody ever used, so a failure in it shows no error that was there
            side.distrust(problem)
        return self.with_submodules(side) if fix else side

    def with_submodules(self, side):
        moved = [new for _, new in self.rest if new and run_git(self.root, "ls-tree", "HEAD", "--", new).startswith("160000 ")]
        if moved and not side.failed:
            side.problems.append(f"the change also moves {moved[0]}, and this check cannot put a submodule back")
        return side

    def open_for_lack_of_code(self):
        """Whether the tests of a fix leave it open because they do not fit the old code: then there is another way to ask them."""
        side = self.new_on_old
        return bool(side.unusable and not side.failed and self.config.parts and self.control and self.config.intent(self.title) == "fix")

    def take_out(self, new_tests):
        """Run the new tests on the new code without what is inside of its changed functions."""
        begun, name = time.monotonic(), WITHOUT_INSIDE
        until = begun + self.config.parts
        files = [(old, new) for old, new in self.shipped if new or self.workspace.free(old)]
        # Whatever is written to a link ends up in another file
        self.mixture = Mixture(files, lambda path, new: self.repository.before(path) if not new else None if (self.root / path).is_symlink() else self.repository.after(path))
        if not self.mixture.parts:
            self.no_parts = "Nothing could be taken out to try them without it: no function or value in Kotlin, Java or Python that was there before differs inside."
            return
        side, chosen, known = Side(), {}, {(one.tool, one.place, one.file, one.id) for one in self.new_on_old.passed}
        for number, tool in enumerate(self.tools):
            everything, left_out = tool.choose({path for path in new_tests if tool.inside(path) is not None})
            chosen[number] = self.not_passed(number, everything)
            side.problems += [f"{len(left_out)} more tests use a changed test helper and were not run, for example {one}" for one in left_out[:1]]
        runs, missing, lasted, late = [], [], 0, False
        for _ in range(ROUNDS):
            late = time.monotonic() + lasted > until
            if late or not self.mixture.active:
                break
            started = time.monotonic()
            runs, missing = self.try_out(name, chosen, self.mixture.active, until)
            lasted = time.monotonic() - started
            if not missing or not self.mixture.drop(missing, self.line_at):
                break
        for run in runs:
            side.seen += run.results
            side.passed += [one for one in run.results if one.status == "passed"]
            # A test that ran on the old code and passed cannot fail for lack of the change, only because the two versions do not fit together
            side.failed += [one for one in run.results if one.status == "failed" and (one.tool, one.place, one.file, one.id) not in known]
            side.unusable += [one.id for one in run.results if one.status == "unusable"]
            side.problems += [run.problem] * bool(run.problem)
        side.seen += [one for one in self.new_on_old.passed if one not in side.seen]
        if late and self.mixture.active:
            self.no_parts = f"The {self.config.parts} seconds for taking the change out ended before a version without its inside compiled. `parts` in the settings gives it more time."
        elif missing or not self.mixture.active:
            self.no_parts = "Without the inside of the change, the rest of it does not compile: " + first_lines([f"{path}:{line}{text}" for path, line, text in missing] or ["every part"])[0] + "."
        self.restore()
        self.confirm("new tests on the new code", side, new_tests)
        self.taken_out = side
        if side.failed:
            # The proof is there. Which part it was is worth as much time again, but no more
            now = time.monotonic()
            self.narrow(name, side.failed, new_tests, min(until, now + max(60, now - begun)), lasted)
            self.restore()

    def try_out(self, name, chosen, parts, until):
        """Run tests without these parts. Return (runs, what this mixture lacks)."""
        self.workspace.write(self.mixture.texts(parts))
        self.say(f"{name}: running them with {len(parts)} parts of the change taken out")
        runs = [self.start(name, number, tests, until - time.monotonic()) for number, tests in chosen.items() if tests]
        return runs, [error for run in runs for error in run.errors]

    def narrow(self, name, failed, new_tests, until, lasted):
        """Look for the part that these tests notice, by halves. Whatever can go without a failure on the way is not noticed by them."""
        chosen = {number: self.only(tool, ours, new_tests) for number, tool in enumerate(self.tools) if (ours := [one for one in failed if one.tool == number])}
        wanted, suspects = {(one.tool, one.place, one.id) for one in failed}, self.mixture.together(self.mixture.active)

        def notice(groups):
            """Return whether the tests fail without these parts, or None when nobody knows."""
            if time.monotonic() + lasted > until:
                return None
            runs, missing = self.try_out(name, chosen, list(chain(*groups)), until)
            if missing or any(run.problem for run in runs):
                return None
            found = [one for run in runs for one in run.results if one.status == "failed" and (one.tool, one.place, one.id) in wanted]
            # More tests may have failed before, only because so many old insides stood next to the new code
            self.witnesses = found or self.witnesses
            return bool(found)

        while len(suspects) > 1:
            middle = len(suspects) // 2
            passed = []
            for half in (suspects[:middle], suspects[middle:]):
                found = notice(half)
                if found:
                    suspects = half
                    break
                passed += half if found is False else []
            else:
                break
            self.unnoticed += chain(*passed)
        self.noticed = list(chain(*suspects))

    def not_passed(self, number, chosen):
        """Leave out the test classes or files that ran on the old code and passed: they do not miss the change."""
        def passed(wanted):
            results = [one for one in self.new_on_old.seen if one.tool == number and wanted(one)]
            return bool(results) and all(one.status == "passed" for one in results)

        if not isinstance(chosen, dict):
            return {path for path in chosen if not passed(lambda one: one.file == path)}
        kept = {module: [name for name in classes if not passed(lambda one: one.place == module and one.owner.split("$")[0] == name)] for module, classes in chosen.items()}
        return {module: classes for module, classes in kept.items() if classes}

    def line_at(self, path, number):
        """Return a line of a file as it is in the checkout now."""
        try:
            lines = (self.root / path).read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            return ""
        return lines[number - 1] if 0 < number <= len(lines) else ""

    def staying(self):
        """Say what of the change was still there without its inside, and may be what the tests are about."""
        tests = set(re.findall(r'\w+', " ".join(self.repository.after(new) or "" for _, new in self.tests if new)))

        def used(names):
            lines = [set(re.findall(r'\w+', line)) for path, line in self.repository.lines_with(*names) if self.config.is_product(path) or ALWAYS_SHIPPED.search(path)]
            # One line declares it
            return {name for name in names if sum(name in line for line in lines) > 1}

        return self.mixture.left(tests, used) + [f"{new or old}: a part of the build" for old, new in self.inputs()]

    def without_the_inside(self):
        """Return what the tests did without the inside of the change: "covered", "unnoticed", "not-covered" when nothing else of it was left, or "" when that is open."""
        side = self.taken_out
        if side is None or side.failed:
            return "" if side is None or self.text_only(side) else "covered"
        if self.no_parts or not side.ran or side.problems or side.unusable or side.unstable or side.unconfirmed or self.not_owned or self.beside or self.open_tests(side):
            return ""
        return "unnoticed" if self.staying() else "not-covered"

    def parts(self):
        """Return what became of the parts of the change, for the report."""
        if self.mixture is None:
            return {}
        return {"taken_out": list(map(str, self.mixture.active if self.taken_out else ())), "not_compiling": list(map(str, self.mixture.dropped)), "stayed": self.staying(),
                "noticed": list(map(str, self.noticed)), "unnoticed": list(map(str, self.unnoticed)), "problem": self.no_parts}

    def on_the_new_code(self, old_tests):
        """Run the old tests on the new code, and those that fail on the old code as well."""
        # New test files go as well, or they would not compile together with the old helpers
        self.workspace.swap(flat(self.tests), self.base)
        side = self.experiment("old tests on the new code", old_tests, "HEAD")
        if side.failed and self.control:
            self.workspace.swap(flat(self.shipped), self.base)
            problem = self.old_inputs()
            # Files that were put aside because they do not compile with the new code fit the old one
            self.workspace.swap(flat(self.tests), self.base)
            if problem:
                side.distrust(problem)
            else:
                self.confirm("old tests on the old code", side, old_tests)
        return side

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
        return self.install()

    def install(self):
        problem, reason = prepare(self.config, self.root, self.logs)
        self.broke_off(INSTALLING, "the setup command", reason)
        return problem

    def inputs(self):
        return [change for change in self.rest if any(path and (BUILD_INPUT.search(path) or DEPENDENCIES.search(path)) for path in change) and not self.only_a_release(*change)]

    def only_a_release(self, old, new):
        """Whether a file with dependencies only gives the project itself another version."""
        if not old or not new or not DEPENDENCIES.search(new):
            return False
        was, now = (Counter(text.splitlines()) for text in (self.repository.before(old) or "", self.repository.after(new) or ""))
        return all(OWN_VERSION.match(line) for line in (was - now) + (now - was))

    def sort_deleted(self):
        """Find the deleted tests among the results of the old tests, and take the failed ones out of the other failures."""
        self.compare_tests()
        self.deleted["tests"] = len(self.gone)
        for entry in self.gone:
            results = results_of(entry, self.old_on_new.seen, self.names[name_of(entry)] == 1)
            # Two tests of a file may have the same name; when only one of them fails, nobody knows which
            both = {one.id for one in results if one.status == "passed"} & {one.id for one in results if one.status == "failed"}
            failed = [one for one in results if one in self.old_on_new.failed and one.id not in both]
            if failed:
                # A test with several rows of input is still one test
                more = f" (and {len(failed) - 1} more rows)" if len(failed) > 1 else ""
                self.deleted["failed"].append(replace(failed[0], message=failed[0].message + more))
            elif results and all(one.status == "passed" for one in results) and complete(entry, results) and not self.workspace.edited():
                self.deleted["passed"] += 1
            else:
                self.deleted["unclear"] += 1
            self.old_on_new.failed = [one for one in self.old_on_new.failed if one not in failed]

    def tests_at(self, commit, paths):
        """Return the tests of these files that a tool can run."""
        found = []
        for path in paths:
            number, tool = next(((number, tool) for number, tool in enumerate(self.tools) if path and tool.owns(path)), (0, None))
            if tool:
                text = self.repository.read(commit, path) or ""
                # The file name need not be the class name
                scopes = test_scopes(path, text) if isinstance(tool, Gradle) else []
                place = tool.module_of(path) if isinstance(tool, Gradle) else ""
                owned = [(next((name for name, first, last in scopes if first <= case.line <= last), None), case)
                         for case in cases(path, text, self.config.switched_off, self.config.collected(path))]
                tables = Counter(owner for owner, case in owned if case.table)
                found += [Place(number, place, owner, path, case, case.table and tables[owner] == 1) for owner, case in owned]
        return found

    def compare_tests(self):
        """Find the tests that no longer exist, and those that are new or edited; a renamed or moved test still exists."""
        if self.gone is not None:
            return
        before, after = self.tests_at(self.base, [old for old, _ in self.tests]), self.tests_at(self.repository.head, [new for _, new in self.tests])
        self.names = Counter(map(name_of, before))
        self.new_names = Counter(map(name_of, after))
        waiting, left, edited = defaultdict(list), [], []

        # Match equal names of the same class first, so that another class with a test of that name is not mistaken for it
        def key(entry):
            return entry.tool, entry.place, entry.owner or entry.path, entry.case.scope, entry.case.name

        def text(entry):
            # The rows of input are in front of the body
            return entry.case.head.split(), entry.case.body.split()

        for entry in after:
            waiting[key(entry)].append(entry)
        for entry in before:
            if waiting[key(entry)]:
                same = next((other for other in waiting[key(entry)] if text(other) == text(entry)), waiting[key(entry)][0])
                waiting[key(entry)].remove(same)
                # Editing a test that stays switched off changes nothing about what is proven
                edited += [same] * (text(entry) != text(same) and not (switched_off(entry.case) and switched_off(same.case)))
            else:
                left.append(entry)
        rest = {id(entry.case): entry for entries in waiting.values() for entry in entries}
        pairs, deleted, added = pair([entry.case for entry in left], [entry.case for entry in rest.values()])
        deleted = {id(case) for case in deleted}
        # A test that was switched off everywhere did not say anything about the code
        self.gone = [entry for entry in left if id(entry.case) in deleted and not switched_off(entry.case)]
        self.added = [rest[id(case)] for case in added]
        self.fresh = edited + self.added + [rest[id(new)] for _, new in pairs]

    def results_for(self, entry, results):
        """Return the results of a test of the new version."""
        return results_of(entry, results, self.new_names[name_of(entry)] == 1)

    def is_off(self, entry):
        """Whether the project says itself that a test never runs here, or the test is switched off."""
        return switched_off(entry.case) or bool(entry.case.off) and entry.case.off in self.config.switched_off

    def marked(self):
        """Return the files that git was told to keep quiet about: an edit in them would not be seen, and lost."""
        return {line[2:] for line in run_git(self.root, "ls-files", "-v", "-z").split("\0") if line[:1].islower() or line[:1] == "S"}

    def text_only(self, side):
        """Whether every new test that fails without the change only searches the text of the source: the text is there now, and nobody has run it."""
        failed, judges = {id(one) for one in side.failed}, Judge(self.repository, self.repository.head, self.config)
        # An edited helper changes what a test asks, although nobody touched the test or even its file
        homes = {one.owner.split("$")[0].rpartition(".")[2] for one in side.failed}
        paths = {new for _, new in self.tests if new} | {one.file for one in side.failed} | {path for path in self.test_paths if Path(path).stem in homes}
        entries = self.tests_at(self.repository.head, sorted(paths - {""}))
        every, names = [entry.case for entry in entries], Counter(map(name_of, entries))
        for entry in entries:
            ours = results_of(entry, side.failed, names[name_of(entry)] == 1)
            problem = judges.problem(entry.case, every) if ours else None
            if problem and problem.rule == "test-reads-source" or ours and judges.only_text(entry.case, every):
                failed -= {id(one) for one in ours if not fails_over_behavior(judges, entry.case, every, one.places)}
        return not failed

    def open_tests(self, side):
        """Return the new or edited tests that neither passed nor failed without the change: any of them may be the one that proves a fix."""
        self.compare_tests()
        found = []
        for entry in self.fresh:
            results = self.results_for(entry, side.seen)
            statuses = {one.status for one in results}
            # The project says itself which tests never run here
            if entry.path in side.unusable or entry.case.off and entry.case.off in self.config.switched_off:
                continue
            if not statuses or "skipped" in statuses or not complete(entry, results):
                found.append(f"{entry.case.name}: {'skipped' if 'skipped' in statuses or switched_off(entry.case) else 'some rows gave no result' if statuses else 'gave no result'}")
        return found


def wording(path, text):
    """Return the words and signs of a piece of code. A comma in front of a bracket belongs to the layout."""
    plain = "".join(" " if shown == " " else character for character, shown in zip(text, masked_like(path, text)))
    return re.sub(r',\0(?=[)\]}])', "", "\0".join(WORDS.findall(plain)))


def switched_off(case):
    return bool(case.off) and not SOMETIMES.match(case.off)


def name_of(entry):
    return entry.tool, entry.place, entry.case.name


def complete(entry, results):
    """Whether there is a result for every row of input that is written out; a filter may leave some of them out."""
    return entry.case.rows is None or suffix(entry.path) in (".go", ".swift", ".rs") or len(results) >= entry.case.rows


def told_apart(entry, results, only):
    """Leave out results of other files. When a report names no files, the class may; when it does not either, the name has to be the only one."""
    folder, found = Path(entry.path).parent.as_posix(), []
    for one in results:
        file = FILE_NAME.search(one.owner)
        if one.file or file and (entry.path.endswith(file[0].lstrip("./")) or file[0].endswith(entry.path)) or not file and (
                only or suffix(entry.path) == ".go" and folder != "." and one.owner.endswith(folder)):
            found.append(one)
    return found


def results_of(entry, results, only=True):
    """Return the results of one test among those of all; there are several when it has rows of input. only says that no other file has a test of that name."""
    case, ending = entry.case, suffix(entry.path)
    near = [one for one in results if one.tool == entry.tool and one.place == entry.place and one.file in ("", entry.path)]
    if ending == ".rs":
        return results_in_rust(entry, near)
    if ending not in (*JVM, ".py"):
        near = told_apart(entry, near, only)
    if ending in JVM:
        inner = "".join(rf"\${re.escape(one)}" for one in case.scope.split(".")[1:]) if case.scope else r"(?:\$[^.]+)?"
        prefix = rf"^{re.escape(entry.owner)}{inner}\." if entry.owner else r"\."
        # A parameterized test has [0] or similar behind its name
        found = [one for one in near if re.search(rf"{prefix}{re.escape(case.name)}(?:[\[(]|$)", one.id)]
        # JUnit 5 calls a row "[1] a, b", without the name of the test
        return found or [one for one in near if entry.only_table and re.search(rf"{prefix}\[\d+\]", one.id)]
    if ending == ".go":
        return [one for one in near if one.name.split("/")[0] == case.name]
    if ending == ".py":
        owner = "." + (case.scope or Path(entry.path).stem)
        return [one for one in near if one.name.split("[")[0] == case.name and f".{one.owner}".endswith(owner)]

    def squash(text):
        return re.sub(r'\W+', "", text)
    parts = [re.escape(squash(part)) for part in PLACEHOLDER.split(case.name)]
    if not any(parts):
        return []
    title = ".*".join(parts)
    found = [one for one in near if re.fullmatch(title, squash(one.name)) or re.fullmatch(title, squash(one.id))] or \
        [one for one in near if re.search(f"{title}$", squash(one.id))]
    return [one for one in found if case.scope and f".{one.owner}".endswith("." + case.scope)] or found


def results_in_rust(entry, results):
    """A report names a Rust test by its module, store::tests::keeps, and by the crate or the file in tests/ that it was compiled into."""
    path = f"/{entry.path.removesuffix('.rs')}"
    apart = "/src/" not in path and "/tests/" in path
    crate, _, module = path.partition("/tests/") if apart else path.rpartition("/src/")
    home, parts = crate.rsplit("/", 1)[-1], module.split("/")
    if apart or parts[0] == "bin":
        home, *parts = parts[parts[0] == "bin":]
    parts = [part for part in parts if part not in ("mod", "lib", "main")]
    name = "::".join([*parts, *filter(None, entry.case.scope.split(".")), entry.case.name])
    # A row of input has a name of its own behind that of its test
    found = [one for one in results if re.search(rf'(?:^|::){re.escape(name)}(?:::|$)', f"{one.owner}::{one.name}") and (one.name + "::").startswith((name + "::", entry.case.name + "::"))]
    ours = [one for one in found if home and home.replace("-", "_") in one.owner.replace("-", "_").replace("/", "::").split("::")]
    return ours or (found if not apart and len({one.owner for one in found}) == 1 else [])


def named(results):
    return [f"{one.id}: {one.message}" if one.message else one.id for one in results]


def first_lines(problems):
    return [problem.splitlines()[0] for problem in problems]


def judge(verification):
    """Return ([{kind, blocking, title, explanation, tests}], state of the regression proof)."""
    intent = verification.config.intent(verification.title)
    new_on_old, old_on_new = verification.new_on_old, verification.old_on_new
    found, proof = [], "not-a-fix" if intent != "fix" else "no-test"

    def add(kind, blocking, title, explanation, tests, **more):
        found.append({"kind": kind, "blocking": blocking, "title": title, "explanation": explanation, "tests": tests, **more})

    # What such a run would have said is no property of the tests, so it is not listed with those that cannot be compared
    broken_off = {kind for kind in ("new", "old") for experiment, _ in verification.interrupted if experiment.startswith((f"{kind} tests", INSTALLING))}
    if new_on_old is not None:
        waiting = verification.open_tests(new_on_old)
        without, parts = verification.without_the_inside(), verification.parts()
        without_result = first_lines(new_on_old.problems) + new_on_old.unusable + named(new_on_old.unconfirmed) + waiting + verification.beside
        if new_on_old.failed and verification.text_only(new_on_old):
            proof = proof if intent != "fix" else "text-only"
            add("text-only", False, "Only the wording of the source is checked", "These tests fail without the change, but they search the text of the source and run nothing of it. "
                "Add a test that calls the changed code.", named(new_on_old.failed))
        elif new_on_old.failed:
            proof = proof if intent != "fix" else "proven" if verification.control else "unconfirmed"
            add("covered", False, "Covered", "These tests fail without the change and pass with it, so they notice when it breaks again."
                if verification.control else "These tests fail without the change. This run did not check whether they pass with it.", named(new_on_old.failed))
            if without_result:
                add("unprovable", False, "New tests without a result on the old code",
                    "They only fit the new code, were skipped or gave no result. If the tests above check something else than the title says, the evidence for the title is missing.", without_result)
        # Whatever did not run or gave no clear result may be the very test that proves the fix; the others passing says nothing then
        elif new_on_old.ran and not (new_on_old.problems or new_on_old.unusable or new_on_old.unstable or new_on_old.unconfirmed or waiting or verification.untried or verification.beside):
            proof = "refuted" if intent == "fix" else proof
            add("not-covered", intent == "fix", "The changed tests also pass without the change",
                "They do not show that anything was fixed. Write a test that fails on the old code, at the place where users meet the problem.",
                [one.id for one in new_on_old.passed])
        elif "new" in broken_off:
            proof = "interrupted" if intent == "fix" else proof
        elif without == "covered":
            proof = "proven-in-part"
            add("covered-in-part", False, "Covered in part", "These tests do not fit the old code. So the new declarations stayed, and only what is inside of the changed functions became the old "
                "version again. Then these tests fail, and with the change they pass.", named(verification.witnesses or verification.taken_out.failed),
                lines={"Taking this out is enough for that:": parts["noticed"], "These tests do not notice when this goes alone:": parts["unnoticed"]})
        elif without == "unnoticed":
            proof = "unnoticed"
            add("unnoticed", False, "These lines can go, and no test notices", "The tests do not fit the old code. So the new declarations stayed, and what is inside of the changed functions became the old "
                "version again. All of the tests still pass. Either these lines do the same as before, or the tests only check something new by itself, and not that it is used.", parts["taken_out"],
                lines={"This stayed, and the tests may be about it:": parts["stayed"]})
        elif without == "not-covered":
            proof = "refuted"
            add("not-covered", True, "The changed tests also pass without what the change does", "They do not fit the old code, because of its declarations alone. What is inside of these functions became the "
                "old version again, and nothing else of the change was left. All of the tests still pass. Write a test that fails without the fix.", parts["taken_out"])
        elif without_result:
            proof = "unprovable" if intent == "fix" else proof
            add("unprovable", False, "Not provable with these tests",
                " ".join(filter(None, ("They only fit the new code, were skipped or gave no result, so nobody has seen them fail.", verification.no_parts,
                                       "A test through an entry point that already existed would prove the change."))),
                without_result + first_lines(verification.taken_out.problems if verification.taken_out else []))
        elif new_on_old.unstable or new_on_old.ran:
            proof = "unprovable" if intent == "fix" else proof
        if new_on_old.unstable:
            add("unstable", False, "Tests that fail with and without the change", "They prove nothing until they pass on the new code.", named(new_on_old.unstable))
    if proof == "no-test" and (verification.untried or verification.beside):
        proof = "unprovable"
    if new_on_old is None and verification.beside:
        add("unprovable", False, "Not provable with these tests", "They stand in the same file as the code. This check swaps whole files, so nobody has seen them fail on the old code.", verification.beside)
    if old_on_new is not None:
        unconfirmed = old_on_new.unconfirmed
        if intent == "refactor" and unconfirmed and "old" not in broken_off:
            add("unconfirmed", True, "Old tests that fail now, and nobody knows whether they did before",
                "They fail on the new code and gave no result on the old code. Only the old code can show that the refactoring is not to blame: "
                "look into the log of the last run, or show that these tests failed before.", named(unconfirmed))
            unconfirmed = []
        if "old" not in broken_off and (old_on_new.problems or old_on_new.unusable or unconfirmed):
            add("incomparable", False, "The old tests could not all be compared",
                "Nobody knows whether these still pass: they only fit the old code, something around them does not compile, or they gave no result on the old code. "
                "Check that their new version still expects the same results.", first_lines(old_on_new.problems) + old_on_new.unusable + named(unconfirmed))
        confirmed = "The previous version of these tests fails on the new code. " if verification.control else \
            "The previous version of these tests fails on the new code; this run did not check whether it passed on the old one. "
        if verification.deleted["failed"]:
            add("deleted-fails", verification.control, "Deleted tests that would fail now", ("" if verification.control else "This run did not check whether they passed on the old code. ")
                + "The behavior they describe changed or broke. Restore them, or change the expected result.", named(verification.deleted["failed"]))
        if old_on_new.failed:
            refactor = intent == "refactor"
            add("changed-behavior", refactor and verification.control, "Behavior that changed", confirmed
                + ("A refactor must not change behavior." if refactor else "Check that each change is intended."), named(old_on_new.failed))
        if old_on_new.unstable:
            add("unstable", False, "Old tests that already failed before", "They fail on the old code as well, so the change is not to blame.", named(old_on_new.unstable))
    for entry in verification.wrong.evidence():
        add(*entry)
    if verification.interrupted:
        add("interrupted", True, "Runs that broke off", "Nobody knows what these tests would have said, so this is no pass. Run the check again. "
            "When a run crashes or does not end a second time, the new code may be the reason; the log says more.", list(dict.fromkeys(text for _, text in verification.interrupted)))
    if verification.not_owned:
        add("not-run", False, "Tests that no runner was configured for", "Add a [[verify.runner]] to neriguard.toml to compare them.", verification.not_owned)
    return found, proof
