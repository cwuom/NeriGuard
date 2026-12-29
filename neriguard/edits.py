"""What a change does to the code that ships, file by file."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
import re

from . import jvm
from .config import CODE
from .outline import LANGUAGES, closing, suffix
from .python_tests import mask_python
from .source import mask


# A text in a masked source: its quotes are still there
QUOTES = re.compile(r'"""|"|\'|`')
CONSTANT = r'(?<![\w.]){}\s*(?::[^=\n]{{1,60}}+)?=\s*'

# Values that nobody has to copy from a test
COMMON = {0, 1, 2, -1, 10, 100, 1000, 60, 24, 3600, 256, 255, 128, 64, 32, 16, 8, 4, 1024, 65535, 90, 180, 270, 360}


def masked_source(path, text):
    ending = suffix(path)
    if ending == ".py":
        return mask_python(text)
    return LANGUAGES[ending].mask(text) if ending in LANGUAGES else mask(text, templates=ending != ".java")


@dataclass(frozen=True)
class Edit:
    """One changed file: its text, the same text masked, and the numbers of the lines that are new in it."""
    old: str | None
    new: str
    text: str
    masked: str
    added: frozenset
    gone: tuple

    @cached_property
    def lines(self):
        return self.text.split("\n")

    @cached_property
    def shown(self):
        return self.masked.split("\n")

    @cached_property
    def starts(self):
        found = [0]
        for line in self.lines:
            found.append(found[-1] + len(line) + 1)
        return found

    def line(self, offset):
        return self.text.count("\n", 0, offset)

    def texts(self, place):
        """Return [(what stands in it, where it starts, where it ends)] of the texts in a line; a comment has none."""
        found, position, line, shown = [], 0, self.lines[place], self.shown[place]
        while opening := QUOTES.search(shown, position):
            end = shown.find(opening[0], opening.end())
            if end < 0:
                break
            found.append((line[opening.end():end], opening.start(), end + len(opening[0])))
            position = end + len(opening[0])
        return found

    def value_of(self, name):
        """Return what a constant of this file stands for, as it is written, or the name itself."""
        found = re.search(CONSTANT.format(re.escape(name)) + r'([^\n;]+)', self.text) if re.fullmatch(r'[\w.]+', name) and not name[0].isdigit() else None
        return found[1].strip().rstrip(",") if found else name


@dataclass(frozen=True)
class Question:
    """A line that only the whole repository can tell about: the words to look for, and what gives (what is wrong, whether to decide) or None afterwards."""
    path: str
    place: int
    words: tuple
    answer: Callable


def answered(repository, questions):
    """Return [(path, line, what is wrong, whether to decide)]."""
    questions = list(questions)
    repository.look_up({word for one in questions for word in one.words})
    said = [(one.path, one.place, one.answer()) for one in questions]
    return list(dict.fromkeys((path, place, *one) for path, place, one in said if one))


def edits(repository, config):
    """Return the changed files that ship and have a line which nothing had before."""
    known, files, found = Counter(), [], []
    for old, new in repository.changes:
        if old and config.is_product(old) and CODE.search(old):
            known.update(line.strip() for line in (repository.before(old) or "").splitlines())
        if new and config.is_product(new) and CODE.search(new):
            files.append((old, new))
    for old, new in files:
        text, added = repository.after(new) or "", set()
        for place, line in enumerate(text.split("\n")):
            if known[line.strip()] > 0:
                known[line.strip()] -= 1
            elif line.strip():
                added.add(place)
        if added:
            before = Counter(line.strip() for line in (repository.before(old) or "").splitlines()) if old else Counter()
            gone = before - Counter(line.strip() for line in text.splitlines())
            found.append(Edit(old, new, text, masked_source(new, text), frozenset(added), tuple(gone)))
    return found


def block_end(masked, indent, offset):
    """Return where a block of Python ends that starts in the line of an offset."""
    behind = re.compile(rf'^(?![ \t]{{{indent + 1}}}|[ \t]*$)', re.MULTILINE).search(masked, masked.find("\n", offset) + 1)
    return behind.start() if behind else len(masked)


def branch(masked, start):
    """Return where a branch starts and ends, with or without braces."""
    start = re.compile(r'\s*').match(masked, start).end()
    if masked[start:start + 1] == "{":
        return start, closing(masked, start)
    end = start
    while end < len(masked) and masked[end] not in "\n;" and not re.match(r'\belse\b', masked[end:end + 5]):
        end = jvm.closing(masked, end) if masked[end] in "({[" else end + 1
    return start, end
