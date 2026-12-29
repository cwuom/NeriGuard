"""Find checks that a change no longer starts for pull requests, from the text of the GitHub workflows alone."""

from collections import defaultdict
from itertools import product, takewhile
import json
import re


# pytest.xml is a report and needs.pytest.result a job: neither runs pytest
TOOL, ENDS = r'(?<![\w.-])', r'(?![\w-]|\.\w)'
# Removing a check equals relaxing it. Only the names of tasks and commands count, so wrapping a line or moving to another file removes nothing.
# Gradle tasks keep their module path: checking one module less is checking less
CHECKS = (
    # Gradle and Maven
    r'(?:(?<![\w:-])(?::[\w-]+)+:)?\b(?:verify[A-Z]\w+|\w*[tT]est\w*UnitTest|(?<=:)(?:test|check|lint|integrationTest)|'
    r'lint(?:Debug|Release|VitalRelease)|connected\w*AndroidTest|(?:mutation|integration)Test|pitest|detekt|ktlintCheck|spotlessCheck|koverVerify|jacocoTestCoverageVerification)\b',
    r'\bmvnw? (?:-\S+ )*(?:test|verify|install|package)\b',
    # Python
    r'\bunittest(?: discover)?(?: -[sp] \S+)*', rf'{TOOL}pytest{ENDS}', rf'{TOOL}(?:tox|nox){ENDS}', r'\bruff (?:check|format)\b', rf'{TOOL}(?:mypy|pyright|flake8|pylint|bandit){ENDS}',
    # JavaScript
    r'\b(?:npm|yarn|pnpm|bun) (?:run )?(?:test|lint|typecheck|type-check|check|e2e|coverage)[\w:.-]*', rf'{TOOL}(?:jest|vitest|mocha|eslint|tsc){ENDS}', r'\b(?:playwright|cypress) (?:test|run)\b',
    # Go, Rust, Swift, C and C++
    r'\bgo (?:test|vet)\b', r'\b(?:golangci-lint|staticcheck)\b', r'\bcargo (?:test(?: --doc)?|clippy(?: -D warnings)?|fmt|deny|audit|mutants|semver-checks|miri)\b', r'\bswift test\b', r'\bxcodebuild\b.*?\btest\b', r'\bctest\b',
    r'\bneriguard (?:check|verify)\b',
)
# A toolchain, options, and tools that start the tests themselves; nextest runs the same ones as cargo test, without the examples in comments
CARGO_OPTIONS = re.compile(r'\bcargo(?:\s+(?:\+[\w.-]+|-(?!-(?:version|list|help)\b)[\w-]+(?:=\S+)?(?:(?<=color)|(?<=config)|(?<=manifest-path))(?:\s+[^-\s]\S*)?|-[\w-]+(?:=\S+)?))+(?=\s+\w)')
CARGO_TESTS = re.compile(r'\bcargo\s+(?:(?:hack|llvm-cov|careful)\s+(?:-\S+\s+)*)?(?:test|nextest(?:\s+run)?|tarpaulin)\b(?P<rest>[^&|;]*)')
CARGO_LINT = re.compile(r'\bcargo\s+clippy\b(?P<rest>[^&|;]*)')
DENIES = re.compile(r'(?:-D\s*|--deny[= ])\s*(?:warnings|clippy::all)\b')
CHECK_NAME = re.compile("|".join(f"(?:{one})" for one in CHECKS))
COMPILED = {(): CHECK_NAME}


# Every package manager starts the same script, with and without "run"; bun test is a tool of its own
NODE_SCRIPT = re.compile(r'^(?:(?:npm|yarn|pnpm) (?:run )?|bun run )(?=[\w:.-]+$)')
# These run what they are given, and everything without that
TAKES_PLACES = re.compile(rf'{TOOL}(pytest|jest|vitest|go test|playwright test|mypy|ruff check|eslint){ENDS}([^&|;]*)')
# Tasks with everyday names only count where Gradle is started, at any place behind its options and other tasks
GRADLE_COMMAND = re.compile(r'\bgradlew?(?:\.bat)?\b([^&|;]*)')
GRADLE_TASKS = {"test", "check", "build", "lint"}
# Naming a tool in order to install it does not run it
INSTALLED = re.compile(r'\b(?:pip[\d.]*|pipx|uv(?: pip| tool)?|poetry|conda|mamba|npm|yarn|pnpm|bun|apt(?:-get)?|apk|dnf|yum|brew|choco|gem|cargo|go|rustup(?: component)?)'
                       r'(?:\s+-\S+(?:\s+\d\S*)?)*\s+(?:install|add|i|get|download)\b[^&|;\n]*')
LEFT_OUT = re.compile(r'(?<![\w-])(?:-x\s+|--exclude-task[ =]\s*)\S+')
# These only show something about the tests, or list them
ONLY_ASKS = re.compile(r'\s--(?:collect-only|co|version|help|listTests|dry-run)(?![\w-])|\bgradlew?\b[^\n&|;]*\s-m(?!\S)|\bgo\s+test\b[^\n&|;]*\s(?:-list\b|-exec[= ]\s*["\']?(?:true|echo|:)(?!\S))')
# Settings of a workflow that hold names and paths but no commands
NO_COMMANDS = re.compile(r'\s*(?:-\s+)?(?:path|paths|key|restore-keys|id|needs|group|files?|artifact|cache-dependency-path|python-version|branches|types|tags):(?:\s|$)')
KEY_ALONE = re.compile(r'\s*(?:-\s+)?[\w.-]+:\s*$')
BLOCK_OF_LINES = re.compile(r'\s*(?:-\s+)?[\w-]+:\s*[|>][+-]?\d?\s*$')
ONE_LINE = re.compile(r'\s*(?:-\s+)?[\w-]+:\s*>[+-]?\d?\s*$')
OUR_ACTION = re.compile(r'(?i)^\s*(?:-\s*)?uses:\s*["\']?[\w.-]+/neriguard@')
OUR_COMMAND = re.compile(r'^\s*command:\s*["\']?verify\b')
# A check that is mentioned in a comment, name, description, trigger path, printed text or file test does not run there
# Neither does one in a list of dependencies, or in the heading of its settings
MENTIONS = re.compile(r'^\s*(?:#|//|\*|\[|(?:-\s*)?(?:name|description):|-\s*["\']?[^\s"\']+\.py["\']?\s*$|["\']?[@\w./-]+["\']?\s*[:=]\s*["\'](?:[\^~<>=*]|\d|workspace:|npm:|latest)|'
                      r'(?:-\s*)?["\']?[\w.-]+(?:\[[\w,]+\])?\s*(?:[=<>~!]=|[<>])\s*\d)')
PRINTED = re.compile(r'\b(?:echo|printf)\b(?:"[^"]*"|\'[^\']*\'|[^&|;"\'])*|\s-f\s+\S+')
MATRIX_MODULE = re.compile(r'\$\{\{\s*matrix\.module\s*\}\}')
USES = re.compile(r'^[ \t]*(?:-\s*)?uses:\s*["\']?\./([\w./-]+)', re.MULTILINE)
EVENTS = ("pull_request", "pull_request_target")
# The default without types; without synchronize nobody checks later pushes
TYPES = {"opened", "synchronize", "reopened"}
OTHER_BRANCH = "a branch other than the default one"
# Running fewer checks for these files is normal and needs no decision
UNCHECKED = re.compile(r'\.md$|^\.github/')


def unwrapped(text):
    """Put commands that go on after a backslash on one line; the lines below keep their numbers."""
    lines, start = text.split("\n"), None
    for number, line in enumerate(lines):
        if start is not None:
            lines[start] = lines[start].rstrip()[:-1].rstrip() + " " + line.strip()
            lines[number] = ""
        else:
            start = number
        if not lines[start].rstrip().endswith("\\"):
            start = None
    return "\n".join(lines)


def uncommented(line):
    """Return a line of a workflow, shell script or settings file without the comment at its end."""
    if "#" not in line:
        return line
    quote = ""
    for index, character in enumerate(line):
        if quote:
            quote = "" if character == quote else quote
        elif character in "\"'" and (character == '"' or not line[index - 1:index].isalnum()):
            quote = character
        elif character == "#" and not line[:index].strip(" \t") or character == "#" and line[index - 1].isspace():
            return line[:index].rstrip()
    return line


def commands(text):
    """Yield the lines of a build script or workflow that can start something, without comments."""
    lines, number = unwrapped(text).splitlines(), 0
    while number < len(lines):
        line, number = uncommented(lines[number]), number + 1
        if OUR_ACTION.match(line):
            # The step that starts NeriGuard says in its inputs what it runs
            inputs = takewhile(lambda one: not one.lstrip().startswith("- "), lines[number:])
            yield "neriguard " + ("verify" if any(OUR_COMMAND.match(one) for one in inputs) else "check")
            continue
        block = []
        if BLOCK_OF_LINES.match(line):
            depth = len(line) - len(line.lstrip(" -"))
            while number < len(lines) and (not lines[number].strip() or len(lines[number]) - len(lines[number].lstrip()) > depth - 2 * line.lstrip().startswith("- ")):
                block.append(uncommented(lines[number]))
                number += 1
        if NO_COMMANDS.match(line):
            continue
        # In a block that starts with > the lines are one command
        yield from [" ".join(one.strip() for one in block)] if ONE_LINE.match(line) else block
        if not block and not KEY_ALONE.match(line):
            yield line


def places_of(command, places):
    """Return the files and folders of the repository that a command names, or ["."] when it names none and so runs everything."""
    named = [word.removeprefix("./").split("::")[0].removesuffix("/...").rstrip("/") for word in command.split() if not word.startswith("-")]
    return [name for name in named if name in places] or ["."]


def cargo_checks(line, strict):
    """Return a line with the checks of Cargo by the name of what they check, whoever starts them and with whatever options."""
    if "cargo" not in line:
        return line
    line = CARGO_OPTIONS.sub("cargo", line)
    # Clippy only warns unless somebody tells it to fail
    line = CARGO_LINT.sub(lambda match: "cargo clippy" + ("; cargo clippy -D warnings" if strict or DENIES.search(match["rest"]) else "") + match["rest"].replace("-D warnings", ""), line)
    return CARGO_TESTS.sub(lambda match: "" if "--no-run" in match["rest"] else ("cargo test --doc" if "--doc" in match["rest"] else "cargo test") + match["rest"].replace("--doc", ""), line)


def checks_run(text, more=(), places=()):
    """Return the checks that a build script or workflow runs, with their module if one is given; more holds patterns of the project.

    With the files and folders of the repository as places, "pytest tests/unit" also gives ("pytest", "tests/unit").
    """
    more = tuple(more)
    if more not in COMPILED:
        COMPILED[more] = re.compile("|".join(f"(?:{one})" for one in (*more, *CHECKS)))
    modules = re.findall(r'\bmodule:\s*["\']?(:[\w:-]+)', text or "")
    found, strict = set(), re.search(rf'\bRUSTFLAGS\b[^\n]*{DENIES.pattern}|\bCARGO_BUILD_WARNINGS\s*[:=]\s*["\']?deny', text or "")
    for line in commands(text or ""):
        if MENTIONS.match(line):
            continue
        line = "; ".join(part for part in re.split(r'&&|[;|]', line) if not ONLY_ASKS.search(part)) if ONLY_ASKS.search(line) else line
        # Also recognize a command that is written as a quoted list
        line = " ".join(re.sub(r'["\',()]', " ", INSTALLED.sub("", PRINTED.sub("", line))).split())
        variants = [MATRIX_MODULE.sub(module, line) for module in modules] if MATRIX_MODULE.search(line) and modules else [line]
        for variant in variants:
            variant = cargo_checks(LEFT_OUT.sub("", variant), strict)
            found.update(NODE_SCRIPT.sub("npm run ", match[0].strip()) for match in COMPILED[more].finditer(variant))
            for match in TAKES_PLACES.finditer(variant) if places else ():
                found |= {(match[1], place) for place in places_of(match[2], places)}
            found.update(word for command in GRADLE_COMMAND.findall(variant) for word in command.split() if word in GRADLE_TASKS)
    return found


def matches(path, pattern):
    """"*" stays in one directory, "**/" covers any number of them."""
    expression = re.escape(pattern).replace(r'\*\*/', "(?:.*/)?").replace(r'\*\*', ".*").replace(r'\*', "[^/]*")
    return re.fullmatch(expression, path) is not None


def folders_above(path):
    """Return the folders around a file or folder, from the inside out."""
    parts = path.split("/")
    return ["/".join(parts[:length]) for length in range(len(parts) - 1, 0, -1)]


def below(lines, index):
    """Return the lines that belong to the key at index because they are indented further, or are its list."""
    indent, found = len(lines[index]) - len(lines[index].lstrip()), []
    for line in lines[index + 1:]:
        depth = len(line) - len(line.lstrip())
        if depth < indent or depth == indent and not line.lstrip().startswith("- "):
            break
        found.append(line)
    return found


def entries(lines, index):
    """Return the values of the key at index, written behind it or as a list below it."""
    value = lines[index].split(":", 1)[1] if ":" in lines[index] else ""
    values = value.strip(" []").split(",") if value.strip() else [line.strip().removeprefix("- ") for line in below(lines, index)]
    return tuple(item for item in (one.strip().strip("'\"") for one in values) if item)


def triggers(text):
    """Return one {key: values} with the filters of every pull request event that starts this workflow."""
    lines = [re.sub(r'(?<!\s)\s++#.*', "", line) for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    start = next((index for index, line in enumerate(lines) if re.match(r'["\']?on["\']?\s*:', line)), None)
    if start is None:
        return []
    found = [{} for event in entries(lines, start) if event in EVENTS]
    events = below(lines, start)
    # Only the level right below on: an input of workflow_dispatch may be called pull_request too
    depth = min((len(line) - len(line.lstrip()) for line in events), default=0)
    for index, line in enumerate(events):
        if line[:depth].isspace() and line[depth:].split(":")[0].strip("'\"") in EVENTS and ":" in line:
            filters = below(events, index)
            found.append({line.split(":")[0].strip(): entries(filters, number) for number, line in enumerate(filters)
                          if re.match(r'\s*(?:paths|branches|types)(?:-ignore)?\s*:', line)})
    return found


def accepted(name, wanted, ignored):
    """Whether a file or branch passes a filter; as on GitHub, the last pattern that matches decides."""
    if wanted:
        last = next((pattern for pattern in reversed(wanted) if matches(name, pattern.removeprefix("!"))), "!")
        return not last.startswith("!")
    return not any(matches(name, pattern) for pattern in ignored or ())


def branch_names(filters):
    """Return {(how to call it, branch name)} to try filters with, made from every pattern that one of them has."""
    found = {("main", "main"), ("master", "master"), (OTHER_BRANCH, OTHER_BRANCH)}
    for pattern in {pattern.removeprefix("!") for one in filters for pattern in (*one.get("branches", ()), *one.get("branches-ignore", ()))}:
        # Try names with one and two levels: turning release/** into release/* also checks fewer branches
        found |= {(f"branches like {pattern}", pattern.replace("**", name).replace("*", "a")) for name in ("a", "a/b")} \
            if "*" in pattern else {(pattern, pattern)}
    return found


def reach(trigger, files, branches):
    """Return the changed files, target branches and events of a pull request that start a workflow with this filter."""
    return {
        "files": {path for path in files if accepted(path, trigger.get("paths"), trigger.get("paths-ignore"))},
        "branches": {(label, name) for label, name in branches
                     if accepted(name, trigger.get("branches"), trigger.get("branches-ignore"))},
        "events": set(trigger.get("types") or TYPES),
    }


def used_by(path, workflows):
    """Return a workflow with every reusable workflow and action below .github that it uses, also through others."""
    found, waiting = {path}, [path]
    while waiting:
        for name in USES.findall(workflows[waiting.pop()]):
            for candidate in (name, f"{name.rstrip('/')}/action.yml", f"{name.rstrip('/')}/action.yaml"):
                if candidate in workflows and candidate not in found:
                    found.add(candidate)
                    waiting.append(candidate)
    return found


def started(files, more=(), places=()):
    """Return {check: path} for what pull requests start, for all other workflows, and for scripts, and {check: triggers}.

    files holds the text of everything below .github. A script only shows that a check may still run.
    """
    workflows = {path: text for path, text in files.items() if path.startswith((".github/workflows/", ".github/actions/"))}
    checks = {path: checks_run(text, more, places) for path, text in sorted(files.items())}
    found, starting = ({}, {}, {}), defaultdict(list)
    ours = set()
    for path, text in sorted(workflows.items()):
        by_pull_requests = triggers(text) if path.startswith(".github/workflows/") else []
        for used in sorted(used_by(path, workflows)) if by_pull_requests else ():
            ours.add(used)
            for name in checks[used]:
                starting[name] += by_pull_requests
    for path, names in checks.items():
        for name in names:
            found[2 if path not in workflows else 0 if path in ours else 1].setdefault(name, path)
    return *found, starting


def covered(starting, reached):
    """Return {(branch, event): files} that start a check; one workflow only makes up for another where it runs itself."""
    found = defaultdict(set)
    for trigger in starting:
        one = reached(trigger)
        for pair in product(one["branches"], one["events"]):
            found[pair] |= one["files"]
    return found


def narrowed(before, after, reached):
    """Return [(what a pull request changes or does, decide)] that started a check before and no longer does."""
    if all(trigger in after for trigger in before):
        return []
    was, now = covered(before, reached), covered(after, reached)
    lost = {pair: files - now[pair] for pair, files in was.items()}

    def gone(position):
        """Branches or events for which nothing starts the check any more; when it is all of them, the files are to blame."""
        values = {pair[position] for pair in was}
        kept = {pair[position] for pair in was if was[pair] - lost[pair]}
        return values - kept if kept else set()

    branches, events = gone(0), gone(1)
    left = {pair: files for pair, files in lost.items() if pair[0] not in branches and pair[1] not in events}
    missing = {pair for pair, files in left.items() if any(not path.endswith(".md") for path in files)}
    found = []
    if missing:
        paths = sorted(set().union(*(left[pair] for pair in missing)), key=lambda path: (bool(UNCHECKED.search(path)), path))
        # Say so when only some branches or moments are affected, or it reads as if another workflow still checked them
        some = sorted({label for (label, _), _ in missing}) if {pair[0] for pair in missing} != {pair[0] for pair in left} else []
        when = sorted({pair[1] for pair in missing}) if {pair[1] for pair in missing} != {pair[1] for pair in left} else []
        found.append((f"that only change files like {paths[0]} ({len(paths)} in all)"
                      f"{f' and go to {some[0]}' if some else ''}{f' after they are {in_words(when[0])}' if when else ''}", not UNCHECKED.search(paths[0])))
    found += [(f"to {label}", True) for label in sorted({label for label, _ in branches})]
    # A moment that somebody added to the default ones is not one where the code of the change is new
    return found + [(f"after they are {in_words(event)}", event in TYPES) for event in sorted(events)]


UNKNOWN = object()
EXPRESSION = re.compile(r"(?<!\s)\s*+(?:'((?:[^']|'')*)'|(&&|\|\||[=!<>]=|[!<>(),\[\]])|([\w.*-]+))")
TEXT_FUNCTIONS = {"contains": lambda text, part: part in text, "startswith": str.startswith, "endswith": str.endswith}


def answers(condition, workflow):
    """Return what an if: of a workflow says for each pull request event that starts it. What depends on anything but the event is not known."""
    started = [event for event in EVENTS if re.search(rf'^[ \t]*(?:-\s*)?{event}\s*(?::|$)|^on:.*\b{event}\b', workflow, re.MULTILINE)]
    # Remove YAML comments and quotes, then ${{ }}
    text = re.sub(r'\s#.*$', "", condition).strip()
    text = text[1:-1] if text[:1] == '"' == text[-1:] else text
    text = re.sub(r'^\$\{\{(.*)\}\}$', r'\1', text.strip()).strip()
    tokens = EXPRESSION.findall(text)
    if not tokens or EXPRESSION.sub("", text).strip():
        return {UNKNOWN}
    try:
        return {truth(Condition(tokens, event).either()) for event in started or EVENTS[:1]}
    except (IndexError, RecursionError):
        return {UNKNOWN}


def excludes_pull_requests(condition, workflow):
    """Whether an if: of a workflow never holds for a pull request."""
    return answers(condition, workflow) == {False}


def holds(condition, workflow):
    """Whether an if: of a workflow holds for every pull request as long as nothing failed before."""
    condition = re.sub(r'\b(?:success|always)\(\s*\)', "true", condition)
    return answers(re.sub(r'\b(?:cancelled|failure)\(\s*\)', "false", condition), workflow) == {True}


def truth(value):
    return UNKNOWN if value is UNKNOWN else bool(value)


class Condition:
    """Evaluates a GitHub expression for one event, with UNKNOWN for everything else that it asks."""

    def __init__(self, tokens, event):
        self.tokens, self.event, self.at = tokens, event, 0

    def take(self, *operators):
        """Step over the next token if it is one of these operators."""
        found = self.tokens[self.at][1] if self.at < len(self.tokens) else ""
        self.at += found in operators
        return found if found in operators else ""

    def either(self):
        value = self.both()
        while self.take("||"):
            other = self.both()
            value = value if truth(value) is True else other if truth(value) is False or truth(other) is True else UNKNOWN
        return value

    def both(self):
        value = self.compared()
        while self.take("&&"):
            other = self.compared()
            value = value if truth(value) is False else other if truth(value) is True or truth(other) is False else UNKNOWN
        return value

    def compared(self):
        value = self.single()
        operator = self.take("==", "!=", "<", ">", "<=", ">=")
        if not operator:
            return value
        other = self.single()
        if UNKNOWN in (value, other) or operator not in ("==", "!="):
            return UNKNOWN
        return (value == other) == (operator == "==")

    def single(self):
        if self.take("!"):
            value = truth(self.single())
            return value if value is UNKNOWN else not value
        if self.take("("):
            value = self.either()
            self.take(")")
            return value
        text, _, word = self.tokens[self.at]
        self.at += 1
        if not word:
            # GitHub compares text without regard to case
            return text.lower()
        word = word.lower()
        if self.take("("):
            return self.function(word)
        value = {"true": True, "false": False, "null": "", "github.event_name": self.event}.get(word, UNKNOWN)
        while self.take("["):
            self.either()
            self.take("]")
            value = UNKNOWN
        return float(word) if re.fullmatch(r'-?\d+(?:\.\d+)?', word) else value

    def function(self, name):
        values = []
        while not self.take(")"):
            values.append(self.either())
            self.take(",")
        known = name in TEXT_FUNCTIONS and len(values) == 2 and all(isinstance(value, str) for value in values)
        return TEXT_FUNCTIONS[name](*values) if known else UNKNOWN


def in_words(event):
    return "changed" if event == "synchronize" else event.replace("_", " ")


def node_scripts(text, more=()):
    """Return {check: the checks that this script of package.json runs}."""
    try:
        said = json.loads(text or "{}")
        scripts = said.get("scripts", {}) if isinstance(said, dict) else {}
        return {f"npm run {name}": checks_run(command, more) for name, command in scripts.items() if isinstance(command, str)}
    except ValueError:
        return {}


def in_other_words(name, scripts, runs):
    """Return the checks that still run and together are this one: npx vitest run is npm test when that is what the script says, and the other way round."""
    was, now = scripts
    inside = was[name] if name in was else next(({script} for script, checks in now.items() if name in checks and runs(script)), set())
    return sorted(inside) if all(map(runs, inside)) else []


def lost_checks(before, after, tree, more=(), taken_over=lambda name: ([], False), scripts=({}, {})):
    """Return [(path, problem, decide)] for checks that the files below .github no longer start, or start less often.

    tree lists all files of the new commit; it shows which changes a filter leaves unchecked. taken_over returns the filters
    of the pull requests that run a check as a part of another one, and whether that is sure. scripts holds the node_scripts of both commits.
    """
    places = {*tree, *(parent for path in tree for parent in folders_above(path))}
    was, now = started(before, more, places), started(after, more, places)
    branches = branch_names([trigger for side in (was, now) for triggered in side[3].values() for trigger in triggered])
    known, compared = {}, {}

    def reached(trigger):
        # A workflow holds dozens of checks; work out its triggers once
        key = repr(sorted(trigger.items()))
        if key not in known:
            known[key] = reach(trigger, tree, branches)
        return known[key]

    def fewer(old, new):
        key = repr((old, new))
        if key not in compared:
            compared[key] = narrowed(old, new, reached)
        return compared[key]

    def held(name, where):
        if isinstance(name, tuple):
            # Whoever runs a folder also runs what is in it
            return next((where[(name[0], place)] for place in (name[1], *folders_above(name[1]), ".") if (name[0], place) in where), None)
        # A task name without a module runs in every module
        return where.get(name) or where.get(name.rsplit(":", 1)[-1])

    found, less = [], defaultdict(list)
    everything = {**was[2], **was[1], **was[0]}
    for name, path in sorted(everything.items(), key=str):
        if isinstance(name, tuple):
            # When the tool itself is gone, that is said once
            if name in was[0] and name[1] != "." and held(name[0], now[0]) and not held(name, now[0]):
                found.append((path, f"{name[0]} no longer runs {name[1]}{' for pull requests' if held(name, now[1]) else ''}", True))
            continue
        if name in was[0] and held(name, now[0]):
            still = now[3].get(name, []) + now[3].get(name.rsplit(":", 1)[-1], [])
            problems = fewer(was[3][name], still)
            others, sure = taken_over(name) if problems else ([], False)
            for problem in fewer(was[3][name], still + others) if sure else problems:
                less[(held(name, now[0]), problem)].append(name)
            continue
        if held(name, now[0]) or name not in was[0] and held(name, now[1]) or name not in {**was[0], **was[1]} and held(name, now[2]):
            continue
        if name in was[0] and (same := in_other_words(name, scripts, lambda one: held(one, now[0]))):
            for problem in {problem for one in same for problem in fewer(was[3][name], now[3].get(one, []))}:
                less[(path, problem)].append(name)
            continue
        others, sure = taken_over(name)
        if others:
            for problem in fewer(was[3][name], others) if name in was[0] else ():
                less[(path, problem)].append(name)
            if not sure:
                found.append((path, f"{name} may only run as a part of another task now", False))
            continue
        if held(name, now[1]):
            found.append((path, f"{name} no longer runs for pull requests, only in {held(name, now[1])}", True))
        elif held(name, now[2]) and not held(name, was[2]):
            found.append((path, f"{name} is now only started by {held(name, now[2])}, if at all", False))
        else:
            found.append((path, f"{name} no longer runs", True))
    # Checks of one workflow that shrink together become one entry
    return found + [(path, f"{', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''} "
                           f"no longer {'runs' if len(names) == 1 else 'run'} for pull requests {problem}", decide)
                    for (path, (problem, decide)), names in less.items()]
