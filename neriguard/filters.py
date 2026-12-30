"""The filters of the tests in a workflow: what they leave out, whether that is new, and whether another job runs just that."""

from fnmatch import fnmatchcase
import re

from .elsewhere import commands_that_fail
from .steps import lanes, parts_of
from .workflows import INSTALLED, checks_run, commands


RUNS_TESTS = re.compile(r'\b(?:pytest|go\s+test|swift\s+test|cargo\s+(?:test|nextest)|jest|vitest|playwright\s+test|mvnw?\b[^\n]*\b(?:test|verify)|gradlew?\b[^\n]*[tT]est|(?:npm|yarn|pnpm)\s+(?:run\s+)?test)\b')
# A word of a command, with whatever is quoted in it
WORD = re.compile(r'(?:[^\s"\']|"[^"]*"|\'[^\']*\'|["\'])+')
NAME = r'["\']?([^\s"\']+)'
# {kind: (how a filter leaves something out, how a command names what it runs)}
KINDS = {
    "class": (re.compile(rf'\b(?:notClass|ExcludedClass\d*)={NAME}'), re.compile(rf'(?:\bclass=|(?<![\w-])--tests[ =]){NAME}')),
    "annotation": (re.compile(rf'\bnotAnnotation={NAME}'), re.compile(rf'\bannotation={NAME}')),
    "package": (re.compile(rf'\bnotPackage={NAME}'), re.compile(rf'\bpackage={NAME}')),
    "suite": (re.compile(rf'-skip-testing:{NAME}'), re.compile(rf'-only-testing:{NAME}')),
    "path": (re.compile(rf'(?<![\w-])--(?:ignore|deselect)[ =]{NAME}'), re.compile(r'(?<!\S)(?<!--ignore )(?<!--deselect )(?<!--ignore-glob )["\']?(?!-)([\w./:-]+)')),
    "pattern": (re.compile(rf'(?<![\w-])--(?:testPathIgnorePatterns|test-skip-pattern)[ =]{NAME}'), re.compile(r'(?<!\S)(?<!Patterns )(?<!-pattern )["\']?(?!-)([\w./:-]+)')),
    "mark": (re.compile(r'(?<![\w-])-m[ =]?["\']?not\s+(\w+)["\']?(?=\s|$)'), re.compile(r'(?<![\w-])-m[ =]?["\']?(\w+)["\']?(?=\s|$)')),
    "word": (re.compile(r'(?<![\w-])-k[ =]?["\']?not\s+(\w+)["\']?(?=\s|$)'), re.compile(r'(?<![\w-])-k[ =]?["\']?(\w+)["\']?(?=\s|$)')),
}
# Whatever makes a run of the tests smaller
NARROWS = re.compile(r'\btestInstrumentationRunnerArguments\.\w+=\S+|(?<![\w-])(?:-(?:m(?![ =]?pytest\b)|k)[ =]?|--(?:ignore(?:-glob)?|deselect|tests)[ =]|-(?:skip|only)-testing:)(?:"[^"]*"|\'[^\']*\'|\S+)')
# The same, also where nobody can tell what is left out
PARTLY = re.compile(NARROWS.pattern + r'|(?<!\S)(?:-short\b|(?:-run|-t|--testNamePattern|--testPathPatterns?|--testPathIgnorePatterns|--test-skip-pattern|--filter|--skip|-Dtest)[ =](?:"[^"]*"|\'[^\']*\'|\S+)|'
                    r'--(?:lib|doc|bins|examples|benches|(?:bin|test|example|bench)[ =][\w*-]+)(?!\S))')
RUN = re.compile(r'^\s*(?:-\s+)?(?:run:)?')
DEPENDS_ON_LANE = re.compile(r'^\s*(?:-\s+)?(?:if|continue-on-error):')
LANE_VALUE = re.compile(r'\bmatrix\.([\w-]+)')


def option(text, match):
    """Return the option around a match as the command has it, with its value."""
    words = list(WORD.finditer(text))
    first = next(number for number, one in enumerate(words) if one.end() > match.start())
    last = next((number for number, one in enumerate(words) if one.end() >= match.end()), len(words) - 1)
    # --tests "*Queue*"
    last += words[last][0].startswith("-") and "=" not in words[last][0] and last + 1 < len(words)
    # With Gradle it only counts for the task in front of it
    while first and match[0] == "--tests" and not words[first][0].startswith(":"):
        first -= 1
    return text[words[first].start():words[last].end()]


def has(command, argument):
    return f" {argument} " in f" {' '.join(command.split())} "


def filtered_before(part, argument, was, beside, checks):
    """Whether everything that a step tested before already had this filter, so that repeating it leaves out nothing more.

    beside holds the checks that ran in other workflows.
    """
    # A check that comes from another step may have run without the filter there
    if not part.step or part.old is None or (part.checks - part.old.checks) & beside.union(*(other.checks for other in was if other.step and other is not part.old)):
        return False
    ran = [command for line in commands(part.old.raw) for command in re.split(r'&&|[;|]', line) if RUNS_TESTS.search(command) or checks_run(command, checks)]
    return bool(ran) and all(has(command, argument) for command in ran)


def names(text, kind, which):
    """Return what a command leaves out (which = 0) or runs (1) of one kind."""
    return {name.removeprefix("./").rstrip("/,") for match in KINDS[kind][which].finditer(text) for name in match[1].split(",")}


def left_out(text):
    return {(kind, name) for kind in KINDS for name in names(text, kind, 0)}


def runs_just(target, text, beside):
    """Whether a command runs all of what a filter leaves out; beside is the command with the filter, whose other limits are fine here too."""
    kind, name = target

    def named(part):
        return any(fnmatchcase(name, one) for one in names(part, kind, 1))

    if kind in ("path", "mark", "word") and "pytest" not in text or target in left_out(text) or not named(text):
        return False
    return all(kind not in ("path", "pattern") and named(match[0]) or has(beside, match[0]) and "shard" not in match[0].lower() for match in (PARTLY if kind == "pattern" else NARROWS).finditer(text))


def same_footing(steps, job, key, lane, other):
    """Whether two lanes run a step with their value of a key under the same conditions."""
    def equal(part):
        return all(lane.get(value) == other.get(value) for line in part.lines.values() if DEPENDS_ON_LANE.match(line) for value in LANE_VALUE.findall(line))

    return equal(job) and any(equal(step) for step in steps if key in LANE_VALUE.findall(step.raw))


def apart(text, number, argument, checks, usual):
    """Say whether pull requests run just what a filter in one line of a workflow leaves out: "for sure", "maybe" or not at all ("").

    usual holds the conditions that were there before the change, see commands_that_fail.
    """
    targets, parts, answers = left_out(argument), parts_of(text, checks), []
    part = next((one for one in parts if number in one.lines), None)
    if not targets or part is None:
        return ""
    steps, others, lane, key, beside = [one for one in parts if one.step and one.job == part.job], [], {}, "", ""
    if part.step:
        having = [command for command in commands(part.raw) if has(command, argument)]
        beside = " ".join(having)
        needed = checks_run(beside, checks)
    else:
        for numbers, values in lanes(part.source):
            others.append(values)
            if number in numbers:
                lane, key = values, numbers[number]
        beside = lane.get(key, "")
        needed = set().union(*(step.checks for step in steps if key and key in LANE_VALUE.findall(step.raw)))
    needed = {check for check in needed if re.search(r'test|jest', check, re.IGNORECASE)}
    for target in targets:
        found = {True} if any(other is not lane and runs_just(target, other.get(key, ""), beside) and same_footing(steps, part, key, lane, other) for other in others) else set()
        if needed:
            found |= {always for command, always in commands_that_fail(text, text, usual) if needed <= checks_run(command, checks) and runs_just(target, command, beside)}
        answers.append("for sure" if True in found else "maybe" if found else "")
    return "" if "" in answers else "maybe" if "maybe" in answers else "for sure"


def divided(before, after, argument, usual):
    """Whether pull requests run the same tests more often now, each time only some of them: together that may still be all.

    A filter that names what it leaves out needs a command that runs just that, see apart."""
    def runs(text):
        return [command for command, always in commands_that_fail(text, text, usual) if always and RUNS_TESTS.search(INSTALLED.sub("", command))]

    def tested(command):
        return sorted(word for word in WORD.findall(RUN.sub("", PARTLY.sub(" ", command))) if not word.startswith("-"))

    def limits(command):
        return {" ".join(match[0].split()) for match in PARTLY.finditer(command)}

    if left_out(argument):
        return False
    was, now = runs(before), runs(after)
    for ours in now:
        same = [command for command in now if tested(command) == tested(ours)] if has(ours, argument) else []
        if any(limits(command) != limits(ours) for command in same) and len(same) > sum(tested(command) == tested(ours) for command in was):
            return True
    return False


def no_longer_apart(before, after, tree, checks, usual):
    """Return [(line number, name)] of what a workflow still leaves out although nothing runs just that any more, as something did before."""
    def filters(text):
        found = {}
        for number, line in enumerate(text.split("\n")):
            for kind, (leaves, _) in KINDS.items() if line.strip() else ():
                for match in leaves.finditer(line):
                    for name in names(match[0], kind, 0):
                        found.setdefault((kind, name), []).append((number, " ".join(option(line, match).split())))
        return found

    was, now, found = filters(before), filters(after), []
    stems = {path.rsplit("/", 1)[-1].split(".")[0] for path in tree}
    for target in sorted(was.keys() & now.keys()):
        kind, name = target
        gone = kind == "class" and re.split(r'[.$]', name.split("#")[0])[-1] not in stems or kind == "path" and not any(f"{path}/".startswith(f"{name.split('::')[0]}/") for path in tree)
        if not gone and any(apart(before, *one, checks, usual) for one in was[target]) and not any(apart(after, *one, checks, usual) for one in now[target]):
            found.append((now[target][0][0], name))
    return found
