"""Run new tests while the functions that they call give wrong answers. A test that still passes does not look at what the code does.

In the first round the functions run, but their results are others; a function without a result does nothing. A test may not care about a result
because it looks at what the function did, so whoever still passes gets a second round, in which the functions do not run at all. Two mistakes can undo
each other: door.close() does nothing, so the door is open, and the wrong answer to that is no. So there is a third round in which every result is right.
"""

from collections import defaultdict
from dataclasses import replace
from pathlib import Path
import re
import time
import traceback

from .called import FUNCTIONS, PACKAGE, Called, Shipped, ends_well
from .gitrepo import run_git
from .gradle import test_scopes
from .slots import Source
from .worthless import Judge, masked_like
from .wrong import JVM, SUPPORTED, Answers


WRONG_ANSWERS = "new tests with wrong answers of the code"
CONTROL = "tests that were skipped, with the right answers"
OTHER = "what {} gives back has no other value that is safe to use"
ROUNDS = 5
# Others may run whatever they like, also inner classes without @Nested
RUNNER = re.compile(r'@RunWith\s*\(\s*+(?!(?:value\s*=\s*)?(?:\w+\.)*(?:JUnit4|AndroidJUnit4|RobolectricTestRunner|MockitoJUnitRunner|Parameterized|SpringRunner)\b)')


class Trace:
    """What the functions wrote down in one round: who called them."""

    def __init__(self, file):
        # {((class, method), ...): {number of a function}}: called, without a result, called again after something else, with its right result, not left out in the second round, and with its right result even when it is left out
        self.asked, self.silent, self.again, self.kept, self.ran, self.same = (defaultdict(set) for _ in range(6))
        self.types, self.missing, self.nobody, self.loaded = defaultdict(set), set(), set(), False
        try:
            lines = file.read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            return
        for line in lines:
            kind, *rest = line.split(" ")
            if kind == "S":
                self.loaded = True
            elif kind in "XU" and rest and rest[0].isdigit():
                (self.missing if kind == "X" else self.nobody).add(int(rest[0]))
            elif kind in "DVRKEN" and len(rest) > 1 and rest[0].isdigit():
                number, homes = int(rest[0]), {"D": [self.asked], "V": [self.asked, self.silent], "R": [self.again], "K": [self.kept], "E": [self.ran], "N": [self.same]}[kind]
                frames = tuple(tuple(frame.rpartition("#")[::2]) for frame in rest[1].split("|"))
                for home in homes:
                    home[frames].add(number)
                if kind == "K":
                    self.types[number].add(re.split(r'[.$]', rest[-1])[-1])


def of_test(frames, owner, name):
    """Whether a call came from a test: from itself, or from a lambda or a coroutine inside of it. frames holds the lines of the stack that stand in tests."""
    name = name.replace(" ", "\u00a0")
    return any((place == owner or place.startswith(owner + "$") or place.rpartition(".")[2] == owner) and (method == name or method.startswith(name + "$") or f"${name}$" in place + "$") for place, method in frames)


def of_class(frames, owner, file, others):
    """Whether a call may belong to every test of a class or of a Python file: to a fixture there, or in a file without tests like conftest.py."""
    return any(place.split("$")[0] == owner or place.endswith(".py") and (place == file or place not in others) for place, _ in frames)


class WrongAnswers:
    """This experiment for one change."""

    def __init__(self, verification):
        self.verification, self.config = verification, verification.config
        self.answers, self.asked = None, {}
        # What became of the tests: [(entry, functions, why it is only listed)]
        self.indifferent, self.never, self.listed = [], [], []
        # {file: tests that name it}, for what the tests wrote over while the answers were wrong
        self.written = {}
        # The code of the tests that were there before, read when somebody asks for it
        self.before = None
        # [(name, why nobody knows)], and how many noticed
        self.untried, self.noticed, self.problem = [], 0, ""

    def read(self, path):
        """Return a file of the commit that is checked out. Asking git for thousands of them one by one takes a minute."""
        target = self.verification.root / path
        try:
            return None if target.is_symlink() else target.read_bytes().decode("utf-8", "replace")
        except OSError:
            return None

    # ---- Which tests, and which functions

    def wanted(self):
        """Return the new and edited tests that this can be asked of."""
        one = self.verification
        one.compare_tests()
        proven = {id(entry) for entry in one.fresh for side in [one.new_on_old] if side and side.failed and one.results_for(entry, side.failed)}
        return [entry for entry in one.fresh if entry.path.endswith(SUPPORTED) and id(entry) not in proven and not one.is_off(entry) and self.owner(entry)]

    def owner(self, entry):
        """Return the class of a test as a stack trace names it, the file for a Python function, or None for a test that runs in other classes."""
        case = entry.case
        if entry.path.endswith(".py"):
            return case.scope or Path(entry.path).name
        scopes = test_scopes(entry.path, self.verification.repository.after(entry.path) or "")
        owner = next((name for name, first, last in scopes if first <= case.line <= last), None)
        return owner and owner + "".join(f"${one}" for one in case.scope.split(".")[1:])

    def look(self):
        """Find the functions that these tests call. Return whether there is any."""
        one = self.verification
        entries = self.wanted()
        if not entries:
            return False
        head = one.repository.head
        read = self.read
        self.shipped = Shipped(self.config, one.always_shipped, one.workspace.tracked("HEAD"), read)
        judge, every = Judge(one.repository, head, self.config), [entry.case for entry in one.tests_at(head, sorted({entry.path for entry in entries}))]
        for entry in entries:
            pieces = pieces_of(judge, entry.case, every)
            lent = {name for path in {path for path, _ in pieces if path.endswith(JVM)} for name in judge.subjects.lenders(read(path) or "")}
            self.asked[id(entry)] = Called(self.shipped, entry.case, pieces, read, lent)
        self.entries = [entry for entry in entries if self.asked[id(entry)].targets]
        return any(not target.refused for entry in self.entries for target in self.asked[id(entry)].targets)

    def functions(self):
        """Return every function once. Those that are called in most tests come first, in case that there are too many."""
        found = {}
        for entry in self.entries:
            for target in self.asked[id(entry)].targets:
                found.setdefault((target.path, target.slot), []).append(target)
        chosen = sorted(found.values(), key=len, reverse=True)
        return [replace(same[0], refused=same[0].refused or "is one of too many functions" * (number >= FUNCTIONS), present=any(one.present for one in same)) for number, same in enumerate(chosen)]

    def worthwhile(self):
        """Whether there is anything to ask. When this check fails over it there is, for then somebody has to hear about it."""
        try:
            return self.look()
        except Exception:
            return True

    # ---- The runs

    def run(self):
        one, until = self.verification, time.monotonic() + self.config.wrong_answers
        if not self.look():
            return
        marked = one.marked()
        self.answers = Answers([target for target in self.functions() if target.path not in marked], one.logs.resolve() / "answers")
        before = self.changed_files()
        try:
            first = self.round(1, self.classes(self.entries), until)
            # A test that has just written what it compares with has said enough
            self.put_back(self.changed_files() - before)
            still = [entry for entry in self.entries if first and self.passed(entry, first) and not self.writes(entry)]
            second = self.round(2, self.classes(still), until) if still else []
            last = [entry for entry in still if second and self.passed(entry, second)]
            third = self.round(3, self.classes(last), until) if last and Trace(self.answers.folder / "asked-1").silent else second
        finally:
            self.put_back(self.changed_files() - before)
        if first is None or second is None or third is None:
            return
        skipped = [entry for entry in self.entries if any(result.status == "skipped" for results in (first, second, third) for result in self.of(entry, results))]
        right = self.control(skipped, until) if skipped else []
        self.sort(first, second, third, [entry for entry in skipped if self.passed(entry, right)])

    def changed_files(self):
        """Return the files of the tests that are no longer what HEAD says."""
        changed = set(run_git(self.verification.root, "diff", "--name-only", "-z", "HEAD").split("\0"))
        return {path for path in changed - {""} - (self.verification.workspace.touched - set(self.written)) if self.config.is_test(path)}

    def writes(self, entry):
        """Return the file with its expected values that a test writes itself, or ""."""
        return next((path for path, entries in self.written.items() if entry in entries), "")

    def put_back(self, paths):
        """A test that writes its expected values itself wrote wrong ones now. Whatever else changed may be somebody's work, and stays."""
        workspace = self.verification.workspace
        for path in paths:
            names = {Path(path).name, f'"{Path(path).stem}"', f"'{Path(path).stem}'"}
            entries = [entry for entry in self.entries if any(name in self.asked[id(entry)].text for name in names)]
            if entries:
                self.written[path] = entries
        workspace.remember(self.written)
        workspace.swap(self.written, "HEAD")

    def classes(self, entries):
        """Return {number of the tool: what it has to run} for the classes or files of these tests."""
        found = {}
        for number, tool in enumerate(self.verification.tools):
            ours = [entry for entry in entries if entry.tool == number]
            if ours and ours[0].owner is not None and hasattr(tool, "modules"):
                places = defaultdict(set)
                for entry in ours:
                    places[entry.place].add(entry.owner)
                found[number] = {place: sorted(owners) for place, owners in places.items()}
            elif ours:
                found[number] = {entry.path for entry in ours}
        return found

    def of(self, entry, results):
        """Return the results of a test. Two classes of a tool that names no files may each have one of this name."""
        ours, owner = self.verification.results_for(entry, results), self.owner(entry)
        return [one for one in ours if one.owner == owner] or ours

    def passed(self, entry, results):
        ours = self.of(entry, results)
        return bool(ours) and all(one.status == "passed" for one in ours)

    def round(self, number, chosen, until):
        """Return the results of a round, or None after writing down why there are none."""
        one, lasted = self.verification, 0
        for _ in range(ROUNDS):
            left = until - time.monotonic()
            if left < max(1, lasted):
                self.problem = f"the {self.config.wrong_answers} seconds for this were over"
                return None
            started = time.monotonic()
            self.answers.prepare(number, self.keys(one.test_paths), self.keys(self.shipped.paths), {f"{self.owner(entry)}#{entry.case.name}".replace(" ", "\u00a0") for entry in self.entries})
            one.workspace.write(self.answers.texts(number))
            one.say(f"{WRONG_ANSWERS}, round {number}: {len(self.answers.active)} functions")
            runs = [one.start(WRONG_ANSWERS, tool, tests, until - time.monotonic()) for tool, tests in chosen.items()]
            lasted = time.monotonic() - started
            broken_off = next((run for run in runs if run.interrupted), None)
            missing = [error for run in runs for error in run.errors]
            if broken_off:
                self.problem = f"the tests broke off: {broken_off.interrupted}"
                return None
            if not missing:
                results = [result for run in runs for result in run.results]
                self.problem = "" if results else next((run.problem.splitlines()[0] for run in runs if run.problem), "no test gave a result")
                return results if results else None
            if not self.answers.drop(missing, one.line_at):
                break
        path, line, text = missing[0]
        self.problem = f"{'the code' if path in self.answers.written else 'something else'} does not compile: {path}:{line} {text}"
        return None

    def control(self, entries, until):
        """Return the results of tests that were skipped, now with the right answers."""
        self.verification.workspace.restore()
        left = until - time.monotonic()
        runs = [self.verification.start(CONTROL, tool, tests, left) for tool, tests in self.classes(entries).items()] if left > 1 else []
        return [result for run in runs for result in run.results]

    def keys(self, paths):
        """Return what a stack says about these files: the package and the name for Kotlin and Java, the place for Python."""
        root, read = self.verification.root.resolve(), self.read
        found = set()
        for path in paths:
            if path.endswith(JVM):
                package = PACKAGE.search(read(path) or "")
                found.add(f"{package[1].replace('`', '') if package else ''}/{Path(path).name}")
            elif path.endswith(".py"):
                found.add((root / path).as_posix())
        return found

    # ---- What it says

    def sort(self, first, second, third, skipped):
        folder = self.answers.folder
        traces = [Trace(folder / "asked-1"), Trace(folder / "asked-2")]
        # A stack names a Python function by its file, and a method by its class alone
        tests = {(owner, re.split(r'[\[(]', result.name)[0]) for result in first for last in [result.owner.rpartition(".")[2]] for owner in (result.owner, last, f"{last}.py")}
        files = {f"{part}.py" for result in first for part in result.owner.split(".")[-2:]}
        compiled = any(trace.loaded for trace in traces) or self.compiled()

        def numbers(kind, trace, owner, name, file):
            """Return the functions of one test, together with what ran for every test of the class."""
            found = set()
            for frames, some in getattr(trace, kind).items():
                if of_test(frames, owner, name) or of_class(frames, owner, file, files) and not any(of_test(frames, *other) for other in tests):
                    found |= some
            return found

        seen = set()
        for results in (first, second, third):
            for result in results:
                if result.status == "failed":
                    name, owner = re.split(r'[\[(]', result.name)[0], result.owner if result.place or not result.file else result.owner.rpartition(".")[2]
                    for trace in traces:
                        for frames, some in trace.asked.items():
                            if of_test(frames, owner, name) or result.file and of_test(frames, Path(result.file).name, name):
                                seen |= some
        for entry in self.entries:
            called, owner, name, file = self.asked[id(entry)], self.owner(entry), entry.case.name, Path(entry.path).name
            if entry in skipped:
                self.indifferent.append((entry, [], "only runs when the answers are right, and is skipped otherwise"))
                continue
            if not self.passed(entry, first) or not self.writes(entry) and not (self.passed(entry, second) and self.passed(entry, third)):
                results = [result for results in (first, second, third) for result in self.of(entry, results)]
                if not results and self.never_runs(entry) and any(result.owner == owner.split("$")[0] for result in first):
                    self.never.append((entry, [], "stands in an inner class without @Nested, so it never runs"))
                elif any(result.status == "failed" for result in results):
                    self.noticed += 1
                else:
                    self.untried.append((name, "it gave no result"))
                continue
            ran = set().union(*(numbers("asked", trace, owner, name, file) for trace in traces))
            same = numbers("same", traces[0], owner, name, file)
            if same:
                # The test saw the right answer in every round
                self.untried.append((name, OTHER.format(self.answers.targets[min(same)].slot.called)))
                continue
            # A composable function runs in every round
            unchanged = numbers("kept", traces[0], owner, name, file) & (numbers("ran", traces[1], owner, name, file) | numbers("kept", traces[1], owner, name, file))
            silent, again = (any(numbers(kind, trace, owner, name, file) for trace in traces) for kind in ("silent", "again"))
            self.place(entry, called, ran, unchanged, traces, seen, compiled, called.modest({self.answers.targets[number].slot.name for number in ran}, silent, again))

    def never_runs(self, entry):
        """Whether a test stands in an inner class that no tool makes an object of."""
        text = self.read(entry.path) or ""
        if not entry.path.endswith(JVM) or RUNNER.search(text):
            return False
        source, parts = Source(entry.path, text), entry.case.scope.split(".")
        for one in source.classes:
            header = source.visible[one.first:one.head]
            inner = re.search(r'\binner\b' if entry.path.endswith(".kt") else r'\bclass\b', header) and not re.search(r'\bstatic\b|@(?:[\w.]+\.)?Nested\b', header)
            if inner and one.scope and one.called.split(".") == parts[:one.called.count(".") + 1]:
                return True
        return False

    def place(self, entry, called, ran, unchanged, traces, seen, compiled, modest):
        """Say what it means that this test passed in every round."""
        name, answers = entry.case.name, self.answers
        own = {answers.number(target): target for target in answers.targets if any((target.path, target.slot) == (other.path, other.slot) for other in called.targets)}
        # An object of the code itself, whose own functions answer wrongly as well
        made = {number for number in unchanged if traces[0].types[number] and all(any(kind == one.name for path in called.files for one in self.shipped.source(path).classes) for kind in traces[0].types[number])}
        reason = next((f"{target.slot.called} {target.refused}" for target in own.values() if target.refused), None) \
            or next((f"{target.slot.called} does not compile with other answers" for target in own.values() if target in answers.dropped), None) \
            or next((f"{answers.targets[number].slot.called} is not a function of its own" for trace in traces for number in trace.missing & set(own)), None) \
            or next((f"nobody knows who called {answers.targets[number].slot.called}" for trace in traces for number in trace.nobody & set(own)), None) \
            or next((f"{lost} is not in this repository" for lost in called.lost), None) \
            or next((f"nobody knows whose function {name} is" for name in called.unknown(self.shipped)), None) \
            or next((OTHER.format(answers.targets[number].slot.called) for number in sorted(unchanged) if number not in made or any(called.reads[kind] for kind in traces[0].types[number])), None)
        if reason:
            self.untried.append((name, reason))
            return
        named = [target for target in own.values() if called.surely(target)]
        meant = ran or {answers.number(target) for target in named if called.alone(named)}
        functions = [answers.targets[number].slot.called for number in sorted(meant)]
        if not ran and not (meant and compiled):
            # It uses values and constructors, and there is no function whose answer could be another one
            self.untried.append((name, "none of the functions ran, and it may be about something else"))
            return
        # Where nothing ran at all, it cannot be right that nothing happened
        others = f"other tests notice when {answers.targets[min(meant & seen)].slot.called} does nothing" if ran and meant & seen else ran and self.known(entry, ran)
        only = "it was only edited" if entry not in self.verification.added else "it only says that the code gets through" if ends_well(entry.case) \
            else f"it may be right that nothing happens, and {others}" if others and (modest or made) else ""
        itself = f"it writes {Path(self.writes(entry)).name} itself" if self.writes(entry) else ""
        if only and not itself:
            self.listed.append((entry, functions, only))
        else:
            (self.indifferent if ran else self.never).append((entry, functions, itself))

    def known(self, entry, ran):
        """Return a sentence when tests that were there before call one of these functions."""
        if self.before is None:
            one = self.verification
            fresh, changed = {(entry.path, entry.case.line) for entry in one.fresh}, {new for _, new in one.tests}
            # [(path, the file, the part of it that was there)]
            self.before = [(path, text, text) for path in one.test_paths if path.endswith(SUPPORTED) and path not in changed and (text := self.read(path))]
            self.before += [(entry.path, self.read(entry.path) or "", entry.case.body) for entry in one.tests_at(one.repository.head, sorted({path for path, _ in fresh})) if (entry.path, entry.case.line) not in fresh]
        for number in sorted(ran):
            slot = self.answers.targets[number].slot
            owner, called = slot.scope.removesuffix(".Companion").rpartition(".")[2], re.compile(rf'\b{re.escape(slot.name)}\b')
            if any(owner in text and called.search(code) and called.search(masked_like(path, code)) for path, text, code in self.before):
                return f"tests that were there before call {slot.called}"
        return ""

    def compiled(self):
        """Whether the classes that the tests ran with were made from the changed code."""
        root = self.verification.root
        return any(next((root / home).parents[2 if home.endswith("src/main/java") else 0].rglob(f"{package}/Wrong.class"), None) for home, package in self.answers.homes.items())

    def evidence(self):
        """Return [(kind, whether it stops, title, explanation, tests)]."""
        def tests(found):
            return [f"{self.owner(entry).removesuffix('.py')}.{entry.case.name}: {' '.join(filter(None, (listed(functions), why and f'({why})' if functions else why)))}" for entry, functions, why in found]

        found = []
        # Six of the first six that stopped a real pull request were wrong, so a project has to ask for that
        levels = {kind: self.config.level(kind, False) for kind in ("indifferent", "never-asked")}
        if self.indifferent and levels["indifferent"] != "off":
            found.append(("indifferent", levels["indifferent"] == "decide", "Tests that pass whatever the code answers", "Every function of the code that these tests call gave another result, and then did nothing at all. "
                          "The tests still pass, so they will also pass when the code is broken. Compare the result, or what the function is there for, with what it has to be.", tests(self.indifferent)))
        if self.never and levels["never-asked"] != "off":
            found.append(("never-asked", levels["never-asked"] == "decide", "Tests that never run the code that they are about", "None of these functions ran while the tests did. Look for a block that nobody calls, "
                          "for a double or a copy of the function that answers in place of the code, or for a class that the tool does not run.", tests(self.never)))
        if self.listed:
            found.append(("indifferent-listed", False, "Tests that pass whatever the code answers, for a reason", "They passed as well when the functions gave other results or did nothing. That can be right for such tests. "
                          "Look whether each of them says what it should.", tests(self.listed)))
        return found

    def fail(self, error):
        """Forget everything after a mistake in this check itself, and say so."""
        self.indifferent, self.never, self.listed, self.untried, self.noticed = [], [], [], [], 0
        self.problem = f"this check itself failed with {type(error).__name__}: {error}"
        self.verification.say("".join(traceback.format_exception(error)))

    def document(self):
        """Return what happened, for the report."""
        if self.answers is None and not self.problem:
            return {}
        answers = self.answers or Answers([], "")
        return {"changed": list(map(str, answers.active)), "not_compiling": list(map(str, answers.dropped)), "noticed": self.noticed, "passed": len(self.indifferent) + len(self.never) + len(self.listed),
                "not_tried": [f"{name}: {why}" for name, why in self.untried], "problem": self.problem}


def listed(functions, most=4):
    return ", ".join(functions[:most]) + (f" and {len(functions) - most} more" if len(functions) > most else "")


def pieces_of(judge, case, every):
    """Return [(path, code)] of a test and of the helpers that it uses, with the file that each of them stands in."""
    text = judge.about(case.path, every)[0]
    used = judge.used(case, every)
    found = [(case.path, case.head), (case.path, case.body), *((case.path, one.text) for one in used)]
    if case.path.endswith(JVM):
        lenders = judge.subjects.lenders(text)
        for one in judge.borrowed(case, every):
            home = next((path for name in one.names for path in lenders.get(name, ())), case.path)
            found.append((home, one.text))
        return found
    from .lent import lent
    found += [(path, source) for path, _, source, _ in lent(judge, case, every)[0] if source]
    taken = judge.handed(case, used)[0]
    folders = case.path.split("/")[:-1]
    homes = [path for length in range(len(folders), -1, -1) if (path := "/".join((*folders[:length], "conftest.py"))) in judge.subjects.files]
    return found + [(next((path for path in homes if one.text in (judge.about(path, [])[0])), case.path), one.text) for one in taken]
