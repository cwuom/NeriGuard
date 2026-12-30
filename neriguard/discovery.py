"""Find tests that their runner passes over without a word: in a class that it cannot make, hidden, with an argument, inside of another function, or with a tag that every task leaves out."""

import ast
import re

from . import jvm, python_tests
from .findings import Finding
from .outline import LANGUAGES, mask_script
from .source import match_braces


JVM = (".kt", ".java")
JUPITER = re.compile(r'\borg\.junit\.jupiter\b')
OTHER_RUNNERS = re.compile(r'\bio\.kotest\b|\borg\.testng\b|\bspek\b|\bEnclosed\b|\bHierarchicalContextRunner\b|\bNestedRunner\b')
NOT_STARTED = re.compile(r'\b(private|static)\b')
GIVES_BACK = re.compile(r'\)\s*:\s*(?!Unit\b)\w')
SWIFT_TESTS = re.compile(r'\bclass\s+\w+\s*:\s*[^{]*\bXCTestCase\b[^{]*(?=\{)')
SWIFT_TEST = re.compile(r'\bfunc\s+(?P<name>test\w*)\s*(?P<given>\([^)]*\))(?P<gives>\s*(?:async\s*)?(?:throws\s*)?->\s*(?!Void\b|\(\s*\))\w+)?')
GO_TEST = re.compile(r'^func\s+(?P<name>test[A-Z_]\w*|Test[a-z]\w*)\s*\(\s*\w+\s+\*testing\.T\s*\)', re.MULTILINE)
GRADLE_FILE = re.compile(r'\.gradle(?:\.kts)?$|^(?:buildSrc|build-logic)/.*\.(?:kt|java|groovy)$')
PYTEST_FILE = re.compile(r'(?:^|/)(?:pytest\.ini|\.pytest\.ini|pyproject\.toml|setup\.cfg|tox\.ini)$')
COMMANDS = re.compile(r'^\.github/(?:workflows|actions)/.*\.ya?ml$|(?:^|/)(?:Makefile|justfile|noxfile\.py|[\w.-]+\.sh)$')
EXCLUDES = re.compile(r'\bexclude(?:Tags|Categories)\s*(?:\(\s*|(?=\s["\']))(?P<names>[^)\n]+)')
INCLUDES = re.compile(r'\binclude(?:Tags|Categories)\s*(?:\(\s*|(?=\s["\']))(?P<names>[^)\n]+)|<groups>(?P<groups>[^<]+)<|-D(?:groups|includedGroups)[ =](?P<given>\S+)')
OWN_TASK = re.compile(r'\b(?:register|create|registering|creating|named|task)\b\s*(?:<\s*\w+\s*>)?\s*\(?\s*["\']?(\w*)')
MARKED = re.compile(r'(?<![\w-])-m[ =]?\s*\\?["\']?(?P<said>(?!pytest\b)[\w ]+)')
TAGGED = re.compile(r'@(?:[\w.]+\.)?(?:Tag|Category|Tags|IncludeCategories)\s*\(')


def passed_over(repository, config, new_cases):
    """Return the findings about new tests that no runner starts."""
    found = tagged(repository, config, new_cases)
    for old, new in repository.changes:
        if not new or not config.is_test(new):
            continue
        text, known = repository.after(new) or "", repository.before(old) or ""
        sure = not own_runner(config, new)
        looks = in_jvm if new.endswith(JVM) else in_swift if new.endswith(".swift") else in_go if new.endswith("_test.go") else in_python if new.endswith(".py") else None
        if looks is None:
            continue
        was = {name for name, *_ in looks(old, known)} if old and known else set()
        if new.endswith(JVM):
            found += never_extended(repository, new, text, known)
        if new.endswith("_test.go"):
            found += behind_a_build_tag(repository, new, text, known)
        if new.endswith(".py") and re.search(r'^[ \t]*async\s+def\s+test|\byield\b', text, re.MULTILINE):
            alone = "async def test" in text and not with_a_plugin(repository)
            before = {name for name, *_ in never_awaited(known, alone)}
            found += [off(new, line, name, reason, sure) for name, line, reason in never_awaited(text, alone) if name not in before]
        for name, line, reason in looks(new, text):
            if name not in was and called_nowhere(repository, new, text, name):
                found.append(off(new, line, name, reason, sure))
    return found


def off(path, line, name, reason, sure):
    return Finding("test-off", path, line, f"{name} never runs: {reason}" if sure else f"{name} may never run: {reason}, and nobody can tell from here what the runner of the project does", sure)


def own_runner(config, path):
    """Whether the project runs a test of Python with a program of its own, which may do what pytest and unittest do not."""
    return path.endswith(".py") and any(one.kind == "command" and not re.search(r'\b(?:pytest|py\.test|unittest|tox|nox|hatch)\b', " ".join(one.command)) and one.takes(path) for one in config.runners)


def called_nowhere(repository, path, text, name):
    if path.endswith((*JVM, ".py")):
        return True
    return len(re.findall(rf'(?<!\w){re.escape(name)}(?!\w)', text)) == 1 and len(repository.lines_with(name)) <= 1


def in_jvm(path, text):
    """Yield (name, line, reason) for the tests in a Kotlin or Java file that JUnit does not start."""
    if not jvm.TEST.search(text) or OTHER_RUNNERS.search(text):
        return
    masked = jvm.readable(path, text)
    pairs = match_braces(masked)
    around = jvm.classes(masked, pairs)
    bodies = sorted(jvm.functions(masked, pairs))
    ends = sorted(end for _, _, _, end in bodies)
    starts = [0] + [match.end() for match in re.finditer(r'\n', masked)]
    jupiter = JUPITER.search(text) is not None
    for start, name, body, end in bodies:
        header = jvm.header_of(masked, ends, start)
        if not jvm.TEST.search(header):
            continue
        shown, line = name.strip("`"), jvm.line_of(starts, start)
        homes = [(first, title) for first, last, title in around if first < start < last]
        inner = next((title for place, (first, title) in enumerate(homes) if place and needs_an_owner(masked, path, first, title)), "")
        if inner:
            yield shown, line, f"JUnit does not start the tests of the inner class {inner}, which has no @Nested"
        elif jupiter and (hidden := NOT_STARTED.search(re.sub(r'@\w+(?:\([^()]*\))?', "", header))) and "@TestFactory" not in header:
            yield shown, line, f"JUnit passes over {hidden[1]} methods"
        elif jupiter and path.endswith(".kt") and "@TestFactory" not in header and GIVES_BACK.match(masked, jvm.closing(masked, masked.find("(", start)) - 1):
            yield shown, line, "JUnit passes over methods that return something"


def never_extended(repository, path, text, known):
    """Return the findings about tests in an abstract class that no other class extends."""
    found = []
    masked = jvm.readable(path, text) if re.search(r'\babstract\s+class\b', text) and not OTHER_RUNNERS.search(text) else ""
    for match in re.finditer(r'\babstract\s+class\s+(\w+)', masked):
        opening = masked.find("{", match.end())
        # A class without a body stands in front of the one that the bracket belongs to
        if opening < 0 or re.search(r'\b(?:class|interface|object|fun)\s', masked[match.end():opening]) or not jvm.TEST.search(masked, opening, jvm.closing(masked, opening)) or re.search(rf'\babstract\s+class\s+{match[1]}\b', known):
            continue
        if not any(re.search(rf'(?:\bextends\s+|[:,]\s*)(?:[\w.]+\.)?{match[1]}\b|\bobject\s*:\s*{match[1]}\b|\bnew\s+{match[1]}\b', line) for _, line in repository.lines_with(match[1])):
            found.append(Finding("test-off", path, masked.count("\n", 0, match.start()) + 1, f"its tests never run: {match[1]} is abstract, and no class extends it"))
    return found


def needs_an_owner(masked, path, opening, title):
    """Whether a class inside of another one can only be made with an object of that one, and JUnit is not told so."""
    head = masked[max(0, masked.rfind("}", 0, opening), masked.rfind("{", 0, opening), masked.rfind(";", 0, opening)):opening]
    if "Nested" in head or re.search(r'\b(?:abstract|open|interface|object|enum|record)\b', head):
        return False
    return re.search(rf'\binner\s+(?:\w+\s+)*class\s+{re.escape(title)}\b', head) is not None if path.endswith(".kt") else re.search(r'\bclass\b', head) is not None and not re.search(r'\bstatic\b', head)


def in_swift(path, text):
    masked = LANGUAGES[".swift"].mask(text)
    for one in SWIFT_TESTS.finditer(masked):
        last = jvm.closing(masked, one.end())
        for match in SWIFT_TEST.finditer(masked, one.end(), last):
            line = masked.count("\n", 0, match.start("name")) + 1
            if match["given"].strip("() \n"):
                yield match["name"], line, "XCTest only starts methods without arguments"
            elif match["gives"]:
                yield match["name"], line, "XCTest only starts methods that return nothing"
            elif hidden := re.search(r'\b(?:private|fileprivate|static)\b', re.split(r'[\n;{}]', masked[max(0, match.start() - 200):match.start()])[-1]):
                yield match["name"], line, f"XCTest does not see {hidden[0]} methods"


def in_go(path, text):
    masked = mask_script(text, script=False)
    for match in GO_TEST.finditer(masked):
        yield match["name"], masked.count("\n", 0, match.start()) + 1, "Go only starts functions called Test, with a capital letter after it"


def in_python(path, text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return
    for node in tree.body:
        if isinstance(node, python_tests.FUNCTION) and not any(re.search("fixture|register", ast.unparse(one)) for one in node.decorator_list):
            yield from nested(node)
        if isinstance(node, ast.ClassDef):
            made = any(isinstance(one, python_tests.FUNCTION) and one.name in ("__init__", "__new__") for one in node.body)
            plain = not node.bases or all(isinstance(base, ast.Name) and base.id == "object" for base in node.bases)
            for one in node.body:
                if isinstance(one, python_tests.FUNCTION):
                    if made and plain and node.name.startswith("Test") and one.name.startswith("test"):
                        yield one.name, one.lineno, f"pytest passes over {node.name}, because it has an __init__"
                    yield from nested(one)


def with_a_plugin(repository):
    """Whether anything in the project names a plugin that runs async tests."""
    return any(re.search(r'\b(?:pytest[-_]?asyncio|asyncio_mode|anyio|pytest[-_]trio|pytest[-_]tornasync|pytest[-_]aiohttp|aiohttp\.test_utils|pytest[-_]twisted)\b', line) for _, line in
               repository.lines_with("pytest-asyncio", "pytest_asyncio", "asyncio_mode", "anyio", "pytest-trio", "pytest-tornasync", "pytest-aiohttp", "pytest-twisted", "aiohttp"))


def never_awaited(text, alone):
    """Yield the tests that are generators or coroutines which nobody runs. alone says that no plugin of pytest does it."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return
    for home, node in [(None, one) for one in tree.body] + [(one, inside) for one in tree.body if isinstance(one, ast.ClassDef) for inside in one.body]:
        if not isinstance(node, python_tests.FUNCTION) or not node.name.startswith("test"):
            continue
        bases = {python_tests.name_of(base) for base in home.bases} if home else set()
        decorated = " ".join(map(ast.unparse, node.decorator_list))
        if isinstance(node, ast.AsyncFunctionDef):
            if "TestCase" in bases and not decorated:
                yield node.name, node.lineno, "unittest makes a coroutine of it and never awaits it; that takes an IsolatedAsyncioTestCase"
            elif alone and not bases and (not decorated or re.fullmatch(r'pytest\.mark\.(?:asyncio|parametrize\(.*\))', decorated, re.DOTALL)):
                yield node.name, node.lineno, "pytest does not run async tests without a plugin, and the project has none"
        elif "fixture" not in decorated and any(isinstance(one, (ast.Yield, ast.YieldFrom)) for one in own_nodes(node)):
            yield node.name, node.lineno, "it has a yield, and pytest does not run generators"


def own_nodes(function):
    """Yield the nodes of a function without those of the functions inside of it."""
    waiting = list(function.body)
    while waiting:
        node = waiting.pop()
        if not isinstance(node, (*python_tests.FUNCTION, ast.Lambda)):
            yield node
            waiting += ast.iter_child_nodes(node)


BUILD_TAG = re.compile(r'^//go:build\s+(\w+)\s*$', re.MULTILINE)
KNOWN_TAGS = re.compile(r'(?:linux|darwin|windows|unix|freebsd|openbsd|netbsd|android|ios|js|wasm|wasip1|plan9|solaris|aix|amd64|arm64|arm|386|riscv64|cgo|race|msan|asan|gc|gccgo|goexperiment\S*|go1\.\d+)$')


def behind_a_build_tag(repository, path, text, known):
    """Return the finding about a test file of Go that is only compiled with a tag which nobody gives."""
    match = BUILD_TAG.search(text.split("package ", 1)[0])
    if not match or KNOWN_TAGS.match(match[1]) or match[0] in known or not re.search(r'^func\s+Test\w*\(', text, re.MULTILINE):
        return []
    if any(re.search(rf'-tags\b[ =]["\']?[\w, ]*\b{match[1]}\b', line) or GO_BUILD_FLAGS.search(line) or line.strip() == match[0] and other != path for other, line in repository.lines_with(match[1])):
        return []
    return [Finding("test-off", path, 0, f"its tests never run: they need the build tag {match[1]}, and nothing gives it")]


GO_BUILD_FLAGS = re.compile(r'buildFlags|GOFLAGS|build-tags|BuildTags|build_tags')


def nested(function):
    """Yield the tests inside of a function that does not hand them out."""
    used = {one.id for one in ast.walk(function) if isinstance(one, ast.Name)}
    for one in function.body:
        if isinstance(one, python_tests.FUNCTION) and one.name.startswith("test_") and one.name not in used and not one.decorator_list and any(isinstance(node, ast.Assert) for node in ast.walk(one)):
            yield one.name, one.lineno, f"it stands inside of {function.name}, which does not call it"


def tags_left_out(repository, commit):
    """Return {tag or name of a category: the file that leaves it out} for those that nothing in the project runs."""
    out, taken, runs, settings = {}, set(), [], {}
    for path in repository.names(commit):
        kind = next((one for one in (GRADLE_FILE, PYTEST_FILE, COMMANDS) if one.search(path)), None)
        if kind is None and path.rsplit("/", 1)[-1] != "pom.xml":
            continue
        text = "\n".join("" if line.lstrip().startswith(("#", "//")) else line for line in (repository.whole(commit, path) or "").splitlines())
        taken |= {name for match in INCLUDES.finditer(text) for name in words(next(filter(None, match.groups()), ""))}
        if kind is GRADLE_FILE:
            for match in EXCLUDES.finditer(text):
                if for_every_task(text, match.start()):
                    out.update({name: path for name in words(match["names"])})
        elif kind is None:
            out.update({name: path for one in re.findall(r'<excludedGroups>([^<$]+)<', text) for name in words(one)})
        elif kind is PYTEST_FILE:
            settings.update({name: path for one in re.findall(r'^[ \t]*addopts[ \t]*=.*(?:\n[ \t]+.*)*', text, re.MULTILINE) for match in MARKED.finditer(one) for name in without(match["said"])})
        else:
            runs += [(path, line) for line in re.findall(r'(?<![\w-])(?:pytest|py\.test)(?![\w.-]).*', text) if not line.startswith("pytest ==")]
    for path, line in runs:
        said = [match["said"] for match in MARKED.finditer(line)]
        settings = {name: home for name, home in settings.items() if not said or name in without(said[-1])}
    if runs and all(MARKED.search(line) for _, line in runs):
        common = set.intersection(*(without(MARKED.search(line)["said"]) for _, line in runs))
        out.update({name: runs[0][0] for name in common})
    out.update(settings)
    return {name: path for name, path in out.items() if name not in taken}


def without(said):
    """Return the marks that a selection leaves out in any case."""
    return set() if re.search(r'\bor\b', said) else set(re.findall(r'\bnot\s+(\w+)', said))


def for_every_task(text, offset):
    """Whether a line of a Gradle file counts for all tests, not only under a condition or for one more task."""
    depth, at = 0, offset
    while at > 0:
        at -= 1
        depth += {"}": 1, "{": -1}.get(text[at], 0)
        if depth < 0:
            depth, head = 0, text[text.rfind("\n", 0, at) + 1:at]
            task = OWN_TASK.search(head)
            if re.search(r'\bif\s*\(|\belse\b', head) or task and not re.fullmatch(r'test|(?:test\w*UnitTest)', task[1]):
                return False
    return not re.search(r'\bif\s*\(|\?', text[text.rfind("\n", 0, offset) + 1:offset]) and ("withType" in text or not re.search(r'\b(?:register|create|registering|creating)\b\s*(?:<\s*Test\s*>|\([^)\n]*\bTest\b)|\btype\s*:\s*Test\b', text))


def words(said):
    """Return the tags in a list of texts, and the bare names of the classes in one."""
    quoted = re.findall(r'["\']([^"\']+)["\']', said)
    return {one.split(".")[-1].split("$")[-1] for part in (quoted or re.findall(r'[\w.$]+', said)) for one in re.split(r'[\s,|&()]+', re.sub(r'(?:::class|\.class)\b.*', "", part)) if one}


def tagged(repository, config, new_cases):
    """Return the findings about tests with a tag that every task leaves out, when that is new."""
    left_out = tags_left_out(repository, repository.head)
    if not left_out:
        return []
    was, found, changed = tags_left_out(repository, repository.base), [], {new: old for old, new in repository.changes}
    for case in new_cases:
        if not case.path.endswith((*JVM, ".py")) or case.path not in changed:
            continue
        text = repository.after(case.path) or ""
        name = next((one for one in sorted(tags_of(case, case.path, text)) if one in left_out), "")
        if name and not (name in was and all(re.search(rf'\b{re.escape(one)}\b', repository.before(changed[case.path]) or "") for one in (name, case.name))):
            found.append(Finding("test-off", case.path, case.line, f"{case.name} never runs: {left_out[name]} leaves out {name}, and nothing else runs it"))
    for name in sorted(set(left_out) - set(was)):
        # Tests that had the tag before
        others = {path for path, line in repository.lines_with(name) if path not in changed and config.is_test(path) and (TAGGED.search(line) or re.search(rf'\bmark\s*\.\s*{re.escape(name)}\b', line))}
        if others:
            found.append(Finding("test-off", left_out[name], 0, f"leaves out {name}, the tag of tests in {len(others)} files, and nothing else runs them"))
    return found


def tags_of(case, path, text):
    if path.endswith(".py"):
        everywhere = " ".join(re.findall(r'^pytestmark\s*=\s*(.*(?:\n[ \t]+.*)*)', text, re.MULTILINE))
        return set(re.findall(r'\bmark\s*\.\s*(\w+)', f"{case.head} {everywhere}"))
    # What stands in front of the class counts for all of its tests
    before = text[:re.search(r'\bclass\s+\w+', text).start()] if re.search(r'\bclass\s+\w+', text) else ""
    return {name for part in (case.head, before) for match in TAGGED.finditer(part) for name in words(part[match.end():jvm.closing(part, match.end() - 1) - 1])}
