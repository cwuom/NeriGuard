"""Compare the tests of two commits: which are gone, switched off, or check less than before."""

from collections import Counter
import re

from .case import LITERAL, SIGNS, SOMETIMES, gained, pair, words
from .findings import Finding
from .testsuite import SNAPSHOT, SOURCES, cases, declared_names, runs_alone, shared_skips
from .config import CODE
from .strictness import in_any_order, looser, order_lost, tolerances
from .unrun import unrun
from .worthless import Judge, Problem, arguments, masked_like


SAME_SUBJECT = 0.7
# So much of it is enough when all values of the old test are there as well
SAME_INPUT = 0.4
# A text without spaces is an address, a key or a name, like "/admin"; one with spaces is mostly a message
KEY = re.compile(r'"[^"\\\s]+"|\'[^\'\\\s]+\'')
LOOP = re.compile(r'\b(?:for|while|forEach\w*|repeat|map|each|subTest)\b')
TEXT = re.compile(r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
COMMENT = re.compile(r'/\*[\s\S]*?\*/|//.*|(?:^|(?<=\s))#.*', re.MULTILINE)
EXPECTATION = re.compile(r'\b(?:XCTA|a)ssert\w*(?:\.\w+)*\s*[({][^\n]*|^\s*assert\s[^\n]*|\bexpect(?:\.\w+)*\s*[({<][^\n]*|^\s*\.(?:not\s*\.\s*)?to[A-Z]\w*\s*\([^\n]*|'
                         r'(?<=\s)should(?:Be|NotBe|Throw|Have|Contain|Match)\w*[^\n]*', re.MULTILINE)


def weakened(repository, config):
    """Return the findings about tests between the base and the head of a repository."""
    old_cases, new_cases = [], []
    before_names, after_names = set(), set()
    unread = []
    for old, new in repository.changes:
        for commit, path, names, found in ((repository.base, old, before_names, old_cases), (repository.head, new, after_names, new_cases)):
            if not path:
                continue
            if not path.endswith(SOURCES):
                if commit == repository.base and config.is_test(path) and CODE.search(path):
                    unread.append((path, new))
                continue
            text = repository.read(commit, path) or ""
            if config.is_test(path):
                found.extend(cases(path, text, config.switched_off, config.collected(path)))
            else:
                names |= declared_names(path, text)
    gone = before_names - after_names
    pairs, deleted, added = pair(old_cases, new_cases)
    # A test that got a table may have taken over others
    grown = [new for old, new in pairs if new.table and not old.table or (new.rows or 1) > (old.rows or 1)]
    found = lost(repository, deleted, added + grown, gone)
    for old, new in pairs:
        found += weaker(old, new, gone)
    found += now_skipped(repository, config, pairs, new_cases) + alone(repository, config) + recorded(repository, config)
    fresh = []
    for case in added:
        if case.off and case.off not in config.switched_off and not SOMETIMES.match(case.off):
            found.append(Finding("test-off", case.path, case.line, switched_off(case)))
        elif not case.checked:
            found.append(Finding("test-empty", case.path, case.line, case.name))
        elif case.total("always_true") >= max(1, case.checks):
            found.append(Finding("test-empty", case.path, case.line, f"{case.name} compares a value with itself"))
        elif case.hushed:
            found.append(Finding("test-empty", case.path, case.line, f"{case.name} catches its own failures"))
        elif case.rows == 0 or case.rows and case.rows_off >= case.rows:
            found.append(Finding("test-empty", case.path, case.line, f"{case.name} has no row of input{' that is switched on' if case.rows else ''}, so it never runs"))
        else:
            fresh.append(case)
    judges = {}

    def judge(commit):
        if commit not in judges:
            judges[commit] = Judge(repository, commit, config)
        return judges[commit]

    found += worthless(repository, judge, fresh, [(old, new) for old, new in pairs if old.body != new.body], old_cases, new_cases)
    found += less_exact(repository, config, judge, pairs, old_cases, new_cases) + unrun(repository, config, old_cases, new_cases)
    return found + [Finding("not-read", path, 0, "changed" if new else "deleted", decide=False) for path, new in unread]


def less_exact(repository, config, judge, pairs, old_cases, new_cases):
    """Return findings for tests that accept a larger difference than before, or any order."""
    def signs(path, text):
        masked = masked_like(path, text)
        return tolerances(text, masked, arguments), in_any_order(text, masked, arguments)

    # Most changes touch none of this, and looking at whole files is quick
    files = {new for old, new in repository.changes if old and new and config.is_test(new) and new.endswith(SOURCES)
             and any(now > was for was, now in zip(signs(old, repository.before(old) or ""), signs(new, repository.after(new) or "")))}
    found = []
    for old, new in pairs:
        if new.path in files:
            found += looser(old, new, lambda case: (*judge(repository.base if case is old else repository.head).whole(case, old_cases if case is old else new_cases), arguments))
    return found


def worthless(repository, judge, added, changed, old_cases, new_cases):
    """Return findings for new tests that prove nothing about the code, and for old ones that stopped to do so."""
    if not added and not changed:
        return []
    now = judge(repository.head)
    found = [(case, problem) for case in added for problem in [now.problem(case, new_cases) or unordered(now, case, new_cases)] if problem]
    for old, new in changed:
        problem = now.problem(new, new_cases) if not new.off else None
        if problem:
            before = judge(repository.base).problem(old, old_cases)
            if not before or before.rule != problem.rule:
                found.append((new, problem))
    return [Finding(problem.rule, case.path, case.line, problem.text, problem.decide) for case, problem in found]


def unordered(judge, case, cases):
    return Problem("test-empty", f"{case.name} sorts what it compares, so it says nothing about the order", False) if order_lost(case, *judge.whole(case, cases), arguments) else None


def plain(body):
    """Return a body without its texts and comments."""
    return COMMENT.sub(" ", TEXT.sub(" ", body))


def names_in(body):
    """Return the names that a test uses. A word in a text or comment is no name: the test of "price" does not test price()."""
    return set(words(plain(body)))


def lost(repository, deleted, added, gone):
    found = []
    for case in deleted:
        subject = sorted(gone & names_in(case.body))
        replaced = not subject and replacement(case, deleted, added, repository)
        text = case.name + (f" (went together with {', '.join(subject[:3])})" if subject
                            else " (new tests in this file check the same things)" if replaced else "")
        found.append(Finding("test-deleted", case.path, case.line, text, decide=not subject and not replaced))
    return found


def weaker(old, new, gone):
    """Return what a test lost between its old and new version."""
    found = []

    def report(rule, text, decide=True):
        found.append(Finding(rule, new.path, new.line, text, decide))

    subject = gone & names_in(old.body)
    # Skipped on some machines before, and on all of them now
    if new.off and (not old.off or SOMETIMES.match(old.off) and not SOMETIMES.match(new.off)):
        report("test-off", switched_off(new))
    fewer = max(0, old.checks - new.checks)
    # Checks that are gone may have been exact ones; what is left over was loosened
    loosened = new.exact < old.exact and new.loose > old.loose and new.loose - old.loose >= old.exact - new.exact - fewer
    if fewer:
        report("test-weaker", f"{new.name}: {old.checks} checks before, {new.checks} now", new.checks * 2 < old.checks and not subject)
    elif old.checked and not new.checked and not old.throws:
        report("test-weaker", f"{new.name} no longer waits for a result and checks nothing now", not subject)
    # assert price(1) == 2 became assert price(1)
    if loosened or (new.truths - old.truths) & (old.compared - new.compared):
        report("test-weaker", f"{new.name} no longer compares with an expected value, only checks that there is one")
    elif new.checks == old.checks and changed_expectation(old.body, new.body):
        report("test-replaced", new.name, False)
    # Without a table a test runs once, unless it goes through its input by itself
    rows = new.rows if new.rows is not None or new.table or new.asks - old.asks or LOOP.search(plain(new.body)) else 1
    if new.rows == 0 and old.rows != 0:
        report("test-off", f"{new.name} has no row of input left, so it never runs")
    elif None not in (old.rows, rows) and rows < old.rows and not (new.rows is None and new.checks >= old.rows * max(1, old.checks)):
        report("test-weaker", f"{new.name}: {old.rows} rows of input before, {rows} now", rows * 2 < old.rows and not subject)
    if new.rows_off > old.rows_off and not new.off:
        report("test-off", f"{new.name}: {new.rows_off} rows of input are switched off")
    signs = {sign: gained(old, new, sign) for sign in SIGNS}
    for sign, (more, helpers, decide) in signs.items():
        if more:
            report("test-weaker", f"{new.name} {SIGNS[sign]}{f', in {helpers}' if helpers else ''}", decide)
    if new.hushed and new.checked and old.checked and not old.hushed and not signs["caught"][0]:
        report("test-weaker", f"{new.name} caught some failures before, and now it catches all of them")
    if new.sure < old.sure and new.asserts - new.sure > old.asserts - old.sure:
        report("test-weaker", f"{new.name} now checks only when a condition holds")
    if old.throws and not new.throws and new.checks <= old.checks:
        report("test-weaker", f"{new.name} no longer expects the exception")
    return found


def switched_off(case):
    return f"{case.name} ({case.off})" if re.fullmatch(r'[\w:]+', case.off) else f"{case.name} {case.off}"


def replacement(case, deleted, added, repository):
    """Whether the new tests of the change check as much as the deleted ones, and about the same things."""
    ours = [other for other in added if other.path == case.path] or [other for other in added if set(names_in(case.body)) & set(names_in(other.body))]
    paths = {other.path for other in ours}
    # Every row of a table is a test of its own, and a table that nobody can count has at least two
    checks = sum(max(1, other.checks) * (other.rows or 1 + other.table) for other in ours)
    if not ours or checks < sum(max(1, other.checks) * (other.rows or 1) for other in deleted if other.path == case.path):
        return False
    subject = {word for word in words(case.body) if len(word) > 3}
    # The input of a table stands in front of the test, or somewhere else in the file
    fresh = "\n".join([line for path in sorted(paths) for line in new_lines(repository, path)] + [f"{other.head}\n{other.body}" for other in ours])
    share = len(subject & set(words(fresh))) / max(1, len(subject))
    keys, values = set(KEY.findall(case.body)), set(LITERAL.findall(case.body))
    kept = set(LITERAL.findall(fresh))
    # Tests of the same client look alike. When none of the addresses and keys is left, they ask for something else; numbers do change
    return share >= SAME_SUBJECT and (not keys or bool(keys & kept)) or share >= SAME_INPUT and len(values) > 1 and values <= kept


def new_lines(repository, path):
    """Return the lines of a file that its version before the change does not have."""
    old = next((old for old, new in repository.changes if new == path), None)
    known = Counter(line.strip() for line in (repository.before(old) or "").splitlines())
    found = []
    for line in (repository.after(path) or "").splitlines():
        if known[line.strip()] > 0:
            known[line.strip()] -= 1
        else:
            found.append(line)
    return found


def now_skipped(repository, config, pairs, new_cases):
    """Conditions of a test or of the helpers it calls skip that test; those of the setup skip every test of the file."""
    was = {old: shared_skips(old, repository.before(old) or "") for old, _ in repository.changes if old and config.is_test(old)}
    now = {new: shared_skips(new, repository.after(new) or "") for _, new in repository.changes if new and config.is_test(new)}
    # A file without tests may hold the parent of other test classes, so it is compared on its own
    files = {new for old, new in repository.changes if old in was and new in now and now[new] > was[old]
             and not any(case.path == new for case in new_cases)}
    found = []
    for old, new in pairs:
        if new.assumptions + now.get(new.path, 0) <= old.assumptions + was.get(old.path, 0):
            continue
        if new.assumptions > old.assumptions:
            found.append(Finding("test-off", new.path, new.line, f"{new.name} may now skip itself"))
        else:
            files.add(new.path)
    return found + [Finding("test-off", path, 0, "all tests of this file may now be skipped by a condition") for path in sorted(files)]


def alone(repository, config):
    """Return findings for tests that a script newly marks with .only."""
    found = []
    for old, new in repository.changes:
        if new and config.is_test(new):
            names = Counter(runs_alone(new, repository.after(new) or ""))
            names -= Counter(runs_alone(old, repository.before(old) or "")) if old else Counter()
            found += [Finding("test-off", new, 0, f"only {name} still runs: .only leaves out all other tests") for name in sorted(names)]
    return found


def recorded(repository, config):
    """Return findings for snapshot files that changed: whoever records a result anew accepts whatever the code does now."""
    return [Finding("test-replaced", new or old, 0, "recorded results changed" if new else "recorded results deleted", decide=False)
            for old, new in repository.changes if old and SNAPSHOT.search(old) and not config.ignored(old)
            and (not new or repository.before(old) != repository.after(new))]


def changed_expectation(old, new):
    return bool(Counter(EXPECTATION.findall(old)) - Counter(EXPECTATION.findall(new)))
