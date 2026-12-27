"""What NeriGuard knows about one test, and how the tests of two commits are matched."""

from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re


SAME_TEST = 0.6
# What makes assertions void, counted in the test itself and in the helpers of the same file that it uses
SIGNS = {"caught": "now catches its own failures", "leaves": "may now end before its checks", "always_true": "compares a value with itself"}


@dataclass(frozen=True)
class Case:
    """A test. Its counts include the helpers of the same file, once per call."""
    name: str
    path: str
    line: int
    checks: int
    checked: bool
    off: str
    body: str
    asserts: int = 0
    # Those that run without any condition
    sure: int = 0
    loose: int = 0
    exact: int = 0
    assumptions: int = 0
    throws: bool = False
    # Rows of a parameterized test that are written out in the source; 0 when there are none or they cannot be counted
    rows: int = 0
    signs: dict = field(default_factory=dict)
    helpers: frozenset = frozenset()
    # The signs of every function in the file
    file: dict = field(default_factory=dict)

    def total(self, sign):
        """How often a sign shows in the test and its helpers; more calls of the same helper make no test weaker."""
        return self.signs.get(sign, 0) + sum(self.file[name][sign] for name in self.helpers)


def gained(old, new, sign):
    """Return (whether a test has more of a sign now, helpers that brought it, whether this change wrote it)."""
    more = new.total(sign) - old.total(sign)
    brought = {name: new.file[name][sign] - (old.file[name][sign] if name in old.helpers else 0) for name in sorted(new.helpers)}
    # The helper was written like this before; this test only started to use it
    known = sum(min(new.file[name][sign], old.file.get(name, {}).get(sign, 0)) for name in new.helpers - old.helpers)
    return more > 0, ", ".join(name for name, count in brought.items() if count > 0), more > known


def through_helpers(own, calls):
    """Count the checks of every helper together with those of the helpers it calls, once per call."""
    total = {}

    def weight(name):
        if name not in total:
            # A call that leads back to itself counts 0. Results are kept: helpers that call each other twice would double the work per level
            total[name] = 0
            total[name] = own[name] + sum(weight(called) for called in calls[name] if called in own)
        return total[name]

    return {name: weight(name) for name in own}


def reached(called, calls):
    """Return the names of all functions of the file that these calls run, also through each other."""
    found, waiting = set(), list(called)
    while waiting:
        name = waiting.pop()
        if name not in found:
            found.add(name)
            waiting += [other for other in calls[name] if other in calls]
    return frozenset(found)


def words(body):
    return re.findall(r'\w+', body)


def alike(left, right):
    matcher = SequenceMatcher(None, left, right, autojunk=False)
    return matcher.real_quick_ratio() >= SAME_TEST and matcher.quick_ratio() >= SAME_TEST and matcher.ratio() >= SAME_TEST


def pair(before, after):
    """Match every old test with its new version: same place, then same name anywhere, then a similar body."""
    pairs, left, right = [], list(before), list(after)

    def take(key):
        index = {}
        for case in right:
            index.setdefault(key(case), []).append(case)
        for case in list(left):
            candidates = index.get(key(case))
            if candidates:
                other = candidates.pop(0)
                pairs.append((case, other))
                left.remove(case)
                right.remove(other)

    take(lambda case: (case.path, case.name))
    take(lambda case: (case.path.rsplit("/", 1)[-1], case.name))
    take(lambda case: case.name)
    for case in list(left):
        tokens = words(case.body)
        near = sorted(right, key=lambda other: other.path != case.path)
        match = next((other for other in near if alike(tokens, words(other.body))), None)
        if match:
            pairs.append((case, match))
            left.remove(case)
            right.remove(match)
    return pairs, left, right
