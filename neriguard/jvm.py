"""Read the tests of Kotlin and Java sources: what each one checks, and what keeps its checks from running."""

from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import takewhile
import re

from .case import Case, reached, through_helpers
from .source import FUN, IDENTIFIER, SCOPE, declaration, find_body, mask, match_braces


TEST = re.compile(r'@(?:org\.junit\.(?:jupiter\.api\.)?)?(?:Test|ParameterizedTest|RepeatedTest|TestFactory)\b')
SWITCHED_OFF = re.compile(r'@(?:org\.junit\.(?:jupiter\.api\.)?(?:condition\.)?)?(Ignore\w*|Disabled\w*|(?:Enabled|DisabledIn|EnabledIn)(?:If|On|For|Native)\w*)\b')
# Room's runMigrationsAndValidate compares the tables with the exported schema by itself
CHECK = re.compile(
    r'\b(?:assert\w*|coVerify\w*|verify\w*|confirmVerified|expect\w*|fail|throw\s+AssertionError|check|checkNotNull|require|requireNotNull|runMigrationsAndValidate)'
    r'\s*(?:<[^>()]*>)?\s*[({]|(?<=[\w)\]}"] )should(?:Be|NotBe|Throw|Contain|Have|Match|Start|End)\w*\b'
)
# These fail the test wherever they stand
FAILS = ("fail", "throw")
# Waiting for a state that has a timeout is a check as well
WAIT = re.compile(r'\b(?:await\w*|waitUntil\w*|waitFor\w*|withTimeout|throwOnFailure|receive)\s*(?:<[^>()]*>)?\s*[({]')
EXPECTED = re.compile(r'\bexpected\s*=')
ASSUME = re.compile(r'\bassum(?:e(?:True|False|NoException|NotNull|That)|ingThat)\s*\(')
# Functions that the test framework calls by itself
SET_UP = re.compile(r'@Before\w*|@Override\b|\boverride\s+(?:\w+\s+)*$')
ALWAYS_TRUE = re.compile(r'\bassert(?:True\s*\(\s*true|False\s*\(\s*false|Null\s*\(\s*null|Equals\s*\(\s*(\w+)\s*,\s*\1)\s*\)')
# Assertions that only say "there is something", "not this value" or "in this range" accept far more than one that names the expected value
LOOSE = re.compile(
    r'\bassert(?:NotNull|NotEquals|NotSame|IsNotNull)\s*\(|\bassertFalse\s*\([^\n]*(?:==|\.isNullOr\w+\(\)|\.isEmpty\(\)|\.isBlank\(\))|'
    r'\bassertTrue\s*\((?![^\n]*==)[^\n]*(?:\.isNotEmpty\(\)|\.isNotBlank\(\)|\s(?:[<>]=?|!=|!?is|\|\|)\s)|'
    r'\)\s*\.(?:isNotNull|isNotEmpty|isNotEqualTo|isNotSameAs|isNotBlank)\s*\('
)
EXACT = re.compile(r'\bassert(?:Equals|Same|ArrayEquals|ContentEquals|Throws\w*|FailsWith|Null|TextEquals|IterableEquals|LinesMatch)\s*(?:<[^>()]*>)?\s*[({]|'
                   r'\)\s*\.(?:isEqualTo|isSameAs|isSameInstanceAs|containsExactly\w*|isNull)\s*\(|(?<=[\w)\]}"] )should(?:Be|Throw)\b')
# A test that also catches the failed assertion is always green
FAILURES = r'(?:[\w.]*\.)?(?:AssertionError|AssertionFailedError|Throwable|Error)'
CAUGHT = re.compile(rf'\bcatch\s*\([^)]*?(\w+)\s*:\s*{FAILURES}\s*\)|\bcatch\s*\(\s*(?:final\s+)?(?:[\w.]+\s*\|\s*)*{FAILURES}\s*(?:\|\s*[\w.]+\s*)*\s(\w+)\s*\)')
RUN_CATCHING = re.compile(r'\brunCatching\s*(?=\{)')
# What happens to the result of runCatching: here the failure comes out again, or somebody looks at it
LOOKED_AT = re.compile(r'\s*\.\s*(?:getOrThrow|exceptionOrNull|isFailure|isSuccess|fold|also|let|onFailure\s*\{[^{}]*\b(?:throw|fail)\b)')
# Printing the failure is no way of looking at it
ONLY_LOGGED = re.compile(r'(?:\s*\??\.\s*(?:exceptionOrNull\s*\(\s*\)|onFailure|let|also))+\s*\{\s*(?:\w+\s*->)?\s*'
                         r'(?:(?:print\w*|\w+\.printStackTrace|(?:Log|log|logger|Timber)\.\w+)\s*\([^{}\n]*\)[\s;]*)*\}|'
                         r'\s*\.\s*exceptionOrNull\s*\(\s*\)\s*\??\.\s*printStackTrace\b')
# .onFailure { ... }.also { ... }.getOrThrow
CHAIN = re.compile(r'(?:\s*\??\.\s*\w+\s*(?:\([^()\n]*\))?\s*(?:\{[^{}]*\})?(?=\s*\??\.))*(?:\s*\.getOrThrow)?')
PRINTED = re.compile(r'\b(?:print\w*|(?:Log|log|logger|Timber)\.\w+)\s*\([^()\n]*$')
KEPT_RESULT = re.compile(r'\bva[lr]\s+(\w+)\s*(?::[^=\n]{1,300}+)?=\s*$|(?:\breturn|=|\()\s*$')
# When the condition does not hold, the assertion never runs
CONDITION = re.compile(r'\bif\s*(?=\()|\?\.(?:let|also|run|apply)\s*(?=\{)')
ELSE = re.compile(r'\s*\belse\b\s*')
SPACE = re.compile(r'\s*')
LEAVES = re.compile(r'\breturn(?:@(\w+))?\s*(?:[;}\n]|$)')
KEPT_LAMBDA = re.compile(r'\bva[lr]\s+(\w+)\s*(?::[^=\n]{1,300}+)?=\s*\{')
PASSED_ON = re.compile(r'::(\w+)\b(?!\s*\()')
WRITTEN_NAME = re.compile(r'fun\s+(?:<[^>]*>\s*)?`([^`\n]+)`')
CALL = re.compile(r'(?<![\w@])(\w+)\s*(?:<[^>()]*>)?\s*[({]')
# Parameters through which a helper receives code to run
TAKES_CODE = re.compile(r'->|\b(?:Runnable|Callable|Executable|ThrowingRunnable|ThrowingCallable|Supplier|Consumer|Function)\b')
DECLARED = re.compile(
    r'^ {0,8}(?:(?:public|private|internal|protected|open|final|abstract|sealed|data|enum|value|inline|suspend|'
    r'override|operator|infix|const|lateinit|tailrec|static)\s+)*'
    r'(?:class|interface|object|typealias|fun(?:\s+interface)?|val|var)\s+(?:<[^>]*>\s*)?(?:[\w<>?, *]+\.)?(\w{4,})',
    re.MULTILINE,
)
ENUM = re.compile(r'\benum\s+(?:class\s+)?\w+[^{;]*\{')
JAVA_METHOD = re.compile(
    r'^(?P<before>[ \t]*(?:@[\w.]+(?:\([^()\n]*\))?[ \t]*)*(?:(?:public|private|protected|static|final|synchronized|default)[ \t]+)*(?:<[^>\n]+>[ \t]*)?)'
    r'(?P<type>(?!return\b|new\b|else\b|throw\b|class\b|case\b)[A-Za-z][\w.]*(?:<[^()\n]*>)?(?:\[\])*)(?P<name>[ \t]+\w+[ \t]*\([^;{}]*\)\s*(?:throws\s[\w.,\s]+)?\{)', re.MULTILINE)
ANNOTATION = re.compile(r'@[\w.]+\s*\(')
ROWS = re.compile(r'@(?:CsvSource|ValueSource)\s*\(')
# Settings of such an annotation that are no rows
ROW_SETTINGS = re.compile(r'\b(?:nullValues|emptyValue|delimiter(?:String)?|quoteCharacter|maxCharsPerColumn)\s*=\s*'
                          r'(?:[\[{][^\]}]*[\]}]|"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|[\w.]+)')
SWITCH = re.compile(r'\s*(\w+)\s*:\s*Boolean\s*=\s*(true|false)\s*$')
INITIALIZER = re.compile(r'\binit\s*(?=\{)')
CONSTRUCTOR = re.compile(r'(?<!record )(?<!new )\b[A-Z]\w*\s*\([^(){}]*\)\s*(?:throws\s+[\w.,\s]+)?(?=\{)')


def readable(path, text):
    """Return the masked source. A Java method then looks like a Kotlin function, at the same offsets."""
    java = path.endswith(".java")
    masked = mask(text, templates=not java)
    if java:
        # The braces of @CsvSource({"1,2"}) are an array and must not look like the end of the code before the method
        for match in ANNOTATION.finditer(masked):
            end = closing(masked, match.end() - 1)
            masked = masked[:match.end()] + masked[match.end():end].replace("{", "[").replace("}", "]") + masked[end:]
        # The return type gives way to fun: Kotlin and Java then share one reader
        masked = JAVA_METHOD.sub(lambda match: match["before"] + ("fun" + " " * (len(match["type"]) - 3))[:max(3, len(match["type"]))] + match["name"]
                                 if len(match["type"]) >= 3 else match[0], masked)
    return masked


def rows_of(header_text):
    """Count the rows that parameter annotations write out; None when there are none or they cannot be counted."""
    total, masked = None, mask(header_text, templates=False)
    for match in ROWS.finditer(masked):
        first, last = match.end(), closing(masked, match.end() - 1) - 1
        # A row in a comment is none
        inside = ROW_SETTINGS.sub("", "".join(" " if shown == " " else character for character, shown in zip(header_text[first:last], masked[first:last])))
        block = re.search(r'"""(.*?)"""', inside, re.DOTALL)
        if block:
            count = sum(bool(line.strip()) and not line.lstrip().startswith("#") for line in block[1].splitlines())
        else:
            count = len(re.findall(r'"(?:[^"\\]|\\.)*"', inside)) or len(re.findall(r'(?<![\w.])-?\d[\w.]*', inside))
        if not count and not re.search(r'(?:^|[=(])\s*+(?:(?:arrayOf\s*\(\s*\)|\[\s*\]|\{\s*\})\s*+)?$', inside):
            return None
        total = (total or 0) + count
    return total


def declared_names(text, path=".kt"):
    """Return the names that a source declares, without those inside functions: a local variable is no subject of a test."""
    masked = readable(path, text)
    local = bytearray(len(masked) + 1)
    pairs = match_braces(masked)
    inside = [(body, end) for _, _, body, end in functions(masked, pairs)]
    inside += [(match.end(), pairs[match.end()]) for match in (CONSTRUCTOR if path.endswith(".java") else INITIALIZER).finditer(masked) if match.end() in pairs]
    for body, end in inside:
        local[body:end] = b"\1" * (end - body)
    constants = {name for match in ENUM.finditer(masked) if match.end() - 1 in pairs
                 for name in re.findall(r'(?:^|,)\s*(?:@\w+\s+)*(\w{4,})', masked[match.end():pairs[match.end() - 1]].split(";")[0])}
    return {match[1] for match in DECLARED.finditer(masked) if not local[match.start(1)]} | constants


def classes(masked, pairs):
    """Return [(start of the body, end, name)] for the classes of a source, from the outside in."""
    found = []
    for match in SCOPE.finditer(masked):
        name = IDENTIFIER.match(masked, match.end())
        kind, body = find_body(masked, name.end(), expression=False) if name else (None, 0)
        if kind == "block" and body in pairs:
            found.append((body, pairs[body], name[1].strip("`")))
    return found


def kept_for_later(handler, name):
    """Whether a catch block hands the failure on: it throws, or it puts it into something that is there after the block."""
    return re.search(rf'\bthrow\b|\badd\w*\s*\(\s*{name}\b', handler) or any(
        not local for local in re.findall(rf'(\b\w+[ \t]+)?\b\w+\s*(?::[^=\n]{{1,300}}+)?\+?=\s*{name}\b', handler))


def swallowing(masked, span, asserting, pairs, runs_code):
    """Return the spans of code whose failed assertions are caught. Whoever throws again, checks something or keeps the failure for later does not catch it.

    asserting holds the offsets of assertions and of helpers with some. In a helper that runs code for others (runs_code) any code may assert.
    """
    body, end = span
    opens = {last: first for first, last in pairs.items()}

    def asserts(first, last):
        return any(first < offset < last for offset in asserting)

    def tried(at):
        """Return the span of the try block that a catch belongs to; another catch may stand between them."""
        while True:
            last = len(masked[:at].rstrip()) - 1
            first = opens.get(last)
            if first is None:
                return body, end
            handler = re.search(r'\bcatch\s*\([^()]*\)\s*$', masked[max(body, first - 300):first])
            if not handler:
                return first, last
            at = max(body, first - 300) + handler.start()

    found = []
    for match in CAUGHT.finditer(masked, body, end):
        opening = masked.find("{", match.end())
        stop, name = closing(masked, opening), match[1] or match[2]
        kept = kept_for_later(masked[opening:stop], name) or asserts(opening, stop)
        if not kept and (runs_code or asserts(*tried(match.start()))):
            found.append(tried(match.start()))
    for match in RUN_CATCHING.finditer(masked, body, end):
        stop = closing(masked, match.end())
        kept = KEPT_RESULT.search(masked[max(body, match.start() - 200):match.start()])
        thrown = ".getOrThrow" in re.sub(r'\s+', "", CHAIN.match(masked, stop)[0])
        looked_at = thrown or not PRINTED.search(masked[max(body, match.start() - 60):match.start()]) and (
            LOOKED_AT.match(masked, stop) and not ONLY_LOGGED.match(masked, stop) or kept and (not kept[1] or re.search(rf'\b{kept[1]}\b', masked[stop:end])))
        if asserts(match.end(), stop) and not looked_at:
            found.append((match.end(), stop))
    return found


def line_of(starts, offset):
    return bisect_right(starts, offset)


def closing(masked, start):
    """Return the end of the bracket that opens at start."""
    depth = 0
    for match in re.compile(r'[(){}\[\]]').finditer(masked, start):
        depth += 1 if match[0] in "({[" else -1
        if depth <= 0:
            return match.end()
    return len(masked)


def conditional(masked, holding=()):
    """Return a flag for every offset: whether the code there may be skipped because a condition does not hold.

    When both sides of a condition check something, a test always runs the checks of one of them; the shorter side counts.
    holding are the offsets of conditions that hold.
    """
    def statement(start):
        if masked[start:start + 1] == "{":
            return closing(masked, start)
        while start < len(masked) and masked[start] not in "\n;})":
            # if (known) assertTrue(x) else assertFalse(x) stands on one line
            if masked.startswith("else", start) and not masked[start - 1].isalnum() and not masked[start + 4:start + 5].isalnum():
                break
            start = closing(masked, start) if masked[start] in "({[" else start + 1
        return start

    skipped, ends = bytearray(len(masked) + 1), {}
    checks = [match.start() for match in CHECK.finditer(masked)]

    def certain(span):
        return sum(not skipped[offset] for offset in checks[bisect_left(checks, span[0]):bisect_left(checks, span[1])])

    # From the inside out: when an outer condition compares its sides, the inner ones are done
    for match in reversed(list(CONDITION.finditer(masked))):
        if masked[match.end()] == "{":
            sides = [(match.end(), closing(masked, match.end()))]
        else:
            start = SPACE.match(masked, closing(masked, match.end())).end()
            sides = [(start, statement(start))]
            other = ELSE.match(masked, sides[0][1])
            if other:
                sides.append((other.end(), ends.get(other.end()) or statement(other.end())))
        ends[match.start()] = sides[-1][1]
        if match.start() in holding:
            if len(sides) == 1:
                continue
            sides = sides[1:]
        start, end = max(sides, key=certain)
        skipped[start:end] = b"\1" * (end - start)
    return skipped


def split(masked, opening):
    """Return the arguments or parameters in the brackets that open here."""
    found, depth, first = [], 0, opening + 1
    for match in re.compile(r'[(){}\[\],]').finditer(masked, opening):
        depth += {",": 0}.get(match[0], 1 if match[0] in "({[" else -1)
        if depth == 0 or match[0] == "," and depth == 1:
            found.append(masked[first:match.start()])
            first = match.end()
        if depth == 0:
            break
    return [one for one in found if one.strip()]


def defaults(masked, bodies):
    """Return ({function: {parameter: its place}}, the offsets of conditions that hold unless a call sets such a parameter).

    fun check(value: Int, relaxed: Boolean = false) { if (!relaxed) assertEquals(2, value) } still checks for everybody who does not say relaxed = true.
    """
    found, holding = {}, set()
    for start, name, body, end in bodies:
        opening = masked.find("(", start, body)
        if "Boolean" not in masked[start:body] or opening < 0:
            continue
        for place, said in enumerate(split(masked, opening)):
            match = SWITCH.match(said)
            for condition in CONDITION.finditer(masked, body, end) if match else ():
                stop = closing(masked, condition.end())
                if masked[condition.end() + 1:stop - 1].replace(" ", "") == ("" if match[2] == "true" else "!") + match[1]:
                    holding.add(condition.start())
                    found.setdefault(name, {})[match[1]] = place
    return found, holding


def sets(masked, offset, parameters):
    """Whether a call hands over a value for one of these parameters."""
    opening = CALL.match(masked, offset).end() - 1
    given = split(masked, opening) if masked[opening] == "(" else []
    named = [match[1] if match else None for match in (re.match(r'\s*(\w+)\s*=(?!=)', one) for one in given)]
    return any(name in named or named[place:place + 1] == [None] for name, place in parameters.items())


def written(pattern, masked, start, end, known):
    """Return the matches of a pattern except for calls of functions in the same file: what those do is counted, not their name."""
    return [match for match in pattern.finditer(masked, start, end) if re.match(r'\w+', match[0])[0] not in known]


# Marks a helper that is called with another value for a parameter than the one that its checks need
OTHERWISE = "\0"


def counted(masked, body, end, skipped, known, switches=()):
    """Return the checks that a body has itself, and the names that it calls and that it calls in any case."""
    source, checks = masked[body:end], written(CHECK, masked, body, end, known)
    # require and check mostly validate what helper code receives; they are not assertions of the test
    asserts = [match.start() for match in checks if not match[0].startswith(("require", "check"))]
    # if (a != b) fail(...) is one assertion together with its condition, so fail never counts as conditional
    sure = sum(match[0].startswith(FAILS) or not skipped[match.start()] for match in checks if match.start() in set(asserts))
    calls = [(match[1], match.start()) for match in CALL.finditer(masked, body, end)]
    return {"checks": len(checks), "asserts": len(asserts), "sure": sure, "loose": len(LOOSE.findall(source)),
            "exact": len(EXACT.findall(source))}, [name for name, _ in calls], [name + OTHERWISE * (name in switches and sets(masked, offset, switches[name])) for name, offset in calls if not skipped[offset]]


def early_leaves(masked, span, pairs, inner, checks):
    """Count the places where a function returns although it still has something to check, at one of these offsets.

    A return in a callback ends only this call of it: what matters is what it still had to check itself.
    """
    body, end = span
    return sum(any(match.end() <= offset < scope_end(masked, match, body, end, pairs, inner) for offset in checks)
               for match in LEAVES.finditer(masked, body, end))


def scope_end(masked, leaving, body, end, pairs, inner):
    """Return where the code ends that a return leaves: a lambda for return@label, otherwise the innermost function."""
    at, label = leaving.start(), leaving[1]
    around = min((last for _, name, first, last in inner if first <= at < last and label in (None, name)), default=end)
    if label:
        braces = [brace for brace in pairs if body <= brace < at < pairs[brace]]
        return next((pairs[brace] for brace in sorted(braces, reverse=True) if label_of(masked, brace) == label), around)
    return around


def label_of(masked, brace):
    """Return the label of the lambda at this brace: written before it, or the function that it is passed to."""
    before = masked[max(0, brace - 2000):brace].rstrip()
    if before.endswith("@"):
        return re.search(r'(?<!\w)\w*+@$', before)[0][:-1]
    # f(x) { ... }, f { ... } and f(name = { ... })
    if before.endswith((")", "(", ",", "=")):
        depth, at = 0, len(before) - before.endswith(")")
        while at > 0:
            at -= 1
            depth += {")": 1, "(": -1}.get(before[at], 0)
            if depth < 0:
                break
        before = before[:at]
    named = re.search(r'\b(\w++)\s*+(?:<[^()]*>\s*+)?$', before)
    return named[1] if named else ""


def to_check(masked, span, skipped, known, checking, waits=False):
    """Return the offsets where a function checks something, itself or in a helper.

    A fail() without a condition stands for a result that never came: returning as soon as it is there is a check.
    """
    checks = [match.start() for match in written(CHECK, masked, *span, known) if not match[0].startswith(FAILS) or skipped[match.start()]]
    checks += [match.start() for match in written(WAIT, masked, *span, known)] if waits else []
    return checks + [match.start() for match in CALL.finditer(masked, *span) if match[1] in checking]


def running(masked, span, inner, pairs, ends):
    """Return the source with the code blanked that a function only declares, and the functions that it passes on.

    A local function counts where it is called or passed on. One with override belongs to an object that something else calls.
    """
    body, end = span
    hidden = [(start, last) for start, _, _, last in inner if not SET_UP.search(header_of(masked, ends, start))]
    for match in KEPT_LAMBDA.finditer(masked, body, end):
        brace = match.end() - 1
        last = pairs.get(brace, brace) + 1
        if not re.search(rf'\b{match[1]}\b', masked[body:match.start()] + masked[last:end]):
            hidden.append((match.start(), last))
    for start, last in hidden:
        masked = masked[:start] + re.sub(r'[^\n]', " ", masked[start:last]) + masked[last:]
    return masked, PASSED_ON.findall(masked, body, end)


def functions(masked, pairs):
    """Return [(start, name, start of the body, end)] for the functions of a Kotlin source."""
    found = []
    for match in FUN.finditer(masked):
        parsed = declaration(masked, match.start(), pairs)
        if parsed:
            found.append((match.start(), parsed[0].strip("`"), parsed[1], parsed[2]))
    return found


def header_of(masked, ends, start):
    """Return the annotations and modifiers before a function; ends are the sorted ends of all functions."""
    # The previous function may be a one-liner without braces; annotations start after it
    previous = ends[bisect_right(ends, start) - 1] if ends[0] <= start else -1
    return masked[max(previous, *(masked.rfind(character, 0, start) for character in "{};")) + 1:start]


def jvm_cases(path, text, switched_off=()):
    """Return the test methods of a source; helpers of the same file that check something count as checks.

    switched_off names annotations of the project that keep a test out of CI.
    """
    if not TEST.search(text):
        return []
    off_marks = re.compile("|".join([SWITCHED_OFF.pattern, *(rf"@({re.escape(name)})\b" for name in switched_off)]))
    masked = readable(path, text)
    pairs = match_braces(masked)
    starts = [0] + [match.end() for match in re.finditer(r'\n', masked)]
    bodies = functions(masked, pairs)
    bodies.sort()
    ends = sorted(end for _, _, _, end in bodies)
    inner = {start: list(takewhile(lambda other: other[0] < end, bodies[index + 1:])) for index, (start, _, _, end) in enumerate(bodies)}
    # Every function gets its own view of the source, with code blanked that it only declares and never uses
    views = {start: running(masked, (body, end), inner[start], pairs, ends) for start, _, body, end in bodies}
    calls, always, waits, takes_code, skipped = {}, {}, set(), set(), conditional(masked)
    known = {name for _, name, _, _ in bodies}
    own = {kind: Counter() for kind in ("checks", "asserts", "sure", "loose", "exact")}
    switches, holding = defaults(masked, bodies)
    normal = conditional(masked, holding) if holding else skipped
    for start, name, body, end in bodies:
        view, passed_on = views[start]
        counts, called, steady = counted(view, body, end, normal, known, switches)
        called, steady = called + passed_on, steady + passed_on
        for kind, count in counts.items():
            own[kind][name] += count
        calls.setdefault(name, []).extend(called)
        always.setdefault(name, []).extend(steady)
        if name in switches:
            counts, _, steady = counted(view, body, end, skipped, known, switches)
            own["sure"][name + OTHERWISE] += counts["sure"]
            always.setdefault(name + OTHERWISE, []).extend(steady + passed_on)
        if written(WAIT, view, body, end, known):
            waits.add(name)
        if TAKES_CODE.search(masked, start, body):
            takes_code.add(name)

    # Moving assertions into a helper of the same file is no loss, so the real number of assertions in the helper counts
    helpers = {kind: through_helpers({name: counts[name] for name in (always if kind == "sure" else calls)}, always if kind == "sure" else calls) for kind, counts in own.items()}
    checking = {name for name, count in helpers["checks"].items() if count}
    asserting = {name for name, count in helpers["asserts"].items() if count}
    signs = {name: Counter() for name in calls}
    # Assertions whose failure comes out of a function, and the helpers that it calls where nothing catches a failure
    heard, passed = Counter(), {name: [] for name in calls}

    def swallowed(view, name, span):
        """Return (how many places catch a failed assertion, how many assertions no such place holds, the helpers called outside of them)."""
        offsets = [match.start() for match in written(CHECK, view, *span, known) if not match[0].startswith(("require", "check"))]
        helped = [(match.start(), match[1]) for match in CALL.finditer(view, *span) if match[1] in asserting]
        spans = swallowing(view, span, offsets + [offset for offset, _ in helped], pairs, name in takes_code)

        def loud(offset):
            return not any(first < offset < last for first, last in spans)
        return len(spans), sum(map(loud, offsets)), [called for offset, called in helped if loud(offset)]
    for start, name, body, end in bodies:
        view = views[start][0]
        source = view[body:end]
        # Catching errors only matters in a helper that checks something itself or runs code for others
        caught, own_loud, others = swallowed(view, name, (body, end)) if name in checking | takes_code else (0, 0, [])
        heard[name] += own_loud
        passed[name] += others + views[start][1]
        signs[name].update(caught=caught,
                           leaves=early_leaves(view, (body, end), pairs, inner[start], to_check(view, (body, end), skipped, known, checking)),
                           always_true=len(ALWAYS_TRUE.findall(source)))
    heard = through_helpers({name: heard[name] for name in calls}, passed)
    found = []
    around = classes(masked, pairs)
    class_off = {}
    for match in off_marks.finditer(masked):
        after = re.compile(r'\b(class|fun)\b').search(masked, match.end())
        if after and after[1] == "class":
            brace = masked.find("{", after.end())
            if brace in pairs:
                class_off[(brace, pairs[brace])] = next(filter(None, match.groups()))
    assumed = {name: sum(len(ASSUME.findall(views[start][0], body, end)) for start, other, body, end in bodies if other == name) for name in calls}
    for start, name, body, end in bodies:
        header = header_of(masked, ends, start)
        if not TEST.search(header):
            continue
        view, passed_on = views[start]
        source = view[body:end]
        off = off_marks.search(header)
        enclosing = [reason for (first, last), reason in class_off.items() if first < start < last]
        counts, *run = counted(view, body, end, skipped, known, switches)
        called, steady = ([other for other in names + passed_on if other in always and other != name] for names in run)
        counts = {kind: count + sum(helpers[kind][other] for other in (steady if kind == "sure" else called)) for kind, count in counts.items()}
        run_by_it = reached(called, calls) - {name}
        quoted = WRITTEN_NAME.match(text, start)
        caught = swallowed(view, name, (body, end))[0]
        found.append(Case(
            name=quoted[1] if quoted else name, path=path, line=line_of(starts, start), **counts,
            rows=rows_of(text[start - len(header):start]), table="Parameterized" in header, head=text[start - len(header):start],
            hushed=name in asserting and not heard[name] and bool(caught + sum(signs[other]["caught"] for other in run_by_it)), scope=".".join(other for first, last, other in around if first < start < last),
            checked=bool(counts["checks"] or written(WAIT, view, body, end, known) or waits & reached(called, calls) or EXPECTED.search(header)),
            assumptions=len(ASSUME.findall(source)) + sum(assumed[other] for other in run_by_it),
            throws=bool(EXPECTED.search(header)), helpers=run_by_it, file=signs,
            signs={"caught": caught, "always_true": len(ALWAYS_TRUE.findall(source)), "leaves": early_leaves(
                view, (body, end), pairs, inner[start], to_check(view, (body, end), skipped, known, checking, waits=True))},
            off=next(filter(None, off.groups())) if off else enclosing[0] if enclosing else "", body=text[body:end],
        ))
    return found


def shared_skips(path, text):
    """Count the conditions that can skip every test of a file: in its setup, rules and properties, and in the functions these call.

    A function that only tests of this file call skips no other test. One that nothing here calls may be for a class that extends this one.
    """
    masked = readable(path, text)
    if not ASSUME.search(masked):
        return 0
    bodies = functions(masked, match_braces(masked))
    ends = sorted(end for _, _, _, end in bodies)
    outer, tests, shared, calls, own = masked, set(), set(), {}, Counter()
    for start, name, body, end in bodies:
        outer = outer[:body] + " " * (end - body) + outer[end:]
        calls.setdefault(name, []).extend(CALL.findall(masked, body, end))
        own[name] += len(ASSUME.findall(masked, body, end))
        header = header_of(masked, ends, start)
        if TEST.search(header):
            tests.add(name)
        elif SET_UP.search(header):
            shared.add(name)
    called = {other for name, names in calls.items() for other in names if other != name}
    # A declaration looks like a call too; leave out names behind fun
    shared |= {match[1] for match in CALL.finditer(outer) if not re.search(r'\bfun\s+(?:<[^>]*>\s*)?(?:[\w.<>?]+\.)?$', outer[:match.start()][-120:])}
    shared |= set(calls) - tests - called
    return len(ASSUME.findall(outer)) + sum(own[name] for name in reached(shared & set(calls), calls) - tests)
