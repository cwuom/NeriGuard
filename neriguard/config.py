"""Settings of a project: neriguard.toml, read from the base commit so that a change cannot edit its own judge."""

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import lru_cache
import hashlib
import re
import tomllib

from .rust import file_of

NAME = "neriguard.toml"
# "decide" fails the check, "look" is only listed, "off" is not reported
LEVELS = ("decide", "look", "off")
TESTS = re.compile(
    r'(?:^|/)src/\w*[tT]est\w*/|(?:^|/)(?:tests?|__tests__|specs?|e2e|\w+Tests)/|(?:^|/)(?:test_\w+|\w+_test|conftest)\.py$|'
    r'_test\.go$|(?:^|/|_)tests?\.rs$|\.(?:test|spec|cy|e2e)\.[cm]?[jt]sx?$|(?:^|/)\w+(?:Tests?|IT|Spec)\.(?:kt|java|swift)$|\.(?:snap|ambr)$')
CODE = re.compile(r'\.(?:kt|java|swift|py|go|rs|c|cc|cpp|cxx|m|mm|h|hpp|cs|rb|php|scala|dart|[cm]?[jt]sx?|vue|svelte)$')
# Folders of tools and texts only count at the top: com/example/tools below src/main is shipped code
NOT_SHIPPED = re.compile(r'^(?:docs?|examples?|scripts?|tools?|benchmarks?|\.github)/|(?:^|/)(?:node_modules|vendor|third_party|build-logic|buildSrc|testdata|fixtures|__mocks__)/|'
                         r'^(?:(?!src/)[^/]+/)*(?:benches|examples|fuzz)/.*\.rs$|(?:^|/)build\.rs$|(?:^|/)(?:setup|noxfile|conftest)\.py$|\.config\.[cm]?[jt]s$|\.gradle(?:\.kts)?$|\.d\.ts$')
FIX = r'^\s*(?:\[[^]]*\]\s*)?(?:hot|bug)?fix(?:e[sd])?\b(?!\((?:lint|ci|docs?|build|i18n|tests?|style|deps)\))'
REFACTOR = r'^\s*(?:\[[^]]*\]\s*)?refactor(?:ing|ed)?\b'


class ConfigError(ValueError):
    pass


@lru_cache(maxsize=1000)
def expression_of(pattern):
    return re.compile(re.escape(pattern).replace(r'\*\*/', "(?:.*/)?").replace(r'\*\*', ".*").replace(r'\*', "[^/]*"))


def matches(path, pattern):
    """"*" stays in one directory, "**/" covers any number of them."""
    return expression_of(pattern).fullmatch(path) is not None


@dataclass(frozen=True)
class Limit:
    """Numbers in a file that a change may only move in one direction."""
    file: str
    looser: str
    keys: tuple = ("*",)
    pattern: str = ""
    unlisted: str = "zero"


@dataclass(frozen=True)
class Listing:
    """A list in a file that a change may only shorten, or only lengthen."""
    file: str
    looser: str
    key: str = ""


@dataclass(frozen=True)
class Runner:
    """How to run tests: one entry per way to test a part of the repository."""
    kind: str
    name: str = ""
    root: str = "."
    tests: tuple = ()
    command: tuple = ()
    report: str = ""
    task: str = "test"
    results: str = ""
    project_root: str = ""
    arguments: tuple = ()
    timeout: int = 3600

    def takes(self, path):
        """Whether a file is in the folder of this runner and has a name that it asks for."""
        folder = self.root.strip("/.")
        inside = path.removeprefix(folder + "/") if folder else path
        return (not folder or inside != path) and (not self.tests or any(matches(inside, pattern) for pattern in self.tests))


@dataclass(frozen=True)
class Config:
    source: str = "defaults"
    digest: str = ""
    tests: tuple = ()
    product: tuple = ()
    ignore: tuple = ()
    switched_off: tuple = ()
    dangerous: tuple = ()
    gates: tuple = ()
    build_code: tuple = ()
    checks: tuple = ()
    # Where the types stand whose values are written to files, and the files that describe older versions
    saved: tuple = ()
    frozen: tuple = ()
    filled: tuple = ()
    reflected: tuple = ()
    levels: dict = field(default_factory=dict)
    limits: tuple = ()
    lists: tuple = ()
    runners: tuple = ()
    setup: tuple = ()
    # Seconds that taking a fix out part by part may last
    parts: int = 600
    # Seconds that running the new tests with wrong answers of the code may last
    wrong_answers: int = 600
    fix: re.Pattern = re.compile(FIX, re.IGNORECASE)
    refactor: re.Pattern = re.compile(REFACTOR, re.IGNORECASE)
    # {(question, path): answer}: the rules ask the same about a file for every line that mentions a name
    answers: dict = field(default_factory=dict, init=False, compare=False, repr=False)

    def once(self, question, path):
        key = question.__name__, path
        if key not in self.answers:
            self.answers[key] = question(path)
        return self.answers[key]

    def ignored(self, path):
        return any(matches(file_of(path), pattern) for pattern in self.ignore)

    def mixed(self, path):
        """Whether a file may hold its tests beside its code, see rust.py."""
        return path.endswith(".rs") and not self.is_test(path)

    def is_test(self, path):
        return self.once(self.tests_something, path)

    def tests_something(self, path):
        if self.ignored(path):
            return False
        return file_of(path) != path or (any(matches(path, one) for one in self.tests) if self.tests else TESTS.search(path) is not None)

    def collected(self, path):
        """Whether a runner of the project names this file, so that its own name says nothing about it."""
        return any(runner.tests and runner.takes(path) for runner in self.runners)

    def is_product(self, path):
        """Whether a file is part of what the project ships, as opposed to tests, tools and build code."""
        return self.once(self.ships, path)

    def ships(self, path):
        if self.is_test(path) or self.ignored(path) or any(matches(path, one) for one in self.build_code):
            return False
        return any(matches(path, one) for one in self.product) if self.product else bool(CODE.search(path)) and not NOT_SHIPPED.search(path)

    def is_saved(self, path):
        return any(matches(file_of(path), one) for one in self.saved)

    def is_reflected(self, path):
        """Whether the classes of this file are read field by field without a declared serializer, as Gson does."""
        return any(matches(file_of(path), one) for one in self.reflected)

    def is_filled(self, path):
        """Whether the program puts default values in for what is missing before it reads the types of this file."""
        return any(matches(file_of(path), one) for one in self.filled)

    def level(self, rule, decide):
        """Return the level of a finding; a project may lower or raise a rule but not mix both within one rule."""
        return self.levels.get(rule, "decide" if decide else "look")

    def intent(self, title):
        return "fix" if self.fix.search(title) else "refactor" if self.refactor.search(title) else "other"


def table(data, where, allowed):
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ConfigError(f"{where} has unknown keys: {', '.join(unknown)}")
    return data


def texts(data, key, where):
    values = data.get(key, [])
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise ConfigError(f"{where}.{key} must be a list of strings")
    return tuple(values)


def pattern(text, where, flags=0):
    try:
        return re.compile(text, flags)
    except (re.error, TypeError) as error:
        raise ConfigError(f"{where} is not a regular expression: {error}") from None


def one_of(value, allowed, where):
    if value not in allowed:
        raise ConfigError(f"{where} must be one of {', '.join(allowed)}")
    return value


def parse(text, source=NAME, rules=()):
    """Return the settings in the text of a neriguard.toml. Unknown keys are errors: a typo must not switch anything off quietly."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{source}: {error}") from None
    table(data, source, ("paths", "tests", "rules", "suppressed", "gates", "title", "checks", "saved", "ratchet", "verify"))
    paths = table(data.get("paths", {}), "paths", ("tests", "product", "ignore", "build_code"))
    tests = table(data.get("tests", {}), "tests", ("switched_off",))
    suppressed = table(data.get("suppressed", {}), "suppressed", ("dangerous",))
    gates = table(data.get("gates", {}), "gates", ("paths",))
    title = table(data.get("title", {}), "title", ("fix", "refactor"))
    checks = table(data.get("checks", {}), "checks", ("names",))
    saved = table(data.get("saved", {}), "saved", ("types", "frozen", "filled", "reflected"))
    ratchet = table(data.get("ratchet", {}), "ratchet", ("limits", "lists"))
    verify = table(data.get("verify", {}), "verify", ("runner", "setup", "parts", "wrong_answers"))
    for name in ("parts", "wrong_answers"):
        if not isinstance(verify.get(name, 0), int) or isinstance(verify.get(name, 0), bool) or verify.get(name, 0) < 0:
            raise ConfigError(f"verify.{name} must be a number of seconds")
    levels = data.get("rules", {})
    if rules:
        table(levels, "rules", rules)
    for rule, level in levels.items():
        one_of(level, LEVELS, f"rules.{rule}")
    for name in texts(checks, "names", "checks"):
        # They become part of one large expression, where (?i) is only allowed as (?i:...)
        pattern(f"(?:{name})|", "checks.names")
    limits, lists, runners = [], [], []
    for number, entry in enumerate(ratchet.get("limits", [])):
        where = f"ratchet.limits[{number}]"
        table(entry, where, ("file", "looser", "keys", "pattern", "unlisted"))
        if "file" not in entry:
            raise ConfigError(f"{where} needs a file")
        if "pattern" in entry and pattern(entry["pattern"], f"{where}.pattern").groups not in (1, 2):
            raise ConfigError(f"{where}.pattern needs one group for the number, or two for a name and a number")
        limits.append(Limit(entry["file"], one_of(entry.get("looser"), ("higher", "lower"), f"{where}.looser"),
                            texts(entry, "keys", where) or ("*",), entry.get("pattern", ""),
                            one_of(entry.get("unlisted", "zero"), ("zero", "unlimited"), f"{where}.unlisted")))
    for number, entry in enumerate(ratchet.get("lists", [])):
        where = f"ratchet.lists[{number}]"
        table(entry, where, ("file", "looser", "key"))
        if "file" not in entry:
            raise ConfigError(f"{where} needs a file")
        lists.append(Listing(entry["file"], one_of(entry.get("looser"), ("longer", "shorter"), f"{where}.looser"), entry.get("key", "")))
    for number, entry in enumerate(verify.get("runner", [])):
        where = f"verify.runner[{number}]"
        table(entry, where, ("kind", "name", "root", "tests", "command", "report", "task", "results", "project_root", "arguments", "timeout"))
        kind = one_of(entry.get("kind"), ("gradle", "pytest", "command"), f"{where}.kind")
        if kind == "command" and not (entry.get("command") and entry.get("report")):
            raise ConfigError(f"{where} needs a command and the JUnit XML report that it writes")
        if not isinstance(entry.get("timeout", 3600), int) or entry.get("timeout", 3600) <= 0:
            raise ConfigError(f"{where}.timeout must be a number of seconds")
        runners.append(Runner(kind, entry.get("name", kind), entry.get("root", "."), texts(entry, "tests", where), texts(entry, "command", where),
                              entry.get("report", ""), entry.get("task", "test"), entry.get("results", ""), entry.get("project_root", ""),
                              texts(entry, "arguments", where), entry.get("timeout", 3600)))
    return Config(
        source=source, digest=hashlib.sha256(text.encode()).hexdigest(),
        tests=texts(paths, "tests", "paths"), product=texts(paths, "product", "paths"), ignore=texts(paths, "ignore", "paths"),
        build_code=texts(paths, "build_code", "paths"), switched_off=texts(tests, "switched_off", "tests"),
        dangerous=texts(suppressed, "dangerous", "suppressed"), gates=texts(gates, "paths", "gates"), checks=texts(checks, "names", "checks"),
        saved=texts(saved, "types", "saved"), frozen=texts(saved, "frozen", "saved"), filled=texts(saved, "filled", "saved"), reflected=texts(saved, "reflected", "saved"), levels=dict(levels), limits=tuple(limits), lists=tuple(lists), runners=tuple(runners), setup=texts(verify, "setup", "verify"),
        parts=verify.get("parts", Config.parts), wrong_answers=verify.get("wrong_answers", Config.wrong_answers),
        fix=pattern(title.get("fix", FIX), "title.fix", re.IGNORECASE), refactor=pattern(title.get("refactor", REFACTOR), "title.refactor", re.IGNORECASE))


def key_matches(key, patterns):
    return any(fnmatchcase(key, one) for one in patterns)
