"""What the readers of the languages without a parser have in common."""

from dataclasses import dataclass
from typing import Callable
import re


BRACKET = re.compile(r'[(){}\[\]]')


def suffix(path):
    return path[path.rfind("."):] if "." in path.rsplit("/", 1)[-1] else ""


def blank(segment, by="_"):
    return re.sub(r'[^\n]', by, segment) if "\n" in segment else by * len(segment)


def closing(masked, start):
    """Return the end of the bracket that opens at start."""
    depth = 0
    for match in BRACKET.finditer(masked, start):
        depth += 1 if match[0] in "({[" else -1
        if depth <= 0:
            return match.end()
    return len(masked)


def elements(masked, start, end):
    """Count the comma-separated elements between two offsets, or None when a spread makes their number unknown."""
    count, depth, filled = 0, 0, False
    index = start
    while index < end:
        character = masked[index]
        if character in "({[":
            depth += 1
        elif character in ")}]":
            depth -= 1
        elif depth == 0 and masked.startswith("...", index):
            return None
        if character == "," and depth == 0:
            count += filled
            filled = False
        elif not character.isspace():
            filled = True
        index += 1
    return count + filled


@dataclass(frozen=True)
class Function:
    """A test or helper: where its body starts and ends, and what is known from its header."""
    name: str
    start: int
    body: int
    end: int
    test: bool = False
    off: str = ""
    rows: int | None = None
    rows_off: int = 0
    table: bool = False
    # test("name", run): the function that it runs, when that one has a name and stands elsewhere
    runs: str = ""
    # The type or module that a Swift or Rust test belongs to
    scope: str = ""
    # Where a Go example names its output or a Rust test the panic it expects, which is a check without a call, and how much that says
    compares: int | None = None
    kind: str = "exact"
    # Passes when one of its own assertions fails
    flips: bool = False
    # Where its name stands, when it starts with attributes in lines of their own
    named: int | None = None


NEVER = re.compile(r'(?!)')


# x() where x is a function of the same file
CALL = re.compile(r'(?<![\w$.])([\w$]+)\s*(?:<[^>()\n]*>)?\s*\(')


@dataclass(frozen=True)
class Language:
    mask: Callable
    functions: Callable
    # (masked, first, last) -> [(offset, kind)]
    checks: Callable
    skips: re.Pattern
    always_true: re.Pattern
    # (masked, function, pairs of braces, offsets of its checks) -> how often it may end before one of them
    leaving: Callable
    # (masked, offsets) -> those that a condition may skip; in Go the `if` is mostly the comparison itself
    conditional: Callable = lambda masked, offsets: set()
    # (masked, first, last, offsets) -> the spans in which the failure of a check is caught
    catches: Callable = lambda masked, first, last, offsets: []
    expects_failure: re.Pattern = NEVER
    call: re.Pattern = CALL
