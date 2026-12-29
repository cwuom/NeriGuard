"""Find tests that call the old version of a function while the change adds one with other values, which nothing calls."""

import re

from . import jvm
from .findings import Finding
from .language import suffix
from .questions import JVM
from .shipped import FUNCTIONS, declared_in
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
                if (case.path, case.name) in fresh and case.path.endswith(ENDINGS) and any(before.needs <= count <= len(before.takes) for count in calls(case.path, case.body, added.name)):
                    values = ", ".join(name for name, *_ in added.takes)
                    found.append(Finding("test-detached", case.path, case.line, f"{case.name} calls the old {added.name}(), and nothing calls the new {added.name}({values})"))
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
    """Return how many values each call of a function in a text has."""
    masked = masked_like(path, text)
    return [len(jvm.split(masked, match.end())) + (masked[jvm.closing(masked, match.end()):].lstrip(" \t")[:1] == "{") for match in re.finditer(rf'(?<!\w){re.escape(name)}\s*(?=\()', masked) if not DECLARES.search(masked[max(0, match.start() - 80):match.start()])]


def called_somewhere(repository, added, before):
    """Whether anything calls the new function, or hands it on by its name."""
    lines = repository.lines_with(added.name)
    if any(re.search(rf'::\s*{re.escape(added.name)}\b|#selector', line) for _, line in lines):
        return True
    for path in sorted({path for path, _ in lines if path.endswith(ENDINGS)}):
        if any(added.needs <= count <= len(added.takes) for count in calls(path, repository.after(path) or "", added.name)):
            return True
    return False
