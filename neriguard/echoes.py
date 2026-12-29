"""Find tests whose expected value comes out of the code that it should check: the same call on both sides, a file that the test wrote a moment ago,
a list that the code goes on changing, or a copy of the formula in the test."""

import re

from .expression import Unknown, called, evaluate, parts, read
from .language import closing
from .outline import SCRIPT
from .problem import REPEATED
from .questions import FAILS, HEAD, JVM, end_of_statement
from .shipped import declared_in


COPIED = {"copy", "clone", "deepcopy", "structuredClone", "to_owned", "to_vec"}
TRIMMED = {"trim", "trimEnd", "trimStart", "strip", "rstrip", "trimIndent", "toString", "String", "string", "str", "to_string", "as_str", "trim_end"}
IS_SAME = re.compile(r'same|\bis$|identical|toBe$', re.IGNORECASE)
# A value that is not the same when somebody asks again
MOVES_ON = re.compile(r'^(?:next\w*|poll\w*|take\w*|pop\w*|random\w*|shuffle\w*|uuid\w*|now|read|receive|dequeue|generate\w*|new\w*|create\w*)$', re.IGNORECASE)
WRITERS = {"writeText": 0, "write_text": 0, "writeBytes": 0, "write_bytes": 0, "writeString": 1, "write": 1, "writeFileSync": 1, "writeFile": 1, "WriteFile": 1, "dump": 0}
# if (!file.exists()) file.writeText(...)
MISSING = re.compile(r'!\s*[^&|]*\b(?:exists|isFile)\b|\bnot\b[^&|]*\b(?:exists|is_file|isfile)\b|\bexists\s*\(\s*\)\s*==\s*false|\bIsNotExist\b')
LEAVES = re.compile(r'\b(?:return|throw|raise)\b')
WRITES = re.compile(r'\b(?:writeText|write_text|writeBytes|write_bytes|writeString|write|writeFileSync|writeFile|WriteFile|dump)\s*\(')
READERS = {"readText", "read_text", "readBytes", "read_bytes", "readString", "readFileSync", "readFile", "ReadFile", "read_to_string", "readLines", "read", "load", "readAllBytes", "readAllLines", "useLines", "open"}
GROWS = r'(?:mutable(?:List|Set|Map|StateList|StateMap)Of|(?:Array|Linked)List|ArrayDeque|(?:Linked)?Hash(?:Map|Set)|Linked(?:Hash)?(?:Map|Set)|TreeMap|TreeSet|\[\s*\]|\{\s*\}|\[[^\n]*\]|list\(|dict\(|set\(|new\s+(?:Map|Set|Array)\b)'
TELLING = re.compile(r'(?<![\w.$"])(\d[\d_]*(?:\.\d+)?)(?![\w.]*["\w])')
PLAIN_NUMBERS = {"0", "1", "2", "3", "10", "100", "1000", "60", "24"}
COUNTS_WITH = re.compile(r'[*/%<>]|//')


class Echoes:
    """Compares where the two values of a check come from. asked is what judges the checks of this test."""

    def __init__(self, asked):
        self.asked, self.scene, self.case = asked, asked.scene, asked.case
        self.ending = asked.scene.ending

    # One form for the same value

    def plain(self, tree, inside=None, depth=0):
        """Return a tree in a form that is equal for two ways to write the same value."""
        if not isinstance(tree, tuple) or not tree or not isinstance(tree[0], str) or depth > 12:
            return tree
        kind, depth = tree[0], depth + 1
        if kind == "name":
            if inside and tree[1] in inside:
                return inside[tree[1]]
            value = self.scene.value(tree[1])
            return tree if value is None else self.plain(value, None, depth)
        if kind == "one" and tree[1] in ("await", "*"):
            return self.plain(tree[2], inside, depth)
        if kind == "object" and len(tree[1]) == 1 and tree[1][0][0] == "one" and tree[1][0][1] == "...":
            return self.plain(tree[1][0][2], inside, depth)
        if kind == "call":
            return self.plain_call(tree, inside, depth)
        if kind == "lambda":
            return tree
        return tuple(self.plain(one, inside, depth) if isinstance(one, tuple) and one and isinstance(one[0], str) else
                     tuple(self.plain(more, inside, depth) for more in one) if isinstance(one, tuple) else one for one in tree)

    def plain_call(self, tree, inside, depth):
        name, given = called(tree), tree[2]
        owner = tree[1][1] if tree[1][0] == "dot" else None
        if name in COPIED and (owner is not None and not given or len(given) == 1):
            return self.plain(owner if not given else given[0], inside, depth)
        if name in ("list", "tuple", "dict") and owner is None and len(given) == 1 and self.ending == ".py":
            return self.plain(given[0], inside, depth)
        if owner is None and (body := self.one_line(name)):
            names, code = body
            if len(names) == len(given) and not any(one[0] == "named" for one in given):
                return self.plain(code, dict(zip(names, (self.plain(one, inside, depth) for one in given))), depth)
        declared = self.asked.functions(tree) or (self.asked.shipped.types(self.case.path, name) if owner is None and name[:1].isupper() else [])
        given = [self.plain(one, inside, depth) for one in given]
        if any(one[0] == "named" for one in given) and len({one.takes for one in declared}) == 1:
            places = {one[0]: place for place, one in enumerate(declared[0].takes)}
            if all(one[0] != "named" or one[1] in places for one in given):
                given = [one[2] if one[0] == "named" else one for _, one in sorted(((places[one[1]] if one[0] == "named" else place, one) for place, one in enumerate(given)), key=lambda one: one[0])]
        if declared and declared[0].kind == "function" and not any(one.owner for one in declared) and not self.ending.endswith(".kt") and owner and owner[0] == "name" and self.scene.value(owner[1]) is None:
            # orders.row(x) of a module is row(x), and lines.map(x).collect() is no collect()
            owner = None
        if owner is None:
            return "call", ("name", name), tuple(given)
        owner = self.plain(owner, inside, depth)
        if declared and owner[0] == "call" and owner[1][0] == "name" and owner[1][1][:1].isupper():
            # Two objects of a class do the same, unless they were made with different settings
            owner = "call", owner[1], tuple(one for one in owner[2] if self.written(one))
        return "call", ("dot", owner, name), tuple(given)

    @staticmethod
    def written(tree):
        return any(one[0] in ("number", "text", "constant", "filled") for one in parts(tree))

    def one_line(self, name):
        """Return (names, tree) of a function of the test file that has only one expression, or None."""
        for one in self.asked.mine(name):
            inside = one.text.strip().strip("{}").strip()
            inside = re.sub(r'^return\b\s*', "", inside).rstrip(";").rstrip()
            start = one.text.find(inside)
            tree = read(one.masked[start:start + len(inside)], inside, self.scene.blocks, self.ending == ".rs") if inside else None
            return ([given for given, *_ in one.takes], tree) if tree else None
        return None

    def asks_code(self, tree):
        """Whether a plain tree runs a function of the project."""
        return any(one[0] == "call" and self.asked.functions(one) for one in parts(tree))

    # The same call on both sides

    def same(self, check):
        question = check.question
        if not question or question[0] != "both" or question[1] != "==":
            return ""
        left, right = question[2:]
        if (reason := self.alias(left, right)):
            return reason
        first, second = self.plain(left), self.plain(right)
        if first != second:
            return ""
        if (held := self.held(first)) and not self.asks_for_the_same(check):
            return f"compares {held} with itself, and that is one and the same list"
        if not self.asks_code(first) or self.stays_open(check, first):
            return ""
        if first[0] == "call" and called(first) == "hashCode" and first[1][0] == "dot" and self.asked.owner(first[1][1]):
            # Two objects that are equal need one hash, and the class says it
            return ""
        return "compares the result of a call with the same call"

    def stays_open(self, check, value):
        """Whether asking twice may be the point: the name says so, something happens in between, or the code moves on."""
        if REPEATED.search(self.case.name) or any(one[0] == "call" and MOVES_ON.match(called(one)) for one in parts(value)):
            return True
        if self.asks_for_the_same(check):
            return True
        spots = [span for side in check.question[2:] for span in self.made(side)]
        if not spots:
            # Both stand in the check
            return False
        between = self.scene.masked[min(end for _, end in spots):check.at]
        first = min(end for _, end in spots)
        for found in self.scene.assigned.values():
            for start, end, _ in found:
                if start >= first and end <= check.at:
                    between = between[:start - first] + " " * (end - start) + between[end - first:]
        return bool(re.search(r'[\w)]\s*\(', re.sub(r'\b(?:if|while|for)\b[^\n]*\{|\b(?:assert\w*|expect|XCTAssert\w*)!?\s*\(', "", between)))

    def asks_for_the_same(self, check):
        """Whether a check wants one and the same object, which a copy is not."""
        said = self.scene.masked[check.at:check.end]
        return bool(IS_SAME.search(said.split("(")[0]) or re.search(r'\b(?:isSameAs|isSameInstanceAs|toBe)\b', said) and self.ending not in SCRIPT or self.ending in (".kt", ".swift") and "===" in said or self.ending == ".py" and re.search(r'\bis\b', said))

    def made(self, tree):
        """Return where the values were kept that a side of a check takes."""
        return [self.scene.assigned[one[1]][0][:2] for one in parts(tree) if one[0] == "name" and len(self.scene.assigned.get(one[1], ())) == 1]

    def alias(self, left, right):
        """Return why two names stand for one object, or ""."""
        if self.ending in (".swift", ".rs"):
            return ""
        for one, other in ((left, right), (right, left)):
            value = self.scene.value(one[1]) if one[0] == "name" and one[1] in self.scene.assigned else None
            if value and value[0] == "slice" and value[2:] == (None, None) and self.ending == ".go":
                value = value[1]
            if value and value[0] == "name" and value == other and other[1] in self.scene.assigned and self.scene.value(other[1]) is not None and self.scene.value(other[1])[0] in ("list", "object", "call"):
                return f"compares {other[1]} with another name for the same object"
        return ""

    def held(self, tree):
        """Return what in a tree hands out its own list, which goes on changing, or ""."""
        for one in parts(tree):
            if one[0] == "call" and self.ending in (*JVM, ".py", *SCRIPT):
                functions = self.asked.functions(one)
                if functions and all(self.hands_out(function) for function in functions):
                    return f"what {called(one)}() returns"
            if one[0] == "dot" and self.ending == ".kt" and self.property(one):
                return one[2]
        return ""

    def hands_out(self, function):
        match = re.fullmatch(r'\s*+\{?+\s*+(?:return\s++)?(?:this\.|self\.)?(\w++)\s*+;?+\s*+\}?+\s*+', function.masked)
        return bool(match) and self.grows(function.file, match[1])

    def grows(self, text, field):
        """Whether a field is a list that is filled, and that nothing replaces that the test calls."""
        name = re.escape(field)
        writes = rf'(?<![\w.])(?:this\.|self\.)?{name}\s*(?::[^=\n]*)?=(?!=)\s*(\S[^\n]*)'
        made = re.findall(writes, text)
        if not made or not re.match(rf'(?:new\s+)?{GROWS}', made[0]):
            return False
        if len(made) > 1 and any(re.search(writes, one.masked) for name_ in set(re.findall(r'\.\s*(\w+)\s*(?=[({])', self.scene.masked)) for one in self.asked.shipped.functions(self.case.path, name_)):
            return False
        return re.search(rf'\b{name}\s*\.\s*(?:add|remove|put|clear|push|append|pop|splice|insert|sort|set|delete|discard|update|extend|minusAssign|plusAssign)\w*\s*[({{]|\b{name}\s*(?:\[[^\]\n]*\]\s*=|[-+]=)', text) is not None

    def property(self, tree):
        """Whether a Kotlin property hands out the list behind it."""
        owner = self.scene.value(tree[1][1]) if tree[1][0] == "name" else tree[1]
        if not owner or owner[0] != "call" or owner[1][0] != "name":
            return False
        for one in self.asked.shipped.types(self.case.path, owner[1][1]):
            match = re.search(rf'\bva[lr]\s+{re.escape(tree[2])}\s*(?::[^=\n]*)?(?:\n\s*)?(?:get\(\)\s*)?=\s*(\w+)[ \t]*(?:\n|$)', one.masked)
            if match and self.grows(one.text, match[1]):
                return True
        return False

    # A file that the test wrote itself

    def written_first(self, check):
        question = check.question
        if not question or question[0] != "both" or question[1] != "==":
            return ""
        for side, other in ((question[2], question[3]), (question[3], question[2])):
            path = self.read_from(side, check.at)
            if path is None:
                continue
            asked = {one for one in parts(self.plain(other)) if one[0] == "call" and self.asked.functions(one)}
            for target, value, missing in self.writes(check.at):
                if target == path and asked & set(parts(value)) and not (missing and self.ships(path)):
                    return "writes the file that it compares with" + " when it is missing" * missing
        return ""

    def read_from(self, tree, before):
        """Return the plain path of the file that a value was read from with nothing of the project in between, or None."""
        for _ in range(8):
            if tree and tree[0] == "name":
                tree = self.scene.value(tree[1])
            elif tree and tree[0] == "item" and tree[2] == 0:
                tree = tree[1]
            elif tree and tree[0] == "one":
                tree = tree[2]
            elif tree and tree[0] == "call" and not self.asked.functions(tree):
                name = called(tree)
                if name in READERS:
                    if name in ("load", "read"):
                        handle = tree[2][0] if tree[2] else tree[1][1] if tree[1][0] == "dot" else None
                        return self.opened(handle, before) if handle else None
                    return self.plain(tree[1][1] if tree[1][0] == "dot" and not (tree[1][1][0] == "name" and tree[1][1][1] in ("Files", "fs", "os", "ioutil", "std")) and not (self.ending in SCRIPT) else tree[2][0] if tree[2] else None)
                if name == "String" and tree[2] and tree[2][0][0] == "named" and tree[2][0][1].startswith("contentsOf"):
                    return self.plain(tree[2][0][2])
                if name in TRIMMED or name in ("unwrap", "expect", "decode"):
                    tree = tree[1][1] if tree[1][0] == "dot" else tree[2][0] if tree[2] else None
                else:
                    return None
            else:
                return None
        return None

    def opened(self, handle, before):
        """Return the plain path behind a file that was opened last under a name."""
        if handle[0] == "name":
            spots = [tree for start, _, tree in self.scene.assigned.get(handle[1], ()) if start < before]
            handle = spots[-1] if spots else handle
        return self.plain(handle[2][0]) if handle and handle[0] == "call" and called(handle) == "open" and handle[2] else None

    def writes(self, before):
        """Yield (plain path, plain value, whether only a missing file is written) for each file that the test writes in any case."""
        scene = self.scene
        for match in WRITES.finditer(scene.masked, 0, before):
            start = scene.statement(match.start())
            while head := HEAD.match(scene.masked, start, match.start()):
                start = closing(scene.masked, head.end())
            around = [frame for frame in scene.frames(match.start()) if frame.kind in ("if", "catch")]
            missing = [frame for frame in around if frame.kind == "if" and MISSING.search(scene.masked[slice(*frame.span)]) and not FAILS.search(scene.masked[frame.first:frame.last]) and not LEAVES.search(scene.masked[frame.first:frame.last])]
            if around != missing:
                continue
            end = end_of_statement(scene.masked, start)
            said = re.compile(r'\s*(?:[\w, ]+(?::=|=(?!=))\s*)?').match(scene.masked, start)
            tree = scene.read(said.end(), end)
            while tree and tree[0] == "one":
                tree = tree[2]
            while tree and tree[0] == "call" and called(tree) in ("unwrap", "expect") and tree[1][0] == "dot":
                tree = tree[1][1]
            if not tree or tree[0] != "call" or called(tree) not in WRITERS or self.asked.functions(tree):
                continue
            name, given = called(tree), [one[2] if one[0] == "named" else one for one in tree[2]]
            owner = tree[1][1] if tree[1][0] == "dot" else None
            if name == "dump" and len(given) > 1:
                yield self.opened(given[1], match.start()), self.plain(given[0]), bool(missing)
            elif name == "write" and len(given) == 1 and owner:
                yield self.opened(owner, match.start()), self.plain(given[0]), bool(missing)
            elif len(given) > WRITERS[name]:
                yield self.plain(given[0] if WRITERS[name] else owner), self.plain(given[WRITERS[name]]), bool(missing)

    def ships(self, path):
        """Whether the repository has a file with the name at the end of a path."""
        names = [one[1].rsplit("/", 1)[-1] for one in parts(path) if one[0] in ("text", "filled") and one[1]]
        return not names or any(path_.rsplit("/", 1)[-1] in names for path_ in self.asked.judge.repository.tree(self.asked.judge.commit))

    # Code that the test has a second time

    def hidden(self, checks):
        """Return the function of the test that takes the place of a shipped one, or ""."""
        for check in checks:
            if not check.question or any(one[0] == "call" and self.asked.functions(one) for side in self.sides(check) for one in parts(side)):
                continue
            for one in parts(check.question):
                name = called(one) if one[0] == "call" else ""
                if name and self.asked.mine(name) and self.fed(check) and self.twin(name, one):
                    return name
        return ""

    def fed(self, check):
        """Whether the test wrote down everything that a check looks at, so that nothing in it can come from the code."""
        for one in parts(check.question):
            if one[0] == "name" and one[1] in self.scene.assigned:
                value = self.scene.value(one[1])
                try:
                    if value is None or value[0] in ("call", "list") and not evaluate(value):
                        return False
                except Unknown:
                    pass
        return True

    def sides(self, check):
        """Return a question with the values behind its names."""
        waiting, seen = [check.question], set()
        while waiting:
            tree = waiting.pop()
            yield tree
            for one in parts(tree):
                if one[0] == "name" and one[1] not in seen and (value := self.scene.value(one[1])) is not None:
                    seen.add(one[1])
                    waiting.append(value)

    def twin(self, name, tree):
        """Whether the code has a function like the one that a test declares: the same name, number of values and receiver."""
        ours = self.asked.mine(name)
        if len(ours) != 1 or MADE_UP.search(ours[0].masked):
            return False
        # It may only add something to the shipped function
        waiting, seen = [ours[0]], {name}
        while waiting:
            for word in re.findall(r'(?<!\w)(\w+)\s*(?=\()', waiting.pop().masked):
                if word == name or word in self.asked.visible:
                    return False
                if word not in seen:
                    seen.add(word)
                    waiting += self.asked.mine(word)
        receiver = ours[0].owner if self.ending == ".kt" and self.asked.extends(name) else ""
        return any(one.needs <= len(tree[2]) <= len(one.takes) and (one.owner == receiver if self.ending == ".kt" else not one.owner) and len(one.masked.strip()) > 2 and (receiver or self.near(one))
                   for one in self.asked.shipped.functions(self.case.path, name))

    def near(self, function):
        """Whether a shipped function stands in a file that belongs to the test: the same package, or one that the test uses."""
        if self.ending in (*JVM, ".swift", ".go", ".rs"):
            # A test cannot call a private function, nor a method without its object
            if not re.search(rf'^(?!private\b)(?:(?:@?\w+(?:\([^)\n]*\))?|<[^>\n]*>)\s+)*(?:fun|func)\b[^\n(]*\b{re.escape(function.name)}\s*\(', function.file, re.MULTILINE) and self.ending in (".kt", ".swift"):
                return False
            package = re.search(r'^[ \t]*package\s+([\w.]+)', function.file, re.MULTILINE)
            ours = re.search(r'^[ \t]*package\s+([\w.]+)', self.asked.file, re.MULTILINE)
            return bool(package and ours and package[1] == ours[1])
        stem = function.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return re.search(rf'\b(?:from|import)\b[^\n]*\b{re.escape(stem)}\b', self.asked.file) is not None

    def copied(self, check):
        """Return the shipped function whose formula the test works out itself, or ""."""
        question = check.question
        if not question or question[0] != "both" or question[1] not in ("==", "~"):
            return ""
        for side, other in ((question[2], question[3]), (question[3], question[2])):
            if self.asked.from_code(side) or not self.asked.from_code(other):
                continue
            text = self.worked_out(side)
            ours = numbers(text) if text and COUNTS_WITH.search(text) else set()
            if len(ours) < 3:
                continue
            for one in (one for tree in self.reached(other) for one in parts(tree) if one[0] == "call"):
                for function in self.asked.functions(one):
                    if len(ours & self.numbers_of(function)) >= max(3, len(ours) * 0.8):
                        return function.name
        return ""

    def reached(self, tree):
        seen, waiting = set(), [tree]
        while waiting:
            tree = waiting.pop()
            yield tree
            for one in parts(tree):
                if one[0] == "name" and one[1] not in seen and (value := self.scene.value(one[1])) is not None:
                    seen.add(one[1])
                    waiting.append(value)

    def worked_out(self, tree):
        """Return the code of the test that a value is worked out with, when it does not only stand there."""
        try:
            evaluate(tree, self.asked.constants(tree))
            return ""
        except Unknown:
            pass
        words, found = {one[1] for one in parts(tree) if one[0] == "name"}, []
        for name in sorted(words):
            found += [one.masked for one in self.asked.mine(name)]
        seen, waiting = set(), list(words)
        while waiting:
            name = waiting.pop()
            for start, end, value in self.scene.assigned.get(name, ()):
                if (name, start) not in seen and value is not None:
                    seen.add((name, start))
                    found.append(self.scene.masked[start:end])
                    waiting += [one[1] for one in parts(value) if one[0] == "name"]
        if tree[0] != "name":
            found.append(" ".join(str(one[1]) if one[0] == "number" else one[1] if one[0] == "both" else "" for one in parts(tree) if one[0] in ("number", "both")))
        return "\n".join(found)

    def numbers_of(self, function, depth=0):
        """Return the telling numbers of a shipped function, with those of the constants and functions of its file that it uses."""
        found = numbers(function.masked)
        for name in set(re.findall(r'\b[A-Za-z_]\w+', function.masked)):
            if value := re.search(rf'\b(?:va[lr]|const|let|final\s+\w+|static\s+\w+|^)\s*{name}\s*(?::[^=\n]*)?=\s*([^\n]*)', function.file, re.MULTILINE):
                found |= numbers(value[1])
            if depth < 2 and re.search(rf'\b{name}\s*\(', function.masked) and name != function.name:
                for one in declared_in(function.path, function.file, name):
                    if one.kind == "function":
                        found |= self.numbers_of(one, depth + 1)
        return found


MADE_UP = re.compile(r'\b(?:mock|stub|fake)', re.IGNORECASE)


def numbers(masked):
    return {one.replace("_", "").rstrip("L") for one in TELLING.findall(masked)} - PLAIN_NUMBERS
