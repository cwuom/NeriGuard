"""What NeriGuard knows about one test, and how the tests of two commits are matched."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re


SAME_TEST = 0.6
# Two short tests of different things already share "assert" and the name of what they call
SHORT, SAME_SHORT_TEST = 10, 0.75
# Comparing the order of the words takes minutes in a long text that repeats itself, so there the words themselves have to do
LONG, SAME_LONG_TEST = 400, 0.8
# So many combinations are only compared within one file
MANY = 250_000
# A test that is only skipped on some machines still runs on the others
SOMETIMES = re.compile(r'^(?:only runs with|skip(?:If|Unless|if)|runIf|(?:Enabled|Disabled)\w*(?:If|On|For)\w*|importorskip)')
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
    # Rows of a parameterized test that are written out in the source; None when there are none or they cannot be counted
    rows: int | None = None
    # Whether something hands the test its input, also when nobody can count the rows
    table: bool = False
    # Rows that are written out but marked as skipped or as expected to fail
    rows_off: int = 0
    # Python: arguments that no written table fills in, and how often the result of a function only has to be true or is compared with a value
    asks: frozenset = frozenset()
    truths: Counter = field(default_factory=Counter)
    compared: Counter = field(default_factory=Counter)
    # Whether every check in it is caught, or stands behind the end of the test
    hushed: bool = False
    # Annotations or decorators, and a table of input in front of the body
    head: str = ""
    # The classes around the test, from the outside in
    scope: str = ""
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


LITERAL = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|(?<![\w.])\d[\w.]*')


DENIES = re.compile(r'(?<![a-z])(?:not?|never|without|cannot)(?![a-z])|n\'t\b', re.IGNORECASE)


def words(body):
    return re.findall(r'\w+', body)


def other_subject(left, right):
    """Whether two tests start by asking for different things, like client.get("/admin") and client.get("/health")."""
    ours, others = LITERAL.search(left), LITERAL.search(right)
    return ours is not None and others is not None and ours[0][0] in "\"'" and others[0][0] in "\"'" and ours[0] != others[0]


def about_other_things(left, right):
    """Whether tests with different names mostly use different texts and numbers: calling the same client is no sign of the same test."""
    ours, others = set(LITERAL.findall(left)), set(LITERAL.findall(right))
    share = len(ours & others) / max(1, min(len(ours), len(others)))
    if min(len(ours), len(others)) == 1:
        # With one text in each, another address and another expected name: client.get("/admin") ... FORBIDDEN and client.get("/health") ... OK
        return share < 1 and other_subject(left, right) and set(words(LITERAL.sub(" ", left))) != set(words(LITERAL.sub(" ", right)))
    return min(len(ours), len(others)) > 1 and (share < 0.5 or share < 1 and other_subject(left, right))


def alike(left, right):
    """Return how much two tests, given as words, have in common when they are the same one with another name, and 0 when they are not."""
    if not left or not right:
        return 0
    total, shorter = len(left) + len(right), min(len(left), len(right))
    needed = SAME_SHORT_TEST if shorter < SHORT else SAME_LONG_TEST if total > 2 * LONG else SAME_TEST
    shared = 2 * sum((Counter(left) & Counter(right)).values()) / total
    if 2 * shorter < needed * total or shared < needed:
        return 0
    share = shared if total > 2 * LONG else SequenceMatcher(None, left, right, autojunk=False).ratio()
    return share if share >= needed else 0


def parts(name):
    """Return the words that a name in camel case or a sentence is made of."""
    return [part.lower() for part in re.findall(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+|[^\W\d_a-zA-Z]+', name)]


def likeness(left, right):
    return SequenceMatcher(None, parts(left), parts(right), autojunk=False).ratio()


def renamed_with_helper(old, new):
    """Whether a test only got another name together with the helper that it calls, and still has the same input."""
    ours, others = ({value for value in LITERAL.findall(case.body) if not re.search(r'\s', value)} for case in (old, new))
    return ours == others and likeness(old.name, new.name) >= SAME_SHORT_TEST and likeness(LITERAL.sub(" ", old.body), LITERAL.sub(" ", new.body)) >= SAME_SHORT_TEST


def reworded(old, new):
    """Whether a test got one or two words more in its name, or another name and other values for the same code."""
    ours, others = parts(old.name), parts(new.name)
    rest = iter(others)
    if old.scope != new.scope or DENIES.search(new.name) and not DENIES.search(old.name):
        return False
    return len(ours) > 3 and len(others) - len(ours) in (1, 2) and all(one in rest for one in ours) or (
        likeness(old.name, new.name) >= 0.5 and not about_other_things(old.body, new.body) and bool(alike(*(words(LITERAL.sub(" ", case.body)) for case in (old, new)))))


def pair(before, after):
    """Match every old test with its new version: same place, then same name anywhere, then a similar body."""
    pairs, left, right = [], list(before), list(after)

    def take(key):
        nonlocal left, right
        index, rest, used = defaultdict(list), [], set()
        for case in right:
            index[key(case)].append(case)
        for case in left:
            if index[key(case)]:
                other = index[key(case)].pop(0)
                pairs.append((case, other))
                used.add(id(other))
            else:
                rest.append(case)
        left, right = rest, [case for case in right if id(case) not in used]

    take(lambda case: (case.path, case.scope, case.name, case.body))
    take(lambda case: (case.path, case.scope, case.name))
    take(lambda case: (case.path, case.name))
    take(lambda case: (case.path.rsplit("/", 1)[-1], case.scope, case.name))
    take(lambda case: (case.path.rsplit("/", 1)[-1], case.name))
    take(lambda case: case.name)
    take_best(pairs, left, right)
    everywhere, waiting, rest = len(left) * len(right) <= MANY, [(case, words(case.body)) for case in right], []
    for case in left:
        tokens = words(case.body)
        near = [one for one in waiting if one[0].path != case.path] if everywhere else []
        match = next((one for one in near if alike(tokens, one[1]) and not about_other_things(case.body, one[0].body)), None)
        if match:
            pairs.append((case, match[0]))
            waiting = [one for one in waiting if one is not match]
        else:
            rest.append(case)
    return pairs, rest, [case for case, _ in waiting]


def take_best(pairs, left, right):
    """Move the tests of the same file that are most alike from both lists to the pairs, so that a new test takes no place that belongs to another."""
    found, texts = [], {id(case): words(case.body) for case in (*left, *right)}
    for first, old in enumerate(left):
        for second, new in enumerate(right):
            if old.path == new.path:
                share = alike(texts[id(old)], texts[id(new)])
                if share and not about_other_things(old.body, new.body) or renamed_with_helper(old, new) or not share and reworded(old, new):
                    found.append((-share - likeness(old.name, new.name), first, second, old, new))
    taken = set()
    for *_, old, new in sorted(found, key=lambda one: one[:3]):
        if not taken & {id(old), id(new)}:
            taken |= {id(old), id(new)}
            pairs.append((old, new))
    left[:], right[:] = ([case for case in cases if id(case) not in taken] for cases in (left, right))
