"""Run Kotlin and Java unit tests with Gradle, module by module."""

import os
from pathlib import Path
import re

from .jvm import TEST, readable
from .interrupted import STOPPED, interruption
from .runners import HELPER_LIMIT, Run, Tool, execute, read_results, suites
from .source import IDENTIFIER, SCOPE, find_body, match_braces


COMPILE_ERROR = re.compile(r'^e: (?:file://)?(/?[^:\n]+(?::[\\/][^:\n]+)?\.(?:kt|java)):(\d+)(.*)', re.MULTILINE)
JAVA_ERROR = re.compile(r'^(/[^:\n]+\.java|[A-Za-z]:\\[^:\n]+\.java):(\d+): error:(.*)', re.MULTILINE)
# A test that looks a class or method up by name only learns at run time that the other version has none
MISSING = re.compile(r'NoSuchMethodE(?:rror|xception)|NoSuchFieldE(?:rror|xception)|NoClassDefFoundError|ClassNotFoundException')
FRAME = re.compile(r'\n[ \t]*at (?:\S+/)?(?!java\.|javax\.|jdk\.|sun\.|kotlin\.|kotlinx\.|org\.junit|org\.gradle|org\.robolectric|junit\.)[^(\n]+\(([\w$-]+\.(?:kt|java)):\d+\)')
PACKAGE = re.compile(r'^[ \t]*package\s+([\w.`]+)', re.MULTILINE)
TOP_LEVEL = re.compile(
    r'^(?:(?:public|internal|private|open|final|abstract|sealed|data|enum|value|inline|suspend|operator|infix|const|'
    r'annotation|fun)\s+)*(?:class|interface|object|typealias|fun|val|var)\s+(?:<[^>]*>\s*)?(?:[\w<>?, *]+\.)?(\w+)', re.MULTILINE)
UNIT_TEST = re.compile(r'(?:^|/)src/(?:test|jvmTest)/.*\.(?:kt|java)$')


def test_scopes(path, text):
    """Return [(full class name, first line, last line)] of the classes in a source file that declare test methods."""
    if not TEST.search(text):
        return []
    masked = readable(path, text)
    pairs = match_braces(masked)
    package = PACKAGE.search(masked)
    prefix = package[1].replace("`", "") + "." if package else ""
    tests = [match.start() for match in TEST.finditer(masked)]
    found, covered = [], -1
    for match in SCOPE.finditer(masked):
        name = IDENTIFIER.match(masked, match.end())
        if match.start() < covered or not name or "abstract" in masked[masked.rfind("\n", 0, match.start()) + 1:match.start()]:
            continue
        kind, body = find_body(masked, name.end(), expression=False)
        if kind != "block" or body not in pairs:
            continue
        covered = pairs[body]
        if any(body < position < covered for position in tests):
            found.append((prefix + name[1], masked.count("\n", 0, match.start()) + 1, masked.count("\n", 0, covered) + 1))
    return found


def declared(path, text, shortest=5):
    return {name for name in TOP_LEVEL.findall(readable(path, text)) if len(name) >= shortest} | {Path(path).stem}


def looked_up_by_the_test(text, test_files):
    """Whether a test failed because it asks for a class or member by name that this version does not have.

    The same error from shipped code is a crash that users would meet too.
    """
    if not MISSING.search(text.split("\n\tat ", 1)[0]):
        return False
    first = FRAME.search(text)
    return first is None or first[1] in test_files


class Gradle(Tool):
    def __init__(self, *arguments):
        super().__init__(*arguments)
        # Every folder with a build script and sources is a project; its Gradle path follows from its place
        self.modules = {}
        for path in sorted(self.tracked):
            folder, _, name = path.rpartition("/")
            inside = self.inside(folder)
            if name in ("build.gradle.kts", "build.gradle") and inside is not None:
                own = self.settings.project_root.strip("/")
                short = "" if inside == own else inside[len(own) + 1:] if own and inside.startswith(own + "/") else inside
                self.modules[":" + short.replace("/", ":") if short else ""] = folder

    def default(self, path):
        return UNIT_TEST.search(path) is not None

    def module_of(self, path):
        found = [(len(folder), module) for module, folder in self.modules.items() if path.startswith(folder + "/src/" if folder else "src/")]
        return max(found)[1] if found else None

    def reports(self, module):
        return sorted((self.root / self.modules[module] / (self.settings.results or f"build/test-results/{self.settings.task}")).glob("TEST-*.xml"))

    def users_in(self, module, changed, every=False):
        """Return the test files of a module that use these changed helpers, test fixtures or resources, also through each other.

        Names of less than five letters stand in many files without meaning the helper, and a file with tests is mostly no helper; every counts them too.
        """
        def script_uses(other):
            script = next((self.root / self.modules[module] / name for name in ("build.gradle.kts", "build.gradle")
                           if (self.root / self.modules[module] / name).is_file()), None)
            return script is not None and re.search(rf'testFixtures\(\s*project\(["\']{re.escape(other)}["\']\)', script.read_text(encoding="utf-8")) is not None

        def folder(name, place):
            return "/".join(filter(None, (self.modules[name], place))) + "/"

        visible = tuple([folder(module, "src/test"), *(folder(other, "src/testFixtures") for other in self.modules if other == module or script_uses(other))])
        ours = {path for path in changed if path.startswith(visible) and (self.root / path).is_file()}
        if not ours:
            return {}
        sources = {}
        for place in visible:
            for path in (self.root / place).rglob("*"):
                if path.suffix in (".kt", ".java"):
                    sources[path.relative_to(self.root).as_posix()] = path.read_text(encoding="utf-8", errors="replace")
        helpers = {path for path in ours if path in sources and (every or not TEST.search(sources[path]))}
        chosen, seen = set(), set(helpers)
        words = {path: set(re.findall(r'\w+', text)) for path, text in sources.items()}
        waiting = [(name, None) for path in helpers for name in declared(path, sources[path], 1 if every else 5)]
        waiting += [(None, Path(path).name) for path in ours - set(sources)]
        while waiting:
            name, file = waiting.pop()
            for path, text in sources.items():
                if path in seen or not (name in words[path] if name else file in text):
                    continue
                seen.add(path)
                if TEST.search(text):
                    chosen.add(path)
                else:
                    waiting += [(other, None) for other in declared(path, text)]
        return {path: sources[path] for path in chosen}

    def users(self, helpers):
        found = {module: sorted({name for path, text in self.users_in(module, helpers, every=True).items() for name, _, _ in test_scopes(path, text)}) for module in self.modules}
        return {module: classes for module, classes in found.items() if classes}, []

    def choose(self, paths, without=()):
        """Return ({module: test classes}, classes left out)."""
        selected = {}
        for path in sorted(paths):
            module, source = self.module_of(path), self.root / path
            if module is not None and self.owns(path) and source.is_file():
                selected.setdefault(module, set()).update(name for name, _, _ in test_scopes(path, source.read_text(encoding="utf-8", errors="replace")))
        users = sorted((module, name) for module in self.modules for path, text in self.users_in(module, paths).items()
                       if path not in without for name, _, _ in test_scopes(path, text) if name not in selected.get(module, ()))
        for module, name in users[:HELPER_LIMIT]:
            selected.setdefault(module, set()).add(name)
        return {module: sorted(classes) for module, classes in selected.items() if classes}, [name for _, name in users[HELPER_LIMIT:]]

    def uncompiled(self, output):
        """Return (file, line, message) of whatever did not compile; the file is relative to the checkout where possible."""
        broken = []
        for name, line, message in COMPILE_ERROR.findall(output) + JAVA_ERROR.findall(output):
            # Windows prints /D:/...; without the first slash it is a path
            absolute = Path(re.sub(r'^/(?=[A-Za-z]:)', "", name.replace("%20", " ")))
            try:
                place = absolute.resolve().relative_to(self.root.resolve())
            except ValueError:
                place = absolute
            broken.append((place.as_posix(), int(line), message.strip()))
        return broken

    def start(self, command, folder, log):
        """Separate so that tests can stand in for Gradle."""
        return execute(command, folder, log, self.settings.timeout)

    def run(self, chosen, test_files):
        folder = self.root / self.settings.root
        command = [str(folder / ("gradlew.bat" if os.name == "nt" else "gradlew")), "--continue", *self.settings.arguments]
        for module, classes in sorted(chosen.items()):
            command.append(f"{module}:{self.settings.task}")
            for name in classes:
                command += ["--tests", name]
            # Without its reports Gradle does not take the task for up to date, and no old result can be mistaken for a new one
            for report in self.reports(module):
                report.unlink(missing_ok=True)
        log = self.next_log()
        code, output, seconds = self.start(command, folder, log)
        errors = self.uncompiled(output) if code else []
        run = Run(command, code, seconds, str(log), broken={path for path, _, _ in errors}, errors=errors)
        for module in chosen:
            run.results += read_results(self.reports(module), lambda text, case: case.get("name") == "initializationError" or looked_up_by_the_test(text, test_files),
                                        place=module)
        if not run.broken:
            missing = self.silent(chosen)
            if code and not run.results:
                run.problem = "Gradle failed before any test ran\n" + "\n".join(output.splitlines()[-30:])
            elif missing:
                run.problem = f"{len(missing)} test classes gave no result, for example {missing[0]}"
            elif code == STOPPED:
                run.problem = f"Gradle was stopped after {self.settings.timeout} seconds"
        run.interrupted = interruption(code, output) if code and run.problem else ""
        return run

    def silent(self, chosen):
        """Return the chosen classes that left no report, for example because the test process died."""
        missing = []
        for module, classes in chosen.items():
            # Gradle shortens long file names, so go by the name inside the report
            reported = set()
            for suite in suites(self.reports(module)):
                reported |= {(name or "").split("$")[0] for name in (suite.get("name"), *(case.get("classname") for case in suite.iter("testcase")))}
            missing += [name for name in classes if name not in reported]
        return missing
