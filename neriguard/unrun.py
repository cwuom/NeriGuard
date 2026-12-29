"""Find tests that nobody runs although they stand in a test file, and test programs that end well whatever their tests say."""

import re

from . import jvm
from .findings import Finding
from .outline import mask_script
from .source import match_braces


JVM = (".kt", ".java")
ANNOTATED = re.compile(r'@\w+')
HIDDEN = re.compile(r'\b(?:private|protected|override|abstract|static|companion)\b')
NO_INPUT = re.compile(r'\s*\(\s*\)')
CLASS = re.compile(r'^[ \t]*(?:(?:public|internal|final|open)\s+)*class\s+(\w+)', re.MULTILINE)
GO_EXAMPLE = re.compile(r'^func\s+(Example\w*)\s*\(\s*\)\s*\{', re.MULTILINE)
GO_OUTPUT = re.compile(r'//\s*(?:unordered\s+)?output:', re.IGNORECASE)
GO_MAIN = re.compile(r'^func\s+TestMain\s*\([^)]*\)\s*\{', re.MULTILINE)
MAVEN = re.compile(r'Test.*|.*Tests?|.*TestCase|IT.*|.*IT|.*ITCase')


def unrun(repository, config, old_cases, new_cases):
    """Return the findings about new tests that never run."""
    found, before = [], {case.name for case in old_cases}
    for old, new in repository.changes:
        if not new or not config.is_test(new):
            continue
        text, known = repository.after(new) or "", repository.before(old) or ""
        ours = [case for case in new_cases if case.path == new]
        if new.endswith(JVM) and ours:
            found += unmarked(repository, new, text, known, before)
            if not old or old.rsplit("/", 1)[-1] != new.rsplit("/", 1)[-1]:
                found += unknown_to_maven(repository, new, text, ours)
        elif new.endswith("_test.go"):
            found += go_tests(new, text, known)
    return found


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
        if always and not re.search(r'\bos\s*\.\s*Exit\s*\(\s*(?!0\s*\))', body) and body not in mask_script(known, script=False):
            found.append(Finding("test-off", path, masked.count("\n", 0, match.start()) + 1, "TestMain ends with success whatever the tests say"))
    return found
