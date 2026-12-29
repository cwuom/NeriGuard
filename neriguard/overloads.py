"""Find tests that call the old version of a function while the change adds one with other values, which nothing calls."""

import re

from . import jvm
from .findings import Finding
from .language import suffix
from .questions import JVM, Scene
from .shipped import FUNCTIONS, declared_in
from .subjects import IMPORT, PACKAGE
from .worthless import masked_like


ENDINGS = (*JVM, ".swift")
DECLARES = re.compile(r'\b(?:fun|func)\s+(?:<[^>]*>\s*)?(?:[\w.<>?, ]+\.)?$|[\w>\]]\s+$')


def beside_the_new_one(repository, config, new_cases, fresh):
    """Return the findings about tests that are new or changed, whose names fresh holds as (path, name)."""
    found = []
    for old, new in repository.changes:
        if not old or not new or not new.endswith(ENDINGS) or config.is_test(new):
            continue
        for added, before in new_overloads(repository, new, repository.before(old) or "", repository.after(new) or ""):
            if called_somewhere(repository, added, before):
                continue
            for case in new_cases:
                if (case.path, case.name) not in fresh or not case.path.endswith(ENDINGS):
                    continue
                meant = [Receiver(repository, case, at).belongs_to(new, before) for at, count in calls(case.path, case.body, added.name) if before.needs <= count <= len(before.takes)]
                if any(one is not False for one in meant):
                    values = ", ".join(name for name, *_ in added.takes)
                    said = "calls the old" if any(meant) else "may call the old"
                    found.append(Finding("test-detached", case.path, case.line, f"{case.name} {said} {added.name}(), and nothing calls the new {added.name}({values})", any(meant)))
    return found


def new_overloads(repository, path, before, after):
    """Yield (new function, old one with the same name) for functions that a file has with another number of values than before."""
    names = {name for match in FUNCTIONS[suffix(path)].finditer(masked_like(path, after)) for name in [match["name"]]}
    for name in sorted(names):
        if not re.search(rf'\b{re.escape(name)}\b', before) or before.count(name) == after.count(name):
            continue
        was, now = ([one for one in declared_in(path, text, name) if one.kind == "function"] for text in (before, after))
        if len(now) != len(was) + 1 or not was:
            continue
        shapes = [(one.owner, len(one.takes)) for one in was]
        for one in now:
            twin = next((other for other in was if other.owner == one.owner), None)
            head = re.search(rf'^[^\n]*\b{re.escape(name)}\s*\([^\n]*', one.file[max(0, one.file.find(one.text) - 400):one.file.find(one.text)] + "\n", re.MULTILINE)
            if (one.owner, len(one.takes)) not in shapes and twin and not (one.needs <= len(twin.takes) and twin.needs <= len(one.takes)) and not re.search(r'\b(?:private|override|protected)\b|@Override', head[0] if head else ""):
                yield one, twin


def calls(path, text, name):
    """Yield (where it stands, how many values it has) for each call of a function in a text."""
    masked = masked_like(path, text)
    for match in re.finditer(rf'(?<!\w){re.escape(name)}\s*(?=\()', masked):
        if not DECLARES.search(masked[max(0, match.start() - 200):match.start()]):
            yield match.start(), len(jvm.split(masked, match.end())) + (masked[jvm.closing(masked, match.end()):].lstrip(" \t")[:1] == "{")


class Receiver:
    """What stands in front of a call in a test: the object, the type, or nothing."""

    def __init__(self, repository, case, at):
        self.case, self.at, self.name = case, at, re.compile(r'\w+').match(case.body, at)[0]
        self.file = repository.after(case.path) or ""
        self.scene = Scene(case.path, case.body, self.file)
        self.repository = repository

    def belongs_to(self, path, function):
        """Whether the call goes to a function in a file of the code: True, False, or None when nobody can say."""
        masked = self.scene.masked
        dot = re.compile(r'(?:\?\.|!!\s*\.|\.)\s*$').search(masked, max(0, self.at - 200), self.at)
        imported = self.imports(self.name)
        home = (PACKAGE.search(self.repository.after(path) or "") or ["", ""])[1]
        if f"{home}.{self.name}" in imported:
            return True
        if not dot:
            if function.owner or re.search(rf'\b(?:fun|func)\s+(?:<[^>\n]*>\s*)?{self.name}\s*\(', self.file):
                return None if function.owner else False
            return False if imported else self.sees(home) or None
        kind = self.kind(self.scene.read(self.start(dot.start()), dot.start()))
        if not kind:
            return None
        named = {one.rpartition(".")[2] for one in self.imports(kind)} or {kind}
        if function.owner not in named:
            # Another class, unless it has the function from this one
            line = re.compile(rf'\b(?:class|interface|object|struct|typealias)\s+{kind}\b.*\b{re.escape(function.owner or "?")}\b')
            return None if any(line.search(text) for _, text in self.repository.lines_with(kind)) else False
        if full := self.imports(kind):
            return any(one.startswith(f"{home}.") for one in full)
        return self.sees(home) or None

    def imports(self, name):
        """Return the full names that the test file imports under a name."""
        return {match[1].replace("`", "") for match in IMPORT.finditer(self.file) if not match[2] and (match[3] or match[1].rpartition(".")[2]) == name}

    def sees(self, home):
        """Whether the test file has everything in a package without naming it."""
        ours = (PACKAGE.search(self.file) or ["", ""])[1]
        return ours == home or any(match[2] and match[1] == home for match in IMPORT.finditer(self.file)) or self.case.path.endswith(".swift")

    def start(self, end):
        """Return where the expression in front of a dot begins: a.b(c).d"""
        masked, at = self.scene.masked, end
        while True:
            at = len(masked[:at].rstrip())
            while at and masked[at - 1] in ")]}":
                depth = 1
                at -= 1
                while at and depth:
                    at -= 1
                    depth += {")": 1, "]": 1, "}": 1, "(": -1, "[": -1, "{": -1}.get(masked[at], 0)
            while at and (masked[at - 1].isalnum() or masked[at - 1] in "_`"):
                at -= 1
            front = re.compile(r'(?:\?\.|!!\s*\.|\.)\s*$').search(masked, max(0, at - 200), at)
            if not front:
                new = re.compile(r'\bnew\s+$').search(masked, max(0, at - 20), at)
                return new.start() if new else at
            at = front.start()

    def kind(self, tree, depth=0):
        """Return the type of an object as the test writes it down, or ""."""
        if not tree or depth > 5:
            return ""
        if tree[0] == "call":
            tree = tree[1]
            return tree[-1] if tree[0] in ("name", "dot") and tree[-1][:1].isupper() else ""
        if tree[0] == "dot":
            return tree[2] if tree[2][:1].isupper() else ""
        if tree[0] != "name":
            return ""
        if found := self.kind(self.scene.value(tree[1]), depth + 1):
            return found
        name = re.escape(tree[1])
        written = re.search(rf'(?<![\w.]){name}\s*:\s*(?:\w+\.)*([A-Z]\w*)|\b([A-Z]\w*)(?:<[^<>\n]*>)?\s+{name}\s*[;=,)]', masked_like(self.case.path, self.case.body) + "\n" + masked_like(self.case.path, self.file))
        return (written[1] or written[2]) if written else tree[1] if tree[1][:1].isupper() else ""


def called_somewhere(repository, added, before):
    """Whether anything calls the new function, or hands it on by its name."""
    lines = repository.lines_with(added.name)
    if any(re.search(rf'::\s*{re.escape(added.name)}\b|#selector', line) for _, line in lines):
        return True
    for path in sorted({path for path, _ in lines if path.endswith(ENDINGS)}):
        if any(added.needs <= count <= len(added.takes) for _, count in calls(path, repository.after(path) or "", added.name)):
            return True
    return False
