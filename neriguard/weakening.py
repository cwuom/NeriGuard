"""Compare the tests of two commits: which are gone, switched off, or check less than before."""

from collections import Counter, defaultdict
from dataclasses import replace
import re

from .case import LITERAL, SIGNS, SOMETIMES, alike, gained, pair, words
from .findings import Finding
from .testsuite import SNAPSHOT, SOURCES, cases, declared_names, runs_alone, shared_skips
from .config import CODE
from .jvm import ASSUME, CHECK
from .rust_tests import cut_short, expectations, halves
from .strictness import in_any_order, looser, order_lost, tolerances
from .overloads import beside_the_new_one
from .successors import Successors
from .unrun import run_as_ignored, unrun
from .skips import says_so
from .worthless import FUNCTION, JVM, Judge, Problem, arguments, jvm_chunks, masked_like


SAME_SUBJECT = 0.7
# So much of it is enough when all values of the old test are there as well
SAME_INPUT = 0.4
# A text without spaces is an address, a key or a name, like "/admin"; one with spaces is mostly a message
KEY = re.compile(r'"[^"\\\s]+"|\'[^\'\\\s]+\'')
LOOP = re.compile(r'\b(?:for|while|forEach\w*|repeat|map|each|subTest)\b')
GUARD = re.compile(r'\b(?:check|require)(?:NotNull)?\s*(?:<[^>()]*>)?\s*[({]')
TEXT = re.compile(r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
COMMENT = re.compile(r'/\*[\s\S]*?\*/|//.*|(?:^|(?<=\s))#.*', re.MULTILINE)
EXPECTATION = re.compile(r'\b(?:XCTA|a)ssert\w*(?:\.\w+)*\s*[({][^\n]*|^[ \t]*assert\s[^\n]*|\bexpect(?:\.\w+)*\s*[({<][^\n]*|^[ \t]*\.(?:not\s*\.\s*)?to[A-Z]\w*\s*\([^\n]*|'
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
    judges = {}

    def judge(commit):
        if commit not in judges:
            judges[commit] = Judge(repository, commit, config)
        return judges[commit]

    successors = Successors(judge, repository, pairs, added, old_cases, new_cases)

    def proved_nothing(case):
        return nothing_proved(judge(repository.base), case, old_cases)

    found = lost(repository, deleted, added + grown, gone, successors, proved_nothing)
    for old, new in pairs:
        less = weaker(old, new, gone)
        if to_decide(less):
            less = less if to_decide(more := weaker(old, new, gone, successors.kept(old, new))) else more
        if to_decide(less):
            # Some of its checks may stand in a helper of another test file
            more = weaker(judge(repository.base).with_borrowed(old, old_cases), judge(repository.head).with_borrowed(new, new_cases), gone, successors.kept(old, new))
            less = less if to_decide(more) else more
        if new.path.endswith(JVM) and any(one.rule == "test-weaker" for one in less) and only_moved(old, new, lambda: judge(repository.base).everywhere(old, old_cases), lambda: judge(repository.head).everywhere(new, new_cases)):
            less = weaker(replace(old, checks=new.checks), new, gone)
        if to_decide(less) and (reason := proved_nothing(old)):
            less = [replace(one, text=f"{one.text} (before, it {reason})", decide=False) if one.rule == "test-weaker" else one for one in less]
        found += less
    found += now_skipped(repository, config, judge, pairs, old_cases, new_cases) + alone(repository, config) + recorded(repository, config)
    fresh = []
    for case in added:
        if case.off and case.off not in config.switched_off and not SOMETIMES.match(case.off):
            command = run_as_ignored(repository, case) if case.off == "ignore" else ""
            found.append(Finding("test-off", case.path, case.line, switched_off(case) + (f", which runs in a workflow: {command}" if command else ""), not command))
            if not command:
                continue
            case = replace(case, off="")
        case, problem = judge(repository.head).empty(case, new_cases)
        if problem:
            found.append(Finding(problem.rule, case.path, case.line, problem.text, problem.decide))
        else:
            fresh.append(case)
    found += worthless(repository, judge, fresh, [(old, new) for old, new in pairs if old.body != new.body], old_cases, new_cases)
    found += less_exact(repository, config, judge, pairs, old_cases, new_cases) + unrun(repository, config, old_cases, new_cases)
    found += beside_the_new_one(repository, config, new_cases, {(case.path, case.name) for case in fresh} | {(new.path, new.name) for old, new in pairs if old.body != new.body})
    return found + [Finding("not-read", path, 0, "changed" if new else "deleted", decide=False) for path, new in unread]


def less_exact(repository, config, judge, pairs, old_cases, new_cases):
    """Return findings for tests that accept a larger difference than before, or any order."""
    def signs(path, text):
        masked = masked_like(path, text)
        parts = (cut_short(masked), sum(bool(how) for _, how in halves(masked, text, arguments))) if path.endswith(".rs") else ()
        return Counter(tolerances(text, masked, arguments)), in_any_order(text, masked, arguments), *parts

    def touched(old, new):
        (was, *before), (now, *after) = signs(old, repository.before(old) or ""), signs(new, repository.after(new) or "")
        return any(more > less for less, more in zip(before, after)) or any(accepts for _, accepts in now - was)

    # Most changes touch none of this, and looking at whole files is quick
    files = {new for old, new in repository.changes if old and new and config.is_test(new) and new.endswith(SOURCES) and touched(old, new)}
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


def lost(repository, deleted, added, gone, successors, nothing_proved):
    """Return findings for deleted tests; those that others replaced, or that proved nothing, are only listed."""
    found = []
    for case in deleted:
        subject = sorted(gone & names_in(case.body))
        reason = f"went together with {', '.join(subject[:3])}" if subject else replacement(case, deleted, added, repository) or successors.find(case) or nothing_proved(case)
        if not reason:
            # Checks of the code beside a search in the source
            other, rest = successors.rest(case)
            why = nothing_proved(rest) if other else ""
            reason = f"{other} has its checks of the code, and the rest {why}" if why else ""
        found.append(Finding("test-deleted", case.path, case.line, f"{case.name} ({reason})" if reason else case.name, decide=not reason))
    return found


def nothing_proved(judge, case, cases):
    """Return why a test proved nothing about the code, or ""."""
    problem = judge.problem(case, cases)
    if not problem or not problem.decide or problem.sometimes or problem.rule == "test-detached" and not judge.knows(case, cases):
        problem = judge.only_text(case, cases)
    if problem and problem.rule == "test-reads-source" and judge.runs_code(case, cases):
        return ""
    return f"proved nothing: it {problem.text.removeprefix(case.name).strip()}" if problem else ""


def to_decide(found):
    return any(one.decide and one.rule == "test-weaker" for one in found)


def weaker(old, new, gone, confirmed=(True, True)):
    """Return what a test lost between its old and new version.

    confirmed says whether looking at single checks also found a value that is no longer compared, and a check that may be left out."""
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
        # The same check for every row of a new table does the work of many
        folded = (new.rows or 1) > (old.rows or 1) and new.checks * new.rows >= old.checks
        report("test-weaker", f"{new.name}: {old.checks} checks before, {new.checks} now", new.checks * 2 < old.checks and not subject and not folded and not only_guards(old, new))
    elif old.checked and not new.checked and not old.throws:
        report("test-weaker", f"{new.name} no longer waits for a result and checks nothing now", not subject)
    # assert price(1) == 2 became assert price(1)
    if loosened or (new.truths - old.truths) & (old.compared - new.compared):
        report("test-weaker", f"{new.name} no longer compares with an expected value, only checks that there is one", confirmed[0])
    elif new.checks == old.checks and changed_expectation(old, new):
        report("test-replaced", new.name, False)
    elif old.name != new.name and not alike(words(old.body), words(new.body)):
        report("test-replaced", f"{new.name} took the place of {old.name}", False)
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
            # A method in Rust has a dot in front of its name
            helpers = helpers.replace(".", "")
            report("test-weaker", f"{new.name} {SIGNS[sign]}{f', in {helpers}' if helpers else ''}", decide)
    if new.hushed and new.checked and old.checked and not old.hushed and not signs["caught"][0]:
        report("test-weaker", f"{new.name} caught some failures before, and now it catches all of them")
    if new.sure < old.sure and new.asserts - new.sure > old.asserts - old.sure:
        report("test-weaker", f"{new.name} now checks only when a condition holds", confirmed[1])
    if old.throws and not new.throws and new.checks <= old.checks:
        report("test-weaker", f"{new.name} no longer expects the exception")
    return found


def only_guards(old, new):
    """Whether only calls like require() are gone that a helper validates its input with; those of the test itself are checks."""
    return new.asserts >= old.asserts > 0 and len(GUARD.findall(plain(new.body))) >= len(GUARD.findall(plain(old.body)))


def only_moved(old, new, was, now):
    """Whether a test still does the same, and all that it uses, here or in other files, checks as often as before: a default value stands in no body."""
    def checks(text):
        return Counter([re.match(r'\w*', match[0])[0] for match in CHECK.finditer(text)] + [word for word in words(text) if word in old.helpers])

    return plain(old.body).split() == plain(new.body).split() and not checks(was()) - checks(now())


def switched_off(case):
    return f"{case.name} ({case.off})" if re.fullmatch(r'[\w:]+', case.off) else f"{case.name} {case.off}"


def replacement(case, deleted, added, repository):
    """Say which new tests of the change check as much as the deleted ones of a file, and about the same things, or ""."""
    ours = [other for other in added if other.path == case.path]
    if ours:
        return "new tests in this file check the same things" if takes_over(case, deleted, ours, repository) else ""
    # Together the new tests of a large change contain every word, so one file has to be enough
    named, files = names_in(case.body), defaultdict(list)
    for other in added:
        if named & names_in(other.body):
            files[other.path].append(other)
    taking = next((path for path, some in sorted(files.items()) if takes_over(case, deleted, some, repository)), "")
    return f"new tests in {taking.rsplit('/', 1)[-1]} check the same things" if taking else ""


def takes_over(case, deleted, ours, repository):
    """Whether these new tests of one file check as much as the deleted ones, and about the same things."""
    # Every row of a table is a test of its own, and a table that nobody can count has at least two
    checks = sum(max(1, other.checks) * (other.rows or 1 + other.table) for other in ours)
    if checks < sum(max(1, other.checks) * (other.rows or 1) for other in deleted if other.path == case.path):
        return False
    subject = {word for word in words(case.body) if len(word) > 3}
    # The input of a table stands in front of the test, or somewhere else in the file
    fresh = "\n".join([*new_lines(repository, ours[0].path), *(f"{other.head}\n{other.body}" for other in ours)])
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


def now_skipped(repository, config, judge, pairs, old_cases, new_cases):
    """Conditions of a test or of the helpers it calls skip that test; those of the setup skip every test of the file."""
    was = {old: shared_skips(old, repository.before(old) or "") for old, _ in repository.changes if old and config.is_test(old)}
    now = {new: shared_skips(new, repository.after(new) or "") for _, new in repository.changes if new and config.is_test(new)}
    # A file without tests may hold the parent of other test classes, so it is compared on its own
    files = {new for old, new in repository.changes if old in was and new in now and now[new] > was[old]
             and not any(case.path == new for case in new_cases)}

    def honest(old, new):
        """Whether the test only says now that it was skipped, where it went home without a word before."""
        return says_so(new.path, judge(repository.base).functions_of(old, old_cases), judge(repository.head).functions_of(new, new_cases))

    found = []
    for old, new in pairs:
        if new.assumptions + now.get(new.path, 0) <= old.assumptions + was.get(old.path, 0):
            continue
        if new.assumptions > old.assumptions:
            fair = honest(old, new)
            found.append(Finding("test-off", new.path, new.line, f"{new.name} {'says now that it was skipped, where it passed without a check before' if fair else 'may now skip itself'}", not fair))
        else:
            files.add(new.path)
    # A file that only lends helpers is fine when all of them are new and everybody who uses them says so
    tested = {case.path for case in new_cases}
    for path in sorted(files - tested):
        names = new_helpers(repository, path)
        names = names and passed_on(repository, config, names, tested)
        # A test that is new loses nothing when it skips itself, wherever that is written
        users = [(old, new) for old, new in pairs if names & set(judge(repository.head).functions_of(new, new_cases))] if names else []
        if names and all(honest(old, new) for old, new in users):
            files.remove(path)
            found.append(Finding("test-off", path, 0, "tests say now that they were skipped, where they passed without a check before" if users else "new helpers may skip the new tests that call them", False))
    return found + [Finding("test-off", path, 0, "all tests of this file may now be skipped by a condition") for path in sorted(files)]


def new_helpers(repository, path):
    """Return the functions of a file without tests that may skip whoever calls them, when all of them are new and nothing else in the file skips."""
    old = next((old for old, new in repository.changes if new == path), None)
    known = {name for one in jvm_chunks(path, repository.before(old) or "") for name in one.names}
    skipping = [one for one in jvm_chunks(path, repository.after(path) or "") if ASSUME.search(one.masked)]
    names, masked = {name for one in skipping for name in one.names}, masked_like(path, repository.after(path) or "")
    # What takes the place of a function of the parent class is called by tests that nobody edited
    if any(re.search(rf'\boverride\b[^;{{}}=]*\b{re.escape(name)}\s*\(', masked, re.IGNORECASE) for name in names):
        return set()
    return names if not names & known and sum(len(ASSUME.findall(one.masked)) for one in skipping) == len(ASSUME.findall(masked)) and not any(
        one.always or not FUNCTION.match(one.masked) for one in skipping) else set()


def passed_on(repository, config, names, tested):
    """Return these new helpers together with the new ones that call them, or nothing when an old helper of other tests calls one now."""
    known, declared = set(), []
    for old, new in repository.changes:
        if new and config.is_test(new) and new.endswith((".kt", ".java")):
            before = {name for one in jvm_chunks(old, repository.before(old) or "") for name in one.names} if old else set()
            declared += [(one, bool(set(one.names) & before), new) for one in jvm_chunks(new, repository.after(new) or "") if FUNCTION.match(one.masked)]
    while more := [(one, was, path) for one, was, path in declared if one.words & names and not set(one.names) <= names | known]:
        for one, was, path in more:
            if was and path not in tested:
                return set()
            # The tests of its own file are looked at one by one
            (known if was else names).update(one.names)
    return names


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
    was, now = (Counter(expectations(case.body) if case.path.endswith(".rs") else EXPECTATION.findall(case.body)) for case in (old, new))
    return bool(was - now)
