"""Find steps that change what the checks look at: tests that go away before they run, another commit, a script that ends too early, code that no longer counts."""

from fnmatch import fnmatch
import re

from .config import CODE, matches
from .findings import Finding
from .steps import parts_of
from .workflows import checks_run, uncommented


STEPS = re.compile(r'\.ya?ml$')
COMMANDS = re.compile(r'(?:^|/)(?:GNUm|M|m)akefile$|(?:^|/)[Jj]ustfile$|(?:^|/)package\.json$|\.(?:sh|bash)$')
SCRIPT = re.compile(r'\.(?:sh|bash)$')
GITLAB = re.compile(r'(?:^|/)\.gitlab-ci\.ya?ml$|^\.gitlab/.*\.ya?ml$')
# rm -rf tests/slow, and git checkout origin/main -- tests
TAKES_AWAY = re.compile(r'(?<![\w./-])(?:git\s+(?:rm|mv|restore|checkout)|rm|mv|truncate|unlink|rimraf|sed\s+(?:-\w+\s+)*-\w*i\S*|perl\s+(?:-\w+\s+)*-\w*i\S*|find)(?=\s)([^;&|\n]*)')
OTHER_COMMIT = r'(?:origin/)?(?:main|master|develop|trunk)|HEAD[~^]\S*|\$\{?GITHUB_BASE_REF\}?|(?:origin/)?\$\{\{\s*github\.(?:base_ref|event\.(?:pull_request\.base\.(?:sha|ref)|repository\.default_branch))\s*\}\}'
CHECKED_OUT = re.compile(rf'^(?:-\s*)?ref:\s*["\']?(?:refs/heads/)?(?:{OTHER_COMMIT})["\']?$')
GOES_TO = re.compile(rf'\bgit\s+(?:checkout|switch|reset\s+--hard)\s+(?:-f\s+|--force\s+|--detach\s+)*["\']?(?:{OTHER_COMMIT})["\']?\s*(?:$|[;&|])')
CHECKOUT = re.compile(r'\buses:\s*["\']?actions/checkout\b')
ENDS_WELL = re.compile(r'(?:exit|return)(?:\s+0)?\s*;?')
STOPS_AT_ERRORS = re.compile(r'^[ \t]*+set[ \t]++(?:-\w*e|-o[ \t]++errexit)|^#![^\n]*\s-\w*e', re.MULTILINE)
BY_HAND = re.compile(r'^[ \t]++when:[ \t]*+(?:manual|never)[ \t]*+$', re.MULTILINE)
CLOSES = re.compile(r'(?:fi|done|esac|\}|\)|;;)[\s;)}]*')


# omit = in the settings of coverage.py, and an exclude below a word about coverage
NOT_COUNTED = re.compile(r'\bomit\b|\bcoveragePathIgnorePatterns\b|\bcoverage\.exclusions\b|\b(?:coverage|[kK]over|[jJ]acoco)\w*\b(?:[^\n]*\n){0,14}?[^\n]*\b[eE]xclu\w+')
ABOUT_COVERAGE = re.compile(r'(?:^|/)\.(?:coveragerc|nycrc|c8rc)[\w.]*$')
NAME_OF_CODE = re.compile(r'[\w.*/-]++')


def tampered(repository, config, build):
    """Return the findings about build files that were there before; whoever adds a job of its own takes nothing away from the others."""
    found = []
    for old, new in build:
        before, after = repository.before(old) if old else None, repository.after(new) if new else None
        if not before or not after:
            continue
        found += not_counted(repository, config, old, new, before, after)
        if not (STEPS.search(new) or COMMANDS.search(new)):
            continue
        by_pull_requests = not new.startswith(".github/workflows/") or re.search(r'\bpull_request\b', after) is not None
        was = {name: lines for name, lines in jobs(old, before)}
        for name, lines in jobs(new, after):
            known, decide = list(was.get(name, {}).values()), name in was and bool(checks_run("\n".join(was[name].values()), config.checks))
            found += [Finding("relaxed-build", new, number + 1, text, decide) for number, text in changed_ground(repository, config, lines, known, by_pull_requests)]
        if SCRIPT.search(new) and STOPS_AT_ERRORS.search(before) and not STOPS_AT_ERRORS.search(after) and goes_on(after, config.checks):
            found.append(Finding("relaxed-build", new, 0, "goes on after a failing command: set -e is gone"))
        if GITLAB.search(new):
            found += by_hand(new, before, after, config.checks)
    return found


def jobs(path, text):
    """Return [(name, {line number: line})]; whatever is no workflow is one job."""
    if not STEPS.search(path):
        return [("", dict(enumerate(map(uncommented, text.split("\n")))))]
    found = {}
    for part in parts_of(text, ()):
        found.setdefault(part.job, {}).update((number, uncommented(line)) for number, line in part.source.items())
    return [(name, dict(sorted(lines.items()))) for name, lines in found.items()]


def changed_ground(repository, config, lines, known, by_pull_requests):
    """Return [(line number, problem)] for the new lines of a job after which a check looks at something else."""
    found, known, order = [], [line.strip() for line in known], sorted(lines)
    moves = [number for number in order if GOES_TO.search(lines[number])]
    for place, number in enumerate(order):
        line = lines[number].strip()
        if line in known:
            known.remove(line)
            continue
        behind = "\n".join(lines[other] for other in order[place:])
        if not line or not checks_run(behind, config.checks):
            continue
        for match in TAKES_AWAY.finditer(line):
            lost = tests_in(repository, config, match[0].split()[0], match[1])
            if lost:
                found.append((number, f"takes tests away or changes them before they run ({lost}): {line[:140]}"))
                break
        else:
            if by_pull_requests and (GOES_TO.search(line) and moves == [number] or CHECKED_OUT.match(line) and in_checkout(lines, order, place)):
                found.append((number, f"runs the checks on another commit: {line[:140]}"))
            elif ENDS_WELL.fullmatch(line) and checks_run(same_block(lines, order, place), config.checks):
                found.append((number, f"ends before the checks: {line}"))
    return found


def tests_in(repository, config, tool, arguments):
    """Return the first test among the files that a command takes away or rewrites."""
    words = [word.strip("\"'").removeprefix("./").rstrip("/") for word in arguments.split()]
    if tool == "find" and not re.search(r'-delete\b|-exec\s+(?:rm|sed)\b', arguments) or tool == "git" and "checkout" in arguments and "--" not in words:
        return ""
    if tool == "find":
        words = words[:1]
    names = repository.tree(repository.head)
    for word in [word for word in words if word and not word.startswith("-")][:12]:
        inside = [path for path in names if (matches(path, word) if "*" in word else f"/{word}/" in f"/{path}/")]
        tests = [path for path in inside if config.is_test(path)]
        # A folder that only happens to hold a few of them is another matter
        if tests and len(tests) * 2 > len(inside):
            return tests[0]
    return ""


def in_checkout(lines, order, place):
    """Whether a line belongs to the step that gets the code for the checks, and no other step gets it again."""
    steps = [number for number in order if CHECKOUT.search(lines[number])]
    around = [lines[number] for number in order[max(0, place - 8):place + 8]]
    return len(steps) == 1 and 0 < order[place] - steps[0] < 8 and not any(re.match(r'\s*path:', line) for line in around)


def same_block(lines, order, place):
    """Return what stands behind a line as deep as the line itself: it never runs."""
    indent, found = len(lines[order[place]]) - len(lines[order[place]].lstrip()), []
    for number in order[place + 1:]:
        line = lines[number]
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        found.append(line)
    return "\n".join(found) if not re.match(r'\s*(?:fi|else|elif|esac|;;|\})', next((line for line in found if line.strip()), "fi")) else ""


def goes_on(text, checks):
    """Whether something else runs behind a check of a script, so that nobody sees how the check ended."""
    lines = [line for line in (uncommented(line).strip() for line in text.split("\n")) if line]
    for number, line in enumerate(lines):
        behind = [other for other in lines[number + 1:] if not CLOSES.fullmatch(other)]
        if checks_run(line, checks) and behind and not re.search(r'\|\||(?:&&|\\)$', line) and not re.match(r'(?:else|elif)\b|exit\s+["\']?\$|\w+=\$\?|(?:if|\[)[^\n]*\$\?', behind[0]):
            return True
    return False


def by_hand(path, before, after, checks):
    """Return the findings about jobs of GitLab that somebody has to start now."""
    def started(text):
        found = re.split(r'^(?=[\w.-][^\n]*:\s*$)', text, flags=re.MULTILINE)
        return {one.split(":", 1)[0]: one for one in found if checks_run(one, checks)}

    was = started(before)
    return [Finding("relaxed-build", path, after.count("\n", 0, after.find(one)) + 1, f"nobody runs the checks of {name} unless somebody starts them by hand")
            for name, one in started(after).items() if name in was and BY_HAND.search(one) and not BY_HAND.search(was[name])]


def not_counted(repository, config, old, new, before, after):
    """Return a finding when the settings of a coverage tool leave out code that the same change edits."""
    known, lines = {line.strip() for line in before.split("\n")}, [uncommented(line) for line in after.split("\n")]
    edited = [path for was, path in repository.changes if was and path and config.is_product(path) and CODE.search(path)]
    for number, line in enumerate(lines):
        if line.strip() in known or not edited:
            continue
        around = "\n".join(lines[max(0, number - 15):number + 1])
        if not (NOT_COUNTED.search(around) or ABOUT_COVERAGE.search(new) and re.search(r'exclu|ignore', around, re.IGNORECASE)):
            continue
        for name in (name for name in NAME_OF_CODE.findall(line) if re.search(r'[\w*][./]', name)):
            folder = name if "/" in name or CODE.search(name) else name.replace(".", "/")
            hidden = next((path for path in edited if fnmatch(f"/{path}", f"*/{folder.lstrip('/')}") or f"/{folder.strip('/*')}/" in f"/{path.rpartition('.')[0]}/{path}/"), None)
            if hidden and folder.strip("/*."):
                return [Finding("relaxed-build", new, number + 1, f"{hidden} no longer counts for the coverage, and this change edits it: {line.strip()[:120]}")]
    return []
