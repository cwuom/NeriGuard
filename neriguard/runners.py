"""Run the tests of chosen files with the tools of a project, and read what they report as JUnit XML."""

from dataclasses import dataclass, field
import glob
import locale
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

from .config import Runner, matches
from .interrupted import STOPPED, interruption


# A helper can be used by hundreds of test files; running all of them twice takes too long. What was left out is reported
HELPER_LIMIT = 60
# A test that asks for something this version of the code does not have only fits the other version, like a test that does not compile
MISSING = re.compile(
    r"\b(?:ImportError|ModuleNotFoundError|NameError|UnboundLocalError)\b|AttributeError: (?!'NoneType')|does not have the attribute|"
    r"TypeError: [\w.<>]+\(\) (?:got an unexpected keyword argument|got multiple values|takes|missing)|fixture '[^']*' not found|"
    r"\bis not a (?:function|constructor)\b|ReferenceError: \w+ is not defined|Cannot find module|does not provide an export named|No \"\w+\" export is defined")
PYTHON_FRAME = re.compile(r'^(\S[^:\n]*\.py):(\d+): ', re.MULTILINE)
SCRIPT_FRAME = re.compile(r'\bat (?:.*?\()?(?:file://)?((?!node:)[^()\s:]+\.[cm]?[jt]sx?):\d+')
# Compiled languages name the file they could not compile
COMPILE_ERROR = re.compile(r'^(?:vet: )?(?:\./)?((?:[\w.@+-]+/)*[\w.@+-]+_test\.go|(?:[\w.@+-]+/)*[\w.@+-]+\.go):\d+:\d+: ', re.MULTILINE)
# src/Cart.java:12: error: ..., [ERROR] /a/Cart.java:[12,34] ... and e: file:///a/Cart.kt:12:34 ...: javac says it in the language of the machine, Maven and Gradle only put a mark in front
JVM_ERROR = re.compile(r'^(?P<mark>\[ERROR\]\s+|e:\s+)?(?:file://)?(?P<file>/?(?:[A-Za-z]:)?[^:\n\[\]()"\']+\.(?:kt|java))(?::(?P<line>\d+)(?::\d+)?:?|:?\s?[\[(](?P<row>\d+),\s?\d+[\])]:?)(?:\s+(?P<said>[^\n]*))?$', re.MULTILINE)
SAYS_ERROR = re.compile(r'(?:error|错误|エラー|Fehler)\s*[:：]')
RUST_ERROR = re.compile(r'^error(?:\[E\d+\])?:[^\n]*\n\s*--> ([^\n:]+\.rs):\d+:\d+', re.MULTILINE)
# tests/test_cart.py:12: AssertionError, at shop.CartTest.total(CartTest.kt:12) and cart_test.go:12: got 3
PLACE = re.compile(r'(?<![\w$@+.-])([\w$@+.-]+\.(?:kt|java|py|go|swift|rs|[cm]?[jt]sx?))(?::|", line )(\d+)')


@dataclass(frozen=True)
class Result:
    """What one test did. A file is known when the report names it."""
    owner: str
    name: str
    status: str
    message: str = ""
    # Tells tests with the same class name in different modules apart
    place: str = ""
    file: str = ""
    # Position of the tool that ran it
    tool: int = 0
    # (name of a file, line) of the places that a failure names
    places: tuple = ()

    @property
    def id(self):
        return f"{self.owner}.{self.name}" if self.owner else self.name


@dataclass
class Run:
    """One start of a test tool."""
    command: list
    code: int = 0
    seconds: float = 0.0
    log: str = ""
    results: list = field(default_factory=list)
    # Files that do not compile against this version of the code; the tests next to them did not run either
    broken: set = field(default_factory=set)
    # (file, line, message) of what this version of the code does not have
    errors: list = field(default_factory=list)
    problem: str = ""
    # Why there is no full answer, when the reason lies outside of the code
    interrupted: str = ""


def execute(command, root, log, timeout, environment=None):
    """Run a command and return (exit code, output, seconds). The output goes to a file: a daemon that outlives the command would keep a pipe open."""
    started = time.monotonic()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as output:
        try:
            process = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                       env={**os.environ, **(environment or {})}, start_new_session=os.name != "nt")
        except OSError as error:
            return 127, f"{command[0]} could not be started: {error}", 0.0
        try:
            code = process.wait(timeout)
        except BaseException as error:
            stop(process)
            if not isinstance(error, subprocess.TimeoutExpired):
                raise
            code = STOPPED
            output.write(f"\nstopped after {timeout} seconds\n")
    return code, text_of(log.read_bytes()), time.monotonic() - started


def text_of(output):
    """Read what a command printed. On Windows some tools print in the encoding of the system, javac in Chinese for example."""
    lines = []
    for line in output.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n"):
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            lines.append(line.decode(locale.getpreferredencoding(False), "replace"))
    return "\n".join(lines)


def stop(process):
    """End a command together with everything it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        process.kill()
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def suites(paths, unreadable=None):
    """Yield the roots of these test reports; a test process that died can leave half a file, which goes to the list unreadable."""
    for path in paths:
        try:
            yield ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            if unreadable is not None:
                unreadable.append(path)


def read_results(paths, only_fits_the_other, place="", file_of=lambda case: "", unreadable=None):
    """Return the results in JUnit XML files. only_fits_the_other(text, case) tells a failure that says nothing about the behavior."""
    found = []
    for suite in suites(paths, unreadable):
        for case in suite.iter("testcase"):
            owner, name = case.get("classname") or "", case.get("name") or ""
            problem = next((one for one in (case.find("failure"), case.find("error")) if one is not None), None)
            status, message, places = "passed", "", ()
            if case.find("skipped") is not None:
                status = "skipped"
            elif problem is not None:
                text = f"{problem.get('type') or ''} {problem.get('message') or ''}\n{problem.text or ''}"
                status = "unusable" if only_fits_the_other(text, case) else "failed"
                message = (problem.get("message") or problem.get("type") or "").strip().split("\n")[0][:200]
                places = tuple((file, int(line)) for file, line in PLACE.findall(text))
            found.append(Result(owner, name, status, message, place, file_of(case), places=places))
    return found


class Tool:
    """Runs the tests of one part of a repository. Subclasses know a test tool."""

    def __init__(self, settings, root, logs, config, tracked):
        self.settings, self.root, self.logs, self.config, self.tracked = settings, root, logs, config, tracked
        self.count = 0

    @property
    def name(self):
        return self.settings.name or self.settings.kind

    def inside(self, path):
        """Return a path relative to the folder that this tool runs in, or None when it is elsewhere."""
        folder = self.settings.root.strip("/")
        if folder in ("", "."):
            return path
        return "" if path == folder else path[len(folder) + 1:] if path.startswith(folder + "/") else None

    def owns(self, path):
        """Whether this file holds tests that the tool can run."""
        inside = self.inside(path)
        return inside is not None and self.config.is_test(path) and (
            any(matches(inside, pattern) for pattern in self.settings.tests) if self.settings.tests else self.default(inside))

    def default(self, path):
        return True

    def next_log(self):
        self.count += 1
        return self.logs / f"{re.sub(r'[^A-Za-z0-9]+', '-', self.name)}-{self.count}.log"

    def choose(self, paths, without=()):
        """Return (what to run for these test files and for the tests that use them as helpers, what was left out for being too many)."""
        present = {path for path in paths if (self.root / path).is_file()}
        files = {path for path in present if self.owns(path)}
        helpers = present - files
        users = set()
        if helpers:
            stems = {re.escape(Path(path).stem) for path in helpers if Path(path).name != "conftest.py"}
            word = re.compile(rf"(?<![\w])(?:{'|'.join(sorted(stems))})(?![\w])") if stems else None
            folders = [path.rpartition("/")[0] for path in helpers if Path(path).name == "conftest.py"]
            for path in sorted(self.tracked):
                if path in files or path in without or not self.owns(path) or not (self.root / path).is_file():
                    continue
                if any(not folder or path.startswith(folder + "/") for folder in folders) or word and word.search((self.root / path).read_text(encoding="utf-8", errors="replace")):
                    users.add(path)
        users = sorted(users)
        return files | set(users[:HELPER_LIMIT]), users[HELPER_LIMIT:]

    def users(self, helpers):
        """Like choose(), but rather one test too many: whatever may use one of these helpers."""
        return self.choose(helpers)

    def placed(self, name):
        """Return the path that a compiler prints relative to the checkout where possible."""
        # Windows prints /D:/...; without the first slash it is a path
        place = Path(re.sub(r'^/(?=[A-Za-z]:)', "", name.replace("%20", " ")))
        place = place if place.is_absolute() else self.root / self.settings.root / place
        try:
            place = place.resolve().relative_to(self.root.resolve())
        except ValueError:
            pass
        return place.as_posix()

    def uncompiled(self, output):
        """Return (file, line, message) of whatever did not compile in Kotlin or Java."""
        found = [(match["mark"], self.placed(match["file"]), int(match["line"] or match["row"]), (match["said"] or "").strip()) for match in JVM_ERROR.finditer(output)]
        # A test of a compiler prints errors as well, about files that are not here
        return [(path, line, said) for mark, path, line, said in found if (mark or SAYS_ERROR.match(said)) and (self.root / path).is_file()]

    def run(self, chosen, test_files):
        raise NotImplementedError


class Pytest(Tool):
    def default(self, path):
        name = path.rsplit("/", 1)[-1]
        return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))

    def run(self, chosen, test_files):
        folder = self.root / self.settings.root
        files = sorted(self.inside(path) for path in chosen)
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "report.xml"
            command = [*(self.settings.command or (sys.executable, "-m", "pytest")), "--continue-on-collection-errors", "--tb=short", "-q", "-p", "no:cacheprovider",
                       "-o", "junit_family=xunit1", f"--junitxml={report}", *self.settings.arguments, *files]
            log = self.next_log()
            code, output, seconds = execute(command, folder, log, self.settings.timeout, own_bytecode(directory))

            def file_of(case):
                name = case.get("file") or ""
                if not name and case.get("name", "").endswith(".py") is False and not case.get("classname"):
                    # A file that could not be collected is named like a module
                    name = case.get("name", "").replace(".", "/") + ".py"
                return next((path for path in chosen if name and self.inside(path) == name), "")

            errors = []

            def other(text, case):
                frames = PYTHON_FRAME.findall(text)
                if MISSING.search(text) and frames:
                    place = (folder / frames[-1][0]).resolve()
                    name = place.relative_to(self.root.resolve()).as_posix() if place.is_relative_to(self.root.resolve()) else frames[-1][0]
                    errors.append((name, int(frames[-1][1]), text.split("\n")[0]))
                if not case.get("classname") and "collection failure" in text:
                    return True
                frames = [name for name, _ in frames]
                in_a_test = not frames or Path(frames[-1]).name in test_files or "unittest/mock.py" in frames[-1] or frames[-1].endswith("mock.py")
                return bool(MISSING.search(text)) and in_a_test

            results = read_results([report], other, file_of=file_of)
        run = Run(command, code, seconds, str(log), results, errors=errors)
        # 5 means that there was no test in these files, for example because all of them were deleted
        if code not in (0, 5) and not results:
            run.problem = "pytest failed before any test ran\n" + "\n".join(output.splitlines()[-30:])
        elif code not in (0, 1, 5):
            # 2 is an interruption: files that cannot be collected alone do not end like that
            run.problem = f"pytest ended with code {code}, so some tests may not have run"
        run.interrupted = interruption(code, "" if results else output) if run.problem else ""
        return run


def own_bytecode(directory):
    """Python goes by time and size to see whether a compiled file is up to date, and two versions of a file can have both in common."""
    return {"PYTHONPYCACHEPREFIX": str(Path(directory) / "bytecode")}


class Command(Tool):
    """Any tool that writes JUnit XML. {files} and {directories} become one argument each, {report} the path of the report."""

    def reports(self):
        """Return {report: (time, size)} for the reports that are there now."""
        found = {}
        for name in glob.glob(str(Path(glob.escape(str(self.root / self.settings.root))) / self.settings.report), recursive=True):
            if Path(name).is_file():
                known = Path(name).stat()
                found[Path(name)] = known.st_mtime_ns, known.st_size
        return found

    def run(self, chosen, test_files):
        folder = self.root / self.settings.root
        files = sorted(self.inside(path) for path in chosen)
        directories = sorted({"./" + path.rpartition("/")[0] if "/" in path else "." for path in files})
        # Reports that are there already may be somebody's; only what this run writes counts, and only that is cleared away
        old = self.reports()
        command = []
        for part in self.settings.command:
            if part in ("{files}", "{directories}"):
                command += files if part == "{files}" else directories
            else:
                command.append(part.replace("{report}", self.settings.report))
        log = self.next_log()
        with tempfile.TemporaryDirectory() as directory:
            code, output, seconds = execute([*command, *self.settings.arguments], folder, log, self.settings.timeout, own_bytecode(directory))

        def other(text, case):
            frames = SCRIPT_FRAME.findall(text)
            return bool(MISSING.search(text)) and (not frames or Path(frames[0]).name in test_files)

        def file_of(case):
            name = case.get("file") or ""
            return next((path for path in chosen if name and (name == self.inside(path) or name.endswith("/" + self.inside(path)))), "")

        written, unreadable = sorted(path for path, known in self.reports().items() if old.get(path) != known), []
        run = Run(command, code, seconds, str(log), read_results(written, other, file_of=file_of, unreadable=unreadable))
        prefix = "" if self.settings.root in (".", "") else self.settings.root.strip("/") + "/"
        output = re.sub(r'\x1b\[[\d;]*m', "", output)
        run.errors = self.uncompiled(output) if code else []
        run.broken = {prefix + name for name in COMPILE_ERROR.findall(output) + RUST_ERROR.findall(output)} | {path for path, _, _ in run.errors} if code else set()
        for path in written:
            if path not in old:
                path.unlink(missing_ok=True)
        ended = f"{command[0]} was stopped after {self.settings.timeout} seconds" if code == STOPPED else f"{command[0]} ended with code {code}"
        if not run.results and not run.broken:
            run.problem = f"{command[0]} wrote no result (exit code {code})\n" + "\n".join(output.splitlines()[-30:])
        elif unreadable:
            run.problem = f"{len(unreadable)} reports are not complete, for example {unreadable[0].name}"
        elif code == STOPPED or code and not run.broken and not any(one.status in ("failed", "unusable") for one in run.results):
            # A file whose tests could not even be loaded is missing from many reports; only the exit code tells
            run.problem = ended if code == STOPPED else f"{ended} although no test in its report failed"
        run.interrupted = interruption(code, "" if run.results else output) if run.problem else ""
        return run


def tools(config, root, logs, tracked, test_paths):
    """Return the tools that a project configured, or the ones that its files suggest."""
    from .gradle import Gradle
    kinds = {"gradle": Gradle, "pytest": Pytest, "command": Command}
    settings = config.runners
    if not settings:
        found = []
        if (root / "gradlew").is_file() and any(path.endswith((".kt", ".java")) for path in test_paths):
            found.append(Runner("gradle", "gradle"))
        if any(path.endswith(".py") for path in test_paths):
            found.append(Runner("pytest", "pytest"))
        settings = tuple(found)
    return [kinds[one.kind](one, root, logs, config, tracked) for one in settings]


def arguments_of(line, windows=os.name == "nt"):
    """Split a command as a shell does. On Windows a backslash belongs to a path and escapes nothing."""
    reader = shlex.shlex(line, posix=True, punctuation_chars=False)
    reader.whitespace_split, reader.commenters = True, ""
    if windows:
        reader.escape = ""
    return list(reader)


def prepare(config, root, logs):
    """Run the setup commands of a project, for example to install the dependencies of the commit that is checked out now. Return (problem, what interrupted them), both may be ""."""
    for number, line in enumerate(config.setup, 1):
        code, output, _ = execute(arguments_of(line), root, logs / f"setup-{number}.log", 1800)
        if code:
            return f"`{line}` failed with code {code}: " + " ".join(output.splitlines()[-3:])[:300], interruption(code, output)
    return "", ""
