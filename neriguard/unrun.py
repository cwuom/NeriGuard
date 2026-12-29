"""Find tests that nobody runs although they stand in a test file, and test programs that end well whatever their tests say."""

from collections import defaultdict
import posixpath
import re
import tomllib

from . import jvm, rust
from .discovery import passed_over
from .elsewhere import Elsewhere
from .findings import Finding
from .outline import mask_script
from .rust_tests import attributes_of, checks, switched_off
from .source import match_braces
from .testsuite import cases
from .workflows import CARGO_OPTIONS, CARGO_TESTS, reach


JVM = (".kt", ".java")
ANNOTATED = re.compile(r'@\w+')
HIDDEN = re.compile(r'\b(?:private|protected|override|abstract|static|companion)\b')
NO_INPUT = re.compile(r'\s*\(\s*\)')
CLASS = re.compile(r'^[ \t]*(?:(?:public|internal|final|open)\s+)*class\s+(\w+)', re.MULTILINE)
GO_EXAMPLE = re.compile(r'^func\s+(Example\w*)\s*\(\s*\)\s*\{', re.MULTILINE)
GO_OUTPUT = re.compile(r'//\s*(?:unordered\s+)?output:', re.IGNORECASE)
GO_MAIN = re.compile(r'^func\s+TestMain\s*\([^)]*\)\s*\{', re.MULTILINE)
# Cargo finds these by itself
CARGO_FINDS = re.compile(r'(?:^|/)tests/(?:[^/]+|[^/]+/main)\.rs$|(?:^|/)(?:main|lib)\.rs$')
MAVEN = re.compile(r'Test.*|.*Tests?|.*TestCase|IT.*|.*IT|.*ITCase')


def unrun(repository, config, old_cases, new_cases):
    """Return the findings about new tests that never run."""
    found, before = [], {case.name for case in old_cases}
    for old, new in repository.changes:
        if not new or not config.is_test(new):
            continue
        text, known = repository.after(new) or "", repository.before(old) or ""
        ours = [case for case in new_cases if case.path == new]
        if new.endswith(JVM) and (ours or BRINGS_TEST.search(text)):
            found += unmarked(repository, new, text, known, before)
            if ours and not old or ours and old.rsplit("/", 1)[-1] != new.rsplit("/", 1)[-1]:
                found += unknown_to_maven(repository, new, text, ours)
        elif new.endswith("_test.go"):
            found += go_tests(new, text, known)
        elif new.endswith(".rs"):
            found += unmarked_rust(repository, new, text, known, before)
            if not old and ours and rust.file_of(new) == new:
                found += undeclared(repository, new, len(ours))
    return found + passed_over(repository, config, new_cases) + left_out_modules(repository, config) + left_out_targets(repository, config)


BRINGS_TEST = re.compile(r'^import\s+(?:org\.junit\.(?:jupiter\.api\.)?|kotlin\.test\.)Test\b', re.MULTILINE)


def unmarked(repository, path, text, known, before):
    """Methods between the tests of a class that look like tests, without the annotation that makes them one."""
    masked = jvm.readable(path, text)
    pairs = match_braces(masked)
    bodies = sorted(jvm.functions(masked, pairs))
    ends = sorted(end for _, _, _, end in bodies)
    around = jvm.classes(masked, pairs)

    def owner(start):
        return max(((first, last) for first, last, _ in around if first < start < last), default=None)

    headers = {start: jvm.header_of(masked, ends, start) for start, *_ in bodies}
    homes = {owner(start) for start, *_ in bodies if jvm.TEST.search(headers[start])}
    if not homes and BRINGS_TEST.search(text):
        # It brings @Test along and puts it nowhere
        homes = {owner(start) for start, *_ in bodies}
    found = []
    for start, name, body, end in bodies:
        if ANNOTATED.search(headers[start]) or HIDDEN.search(headers[start]) or name in before or owner(start) not in homes or owner(start) is None:
            continue
        shown = name.strip("`")
        if not re.compile(r'[^\n(]*\(\s*\)').match(masked, start) or not jvm.CHECK.search(masked, body, end) or re.search(rf'\b{re.escape(shown)}\b', known):
            continue
        # Whoever calls it runs it, here or in a class that extends this one
        if len(re.findall(rf'(?<!\w){re.escape(shown)}(?!\w)', text)) > 1 or len(repository.lines_with(shown)) > 1:
            continue
        found.append(Finding("test-off", path, jvm.line_of([0] + [match.end() for match in re.finditer(r'\n', masked)], start), f"{shown} looks like a test but has no @Test, so it never runs"))
    return found


def unmarked_rust(repository, path, text, known, before):
    """New functions of a test module that take nothing, check something and are called by nobody."""
    masked, found, said = rust.mask(text), [], attributes_of(rust.mask(text), text)
    if "#[" not in text:
        return []
    inside = [(first, last) for names, first, last in rust.items(masked) if len(names) == 1]
    for match, opening, body, end in rust.bodies(masked):
        name = match["name"]
        if body is None or said.get(match.start()) or masked[opening:rust.closing(masked, opening)].strip("() \n") or not any(first <= match.start() and masked[first:match.start()].isspace() or first == match.start() for first, _ in inside):
            continue
        if name in before or re.search(rf'\b{name}\b', known) or not any(kind != "weak" for _, kind in checks(masked, body, end)):
            continue
        if len(re.findall(rf'\b{name}\b', text)) > 1 or len(repository.lines_with(name)) > 1 or name == "main":
            continue
        found.append(Finding("test-off", path, masked.count("\n", 0, match.start()) + 1, f"{name} looks like a test but has no #[test], so it never runs"))
    return found


def declared_by_somebody(repository, path):
    """Whether any file names this one as its module, or by its name."""
    files, word = rust.parents(path)
    if any(word in rust.modules(repository.whole(repository.head, one) or "") for one in files if one != path and one in repository.names(repository.head)):
        return True
    return any(re.search(rf'\b{word}(?:/mod)?\.rs"', line) or re.search(rf'\bmod\s+(?:r#)?{word}\s*;', line) and path in rust.places_of_module(rust.file_of(other), word)
               for other, line in repository.lines_with(word))


def not_looked_for(repository, commit, manifest):
    """Return the files in tests/ that cargo leaves out, because the package turned the search off and names others."""
    text, folder = repository.whole(commit, manifest) if manifest in repository.names(commit) else None, posixpath.dirname(manifest)
    try:
        data = tomllib.loads(text or "")
        package, targets = data.get("package", {}), data.get("test", [])
        if not isinstance(package, dict) or package.get("autotests") is not False:
            return set()
        named = {posixpath.normpath(posixpath.join(folder, one)) for target in targets for one in ([target["path"]] if "path" in target else [f"tests/{target.get('name')}.rs", f"tests/{target.get('name')}/main.rs"])}
    except (tomllib.TOMLDecodeError, AttributeError, TypeError):
        return set()
    return {path for path in repository.names(commit) if path.startswith(posixpath.join(folder, "tests/")) and re.fullmatch(r'tests/(?:[^/]+|[^/]+/main)\.rs', path[len(folder) + bool(folder):])} - named


def left_out_targets(repository, config):
    found = []
    for old, new in repository.files:
        if new and new.rsplit("/", 1)[-1] == "Cargo.toml":
            for path in sorted(not_looked_for(repository, repository.head, new) - (not_looked_for(repository, repository.base, old) if old else set())):
                if count := tests_in(repository, config, path):
                    found.append(Finding("test-off", new, 0, f"{path.rsplit('/', 1)[-1]} never runs {its(count)}: autotests is off, and no [[test]] names the file"))
    return found


RUNS_IGNORED = re.compile(r'\s--(?:include-)?ignored\b|\s--run-ignored[= ](?:all|only|ignored-only)\b')
CARGO_VALUES = re.compile(r'\s(?:--(?:target|target-dir|features|profile|jobs|color|config|message-format|test-threads|retries)|-[FjZ])[= ]\s*[^\s-]\S*')
CARGO_NAMES = re.compile(r'\s(--(?:package|test|bin|skip|exclude|manifest-path)|-p)[= ]\s*(\S+)')


def run_as_ignored(repository, case):
    """Return the command that runs an ignored Rust test for every pull request, or ""."""
    path = rust.file_of(case.path)
    manifests = [name for name in repository.tree(repository.head) if name.rsplit("/", 1)[-1] == "Cargo.toml"]
    ours = max((name for name in manifests if path.startswith(name[:-10])), key=len, default="")
    package = re.search(r'^\[package\][^\[]*?^name\s*=\s*"([^"]+)"', repository.whole(repository.head, ours) or "", re.MULTILINE)
    inside = re.fullmatch(r'(src|tests)/(.+?)(?:/main|/mod)?\.rs', path[len(ours) - 10:])
    if not package or not inside:
        return ""
    target = {"--test": inside[2].split("/")[0]} if inside[1] == "tests" else {}
    own = target or ({"--lib"} if inside[2] != "main" and not inside[2].startswith("bin/") and f"{ours[:-10]}src/lib.rs" in repository.names(repository.head) else {"--bin", "--bins"})
    whole = "::".join((*inside[2].split("/")[bool(target):], *filter(None, case.scope.split(".")), case.name))
    for command, started, _ in Elsewhere(repository, anywhere=True).commands:
        match = CARGO_TESTS.search(CARGO_OPTIONS.sub("cargo", command)) if any(reach(one, [path], ())["files"] for one in started) else None
        said = CARGO_VALUES.sub(" ", re.sub(r'\$\{\{.*?\}\}', "x", match["rest"])).replace('"', "").replace("'", "") if match else ""
        if not RUNS_IGNORED.search(said) or "--no-run" in said:
            continue
        named = defaultdict(set)
        for option, value in CARGO_NAMES.findall(said):
            named["--package" if option == "-p" else option].add(value)
        flags = {word for word in RUNS_IGNORED.sub(" ", CARGO_NAMES.sub(" ", said)).split()}
        wanted = {word for word in flags if not word.startswith("-")}
        kinds = flags & {"--lib", "--bins", "--tests", "--doc", "--examples", "--benches"} | named.keys() & {"--test", "--bin"}
        if (package[1] in named["--package"] or not named["--package"] and (len(manifests) == 1 or flags & {"--workspace", "--all"} and package[1] not in named["--exclude"])) \
                and (not kinds or "--tests" in kinds or (target["--test"] in named["--test"] if target else kinds & own)) \
                and (not wanted or any(one == whole if "--exact" in flags else one in whole for one in wanted)) and not any(one in whole for one in named["--skip"]):
            return match[0].strip()
    return ""


def its(count):
    return f"with its {count} tests" if count > 1 else "with its test"


def undeclared(repository, path, count):
    if CARGO_FINDS.search(path) and not re.search(r'(?:^|/)src/', path) or path.endswith(("/main.rs", "/lib.rs")) or declared_by_somebody(repository, path):
        return []
    return [Finding("test-off", path, 0, f"never compiled {its(count)}, because no other file has this one as its module")]


def left_out_modules(repository, config):
    """Modules with tests that a file still had before, and that are not compiled any more, or only under another condition."""
    found = []
    for old, new in repository.files:
        if not old or not new or not old.endswith(".rs") or not new.endswith(".rs"):
            continue
        was, now = ({name: switched_off(said) for name, said in rust.modules(repository.whole(commit, path) or "").items()} for commit, path in ((repository.base, old), (repository.head, new)))
        for name in was:
            if was[name] or name in now and not now[name]:
                continue
            for path in rust.places_of_module(new, name):
                count = tests_in(repository, config, path)
                if count and (name in now or not declared_by_somebody(repository, path)):
                    found.append(Finding("test-off", new, 0, f"{path.rsplit('/', 2)[-2] + '/' if path.count('/') else ''}{path.rsplit('/', 1)[-1]} {its(count)} " + (now.get(name) or "is not compiled any more, because no file has it as its module")))
    return found


def tests_in(repository, config, path):
    """Return how many tests a file of the new commit has."""
    name = path if config.is_test(path) else rust.tests_of(path)
    text = repository.after(name)
    return len(cases(name, text, config.switched_off)) if text else 0


def unknown_to_maven(repository, path, text, ours):
    """Maven only starts classes whose name follows its pattern, and says nothing about the others."""
    folder = path
    while folder:
        folder = folder.rpartition("/")[0]
        here = {name: repository.after(f"{folder}/{name}" if folder else name) for name in ("pom.xml", "build.gradle", "build.gradle.kts")}
        if here["pom.xml"] is None and not (here["build.gradle"] or here["build.gradle.kts"]):
            continue
        name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if here["pom.xml"] and not re.search(r'<includes?>|<testSourceDirectory>', here["pom.xml"]) and not MAVEN.fullmatch(name) and name in CLASS.findall(jvm.readable(path, text)):
            return [Finding("test-off", path, ours[0].line, f"Maven does not start a class called {name}, so its {len(ours)} tests never run")]
        break
    return []


def go_tests(path, text, known):
    masked, found = mask_script(text, script=False), []
    for match in GO_EXAMPLE.finditer(masked):
        end = jvm.closing(masked, match.end() - 1)
        if not GO_OUTPUT.search(text, match.end(), end) and match[1] not in known:
            found.append(Finding("test-empty", path, masked.count("\n", 0, match.start()) + 1, f"{match[1]} names no output, so Go compiles it and never runs it", False))
    for match in GO_MAIN.finditer(masked):
        body = masked[match.end():jvm.closing(masked, match.end() - 1)]
        always = re.search(r'\bos\s*\.\s*Exit\s*\(\s*0\s*\)', body)
        if always and not re.search(r'\bos\s*\.\s*Exit\s*\(\s*+(?!0\s*\))', body) and body not in mask_script(known, script=False):
            found.append(Finding("test-off", path, masked.count("\n", 0, match.start()) + 1, "TestMain ends with success whatever the tests say"))
    return found
