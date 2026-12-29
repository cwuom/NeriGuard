"""Make functions of the shipped code give wrong answers to the tests that call them, for Kotlin, Java and Python.

A function keeps its header, its name and its lines. Only its inside asks first who calls: a test gets another result, or nothing happens;
the rest of the code gets the right answer. What decides that while the tests run lies in the folder answers.
"""

from dataclasses import dataclass, field
from pathlib import Path
import re
import secrets

from .slots import Slot, Source


ANSWERS = Path(__file__).parent / "answers"
JVM = (".kt", ".java")
SUPPORTED = (*JVM, ".py")
MODIFIER = r'(?:public|private|protected|internal|open|final|abstract|override|suspend|inline|noinline|infix|operator|tailrec|external|expect|actual|static|synchronized|native|default|strictfp|const|lateinit)'
KOTLIN_HEADER = re.compile(rf'(?P<before>(?:@[\w.:]+(?:\([^()]*(?:\([^()]*\)[^()]*)*\))?\s*|{MODIFIER}\s+)*)(?:fun\s*(?P<types><[^()]*>)?|va[lr]\b)\s*(?P<receiver>[^()]*(?:\([^()]*\)[^()]*)*\.)?\s*')
JAVA_HEADER = re.compile(rf'(?P<before>(?:@[\w.]+(?:\([^()]*(?:\([^()]*\)[^()]*)*\))?\s*|{MODIFIER}\s+)*)(?P<types><[^()]*?>\s+(?=[\w.@]))?(?P<type>(?!(?:record|class|interface|enum|new|return|throw|else)\b|{MODIFIER}\b)[\w.@][\w.<>,?&\[\]\s@]*?)\s+\w+\s*$')
# These cannot get another inside, or not one that answers for them
REFUSED = {"inline": "is inline", "tailrec": "is tailrec", "external": "has no inside here", "expect": "has no inside here", "abstract": "has no inside", "native": "has no inside here", "private": "is private"}
SHARED_CODE = re.compile(r'(?:^|/)src/(?!androidMain/|jvmMain/)\w+Main/')
OF_COMPOSE = re.compile(r'@(?:androidx\.compose\.runtime\.)?Composable\b')
READS_ONLY = re.compile(r'@(?:androidx\.compose\.runtime\.)?ReadOnlyComposable\b')
PRIMITIVE = {"boolean", "byte", "char", "short", "int", "long", "float", "double"}
SOURCE_SET = re.compile(r'(^|.*/)src/(main|debug)/')
# Everything that has them calls these, so that a test calls them everywhere without asking anything
EVERYWHERE = {"equals", "hashCode", "toString", "__eq__", "__hash__", "__repr__", "__str__", "__init__", "__new__", "__post_init__", "__init_subclass__", "__enter__", "__exit__", "__getattr__", "__getattribute__"}


@dataclass(frozen=True)
class Target:
    """A function that a test calls, and what cannot be done with it, if anything."""
    source: Source = field(hash=False, compare=False)
    path: str
    slot: Slot
    refused: str = ""
    # Whether a test asks if its result is there at all, which matters where nobody has written down that it always is
    present: bool = False

    def __str__(self):
        return f"{self.path}:{self.source.line(self.first)} {self.slot.called}"

    @property
    def first(self):
        """Where its name stands, or that of the property."""
        found = re.compile(rf'\b{re.escape(self.slot.name)}\b').search(self.source.visible, (self.slot.whole or (self.slot.first,))[0])
        return found.start() if found else self.slot.first

    @property
    def lines(self):
        return range(self.source.line(self.slot.first), self.source.line(max(self.slot.first, self.slot.end - 1)) + 1)


def refusal(source, slot):
    """Return why a function cannot give a wrong answer, or ""."""
    if source.path.endswith(".py"):
        return "belongs to the language" if slot.name in EVERYWHERE else ""
    if slot.name in EVERYWHERE:
        return "belongs to the language"
    if SHARED_CODE.search(source.path):
        return "stands in code for several platforms"
    header = header_of(source, slot)
    if header is None:
        return "has a header that this check cannot read"
    for word in re.findall(r'\w+', re.sub(r'@[\w.:]+(?:\([^()]*(?:\([^()]*\)[^()]*)*\))?', " ", header["before"])):
        if word in REFUSED:
            return REFUSED[word]
    inside = source.words[slot.start:slot.end]
    if source.path.endswith(".kt"):
        if re.search(r'\bcontract\s*\{', inside):
            return "has a contract"
        if f"return@{slot.name}" in inside.replace("`", ""):
            return "leaves itself by its name"
        if type_of(source, slot) == "Nothing":
            return "never comes back"
    return ""


def accessor(target):
    """Return which function of a Python property a target is: all of them have one name."""
    said = re.search(r'@[\w.]+\.(setter|deleter)\b', target.source.visible[target.slot.first:target.slot.head])
    return {"setter": "fset", "deleter": "fdel"}[said[1]] if said else "fget"


def header_of(source, slot):
    """Return the match of the modifiers, the type parameters and the type in front of a name."""
    if not source.path.endswith(".kt"):
        return JAVA_HEADER.fullmatch(source.visible[slot.first:slot.head])
    # What belongs to a property stands in front of its name, and not of its getter
    start, name = slot.whole[0] if slot.whole else slot.first, re.compile(rf'(?<![\w`])`?{re.escape(slot.name)}(?![\w`])')
    return next((KOTLIN_HEADER.fullmatch(source.visible[start:one.start()]) for one in reversed([*name.finditer(source.visible, start, slot.head)]) if re.search(r'\b(?:fun|val|var)\b', source.words[start:one.start()])), None)


def type_of(source, slot):
    """Return the written type of what a Kotlin function or getter gives back, "Unit" for none, or "" when the compiler has to find out."""
    start = source.after_parameters(slot) if slot.kind == "fun" else slot.head
    said = re.match(r'\s*:\s*([\s\S]*?)(?:\s+where\b[\s\S]*)?\s*$', source.visible[start:slot.start])
    if not said and slot.kind == "get":
        # val open: Boolean get() = ...
        said = re.search(rf'\b{re.escape(slot.name)}`?\s*:\s*([^\n=]+?)\s*(?:$|=|\n|(?<!\w)(?:@[\w.]+\s+)*(?:private|internal|protected|public)?\s*[gs]et\b)', source.visible[slot.whole[0]:slot.head])
    return " ".join(said[1].split()) if said else "Unit" if source.words[slot.start] == "{" else ""


class Answers:
    """The code in which these functions give wrong answers."""

    def __init__(self, targets, folder):
        self.targets, self.folder = list(targets), folder
        self.active = [one for one in self.targets if not one.refused]
        # What did not compile, and has its own inside again
        self.dropped = []
        # A test that looks for this check would have to guess the name
        self.name = f"ng{secrets.token_hex(5)}"
        self.homes = {}
        # The files that were written for the last round
        self.written = set()

    def number(self, target):
        return self.targets.index(target)

    def home(self, target):
        """Return the folder with the Java files of the part that a file belongs to."""
        path = target.path
        place = SOURCE_SET.match(path)
        if place:
            return f"{place[1]}src/main/java"
        package = re.search(r'^\s*package\s+([\w.]+)', target.source.visible)
        folder = path.rpartition("/")[0]
        ending = package[1].replace(".", "/") if package else ""
        return folder[:-len(ending)].rstrip("/") if ending and f"/{folder}".endswith(f"/{ending}") else folder

    def package(self, target):
        return self.homes.setdefault(self.home(target), f"{self.name}{len(self.homes)}")

    def texts(self, round_):
        """Return {path: text} of the files that have to be written for a round, which is 1 for other results and 2 for none."""
        found, files = {}, {}
        for target in self.active:
            files.setdefault(target.path, []).append(target)
        for path, targets in files.items():
            text = targets[0].source.text
            if path.endswith(".py"):
                known = ", ".join(f'({self.number(one)}, "{one.slot.called}", "{accessor(one)}", {one.present})' for one in targets)
                found[path] = f"{text}\n{load(self.folder / self.support('.py'), self.name)}.apply(globals(), [{known}])\n"
                continue
            places = [place for one in targets for place in (kotlin if path.endswith(".kt") else java)(one, f"{self.package(one)}.Wrong", self.number(one), self.name)]
            for offset, piece in sorted(places, key=lambda one: one[0], reverse=True):
                text = text[:offset] + piece + text[offset:]
            found[path] = text
        for home, package in self.homes.items():
            if any(one.path.endswith(JVM) and self.home(one) == home for one in self.active):
                text = (ANSWERS / "Wrong.java").read_text(encoding="utf-8").replace("package neriguard.answers;", f"package {package};", 1)
                found[f"{home}/{package}/Wrong.java".lstrip("/")] = text.replace('FOLDER = "."', f'FOLDER = "{self.folder.as_posix()}"', 1).replace("ROUND = 1;", f"ROUND = {round_};", 1)
        self.written = set(found)
        return found

    def support(self, ending):
        return f"{self.name}{ending}"

    def prepare(self, round_, tests, shipped, names):
        """Write what the functions ask for while the tests run: which files are tests, which are shipped, and the tests themselves, all as a stack names them."""
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"asked-{round_}").unlink(missing_ok=True)
        for name, paths in (("tests", tests), ("shipped", shipped), ("names", names)):
            (self.folder / name).write_text("".join(f"{one}\n" for one in sorted(paths)), encoding="utf-8")
        text = (ANSWERS / "wrong.py").read_text(encoding="utf-8").replace("ROUND = 1\n", f"ROUND = {round_}\n", 1)
        (self.folder / self.support(".py")).write_text(text, encoding="utf-8")

    def drop(self, missing, line_at):
        """Put back the functions to which these errors, (path, line, message), belong. Return whether another try makes sense."""
        blamed = []
        for path, line, message in missing:
            ours = [one for one in self.active if one.path == path]
            words = set(re.findall(r'\w+', f"{line_at(path, line)} {message}"))
            # Elsewhere the result of a function may have another type now
            blamed += [one for one in ours if line in one.lines] or ours or [one for one in self.active if one.slot.name in words]
        self.active = [one for one in self.active if one not in blamed]
        self.dropped += dict.fromkeys(blamed)
        return bool(blamed and self.active)


def load(file, name):
    """Return the expression that gives the support module for Python, which lies outside of the project."""
    return f'__import__("sys").modules.get("{name}") or (lambda s, u, k: (lambda m: (s.modules.__setitem__("{name}", m), k.loader.exec_module(m), m)[2])(u.module_from_spec(k)))' \
           f'(__import__("sys"), __import__("importlib.util").util, __import__("importlib.util").util.spec_from_file_location("{name}", {str(file)!r}))'


def end_of(source, slot):
    """Return where the code of an inside ends: a comment behind it would swallow whatever follows."""
    return slot.start + len(source.visible[slot.start:slot.end].rstrip())


def given(source, slot, this):
    """Return what a function was given, as arguments: the object that it belongs to and its parameters."""
    names = [re.sub(r'^\*+', "", name) for name, *_ in slot.parameters]
    return "".join(f", {name}" for name in ([this] if this else []) + names)


def kotlin(target, wrong, number, own):
    """Return [(place, piece of text)] that make a Kotlin function ask first. Everything stays on its line."""
    source, slot = target.source, target.slot
    header, type_, end = header_of(source, slot), type_of(source, slot), end_of(source, slot)
    said = source.visible[slot.whole[0] if slot.kind == "get" else slot.first:slot.head]
    suspend, compose = bool(re.search(r'\bsuspend\b', header["before"])), bool(OF_COMPOSE.search(said))
    names = given(source, slot, "this" if slot.scope or header["receiver"] else "")
    ask = f"{wrong}.direct({number}, {str(type_.endswith('?') or not type_ and target.present).lower()}{names})"
    block = source.words[slot.start] == "{"
    marks = ("@androidx.compose.runtime.Composable " + "@androidx.compose.runtime.ReadOnlyComposable " * bool(READS_ONLY.search(said)) if compose else "") + "suspend " * suspend
    n, f, v, error = (f"{own}{kind}{number}" for kind in "NFVE")
    if type_ in ("Unit", "kotlin.Unit"):
        opening = f"{{ {marks}fun {f}(): Unit "
        return [(slot.start, opening), (end, f"; ; if ({ask} == null) {f}() }}")]
    if type_:
        # The first ; belongs to a local function that is written with a =, the second one ends the statement
        after = f"; ; val {n} = {ask} ?: return {f}(); if ({n}.skips()) return {n}.nothing(); val {v} = try {{ {f}() }} catch ({error}: Throwable) {{ return {n}.instead({error}) }}; return {n}.other({v}) }}"
        if compose:
            after = f"; ; val {n} = {ask}; val {v} = {f}(); return if ({n} == null) {v} else {n}.other({v}) }}"
        return [(slot.start, f"{{ {marks}fun {f}(): {type_} "), (end, after)]
    assert not block
    if compose:
        return [(slot.start + 1, f" run {{ val {n} = {ask}; val {v} ="), (end, f"; if ({n} == null) {v} else {n}.other({v}) }}")]
    if suspend:
        helper = f"suspend fun <{own}T> {f}({own}R: suspend () -> {own}T): {own}T {{ if ({n} == null) return {own}R(); if ({n}.skips()) return {n}.nothing(); " \
                 f"val {v} = try {{ {own}R() }} catch ({error}: Throwable) {{ return {n}.instead({error}) }}; return {n}.other({v}) }}"
        return [(slot.start + 1, f" run {{ val {n} = {ask}; {helper}; {f} {{"), (end, " } }")]
    return [(slot.start + 1, f" {wrong}.ask({number}, {str(target.present).lower()}, {{"), (end, f" }}{names})")]


def java(target, wrong, number, own):
    """The same for Java, where the old inside goes into a method behind the first one."""
    source, slot = target.source, target.slot
    header = header_of(source, slot)
    static, default = (bool(re.search(rf'\b{word}\b', header["before"])) for word in ("static", "default"))
    names = [name for name, *_ in slot.parameters]
    ask = f"{wrong}.direct({number}, {str('@Nullable' in header['before'] or target.present and header['type'] not in PRIMITIVE).lower()}{''.join(f', {name}' for name in ([] if static else ['this']) + names)})"
    n, f, v, error, type_ = *(f"{own}{kind}{number}" for kind in "NFVE"), " ".join(header["type"].split())
    call = f"{f}({', '.join(names)})"
    if type_ == "void":
        first = f"{{ if ({ask} == null) {call}; }}"
    else:
        first = f"{{ {wrong} {n} = {ask}; if ({n} == null) return {call}; if ({n}.skips()) return {n}.nothing(); {type_} {v}; " \
                f"try {{ {v} = {call}; }} catch (Throwable {error}) {{ return {n}.instead({error}); }} return {n}.other({v}); }}"
    rest = " ".join(source.visible[slot.head:slot.start].split())
    before = "default " if default else "private " + "static " * static
    return [(slot.start, f"{first} {before}{' '.join((header['types'] or '').split())} {type_} {f}{rest} ")]
