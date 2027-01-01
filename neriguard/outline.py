"""Read the tests of JavaScript, TypeScript, Go, Swift and Rust sources from their outline.

These readers know less than the ones for Kotlin, Java and Python: they follow helpers of the same file, but not
values, types or imports. docs/limits.md lists what that means.
"""

from bisect import bisect_right
from collections import Counter, defaultdict
from math import prod
import re

from . import rust
from .case import Case, reached, through_helpers
from .language import Function, Language, blank, closing, elements, suffix
from .rust_tests import RUST
from .source import mask, match_braces


SCRIPT = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
TOKEN = re.compile(r'//|/\*|["\'`{}/]')
BEFORE_REGEX = re.compile(r'(?:^|[(,=:\[!&|?{};+\-*%~^<>\n]|\b(?:return|typeof|case|in|of|delete|void|throw|new|do|else|yield|await))\s*$')
REGEX_LITERAL = re.compile(r'/(?![/*])(?:[^\\/\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*')
NAMED_BEFORE = re.compile(r'\b(\w++)\s*+$')

SCRIPT_TEST = re.compile(r'(?<![\w.$])(?P<word>[xf]?(?:it|test|specify)|[xf]?describe|[xf]?context|suite)(?P<parts>(?:\s*\.\s*\w+)*)\s*(?=[(`<])')
SCRIPT_GROUPS = ("describe", "context", "suite")
SCRIPT_OFF = ("skip", "todo", "fixme", "failing", "fails", "fail", "skipIf", "runIf")
SCRIPT_FUNCTION = re.compile(
    r'\bfunction\s*\*?\s*(?P<a>[\w$]+)\s*(?:<[^>()]*>)?\s*\(|\b(?:const|let|var)\s+(?P<b>[\w$]+)\s*(?::[^=\n]{1,300}+)?=\s*(?:async\s*)?(?=\(|function\b|[\w$]+\s*=>)')
SCRIPT_CHECK = re.compile(
    r'(?<![\w.$])(?P<expect>expect(?:TypeOf)?(?:\s*\.\s*(?:soft|poll))?)\s*(?:<[^>()]*>)?\s*\(|(?<![\w.$])assert(?:\s*\.\s*(?P<assert>\w+))*\s*\(|'
    r'(?<![\w$])(?:t|tap)\s*\.\s*(?P<tap>is|not|deepEqual|notDeepEqual|like|true|false|truthy|falsy|assert|throws\w*|notThrows\w*|regex|snapshot|equal|same|ok|notOk|match|rejects|pass|fail)\s*\(|'
    r'\.\s*should\b(?:\s*\(\s*(?P<quoted>[\'"]))?|(?<![\w.$])(?:screen|page|within\([^()]*\))?\.?(?:findBy|findAllBy|getBy|getAllBy)\w+\s*\(|(?<![\w.$])waitFor\w*\s*\(|\bvi\s*\.\s*wait(?P<until>For|Until)\s*\(')
WAITS = re.compile(r'(?:wait|until|eventually|poll|retry)', re.IGNORECASE)
SCRIPT_CHAIN = re.compile(r'(?:\s*\.\s*\w+(?:\s*\((?=\s*\)\s*\.))?)+')
SCRIPT_EXACT = re.compile(r'(?:^|\.)(?:toBe|toEqual|toStrictEqual|toHaveBeenCalledWith|toHaveBeenLastCalledWith|toHaveBeenNthCalledWith|toHaveBeenCalledTimes|toThrow\w*|toBeNull|'
                          r'toHaveLength|toHaveText|toHaveTextContent|toHaveValue|toMatchInlineSnapshot|equal|eql|eq|equals|null|undefined|throw|throws)$')
SCRIPT_LOOSE = re.compile(r'(?:^|\.)(?:toBeTruthy|toBeDefined|toBeGreaterThan\w*|toBeLessThan\w*|exist|ok|truthy|toBeInstanceOf|an?|toHaveBeenCalled)$')
ASSERT_EXACT = re.compile(r'(?:deep|strict|deepStrict)?[eE]qual$|throws$|rejects$|is$|deepEqual$|same$')
ASSERT_LOOSE = re.compile(r'(?:not\w*|ok|truthy|exists|isDefined|isOk|isNotNull)$')

GO_TEST = re.compile(r'^func\s+(?P<name>(?:Test|Fuzz|Example)\w*)\s*\(', re.MULTILINE)
# An example only runs when it says what it prints
GO_OUTPUT = re.compile(r'//\s*(?:unordered )?output:', re.IGNORECASE)
GO_FUNCTION = re.compile(r'^func\s+(?:\([^)\n]*\)\s*)?(\w+)\s*(?:\[[^\]\n]*\])?\s*\(', re.MULTILINE)
GO_CHECK = re.compile(r'(?<![\w.])(?:\w*[tTbB]|testing)\.(?P<fail>Error|Errorf|Fatal|Fatalf|Fail|FailNow)\s*\(|(?<![\w.])(?:assert|require|is|must|qt|gomega|Expect)\b(?:\.(?P<name>\w+))?\s*(?:\[[^\]\n]*\])?\(')
GO_EXACT = re.compile(r'^(?:Equal\w*|Exactly|EqualValues|JSONEq|ErrorIs|EqualError|Nil|Same|Empty|Panics\w*|Len|ElementsMatch)$')
GO_LOOSE = re.compile(r'^(?:Not\w+|Greater\w*|Less\w*|Positive|IsType|Implements)$')
GO_TABLE = re.compile(r'(?:\[\s*\]|\bmap\[[^\]\n]+\]|\[\.\.\.\])\s*(?:struct\s*(?=\{)|\*?[\w.]+\s*(?=\{))')

SWIFT_FUNCTION = re.compile(r'\bfunc\s+(`[^`\n]+`|\w+)\s*(?:<[^>()]*>)?\s*\(')
SWIFT_TYPE = re.compile(r'\b(?:class|struct|actor|extension|enum)\s+(?!func\b|var\b|let\b)(\w+)[^{};]*\{')
SWIFT_TEST = re.compile(r'@Test\b')
SWIFT_CHECK = re.compile(r'\b(?P<name>XCTAssert\w*|XCTFail|XCTUnwrap)\s*\(|#(?P<macro>expect|require)\s*\(|\bIssue\s*\.\s*record\s*\(')
SWIFT_EXACT = re.compile(r'^XCTAssert(?:Equal|Identical|Nil|ThrowsError)$')
SWIFT_LOOSE = re.compile(r'^XCTAssert(?:NotNil|NotEqual|NotIdentical|GreaterThan\w*|LessThan\w*)$')

DECLARED = {
    ".go": re.compile(r'^(?:func\s+(?:\([^)\n]*\)\s*)?|type\s+|var\s+|const\s+)(\w{4,})', re.MULTILINE),
    ".swift": re.compile(r'\b(?:func|class|struct|enum|protocol|actor|let|var|typealias)\s+(\w{4,})'),
}
SCRIPT_DECLARED = re.compile(r'^\s{0,4}(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:async\s+)?(?:abstract\s+)?(?:function\s*\*?|class|const|let|var|interface|type|enum)\s+([\w$]{4,})', re.MULTILINE)


def mask_script(text, script=True):
    """Blank comments, strings, templates and regular expressions; keep every offset and line.

    With script=False a backtick opens a raw string without templates, as in Go.
    """
    out, index, size = [], 0, len(text)
    # One entry per open template; it counts the braces that are open inside its ${...}
    templates = []

    def template(start):
        """Return (end, whether a ${ follows) of the template text from start on."""
        cursor = start
        while cursor < size:
            if text[cursor] == "\\" and script:
                cursor += 2
            elif text[cursor] == "`":
                return cursor + 1, False
            elif script and text.startswith("${", cursor):
                return cursor + 2, True
            else:
                cursor += 1
        return size, False

    while index < size:
        match = TOKEN.search(text, index)
        if match is None:
            out.append(text[index:])
            break
        out.append(text[index:match.start()])
        token, index = match[0], match.start()
        if token == "//":
            end = text.find("\n", index)
            end = size if end < 0 else end
            out.append(" " * (end - index))
        elif token == "/*":
            end = text.find("*/", index + 2)
            end = size if end < 0 else end + 2
            out.append(blank(text[index:end], " "))
        elif token == "/":
            literal = REGEX_LITERAL.match(text, index) if script and BEFORE_REGEX.search("".join(out[-3:])[-40:]) else None
            end = literal.end() if literal else index + 1
            out.append("/" + blank(text[index + 1:end - 1]) + "/" if literal else "/")
        elif token in "\"'":
            end = index + 1
            while end < size and text[end] not in (token, "\n"):
                end += 2 if text[end] == "\\" else 1
            end = min(end, size)
            closed = text[end:end + 1] == token
            out.append(token + blank(text[index + 1:end]) + token * closed)
            end += closed
        elif token == "`":
            end, code = template(index + 1)
            out.append("`" + blank(text[index + 1:end - 1]) + (" " if code else "`" if end > index + 1 else ""))
            if code:
                templates.append(0)
        elif token == "{":
            if templates:
                templates[-1] += 1
            out.append(token)
            end = index + 1
        elif templates and templates[-1] == 0:
            # The end of ${...}: the template goes on. A space on both sides keeps the names in it whole
            end, code = template(index + 1)
            out.append(" " + blank(text[index + 1:end - 1]) + ((" " if code else "`") if end > index + 1 else ""))
            if not code:
                templates.pop()
        else:
            if templates:
                templates[-1] -= 1
            out.append(token)
            end = index + 1
        index = end
    return "".join(out)[:size]


def conditions(masked, checks, block=re.compile(r'\bif\b')):
    """Return the offsets among checks that a condition may keep from running; of two sides the shorter one counts as certain."""
    skipped = set()

    def body(start):
        """Return the span of the statement that follows a condition, or None."""
        while start < len(masked) and masked[start].isspace():
            start += 1
        if masked[start:start + 1] == "{":
            return start, closing(masked, start)
        end = re.compile(r'[;\n]').search(masked, start)
        return start, end.end() if end else len(masked)

    for match in reversed(list(block.finditer(masked))):
        cursor = match.end()
        while cursor < len(masked) and masked[cursor] in " \t\n":
            cursor += 1
        if masked[cursor:cursor + 1] == "(":
            first = body(closing(masked, cursor))
        else:
            # Swift: the condition ends where the block starts
            opening = masked.find("{", cursor)
            if opening < 0:
                continue
            first = opening, closing(masked, opening)
        other = re.compile(r'\s*else\b').match(masked, first[1])
        sides = [first, body(other.end())] if other else [first]
        certain = [[offset for offset in checks if side[0] <= offset < side[1] and offset not in skipped] for side in sides]
        if len(sides) == 1:
            skipped.update(certain[0])
        else:
            skipped.update(max(certain, key=len))
    return skipped


def literal(text, masked, start):
    """Return the text of the string that starts at or after start, or the source of the expression there."""
    while start < len(text) and text[start].isspace():
        start += 1
    quote = text[start:start + 1]
    if quote and quote in "\"'`":
        end = masked.find(quote, start + 1)
        return text[start + 1:end if end > 0 else len(text)]
    end = re.compile(r'[,)\n]').search(masked, start)
    return " ".join(text[start:end.start() if end else len(text)].split())


def without_comments(text):
    masked = mask_script(text)
    return "".join(" " if shown == " " else character for character, shown in zip(text, masked))


def handed_on(masked, start, end, name, code):
    """Whether what looks like a test is a runner that the file made for itself: function test(name, run) { ... }, run() in it, or const host = (name, run) => test(name, run)."""
    if re.compile(r'\bfunction\s*\*?\s*$').search(masked, max(0, start - 20), start):
        return True
    given = None if code and SCRIPT_CHECK.search(masked, start, end) else re.compile(r'(?:\bfunction\s*[\w$]*\s*|=\s*(?:async\s*)?)\(([^()]*)\)[^()]*$').search(masked, max(0, start - 300), start)
    return given is not None and re.search(rf'(?<![\w$]){re.escape(name)}(?![\w$])', given[1]) is not None


def script_functions(text, masked):
    found, groups = [], []
    for match in SCRIPT_TEST.finditer(masked):
        word, parts = match["word"], re.findall(r'\w+', match["parts"])
        kind = word.lstrip("xf") if word not in ("fit", "fdescribe", "fcontext") else word[1:]
        cursor, rows, table = match.end(), None, "each" in parts or "for" in parts
        if masked[cursor] == "<":
            cursor = masked.find("(", cursor)
            if cursor < 0:
                continue
        if table:
            if masked[cursor] == "`":
                # A table in a template: one row per line below its heading
                end = masked.find("`", cursor + 1) + 1
                rows = max(0, len([line for line in text[cursor + 1:end - 1].splitlines() if line.strip()]) - 1)
            else:
                end = closing(masked, cursor)
                first = cursor + 1 + len(masked[cursor + 1:end]) - len(masked[cursor + 1:end].lstrip())
                rows = elements(masked, first + 1, closing(masked, first) - 1) if masked[first:first + 1] == "[" else None
            cursor = end
            while cursor < len(masked) and masked[cursor].isspace():
                cursor += 1
        elif {"skipIf", "runIf"} & set(parts) and masked[cursor] == "(":
            cursor = closing(masked, cursor)
        if masked[cursor:cursor + 1] != "(":
            continue
        end = closing(masked, cursor)
        name = literal(text, masked, cursor + 1)
        off = next((part for part in parts if part in SCRIPT_OFF), "") or (word if word.startswith("x") else "")
        if kind in SCRIPT_GROUPS:
            groups.append((cursor, end, name, off, rows, table))
            continue
        # test("name") with nothing to run is a plan, not a test; test.describe and test.use are no tests either
        if set(parts) - {"each", "for", "only", "concurrent", "serial", "sequential", "failing", "fails", "slow", *SCRIPT_OFF}:
            if parts[0] == "describe":
                groups.append((cursor, end, name, off, rows, table))
            continue
        around = [group for group in groups if group[0] < match.start() < group[1]]
        title = " > ".join([group[2] for group in around] + [name])
        code = re.compile(r'=>|\bfunction\b').search(masked, cursor, end)
        if not masked[cursor + 1:end - 1].strip() or handed_on(masked, match.start(), end, name, code):
            continue
        given = None if code else re.compile(r',\s*([\w$]+)\s*,?\s*\)').search(masked, cursor, end)
        off = off or next((group[3] for group in around if group[3]), "") or ("" if code or "," in masked[cursor:end] else "todo")
        # Every row of describe.each runs all tests in it; a table that is kept in a variable has an unknown number of rows, but none stays none
        tables = [count for count, one in ((rows, table), *(group[4:] for group in around)) if one]
        rows = 0 if 0 in tables else None if None in tables or not tables else prod(tables)
        found.append(Function(title, match.start(), code.end() if code else cursor + 1, end - 1, test=True, off=off, rows=rows, table=bool(tables), runs=given[1] if given and given.end() == end else ""))
    for match in SCRIPT_FUNCTION.finditer(masked):
        name = match["a"] or match["b"]
        cursor = match.end() - 1 if match["a"] else match.end()
        # x => ... has no parentheses around its parameter
        single = None if match["a"] else re.compile(r'[\w$]+\s*(?==>)').match(masked, cursor)
        opening = masked.find("(", cursor)
        after = single.end() if single else closing(masked, opening) if opening >= 0 else cursor
        if opening == cursor and not match["a"] and not re.compile(r'\s*(?::[^;]{1,300}?)?=>').match(masked, after):
            # const total = (a + b) * 2
            continue
        brace = re.compile(r'[^;{}]*?(=>\s*)?\{').match(masked, after)
        arrow = re.compile(r'(?:[^;{}=]*?)=>(?!\s*\{)\s*').match(masked, cursor)
        if arrow and not match["a"] and (not brace or arrow.end() < brace.end()):
            end = re.compile(r'[;\n]').search(masked, closing(masked, masked.find("(", arrow.end())) if "(" in masked[arrow.end():arrow.end() + 200] else arrow.end())
            first, end = arrow.end(), end.end() if end else len(masked)
        elif brace:
            first, end = brace.end() - 1, closing(masked, brace.end() - 1)
        else:
            continue
        # until(() => page.includes("x")) throws when its time is over, and not only when it gets something that it cannot call
        thrown = WAITS.match(name) and re.compile(r'\bthrow\b').search(masked, first, end)
        given = re.compile(r'[\w$]+').search(masked, single.start() if single else opening, after) if thrown else None
        asked = given and re.compile(rf'(?<!typeof )(?<![\w.$]){re.escape(given[0])}\b').search(masked, first, end)
        thrown = re.compile(r'\bthrow\b').search(masked, asked.end() if asked else end, end) if given else thrown
        found.append(Function(name, match.start(), first, end, compares=thrown.start() if thrown else None, kind=""))
    return found


def go_functions(text, masked):
    found = []
    ignored = re.search(r'^//go:build\s+.*\b(?:ignore|never|disabled?|skip\w*)\b', text.split("package ", 1)[0], re.MULTILINE)
    for match in GO_FUNCTION.finditer(masked):
        end_of_parameters = closing(masked, match.end() - 1)
        brace = masked.find("{", end_of_parameters)
        if brace < 0 or "\nfunc " in masked[end_of_parameters:brace]:
            continue
        end = closing(masked, brace)
        test = bool(GO_TEST.match(masked, match.start())) and not match[1] == "TestMain"
        printed = GO_OUTPUT.search(text, brace, end) if match[1].startswith("Example") else None
        test = test and (printed is not None or not match[1].startswith("Example"))
        rows, tables = None, False
        if test:
            for table in GO_TABLE.finditer(masked, brace, end):
                # Only what a loop goes through is a table; other slices are values that the test uses or expects
                before = masked[max(brace, table.start() - 200):table.start()]
                kept = re.search(r'\b(\w++)\s*+:?=\s*+$', before)
                if not re.search(r'\brange\s*$', before) and not (kept and re.search(rf'\brange\s+{kept[1]}\b', masked[table.end():end])):
                    continue
                tables = True
                # A table that grows before the loop has more rows than it starts with
                if kept and re.search(rf'\b{kept[1]}\s*(?:=(?!=)|\[[^\]\n]*\]\s*=(?!=))', masked[table.end():end]):
                    rows = None
                    break
                opening = table.end()
                if table[0].rstrip().endswith("struct"):
                    opening = closing(masked, opening)
                    while masked[opening:opening + 1].isspace():
                        opening += 1
                if masked[opening:opening + 1] == "{":
                    rows = (rows or 0) + (elements(masked, opening + 1, closing(masked, opening) - 1) or 0)
        # A skip at the top of the body that no condition guards switches the test off
        first = re.compile(r'\s*\w*[tT]\.Skip(?:f|Now)?\s*\(').match(masked, brace + 1)
        found.append(Function(match[1], match.start(), brace, end, test=test, rows=rows, table=tables, off=("go:build" if ignored else "Skip" if first else "") if test else "",
                              compares=printed.start() if printed else None))
    return found


def swift_functions(text, masked):
    found = []
    types = [(match.end() - 1, closing(masked, match.end() - 1), match[1]) for match in SWIFT_TYPE.finditer(masked)]
    for match in SWIFT_FUNCTION.finditer(masked):
        after = closing(masked, match.end() - 1)
        brace = re.compile(r'[^{};]*?\{').match(masked, after)
        if not brace:
            continue
        start = brace.end() - 1
        before = masked[max(masked.rfind("}", 0, match.start()), masked.rfind("{", 0, match.start()), masked.rfind(";", 0, match.start())) + 1:match.start()]
        name = text[match.start(1):match.end(1)].strip("`")
        macro = SWIFT_TEST.search(before)
        # The label in @Test("...") names the test for a reader; the function still tells them apart
        test = bool(macro) or name.startswith("test") and masked[match.end():after - 1].strip() == ""
        off = "disabled" if macro and re.search(r'\.\s*disabled\b', before) else ""
        if test and not off and re.compile(r'\{\s*throw\s+XCTSkip\b').match(masked, start):
            off = "XCTSkip"
        scope = ".".join(one for first, last, one in types if first < match.start() < last)
        found.append(Function(name, match.start(), start, closing(masked, start), test=test, off=off, scope=scope))
    return found


def script_checks(masked, first, last):
    """Return [(offset, "exact", "loose" or "")]; an expect() without a matcher checks nothing."""
    found = []
    for match in SCRIPT_CHECK.finditer(masked, first, last):
        if match["expect"]:
            chain = SCRIPT_CHAIN.match(masked, closing(masked, match.end() - 1))
            if not chain:
                continue
            name = re.sub(r'\s+|\(', "", chain[0]).strip(".")
            # expect(x).toBeDefined without () does nothing; expect(x).to.be.true does
            if re.search(r'(?:^|\.)to[A-Z]\w*$', name) and not re.compile(r'\s*[(<]').match(masked, chain.end()):
                continue
            negated = re.search(r'(?:^|\.)not\.', name + ".") is not None
            exact, loose = SCRIPT_EXACT.search(name), SCRIPT_LOOSE.search(name)
            found.append((match.start(), "loose" if negated or loose else "exact" if exact else ""))
        elif match["until"] == "For" and not re.compile(r'\bthrow\b').search(masked, match.end(), closing(masked, match.end() - 1)):
            # It is content with whatever its callback returns
            continue
        elif match["assert"] or match["tap"]:
            name = match["assert"] or match["tap"]
            found.append((match.start(), "loose" if ASSERT_LOOSE.match(name) else "exact" if ASSERT_EXACT.search(name) else ""))
        else:
            found.append((match.start(), ""))
    return found


def go_checks(masked, first, last):
    return [(match.start(), "" if match["fail"] or not match["name"] else "exact" if GO_EXACT.match(match["name"]) else
             "loose" if GO_LOOSE.match(match["name"]) else "") for match in GO_CHECK.finditer(masked, first, last)]


def swift_checks(masked, first, last):
    found = []
    for match in SWIFT_CHECK.finditer(masked, first, last):
        kind = ""
        if match["macro"]:
            inside = masked[match.end():closing(masked, match.end() - 1)]
            kind = "exact" if "==" in inside else "loose" if re.search(r'!=|[<>]=?\s|\.isEmpty\b', inside) else ""
        elif match["name"]:
            kind = "exact" if SWIFT_EXACT.match(match["name"]) else "loose" if SWIFT_LOOSE.match(match["name"]) else ""
        found.append((match.start(), kind))
    return found


TRY = re.compile(r'\btry\s*(?=\{)')
CATCH = re.compile(r'\s*catch\s*(?:\([^()]*\))?\s*(?=\{)')
BARE_RETURN = re.compile(r'\breturn\s*(?:;|\n|(?=\}))')
OPENS_FUNCTION = re.compile(r'(?:=>|\bfunction\b[^{}]*|\bfunc\b[^{}]*)\s*$')


def swallowed(masked, first, last, offsets):
    """Return the spans of the try blocks that hold a check and whose catch neither throws nor checks anything."""
    found = []
    for match in TRY.finditer(masked, first, last):
        end = closing(masked, match.end())
        handler = CATCH.match(masked, end)
        if handler and any(match.end() < offset < end for offset in offsets):
            stop = closing(masked, handler.end())
            if not any(handler.end() < offset < stop for offset in offsets) and not re.compile(
                    r'\bthrow\b|\bfail\s*\(|\b(?:done|reject)\s*\(\s*\w').search(masked, handler.end(), stop):
                found.append((match.end(), end))
    return found


def leaves(masked, function, pairs, offsets):
    """Count the bare returns that end a function itself, not an inner one, before its last check."""
    count, last = 0, max(offsets, default=function.body)
    for match in BARE_RETURN.finditer(masked, function.body, last):
        around = [first for first, end in pairs.items() if function.body < first < match.start() < end]
        count += not any(OPENS_FUNCTION.search(masked, max(function.body, first - 200), first) for first in around)
    return count


def certain_leaves(masked, function, pairs, offsets):
    """Count the returns of a Go test that end it before a check without asking for anything but the environment.

    if err != nil { t.Error(err); return } is how Go tests are written, so a return under another condition says nothing.
    """
    count = 0
    for match in BARE_RETURN.finditer(masked, function.body, function.end):
        first, end = max(((first, end) for first, end in pairs.items() if function.body < first < match.start() < end), default=(function.body, function.end))
        opens = first == function.body or OPENS_FUNCTION.search(masked, max(function.body, first - 200), first)
        asks = re.search(r'\bif\b[^\n{}]*\bos\.(?:Getenv|LookupEnv)\b[^\n{}]*$', masked[max(function.body, first - 200):first])
        count += any(match.end() <= offset < (end if opens else function.end) for offset in offsets) if opens or asks else 0
    return count


LANGUAGES = {
    **dict.fromkeys(SCRIPT, Language(
        mask_script, script_functions, script_checks,
        skips=re.compile(r'\b(?:this|ctx|context|t|test)\.(?:skip|pending)\s*\(|(?<![\w.])pending\s*\('),
        always_true=re.compile(r'\bexpect\s*\(\s*(true|false|\d+|\w+)\s*\)\s*\.\s*(?:toBe|toEqual|toStrictEqual)\s*\(\s*\1\s*\)|\bexpect\s*\(\s*true\s*\)\s*\.\s*toBeTruthy|'
                               r'\bassert(?:\.ok|\.isTrue)?\s*\(\s*true\s*[,)]|\bassert\.\w*[eE]qual\s*\(\s*(\w+)\s*,\s*\2\s*[,)]'),
        leaving=leaves, conditional=conditions, catches=swallowed)),
    ".go": Language(
        lambda text: mask_script(text, script=False), go_functions, go_checks,
        skips=re.compile(r'(?<![\w.])\w*[tT]\.Skip(?:f|Now)?\s*\('),
        always_true=re.compile(r'\b(?:assert|require)\.(?:True\s*\(\s*\w+\s*,\s*true|False\s*\(\s*\w+\s*,\s*false|Equal\s*\(\s*\w+\s*,\s*(\w+)\s*,\s*\1)\s*[,)]'),
        leaving=certain_leaves),
    ".swift": Language(
        lambda text: mask(text, templates=False), swift_functions, swift_checks,
        skips=re.compile(r'\bXCTSkip(?:If|Unless)?\s*\(|\.\s*enabled\s*\(\s*if\s*:'),
        always_true=re.compile(r'\bXCTAssert(?:True)?\s*\(\s*true\s*[,)]|\bXCTAssertEqual\s*\(\s*(\w+)\s*,\s*\1\s*[,)]|#expect\s*\(\s*(?:true\s*\)|(\w+)\s*==\s*\2\s*\))'),
        leaving=leaves, conditional=conditions, expects_failure=re.compile(r'\bXCTExpectFailure\b|\bwithKnownIssue\b')),
    ".rs": RUST,
}


def outline_cases(path, text):
    """Return the tests of a JavaScript, TypeScript, Go, Swift or Rust source; helpers of the same file count as checks."""
    language = LANGUAGES[suffix(path)]
    masked = language.mask(text)
    functions = sorted(language.functions(text, masked), key=lambda one: one.start)
    if not any(one.test for one in functions):
        return []
    pairs = match_braces(masked)
    starts = [0] + [match.end() for match in re.finditer(r'\n', masked)]
    helpers = {one.name for one in functions if not one.test}
    everything = [offset for offset, _ in language.checks(masked, 0, len(masked))]
    calls_at = [(match.start(), match[1]) for match in language.call.finditer(masked) if match[1] in helpers]
    guarded = language.conditional(masked, everything + [offset for offset, _ in calls_at])
    own, calls, always, signs, skips = defaultdict(Counter), {}, {}, defaultdict(Counter), Counter()
    # Checks whose failure comes out of a function, and the helpers that it calls where nothing catches a failure
    heard, passed, held = Counter(), {}, []
    for number, one in enumerate(functions):
        key = one.name if not one.test else (number, one.name)
        # What stands in a helper inside this one counts where that helper is called
        inner = [other for other in functions[number + 1:] if not other.test and one.body < other.start and other.end <= one.end]

        def mine(offset):
            return one.body <= offset < one.end and not any(other.start <= offset < other.end for other in inner)

        checks = [(offset, kind) for offset, kind in language.checks(masked, one.body, one.end) if mine(offset)] + [(one.compares, one.kind)] * (one.compares is not None)
        weak, checks = sum(kind == "weak" for _, kind in checks), [check for check in checks if check[1] != "weak"]
        called = [(offset, name) for offset, name in calls_at if mine(offset) and name != one.name] + [(one.body, one.runs)] * (one.runs in helpers)
        own[key] += Counter(checks=len(checks), weak=weak, sure=sum(offset not in guarded for offset, _ in checks),
                           loose=sum(kind == "loose" for _, kind in checks), exact=sum(kind == "exact" for _, kind in checks))
        calls.setdefault(key, []).extend(name for _, name in called)
        always.setdefault(key, []).extend(name for offset, name in called if offset not in guarded)
        held.append((key, one, [offset for offset, _ in checks], called))
    # Helpers that check something, also through others
    checking = {key for key, _, offsets, _ in held if offsets}
    while more := {key for key, names in calls.items() if key not in checking and not checking.isdisjoint(names)}:
        checking |= more
    for key, one, offsets, called in held:
        everywhere = offsets + [offset for offset, name in called if name in checking]
        source = masked[one.body:one.end]
        silent, expected = language.catches(masked, one.body, one.end, everywhere), len(language.expects_failure.findall(source)) + one.flips
        silent += [(one.body, one.end)] * bool(expected)
        heard[key] += sum(not any(first < offset < stop for first, stop in silent) for offset in offsets)
        passed.setdefault(key, []).extend(name for offset, name in called if not any(first < offset < stop for first, stop in silent))
        signs[key] += Counter(
            caught=len(silent) - bool(expected) + expected,
            leaves=language.leaving(masked, one, pairs, everywhere),
            always_true=len(language.always_true.findall(source)))
        skips[key] += len(language.skips.findall(source))
    totals = {kind: through_helpers({key: counts[kind] for key, counts in own.items()}, always if kind == "sure" else calls)
              for kind in ("checks", "sure", "loose", "exact", "weak")}
    heard = through_helpers({key: heard[key] for key in own}, passed)
    file = {name: signs[name] for name in helpers if name in signs}
    found = []
    for number, one in enumerate(functions):
        if not one.test:
            continue
        key = (number, one.name)
        counts = {kind: totals[kind][key] for kind in totals}
        # A Rust test without any assertion still fails when something in it panics
        if counts.pop("weak") and not counts["checks"]:
            counts = {"checks": 1, "sure": 1, "loose": 1, "exact": 0}
            heard[key] = 1
        run = frozenset(name for name in reached(calls[key], calls) if name in file)
        found.append(Case(
            name=one.name, path=path, line=bisect_right(starts, one.start if one.named is None else one.named), **counts, asserts=counts["checks"], checked=counts["checks"] > 0,
            off=one.off, rows=one.rows, rows_off=one.rows_off, table=one.table, head=text[one.start:one.body], scope=one.scope, hushed=counts["checks"] > 0 and not heard[key], assumptions=skips[key] + sum(skips[name] for name in run), body=text[one.body:one.end],
            signs=signs[key], file=file, helpers=run))
    return found


def runs_alone(path, text):
    """Return the names of tests and groups that a script marks with .only: the test runner then leaves out all others."""
    if suffix(path) not in SCRIPT:
        return []
    masked = mask_script(text)
    return [literal(text, masked, masked.find("(", match.end() - 1) + 1) for match in SCRIPT_TEST.finditer(masked)
            if "only" in re.findall(r'\w+', match["parts"]) or match["word"] in ("fit", "fdescribe", "fcontext")]


def declared_names(path, text):
    """Return the names that a source declares, without those inside functions: a local variable is no subject of a test."""
    ending = suffix(path)
    if ending == ".rs":
        return {name for name in rust.declared(text) if len(name) > 3}
    masked = LANGUAGES[ending].mask(text)
    local = bytearray(len(masked) + 1)
    for first, end in match_braces(masked).items() if ending in SCRIPT else [(one.body, one.end) for one in swift_functions(text, masked)] if ending == ".swift" else ():
        local[first:end] = b"\1" * (end - first)
    return {name for match in DECLARED.get(ending, SCRIPT_DECLARED).finditer(masked) for name in match.groups() if name and not local[match.end() - len(name)]}
