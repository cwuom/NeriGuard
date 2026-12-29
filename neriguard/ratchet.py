"""Find quality settings that a change relaxed: in build scripts, workflows and tool settings, and in the registers of the project."""

import ast
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property
import json
import re
import tomllib

from .config import CODE, key_matches, matches
from .findings import Finding
from .source import mask
from .testsuite import JVM
from .workflows import INSTALLED, LEFT_OUT, OUR_ACTION, checks_run, excludes_pull_requests, lost_checks, uncommented, unwrapped


GRADLE = re.compile(r'\.gradle(?:\.kts)?$|(?:^|/)(?:build-logic|buildSrc)/.*\.kts?$')
YAML = re.compile(r'\.ya?ml$')
WORKFLOW = re.compile(r'^\.github/(?:workflows|actions)/.*\.ya?ml$')
# Files that start checks; a workflow in a subfolder is not read by GitHub
STARTERS = re.compile(r'^\.github/(?:workflows/[^/]*\.ya?ml|actions/.*\.ya?ml|scripts/(?!test_).*\.(?:py|sh|gradle))$|^(?:.*/)?(?:Makefile|[Jj]ustfile|package\.json|tox\.ini|noxfile\.py)$')
BUILD_FILES = re.compile(
    r'\.gradle(?:\.kts)?$|(?:^|/)(?:build-logic|buildSrc)/.*\.kts?$|gradle\.properties$|(?:^|/)lint[\w-]*\.xml$|(?:^|/)pom\.xml$|\.ya?ml$|'
    r'(?:^|/)(?:package\.json|pyproject\.toml|setup\.cfg|setup\.py|tox\.ini|pytest\.ini|noxfile\.py|\.coveragerc|mypy\.ini|ruff\.toml|\.flake8|\.pylintrc|Cargo\.toml|\.?config/nextest\.toml)$|'
    r'(?:^|/)(?:GNUm|M|m)akefile$|(?:^|/)[Jj]ustfile$|(?:^|/)(?:jest|vitest|vite|playwright|cypress|karma|eslint)\.[\w.]*(?:config|conf|workspace)[\w.]*$|(?:^|/)(?:jest|vitest|vite|playwright|cypress|eslint)\.config\.\w+$|'
    r'(?:^|/)\.(?:eslintrc|mocharc|nycrc|c8rc|stryker\.conf)[\w.]*$|(?:^|/)tsconfig[\w.-]*\.json$|^(?:ci|scripts?|\.github/scripts|\.circleci|\.buildkite)/[\w./-]*\.(?:sh|bash|py|ya?ml)$|(?:^|/)Jenkinsfile$|(?:^|/)Package\.swift$')
# Settings that a tool reads by itself as soon as they are there
FOUND_BY_TOOLS = re.compile(r'(?:^|/)(?:pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml|\.coveragerc|mypy\.ini|ruff\.toml|\.flake8|\.pylintrc|lint[\w-]*\.xml|tsconfig[\w.-]*\.json|'
                            r'\.(?:eslintrc|mocharc|nycrc|c8rc)[\w.]*|(?:jest|vitest|vite|playwright|cypress|karma|eslint)\.(?:config|conf|workspace)\.\w+)$')
# (what it looks like, what it does, where it means that; None is everywhere)
RELAXING = (
    (re.compile(r'\bcontinue-on-error:\s*(?:true|\$\{\{)'), "lets a failing step pass", YAML),
    (re.compile(r'\ballow_failure:\s*true|\bsoft_fail:\s*true'), "lets a failing job pass", YAML),
    (re.compile(r'\|\|\s*(?:true\b|:(?=\s|$|["\'])|exit\s+0\b|echo\b[^)\n]*$)', re.MULTILINE), "hides a failing command", None),
    (re.compile(r'\bset\s+\+e\b'), "goes on after a failing command", None),
    (re.compile(r'^\s*(?:-\s+)?if:\s*["\']?(?:\$\{\{\s*)?false'), "switches a job or step off", YAML),
    (re.compile(r'\b(?:isI|i)gnore(?:Failures|ExitValue)\s*(?:=|\.set\(|\s)\s*true'), "lets a failing check pass", GRADLE),
    (re.compile(r'--report-only\b|--exit-zero\b|--soft-fail\b|\bneriguard\b[^\n|;&]*\s--no-fail\b|--no-error-on-unmatched-pattern\b'), "only reports instead of failing", None),
    (re.compile(r'\b(?:enabled\s*=\s*false|onlyIf\s*\{\s*false)'), "switches a task off", GRADLE),
    (re.compile(r'\b(?:abortOnError|checkReleaseBuilds|checkTestSources|warningsAsErrors|allWarningsAsErrors|failOnPassedAfterRetry|failOnViolation)'
                r'\s*(?:=|\.set\(|\s)\s*false'), "stops a check from failing the build", GRADLE),
    (re.compile(r'\bignoreTestSources\s*=\s*true|\bdisable\s*\+=|\bbaseline\s*=\s*file'), "switches lint findings off", GRADLE),
    (re.compile(r'\bexclude(?:TestsMatching)?\s*\(?\s*["\'][^"\']*Test'), "leaves tests out", GRADLE),
    (re.compile(r'\bnot(?:Class|Annotation|Package)=|\bExcludedClass\d*='), "leaves emulator tests out", None),
    (re.compile(r'mutationClasses\s*='), "mutates only some classes and no longer applies the floor", None),
    (re.compile(r'--excluded(?:Classes|Methods)\b'), "leaves code out of mutation testing", None),
    (re.compile(r'<issue\b[^>]*severity="(?:ignore|informational)"'), "switches lint findings off", None),
    (re.compile(r'<(?:skipTests|maven\.test\.skip|testFailureIgnore|maven\.test\.failure\.ignore)>\s*true'), "skips tests or lets them fail", None),
    (re.compile(r'-D(?:skipTests|maven\.test\.skip|skipITs|maven\.test\.failure\.ignore)\b(?!=false)'), "skips tests or lets them fail", None),
    (re.compile(r'--pass-?[wW]ith-?[nN]o-?[tT]ests\b|\bpassWithNoTests\b["\']?\s*:\s*true'), "passes without a single test", None),
    (re.compile(r'(?<![\w-])--(?:deselect|ignore(?:-glob)?)["\']?[=, ]\s*["\']?[\w./*-]*test[\w./*-]*'), "leaves tests out", None),
    # With pytest a folder of tests can have any name
    (re.compile(r'(?<![\w-])--(?:deselect|ignore(?:-glob)?)["\']?[=, ]\s*["\']?(?![\w./*-]*test)(?!(?:\./)?(?:node_modules|build|dist|\.?venv|env|docs?|examples?|\.\w+)\b)[\w./*-]+'),
     "leaves tests out", re.compile(r'(?:^|/)(?:pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml)$')),
    (re.compile(r'\bpytest\b[^\n|;&]*?\s--(?:deselect|ignore(?:-glob)?)[= ]\s*["\']?(?![\w./*-]*test)(?!(?:\./)?(?:node_modules|build|dist|\.?venv|env|docs?|examples?|\.\w+)\b)[\w./*-]+'),
     "leaves tests out", None),
    (re.compile(r'(?<![\w-])--testPathIgnorePatterns\b|(?<![\w-])--test-skip-pattern\b'), "leaves tests out", None),
    (re.compile(r'(?<![\w-])-m[= ]?\s*\\?["\']*not\s+\w+'), "leaves tests out", re.compile(r'\.(?:ini|cfg|toml|ya?ml|sh|bash)$|akefile$')),
    (re.compile(r'\bpytest\b[^\n|;&]*?\s-k[= ]?\s*["\']?[\w(]|\bgo\s+test\b[^\n|;&]*?\s-(?:short|run)\b'), "leaves tests out", None),
    (re.compile(r'(?<![\w-])(?:--testNamePattern|--testPathPatterns?|-only-testing:|-skip-testing:|-Dtest=|--tests\b)|\bswift\s+test\b[^\n|;&]*?\s--(?:filter|skip)\b'), "runs only some tests", YAML),
    (re.compile(r'(?<![\w-])--(?:update-?[sS]napshots?|snapshot-update|update-goldens?)\b|\b(?:jest|vitest|playwright\s+test)\b[^\n|;&]*?\s-u\b|\bUPDATE_(?:SNAPSHOTS?|GOLDENS?)\s*[:=]\s*["\']?(?:1|true|all)|'
                r'\brecord(?:Paparazzi|Roborazzi)\w*|\broborazzi\.test\.record=true'), "records the expected results anew instead of comparing with them", YAML),
    (re.compile(r'(?<![\w-])--no-verify\b'), "skips the hooks", None),
    (re.compile(r'\bignore_errors\s*=\s*[Tt]rue|\bignore_missing_imports\s*=\s*[Tt]rue|\bstrict["\']?\s*[:=]\s*[Ff]alse|\bnoImplicitAny["\']?\s*:\s*false|\bstrictNullChecks["\']?\s*:\s*false'),
     "makes the type check less strict", re.compile(r'\.(?:ini|cfg|toml|json)$')),
)
# (name, what it looks like, whether a higher number is looser, whether a missing one counts as 0)
THRESHOLDS = (
    ("minimumDetected", re.compile(r'\bminimumDetected\b\D{0,8}(\d+)'), False, False),
    ("coverage floor", re.compile(r'(?:\bfail_under|--fail-under|--cov-fail-under|\bminBound|\bcoverageThreshold|--check-coverage[^\n]*?--lines|--coverage-threshold)\b["\']?\s*[=:(]?\s*(\d+(?:\.\d+)?)'), False, False),
    ("mutation floor", re.compile(r'\b(?:mutationThreshold|testStrengthThreshold|--mutation-?threshold)\b\D{0,8}(\d+(?:\.\d+)?)|\bbreak["\']?\s*:\s*(\d+(?:\.\d+)?)'), False, False),
    ("allowed warnings", re.compile(r'--max-warnings[= ]["\']?(\d+)'), True, False),
    ("test retries", re.compile(r'(?:\bmaxRetries|--reruns|--retries|\bretryTimes|\brerunFailingTestsCount|--flake-attempts|\bINSTRUMENTATION_FLAKY_RETRY_LIMIT|--retry-failed)\b\D{0,8}(\d+)'), True, True),
    ("allowed test failures", re.compile(r'(?:\bmaxFailures|--maxfail-allowed|--max-failures)\b\D{0,8}(\d+)'), True, False),
)
# Coverage per kind, as jest and vitest write it: { branches: 80, lines: 90 }
COVERAGE_BLOCK = re.compile(r'\b(?:coverageThreshold|thresholds?)["\']?\s*[:=]\s*\{')
COVERAGE_KIND = re.compile(r'\b(branches|functions|lines|statements)["\']?\s*:\s*(-?\d+(?:\.\d+)?)')
CONDITION = re.compile(r'^(\s*(?:- )?)if:\s*(.*)')
# run: > makes one command of the lines below it
FOLDED_RUN = re.compile(r'^(\s*(?:- )?)run:\s*>[+-]?\d?\s*$')
QUOTED_RUN = re.compile(r'^(\s*(?:- )?run:\s*)(["\'])(.*)\2\s*$')
KEY = re.compile(r'(\s*)([\w.-]+):(?:\s|$)')
STEP_NAME = re.compile(r'\s*(?:-\s+)?name:\s*(.+?)\s*$')
# The first line of a step that says no more than that its commands follow
UNNAMED = re.compile(r'run:\s*[|>][+-]?\d?$')
# Commands that many steps begin with
COMMON_START = re.compile(r'\s*(?:(?:set|cd|export|echo|source|\.)\s|\w+=)')
ONLY_REPORTS = re.compile(r'fail:\s*["\']?false\b')
# A command of its own that has an option -x too
OTHER_COMMAND = re.compile(r'\b(?:pytest|unittest|bash|sh|go|tar|curl|set|unzip|zip|rsync|test|find|grep|ls)\b|\[')
# -x only belongs to Gradle behind its name
OF_GRADLE = re.compile(r'gradle.*?\s(?:-x\s|--exclude-task\b)')
# What a list of a test tool leaves out
LEFT_OUT_LIST = re.compile(r'\b(testPathIgnorePatterns|testIgnore)["\']?\s*[:=]\s*\[([^\]]*)\]')
# In these files a list of this name leaves out tests, and not only files of a package
EXCLUDE_LIST = re.compile(r'\b(exclude)["\']?\s*:\s*\[([^\]]*)\]')
EXCLUDES_TESTS = re.compile(r'(?:^|/)(?:Package\.swift|(?:vitest|vite|playwright)\.\w*\.?\w+)$')
NAMES_TEST = re.compile(r'[tT]est|[sS]pec')
RUNS_TESTS = re.compile(r'\b(?:pytest|go\s+test|swift\s+test|cargo\s+(?:test|nextest)|jest|vitest|playwright\s+test|mvnw?\b[^\n]*\b(?:test|verify)|gradlew?\b[^\n]*[tT]est|(?:npm|yarn|pnpm)\s+(?:run\s+)?test)\b')
# The shell of a step reports how the last command of a pipe ended, unless somebody asks for more
PIPED = re.compile(r'\b(?:npm|npx|yarn|pnpm|bun|jest|vitest|pytest|tox|gradlew?|mvnw?|go\s+(?:test|vet)|swift\s+(?:test|build)|cargo|xcodebuild|ctest|make)\b[^\n|;&]*(?:\d?>&\d\s*)?(?<!\|)\|(?!\|)\s*\w')
HARMLESS = re.compile(r'node_modules|\bdist\b|\bbuild\b')
# Uploads and clients try again too; only a test tool that does so hides a failing test
GENERAL_RETRY = re.compile(r'\b(?:maxRetries|--retries|--retry-failed)\b|--retries\b|--retry-failed\b')
TEST_TOOL = re.compile(r'test|jest|mocha|playwright|cypress|cargo|gradle', re.IGNORECASE)
PROSE = re.compile(r'(?:^|/)(?:README|CHANGELOG|LICENSE)[^/]*$|\.(?:md|rst|adoc)$')
QUOTED = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
NUMBER = re.compile(r'\d+(?:\.\d+)?')
# Statements of a build script that decide how a check runs and when it fails
GATE_LINE = re.compile(r'minimumDetected|(?:commandLine|dependsOn|finalizedBy)\(.*(?:verify|crap|mutation|coverage)|'
                       r'\b(?:verify|crap|mutation|coverage)\w*\b.*\b(?:commandLine|dependsOn|finalizedBy|args|threshold|floor)\b', re.IGNORECASE)


def statements(text):
    """Return a Gradle script without comments and with every statement on the line where it starts.

    Wrapping a statement or adding a trailing comma changes nothing here. Code in braces keeps its own lines.
    """
    masked = mask(text)
    # mask() turns comments into spaces and the contents of strings into underscores; only the comments go here
    plain = "".join(" " if shown == " " else character for character, shown in zip(text, masked))
    found, brackets, start = [], [], None
    for number, (line, shown) in enumerate(zip(plain.split("\n"), masked.split("\n"))):
        line = line.strip()
        joined = start is not None and (brackets and brackets[-1] != "{" or found[start].endswith("=") or line.startswith((".", "?.")))
        found.append("" if joined else line)
        if joined:
            found[start] += " " + line
        elif line:
            start = number
        for bracket in re.findall(r'[(){}\[\]]', shown):
            if bracket in "({[":
                brackets.append(bracket)
            elif brackets:
                brackets.pop()
    return "\n".join(re.sub(r',(?=[)\]])', "", re.sub(r'(?<=[(\[]) | (?=[)\].]|\?\.)', "", " ".join(line.split()))) for line in found)


def folded(text):
    """Return a workflow with every if: and folded command on one line, also when it goes on below; the other lines keep their place."""
    lines, start, column = text.splitlines(), None, 0
    for number, line in enumerate(lines):
        condition, run = CONDITION.match(line), FOLDED_RUN.match(line)
        if condition or run:
            start, column = number, len((condition or run)[1])
            lines[number] = condition[1] + "if: " + re.sub(r'^[>|][+-]?\s*$', "", condition[2]) if condition else run[1] + "run:"
        elif start is not None and line.strip():
            if len(line) - len(line.lstrip()) > column:
                lines[start] += " " + line.strip()
                lines[number] = ""
            else:
                start = None
    # A # inside of quotes that belong to YAML begins a comment for the shell
    return "\n".join(QUOTED_RUN.sub(r'\1\3', line) for line in lines)


def without_comments(path, text):
    """Blank the comments of a settings file, so that a word in one switches nothing off."""
    if path.endswith((".js", ".mjs", ".cjs", ".ts", ".json")):
        from .outline import mask_script
        masked = mask_script(text)
        return "".join(" " if shown == " " else character for character, shown in zip(text, masked))
    return "\n".join(map(uncommented, re.sub(r'^\s*[#;].*$', "", text, flags=re.MULTILINE).split("\n")))


def rewired(before, after):
    """Return statements of a build script that decide how a check runs and that lost a part; additions are fine."""
    def lines(text):
        return [line for line in text.splitlines() if GATE_LINE.search(line)]

    def limits(line):
        return any(pattern.search(line) for _, pattern, _, _ in THRESHOLDS)

    def words(line):
        # Whether a limit went up or down is the business of loosened(); this only compares the wording
        for _, pattern, _, _ in THRESHOLDS:
            line = pattern.sub(lambda match: NUMBER.sub("N", match[0]), line)
        return re.findall(r'\w+', line)

    now, found = [words(line) for line in lines(after)], []
    for line in dict.fromkeys(lines(before)):
        lost = min((set(words(line)) - set(other) for other in now), key=len, default=set())
        # set(72 - 20) names the old limit but is another one
        if words(line) not in now if limits(line) else lost or not now:
            # A long command is cut off, so name what is missing
            found.append(f"{line[:160]}{f' (without {chr(44).join(sorted(lost)[:4])} now)' if 0 < len(lost) <= 4 else ''}")
    return found


def thresholds(path, text):
    """Return {name: sorted numbers} of the limits that a settings file sets."""
    # A limit in a comment limits nothing, and --retries of an installer is about the network
    text = INSTALLED.sub("", text)
    if not GRADLE.search(path):
        text = "\n".join(line if TEST_TOOL.search(line) else GENERAL_RETRY.sub("", line) for line in text.split("\n"))
    found = {}
    for name, pattern, _, _ in THRESHOLDS:
        numbers = [float(next(filter(None, match.groups()))) for match in pattern.finditer(text)]
        if numbers:
            found[name] = sorted(numbers)
    for block in COVERAGE_BLOCK.finditer(text):
        end, depth = block.end(), 1
        while end < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        for kind, number in COVERAGE_KIND.findall(text[block.end():end]):
            found.setdefault(f"coverage floor for {kind}", []).append(float(number))
    return {name: sorted(numbers) for name, numbers in found.items()}


def shown(number):
    return str(int(number)) if number == int(number) else str(number)


def matched(was, now, higher):
    """Match the numbers of one limit, which may stand in several places: equal ones first, then the strictest with the strictest.

    Return ([(old, new)] of those that moved in the lenient direction, old ones without a new one, new ones without an old one).
    """
    left, new = without_equal(was, now)
    left, new = (sorted(numbers, reverse=not higher) for numbers in (left, new))
    return [(first, second) for first, second in zip(left, new) if (second > first if higher else second < first)], left[len(new):], new[len(left):]


def without_equal(was, now):
    return [list((Counter(first) - Counter(second)).elements()) for first, second in ((was, now), (now, was))]


def loosened(files):
    """Return [(path, problem)] for the limits that moved in the lenient direction or went away; files is {path: (limits before, limits after)}.

    A limit that only moved to another file is neither lost nor new, but it may have changed on the way. Each one takes the place of a single other.
    """
    found = []
    for name, _, higher, missing_is_zero in THRESHOLDS + tuple((name, None, False, False) for name in sorted(
            {name for was, now in files.values() for name in {**was, **now} if name.startswith("coverage floor for ")})):
        left = {path: without_equal(was.get(name, []), now.get(name, [])) for path, (was, now) in files.items()}
        for lost, _ in left.values():
            for number in list(lost):
                other = next((new for _, new in left.values() if number in new), None)
                if other is not None:
                    lost.remove(number)
                    other.remove(number)
        lost, new = [], []
        for path, (was, now) in left.items():
            changed, gone, more = matched(was, now, higher)
            found += [(path, f"{name} went from {shown(first)} to {shown(second)}") for first, second in changed]
            lost += [(number, path) for number in gone]
            new += [(number, path) for number in more]
        # The strictest first; each takes the strictest one that is left
        for (first, path), (second, where) in zip(sorted(lost, reverse=not higher), sorted(new, reverse=not higher)):
            if second > first if higher else second < first:
                found.append((where, f"{name} went from {shown(first)} to {shown(second)}") if missing_is_zero else
                             (path, f"{name} went from {shown(first)} to {shown(second)} in another file"))
        if missing_is_zero:
            found += [(where, f"{name} went from 0 to {shown(number)}") for number, where in sorted(new, reverse=not higher)[len(lost):] if number > 0]
        else:
            found += [(path, f"{name} of {shown(number)} was removed") for number, path in sorted(lost, reverse=not higher)[len(new):]]
    return found


def sections(text):
    """Return [(name, line numbers, whether it is a step)] for the steps and jobs of a workflow, each line in the innermost one.

    A step without a name is called by its first line, a job without one by its key.
    """
    lines, found, titled, job = text.splitlines(), [("", [], False)], False, ""
    # Most steps without a name begin with "run: |", so the first command tells them apart
    # Indentation of the key `steps:`, and of the dash in front of each step below it
    steps, dash = None, None
    for number, line in enumerate(lines):
        indent = len(line) - len(line.lstrip())
        if line.strip() and not line.lstrip().startswith("#"):
            key, item = KEY.match(line), line.lstrip().startswith("- ")
            if steps is not None and (indent < steps or indent == steps and not item):
                steps = dash = None
                if indent > 2:
                    # Whatever follows the steps belongs to the job again
                    found.append((job, [], False))
            if steps is not None and item and dash in (None, indent):
                dash, titled = indent, False
                found.append((" ".join(line.split()).removeprefix("- "), [], True))
            elif steps is None and key and key[2] == "steps":
                steps = indent
            elif steps is None and key and indent == 2 and not line[key.end():].strip():
                titled, job = False, key[2]
                found.append((job, [], False))
            named = STEP_NAME.match(line)
            if named and dash is None and item:
                # A list of named things outside of a workflow
                found.append((named[1], [], True))
            elif named and not titled and (dash is None or indent == dash + 2 * (not item)):
                # The name of the step itself, not one of its inputs
                found[-1], titled = (named[1], *found[-1][1:]), True
            elif UNNAMED.search(found[-1][0]) and not UNNAMED.search(line.rstrip()) and not COMMON_START.match(line):
                found[-1] = (f"{found[-1][0]} {line.strip()}", *found[-1][1:])
        found[-1][1].append(number)
    return found


@dataclass
class Part:
    """A step of a workflow, or everything else of a job."""
    name: str
    job: str
    step: bool
    # {line number: line with single spaces}
    lines: dict
    checks: set
    # The version before the change, whose lines are nothing new, and whether a problem in this part can weaken something that was there
    old: "Part | None" = None
    decide: bool = True

    @cached_property
    def known(self):
        return Counter(self.old.lines.values() if self.old else ())

    def like(self, other):
        """How much of two parts is the same, from 0 to 1."""
        ours, others = (Counter(filter(None, one.lines.values())) for one in (self, other))
        return 2 * (ours & others).total() / max(1, ours.total() + others.total())


def parts_of(text, checks):
    """Return the steps of a workflow and, for each job, one part with whatever is not in a step."""
    lines, found, jobs = text.splitlines(), [], {}
    job = ""
    for name, numbers, step in sections(text):
        job = job if step else name
        shown = {number: " ".join(lines[number].split()) for number in numbers}
        ran = checks_run("\n".join(lines[number] for number in numbers), checks)
        if job not in jobs:
            jobs[job] = Part(job, job, False, {}, set())
            found.append(jobs[job])
        if step:
            found.append(Part(name, job, True, shown, ran))
        else:
            jobs[job].lines.update(shown)
        # What runs in its steps runs in the job
        jobs[job].checks |= ran
    return found


def compared(before, after, checks):
    """Return the parts of the new workflow, each with its old version.

    A step that is new as a whole cannot weaken an existing check, unless it took one over: from a step that is gone or was edited.
    """
    was, now = parts_of(before, checks), parts_of(after, checks)
    for part in now:
        if not part.step:
            part.old = next((other for other in was if not other.step and other.name == part.name), None)
    pairs = [(other.name == part.name, other.job == part.job, other.like(part), number, place) for number, other in enumerate(was) if other.step
             for place, part in enumerate(now) if part.step and (other.name == part.name or other.checks & part.checks or other.like(part) >= 0.5)]
    taken = set()
    for *_, number, place in sorted(pairs, key=lambda pair: (*(-one for one in pair[:3]), *pair[3:])):
        if number not in taken and now[place].old is None:
            taken.add(number)
            now[place].old = was[number]
    kept = {id(part.old): part for part in now if part.old}
    left = set()
    for other in was:
        part = kept.get(id(other)) if other.step else None
        same = set(part.lines.values()) if part else set()
        left |= {check for line in other.lines.values() if line not in same for check in checks_run(line, checks)} if other.step else set()
    for part in now:
        part.decide = part.old is not None or bool(part.checks & left)
    return now


def normalized(path, text):
    if text is None:
        return None
    if GRADLE.search(path):
        return statements(text)
    if YAML.search(path):
        return "\n".join(map(uncommented, folded(unwrapped(text)).split("\n")))
    return without_comments(path, unwrapped(text) if path.endswith((".sh", ".bash")) or path.lower().endswith("makefile") else text)


def excluded(path, text):
    """Return what the lists of a test tool leave out."""
    found = Counter(entry[1:-1] for match in LEFT_OUT_LIST.finditer(text or "") for entry in QUOTED.findall(match[2]) if not HARMLESS.search(entry))
    if EXCLUDES_TESTS.search(path):
        found += Counter(entry[1:-1] for match in EXCLUDE_LIST.finditer(text or "") for entry in QUOTED.findall(match[2]) if NAMES_TEST.search(entry) and not HARMLESS.search(entry))
    return found


def relaxed_build(path, before, after, checks, replaces=False):
    """Return [(line, problem, decide)] for new lines of a build script, workflow or settings file that keep a check from failing.

    A step that is new as a whole cannot weaken an existing check, so its findings are only listed. replaces says that a new file
    changes how the checks of a folder run that was there before.
    """
    script, stepped = GRADLE.search(path) is not None, YAML.search(path) is not None
    before, after = normalized(path, before), normalized(path, after)

    def relaxing(text):
        return [(match[0], meaning) for pattern, meaning, where in RELAXING if where is None or where.search(path) for match in pattern.finditer(text or "")]

    # A statement of a script can be long: an edit elsewhere in it must not make the old part of it new
    fresh = Counter(part for part, _ in relaxing(after)) - Counter(part for part, _ in relaxing(before))
    # Compare by step: a new step above that reads the same must not turn an old line further down into a new one.
    # A new script cannot weaken a check that was there; a new Gradle file changes the tasks of all the others
    parts = compared(before or "", after or "", checks) if stepped else [
        Part("", "", False, {number: " ".join(line.split()) for number, line in enumerate((after or "").splitlines())}, set(),
             Part("", "", False, {number: " ".join(line.split()) for number, line in enumerate((before or "").splitlines())}, set()), before is not None or script or replaces)]
    # Counted as a whole: wrapping or splitting a command leaves out no further task
    left_out = Counter(LEFT_OUT.findall(after or "")) - Counter(LEFT_OUT.findall(before or "")) if script or "gradle" in (after or "") else Counter()
    lines, found = (after or "").splitlines(), []
    # One run of the tests became several, which together may still run all of them
    split = stepped and len(RUNS_TESTS.findall(after or "")) > len(RUNS_TESTS.findall(before or ""))
    for number, part in sorted(((number, part) for part in parts for number in part.lines), key=lambda one: one[0]):
        text, known = part.lines[number], part.known
        if known[text] > 0:
            known[text] -= 1
            continue
        if text.startswith(("#", "//")):
            continue
        body = "\n".join(part.lines.values())
        for task in [task for command in re.split(r'&&|[;|]', text) for task in LEFT_OUT.findall(command)
                     if OF_GRADLE.search(command) or part.step and "gradle" in body and not OTHER_COMMAND.search(command)]:
            if left_out[task] > 0:
                left_out[task] -= 1
                found.append((number + 1, f"leaves out a Gradle task: {text[:160]}", part.decide))
        seen, meaning = next((one for one in relaxing(text) if stepped or fresh[one[0]] > 0), (None, None))
        fresh[seen] -= 1
        condition = CONDITION.match(text)
        if not meaning and part.checks and condition and excludes_pull_requests(condition[2], after):
            meaning = "no longer runs a check for pull requests"
        if not meaning and part.step and ONLY_REPORTS.match(text) and any(OUR_ACTION.match(line) for line in part.lines.values()):
            meaning = "only reports instead of failing"
        if not meaning and part.step and PIPED.search(text) and not re.search(r'\bpipefail\b|\bPIPESTATUS\b', body) and not re.search(r'^\s*shell:\s*["\']?bash\b', after, re.MULTILINE):
            meaning = "passes when the check fails, because the shell only looks at the last command of a pipe"
        if meaning:
            found.append((number + 1, f"{meaning}: {text[:160]}", part.decide and not (split and meaning in ("leaves tests out", "runs only some tests"))))
    more = excluded(path, after) - excluded(path, before)
    found += [(1 + next((number for number, line in enumerate(lines) if entry in line), 0), f"leaves tests out: {entry}", before is not None or replaces) for entry in sorted(more)]
    if script and before and after:
        found += [(0, f"changed how a check runs: {line}", True) for line in rewired(before, after)]
    return found


def settings(repository, config):
    """Return the findings about build scripts, workflows, tool settings and the registers of the project."""
    found, limits = [], {}
    build = [(old, new) for old, new in repository.changes if BUILD_FILES.search(new or old) and not config.is_test(new or old) and not config.ignored(new or old)]
    for old, new in build:
        path = new or old
        before, after = repository.before(old), repository.after(new)
        if new:
            folder = new.rpartition("/")[0]
            replaces = old is None and FOUND_BY_TOOLS.search(new) is not None and any(name.startswith(folder and folder + "/") for name in repository.tree(repository.base))
            found += [Finding("relaxed-build", new, line, problem, decide) for line, problem, decide in relaxed_build(new, before, after, config.checks, replaces)]
        folder = path.rpartition("/")[0]
        if new or not folder or any(name.startswith(folder + "/") for name in repository.tree(repository.head)):
            # A limit that went away together with everything in its folder limits nothing any more
            limits[path] = tuple(thresholds(path, normalized(path, text) or "") for text in (before, after))
    found += [Finding("relaxed-setting", path, 0, problem) for path, problem in loosened(limits)]
    return found + stopped(repository, config, build) + registers(repository, config)


def stopped(repository, config, build):
    """Return findings for checks that nothing starts any more, or that no longer start for pull requests."""
    found = []
    if any(path and path.startswith(".github/") for change in repository.changes for path in change):
        # Another workflow has to take over a check that one of them drops; a build script that depends on it may never run
        found += [Finding("relaxed-build", path, 0, problem, decide) for path, problem, decide in lost_checks(
            *(repository.matching(commit, lambda name: STARTERS.search(name) is not None) for commit in (repository.base, repository.head)),
            repository.tree(repository.head), config.checks)]
    scripts = [(old, new) for old, new in build if not (new or old).startswith(".github/")]
    ran = {name: old for old, _ in scripts if old for name in checks_run(repository.before(old), config.checks)}
    still = {name for _, new in scripts if new for name in checks_run(repository.after(new), config.checks)}

    def elsewhere(name):
        word = re.match(r'[\w.-]+', name.rsplit(":", 1)[-1])[0]
        # The definition of a task alone does not run it
        return any(name in checks_run(line, config.checks) and not re.search(r'\b(?:register|named)\b', line)
                   for path, line in repository.lines_with(word) if BUILD_FILES.search(path) or path.startswith(".github/"))

    more = [Finding("relaxed-build", ran[name], 0, f"{name} no longer runs") for name in sorted(set(ran) - still) if not elsewhere(name)]
    known = {finding.text for finding in found}
    return found + [finding for finding in more if finding.text not in known]


def parsed(path, text):
    if path.endswith(".toml"):
        return tomllib.loads(text)
    return json.loads(text)


def numbers(value, path=()):
    """Flatten nested tables into {"a.b.c": number}."""
    if isinstance(value, bool):
        return {}
    if isinstance(value, (int, float)):
        return {".".join(path): value}
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    merged = {}
    for key, item in items:
        merged.update(numbers(item, (*path, str(key))))
    return merged


def limited(limit, path, text):
    """Return {name: number} of what one limit watches in a file."""
    if limit.pattern:
        found = {}
        for match in re.finditer(limit.pattern, text, re.MULTILINE):
            name, number = (match[1], match[2]) if match.re.groups == 2 else ("value", match[1])
            found[name] = float(number)
        return found
    return {key: number for key, number in numbers(parsed(path, text)).items() if key_matches(key, limit.keys)}


def listed(listing, path, text):
    """Return the entries of a list: its lines, or the value at a dotted key of a JSON or TOML file."""
    if not listing.key:
        return Counter(line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#"))
    value = parsed(path, text)
    for part in listing.key.split("."):
        value = value.get(part, []) if isinstance(value, dict) else []
    return Counter(json.dumps(item, sort_keys=True, ensure_ascii=False) if not isinstance(item, str) else item
                   for item in (value.items() if isinstance(value, dict) else value if isinstance(value, list) else [value]))


def registers(repository, config):
    """Compare the registers that neriguard.toml names. All files of one entry count together: moving a line to another file changes nothing."""
    changed = {path for change in repository.changes for path in change if path}
    found = []
    for entry in (*config.limits, *config.lists):
        if not any(matches(path, entry.file) for path in changed):
            continue
        read, sides, there = limited if entry in config.limits else listed, [], []
        for commit in (repository.base, repository.head):
            merged, files = defaultdict(dict) if read is limited else Counter(), repository.matching(commit, lambda name: matches(name, entry.file))
            for path, text in sorted(files.items()):
                try:
                    entries = read(entry, path, text)
                except (ValueError, AttributeError) as error:
                    raise ValueError(f"{path} cannot be read as a register: {error}") from None
                if read is limited:
                    # Two files may have a limit of the same name
                    for key, number in entries.items():
                        merged[key][path] = number
                else:
                    merged.update(entries)
            sides.append(merged)
            there.append(bool(files))
        # A register that is new as a whole is itself the new limit; an empty one allows nothing yet
        if not there[0] and read is limited:
            continue
        where = next((path for path in sorted(changed) if matches(path, entry.file)), entry.file)
        problems = relaxed_limits(entry, *sides) if read is limited else [(where, problem) for problem in relaxed_list(entry, *sides)]
        found += [Finding("relaxed-setting", path, 0, problem) for path, problem in problems]
    return found


def relaxed_limits(limit, before, after):
    """Return [(path, what became more lenient)] between two {key: {path: number}}."""
    def last(key):
        """The name of an entry without the file or package in front of it."""
        return re.split(r'[/.]', key.split("(")[0])[-1]

    higher, problems = limit.looser == "higher", []
    lost, new = [], []

    def compare(key, path, first, second):
        if second > first if higher else second < first:
            problems.append((path, f"{key} went from {shown(first)} to {shown(second)}"))

    for key in sorted({**before, **after}):
        was, now = before.get(key, {}), after.get(key, {})
        for path in sorted({**was, **now}):
            if path in was and path in now:
                compare(key, path, was[path], now[path])
            else:
                (lost if path in was else new).append((key, path, (was if path in was else now)[path]))
    # An entry that moved keeps the limit that it had: first under the same key, then also in another file or package
    for same in (lambda one, other: one == other, lambda one, other: last(one) == last(other)):
        for entry in sorted(new, key=lambda entry: -entry[2]):
            # The one with the same number fits best, then the highest
            source = max((other for other in lost if same(entry[0], other[0])), key=lambda other: (other[2] == entry[2], other[2]), default=None)
            if source:
                lost.remove(source)
                new.remove(entry)
                compare(entry[0], entry[1], source[2], entry[2])
    if higher and limit.unlisted == "zero":
        problems += [(path, f"{key} went from 0 to {shown(number)}") for key, path, number in new if number > 0]
    if not higher or limit.unlisted == "unlimited":
        problems += [(path, f"{key} of {shown(number)} was removed") for key, path, number in lost]
    return problems


def relaxed_list(listing, before, after):
    more = after - before if listing.looser == "longer" else before - after
    return [f"{'added' if listing.looser == 'longer' else 'removed'} {item[:160]}" for item in sorted(more)]


def substance(path, text):
    """Return what a file says without its comments and empty lines."""
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
            # A text alone describes a file and does nothing
            return "" if all(isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) for node in tree.body) else ast.dump(tree)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            pass
    if path.endswith(JVM):
        text = "".join(" " if shown == " " else character for character, shown in zip(text, mask(text)))
    elif path.endswith((".py", ".sh", ".yml", ".yaml", ".toml", ".rb")):
        text = "\n".join(map(uncommented, text.split("\n")))
    elif CODE.search(path):
        text = without_comments("a.js", text)
    # Spaces only matter inside of a text
    return " ".join(text.split()) + "\0".join(QUOTED.findall(text)) if text.strip() else ""



def tests_something(repository, config, old, new):
    """Whether a change to a test file can show anything: deleting it or a part of it, moving it, or editing a comment or a text in its folder cannot."""
    if not new or not config.is_test(new) or PROSE.search(new):
        return False
    before, after = repository.before(old) or "" if old else "", repository.after(new) or ""
    more = Counter(line.strip() for line in after.splitlines()) - Counter(line.strip() for line in before.splitlines())
    return any(more) and substance(new, after) not in ("", substance(old, before) if old else "")


def together(repository, config, title):
    """Return findings about what a change contains as a whole."""
    paths = [new or old for old, new in repository.changes]
    code = [path for path in paths if config.is_product(path)]
    # Whatever starts NeriGuard, and its settings, judge this change
    judges = [path for path in paths if path == "neriguard.toml" or any(matches(path, one) for one in config.gates)
              or WORKFLOW.search(path) and "neriguard" in (repository.before(path) or "").lower()]
    found = []
    if code and judges:
        found.append(Finding("own-judge", judges[0], 0, ", ".join(judges[:4]) + (" …" if len(judges) > 4 else "")))
    logic = [path for path in code if CODE.search(path)]
    if logic and config.intent(title) == "fix" and not any(tests_something(repository, config, old, new) for old, new in repository.changes):
        found.append(Finding("fix-without-test", logic[0], 0, title.strip()[:120]))
    return found
