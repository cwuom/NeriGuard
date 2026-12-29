"""Read the tests of Rust sources: the functions with a test attribute, what they check, and what keeps them from running."""

from bisect import bisect_left, bisect_right
from functools import lru_cache
from math import prod
import re

from .language import NEVER, Function, Language, closing, elements
from .rust import TOOLS, attributes, bodies, called, conditional, holds, marks_test, mask


# What holds while `cargo test` runs; names like these stand for "never"
RUNNING = {"test": True, "debug_assertions": True, "true": True, "false": False, **dict.fromkeys((*TOOLS, "never", "disabled", "ignore", "ignored", "skip", "broken", "doc", "docsrs", "doctest"), False)}
MODULE = re.compile(r'\bmod\s+(?:r#)?(\w+)\s*\{')
METHOD = re.compile(r'\(\s*(?:&\s*)?(?:\'\w+\s+)?(?:mut\s+)?self\b')
MACRO = re.compile(r'\bmacro_rules\s*!\s*(\w+)\s*([({])')
# Every function in these is a test, or a property that has to return true
PROPERTIES = re.compile(r'\bquickcheck\s*!\s*[({]')
CASE = re.compile(r'(?:\w+\s*::\s*)*(?:case\b(?!\s*=)|test_case\s*\()')
VALUES = re.compile(r'#\s*\[\s*(?:rstest\s*::\s*)?values\s*\(')
FILES = re.compile(r'#\s*\[\s*(?:rstest\s*::\s*)?files\s*\(')
LOOP = re.compile(r'\bfor\s+[^;{}]*?\bin\s+(?=&|\[|vec\b|\w+)')
LIST = re.compile(r'(?:&\s*)?(?:mut\s+)?(?:vec\s*!\s*)?(?P<list>\[)|(?:&\s*)?(?:\w+\s*::\s*)*(?P<name>\w+)(?=\s*(?:\{|\.\s*(?:iter|into_iter|clone|to_vec)\b))')
CHECK = re.compile(
    r'(?<![\w$])(?P<macro>\w*assert\w*|check|ensure|require)\s*!\s*(?=[(\[{])|(?<![\w$])(?P<fail>panic|unreachable|bail)\s*!\s*(?=[(\[{])|\breturn\s+(?P<error>Err)\b\s*\(|'
    r'(?<![\w.$])(?<!\bfn )(?:\w+\s*::\s*)*(?P<call>assert\w*)\s*(?:::\s*<[^()]{0,200}?>\s*)?\(|'
    r'\.\s*(?P<method>assert\w*|times|compile_fail)\s*\(|'
    # Without anything else, a test at least fails when one of these does
    r'\.\s*(?P<weak>unwrap(?:_err)?|expect(?:_err)?)\s*\(|(?<=[)\]\w])\s*(?P<question>\?)(?!\s*\w)|'
    r'(?<![\w.$])(?<!\bfn )(?:\w+\s*::\s*)*(?P<maybe>(?:check|verify|expect|ensure|validate|compile_fail)\w*)\s*(?:!\s*[(\[{]|\()')
# What says "none of the others may happen": the condition in front of it is the check
FAILS = re.compile(r'(?:panic|unreachable|bail)\s*!|return\s+Err\b')
ONE_VALUE = re.compile(r'(?:^|_)(?:eq|equal\w*|same|none|snapshot|matches|match|approx|close|near|json|include|contains)(?:_|$)|_eq$|^eq')
ANY_VALUE = re.compile(r'(?:^|_)(?:ne|not|some|ok|err|error|gt|ge|lt|le|true|false)(?:_|$)|(?:^|_)(?:greater|less)')
JUST_SOMETHING = re.compile(r'\s*!?\s*[^{}|]*(?:\.\s*is_(?:some|ok|err)\s*\(\s*\))\s*|\s*!\s*[^{}|]*\.\s*is_(?:empty|none)\s*\(\s*\)\s*')
JUST_ONE = re.compile(r'\s*!?\s*[^{}|]*\.\s*is_(?:none|empty)\s*\(\s*\)\s*')
# How long something may take is no value of the code
TIME = re.compile(r'\b(?:now|elapsed)\s*\(\s*\)')
NEAR = re.compile(r'\babs\s*\(\s*\)\s*<=?')
ANYTHING = re.compile(r'(?:(?:\w+\s*::\s*)*(?:Ok|Err|Some)\s*\(\s*(?:_\w*|\.\.)\s*\)|\s*\|\s*)+')
EXPECTED = re.compile(r'\blet\s+(?:\w*(?:expected|wanted|golden)\w*|want)\s*(?::[^=;]+)?=[^;]*;')
# (0..).zip(list) has a number for every value
ZIPPED = re.compile(r'(?P<loop>\bfor\b[^;{}]*)?(?<!\.\.\))\.\s*zip\s*\((?!\s*\w*\s*\.\.\s*\))')
SIZE = re.compile(r'\.\s*(?:len|count)\s*\(\s*\)|\.\s*eq\s*\(')
PART = re.compile(r'(.+?)\.(len|count|is_\w+|as_secs|as_millis|as_micros|floor|ceil|round|trunc|kind|first|last|to_(?:ascii_)?(?:lower|upper)case)\(\)')
BRANCH = re.compile(r'\b(?:if|match)\b')
ARROW = re.compile(r'[(){}\[\]]|=>')
LEAVE = re.compile(r'\breturn\s*(?:;|,|(?=\})|Ok\s*\(\s*(?:\(\s*\))?\s*\)|(?:\w+\s*::\s*)*(?:SUCCESS|passed\s*\(\s*\)))')
OPENS_FUNCTION = re.compile(r'(?:\|\s*(?:->[^{}|;]*)?|\basync(?:\s+move)?|\bfn\b[^{}]*)\s*$')
# Nobody hears of a failure in these when their result is dropped
APART = re.compile(r'(?:\blet\s+(?:mut\s+)?(?P<kept>\w+)\s*=\s*|[;{}]\s*)(?:\w+\s*::\s*)*(?:catch_unwind|spawn\w*)\s*(?:::\s*<[^()]{0,200}?>\s*)?(?=\()')
DROPPED = re.compile(r'\blet\s+_\s*=\s*(?=(?:\w+\s*::\s*)*(?P<name>\w+)\s*\()')
PANICS = re.compile(r'\b\w*assert\w*\s*[!(]|\b(?:panic|unreachable|todo|unimplemented)\s*!|\.\s*(?:unwrap|expect)(?:_err)?\s*\(')
TAKEN = re.compile(r'(?:\s*\.\s*await)?\s*(?:\.\s*(?!(?:ok|await)\b)\w+|\?)')


def switched_off(said):
    """Return what keeps a test with these attributes from running, or ""."""
    for one in said:
        predicate, one = conditional(one)
        on = holds(predicate, RUNNING) if predicate else True
        if on is False:
            continue
        if re.match(r'ignore\b', one):
            return "ignore" if on else f"only runs without cfg({predicate.strip()})"
        inside = called(one, "cfg")
        now = True if inside is None else holds(inside, RUNNING)
        if now is not True:
            inside = " ".join(inside.split())
            return f"only runs with cfg({inside})" if now is None else f"never runs with cfg({inside})"
    return ""


def list_of(masked, start, end, first):
    """Return where the list opens that a loop at this offset goes through, also when a value before the loop or a constant holds it, or None."""
    match = LIST.match(masked, start, end)
    if match and match["name"]:
        kept = re.compile(rf'\b(?:let\s+(?:mut\s+)?|const\s+|static\s+){match["name"]}\b\s*(?::[^=]*)?=\s*(?:&\s*)?(?:vec\s*!\s*)?(\[)')
        match = next(iter([*kept.finditer(masked, first, start)][-1:] or kept.finditer(masked)), None)
        return match.start(1) if match else None
    return match.start("list") if match else None


def rows_of(masked, body, end):
    """Return the number of values that the checks of a test go through in loops, or None."""
    count = None
    for match in LOOP.finditer(masked, body, end):
        opening = list_of(masked, match.end(), end, body)
        block = masked.find("{", closing(masked, opening) if opening is not None and opening >= match.end() else match.end())
        if opening is None or block < 0 or not any(kind != "weak" for _, kind in checks(masked, block, closing(masked, block))):
            continue
        last = closing(masked, opening)
        # [0; 16] and a list that grows later have a length that is not written out
        rows = elements(masked, opening + 1, last - 1) if ";" not in re.sub(r'\([^()]*\)|\{[^{}]*\}', "", masked[opening:last]) else None
        if rows:
            count = (count or 0) + rows
    return count


def attributes_of(masked, text):
    """Return {where something starts: the attributes in front of it}."""
    return {one.end: one for one in attributes(masked, text) if not one.inner}


def functions(text, masked):
    found, before, said = [], attributes_of(masked, text), attributes(masked, text)
    everywhere = switched_off([word for one in said if one.inner and "{" not in masked[:one.start] for word in one.said])
    modules = [(match.end(), closing(masked, match.end() - 1), match[1], switched_off(before[at].said) if (at := match.start()) in before else "") for match in MODULE.finditer(masked)]
    properties = [(match.end(), closing(masked, match.end() - 1)) for match in PROPERTIES.finditer(masked)]
    for match, opening, body, end in bodies(masked):
        if body is None:
            continue
        given = before.get(match.start())
        words = given.said if given else ()
        every = any(first < match.start() < last for first, last in properties)
        header = masked[match.start():body]
        start = given.start if given else match.start()
        if not every and not any(map(marks_test, words)):
            # x.push() does not call a function push() that takes no self
            found.append(Function("." * bool(METHOD.match(masked, opening)) + match["name"], start, body, end))
            continue
        # An attribute after a #[case] of rstest is about this case alone
        cases = [number for number, one in enumerate(words) if CASE.match(one)]
        own = words[:cases[0]] if cases and words[cases[0]].startswith("case") else words
        around = [module for module in modules if module[0] <= match.start() < module[1]]
        off = switched_off(own) or next((module[3] for module in reversed(around) if module[3]), "") or everywhere
        parameters = masked[opening:closing(masked, opening)]
        handed = [elements(masked, value.end(), closing(masked, value.end() - 1) - 1) for value in VALUES.finditer(masked, opening, opening + len(parameters))]
        table = bool(cases or handed or FILES.search(parameters))
        rows = prod([len(cases) or 1, *(one or 1 for one in handed)]) if table and not FILES.search(parameters) else None if table else rows_of(masked, body, end)
        rows_off = sum(any(re.match(r'ignore\b', one) for one in words[first + 1:last]) or bool(re.search(r'=>\s*(?:ignore|inconclusive)\b', words[first]))
                       for first, last in zip(cases, [*cases[1:], len(words)]))
        panics = next((conditional(one)[1] for one in words if re.match(r'should_panic\b', conditional(one)[1])), None)
        expected = re.search(r'\bexpected\b|=', panics) if panics else None
        compares, kind = (start, "exact" if expected else "loose") if panics else (None, "")
        if compares is None and any(CASE.match(one) and "=>" in one for one in words):
            compares, kind = start, "exact"
        elif compares is None and (every or re.search(r'->\s*(?:bool|(?:\w+\s*::\s*)*TestResult)\b', header)):
            compares, kind = body, ""
        elif compares is None and re.search(r'->[^{]*\bResult\b', header) and not re.search(r'\bOk\s*(?:::\s*<[^()]*>\s*)?\(\s*\(\s*\)\s*\)\s*\}?\s*$', masked[body:end]):
            compares, kind = body, "weak"
        # #[should_panic] is content with any failure, so the assertions in such a test no longer count
        flips = bool(panics) and (not expected or re.search(r'expected\s*=\s*"[^"]*\bassert', panics) is not None) and any(kind != "weak" for _, kind in checks(masked, body, end))
        found.append(Function(match["name"], start, body, end, test=True, off=off, rows=rows, rows_off=rows_off, table=table or rows is not None,
                              scope=".".join(module[2] for module in around), compares=compares, kind=kind, flips=flips, named=match.start()))
    for match in MACRO.finditer(masked):
        found.append(Function(match[1], match.start(), match.start(2), closing(masked, match.start(2))))
    return found


def first_argument(masked, opening):
    """Return the text up to the first comma in the brackets that open at an offset, and what stands behind it."""
    depth, end = 0, closing(masked, opening) - 1
    for match in re.compile(r'[(){}\[\],]').finditer(masked, opening + 1, end):
        depth += (match[0] in "({[") - (match[0] in ")}]")
        if match[0] == "," and not depth:
            return masked[opening + 1:match.start()], masked[match.end():end]
    return masked[opening + 1:end], ""


def outside(expression):
    """Return an expression without what stands in brackets."""
    out, depth = [], 0
    for character in expression:
        if character in ")}]":
            depth -= 1
        out.append(character if not depth else "")
        depth += character in "({["
    return "".join(out)


def kind_of(name, masked, opening):
    """Return how much an assertion says: "exact" for one value, "loose" for many of them, or ""."""
    name = name.partition("assert")[2].strip("_")
    asked, rest = first_argument(masked, opening)
    inside = re.match(r'\s*(!?)\s*(?:\w+\s*::\s*)*matches\s*!\s*(?=[(\[{])', asked)
    if inside:
        asked, rest = first_argument(masked, opening + 1 + inside.end())
        name = "" if inside[1] else "matches"
    if name == "matches":
        return "loose" if ANYTHING.fullmatch(rest.strip().rstrip(",").strip()) else "exact"
    if name:
        return "loose" if ANY_VALUE.search(name) else "exact" if ONE_VALUE.search(name) else ""
    if TIME.search(asked):
        return ""
    if inside or JUST_SOMETHING.fullmatch(asked):
        return "loose"
    if NEAR.search(asked) or JUST_ONE.fullmatch(asked):
        return "exact"
    top = outside(asked)
    return "loose" if re.search(r'!=|\|\||\s[<>]=?\s', top) else "exact" if "==" in top else ""


def checks(masked, first, last):
    """Return [(offset, "exact", "loose", "weak" or "")]. A weak one only counts in a test that has nothing else."""
    starts, found = every_check(masked)
    return [(offset, kind) for offset, kind, end in found[bisect_left(starts, first):bisect_left(starts, last)] if end <= last]


@lru_cache(maxsize=32)
def every_check(masked):
    """Return where the checks of a source start, and [(offset, how much it says, end)]."""
    starts, found = [], []
    for match in CHECK.finditer(masked):
        if match["macro"]:
            one = match.start("macro"), kind_of(match["macro"], masked, match.end())
        elif match["fail"] or match["error"]:
            offset = match.start("fail") if match["fail"] else match.start()
            before = masked[max(0, offset - 200):offset].rstrip()
            # let Some(x) = y else { panic!() } and unwrap_or_else(|| panic!()) say no more than expect()
            one = offset, "weak" if re.search(r'(?:(?<!\})\s+else\s*\{|\|\s*\{?)$', before) and not re.search(r'\}\s*else\s*\{$', before) else ""
        elif match["call"] or match["method"]:
            name = match["call"] or match["method"]
            one = match.start("call" if match["call"] else "method"), "exact" if re.search(r'_eq\b|_eq_|snapshot', name) else ""
        elif match["maybe"] and re.search(r'\blet\s+_\s*=\s*$', masked[max(0, match.start() - 40):match.start()]):
            continue
        else:
            one = match.start("maybe") if match["maybe"] else match.start(), "weak"
        starts.append(match.start())
        found.append((*one, match.end()))
    return starts, found


def expectations(body):
    """Return the text of every assertion, however many lines it has, and of the local values that say what is expected."""
    masked = mask(body)
    return ["".join(body[match.start():match.end()].split()) for match in EXPECTED.finditer(masked)] + ["".join(body[match.start():closing(masked, match.end())].split()).replace(",)", ")") for match in CHECK.finditer(masked) if match["macro"]]


def cut_short(masked):
    """Count the comparisons of two lists value by value that end with the shorter one, while nothing asks for their length."""
    count, asserted = 0, [(match.end(), closing(masked, match.end())) for match in CHECK.finditer(masked) if match["macro"]] if ZIPPED.search(masked) else []
    for match in ZIPPED.finditer(masked):
        opening = masked.find("{", closing(masked, match.end() - 1)) if match["loop"] else match.end() - 1
        end = closing(masked, opening) if match["loop"] else masked.find(";", opening)
        count += any(first < match.start() < last for first, last in asserted) or opening >= 0 and any(kind != "weak" for _, kind in checks(masked, opening if match["loop"] else match.start(), end if end >= 0 else len(masked)))
    return 0 if any(SIZE.search(masked, first, last) for first, last in asserted) else count


def halves(masked, text, arguments):
    """Return [(one side, the other, how)] of the comparisons that only look at a part of both sides, like as_secs(), with how "" for the others."""
    found = []
    for match in CHECK.finditer(masked):
        if match["macro"] and match["macro"].endswith("assert_eq"):
            sides = ["".join(said.split()) for _, said in arguments(masked, text, match.end())[0][:2]]
            parts = [PART.fullmatch(side) for side in sides]
            alike = len(parts) == 2 and all(parts) and parts[0][2] == parts[1][2]
            found.append((frozenset(part[1] for part in parts), parts[0][2]) if alike else (frozenset(sides), ""))
    return found


def block_after(masked, start):
    """Return where the block behind a condition or the arms of a match open, or None."""
    for match in re.compile(r'[(\[{;})\]]').finditer(masked, start):
        if match.start() < start:
            continue
        if match[0] in "([":
            start = closing(masked, match.start())
            continue
        return match.start() if match[0] == "{" else None
    return None


def arms(masked, opening):
    """Return the spans of what a match does in each of its arms."""
    found, depth, last = [], 0, closing(masked, opening) - 1
    at = opening + 1
    while match := ARROW.search(masked, at, last):
        at = match.end()
        if match[0] != "=>":
            at = closing(masked, match.start()) if match[0] in "([{" else at
            continue
        first = re.compile(r'\s*').match(masked, at).end()
        end = closing(masked, first) if masked[first:first + 1] == "{" else first
        while end < last and masked[first:first + 1] != "{" and masked[end] != ",":
            end = closing(masked, end) if masked[end] in "([{" else end + 1
        found.append((first, end))
        at = max(end, at)
    return found


def conditions(masked, offsets):
    """Return the offsets that a condition may keep from running; of all branches the one with the fewest counts as certain.

    if x != 3 { panic!() } is a comparison: a branch that fails the test needs no check, and what fails it always counts.
    """
    skipped, claimed, offsets = set(), set(), sorted(offsets)
    fails = {offset for offset in offsets if FAILS.match(masked, offset)}

    def within(first, end):
        return offsets[bisect_right(offsets, first - 1):bisect_right(offsets, end - 1)]

    for match in reversed(list(BRANCH.finditer(masked))):
        opening = block_after(masked, match.end())
        if opening is None or not within(opening, closing(masked, opening)) and match[0] == "match":
            continue
        if match[0] == "match":
            sides = arms(masked, opening)
        else:
            sides = [(opening, closing(masked, opening))]
            other = re.compile(r'\s*else\b\s*').match(masked, sides[0][1])
            end = other.end() if other else None
            while other and masked.startswith("if", end):
                end = block_after(masked, end)
                end = closing(masked, end) if end is not None else len(masked)
                further = re.compile(r'\s*else\b\s*').match(masked, end)
                if not further:
                    break
                end = further.end()
            sides.append((other.end(), closing(masked, end) if masked[end:end + 1] == "{" else end) if other else (0, 0))
        certain = []
        for first, end in sides:
            inside = within(first, end) if end else []
            ours = {offset for offset in inside if offset in fails and offset not in claimed}
            claimed |= ours
            if not ours:
                certain.append([offset for offset in inside if offset not in skipped])
        if certain:
            certain.remove(min(certain, key=len))
            skipped.update(offset for side in certain for offset in side)
    return skipped


def leaves(masked, function, pairs, offsets):
    """Count the returns that end a test, and not a closure in it, before its last check without failing it."""
    count, last = 0, max(offsets, default=function.body)
    for match in LEAVE.finditer(masked, function.body, max(last, function.body)):
        around = [first for first, end in pairs.items() if function.body < first < match.start() < end]
        count += not any(OPENS_FUNCTION.search(masked, max(function.body, first - 200), first) for first in around)
    return count


def unheard(masked, first, last, offsets):
    """Return the spans of code with checks whose failure nobody hears of: in a thread that is not waited for, or caught and dropped."""
    found = []
    for match in APART.finditer(masked, first, last):
        end = closing(masked, match.end())
        if match["kept"] and re.search(rf'\b{match["kept"]}\b', masked[end:last]):
            continue
        if not TAKEN.match(masked, end) and re.compile(r'(?:\s*\.\s*(?:await|ok\s*\(\s*\)))*\s*;').match(masked, end) and any(match.end() < offset < end for offset in offsets):
            found.append((match.end(), end))
    for match in DROPPED.finditer(masked, first, last):
        # let _ = validate(x): what a helper hands back as an Err is lost, while an assertion in it would still be heard
        end, inside = closing(masked, masked.find("(", match.end("name"))), body_of(masked, match["name"])
        if inside and any(match.start() < offset < end for offset in offsets) and not PANICS.search(inside) and re.compile(r'(?:\s*\.\s*(?:await\b|ok\s*\(\s*\)))*\s*;').match(masked, end):
            found.append((match.start(), end))
    return found


def body_of(masked, name):
    """Return the code of the only function of this name, or ""."""
    found = re.findall(rf'\bfn\s+{name}\b', masked)
    match = re.search(rf'\bfn\s+{name}\b[^{{;]*(?=\{{)', masked) if len(found) == 1 else None
    return masked[match.end():closing(masked, match.end())] if match else ""


RUST = Language(
    mask, functions, checks,
    skips=re.compile(r'\bprop_assume\s*!|\bTestResult\s*::\s*discard\b'),
    always_true=re.compile(r'\bassert\s*!\s*\(\s*(?:true|!\s*false)\s*[,)]|\bassert_eq\s*!\s*\(\s*(?:&\s*)?(\w+)\s*,\s*(?:&\s*)?\1\s*[,)]|\bassert\s*!\s*\(\s*(\w+)\s*==\s*\2\s*[,)]'),
    expects_failure=NEVER, conditional=conditions, leaving=leaves, catches=unheard,
    call=re.compile(r'(?:(?<![\w$.])(?<!\bfn )|(?=\.))(\.?\w+)\s*(?:!\s*[(\[{]|(?:::\s*<[^()\n]{0,200}?>\s*)?\()'))
