"""Find quality settings that a change relaxed: in build scripts, workflows and tool settings, and in the registers of the project."""

import ast
from collections import Counter, defaultdict
import json
import re
import tomllib

from . import rust
from .collected import narrowed
from .config import CODE, key_matches, matches
from .elsewhere import Elsewhere
from .filters import apart, divided, filtered_before, no_longer_apart, option
from .findings import Finding
from .gradle_filters import filtered
from .gradle_tasks import COMMAND, LITERAL, parts, script_of
from .modules import lost_modules, other_versions
from .source import mask
from .steps import CONDITION, Part, compared, folded
from .tampered import tampered
from .testsuite import JVM
from .workflows import INSTALLED, LEFT_OUT, OUR_ACTION, checks_run, excludes_pull_requests, in_other_words, lost_checks, node_scripts, uncommented, unwrapped


GRADLE = re.compile(r'\.gradle(?:\.kts)?$|(?:^|/)(?:build-logic|buildSrc)/.*\.kts?$')
YAML = re.compile(r'\.ya?ml$')
WORKFLOW = re.compile(r'^\.github/(?:workflows|actions)/.*\.ya?ml$')
# Files that start checks; a workflow in a subfolder is not read by GitHub
STARTERS = re.compile(r'^\.github/(?:workflows/[^/]*\.ya?ml|actions/.*\.ya?ml|scripts/(?!test_).*\.(?:py|sh|gradle))$|^(?:.*/)?(?:Makefile|[Jj]ustfile|package\.json|tox\.ini|noxfile\.py)$')
BUILD_FILES = re.compile(
    r'\.gradle(?:\.kts)?$|(?:^|/)(?:build-logic|buildSrc)/.*\.kts?$|gradle\.properties$|(?:^|/)lint[\w-]*\.xml$|(?:^|/)pom\.xml$|\.ya?ml$|'
    r'(?:^|/)(?:package\.json|pyproject\.toml|setup\.cfg|setup\.py|tox\.ini|pytest\.ini|noxfile\.py|\.coveragerc|mypy\.ini|ruff\.toml|\.flake8|\.pylintrc|Cargo\.toml|\.?config/nextest\.toml|\.?clippy\.toml)$|'
    r'(?:^|/)(?:GNUm|M|m)akefile$|(?:^|/)[Jj]ustfile$|(?:^|/)(?:jest|vitest|vite|playwright|cypress|karma|eslint)\.[\w.]*(?:config|conf|workspace)[\w.]*$|(?:^|/)(?:jest|vitest|vite|playwright|cypress|eslint)\.config\.\w+$|'
    r'(?:^|/)\.(?:eslintrc|mocharc|nycrc|c8rc|stryker\.conf)[\w.]*$|(?:^|/)tsconfig[\w.-]*\.json$|^(?:ci|scripts?|\.github/scripts|\.circleci|\.buildkite)/[\w./-]*\.(?:sh|bash|py|ya?ml)$|(?:^|/)Jenkinsfile$|(?:^|/)(?:jest|vitest)[.-]?[sS]etup[\w.-]*\.\w+$|(?:^|/)setupTests\.\w+$|(?:^|/)Package\.swift$')
# Settings that a tool reads by itself as soon as they are there
FOUND_BY_TOOLS = re.compile(r'(?:^|/)(?:pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml|\.coveragerc|mypy\.ini|ruff\.toml|\.flake8|\.pylintrc|lint[\w-]*\.xml|tsconfig[\w.-]*\.json|'
                            r'\.(?:eslintrc|mocharc|nycrc|c8rc)[\w.]*|(?:jest|vitest|vite|playwright|cypress|karma|eslint)\.(?:config|conf|workspace)\.\w+)$')
# Here retries: 3 is about tests
RETRIES = re.compile(r'(?:^|/)(?:(?:playwright|cypress)[\w.-]*\.\w+|\.mocharc[\w.]*)$')
CARGO, NEXTEST = re.compile(r'(?:^|/)Cargo\.toml$'), re.compile(r'(?:^|/)\.?config/nextest\.toml$')
# What clippy allows as long as clippy.toml says nothing else
CLIPPY = {"cognitive-complexity-threshold": 25, "too-many-arguments-threshold": 7, "too-many-lines-threshold": 100, "type-complexity-threshold": 250, "excessive-nesting-threshold": 0}
# (what it looks like, what it does, where it means that; None is everywhere)
RELAXING = (
    (re.compile(r'\bcontinue-on-error:\s*(?:["\']?(?i:true)\b|\$\{\{(?!\s*false\s*\}\}))'), "lets a failing step pass", YAML),
    (re.compile(r'\b(?:allow_failure|soft_fail):\s*(?i:true)\b'), "lets a failing job pass", YAML),
    (re.compile(r'\|\|\s*(?:true\b|:(?=\s|$|["\'])|exit\s+0\b|echo\b[^)\n]*$)', re.MULTILINE), "hides a failing command", None),
    (re.compile(r'\b(?:pytest|jest|vitest|tox|unittest|gradlew|mvnw?|(?:go|swift|cargo)\s+test)\b[^\n|;&]*;\s*(?:true|:|exit\s+0)[\s"\',]*$', re.MULTILINE), "hides a failing command", re.compile(r'akefile$|(?:^|/)package\.json$|\.(?:sh|bash)$')),
    (re.compile(r'\bg?make\b[^\n|;&]*?\s(?:-i|--ignore-errors)(?![\w-])|\bmvnw?\b[^\n|;&]*?\s(?:-fn|--fail-never)(?![\w-])'), "lets a failing check pass", None),
    (re.compile(r'\bset\s+\+e\b'), "goes on after a failing command", None),
    (re.compile(r'\bignore_outcome\s*=\s*[Tt]rue|(?:^[ \t]*|\bcommands\s*=\s*)-[ \t]*(?:\{envpython\}|python\S*[ \t]+-m[ \t]+)?[ \t]*(?:pytest|unittest|coverage|mypy|ruff|flake8|pylint)\b', re.MULTILINE), "lets a failing check pass", re.compile(r'(?:^|/)tox\.ini$')),
    (re.compile(r'\bsuccess_codes\s*=\s*[(\[][^)\]\n]*[1-9]'), "lets a failing check pass", re.compile(r'(?:^|/)noxfile\.py$')),
    (re.compile(r'^\s*(?:-\s+)?if:\s*["\']?(?:\$\{\{\s*)?false'), "switches a job or step off", YAML),
    (re.compile(r'\b(?:isI|i)gnore(?:Failures|ExitValue)\s*(?:=|\.set\(|\s)\s*true|\bsetIgnore(?:Failures|ExitValue)\s*\(\s*true'), "lets a failing check pass", GRADLE),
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
    (re.compile(r'\bis?FailOnNo(?:MatchingTests|DiscoveredTests)\s*(?:=|\.set\()\s*false|\bfailOnNo(?:MatchingTests|DiscoveredTests)\s*(?:=|\.set\()\s*false'), "passes without a single test", GRADLE),
    (re.compile(r'\bdangerouslyIgnoreUnhandledErrors["\']?\s*:\s*true'), "lets a failing check pass", None),
    (re.compile(r'\bretry["\']?\s*:\s*[1-9]\d*'), "runs a failing test again until it passes", re.compile(r'(?:^|/)(?:vitest|vite)\.[\w.]+$')),
    (re.compile(r'\b(?:jest|vitest)\b[^\n|;&]*?\s--(?:onlyChanged|changed(?:Since)?|findRelatedTests|onlyFailures)\b'), "runs only some tests", None),
    (re.compile(r'<excludedGroups>\s*[^<\s][^<]*|<exclude>[^<\n]*Tests?\b[^<\n]*'), "leaves tests out", re.compile(r'(?:^|/)pom\.xml$')),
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
    (re.compile(r'\bpytest\b[^\n|;&]*?\s-k[= ]?\s*["\']?[\w(]|\bgo\s+test\b[^\n|;&]*?\s-(?:short|run|skip)\b'), "leaves tests out", None),
    (re.compile(r'\b(?:jest|vitest)\b[^\n|;&]*?\s(?:-t[= ]|--test(?:Match|Regex)\b)'), "runs only some tests", None),
    (re.compile(r'\bexcludedTaskNames\b[^\n]*[tT]est'), "leaves tests out", GRADLE),
    (re.compile(r'(?<![\w-])(?:--testNamePattern|--testPathPatterns?|-only-testing:|-skip-testing:|-Dtest=|--tests\b)|\bswift\s+test\b[^\n|;&]*?\s--(?:filter|skip)\b'), "runs only some tests", YAML),
    (re.compile(r'(?<![\w-])--(?:update-?[sS]napshots?|snapshot-update|update-goldens?)\b|\b(?:jest|vitest|playwright\s+test)\b[^\n|;&]*?\s-u\b|\bUPDATE_(?:SNAPSHOTS?|GOLDENS?)\s*[:=]\s*["\']?(?:1|true|all)|'
                r'\brecord(?:Paparazzi|Roborazzi)\w*|\broborazzi\.test\.record=true'), "records the expected results anew instead of comparing with them", YAML),
    (re.compile(r'(?<![\w-])--no-verify\b'), "skips the hooks", None),
    (re.compile(r'\bcargo\b[^\n|;&]*?\s(?:test|nextest)\b[^\n|;&]*?\s(?:--(?:skip|exclude)[= ]|(?:-E|--filter(?:set|-expr))[= ]?\s*\\?["\']?\s*not\b)[^\n|;&]*'), "leaves tests out", None),
    (re.compile(r'\bcargo\b[^\n|;&]*?\s(?:test|nextest)\b[^\n|;&]*?\s--(?:lib|bins?|test|example)\b(?:[= ][\w*-]+)?'), "runs only some tests", YAML),
    (re.compile(r'\bcargo\b[^\n|;&]*?\s(?:test|nextest)\b[^\n|;&]*?\s--no-run\b'), "compiles the tests and does not run them", None),
    (re.compile(r'--no-tests[= ](?:pass|warn)\b'), "passes without a single test", None),
    (re.compile(r'^[ \t]*default-filter\s*=\s*["\']+\s*not\b.*', re.MULTILINE), "leaves tests out", NEXTEST),
    (re.compile(r'^[ \t]*test\s*=\s*false\b', re.MULTILINE), "leaves tests out", CARGO),
    (re.compile(r'^[ \t]*[\w:"-]+\s*=\s*(?:\{[^}\n]*\blevel\s*=\s*)?"allow"', re.MULTILINE), "switches a lint off", CARGO),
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
COVERED = r'\bcoverage["\']?\s*:\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}'
NAMES_TEST = re.compile(r'[tT]est|[sS]pec')
TESTS_RUN = r'\b(?:pytest|jest|vitest|tox|unittest|gradlew|mvnw?|(?:npm|yarn|pnpm)\s+(?:run\s+)?test|(?:go|swift|cargo)\s+test|make\s+(?:test|check))\b'
# The shell of a step reports how the last command of a pipe ended, unless somebody asks for more
PIPED = re.compile(r'\b(?:npm|npx|yarn|pnpm|bun|jest|vitest|pytest|tox|gradlew?|mvnw?|go\s+(?:test|vet)|swift\s+(?:test|build)|cargo|xcodebuild|ctest|make)\b[^\n|;&]*(?:\d?>&\d\s*)?(?<!\|)\|(?!\|)\s*\w')
# if ! pytest; then echo "failed", and pytest &
ONLY_ASKED = re.compile(rf'^(?:-\s+)?(?:run:\s*)?(?:if|elif|while|until)\s+(?:!\s*)?[^;]*{TESTS_RUN}')
IN_BACKGROUND = re.compile(rf'{TESTS_RUN}[^\n|;&]*(?<!&)&\s*(?:wait\s*)?$')
ENDS_BADLY = re.compile(r'\bexit\s+(?:[1-9]|["\']?\$)|\breturn\s+[1-9$"]|(?<![|\w])false\b|\bkill\b')
ONLY_ON_REQUEST = re.compile(r'(?<!!)\bcontains\(\s*github\.event\.pull_request\.labels\b|(?<!!)\bcontains\(\s*github\.event\.(?:pull_request\.(?:title|body)|head_commit\.message)\b')
# These check nothing that could fail unseen
CLEANS_UP = re.compile(r'(?:-\s+)?(?:run:\s*)?(?:echo|printf|rm|rmdir|mkdir|ls|cat|kill|sleep|du|df)\s[^&|;`]*(?<!\$\()\|\|\s*(?:true|:)\s*')
HARMLESS = re.compile(r'node_modules|\bdist\b|\bbuild\b')
# Uploads and clients try again too; only a test tool that does so hides a failing test
GENERAL_RETRY = re.compile(r'\b(?:maxRetries|--retries|--retry-failed)\b|--retries\b|--retry-failed\b')
TEST_TOOL = re.compile(r'test|jest|mocha|playwright|cypress|cargo|gradle', re.IGNORECASE)
RUST_FRAME = re.compile(r'#!?\[[^\]]*\](?=\s*(?:mod|use)\b)|\b(?:pub(?:\([^)]*\))?\s+)?(?:mod\s+\w+\s*(?:;|\{(?:\s*\})?)|use\s[^;]*;)|^[ \t]*\}[ \t]*$', re.MULTILINE)
# node scripts/test-orders.mjs tests something without a framework
TEST_SCRIPT = re.compile(r'(?:^|/)scripts?/test[-_][^/]+\.(?:[cm]?[jt]s|py|sh)$')
CHECKS = re.compile(r'^\s*(?:assert|test)\s|\[\[?\s|\b(?:(?:assert|expect|fail)[\w.]*\s*\(|(?:throw|raise)\b|exit\s*\(?\s*[1-9])')
PROSE = re.compile(r'(?:^|/)(?:README|CHANGELOG|LICENSE)[^/]*$|\.(?:md|rst|adoc)$')
FILTERS = ("leaves tests out", "runs only some tests", "leaves emulator tests out")
QUOTED = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
PATH = re.compile(r'(?<![\w./-])[\w./-]+\.\w+')
NUMBER = re.compile(r'\d+(?:\.\d+)?')
# Statements of a build script that decide how a check runs and when it fails
DEPENDS = re.compile(r'\b(?:dependsOn|finalizedBy)\b')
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


def without_comments(path, text):
    """Blank the comments of a settings file, so that a word in one switches nothing off."""
    if path.endswith((".js", ".mjs", ".cjs", ".ts", ".json")):
        from . import outline
        return outline.without_comments(text)
    return "\n".join(map(uncommented, re.sub(r'^[ \t]*[#;].*$', "", text, flags=re.MULTILINE).split("\n")))


def rewired(path, before, after, elsewhere):
    """Return [(statement, decide)] for those of a build script that decide how a check runs and that lost a part; additions are fine."""
    def lines(text):
        return [line for line in text.splitlines() if GATE_LINE.search(line)]

    def limits(line):
        return any(pattern.search(line) for _, pattern, _, _ in THRESHOLDS)

    def words(line):
        # Whether a limit went up or down is the business of loosened(); this only compares the wording
        for _, pattern, _, _ in THRESHOLDS:
            line = pattern.sub(lambda match: NUMBER.sub("N", match[0]), line)
        return re.findall(r'\w+', line)

    now, found = [(words(line), line) for line in lines(after)], []
    for line in dict.fromkeys(lines(before)):
        lost, closest = min(((set(words(line)) - set(other), text) for other, text in now), key=lambda one: len(one[0]), default=(set(), ""))
        # set(72 - 20) names the old limit but is another one
        if not (all(words(line) != other for other, _ in now) if limits(line) else lost or not now):
            continue
        if DEPENDS.search(line) and not COMMAND.search(line) and elsewhere.still_brought(path, places(before, line)):
            continue
        # A long command is cut off, so name what is missing
        found.append((f"{line[:160]}{f' (without {chr(44).join(sorted(lost)[:4])} now)' if 0 < len(lost) <= 4 else ''}",
                      limits(line) or not same_command(line, closest, script_of(after), elsewhere.repository)))
    return found


def places(text, statement):
    """Return the numbers of the lines that a statement takes up, wherever it stands."""
    found, inside = set(), False
    for number, line in enumerate(text.splitlines()):
        inside = line == statement if line else inside
        found |= {number} if inside else set()
    return found


def same_command(old, new, script, repository):
    """Whether a command still gets every argument, and only looks for a file or folder at another place."""
    def arguments(statement):
        match = COMMAND.search(statement)
        masked = mask(statement)[match.end():].rstrip(" )}") if match else ""
        return parts(statement[match.end() + 1:match.end() + len(masked)], masked[1:]) if masked.startswith("(") else []

    was, now = arguments(old), arguments(new)
    for place, value in enumerate(was):
        option = was[place - 1] if place else ""
        if value not in now and not (re.match(r'["\']-', option) and option in now[:-1] and same_place(value, now[now.index(option) + 1], script, repository)):
            return False
    return bool(was)


def same_place(old, new, script, repository):
    """Whether a new path stands for the old one: its file moved, or the value that the script names now contains it."""
    was, now = ([one[0] or one[1] for one in LITERAL.findall(value)] for value in (old, new))
    if len(was) != 1:
        return False
    if len(now) == 1 and LITERAL.sub("", old) == LITERAL.sub("", new):
        def there(commit, name):
            return any(f"/{path}/".find(f"/{name.strip('/')}/") >= 0 for path in repository.tree(commit))

        def stem(name):
            return name.rstrip("/").rsplit("/", 1)[-1].split(".")[0]

        return stem(was[0]) == stem(now[0]) and there(repository.base, was[0]) and not there(repository.head, was[0]) and there(repository.head, now[0])

    def contains(definition):
        # It has to name exactly the old place and not one below it, or have it from a loop: "src/main/$language"
        texts = [one[0] or one[1] for one in LITERAL.findall(definition)]
        found = [re.fullmatch("(.+)".join(map(re.escape, re.split(r'\$\w+|\$\{\w+\}', text))), was[0]) for text in texts]
        return any(match and set(match.groups()) <= set(texts) for match in found)

    return any(contains(script.values[word]) for word in re.findall(r'\w+', mask(new)) if word in script.values and word not in old)


def thresholds(path, text):
    """Return {name: sorted numbers} of the limits that a settings file sets."""
    # A limit in a comment limits nothing, and --retries of an installer is about the network
    text = INSTALLED.sub("", text)
    if not GRADLE.search(path):
        text = "\n".join(line if TEST_TOOL.search(line) else GENERAL_RETRY.sub("", line) for line in text.split("\n"))
    if RETRIES.search(path):
        text = re.sub(r'\bretries["\']?\s*:\s*(?=[^,\n]*[1-9])[^,\n\d]{0,60}(\d+)', r'maxRetries: \1', text)
    if NEXTEST.search(path):
        text = re.sub(r'^([ \t]*)retries\s*=\s*(?:\{[^}\n]*?\bcount\s*=\s*)?(?=\d)', r'\1maxRetries = ', text, flags=re.MULTILINE)
    found = {}
    if path.endswith("clippy.toml"):
        written = dict(re.findall(r'^[ \t]*([\w-]+)\s*=\s*(\d+)', text, re.MULTILINE))
        found = {name: [float(written.get(name, default))] for name, default in CLIPPY.items()}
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
    for name, _, higher, missing_is_zero in THRESHOLDS + tuple((name, None, name in CLIPPY, False) for name in sorted(
            {name for was, now in files.values() for name in {**was, **now} if name.startswith("coverage floor for ") or name in CLIPPY})):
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
        # What the coverage leaves out still runs
        text = re.sub(COVERED, "", text or "")
        found += Counter(entry[1:-1] for match in EXCLUDE_LIST.finditer(text) for entry in QUOTED.findall(match[2]) if NAMES_TEST.search(entry) and not HARMLESS.search(entry))
    return found


def relaxed_build(path, before, after, checks, elsewhere, replaces=False):
    """Return [(line, problem, decide)] for new lines of a build script, workflow or settings file that keep a check from failing.

    A step that is new as a whole cannot weaken an existing check, so its findings are only listed. replaces says that a new file
    changes how the checks of a folder run that was there before.
    """
    script, stepped = GRADLE.search(path) is not None, YAML.search(path) is not None
    before, after = normalized(path, before), normalized(path, after)

    def relaxing(text):
        return [(match, meaning) for pattern, meaning, where in RELAXING if where is None or where.search(path) for match in pattern.finditer(text or "")]

    # A statement of a script can be long: an edit elsewhere in it must not make the old part of it new
    fresh = Counter(match[0] for match, _ in relaxing(after)) - Counter(match[0] for match, _ in relaxing(before))
    # Compare by step: a new step above that reads the same must not turn an old line further down into a new one.
    # A new script cannot weaken a check that was there; a new Gradle file changes the tasks of all the others
    was, now = compared(before or "", after or "", checks) if stepped else [(), [
        Part("", "", False, {number: " ".join(line.split()) for number, line in enumerate((after or "").splitlines())}, set(),
             Part("", "", False, {number: " ".join(line.split()) for number, line in enumerate((before or "").splitlines())}, set()), before is not None or script or replaces)]]
    # Counted as a whole: wrapping or splitting a command leaves out no further task
    left_out = Counter(LEFT_OUT.findall(after or "")) - Counter(LEFT_OUT.findall(before or "")) if script or "gradle" in (after or "") else Counter()
    lines, found = (after or "").splitlines(), []
    for number, part in sorted(((number, part) for part in now for number in part.lines), key=lambda one: one[0]):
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
                instead = elsewhere.left_out_here(re.split(r'[ =]+', task)[-1], path)
                if instead != "for sure":
                    found.append((number + 1, f"leaves out a Gradle task: {text[:160]}", part.decide and not instead))
        seen, meaning, instead, argument = None, None, "", ""
        for match, what in relaxing(text) if stepped else [one for one in relaxing(text) if fresh[one[0][0]] > 0]:
            argument = option(text, match) if stepped and what in FILTERS else ""
            if argument and filtered_before(part, argument, was, elsewhere.checks_beside(path, checks), checks):
                continue
            instead = apart(after, number, argument, checks, elsewhere.usual) if argument else ""
            if instead != "for sure":
                seen, meaning = match, what
                break
        if seen:
            fresh[seen[0]] -= 1
        condition = CONDITION.match(text)
        if not meaning and part.checks and condition and excludes_pull_requests(condition[2], after):
            meaning = "no longer runs a check for pull requests"
        if not meaning and part.checks and condition and ONLY_ON_REQUEST.search(condition[2]):
            meaning = "runs a check only for pull requests that ask for it"
        if not meaning and not script and ONLY_ASKED.search(text) and not ENDS_BADLY.search(body):
            meaning = "goes on after a failing command"
        if not meaning and not script and IN_BACKGROUND.search(text) and not re.search(r'\bwait\s+(?:-n\b|["\'$%])', body):
            meaning = "goes on after a failing command in the background"
        if not meaning and part.step and ONLY_REPORTS.match(text) and any(OUR_ACTION.match(line) for line in part.lines.values()):
            meaning = "only reports instead of failing"
        if not meaning and part.step and PIPED.search(text) and not re.search(r'\bpipefail\b|\bPIPESTATUS\b', body) and not re.search(r'^[ \t]*shell:\s*["\']?bash\b', after, re.MULTILINE):
            meaning = "passes when the check fails, because the shell only looks at the last command of a pipe"
        if meaning:
            harmless = argument and meaning in FILTERS[:2] and divided(before or "", after, argument, elsewhere.usual) or script and meaning == "only reports instead of failing" and elsewhere.is_new_program(text) or meaning == "hides a failing command" and CLEANS_UP.fullmatch(text) and "$(" not in text
            found.append((number + 1, f"{meaning}: {text[:160]}", part.decide and not harmless and not (seen and instead)))
    if stepped and before and after:
        found += [(number + 1, f"still leaves out {name}, and nothing runs just that any more", True)
                  for number, name in no_longer_apart(before, after, elsewhere.repository.tree(elsewhere.repository.head), checks, elsewhere.usual) if number + 1 not in {line for line, *_ in found}]
    more = excluded(path, after) - excluded(path, before)
    found += [(1 + next((number for number, line in enumerate(lines) if entry in line), 0), f"leaves tests out: {entry}", before is not None or replaces) for entry in sorted(more)]
    if script and before and after:
        found += [(0, f"changed how a check runs: {line}", decide) for line, decide in rewired(path, before, after, elsewhere)]
    return found


def settings(repository, config):
    """Return the findings about build scripts, workflows, tool settings and the registers of the project."""
    found, limits = [], {}
    build = [(old, new) for old, new in repository.changes if BUILD_FILES.search(new or old) and not config.is_test(new or old) and not config.ignored(new or old)]
    elsewhere = Elsewhere(repository, build)
    for old, new in build:
        path = new or old
        before, after = repository.before(old), repository.after(new)
        if new:
            folder = new.rpartition("/")[0]
            replaces = old is None and FOUND_BY_TOOLS.search(new) is not None and any(name.startswith(folder and folder + "/") for name in repository.tree(repository.base))
            problems = relaxed_build(new, before, after, config.checks, elsewhere, replaces) + (filtered(repository, config, before, after, elsewhere) if GRADLE.search(new) else [])
            found += [Finding("relaxed-build", new, line, problem, decide) for line, problem, decide in problems]
        folder = path.rpartition("/")[0]
        if new or not folder or any(name.startswith(folder + "/") for name in repository.tree(repository.head)):
            # A limit that went away together with everything in its folder limits nothing any more
            limits[path] = tuple(thresholds(path, normalized(path, text) or "") for text in (before, after))
    found += [Finding("relaxed-setting", path, 0, problem) for path, problem in loosened(limits)]
    return found + stopped(repository, config, build, elsewhere) + narrowed(repository, config) + tampered(repository, config, build) + lost_modules(repository, config) + other_versions(repository) + registers(repository, config)


def stopped(repository, config, build, elsewhere):
    """Return findings for checks that nothing starts any more, or that no longer start for pull requests."""
    found, node = [], tuple(node_scripts(repository.read(commit, "package.json"), config.checks) for commit in (repository.base, repository.head))
    if any(path and path.startswith(".github/") for change in repository.changes for path in change):
        # Another workflow has to take over a check that one of them drops; a build script that depends on it may never run
        found += [Finding("relaxed-build", path, 0, problem, decide) for path, problem, decide in lost_checks(
            *(repository.matching(commit, lambda name: STARTERS.search(name) is not None) for commit in (repository.base, repository.head)),
            repository.tree(repository.head), config.checks, elsewhere.taken_over, node)]
    scripts = [(old, new) for old, new in build if not (new or old).startswith(".github/")]
    ran = {name: old for old, _ in scripts if old for name in checks_run(repository.before(old), config.checks)}
    still = {name for _, new in scripts if new for name in checks_run(repository.after(new), config.checks)}

    def elsewhere(name):
        word = re.match(r'[\w.-]+', name.rsplit(":", 1)[-1])[0]
        # The definition of a task alone does not run it
        return any(name in checks_run(line, config.checks) and not re.search(r'\b(?:register|named)\b', line)
                   for path, line in repository.lines_with(word) if BUILD_FILES.search(path) or path.startswith(".github/"))

    more = [Finding("relaxed-build", ran[name], 0, f"{name} no longer runs") for name in sorted(set(ran) - still) if not elsewhere(name) and not in_other_words(name, node, still.__contains__)]
    known = {finding.text for finding in found}
    return found + [finding for finding in more if finding.text not in known]


def parsed(path, text):
    if path.endswith(".toml"):
        return tomllib.loads(text)
    return json.loads(text)


def flat(value, path=()):
    """Flatten nested tables into {"a.b.c": value}; the tables themselves are in it as well."""
    merged = {".".join(path): value}
    for key, item in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        merged.update(flat(item, (*path, str(key))))
    return merged


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def limited(limit, path, text):
    """Return {name: number} of what one limit watches in a file."""
    if limit.pattern:
        found = {}
        for match in re.finditer(limit.pattern, text, re.MULTILINE):
            name, number = (match[1], match[2]) if match.re.groups == 2 else ("value", match[1])
            found[name] = float(number)
        return found
    return {key: number for key, number in flat(parsed(path, text)).items() if is_number(number) and key_matches(key, limit.keys)}


def no_numbers(limit, before, after, now):
    """Return [(key, path, number or None)] where something else took the place of a number; now is {path: everything in the new file}.

    A tool that compares with true takes it for 1, and one that finds null or a text may stop comparing."""
    found = [(key, path, numbers[path]) for key, numbers in before.items() for path in numbers
             if key in now.get(path, {}) and not is_number(now[path][key]) and not isinstance(now[path][key], (dict, list))]
    # true between numbers is meant as one of them
    found += [(key, path, None) for path, values in now.items() for key, value in values.items() if value is True and key not in before and key_matches(key, limit.keys)
              and (near := [other for name, other in values.items() if name != key and name.rpartition(".")[0] == key.rpartition(".")[0] and name]) and all(map(is_number, near))]
    return found


def name_words(key):
    return {word.lower().rstrip("s") for word in re.findall(r'[A-Z]?[a-z]{3,}', key.rpartition(".")[2])}


def named_limit(limit, key):
    """Return the part of a watched key that is written out, "limits" for "limits.*" and all of "tolerance": it is a setting and no entry of a register."""
    for one in limit.keys if not limit.pattern and key_matches(key, limit.keys) else ():
        if key_matches(key, (one,)):
            plain = re.match(r'[^*?\[]*', one)[0]
            return plain if plain == one else plain.rpartition(".")[0]
    return ""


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
    added, base = {new for old, new in repository.changes if new and new != old}, set(repository.tree(repository.base))

    def moved(old, new):
        """Whether a file came with this change and most of it stood in the old one before."""
        if new not in added or new in base or old not in base:
            return False
        kept = substantial(repository.after(old) or "")
        taken, whole = substantial(repository.before(old) or "") - kept, substantial(repository.after(new) or "")
        return bool(whole) and len(whole & taken) * 2 >= len(whole)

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
        now = {path: flat(parsed(path, text)) for path, text in files.items()} if read is limited and not entry.pattern else {}
        def renamed(path, key, number, now=now):
            """Whether a limit has another name now, and a script asks for that one: taking the old name away alone switches the limit off."""
            known, ours = flat(parsed(path, repository.before(path) or "{}")), name_words(key)
            for name, value in now.get(path, {}).items():
                if is_number(value) and name not in known and (value <= number if entry.looser == "higher" else value >= number) and name_words(name) & ours:
                    readers = {one.rpartition(".")[2] for one in (name, key) for where, _ in repository.lines_with(one.rpartition(".")[2]) if CODE.search(where) and not config.is_test(where)}
                    if readers == {name.rpartition(".")[2]}:
                        return True
            return False

        problems = relaxed_limits(entry, *sides, now, renamed) if read is limited else [(where, problem) for problem in relaxed_list(entry, *sides, moved)]
        found += [Finding("relaxed-setting", path, 0, problem) for path, problem in problems]
    return found


def relaxed_limits(limit, before, after, there, renamed):
    """Return [(path, what became more lenient)] between two {key: {path: number}}; there is {path: everything in the new file}."""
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
    replaced = no_numbers(limit, before, after, there)
    problems += [(path, f"{key} went from {shown(number or 0)} to {json.dumps(there[path][key], ensure_ascii=False)[:40]}, which is no number") for key, path, number in replaced
                 if number is not None or higher and limit.unlisted == "zero"]
    lost = [entry for entry in lost if entry not in replaced]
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
    for key, path, number in lost:
        name = named_limit(limit, key)
        # An exception that nobody needs any more goes away; a limit with a name of its own only does so together with the check
        if not higher or limit.unlisted == "unlimited" or limit.pattern and re.compile(limit.pattern).groups == 1 or name and name not in there.get(path, {}) and not renamed(path, key, number):
            problems.append((path, f"{key} of {shown(number)} was removed"))
    return problems


def substantial(text):
    return {line.strip() for line in text.splitlines() if len(line.strip()) > 9 and not re.match(r'\s*(?:import|package|using|#include|from)\b', line)}


def relaxed_list(listing, before, after, moved):
    """Return what became more lenient. moved(old file, new file) says whether code went from one to the other: its entry may go with it."""
    lost, new = before - after, after - before
    for entry in list(new):
        for path in PATH.findall(entry):
            source = next((old for old in lost for was in PATH.findall(old) if was != path and old.replace(was, path) == entry and moved(was, path)), None)
            if source:
                new[entry] -= 1
                lost[source] -= 1
                break
    more = +new if listing.looser == "longer" else +lost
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
    if path.endswith((*JVM, ".rs")):
        text = "".join(" " if shown == " " else character for character, shown in zip(text, (rust.mask if path.endswith(".rs") else mask)(text)))
        # An empty module and an import are no test yet
        text = RUST_FRAME.sub(" ", text) if path.endswith(".rs") else text
    elif path.endswith((".py", ".sh", ".yml", ".yaml", ".toml", ".rb")):
        text = "\n".join(map(uncommented, text.split("\n")))
    elif CODE.search(path):
        text = without_comments("a.js", text)
    # Spaces only matter inside of a text
    return " ".join(text.split()) + "\0".join(QUOTED.findall(text)) if text.strip() else ""


def tests_something(repository, config, old, new):
    """Whether a change to a test file can show anything: deleting it or a part of it, moving it, or editing a comment or a text in its folder cannot."""
    if not new or PROSE.search(new):
        return False
    before, after = repository.before(old) or "" if old else "", repository.after(new) or ""
    if not config.is_test(new):
        # A script may as well only start the tests, so it has to bring a check
        return not config.tests and TEST_SCRIPT.search(new) is not None and bool(asserted(new, after) - asserted(new, before))
    more = Counter(line.strip() for line in after.splitlines()) - Counter(line.strip() for line in before.splitlines())
    return any(more) and substance(new, after) not in ("", substance(old, before) if old else "")


def asserted(path, text):
    """Count the lines of a script that can make it fail."""
    text = "\n".join(map(uncommented, text.split("\n"))) if path.endswith((".py", ".sh")) else without_comments("a.js", text)
    return Counter(line.strip() for line in text.split("\n") if CHECKS.search(line))


def together(repository, config, title):
    """Return findings about what a change contains as a whole."""
    paths = [new or old for old, new in repository.changes]
    code = [path for path in paths if config.is_product(path)]
    # Whatever starts NeriGuard, and its settings, judge this change
    judges = [path for path in dict.fromkeys(map(rust.file_of, paths)) if path == "neriguard.toml" or any(matches(path, one) for one in config.gates)
              or WORKFLOW.search(path) and "neriguard" in (repository.before(path) or "").lower()]
    found = []
    if code and judges:
        found.append(Finding("own-judge", judges[0], 0, ", ".join(judges[:4]) + (" …" if len(judges) > 4 else "")))
    logic = [path for path in code if CODE.search(path)]
    if logic and config.intent(title) == "fix" and not any(tests_something(repository, config, old, new) for old, new in repository.changes):
        found.append(Finding("fix-without-test", logic[0], 0, title.strip()[:120]))
    return found
