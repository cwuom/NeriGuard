"""What the checks of a test ask, in one form for all languages, and which code stands around each of them.

assertFalse(a == b), expect(a).not.toBe(b), if a == b { t.Fatal() } and assert a != b all ask ("both", "!=", a, b).
"""

from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property, lru_cache
import re

from . import jvm, outline, python_tests
from .braces import with_braces
from .expression import LISTS, NOTHING as EMPTY_LISTS, Reader, called, parts
from .language import closing, suffix
from .outline import SCRIPT


JVM = (".kt", ".java")
# A line that goes on: the next one starts like this, or this one ends like that
GOES_ON = re.compile(r'\s*(?:\??\.(?!\.)|\?:|\?(?![.\w])|&&|\|\||[-+*/%](?![-+/*=])|:(?!:)|==|!=|[<>]=?\s|(?:as|is|in|zip|to|until|and|or)\b|\{(?=[ \t]*\n)(?<=\{))')
OPEN_END = re.compile(r'(?:[-+*/%=,.(\[&|?:<>]|->|=>|\b(?:as|is|in|to|until|and|or|not|return|await|try|new|zip))\s*$')
BRACKET = re.compile(r'[(){}\[\];\n]')
NAMES = r'(?:(?:\w+[ \t]*(?::[^=\n(){}]{1,200}?)?[ \t]*,[ \t]*)*\w+)'
ASSIGNS = re.compile(rf'(?:^|(?<=[;{{}}(\n]))[ \t]*+(?:(?:private|protected|internal|public|static|final|lateinit|readonly|override|const(?=[ \t]+val\b)|@\w+(?:\([^()\n]*\))?|self\.|this\.)[ \t]*)*'
                     rf'(?P<word>(?:va[lr]|const|let(?:[ \t]+mut)?|var|if[ \t]+(?:let|var)|if(?=[ \t][^=\n{{;]*:=)|(?!return\b|throw\b|else\b|new\b|await\b)[A-Za-z][\w.]*(?:<[^=\n;(){{}}]*>)?(?:\[\])*(?=[ \t]+\w+[ \t]*=))[ \t]+)?'
                     rf'(?P<open>[(\[{{]?)[ \t]*(?P<names>{NAMES})[ \t]*[)\]}}]?[ \t]*(?::[^=\n;{{}}]{{1,200}}?)?[ \t]*(?::=|(?<![=!<>+\-*/%&|^])=(?![=>~]))[ \t\n]*', re.MULTILINE)
# What may hold a field: a type, a module of Rust, a group of tests
TYPE = re.compile(r'\b(?:class|object|interface|enum|struct|extension|record|mod|describe|context|suite)\b')
HEAD = re.compile(r'\s*+(?:else\s++)?(for|while|if)\s*+(?=\()')
CHANGED = r'(?:(?:\+\+|--)\s*{name}\b|\b{name}\s*(?:\+\+|--|[-+*/%|&^]=)|\b{name}\s*\??\.\s*(?:add|push|append|insert|put|remove|clear|offer|enqueue|incrementAndGet|getAndIncrement|addAndGet|set|store|fetch_add|Add|complete|resolve|send|trySend)\w*\s*[(]|\b{name}\s*(?:\[[^\]\n]*\]\s*|\.\s*(?:value|current)\s*)[-+]?=(?!=)|(?<![\w.]){name}\s*(?::)?=(?![=>]))'
# In translated Python every check is a call
CHECK_PYTHON = re.compile(r'(?<![\w.])(?:assert|fail|raises|warns)\s*\(|\.\s*(?P<name>assert\w*|fail)\s*(?=\()|\b(?:pytest\s*\.\s*)(?:fail|raises|warns)\s*\(')
FAILS = re.compile(r'(?:(?<![\w.])|\b(?:Assert|Assertions|TestCase|pytest|expect|assert|vi|t)\s*\.\s*)fail\w*\s*[({]|\bfail\s*\(|\bXCTFail\s*\(|\bIssue\s*\.\s*record\s*\(|\bthrow\b|\bpanic!?\s*\(|\bunreachable!?\s*\(|\bdone\s*\(\s*(?:new\b|\w)|\breject\s*\(|\berror\s*\(|(?<![\w.])\w*[tT]\s*\.\s*(?:Error|Fatal|Fail)\w*\s*\(')
MOCK_QUESTION = re.compile(r'^(?:co)?[vV]erify')


def end_of_statement(masked, start, limit=None):
    """Return where the statement ends in which an offset stands."""
    at, limit = start, len(masked) if limit is None else limit
    while match := BRACKET.search(masked, at, limit):
        if match[0] in "({[":
            at = min(limit, closing(masked, match.start()))
        elif match[0] == "\n":
            if not masked[start:match.start()].strip() or OPEN_END.search(masked, max(start, match.start() - 60), match.start()) or GOES_ON.match(masked, match.end(), limit):
                at = match.end()
            else:
                return match.start()
        else:
            return match.start()
    return limit


@dataclass(frozen=True)
class Check:
    at: int
    end: int
    # What has to hold, or None when nobody can read it here
    question: tuple | None
    # The whole expression, with the name of the check
    tree: tuple | None
    fails: bool = False


@dataclass(frozen=True)
class Frame:
    """Code around a check: kind is "catch", "try", "loop", "if", "call", "function", "class" or "kept"."""
    kind: str
    first: int
    last: int
    # The function that is called with this code, the name of the function, or the name of the value that keeps it
    name: str = ""
    # Where the condition, the list of a loop, or the whole call starts and ends
    span: tuple = (0, 0)


@lru_cache(maxsize=64)
def scene_of(path, file):
    """All tests of a file have the same text around them."""
    return Scene(path, file)


class Scene:
    """One test, read with braces in every language."""

    def __init__(self, path, body, file=""):
        self.path, self.ending = path, suffix(path)
        self.kotlin, self.script = self.ending in JVM, self.ending in SCRIPT
        self.text = body
        if self.ending == ".py":
            self.text = with_braces(body)
            self.masked = python_tests.mask_python(self.text) if self.text is not None else ""
            self.text = self.text or ""
        else:
            self.masked = self.mask(body)
        self.file = file
        self.blocks = self.ending in (".kt", ".swift")

    def mask(self, text):
        if self.ending in JVM:
            return jvm.mask(text, templates=self.ending == ".kt", keep_template_code=self.ending == ".kt")
        return python_tests.mask_python(text) if self.ending == ".py" else outline.LANGUAGES[self.ending].mask(text)

    def read(self, first, last):
        """Return the tree of the expression between two offsets."""
        reader = Reader(self.masked, self.text, first, last, self.blocks)
        reader.half_open = self.ending == ".rs"
        return reader.whole()

    def reads_from(self, first, last):
        """Return (the tree of the expression that starts at an offset, where it ends), or (None, last)."""
        tree = self.read(first, last)
        return tree, last

    @cached_property
    def assigned(self):
        """Return {name: [(offset, end, tree of the value or None)]} of the values that the test keeps."""
        return self.kept_in(self)

    @cached_property
    def outside(self):
        """Return the same for the file around the test, without what stands inside of functions."""
        if not self.file:
            return {}
        # With braces a file of Python has its fields in functions, where they are written with self in front
        whole = scene_of(self.path, self.file)
        words = set(re.findall(r'\w+', self.masked)) - set(self.assigned)
        # Another function of the test class may write to a field; an object of the code stays the same object
        made = lambda value: value and value[0] == "call" and called(value) not in {*LISTS, *EMPTY_LISTS, "ArrayList", "HashMap", "HashSet", "LinkedList", "Vec", "Map"}
        return {name: found for name, found in whole.assigned.items() if len(found) == 1 and (name not in words or whole.is_field(found[0][0]) and (made(found[0][2]) or not whole.changed(name)))}

    def is_field(self, at):
        """Whether something stands beside the functions of a file, and not in one of them."""
        depth = 0
        while at > 0 and self.ending != ".py":
            at -= 1
            depth += {"}": 1, "{": -1}.get(self.masked[at], 0)
            if depth < 0:
                if not TYPE.search(self.masked[self.statement(at):at]):
                    return False
                depth = 0
        return True

    @staticmethod
    def kept_in(scene):
        found = {}
        for match in ASSIGNS.finditer(scene.masked):
            names = [one.split(":")[0].strip() for one in match["names"].split(",")]
            end = end_of_statement(scene.masked, match.end())
            opening = scene.masked.find("{", match.end(), end) if (match["word"] or "").strip() in ("if", "if let", "if var") else -1
            stop = opening if opening >= 0 else end
            tree = scene.read(match.end(), stop)
            values = tree[1] if tree and tree[0] == "list" and len(names) > 1 and len(tree[1]) == len(names) else None
            if len(names) > 1 and not values and "," in scene.masked[match.end():stop]:
                values = scene.several(match.end(), stop, len(names))
            for place, name in enumerate(names):
                value = values[place] if values else tree if len(names) == 1 else ("item", tree, place) if tree else None
                found.setdefault(name, []).append((match.start(), stop, value))
        return found

    def several(self, first, last, count):
        """Read want, got := a, b."""
        found, depth, start = [], 0, first
        for match in re.compile(r'[(){}\[\],]').finditer(self.masked, first, last):
            depth += {",": 0}.get(match[0], 1 if match[0] in "({[" else -1)
            if match[0] == "," and depth == 0:
                found.append(self.read(start, match.start()))
                start = match.end()
        found.append(self.read(start, last))
        return found if len(found) == count else None

    def value(self, name):
        """Return the tree of a value that is written only once, in the test or around it, or None."""
        spots = self.assigned.get(name)
        if spots:
            return spots[0][2] if len(spots) == 1 and not self.changed(name) else None
        spots = self.outside.get(name)
        return spots[0][2] if spots else None

    def changed(self, name):
        """Whether the test writes a value more than once, or puts something into it."""
        return len(re.findall(CHANGED.format(name=re.escape(name)), self.masked)) > 1

    @cached_property
    def starts(self):
        return [0] + [match.end() for match in re.finditer(r'\n', self.masked)]

    def statement(self, offset):
        """Return where the statement around an offset starts, in the block that holds it."""
        depth, at = 0, offset
        while at > 0:
            at -= 1
            character = self.masked[at]
            if character in ")}]":
                if character == "}" and depth == 0 and "\n" in self.masked[at + 1:offset] and not GOES_ON.match(self.masked, self.masked.find("\n", at + 1) + 1) and self.masked[at + 1:self.masked.find("\n", at + 1)].strip() == "":
                    return at + 1
                depth += 1
            elif character in "({[":
                if depth == 0:
                    return at + 1
                depth -= 1
            elif character == ";" and depth == 0:
                return at + 1
            elif character == "\n" and depth == 0 and not OPEN_END.search(self.masked, max(0, at - 60), at) and not GOES_ON.match(self.masked, at + 1):
                return at + 1
        return 0

    @cached_property
    def checks(self):
        """Return the checks that are written in the test itself."""
        if self.ending == ".py":
            return self.python_checks()
        found = []
        if self.ending in JVM:
            offsets = [match.start() for match in jvm.CHECK.finditer(self.masked) if not match[0].startswith(("require", "check"))]
        else:
            offsets = [offset for offset, kind in outline.LANGUAGES[self.ending].checks(self.masked, 0, len(self.masked)) if kind != "weak"]
        for offset in offsets:
            if any(one.at < offset < one.end and not one.fails and not self.holds_code(one, offset) for one in found):
                # assertEquals(1, assertNotNull(x).size) is one check
                continue
            found.append(self.check(offset))
        return found

    def holds_code(self, check, offset):
        """Whether an offset stands in code that a check runs, as in assertAll({ ... })."""
        return self.masked.rfind("{", check.at, offset) > self.masked.rfind("}", check.at, offset)

    def python_checks(self):
        found = []
        for match in CHECK_PYTHON.finditer(self.masked):
            start = self.statement(match.start()) if match["name"] else match.start()
            start += len(self.masked[start:]) - len(self.masked[start:].lstrip())
            if not any(one.at <= start < one.end and one.tree for one in found):
                found.append(self.check(start))
        return found

    def check(self, offset):
        start = offset
        infix = self.masked.startswith("should", offset)
        if infix:
            start = self.statement(offset)
        end = end_of_statement(self.masked, start)
        fails = FAILS.match(self.masked, start) is not None
        if self.ending == ".go" and fails:
            conditions = simple(self.conditions(start))
            return Check(start, end, conditions, None, not conditions)
        tree = self.read(start, end)
        return Check(start, end, simple(asks(tree)) if tree and not fails else None, tree, fails)

    def conditions(self, offset):
        """Return what has to hold in Go so that a test does not come to this place, or None."""
        found = None
        for frame in self.frames(offset):
            if frame.kind != "if":
                break
            tree = self.read(*frame.span)
            if tree is None:
                return None
            found = negated(tree) if found is None else ("both", "or", negated(tree), found)
        return found

    def frames(self, offset):
        """Return the code around an offset, from the inside out."""
        found, depth, at = [], 0, offset
        while at > 0:
            at -= 1
            character = self.masked[at]
            if character in ")}]":
                depth += 1
            elif character in "({[":
                if depth:
                    depth -= 1
                    continue
                frame = self.brace(at) if character == "{" else self.bracket(at) if character == "(" else None
                if frame:
                    found.append(frame)
        return self.without_braces(offset) + found

    def without_braces(self, offset):
        """Return the heads in front of a statement that stands without braces: for (x in list) assertEquals(1, x)."""
        if self.ending not in (*JVM, *SCRIPT):
            return []
        found, start = [], self.statement(offset)
        while True:
            head = HEAD.match(self.masked, start, offset)
            if head and closing(self.masked, head.end()) <= offset:
                opening = head.end()
            else:
                before = self.masked[:start].rstrip()
                opening = self.opened(len(before) - 1) if before.endswith(")") and (not found or start < found[-1][0]) else -1
                head = re.search(r'(?<![\w.}])(?<!\}\s)(for|while|if)\s*$', self.masked[max(0, opening - 200):opening]) if opening >= 0 else None
                if not head:
                    return [frame for _, frame in found][::-1]
            after = closing(self.masked, opening)
            if self.masked[after:].lstrip()[:1] == "{":
                return [frame for _, frame in found][::-1]
            word, last = head[1], end_of_statement(self.masked, after)
            found.append((opening, Frame("loop", after, last, word, self.of_loop(opening, after)) if word != "if" else Frame("if", after, last, word, self.of_condition(opening, after))))
            if start >= after:
                return [frame for _, frame in found][::-1]
            start = after

    def opened(self, at):
        """Return where the bracket opens that closes at an offset, or -1."""
        depth = 0
        while at >= 0:
            depth += {")": 1, "(": -1}.get(self.masked[at], 0)
            if depth == 0:
                return at
            at -= 1
        return -1

    def bracket(self, at):
        before = self.masked[max(0, at - 300):at]
        name = re.search(r'(?<![\w$])([\w$]++)\s*+(?:<[^<>()]*+>)?\s*$', before)
        if not name or not before[:name.start()].endswith(".") and name[1] in ("if", "for", "while", "when", "switch", "catch", "return", "func", "function", "in", "of"):
            return None
        return Frame("call", at, closing(self.masked, at), name[1], (self.statement(at), at))

    def brace(self, at):
        """Say what the block is that opens at an offset."""
        start, last = self.statement(at), closing(self.masked, at)
        while self.ending == ".go" and self.masked[start - 1:start] == ";":
            # if got := f(); got != want {
            start = self.statement(start - 1)
        head = self.masked[start:at]
        said = head.strip()
        opening = start + len(head) - len(head.lstrip())
        if match := re.search(r'(?:^|\}\s*)catch\b(.*)$', said, re.DOTALL):
            return Frame("catch", at, last, "", (at - len(match[1]) - (len(head) - len(head.rstrip())), at))
        if re.search(r'(?:^|\}\s*)(?:try|do|unsafe)$', said):
            return Frame("try", at, last)
        if re.search(r'(?:^|\}\s*)(?:finally|else|loop|init|defer|autoreleasepool)$', said):
            return Frame("if", at, last, "else", (at, at)) if said.endswith("else") else None
        if match := re.match(r'(?:\w+[@:]\s*)?(for|while|if|guard|switch|when|match|with|func|function|fun|def|class|struct|object|interface|enum)\b', said):
            word = match[1]
            if word in ("for", "while"):
                return Frame("loop", at, last, word, self.of_loop(opening + match.end(), at))
            if word in ("if", "switch", "when", "match", "guard"):
                return Frame("if", at, last, word, self.of_condition(opening + match.end(), at))
            if word in ("func", "function", "fun", "def"):
                name = re.match(r'(?:async\s+)?(?:function|func|fun|def)\b\s*\*?\s*(?:<[^>]*>\s*)?(\w+)', said)
                return Frame("function", at, last, name[1] if name else "")
            if word in ("class", "struct", "object", "interface", "enum"):
                name = re.match(r'(?:enum\s+class|enum\s+struct|\w+)\s+(\w+)', said)
                return Frame("class", at, last, name[1] if name else "")
            return None
        if re.search(r'(?:[=(,:]|\breturn)\s*(?:object\b[^{}]*|new\s+[\w.]+\s*(?:<[^{}]*>)?\s*\([^{}]*\))$|(?:=|\breturn)\s*class\b[^{}]*$', said):
            return Frame("class", at, last)
        if re.match(r'(?:async\s+)?function\b', said):
            return Frame("function", at, last, (re.match(r'(?:async\s+)?function\s*\*?\s*(\w+)', said) or ["", ""])[1])
        if match := re.match(r'(?:\}\s*)?else\s+if\b', said):
            return Frame("if", at, last, "if", self.of_condition(opening + match.end(), at))
        if self.masked[start - 1:start] in ("(", ",") or re.search(r'(?:=>|\bfunc\s*\([^()]*(?:\([^()]*\)[^()]*)*\)[^{}()]*|\bfunction\s*\([^()]*\)|->)$', said):
            kept = re.match(r'(?:(?:const|let|va[lr]|var|final|Runnable|\w+(?:<[^=]*>)?)\s+)?(\w+)\s*(?::[^=]*)?(?::=|=)(?!=)', said)
            if kept and not (self.ending == ".kt" and self.masked[start - 1:start] in ("(", ",")):
                return Frame("kept", at, last, kept[1], (start, last))
            if re.match(r'(?:go|defer)\s+func\b', said):
                return Frame("call", at, last, said.split()[0], (start, last))
            # The brackets around it say who gets this code
            return None
        name = jvm.label_of(self.masked, at) if self.blocks else ""
        if name:
            return Frame("call", at, last, name, (start, at))
        kept = re.search(r'(?:^|\s)(\w+)\s*(?::[^=\n]*)?=$', said)
        return Frame("kept", at, last, kept[1], (start, last)) if kept else None

    def of_loop(self, first, last):
        """Return where the list of a loop stands: for (x in here), for x in here, for _, x := range here."""
        inside = self.masked[first:last]
        bare = inside.strip()
        if bare.startswith("(") and closing(self.masked, first + inside.index("(")) >= last - (len(inside) - len(inside.rstrip())):
            first, last = first + inside.index("(") + 1, first + inside.rindex(")")
        match = re.compile(r'[^;{}]*?(?:\bin\b|\bof\b|\brange\b|(?<!:):(?!:|=))\s*').match(self.masked, first, last)
        return (match.end(), last) if match and ";" not in self.masked[first:last] else (first, last)

    def of_condition(self, first, last):
        """Return where the condition stands, without the brackets around it and what Go does in front of it."""
        inside = self.masked[first:last]
        if inside.strip().startswith("(") and closing(self.masked, first + inside.index("(")) == first + len(inside.rstrip()):
            return first + inside.index("(") + 1, first + inside.rindex(")")
        semicolon = self.masked.rfind(";", first, last)
        return (semicolon + 1 if semicolon >= 0 else first, last)

    def line(self, offset):
        return bisect_right(self.starts, offset)


OPPOSITE = {"==": "!=", "!=": "==", "<": ">=", ">": "<=", "<=": ">", ">=": "<", "in": "not in", "not in": "in"}


def simple(tree):
    """Return a question without == true and == false, and with == for the functions that compare two values."""
    if tree and tree[0] == "call" and tree[1][0] == "dot":
        if tree[1][2] in ("DeepEqual", "Equal", "equals") and len(tree[2]) == 2 and tree[1][1][0] == "name":
            return "both", "==", *tree[2]
        if tree[1][2] == "equals" and len(tree[2]) == 1:
            return "both", "==", tree[1][1], tree[2][0]
    if tree and tree[0] == "one" and tree[1] == "not":
        inside = simple(tree[2])
        return negated(inside) if inside != tree[2] else tree
    if tree and tree[0] == "both" and tree[1] in ("==", "!="):
        for one, other in ((tree[2], tree[3]), (tree[3], tree[2])):
            if other[0] == "constant" and isinstance(other[1], bool) and one[0] in ("both", "one", "call"):
                return one if other[1] is (tree[1] == "==") else negated(one)
    return tree


def negated(tree):
    if tree is None:
        return None
    if tree[0] == "both" and tree[1] in OPPOSITE:
        return "both", OPPOSITE[tree[1]], tree[2], tree[3]
    if tree[0] == "both" and tree[1] in ("and", "or"):
        return "both", "or" if tree[1] == "and" else "and", negated(tree[2]), negated(tree[3])
    if tree[0] == "one" and tree[1] == "not":
        return tree[2]
    return "one", "not", tree


NOTHING = ("constant", None)
MESSAGE = ("text", "filled")
# {name of a check without its framework: (sign, the value that stands on the right when only one is given)}
COMPARES = {
    "equals": "==", "equal": "==", "eq": "==", "same": "==", "contentequals": "==", "arrayequals": "==", "strictequal": "==", "deepequal": "==", "deepstrictequal": "==", "identical": "==", "is": "==", "iterableequals": "==", "linesmatch": "==", "listequal": "==", "dictequal": "==",
    "countequal": "==", "sequenceequal": "==", "equalvalues": "==", "exactly": "==", "notequals": "!=", "notequal": "!=", "ne": "!=", "notsame": "!=", "notidentical": "!=", "isnot": "!=", "lessequal": "<=", "lessorequal": "<=", "lessthanorequal": "<=", "less": "<", "lessthan": "<",
    "greater": ">", "greaterthan": ">", "greaterequal": ">=", "greaterorequal": ">=", "greaterthanorequal": ">=", "in": "in", "notin": "not in", "almostequal": "~", "indelta": "~"}
STATES = {"true": True, "false": False, "istrue": True, "isfalse": False, "": True, "ok": True, "that": True}
THERE = {"notnull": "!=", "isnotnull": "!=", "isnotnone": "!=", "notnil": "!=", "null": "==", "isnull": "==", "isnone": "==", "nil": "==", "exists": "!=", "isdefined": "!=", "defined": "!="}
MATCHERS = {
    "toBe": "==", "toEqual": "==", "toStrictEqual": "==", "isEqualTo": "==", "isSameAs": "==", "isSameInstanceAs": "==", "isNotEqualTo": "!=", "isNotSameAs": "!=", "toBeLessThan": "<", "toBeLessThanOrEqual": "<=", "toBeGreaterThan": ">", "toBeGreaterThanOrEqual": ">=",
    "isLessThan": "<", "isLessThanOrEqualTo": "<=", "isAtMost": "<=", "isGreaterThan": ">", "isAtLeast": ">=", "isGreaterThanOrEqualTo": ">=", "equal": "==", "eql": "==", "equals": "==", "toBeCloseTo": "~"}
INFIX = {"shouldBe": "==", "shouldNotBe": "!=", "shouldBeLessThanOrEqual": "<=", "shouldBeLessThan": "<"}


def asks(tree):
    """Return what has to hold so that a check passes, or None."""
    if tree[0] == "both" and tree[1].startswith("should"):
        return ("both", INFIX[tree[1]], tree[2], tree[3]) if tree[1] in INFIX else None
    if tree[0] == "one" and tree[1] == "await":
        return asks(tree[2])
    if tree[0] != "call":
        return None
    chained = matched(tree)
    if chained is not None:
        return chained or None
    name = called(tree)
    owner = tree[1][1] if tree[1][0] == "dot" else None
    given = [one for one in tree[2] if not (one[0] == "named" and one[1] in ("message", "msg", "msgAndArgs"))]
    if wide := next((one[2] for one in given if one[0] == "named" and one[1] in ("accuracy", "delta", "absoluteTolerance")), None):
        plain = [one[2] if one[0] == "named" else one for one in given if not (one[0] == "named" and one[1] in ("accuracy", "delta", "absoluteTolerance", "places"))]
        return ("both", "~", plain[0], plain[1], wide) if len(plain) > 1 else None
    given = [one[2] if one[0] == "named" else one for one in given]
    given = [("lambda", (), None) if one[0] == "lambda" else one for one in given]
    if name in ("Equal", "NotEqual", "True", "False", "Nil", "NotNil", "Less", "LessOrEqual", "Greater", "GreaterOrEqual", "EqualValues", "Exactly", "Same", "NotSame", "InDelta") and owner and owner[-1] in ("assert", "require", "is", "must"):
        given = given[1:] if given and given[0][0] == "name" and re.fullmatch(r'\w*[tT]', str(given[0][1])) else given
    bare = re.sub(r'^(?:XCTA|a)ssert', "", name).lower().replace("_", "") if name not in ("expect", "require") else ""
    if name == name.lower() and name not in ("assert", "expect", "require", "ok") and owner is None and not name.startswith("assert"):
        return None
    if bare in STATES:
        if len(given) > 1:
            given = without_message(given)
        return None if not given else given[0] if STATES[bare] else negated(given[0])
    if bare in THERE:
        if len(given) > 1:
            given = without_message(given)
        return ("both", THERE[bare], given[0], NOTHING) if given else None
    if bare in COMPARES and len(given) > 1:
        if len(given) > 2:
            if given[0][0] in MESSAGE and given[1][0] not in MESSAGE or len(given) > 3:
                given = given[1:]
            elif given[0][0] in MESSAGE and given[1][0] in MESSAGE and given[2][0] not in (*MESSAGE, "number"):
                # A message, an expected text and a result, or two texts and a message in a name
                given = given[1:]
            elif given[2][0] not in (*MESSAGE, "number", "lambda"):
                return None
            elif given[2][0] == "number" and COMPARES[bare] == "==":
                return "both", "~", given[0], given[1], given[2]
        return "both", COMPARES[bare], given[0], given[1]
    if bare in ("isinstance", "isnotinstance", "instanceof") and given:
        return "call", ("name", "isinstance"), tuple(given[:2])
    return None


def without_message(given):
    """Return the value in assertTrue(value, "text") or assertTrue("text", value), and nothing when nobody can say which one it is."""
    if given[0][0] in MESSAGE:
        return given[1:]
    return given[:1] if given[1][0] in (*MESSAGE, "lambda", "number", "constant", "list") else ()


def matched(tree):
    """Return what expect(x).not.toBe(y) or assertThat(x).isNull() asks, () for a matcher that is not known, or None when this is no such check."""
    chain, node = [], tree
    while node[0] in ("call", "dot"):
        if node[0] == "dot":
            chain.append((node[2], None))
            node = node[1]
        elif node[1][0] == "dot":
            chain.append((node[1][2], node[2]))
            node = node[1][1]
        else:
            break
    if node[0] != "call" or not chain or called(node) not in ("expect", "assertThat", "expectThat", "assert_that") or not node[2]:
        return None
    subject, turned = node[2][0], False
    for name, given in reversed(chain):
        if name in ("not",):
            turned = not turned
        if name == "rejects":
            return ()
        if name == "resolves":
            subject = "one", "await", subject
        if given is None:
            continue
        if name == "toBeCloseTo" and given:
            digits = given[1] if len(given) > 1 else ("number", 2)
            wide = digits[0] == "one" and digits[2][0] == "number" and isinstance(digits[2][1], int) and digits[2][1] < 300
            found = "both", "~", subject, given[0], ("number", 10 ** digits[2][1] / 2 if wide else 0)
        elif name == "toMatchObject" and given and given[0] == ("object", ()):
            found = "both", "==", subject, ("call", ("dot", ("name", "expect"), "anything"), ())
        elif name in ("toContain", "contains", "toMatch", "startsWith", "endsWith") and len(given) == 1:
            found = "call", ("dot", subject, "matches" if name == "toMatch" else name), (given[0],)
        elif name in MATCHERS and len(given) >= 1:
            found = "both", MATCHERS[name], subject, given[0][2] if given[0][0] == "named" else given[0]
        elif name in ("toBeNull", "toBeUndefined", "isNull", "isNotNull", "toBeDefined"):
            found = "both", "!=" if name in ("isNotNull", "toBeDefined") else "==", subject, NOTHING
        elif name in ("toBeTruthy", "isTrue"):
            found = subject
        elif name in ("toBeFalsy", "isFalse"):
            found = negated(subject)
        elif name in ("toHaveLength", "hasSize") and given:
            found = "both", "==", ("dot", subject, "length"), given[0]
        elif name == "toHaveBeenCalledTimes" and given:
            found = "both", "==", ("dot", subject, "calls"), given[0]
        elif name == "toHaveBeenCalled":
            found = "both", ">", ("dot", subject, "calls"), ("number", 0)
        elif name in ("toBeInstanceOf", "isInstanceOf", "isInstanceOfAny") and given:
            found = "call", ("name", "isinstance"), (subject, given[0])
        elif name in ("isEmpty", "isNotEmpty"):
            found = "call", ("dot", subject, name), ()
        else:
            return ()
        return negated(found) if turned else found
    return ()


def about(tree):
    """Return the names that a question is about."""
    return {one[1] for one in parts(tree) if one[0] == "name"}
