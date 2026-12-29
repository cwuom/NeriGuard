"""See how exactly the tests of a file compare: whether a change accepts a larger difference, or no longer cares about the order."""

from collections import Counter
from difflib import SequenceMatcher
import re

from .findings import Finding
from .rust_tests import cut_short, halves


NUMBER = r'(?P<value>\d[\d_]*(?:\.\d+)?(?:[eE][-+]?\d+)?)[fFdD]?'
# How far a result may be off, in the words of the test libraries
WITHIN = re.compile(rf'(?:\b(?:accuracy|delta|abs|rel|tolerance|epsilon|abs_tol|rel_tol|max_relative)\s*[:=]\s*|\b(?:isWithin|within|offset|withPercentage|plusOrMinus)\s*\(\s*|\.\s*abs\s*\(\s*\)\s*<=?\s*)-?{NUMBER}')
PLACES = re.compile(r'\bplaces\s*=\s*(\d+)|\btoBeCloseTo\s*\([^()]*(?:\([^()]*\)[^()]*)*,\s*(\d+)\s*\)')
# The same comparison without any tolerance
EXACT = re.compile(r'\bassert\b[^=\n]*==|\btoBe\s*\(|\btoEqual\s*\(|\bisEqualTo\s*\(|\bshouldBe\b')
APPROXIMATE = re.compile(r'\b(?:pytest\s*\.\s*)?approx\b|\b(?:math\s*\.\s*)?isclose\b')
CONVERTED = re.compile(r'\.\s*to(?:Double|Float|Int|Long)\s*\(\s*\)')
LAST = re.compile(rf'^\s*-?{NUMBER}\s*$')
COMPARING = re.compile(r'\b(?P<name>assertEquals|assertNotEquals|assertArrayEquals|InDelta|InEpsilon|assertAlmostEqual\w*)\s*(?=\()')
# Compares what is in two lists and not where
ANY_ORDER = re.compile(r'\b(?:ElementsMatch|assertCountEqual|assertItemsEqual|containsExactlyInAnyOrder\w*|hasSameElementsAs|containsInAnyOrder|unorderedEquals|arrayContaining)\b')
SORTS = r'(?:sorted\w*|sort|setOf|mutableSetOf|hashSetOf|toSet|toHashSet|asSet|toMutableSet|Set|HashSet|set|frozenset|Counter)'
BOTH_SORTED = re.compile(rf'\b{SORTS}\b')
# Comparisons that would notice another order, unless one side is a set, a number or the only element, and questions about a place
SAME = re.compile(r'(?<!\w)(?!\w*(?:[nN]ot|Almost)\w*Equal)(?:\w*Equals?\w*|\w*[eE]qualTo|assert_eq|containsExactly\w*|inOrder|toBe|shouldBe\w*)\b!?\s*(?=[(\s])')
TRUTH = re.compile(r'\bassert(?:True|False)\s*(?=\()')
AT_A_PLACE = re.compile(r'\.\s*(?:first|last|get|elementAt|indexOf|zip|take|drop|component\d)\w*\b|\[')
ONE = re.compile(rf'\s*+(?:-?{NUMBER}|"[^"]*"|\'[^\']*\'|true|false|null|None|True|False|len\s*\([^,]*\)|[^,]*\.\s*(?:single|size|length|count|len)\w*\s*(?:\(\s*\))?(?:[?!]*\.\w*[^\Ws])*)\s*+')
# Questions about a list that have the same answer in any order, unless they ask for the element at a place
ANYWHERE = re.compile(r'\s*+(?:!\s*+)?(?P<list>(?:[^{}]|\{[^{}]*\})*?)\.\s*(?:all|any|none|allMatch|anyMatch|noneMatch|contains\w*|isEmpty|isNotEmpty)\s*[({]|[^{]*?\s!?in\s+(?P<in>[\w.]+)\s*$')
HOW_MANY = re.compile(r'\s*+(?P<list>(?:[^{}]|\{[^{}]*\})*?)\.\s*(?:size|length|count\s*\(\s*\)|sum\w*\s*[({][^{}]*[)}])\s*$')
PLACE = re.compile(r'\b(?:first|last|get|getValue|elementAt|indexOf|zip|single|take|drop|component\d)\w*\b|\[')
ASKS = re.compile(r'\bassert(?:True|False|Equals)\s*(?=\()')
ASKS_PYTHON = re.compile(r'^[ \t]*assert\s+(?:not\s+)?(?:(?:all|any|len|sum)\s*\(|[^=\n]*\bin\s+[\w.]+\s*$)[^\n]*', re.MULTILINE)
ABOUT_ORDER = re.compile(r'order|sort|rank|first|last|before|after|newest|oldest|latest|tie|priorit|position', re.IGNORECASE)


def tolerances(text, masked, arguments):
    """Return [(the check without its tolerance, the difference that it accepts)], with 0 for a check that wants exact results."""
    found, covered = [], []
    for match in COMPARING.finditer(masked):
        values, end = arguments(masked, text, match.end())
        covered.append((match.start(), end))
        written = [said.strip() for _, said in values if not said.strip().startswith(('"', "'"))]
        tail = LAST.match(written[-1]) if len(written) >= (4 if match["name"].startswith("In") else 3) and "Almost" not in match["name"] else None
        near = WITHIN.search(masked, match.end(), end) or PLACES.search(masked, match.end(), end)
        found.append(("\0".join(written[:2]), float(tail["value"].replace("_", "")) if tail else accepted(near)))
    for match in [*WITHIN.finditer(masked), *PLACES.finditer(masked), *EXACT.finditer(masked)]:
        if not any(first <= match.start() < last for first, last in covered):
            start, end = masked.rfind("\n", 0, match.start()) + 1, masked.find("\n", match.end())
            line = text[start:end if end >= 0 else len(text)]
            loose = match.re is not EXACT
            # The same line may hold a tolerance, and that is what counts
            if loose or not (WITHIN.search(line) or PLACES.search(line)):
                found.append((APPROXIMATE.sub("", PLACES.sub("", WITHIN.sub("", line))).strip(), accepted(match) if loose else 0.0))
    return found


def accepted(match):
    """Return the difference that is written in a match of WITHIN or PLACES."""
    if not match:
        return 0.0
    return float(match["value"].replace("_", "")) if match.re is WITHIN else 0.5 * 10 ** -int(match[1] or match[2])


def alike(one, other):
    """Whether two checks compare the same thing."""
    sides = [{part for part in CONVERTED.sub("", check).split("\0") if re.search(r'\b(?=\w*[A-Za-z])\w++\s*+[.(]', part)} for check in (one, other)]
    return bool(sides[0] & sides[1]) or SequenceMatcher(None, one, other, autojunk=False).ratio() >= 0.75


def in_any_order(text, masked, arguments):
    """Count the comparisons that ignore the order."""
    count = len(ANY_ORDER.findall(masked))
    for match in COMPARING.finditer(masked):
        values = [shown for shown, _ in arguments(masked, text, match.end())[0] if not shown.strip().startswith(('"', "'"))]
        count += len(values) >= 2 and all(BOTH_SORTED.search(value) for value in values[:2])
    for match in re.finditer(r'^[ \t]*assert\s++(.*?\S)\s*==\s*(.+)$', masked, re.MULTILINE):
        count += all(re.match(rf'{SORTS}\s*\(', side.strip()) for side in match.groups())
    return count


def in_order(text, masked, arguments):
    """Count what is compared in a way that would notice another order."""
    def sides(match):
        start, end = masked.rfind("\n", 0, match.start()) + 1, match.end()
        return [masked[start:match.start()], *([shown for shown, _ in arguments(masked, text, end)[0]] if masked[end:end + 1] == "(" else [masked[end:].split("\n")[0]])]

    def minds(said):
        return any(map(AT_A_PLACE.search, said)) or not any(map(ONE.fullmatch, said[1:])) and not any(BOTH_SORTED.search(one) or ANY_ORDER.search(one) for one in said)

    said = [*map(sides, SAME.finditer(masked)), *(["", *match.groups()] for match in re.finditer(r'^[ \t]*assert\s++(.*?\S)\s*==\s*(.+)$', masked, re.MULTILINE))]
    asked = [one for one in map(sides, TRUTH.finditer(masked)) if any(map(AT_A_PLACE.search, one))]
    return Counter(" ".join(" ".join(one).split()) for one in (*filter(minds, said), *asked))


def blind(text, masked, arguments):
    """Count the checks that would not notice another order."""
    count = sum(not PLACE.search(match[0]) for match in ASKS_PYTHON.finditer(masked))
    for match in ASKS.finditer(masked):
        asked = [(HOW_MANY if match[0].strip().endswith("Equals") else ANYWHERE).match(shown) for shown, _ in arguments(masked, text, match.end())[0]]
        count += any(one and not PLACE.search(one["list"] or "") for one in asked)
    return count


def looser(old, new, whole):
    """Return the findings about a test that compares less exactly than its old version.

    whole returns (text, masked, arguments) of a test together with the helpers of its file.
    """
    was, now = whole(old), whole(new)
    found = []
    before = tolerances(*was)
    for check, after in tolerances(*now):
        same = [accepts for other, accepts in before if alike(other, check)] if after else []
        if same and after > max(max(same) * 1.5, 1e-9):
            said = f"{new.name} accepts a difference of {after:g} now, {f'{max(same):g}' if max(same) else 'none'} before"
            # Rounding of floating point numbers is no difference that anybody asked for
            found.append(Finding("test-weaker", new.path, new.line, said, bool(max(same)) and after >= 1e-4 or after >= 0.02))
            break
    # A check that never cared about the order, like assertTrue(list.all { ... }), loses nothing
    if in_any_order(*now) - in_any_order(*was) > max(0, blind(*was) - blind(*now)) and new.checks <= old.checks and in_order(*was) - in_order(*now):
        found.append(Finding("test-weaker", new.path, new.line, f"{new.name} no longer checks the order"))
    if new.path.endswith(".rs") and new.checks <= old.checks:
        if cut_short(now[1]) > cut_short(was[1]):
            found.append(Finding("test-weaker", new.path, new.line, f"{new.name} compares two lists only up to the end of the shorter one now"))
        whole = {sides for sides, how in halves(was[1], was[0], was[2]) if not how}
        # Whoever compares the length first may go through the values afterwards
        looped = re.search(r'\bfor\b|\bfor_each\b|\.\s*all\s*\(', now[1]) is not None
        if part := next((how for sides, how in halves(now[1], now[0], now[2]) if how and sides in whole and not (looped and how in ("len", "count"))), ""):
            found.append(Finding("test-weaker", new.path, new.line, f"{new.name} compares only what {part}() says about both sides now"))
    return found


def order_lost(case, text, masked, arguments):
    """Whether a new test about an order sorts what it compares."""
    return bool(ABOUT_ORDER.search(case.name)) and in_any_order(text, masked, arguments) >= max(1, case.asserts)
