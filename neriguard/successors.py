"""What became of a deleted test: whether another test asks what it asked, or it proved nothing to begin with.

A name that sounds alike says nothing here. Another test takes over when it checks the same values of the same calls."""

from collections import defaultdict
from dataclasses import replace
import re

from .case import LITERAL, words
from .claims import CALLS, WRAPS, claims, statement
from .worthless import JVM, masked_like


# So many of the longer words of a test, when its checks do not say by themselves what they are about
SAME_SCENE = 0.6
# As many checks as a test may lose under its own name before somebody has to decide
MOST = 2 / 3
SAME_VALUES = 0.6
# 0, 1 and "" stand in every test, and a text with spaces is mostly a message
TELLING = re.compile(r'"[^"\s]{2,}"|\'[^\'\s]{2,}\'|\d[\w.]+')
BOUND = re.compile(r'[<>]=?-?[\d.]+$')
INPUT = re.compile(rf'{LITERAL.pattern}|\b(?:true|false|null|True|False|None|nil|undefined|[A-Z][A-Z\d_]{{2,}}|[A-Z]\w*\.[A-Z]\w*\b(?!\s*[.(]))\b')


def values(text):
    return {value.replace("_", "").rstrip("LlFf") if value[0].isdigit() else value for value in LITERAL.findall(text)}


def telling(text):
    return {value for value in values(text) if TELLING.fullmatch(value)}


class Successors:
    """Looks for the tests that ask what a deleted test asked."""

    def __init__(self, judge, repository, pairs, added, old_cases, new_cases):
        old, new = ((lambda: judge(repository.base), old_cases), (lambda: judge(repository.head), new_cases))
        # {id of a test: (who can look at its file, the tests of that commit)}
        self.side = {id(case): one for one in (old, new) for case in one[1]}
        self.added, self.new_cases, self.before = added, new_cases, {id(new): old for old, new in pairs}
        self.by_question = None

    def ask(self, case, helpers=False):
        """Return what a test asks, on request together with what the helpers of its file ask."""
        judge, cases = self.side[id(case)]
        bodies = [case.body, *(one.text for one in judge().used(case, cases))] if helpers else [case.body]
        return [claim for body in bodies for claim in claims(case.path, body, judge().checkers(case.path, cases))]

    def claims_of(self, case):
        return [claim for claim in self.ask(case) if not claim.by_the_way]

    def whole(self, case):
        judge, cases = self.side[id(case)]
        return judge().whole(case, cases)[0]

    def index(self):
        """Collect which test of the changed files asks what."""
        if self.by_question is None:
            self.by_question = defaultdict(list)
            for case in self.new_cases:
                if case.off:
                    continue
                known = set()
                if (old := self.before.get(id(case))) and old.body != case.body:
                    known = {claim.said for claim in self.claims_of(old)}
                for claim in self.claims_of(case):
                    self.by_question[claim.asked].append((case, claim, claim.said not in known))
        return self.by_question

    def find(self, case):
        """Return what to say about the test that took over, or ""."""
        asked = self.claims_of(case)
        return self.same_questions(case, asked) or self.same_values(case, asked) if asked else ""

    def same_questions(self, case, asked):
        index, near = self.index(), defaultdict(list)
        for claim in asked:
            for other, said, fresh in index.get(claim.asked, ()):
                near[id(other)].append((other, claim, said, fresh))
        best = ("", 0)
        for found in near.values():
            other = found[0][0]
            same = {claim for _, claim, said, _ in found if claim.said == said.said and said.sure >= claim.sure}
            moved = {claim for _, claim, said, fresh in found if fresh and claim not in same and said.exact >= claim.exact and said.sure >= claim.sure and claim.said != said.said}
            kept, everything = len(same) + len(moved), len(set(asked))
            if kept <= best[1] or not all(map(self_contained, same | moved)) and not same_scene(case, other):
                continue
            left = {claim.asked for claim in set(asked) - same - moved}
            if any(claim.asked in left for _, claim, _, _ in found):
                # The question is still there, with a check that accepts more
                continue
            if len(same) == everything:
                best = f"{other.name} checks the same", kept
            elif case.path == other.path and kept == everything:
                best = f"{other.name} asks the same and wants another result", kept
            elif case.path == other.path and len(same) >= MOST * everything:
                best = f"{other.name} has {len(same)} of its {everything} checks", kept
        return best[0]

    def rest(self, case):
        """Return (the name of a test that has some of the checks word for word, a Kotlin or Java test without those), or ("", None)."""
        near = defaultdict(list)
        for claim in self.claims_of(case) if case.path.endswith(JVM) else ():
            for other, said, _ in self.index().get(claim.asked, ()) if self_contained(claim) else ():
                if claim.said == said.said and said.sure >= claim.sure:
                    near[id(other)].append((other, claim))
        if not near:
            return "", None
        most, masked, body = max(near.values(), key=len), masked_like(case.path, case.body), case.body
        for first, end in sorted({statement(masked, claim.at) for _, claim in most}, reverse=True):
            body = body[:first] + body[end:]
        return most[0][0].name, replace(case, body=body)

    def same_values(self, case, asked):
        """Look for a new test that calls the same functions with the same values and wants the same answers, wherever it stands and however it is built."""
        ours = telling(" ".join(map(str, asked)))
        # What the checks do not name may stand in front of them
        ours = ours if len(ours) > 2 else telling(case.body)
        wanted = {value for claim in asked if claim.exact for value in values(claim.wanted)}
        calls = {name for claim in asked for name in CALLS.findall(WRAPS.sub("", claim.asked))}
        if len(ours) < 3 or not calls or not wanted:
            return ""
        best = ("", 0)
        for other in self.added:
            if other.off or not other.exact:
                continue
            text = self.whole(other)
            said = values(text)
            kept = len(ours & said)
            if kept >= SAME_VALUES * len(ours) and kept > best[1] and len(wanted & said) >= SAME_VALUES * len(wanted) and 2 * len(calls & set(words(text))) >= len(calls):
                best = f"{other.name} uses the same values", kept
        return best[0]

    def kept(self, old, new):
        """Return which decisions about a test that got weaker stand when its single checks are compared: (whether a value is no longer compared, whether a check may now be left out)."""
        before, after = (set(self.ask(case, helpers=True)) for case in (old, new))
        exact, sure, renamed = {claim.asked for claim in after if claim.exact}, {claim.said for claim in after if claim.sure}, old.name != new.name
        accepted = defaultdict(set)
        for claim in after - before:
            if not claim.exact:
                accepted[claim.asked].add(claim.wanted[:1])
        # Between two measured values is as much of an answer as one of them
        looser = {asked for asked, wanted in accepted.items() if not wanted >= {"<", ">"}} | {
            claim.asked for claim in after if not claim.exact and BOUND.match(claim.wanted)}
        loosened = not renamed or not new.exact or any(claim.exact and claim.asked in looser - exact for claim in before)
        left_out, hidden = {claim.said for claim in before if claim.sure} - sure, {claim.said for claim in after if not claim.sure}
        return loosened, not hidden or bool(left_out & hidden if renamed else left_out)


def self_contained(claim):
    """Whether a check names its input: price(1) says everything, and state.value depends on what the test did before."""
    return any(INPUT.search(claim.asked[match.end():]) for match in CALLS.finditer(claim.asked))


def same_scene(case, other):
    """Whether another test calls whatever a test calls, in mostly the same words, and with no other value in the place of one that is gone:
    isAllowed(path) for "/public" says nothing about "/admin"."""
    ours, theirs = telling(case.body), telling(other.body)
    if ours and theirs and not ours & theirs:
        return False
    ours, theirs = (LITERAL.sub(" ", one.body) for one in (case, other))
    calls, theirs = set(CALLS.findall(WRAPS.sub("", ours))) - {"if", "when", "for", "while"}, set(words(theirs))
    ours = {word for word in words(ours) if len(word) > 3}
    return len(ours & theirs) >= SAME_SCENE * len(ours) and calls <= theirs
