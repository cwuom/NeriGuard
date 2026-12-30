"""What became of a deleted test: whether another test asks what it asked, or it proved nothing to begin with.

A name that sounds alike says nothing here. Another test takes over when it checks the same values of the same calls."""

from collections import defaultdict
from dataclasses import replace
import re

from .case import LITERAL, words
from .claims import CALLS, WRAPS, claims, short, statement
from .language import closing
from .worthless import CONSTANT, JVM, arguments, masked_like, own_head


# So many of the longer words of a test, when its checks do not say by themselves what they are about
SAME_SCENE = 0.6
# As many checks as a test may lose under its own name before somebody has to decide
MOST = 2 / 3
SAME_VALUES = 0.6
# 0, 1 and "" stand in every test, and a text with spaces is mostly a message
TELLING = re.compile(r'"[^"\s]{2,}"|\'[^\'\s]{2,}\'|\d[\w.]+')
CALLED = re.compile(r'(?<![\w$])([A-Za-z_$][\w$]*+)\s*+\(')
BOUND = re.compile(r'[<>]=?-?[\d.]+$')
INPUT = re.compile(rf'{LITERAL.pattern}|\b(?:true|false|null|True|False|None|nil|undefined|[A-Z][A-Z\d_]{{2,}}|[A-Z]\w*\.[A-Z]\w*\b(?!\s*[.(]))\b')

# Where a test gets its rows from: parametrize("a, b", [...]), @ValueSource(ints = [...]), test.each([...])
FILLED = re.compile(r'\b(parametrize|\w*Source|Parameters|each|for)\s*(?:<[^()]*>)?\s*(?=\()')
# The same in Rust, one attribute for each row: #[case(1, 2)], #[test_case(1, 2; "small")]
ROW = re.compile(r'\[\s*(?:case(?:\s*::\s*\w+)?|(?:test_case\s*::\s*)?test_case)\s*(?=\()')
LIST = re.compile(r'\s*+(?:(?:\w*[aA]rrayOf|listOf)\s*+)?(?=[\[({])')
SIGNED = re.compile(rf'(?:(?<![\w)\]])-\s*)?(?:{LITERAL.pattern})')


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
                old = self.before.get(id(case))
                same = old and old.body == case.body
                known = {claim.said for claim in self.claims_of(old)} if old and not same else set()
                for claim in self.claims_of(case):
                    self.by_question[claim.asked].append((case, claim, not same and claim.said not in known))
        return self.by_question

    def find(self, case):
        """Return what to say about the test that took over, or ""."""
        asked = self.claims_of(case)
        return self.same_questions(case, asked) or self.same_values(case, asked) or self.same_rows(case, asked) if asked else ""

    def same_questions(self, case, asked):
        index, near = self.index(), defaultdict(list)
        for claim in asked:
            for other, said, fresh in index.get(claim.asked, ()):
                near[id(other)].append((other, claim, said, fresh))
        best = ("", 0)
        for found in near.values():
            other = found[0][0]
            if not inputs(case) <= inputs(other):
                continue
            same = {claim for _, claim, said, _ in found if claim.said == said.said and said.sure >= claim.sure}
            moved = {claim for _, claim, said, fresh in found if fresh and claim not in same and said.exact and said.sure >= claim.sure and claim.said != said.said}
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
            if other.off or not other.exact or not inputs(case) <= inputs(other):
                continue
            text = self.whole(other)
            said = values(text)
            kept = len(ours & said)
            if kept >= SAME_VALUES * len(ours) and kept > best[1] and len(wanted & said) >= SAME_VALUES * len(wanted) and 2 * len(calls & set(words(text))) >= len(calls):
                best = f"{other.name} uses the same values", kept
        return best[0]

    def same_rows(self, case, asked):
        """Look for a new test that has each question of a deleted one, with its answer, as a row of a table: charge(1, 0, null) == 180 became (1, 0, null, 180)."""
        wanted = []
        for claim in asked:
            call = CALLED.search(claim.asked)
            given = [short(said) for _, said in arguments(claim.asked, claim.asked, call.end() - 1)[0]] if call else []
            answer = [short(one) for one in (SIGNED.findall(claim.wanted) or INPUT.findall(claim.wanted))]
            if not claim.exact or not given or len(answer) != 1 or not all(CONSTANT.fullmatch(one) or SIGNED.fullmatch(one) for one in given):
                return ""
            wanted.append((call[1], given, answer))
        for other in self.added:
            if other.off or not other.exact or inputs(case):
                continue
            text = self.whole(other)
            masked = masked_like(other.path, text)
            rows = [[re.sub(r'^\w+[:=](?!=)', "", short(said)) for _, said in arguments(masked, text, match.start())[0]] for match in re.finditer(r'[(\[{]', masked)]
            if all(name in words(text) and any(row[-len(given) - 1:] in (given + answer, answer + given) for row in rows) for name, given, answer in wanted):
                return f"{other.name} has the same values in a row"
        return ""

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


def inputs(case):
    """Return the rows of input that are written in front of a test, or whatever stands there instead of them."""
    if case.rows is None and not case.table:
        return set()
    head = own_head(case.path, case.head).replace(case.name, "")
    masked, found = masked_like(case.path, head), set()
    for match in FILLED.finditer(masked):
        given = arguments(masked, head, match.end())[0]
        for shown, said in given[1:2] if match[1] == "parametrize" else given[:1] if match[1] in ("each", "for") else given:
            named = re.match(r'\s*\w+\s*=(?!=)', shown)
            shown, said = (one[named.end() if named else 0:] for one in (shown, said))
            opening = LIST.match(shown)
            rows = [one for _, one in arguments(shown, said, opening.end())[0]] if opening else said.strip().strip('"').split("\n") if said.strip().startswith('"""') else [said]
            # The name of a row is no input
            found |= {short(re.sub(r',\s*id\s*=[^,)]*', "", row).replace("pytest.param(", "(")) for row in rows if row.strip()}
    if case.path.endswith(".rs"):
        found |= {short(re.sub(r';\s*"[^"]*"\s*\)$', ")", head[match.end():closing(masked, match.end())])) for match in ROW.finditer(masked)}
    # A test in Go goes through its rows by itself
    return found or ({short(head)} if head.strip() else {short(one) for one in SIGNED.findall(case.body)})


def self_contained(claim):
    """Whether a check names its input: price(1) says everything, and state.value depends on what the test did before."""
    return any(INPUT.search(claim.asked[match.end():]) for match in CALLS.finditer(claim.asked))


def calls_in(case):
    """Return [(name, [argument])] for the calls of a test, without those that only build a list."""
    masked = masked_like(case.path, case.body)
    return [(match[1], [said.strip() for _, said in arguments(masked, case.body, match.end() - 1)[0]]) for match in CALLED.finditer(masked) if not WRAPS.match(masked, match.start())]


def found_elsewhere(case, other, lost, fresh):
    """Whether another test has no use for the values that are gone, or lets the code find them: texts("en") became texts(folder(language)).

    fresh are the values that only the other test has."""
    before, after = calls_in(case), calls_in(other)
    known = {name for name, _ in before}
    finds = any(given and name not in known and not any(map(LITERAL.search, given)) for name, given in after)

    def open_now(name, place, count):
        for given in (given for one, given in after if one == name):
            if len(given) < count or not CONSTANT.fullmatch(given[place]) and not LITERAL.search(given[place]) and ("(" in given[place] or not fresh):
                return True
        return False

    def message(name, place, count):
        """Whether an argument is what a check says when it fails: in front with JUnit 4, behind in other frameworks."""
        return re.match(r'(?:XCTA|a)ssert', name) and (count == 3 and place in (0, 2) or count == 2 and place in (0, 1) and re.search(r'True|False|Null|Nil', name))

    for value in lost:
        places = [(name, place, len(given)) for name, given in before for place, one in enumerate(given) if short(one) == value]
        if value[0] in "\"'" and places and all(message(*one) for one in places):
            continue
        if not all(open_now(*one) for one in places) or not places and not finds:
            return False
    return True


def same_scene(case, other):
    """Whether another test calls whatever a test calls, in mostly the same words and with all of its values:
    isAllowed(path) for "/public" says nothing about "/admin"."""
    ours, theirs = ({short(one) for one in SIGNED.findall(test.body) if not re.search(r'\s', one)} for test in (case, other))
    if not ours <= theirs and not found_elsewhere(case, other, ours - theirs, theirs - ours):
        return False
    ours, theirs = (LITERAL.sub(" ", one.body) for one in (case, other))
    calls, theirs = set(CALLS.findall(WRAPS.sub("", ours))) - {"if", "when", "for", "while"}, set(words(theirs))
    ours = {word for word in words(ours) if len(word) > 3}
    return len(ours & theirs) >= SAME_SCENE * len(ours) and calls <= theirs
