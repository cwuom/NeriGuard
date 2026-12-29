"""See how exactly the tests of a file compare: whether a change accepts a larger difference, or no longer cares about the order."""

import re

from .findings import Finding


NUMBER = r'(?P<value>\d[\d_]*(?:\.\d+)?(?:[eE][-+]?\d+)?)[fFdD]?'
# How far a result may be off, in the words of the test libraries
WITHIN = re.compile(rf'(?:\b(?:accuracy|delta|abs|rel|tolerance|epsilon|abs_tol|rel_tol)\s*[:=]\s*|\b(?:isWithin|within|offset|withPercentage|plusOrMinus)\s*\(\s*)-?{NUMBER}')
PLACES = re.compile(r'\bplaces\s*=\s*(\d+)|\btoBeCloseTo\s*\([^()]*(?:\([^()]*\)[^()]*)*,\s*(\d+)\s*\)')
LAST = re.compile(rf'^\s*-?{NUMBER}\s*$')
COMPARING = re.compile(r'\b(?P<name>assertEquals|assertNotEquals|assertArrayEquals|InDelta|InEpsilon|assertAlmostEqual\w*)\s*(?=\()')
# Compares what is in two lists and not where
ANY_ORDER = re.compile(r'\b(?:ElementsMatch|assertCountEqual|assertItemsEqual|containsExactlyInAnyOrder\w*|hasSameElementsAs|containsInAnyOrder|unorderedEquals|arrayContaining)\b')
SORTS = r'(?:sorted\w*|sort|toSet|toHashSet|asSet|toMutableSet|Set|HashSet|set|frozenset|Counter)'
BOTH_SORTED = re.compile(rf'\b{SORTS}\b')
IN_ORDER = re.compile(r'\binOrder\b|\bcontainsExactly(?:Elements\w*)?\b(?!InAny)')
ABOUT_ORDER = re.compile(r'order|sort|rank|first|last|before|after|newest|oldest|latest|tie|priorit|position', re.IGNORECASE)


def tolerances(text, masked, arguments):
    """Return the largest difference that a test accepts, 0 when it wants exact results."""
    found = [float(match["value"].replace("_", "")) for match in WITHIN.finditer(masked)]
    found += [0.5 * 10 ** -int(one or other) for one, other in PLACES.findall(masked)]
    for match in COMPARING.finditer(masked):
        values = [shown for shown, _ in arguments(masked, text, match.end())[0]]
        # assertEquals("message", expected, actual) has three values as well
        tail = LAST.match(values[-1]) if len(values) >= (4 if match["name"].startswith("In") else 3) else None
        if tail and not any(value.strip().startswith(('"', "'")) for value in values) and "Almost" not in match["name"]:
            found.append(float(tail["value"].replace("_", "")))
    return max(found, default=0.0)


def in_any_order(text, masked, arguments):
    """Count the comparisons that ignore the order."""
    count = len(ANY_ORDER.findall(masked))
    for match in COMPARING.finditer(masked):
        values = [shown for shown, _ in arguments(masked, text, match.end())[0] if not shown.strip().startswith(('"', "'"))]
        count += len(values) >= 2 and all(BOTH_SORTED.search(value) for value in values[:2])
    for match in re.finditer(r'^\s*assert\s+(.+?)\s*==\s*(.+)$', masked, re.MULTILINE):
        count += all(re.match(rf'{SORTS}\s*\(', side.strip()) for side in match.groups())
    return count


def looser(old, new, whole):
    """Return the findings about a test that compares less exactly than its old version.

    whole returns (text, masked, arguments) of a test together with the helpers of its file.
    """
    was, now = whole(old), whole(new)
    found = []
    before, after = tolerances(*was), tolerances(*now)
    if after > max(before * 1.5, 1e-9):
        said = f"{new.name} accepts a difference of {after:g} now" + (f", {before:g} before" if before else ", none before")
        # Rounding of floating point numbers is no difference that anybody asked for
        found.append(Finding("test-weaker", new.path, new.line, said, bool(before) and after >= 1e-4 or after >= 0.02))
    more, fewer = in_any_order(*now) - in_any_order(*was), old.exact - new.exact
    if more > 0 and new.checks <= old.checks:
        found.append(Finding("test-weaker", new.path, new.line, f"{new.name} no longer checks the order"))
    return found


def order_lost(case, text, masked, arguments):
    """Whether a new test about an order sorts what it compares."""
    return bool(ABOUT_ORDER.search(case.name)) and in_any_order(text, masked, arguments) >= max(1, case.asserts)
