"""See what a Kotlin or Java test does with the text of a file that it opens: it searches the text, or gives it to something that runs or changes it.

Code of its own language can be called by a test, so opening the file leaves only its text. A script has to be opened to be run."""

import re

from . import jvm
from .claims import DECLARES, message, statement
from .source import expression_end
from .worthless import NAME, SEARCHES, arguments


SCRIPT = re.compile(r'\.(?:[cm]?[jt]sx?|py)$')
READS = re.compile(r'\.\s*(?:readText|readLines|readString|useLines|bufferedReader|readAllLines|readAllBytes|readBytes)\b|\bFiles\s*\.\s*(?:read|lines)\w*')
SPLITS = re.compile(r'&&|\|\||[!=]==?|\?:|[<>]=?(?=\s)|\+|(?<=\s)-(?=\s)|(?<=\s)(?P<within>!?in)\s|(?<=\s)to\s')
# Regex("...").findAll(text) looks at what stands in the brackets
SUBJECT = re.compile(r'\b(?:find|findAll|containsMatchIn|matches|matchEntire|matcher|split)\s*$')
HANDS_ON = re.compile(r'(?:checkNotNull|requireNotNull|lazy|run|with)\s*')
GIVES = re.compile(r'\bget\(\)\s*=(?!=)|\breturn\b(?!@)|^[^{=]*\bfun\b[^={]*=(?!=)')
PARAMETER = re.compile(r'\s*+(?:\w++\s++)*?(\w++)\s*+:')
NOTHING, TEXT, PART = range(3)


def pieces(shown):
    """Return [(piece, the same without what stands in brackets, [(before the bracket, inside)], whether it is asked for something inside it)] of an expression."""
    found, outside, inner, depth, first, opened, within = [], [], [], 0, 0, 0, False
    at = 0
    while at < len(shown):
        character = shown[at]
        if character in "({[":
            opened = opened if depth else at + 1
            depth += 1
        elif character in ")}]":
            depth -= 1
            if depth == 0:
                inner.append(("".join(outside), shown[opened:at]))
                outside.append("()")
        elif depth == 0:
            split = SPLITS.match(shown, at)
            if split:
                found.append((shown[first:at], "".join(outside), inner, within))
                outside, inner, within = [], [], bool(split["within"])
                at = first = max(split.end(), at + 1)
                continue
            outside.append(character)
        at += 1
    return [*found, (shown[first:], "".join(outside), inner, within)]


def level(shown, known):
    """Return whether an expression is the text of a file (TEXT), something found in it (PART), or anything else."""
    best, parts = NOTHING, pieces(shown)
    for number, (_, outside, inner, within) in enumerate(parts):
        if number + 1 < len(parts) and parts[number + 1][3]:
            # What is looked for
            continue
        first = NAME.search(outside)
        now = TEXT if READS.search(outside) else known.get(first[0], NOTHING) if first else NOTHING
        for before, inside in inner:
            subject = SUBJECT.search(before)
            if not now and (subject or not before.strip(" !") or HANDS_ON.fullmatch(before.strip())) and level(inside.split(",")[0] if subject else inside, known):
                now = PART if subject else level(inside, known)
        if now and (within or SEARCHES.search(outside[first.end():] if first else outside)):
            now = PART
        best = max(best, now)
    return best


def looks_at_text(texts, functions):
    """Whether a check in one of these masked texts, a test and its helpers, is about the text of a file.

    functions is {name: [its parameters]} of the helpers."""
    known, before = {}, None

    def learn(name, found):
        known[name] = max(known.get(name, NOTHING), found)

    while before != known:
        before = dict(known)
        for masked in texts:
            for match in DECLARES.finditer(masked):
                learn(match[1], level(masked[match.end():expression_end(masked, match.end()) + 1], known))
            for match in re.finditer(r'\bfor\s*\(\s*(\w+)\s+in\b', masked):
                learn(match[1], PART * bool(level(masked[match.end():jvm.closing(masked, masked.index("(", match.start())) - 1], known)))
            for match in re.finditer(r'\{(?:\s*(\w+)\s*->)?', masked):
                # source.lines().forEach { line -> ... }
                head = re.sub(r'^\s*(?:return\b|va[lr]\s+\w+[^=]*=)', "", masked[statement(masked, match.start())[0]:match.start()])
                learn(match[1] or "it", PART * bool(head.strip() and level(head, known)))
            for name, parameters in functions.items():
                for match in re.finditer(rf'(?<!fun )\b{re.escape(name)}\s*(?=\()', masked):
                    for parameter, (given, _) in zip(parameters, arguments(masked, masked, match.end())[0]):
                        learn(parameter, level(given.partition("=")[2] if re.match(r'\s*\w+\s*=(?!=)', given) else given, known))
        for name in functions:
            for masked in texts:
                if re.search(rf'\b(?:fun|va[lr])\s+(?:<[^>]*>\s*)?(?:[\w.<>?]+\.)?{re.escape(name)}\b', masked):
                    for match in GIVES.finditer(masked):
                        learn(name, level(masked[match.end():expression_end(masked, match.end()) + 1], known))
    for masked in texts:
        for match in jvm.CHECK.finditer(masked):
            values = [shown for shown, _ in arguments(masked, masked, match.end() - 1)[0]]
            asked = [level(shown, known) for shown in values]
            rest = [shown for shown, found in zip(values, asked) if not found]
            # The answer of the code may well be compared with the whole file
            if PART in asked or TEXT in asked and not any(NAME.search(shown) and not message(shown) and not re.fullmatch(r'\s*"[^"]*"\s*', shown) for shown in rest):
                return True
    return False


def parameters_of(masked):
    """Return the names of the parameters of a function."""
    opening = masked.find("(")
    return [match[1] for shown, _ in arguments(masked, masked, opening)[0] if (match := PARAMETER.match(shown))] if opening >= 0 else []
