"""Tell a test that says now that it was skipped from one that only learned to skip itself.

Where a test went home without a word when something was missing, it passed; the same condition as an assumption is the better version."""

from collections import Counter, defaultdict
import re

from . import jvm
from .case import through_helpers
from .claims import Piece, message, short
from .worthless import JVM, NAME, arguments, masked_like, outline_checks


SKIP = re.compile(r'\b(?:pytest\s*\.\s*(?:skip|xfail)|self\s*\.\s*skipTest|raise\s+(?:\w+\s*\.\s*)*SkipTest|(?:this|ctx|context|t|test)\s*\.\s*(?:skip|pending|Skipf?|SkipNow)|throw\s+XCTSkip|assumeTrue)\b')
IF = re.compile(r'(?<![\w.])if\s*(?=\()')
IF_BARE = re.compile(r'^(?P<space>[ \t]*)if\b\s*(?P<condition>[^\n{]+?)\s*(?::|\{|(?<=\))(?=\s*return\b))[ \t]*(?P<rest>[^\n]*)\n?(?P<next>[^\n]*)', re.MULTILINE)
GOES = re.compile(r'\s*(?:\{\s*)?return(?:@\w+)?\s*(?:[;}\n]|$)')
# value(...) ?: return, also with value(...)?.takeIf { ... }
OR_GOES = re.compile(r'\b(\w+)\s*(?=\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\)(?:\s*\?\.\s*\w+\s*(?:\{[^{}\n]*\}|\([^()\n]*\)))*\s*\?:\s*return\b)')
CHECK_PYTHON = re.compile(r'\bassert\b|\.\s*assert\w*\s*(?=\()|\b(?:raises|warns|fail)\s*(?=\()')
CALLED = re.compile(r'(?<!fun )(?<!def )(?<!func )(?<!function )\b([A-Za-z_]\w*)\s*(?=[({])')
FLIPPED = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", ">": "<=", "<=": ">", "is": "!is", "!is": "is", "===": "!==", "!==": "==="}
COMPARES = re.compile(r'([^<>=!&|]+?)(===|!==|==|!=|<=|>=|<|>|(?<=\w) ?!is |(?<=\w) is )([^<>=!&|]+)')


def opposite(condition):
    """Return what holds when a condition does not, for as much as one comparison can say."""
    match = COMPARES.fullmatch(condition)
    if match:
        return match[1] + FLIPPED[match[2].strip()] + match[3]
    if condition.startswith("not "):
        return condition[4:]
    if re.fullmatch(r'!(?:[\w.]+(?:\(.*\))?|\(.*\))', condition):
        return bare(condition[1:])
    return f"!{condition}" if re.fullmatch(r'[\w.]+(?:\(.*\))?', condition) else f"!({condition})"


def bare(condition):
    """Return a condition without spaces and the brackets around it."""
    condition = short(condition)
    while condition.startswith("(") and jvm.closing(condition, 0) == len(condition):
        condition = condition[1:-1]
    match = COMPARES.fullmatch(condition)
    # 1 == x and x == 1
    return min(condition, f"{match[3]}{match[2]}{match[1]}") if match and match[2] in ("==", "!=", "===", "!==") else condition


def checks_of(path, masked):
    """Return the offsets of the checks in a piece of a test file."""
    if path.endswith(".py"):
        return [match.start() for match in CHECK_PYTHON.finditer(masked)]
    if path.endswith(JVM):
        return [match.start() for match in jvm.CHECK.finditer(masked)]
    return [match.start() if hasattr(match, "start") else match[0] for match in outline_checks(Piece(path, masked), masked)]


def checkers(path, functions):
    """Return {name: how many checks it runs, also through others} for the helpers of a test."""
    masked = {name: masked_like(path, text) for name, text in functions.items() if name}
    return through_helpers({name: len(checks_of(path, text)) for name, text in masked.items()},
                           {name: sorted({called for called in CALLED.findall(text) if called != name}) for name, text in masked.items()})


def exits(path, text, helpers=None):
    """Return ([(what has to hold for a test to go on, checks before that)] where it leaves without a word, the same where it skips itself).

    helpers says how many checks a call of each of them runs."""
    masked, silent, said = masked_like(path, text), [], []
    checks = checks_of(path, masked) + [match.start() for match in CALLED.finditer(masked) for _ in range((helpers or {}).get(match[1], 0))]

    def add(found, condition, offset):
        found.append((bare(condition), sum(one < offset for one in checks)))

    if not path.endswith(JVM):
        for match in IF_BARE.finditer(masked):
            after = match["rest"].strip() or match["next"].strip()
            if re.match(r'return\s*(?:;|\}|$)', after) or SKIP.match(after):
                condition = text[match.start("condition"):match.end("condition")]
                add(silent if after.startswith("return") else said, opposite(bare(condition)), match.start())
        return silent, said
    for match in IF.finditer(masked):
        end = jvm.closing(masked, match.end())
        if GOES.match(masked, end):
            add(silent, opposite(bare(text[match.end():end])), match.start())
    for match in jvm.ASSUME.finditer(masked):
        given = [one for one in arguments(masked, text, match.end() - 1)[0] if not message(one[1])]
        if given and "That" not in match[0]:
            condition = bare(given[0][1])
            add(said, {"F": opposite(condition), "N": f"{condition}!=null"}.get(match[0].strip()[6], condition), match.start())
    return silent, said


def lenders(path, text):
    """Return {(everything in the brackets): the functions} for value(...) ?: return."""
    found, masked = defaultdict(Counter), masked_like(path, text)
    for match in OR_GOES.finditer(masked):
        found[short(text[match.end():jvm.closing(masked, match.end())])][match[1]] += 1
    return found


def harsh(path, functions, name, seen=()):
    """Whether a function skips the test whatever happens, itself or through another one."""
    masked = masked_like(path, functions[name])
    skipped = jvm.conditional(masked)
    if any(not skipped[match.start()] and {"true", "false"} & {one.strip() for one, _ in arguments(masked, masked, match.end() - 1)[0]} for match in jvm.ASSUME.finditer(masked)):
        return True
    return any(harsh(path, functions, match[1], (*seen, name)) for match in jvm.CALL.finditer(masked)
               if match[1] in functions and match[1] not in (*seen, name) and not skipped[match.start()])


def says_so(path, before, after):
    """Whether every place where a test may skip itself now is one where it went home without a word before.

    before and after are {name of a function, or "" for the test itself: its text}."""
    fresh, explained, were, are = set(), 0, checkers(path, before), checkers(path, after)
    for name, text in after.items():
        silent, said = exits(path, text, are)
        if name not in before:
            if said or jvm.ASSUME.search(masked_like(path, text)):
                fresh.add(name)
            continue
        quiet, known = exits(path, before[name], were)
        gone = list((Counter(quiet) - Counter(silent)).elements())
        for condition, at in (Counter(said) - Counter(known)).elements():
            match = next((one for one in gone if one[0] == condition and one[1] <= at), None)
            if not match:
                return False
            gone.remove(match)
            explained += 1
    # Whoever calls a new helper that skips, also through another one
    while more := {name for name, text in after.items() if name not in before and name not in fresh and fresh & set(NAME.findall(masked_like(path, text)))}:
        fresh |= more
    for name, text in after.items():
        if name not in before or not fresh:
            continue
        calls = Counter(word for word in NAME.findall(masked_like(path, text)) if word in fresh)
        was, now = lenders(path, before[name]), lenders(path, text)
        for given, functions in now.items():
            for function in functions & Counter(dict.fromkeys(fresh, 10 ** 6)):
                # The new helper has to look at the same value, and not to skip whatever it finds
                asks = set(NAME.findall(masked_like(path, after[function])))
                if sum(was[given][one] for one in asks) >= functions[function] and not harsh(path, after, function):
                    calls[function] -= functions[function]
                    explained += 1
        if any(count > 0 for count in calls.values()):
            return False
    return explained > 0
