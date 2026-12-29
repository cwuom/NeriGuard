"""What a test asks, as text that two tests can be compared by: the value that a check looks at, and the answer that it wants."""

from collections import defaultdict
from dataclasses import dataclass
import re

from . import jvm, outline
from .source import expression_end
from .worthless import CHECKED, CONSTANT, NAME, arguments, compared, masked_like, outline_checks, python_compared


# val x = ..., const x = ..., int x = ... and x := ...; in Python x = ... alone
DECLARES = re.compile(r'(?:^|[;{]|->)[ \t]*(?:(?:final\s+)?(?:val|var|const|let)\s+|(?:final\s+)?[A-Za-z][\w.]*(?:<[^;=\n]*>)?(?:\[\])*[ \t]+(?=\w+\s*=)|(?=\w+\s*:=))(?!return\b|else\b)(\w+)\s*(?::(?!=)[^=\n]+)?:?=(?![=>])', re.MULTILINE)
DECLARES_PYTHON = re.compile(r'^[ \t]*(\w+)\s*(?::[^=\n]+)?=(?!=)', re.MULTILINE)
# { file -> ... }, for (file in files) and (file) => ...
PARAMETERS = re.compile(r'\{\s*(\(?[\w,\s:<>?]+\)?)\s*->|\bfor\s*\(?\s*(?:va[lr]\s+|const\s+|let\s+)?(\(?[\w,\s]+?\)?)\s+(?:in|of)\b|\(([\w,\s:]*)\)\s*=>')
# These only wrap values; whatever they hold is an answer and not a question
WRAPS = re.compile(r'\b(?:listOf(?:NotNull)?|setOf|mapOf|arrayOf|\w+ArrayOf|sequenceOf|sortedSetOf|linkedMapOf|emptyList|emptySet|emptyMap|List|Set|Map|Arrays|Pair|Triple|of|asList|arrayListOf|setOf|dict|list|set|tuple|to|new|Array|Date|Error)\s*(?:<[^()]*>)?\s*(?=\()')
CALLS = re.compile(r'([A-Za-z_$][\w$]*)\s*(?:<[^<>()]*>)?\s*[({]')
NUMBER = re.compile(r'(?<![\w.])(\d[\d_]*(?:\.[\d_]+)?)[LlFfDdUu]*\b')
NEGATIVE = re.compile(r'Not|False|Falsy|Null|Nil|None', re.IGNORECASE)
LOOSER = re.compile(r'(?:Not(?:Null|Nil|None|Equal\w*|Same)|Greater\w*|Less\w*|InstanceOf|Truthy|Defined)$')
COMPARED = re.compile(r'([^<>=!&|?]+?)\s*([<>]=?|!==?)\s*([^<>=!&|?]+)')
CALLED = re.compile(r'(?<![\w@.])(\w+)\s*(?:<[^>()]*>)?\s*[({]')
JVM = (".kt", ".java")
LONGEST = 4_000


@dataclass(frozen=True)
class Piece:
    """The part of a Case that the readers of checks need."""
    path: str
    body: str


@dataclass(frozen=True)
class Claim:
    """One check, with the local values of the test filled in and without its message."""
    asked: str
    wanted: str
    # Whether it names the answer, or is content with many of them
    exact: bool
    # Whether it runs without a condition
    sure: bool = True
    # A helper that checks something on the way to a value; the test itself asks something else
    by_the_way: bool = False

    def __str__(self):
        return f"{self.asked} -> {self.wanted}"

    @property
    def said(self):
        return self.asked, self.wanted

    @property
    def telling(self):
        """Whether the question says what it is about: a call with its input, and not only the name of a value."""
        return CALLS.search(WRAPS.sub("", self.asked)) is not None


def short(text):
    """Return a piece of code without spaces and without the parts of a number that say nothing."""
    text = NUMBER.sub(lambda match: match[1].replace("_", ""), text)
    return re.sub(r'\s+(?=\W)|(?<=\W)\s+', "", " ".join(text.split()))


def values_of(masked, text, python=False):
    """Return {name: (masked, text)} of the local values that never change and have their name for themselves."""
    found = defaultdict(list)
    parameters = {name for said in PARAMETERS.findall(masked) for name in NAME.findall("".join(said))}
    for match in (DECLARES_PYTHON if python else DECLARES).finditer(masked):
        if python and sum(map(masked[:match.start()].count, "([{")) != sum(map(masked[:match.start()].count, ")]}")):
            # An argument on a line of its own
            continue
        end = expression_end(masked, match.end()) + 1
        found[match[1]].append((masked[match.end():end], text[match.end():end]))
    return {name: said[0] for name, said in found.items() if len(set(said)) == 1 and name not in parameters
            and len(re.findall(rf'(?<![\w.]){name}\s*(?:[-+*/%|&^]?=(?![=>])|:(?!:)[^=\n(){{}}]*=(?![=>])|:=|\+\+|--)|(?:\+\+|--)\s*{name}\b', masked)) <= len(said)}


def filled(shown, said, values, depth=0):
    """Return a piece of code with the local values that it names written out."""
    out, last = [], 0
    for match in NAME.finditer(shown) if depth < 5 else ():
        if match[0] in values and not re.search(r'[.\w]$', shown[max(0, match.start() - 1):match.start()]) and not re.match(r'\s*(?:=(?!=)|[({])', shown[match.end():match.end() + 3]):
            rest = {name: value for name, value in values.items() if name != match[0]}
            out += [said[last:match.start()], filled(*values[match[0]], rest, depth + 1).strip()]
            last = match.end()
    whole = "".join([*out, said[last:]])
    return whole if len(whole) <= LONGEST else said


def statement(masked, offset):
    """Return the span of the statement around a check: rule.onNode(x)\\n.assertExists() begins with the rule."""
    first, depth = offset, 0
    while first > 0:
        character = masked[first - 1]
        if character in ")]}":
            depth += 1
        elif character in "([{":
            if not depth:
                break
            depth -= 1
        elif not depth and (character == ";" or character == "\n" and not re.match(r'\s*\??\.', masked[first:first + 200])):
            break
        first -= 1
    return first, max(expression_end(masked, first), offset) + 1


def side(said):
    """Whether this side of a comparison asks something, instead of naming the answer."""
    return CALLS.search(WRAPS.sub("", re.sub(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'', '""', said))) is not None


def message(said):
    """Whether an argument only explains a check: a text with spaces, or in a script that writes no spaces."""
    return re.fullmatch(r'\s*"(?=[^"]*(?:\s|[^\x00-\x7f]))(?:[^"\\\n]|\\.)*"\s*', said) is not None


def helper_call(masked, body, match):
    """Return (span, masked, text) of a call without its message."""
    values, end = arguments(masked, body, match.end() - 1) if match[0].endswith("(") else ([], match.end() - 1)
    block = re.compile(r'\s*(?=\{)').match(masked, end)
    kept = [one for one in values if not message(one[1])] or values * (not block)
    last = jvm.closing(masked, block.end()) if block else end
    parts = [(match[1] + "(", match[1] + "(")] + [piece for one in kept for piece in (one, (",", ","))][:-1] + [(")", ")"), (masked[end:last], body[end:last])]
    return (match.start(), last), "".join(shown for shown, _ in parts), "".join(said for _, said in parts)


def claims(path, body, checkers=frozenset()):
    """Return what a piece of a test asks. A call of a helper that checks something (checkers) is one question."""
    masked, python = masked_like(path, body), path.endswith(".py")
    values, found, seen = values_of(masked, body, python), [], []
    skipped = jvm.conditional(masked) if path.endswith(JVM) else None
    case = Piece(path, body)

    def fill(shown, said):
        return short(filled(shown, said, values))

    def add(offset, asked, wanted, exact, by_the_way=False):
        found.append(Claim(asked, wanted, exact, skipped is None or not skipped[offset], by_the_way))

    for offset, name, sides in python_compared(case) if python else compared(case, masked):
        if not python and not sides:
            opening = CHECKED.match(masked, offset)
            sides = [one for one in arguments(masked, body, opening.end() - 1)[0] if not one[0].strip().startswith(('"', "'"))] if opening else []
            if sides:
                shown = sorted((fill(*one) for one in sides), key=side, reverse=True)
                add(offset, shown[0], f"{name}({','.join(shown[1:])})", not LOOSER.search(name))
        elif len(sides) == 2:
            one, other = (fill(*value) for value in sides)
            if side(one) and side(other):
                add(offset, *sorted((one, other)), True)
            else:
                add(offset, *((one, other) if side(one) or not side(other) and CONSTANT.fullmatch(other) else (other, one)), True)
        elif sides:
            # price(1) > 0 asks for price(1) and is content with many answers
            limit = COMPARED.fullmatch(fill(*sides[0]))
            asked, wanted = (limit[1], limit[2] + limit[3]) if limit and side(limit[1]) else (limit[3], f"{limit[1]}{limit[2]}") if limit else (fill(*sides[0]), "")
            add(offset, asked, wanted + ("!" if NEGATIVE.search(name) else ""), False)
        if sides:
            seen.append(offset)
    if python:
        return found
    for match in CALLED.finditer(masked):
        if match[1] in checkers and not re.search(r'\bfun(?:c|ction)?\s*(?:<[^>]*>\s*)?(?:[\w.<>?]+\.)?$', masked[:match.start()]):
            (first, end), shown, said = helper_call(masked, body, match)
            holds = any(first < offset < end for offset in seen)
            if holds:
                shown, said = shown.partition("{")[0], said.partition("{")[0]
            start, stop = statement(masked, first)
            alone = not masked[start:first].strip() and not masked[end:stop].strip()
            seen.append(first)
            add(first, fill(shown, said), "", False, holds or not alone)
    for match in outline_checks(case, masked):
        offset = match.start() if hasattr(match, "start") else match[0]
        first, end = statement(masked, offset)
        if offset not in seen and not any(first <= other < end for other in seen):
            seen.append(offset)
            add(offset, fill(masked[first:end], body[first:end]), "", False)
    return found
