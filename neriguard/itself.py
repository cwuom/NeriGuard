"""Find checks that only meet what the test wrote itself: a value that it put into an object, its own flag, its own mock, or its own answer in place of the code's."""

import re

from . import jvm
from .expression import LISTS, NOTHING, Unknown, called, evaluate, parts
from .language import closing
from .outline import SCRIPT
from .questions import JVM
from .shipped import declared_in


PLAIN = ("number", "text", "constant", "both", "one", "range", "choice")
MOCKS = {"Mock", "MagicMock", "AsyncMock", "NonCallableMock", "create_autospec"}
ALWAYS_EQUAL = re.compile(r'\bequals\s*\(\s*\w+\s*:\s*Any\?\s*\)\s*(?::\s*Boolean\s*)?(?:=\s*true\b|\{\s*return\s+true\s*;?\s*\})|\bboolean\s+equals\s*\(\s*(?:final\s+)?Object\s+\w+\s*\)\s*\{\s*return\s+true\s*;\s*\}|'
                          r'\bdef\s+__eq__\s*\([^)\n]*\)[^:\n]*:\s*return\s+True\b|\bfunc\s*==\s*\([^)\n]*\)\s*->\s*Bool\s*\{\s*(?:return\s+)?true\s*\}|\bfn\s+eq\s*\([^)\n]*\)\s*->\s*bool\s*\{\s*(?:return\s+)?true\s*;?\s*\}')
HOLDER = re.compile(r'\b(?:class|struct|for)\s+(\w+)|\bva[lr]\s+(\w+)\s*=\s*(?=object\b)')
IN_CI = r'(?:CI|CONTINUOUS_INTEGRATION|GITHUB_ACTIONS|GITLAB_CI|BUILDKITE|TF_BUILD|JENKINS_URL|CIRCLECI)'


class Itself:
    def __init__(self, asked):
        self.asked, self.case, self.scene, self.ending = asked, asked.case, asked.scene, asked.scene.ending

    def reason(self, check):
        """Return why a check says nothing about the code, or ""."""
        return self.own_mock(check) or check.question and (self.replaced(check.question) or self.own_class(check.question) or self.equal_to_all(check.question) or self.own_values(check)) or ""

    # Values that the test wrote

    def own_values(self, check):
        question = check.question
        names = {one[1] for one in parts(question) if one[0] == "name"}
        if not names or question[0] not in ("both", "one", "call", "name", "dot") or self.asked.from_code(question):
            return ""
        try:
            held = self.written(question, check.at)
            return "only reads back what it wrote itself" if evaluate(held) else ""
        except Unknown:
            return ""

    def written(self, tree, at, depth=0):
        """Put what the test wrote in the place of every name, and raise Unknown for anything that something else decides."""
        if depth > 12 or not isinstance(tree, tuple) or not tree:
            raise Unknown
        kind = tree[0]
        if kind in ("number", "text", "constant"):
            return tree
        if kind == "name":
            return self.written(self.last_value(tree[1], at), at, depth + 1)
        if kind == "both" or kind == "range":
            return (kind, *(one if isinstance(one, str) else self.written(one, at, depth + 1) for one in tree[1:4]), *tree[4:])
        if kind == "one" and tree[1] in ("not", "-"):
            return "one", tree[1], self.written(tree[2], at, depth + 1)
        if kind == "list":
            return "list", tuple(self.written(one, at, depth + 1) for one in tree[1])
        if kind == "call" and tree[1][0] == "name" and tree[1][1] in LISTS | NOTHING and not self.asked.mine(tree[1][1]):
            return "call", tree[1], tuple(self.written(one, at, depth + 1) for one in tree[2])
        if kind == "index":
            return "index", self.written(tree[1], at, depth + 1), self.written(tree[2], at, depth + 1)
        # card.title, and card.title() of a record
        name, holder = (tree[2], tree[1]) if kind == "dot" else (tree[1][2], tree[1][1]) if kind == "call" and tree[1][0] == "dot" and not tree[2] else ("", None)
        if not name:
            raise Unknown
        if name in ("size", "length", "count", "isEmpty", "isNotEmpty") and holder[0] in ("name", "call", "list") and self.is_list(holder):
            held = self.written(holder, at, depth + 1)
            return ("dot", held, name) if kind == "dot" else ("call", ("dot", held, name), ())
        if holder[0] == "name" and self.ending not in JVM:
            # Kotlin and Java only count values that nobody can change
            self.last_value(holder[1], at)
        found = self.fields(holder, kind == "call")
        if name not in found:
            raise Unknown
        return self.written(found[name], at, depth + 1)

    def is_list(self, tree):
        value = self.asked.resolved(tree)
        return bool(value) and (value[0] == "list" or value[0] == "call" and called(value) in LISTS | NOTHING)

    def last_value(self, name, at):
        """Return the tree that a name stands for at a place, when only the test itself decides about it."""
        spots = self.scene.assigned.get(name) or self.scene.outside.get(name)
        if not spots or name not in self.scene.assigned and len(spots) > 1:
            raise Unknown
        value = self.scene.value(name)
        if name not in self.scene.assigned and (value is None or self.may_change(value) or self.writes(name, self.asked.file) != 1):
            # Any other function of the test class may change it
            raise Unknown
        if value is not None:
            if value[0] in PLAIN or not self.may_change(value) or not self.handed_over(name):
                return value
            raise Unknown
        # done = False ... done = True, and nobody else ever touches it
        before = [one for one in spots if one[0] < at]
        own = all(one[2] is not None and one[2][0] in ("number", "text", "constant") and all(frame.kind == "function" for frame in self.scene.frames(one[0] + 1)) for one in spots)
        written = self.writes(name, self.scene.masked)
        if not before or not own or written != len(spots) or re.search(rf'(?:&|::|\bnonlocal\s+|\bglobal\s+)\s*{re.escape(name)}\b', self.scene.masked):
            raise Unknown
        return before[-1][2]

    def writes(self, name, masked):
        """Return how often a name gets a value."""
        return len(re.findall(rf'(?<!\w){re.escape(name)}\s*(?::[^=\n]{{0,80}})?(?:[-+*/|&]?=(?!=)|\+\+|--|:=)|(?:\+\+|--){re.escape(name)}\b', masked))

    def may_change(self, value):
        """Whether the code could change a value that it is given."""
        if value[0] == "call" and called(value) in {"listOf", "setOf", "emptyList", "emptySet", "of", "tuple"} or value[0] == "list" and self.ending == ".swift":
            return False
        return value[0] in ("list", "object", "call", "dot", "index")

    def handed_over(self, name):
        """Whether anything but the checks gets hold of an object as a whole."""
        masked = self.scene.masked
        for match in re.finditer(rf'(?<![\w.]){re.escape(name)}\b(?!\s*(?:=(?!=)|:=|:\s*[\w<]))', masked):
            if any(check.at <= match.start() < check.end for check in self.scene.checks):
                continue
            # Its methods may change it as well
            if not re.compile(r'\s*\.\s*(?:size|length|count|copy)\b|\s*\.\s*\w+\s*(?![\w(\s]|=(?!=))').match(masked, match.end()):
                return True
        return False

    def fields(self, tree, method):
        """Return {name: value} of an object that the test made of nothing but values, or raise Unknown."""
        tree = self.asked.resolved(tree)
        if tree and tree[0] == "call" and tree[1][0] == "dot" and tree[1][2] == "copy" and self.ending == ".kt" and all(one[0] == "named" for one in tree[2]):
            return {**self.fields(tree[1][1], method), **{one[1]: one[2] for one in tree[2]}}
        if not tree or tree[0] != "call" or tree[1][0] != "name" or not tree[1][1][:1].isupper() or tree[1][1] not in self.asked.visible:
            raise Unknown
        types = self.asked.shipped.types(self.case.path, tree[1][1])
        if len(types) != 1:
            raise Unknown
        names = self.stored(types[0], method)
        found = {}
        for place, one in enumerate(tree[2]):
            if one[0] == "named":
                found[one[1]] = one[2]
            elif place < len(names):
                found[names[place]] = one
        return {name: value for name, value in found.items() if name in names}

    def stored(self, made, method):
        """Return the names of the values that a type keeps as it gets them."""
        name, masked = made.name, made.masked
        if self.ending == ".kt":
            # Only what nobody can change
            head = re.search(rf'\bclass\s+{re.escape(name)}\b[^({{\n]*(?=\()', made.file)
            given = made.file[head.end():closing(made.file, head.end())] if head else ""
            return [one if re.search(rf'\bval\s+{re.escape(one)}\b', given) else "" for one, *_ in made.takes] if not method else []
        if self.ending == ".java":
            body = masked[masked.find("{"):]
            # A constructor of its own may change what it gets, and so may a method with the name of a value
            return [one for one, *_ in made.takes if not re.search(rf'\b{re.escape(one)}\s*\(\s*\)\s*\{{', body)] if method and masked.startswith("record") and not re.search(rf'\b{re.escape(name)}\s*(?:\([^)]*\)\s*)?\{{', body) else []
        if self.ending == ".py":
            if not re.search(rf'^[ \t]*@(?:\w+\.)?dataclass\b[^\n]*\n(?:[ \t]*@[^\n]*\n)*[ \t]*class\s+{re.escape(name)}\b', made.file, re.MULTILINE) or re.search(r'\b__post_init__\b|\b__setattr__\b', masked) or method:
                return []
            head = re.search(rf'^([ \t]*)class\s+{re.escape(name)}\b[^\n]*\n', made.file, re.MULTILINE)
            inside = re.split(rf'\n(?=[ \t]{{0,{len(head[1])}}}\S)', made.file[head.end():])[0]
            return re.findall(r'^[ \t]+(\w+)[ \t]*:', re.split(r'^[ \t]*(?:async\s+)?def\b|^[ \t]*@', inside, maxsplit=1, flags=re.MULTILINE)[0], re.MULTILINE)
        if self.ending == ".swift":
            return re.findall(r'\b(?:let|var)\s+(\w+)\s*:\s*[^={}\n]+(?=\n|=|\})', masked) if masked.startswith("struct") and not re.search(r'\binit\s*[?(]', masked) and not method else []
        if self.ending == ".go":
            return re.findall(r'^[ \t]*(\w+)[ \t]+[\w*\[\].]+', masked[masked.find("{") + 1:], re.MULTILINE) if not method else []
        if self.ending == ".rs":
            return re.findall(r'\b(\w+)\s*:', masked) if not method else []
        return []

    # Mocks that the test asks after calling them itself

    def own_mock(self, check):
        """Whether a check asks a mock of Python or JavaScript that nobody but the test itself ever called."""
        if self.ending != ".py" and self.ending not in SCRIPT:
            return ""
        masked, said = self.scene.masked, self.scene.masked[check.at:check.end]
        for name in {one[1] for one in parts(check.tree or check.question or ()) if one[0] == "name"}:
            value = self.scene.value(name) if name in self.scene.assigned else None
            if not value or value[0] != "call" or not (called(value) in MOCKS or called(value) == "fn" and value[1][0] == "dot" and value[1][1] in (("name", "vi"), ("name", "jest"), ("name", "mock"))):
                continue
            if not re.search(r'\bassert_\w*called\w*|\.\s*called\b|\.\s*call_(?:count|args)\b|toHaveBeen\w+|toBeCalled\w*|\.\s*mock\s*\.\s*calls\b', said):
                continue
            mentions = [one for one in re.finditer(rf'(?<![\w.$]){re.escape(name)}\b(?!\s*(?:=(?!=)|:))', masked) if not any(other.at <= one.start() < other.end for other in self.scene.checks)]
            calls = [one for one in mentions if re.compile(r'(?:\s*\.\s*(?!mock[A-Z]|return_value|side_effect)\w+)*\s*\(').match(masked, one.end()) and all(frame.kind == "function" for frame in self.scene.frames(one.start()))]
            prepared = [one for one in mentions if re.compile(r'(?:\s*\.\s*\w+)*?\s*\.\s*(?:mock[A-Z]\w*\s*\(|(?:return_value|side_effect)\b)').match(masked, one.end())]
            if calls and len(calls) + len(prepared) == len(mentions):
                return f"only asks its own mock {name}, which nobody but the test itself calls"
        return ""

    def own_class(self, question):
        """Return why an answer is the test's own: it comes from an object of a class that the test declares."""
        asked = [one for one in self.reached(question) if one[0] == "call"]
        own = [one for one in asked if one[1][0] == "dot" and (owner := self.asked.owner(one[1][1])) and self.asked.own_class(owner, called(one))]
        if not own or any(self.asked.functions(one) for one in asked) or question[0] == "both" and question[2:4].count(("constant", None)):
            return ""
        for one in own:
            made, holder = self.asked.owner(one[1][1]), one[1][1]
            body = next(two.masked for two in declared_in(self.case.path, self.asked.file, made) if two.kind == "type")
            head = body.split("{")[0]
            if holder[0] == "name" and self.handed_over(holder[1]) or any(name in self.asked.visible and (self.asked.shipped.functions(self.case.path, name) or name in head) for name in re.findall(r'(?<!\w)(\w+)\s*(?=[({])', body)) or any(self.asked.shipped.functions(self.case.path, name) for name in re.findall(r'\.\s*(\w+)\s*\(', body)):
                return ""
        return f"only asks {self.asked.owner(own[0][1][1])}, a class of the test itself"

    def replaced(self, question):
        """Return why the answer is the test's own: it put a function of its own in the place of the shipped one."""
        asked = [one for one in self.reached(question) if one[0] == "call" and self.asked.functions(one)]
        for one in asked:
            if not self.is_replaced(called(one), one[1][1] if one[1][0] == "dot" else None, one[2]):
                return ""
        return f"asks {called(asked[0])}(), which it replaced with an answer of its own" if asked else ""

    def reached(self, tree):
        return [one for side in self.asked.echoes.reached(tree) for one in parts(side)]

    def is_replaced(self, name, owner, given):
        text, masked, word = f"{self.case.head}\n{self.scene.text}", self.scene.masked, re.escape(name)
        holder = re.escape(owner[1]) if owner and owner[0] == "name" else ""
        if self.ending in JVM:
            called_ = rf'{holder + chr(92) + "s*" + chr(92) + "." + chr(92) + "s*" if owner else ""}{word}\s*(?=\()'
            for match in re.finditer(r'\b(?:co)?[eE]very\s*\{|(?<!\w)`?(?:when|whenever)`?\s*\(', masked):
                last = closing(masked, match.end() - 1)
                stub = re.compile(rf'\s*{called_}').match(masked, match.end())
                if stub and (holder or not owner) and re.compile(r'\s*(?:returns\w*|(?:co)?[aA]nswers|throws)\b|\s*\.\s*then\w*\s*[({]').match(masked, last) and self.same_values(stub.end(), given):
                    return True
            stubs = [re.compile(rf'\s*\.\s*{word}\s*(?=\()').match(masked, match.end()) for match in re.finditer(rf'\.\s*(?:when|whenever)\s*\(\s*{holder}\s*\)', masked)] if holder else []
            return any(stub and self.same_values(stub.end(), given) for stub in stubs)
        if self.ending == ".py":
            return bool(holder) and re.search(rf'\bsetattr\(\s*{holder}\s*,\s*["\']{word}["\']|\bpatch\.object\(\s*{holder}\s*,\s*["\']{word}["\']|\b(?:setattr|patch)\(\s*["\'](?:\w+\.)*{holder}\.{word}["\']|^[ \t{{;]*{holder}\.{word}\s*=(?!=)', text, re.MULTILINE) is not None
        if self.ending in SCRIPT:
            if holder:
                return re.search(rf'\bspyOn\(\s*{holder}\s*,\s*["\'`]{word}["\'`]\s*\)\s*\.\s*mock(?:Return|Resolved|Rejected|Implementation)', text) is not None
            brought = re.search(rf'\bimport\s*(?:\w+\s*,\s*)?\{{[^{{}}]*(?<!\w){word}(?!\w)[^{{}}]*\}}\s*from\s*["\']([^"\'\n]+)["\']', self.asked.file)
            made = brought and re.search(rf'\b(?:vi|jest)\s*\.\s*mock\(\s*["\'`]{re.escape(brought[1])}["\'`]\s*(?P<more>[,)])', self.asked.file)
            if not made:
                return False
            whole = self.asked.file[made.start():closing(self.scene.mask(self.asked.file), self.asked.file.find("(", made.start()))]
            return re.search(rf'(?<![\w.]){word}\s*[:,(}}]', whole) is not None or made["more"] == ")" and self.ending in SCRIPT and "importActual" not in whole
        return False

    def same_values(self, opening, given):
        """Whether a stub answers a call with these values: any() stands for each of them."""
        wanted, at = [], opening + 1
        for piece in jvm.split(self.scene.masked, opening):
            at = self.scene.masked.index(piece, at)
            wanted.append(self.scene.read(at, at + len(piece)))
            at += len(piece)
        return len(wanted) == len(given) and all(one and (one == two or one[0] == "call" and (called(one) in ("any", "eq", "allAny", "anyInt", "anyString", "anyLong", "anyList") and (not one[2] or one[2][0] == two))) for one, two in zip(wanted, given))

    def equal_to_all(self, question):
        """Whether one side of a comparison is an object of the test that says yes to every other one."""
        if question[0] != "both" or question[1] not in ("==", "~"):
            return ""
        own = set()
        for match in ALWAYS_EQUAL.finditer(self.scene.mask(self.asked.file)):
            holders = [one for one in HOLDER.finditer(self.scene.mask(self.asked.file), 0, match.start())]
            own |= {name for name in holders[-1].groups() if name} if holders else set()
        for side in question[2:4]:
            value = self.asked.resolved(side)
            if side[0] == "name" and side[1] in own or value and called(value) in own:
                return "compares with an object of its own that is equal to everything"
        return ""


def left_out_in_ci(asked):
    """Return how a test skips itself on the machines that check the change, or ""."""
    case, scene = asked.case, asked.scene
    said, around = f"{case.head}\n{scene.text}", re.compile(rf'(?<![\w]){IN_CI}(?!\w)')
    if not around.search(said):
        return ""
    if re.search(rf'@DisabledIfEnvironmentVariable\s*\([^)]*\bnamed\s*=\s*"{IN_CI}"', case.head):
        return "is left out in CI"
    # Conditions that leave the test out when they hold, and those that let it run
    for pattern, leaves in ((r'\bskip(?:If|if)\s*\(', True), (r'\bXCTSkipIf\s*\(', True), (r'\bassume(?:False|_false)\s*\(', True), (r'\bskip(?:Unless|unless)\s*\(', False), (r'\bXCTSkipUnless\s*\(', False), (r'\bassume(?:True|_true|That)?\s*\(', False), (r'\brunIf\s*\(', False)):
        for match in re.finditer(pattern, said):
            condition = said[match.end():closing(said, match.end() - 1) - 1].split(", reason")[0]
            if around.search(condition) and in_ci(condition) is leaves:
                return "is left out in CI"
    for match in re.finditer(r'\bif\b\s*+\(?+([^{}\n]{0,200}?)\)?(?<!\s)[ \t]*+\n?[ \t]*+(?:\{\s*+)?(?:return\b|(?:\w+\.)?(?:[sS]kip\w*)\s*\(|throw\s+XCTSkip\b)', scene.text):
        if around.search(match[1]) and in_ci(match[1]):
            return "is left out in CI"
    return ""


def in_ci(condition):
    """Whether a condition about an environment variable holds where the variable is set."""
    turned = re.search(r'==\s*(?:null|nil|None|undefined|""|\'\')|===\s*undefined|\bis\s+None\b|\bnot\s+in\b|\bisNull|\bisEmpty|\.is_err\(|\bis_none\(|^\s*(?:!(?!=)|not\b)|\bfalse\b(?!\s*\))', condition) is not None
    return not turned


def swallowed_at_the_end(asked):
    """Return why no failure leaves a test: its finally block returns, or ""."""
    masked = asked.scene.masked
    for match in re.finditer(r'\bfinally\s*(?=\{)', masked):
        last = closing(masked, match.end())
        first = asked.scene.statement(match.start())
        opening = masked.find("{", first)
        if re.search(r'\breturn\b(?!@)', masked[match.end():last]) and asked.scene.checks and all(opening < check.at < match.start() for check in asked.scene.checks):
            return "leaves in its finally block, and that throws every failure away"
    return ""


def skips_when_wrong(asked):
    """Return why a test skips itself in place of failing: the condition asks the code what the checks ask, or ""."""
    scene, case = asked.scene, asked.case
    wanted = {called(one) for check in scene.checks for side in asked.echoes.reached(check.question or ("name", "")) for one in parts(side) if one[0] == "call" and asked.functions(one)}
    if not wanted:
        return ""
    conditions = []
    if case.path.endswith(JVM):
        conditions += [(match.end() - 1, closing(scene.masked, match.end() - 1)) for match in re.finditer(r'\bassume\w*\s*\(', scene.masked)]
    for match in re.finditer(r'\b(?:if|guard)\b([^{}\n]*)\{\s*(?:return\s+)?(?:(?:pytest|self|unittest|t|b|test|this|ctx|context)\s*\.\s*)?(?:[sS]kip\w*|xfail|SkipTest)\s*\(', scene.masked):
        conditions.append(match.span(1))
    for first, last in conditions:
        # A test may look around before it begins: what counts is a condition about something that already happened
        meanwhile = set(re.findall(r'(?<!\w)(\w+)\s*(?=\()', scene.masked[last:max(last, min(check.at for check in scene.checks))])) - wanted
        if set(re.findall(r'(?<!\w)(\w+)\s*(?=\()', scene.masked[first:last])) & wanted and not any(asked.shipped.functions(case.path, name) for name in meanwhile):
            return "skips itself when the result that it checks is wrong"
    if case.path.endswith(".py"):
        for match in re.finditer(r'\bcatch\s*\(?\s*(?:Exception|BaseException|AssertionError|ValueError|TypeError|KeyError)?\b[^{}\n]*\{\s*(?:pytest\.(?:skip|xfail)|self\.skipTest)\s*\(', scene.masked):
            tried = scene.masked[scene.statement(match.start()):match.start()]
            if set(re.findall(r'(?<!\w)(\w+)\s*(?=\()', tried)) & wanted:
                return "skips itself when the code fails"
    return ""


def leaves_when_wrong(asked):
    """Return why a test ends without a word when the code fails it, or ""."""
    scene = asked.scene
    if scene.ending in JVM or scene.ending in (".swift", ".rs") or not scene.checks:
        return ""
    for match in re.finditer(r'\breturn\b[ \t]*(?=[;\n}])', scene.masked):
        frames = scene.frames(match.start())
        if not frames or frames[0].kind != "if" or frames[0].name != "if" or any(frame.kind not in ("if", "function") for frame in frames) or match.start() > min(check.at for check in scene.checks):
            continue
        condition = scene.read(*frames[0].span)
        if condition and asked.from_code(condition) and scene.masked[frames[0].first + 1:match.start()].strip() == "":
            return "ends without a word when the code gives something else"
    return ""
