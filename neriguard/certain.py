"""Find questions that have the same answer for every result: a or not a, contains(""), size >= 0, a difference of 1000 around 490, x == ANY."""

import ast
import re
import textwrap

from .expression import Unknown, called, evaluate, parts
from .outline import SCRIPT
from .questions import JVM


# One of each pair is the opposite of the other
OPPOSITES = {"isFailure": "isSuccess", "is_err": "is_ok", "is_none": "is_some", "isNotEmpty": "isEmpty", "isNotBlank": "isBlank", "isPresent": "isEmpty"}
FLIPPED = {"!=": "==", ">=": "<", "<=": ">", "not in": "in"}
SIZES = {"size", "length", "count", "len"}
HAS_PART = {"contains", "startsWith", "endsWith", "includes", "startswith", "endswith", "hasPrefix", "hasSuffix", "starts_with", "ends_with", "containsAll", "toContain", "HasPrefix", "HasSuffix", "Contains"}
# In a text these find an empty text everywhere, and in a list only where there is one
ONE_OF = {"contains", "includes", "toContain", "Contains"}
TEXT = re.compile(r'(?:java\.lang\.|kotlin\.)?(?:String|CharSequence|StringBuilder|str|string)[?!]?|&(?:\'\w+\s+)?(?:mut\s+)?str|Substring')
MAKES_TEXT = {"toString", "joinToString", "String", "string", "str", "repr", "to_string", "as_str", "stringify", "dumps", "join", "trim", "trimEnd", "trimStart", "trimIndent", "strip", "rstrip", "lstrip", "substring", "readText", "read_text", "decode", "getvalue",
              "format", "lower", "upper", "lowercase", "uppercase", "toLowerCase", "toUpperCase", "trim_end", "trim_start", "description"}
MATCHES = {"matches", "test", "match", "fullmatch", "search", "containsMatchIn", "MatchString", "is_match", "matchEntire"}
# These ask about the whole text, and the others whether the pattern is somewhere in it
WHOLE = {"matches", "matchEntire", "fullmatch"}
COMPILES = ("Regex", "toRegex", "compile", "MustCompile", "RegExp", "new", "unwrap", "Pattern")
EVERYTHING = {"", ".*", ".*?", "^.*$", "[\\s\\S]*", "(?s).*", "^", "$", ".{0,}"}
NOTHING_THROWN = {"toThrow", "toThrowError", "assertDoesNotThrow", "shouldNotThrow", "shouldNotThrowAny", "assertThatNoException", "doesNotThrow", "XCTAssertNoThrow"}
SWALLOWS = re.compile(r'\{\s*try\s*\{(?:[^{}]|\{[^{}]*\})*\}\s*catch\s*(?:\([^()]*\)\s*)?\{(?![^{}]*\b(?:throw|fail)\b)[^{}]*\}\s*\}')
# The written types whose values end at a limit. A length is an "int" everywhere, also in Python, where other numbers have no end
SMALL = {"a length", "Byte", "byte", "Short", "short", "Int", "int", "Integer", "Int8", "Int16", "Int32", "int8", "int16", "int32", "UInt8", "UInt16", "uint8", "uint16"}
WIDE = SMALL | {"Long", "long", "Int64", "int64", "UInt32", "uint32"}
LENGTH, ALL = {"a length"}, None
MOST = {"Int.MAX_VALUE": SMALL, "Integer.MAX_VALUE": SMALL, "Long.MAX_VALUE": WIDE, "Float.MAX_VALUE": WIDE, "Double.MAX_VALUE": WIDE, "Int.max": WIDE, "Int64.max": WIDE, "math.MaxInt": WIDE, "math.MaxInt64": WIDE,
        "Number.MAX_VALUE": LENGTH, "Number.MAX_SAFE_INTEGER": LENGTH, "sys.maxsize": LENGTH, "Infinity": ALL, "Number.POSITIVE_INFINITY": ALL, "Double.POSITIVE_INFINITY": ALL, "math.inf": ALL}
LEAST = {"Int.MIN_VALUE": SMALL, "Integer.MIN_VALUE": SMALL, "Long.MIN_VALUE": WIDE, "Int.min": WIDE, "Int64.min": WIDE, "math.MinInt": WIDE, "math.MinInt64": WIDE,
         "Number.MIN_SAFE_INTEGER": LENGTH, "-sys.maxsize": LENGTH, "-Infinity": ALL, "Number.NEGATIVE_INFINITY": ALL, "Double.NEGATIVE_INFINITY": ALL, "-math.inf": ALL}
NUMBER = re.compile(r'U?(?:Int|Long|Short|Byte)|U?Int\d+|u?int\d*|Integer|long|short|byte|Double|double|Float|float\d*|number')
MAKES_LIST = {"filter", "filterNot", "map", "mapNotNull", "flatMap", "sorted", "sortedBy", "sortedWith", "toList", "toMutableList", "toSet", "split", "lines", "keys", "values", "entries", "distinct", "take", "drop", "reversed", "list", "tuple", "set", "listOf", "setOf"}
# Types with a length: List<Order>, string[], []string, [String], Vec<u8>
LISTED = re.compile(r'(?:[\w.]+\.)?(?:\w*(?:List|Set|Map|Collection|Array|Deque|Queue|Vector|Sequence|Tuple)|Vec|list|tuple|set|frozenset|dict|bytes|deque)(?:\s*[<\[].*)?|.*\[\]|&?(?:mut\s+)?\[.*\]|\[\].*', re.DOTALL)
FILLS_IN = {"max", "min", "maxOf", "minOf", "coerceIn", "coerceAtLeast", "coerceAtMost", "clamp", "ifEmpty", "ifBlank", "getattr", "get", "getOrDefault", "getOrElse", "orElse", "or_else", "unwrap_or", "unwrap_or_else", "orEmpty", "default"}
TIMES = re.compile(r'elapsed|duration|millis|nanos|time|clock|now\b', re.IGNORECASE)


def gives_text(function):
    """Return True when a Python function without a written type only gives back texts, or None when nobody can say."""
    try:
        waiting, found = [ast.parse(textwrap.dedent(function.text))], []
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    while waiting:
        node = waiting.pop()
        if isinstance(node, ast.Return):
            found.append(node.value)
        # What a function inside gives back is not the result
        waiting += [one for one in ast.iter_child_nodes(node) if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) or getattr(node, "name", "") == function.name]
    return True if function.path.endswith(".py") and found and all(map(is_written, found)) else None


def is_written(node):
    """Whether an expression of Python is a text for certain."""
    if isinstance(node, ast.Call):
        return isinstance(node.func, ast.Name) and node.func.id in ("str", "repr") or isinstance(node.func, ast.Attribute) and is_written(node.func.value) and node.func.attr in MAKES_TEXT
    return isinstance(node, ast.JoinedStr) or isinstance(node, ast.Constant) and isinstance(node.value, str) or isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Mod) and is_written(node.left)


class Certain:
    def __init__(self, asked):
        self.asked, self.case, self.ending = asked, asked.case, asked.scene.ending

    def value(self, tree):
        """Return what a tree is worth when it is written down, or raise Unknown."""
        return evaluate(tree, self.asked.constants(tree))

    def reason(self, question):
        """Return why a question is always answered as the test wants it, or ""."""
        if not question:
            return ""
        return self.helped(question) or self.wildcard(question) or self.always(question) or self.close_enough(question) or self.no_question(question) or self.either(question)

    # Every possible answer

    def either(self, question):
        """Whether a question is true in every combination of what it asks: a or not a, x or true."""
        found = []

        def collect(tree):
            if tree[0] == "both" and tree[1] in ("and", "or"):
                return "both", tree[1], collect(tree[2]), collect(tree[3])
            if tree[0] == "one" and tree[1] == "not":
                return "one", "not", collect(tree[2])
            if tree[0] == "both" and tree[1] in ("==", "!=", "<", ">=", ">", "<=", "in", "not in"):
                sign, turned = FLIPPED.get(tree[1], tree[1]), tree[1] in FLIPPED
                atom = "both", sign, *(sorted(tree[2:], key=repr) if sign == "==" else tree[2:])
            elif tree[0] == "call" and tree[1][0] == "dot" and tree[1][2] in OPPOSITES and not tree[2] or tree[0] == "dot" and tree[2] in OPPOSITES:
                turned, atom = True, ("call", ("dot", tree[1][1], OPPOSITES[tree[1][2]]), ()) if tree[0] == "call" else ("dot", tree[1], OPPOSITES[tree[2]])
            else:
                turned, atom = False, tree
            try:
                return "constant", bool(self.value(tree))
            except Unknown:
                pass
            if atom not in found:
                found.append(atom)
            return ("one", "not", ("name", found.index(atom))) if turned else ("name", found.index(atom))

        if not any(one[0] == "both" and one[1] == "or" for one in parts(question)):
            return ""
        shape = collect(question)
        if not found or len(found) > 6:
            return ""

        def holds(tree, answers):
            if tree[0] == "both":
                return holds(tree[2], answers) and holds(tree[3], answers) if tree[1] == "and" else holds(tree[2], answers) or holds(tree[3], answers)
            return not holds(tree[2], answers) if tree[0] == "one" else answers[tree[1]] if tree[0] == "name" else tree[1]

        if all(holds(shape, [bool(number >> place & 1) for place in range(len(found))]) for number in range(2 ** len(found))):
            return "is content with every result"
        return ""

    def always(self, question):
        turned = question[0] == "one" and question[1] == "not"
        asked = question[2] if turned else question
        if question[0] == "both":
            _, sign, left, right, *_ = question
            if sign == "==" and (reason := self.type_of(left, right) or self.type_of(right, left) or self.put_together(left, right) or self.put_together(right, left)):
                return reason
            if (found := self.bound(question)) and found[1]:
                return found[0]
            for one, other in ((left, right), (right, left)):
                if sign == "!=" and self.kinds_apart(one, other):
                    return "compares two values of different kinds, which are never equal"
            if sign == "in" and (self.larger_text(right) and self.asked.from_code(left) or self.worth(left) == "" and self.is_text(right)):
                return "is content with an empty text"
            return ""
        if asked and asked[0] == "call" and not turned:
            name, given = called(asked), asked[2]
            owner = asked[1][1] if asked[1][0] == "dot" else None
            # The code may have a function of its own with one of these names
            if self.asked.functions(asked) and not (owner is not None and self.is_text(owner)):
                return ""
            if name in HAS_PART and given and owner is not None and self.worth(given[-1]) in ("", []) and (name not in ONE_OF or self.worth(given[-1]) == "" and self.is_text(self.whole(owner, given))):
                return "asks for an empty text or an empty list, which is in everything"
            if name in ("contains", "includes") and given and owner is not None and self.larger_text(owner) and self.asked.from_code(given[0]):
                return "is content with an empty text"
            if name == "containsAll" and given and self.asked.from_code(given[0]) and not self.asked.from_code(owner) and not self.asked.counted(given[0]):
                return f"is content when {self.asked.shown(given[0])} is empty"
            if name in MATCHES and self.matches_all(name, self.pattern(name, owner, given)):
                return "asks for a pattern that fits everything"
            if name in ("isNotEmpty", "isNotBlank") and owner and owner[0] == "call" and called(owner) == "toString" and not self.own_text(owner[1][1]) and self.asked.kind(owner[1][1]) not in ("", "a text") and "String" not in {one.returns for one in self.asked.functions(self.asked.resolved(owner[1][1]))}:
                return "only checks that something can be written as a text"
        return ""

    def own_text(self, tree):
        """Whether a new object is of a class that says itself how it is written as a text."""
        name = self.asked.owner(tree)
        return bool(name) and any(re.search(r'\btoString\s*\(', one.masked) for one in self.asked.shipped.types(self.asked.case.path, name))

    def bound(self, question):
        """Return (why no number is beyond the written limit, whether that is sure), or None."""
        if not question or question[0] != "both":
            return None
        _, sign, left, right, *_ = question
        if sign == "in" and right[0] == "range":
            return self.no_limit(left, right[1], LEAST) and self.no_limit(left, right[2], MOST)
        for one, other, way in ((left, right, sign), (right, left, {"<": ">", ">": "<", "<=": ">=", ">=": "<="}.get(sign, sign))):
            if way in ("<=", "<", ">=", ">") and (found := self.no_limit(one, other, MOST if way[0] == "<" else LEAST)):
                # The limit itself often stands for no result
                return found[0], found[1] and len(way) == 2
            if way in (">=", ">", "!=") and (sure := self.counts(one)) is not False:
                try:
                    least = self.value(other)
                except Unknown:
                    continue
                if isinstance(least, (int, float)) and (least <= 0 if way == ">=" else least < 0):
                    return "only checks that a number of things is not negative", bool(sure)
        return None

    def no_limit(self, tree, limit, limits):
        """Return (why a result is never beyond a limit, whether that is sure), or None when it can be."""
        name = self.shown(limit)
        if name not in limits or not self.asked.from_code(tree):
            return None
        said = {"a length"} if self.counts(tree) else {one.returns.strip().rstrip("?!") for one in self.asked.functions(self.asked.resolved(tree))}
        sure = limits[name] is ALL or bool(said) and said <= limits[name]
        if not sure and said and all(one == "a length" or NUMBER.fullmatch(one) for one in said):
            return None
        return "compares with the largest number there is, and every number passes", sure

    def counts(self, tree):
        """Whether something is the size of a list or a text, which is never negative. None says that the code may mean another number, and False that it has another name."""
        if tree[0] == "call" and tree[1] == ("name", "len"):
            return True
        if tree[0] == "call" and tree[1][0] == "name":
            return None if called(tree) in SIZES else False
        name, owner = (tree[2], tree[1]) if tree[0] == "dot" else (called(tree), tree[1][1]) if tree[0] == "call" and tree[1][0] == "dot" else ("", None)
        if name not in SIZES:
            return False
        owner = self.asked.resolved(owner)
        if owner[0] in ("list", "object", "range") or self.is_text(owner):
            return True
        if functions := self.asked.functions(owner):
            said = {one.returns.strip().rstrip("?!") for one in functions}
            listed = all(TEXT.fullmatch(one) or LISTED.fullmatch(one) and not self.asked.shipped.types(self.asked.case.path, re.match(r'[\w.]*', one)[0].split(".")[-1]) for one in said)
            return True if listed else None
        return True if owner[0] == "call" and called(owner) in MAKES_LIST or not self.asked.shipped.has_member(self.asked.case.path, name) else None

    def shown(self, tree):
        """Return a name as it is written, with its owner: Int.MAX_VALUE."""
        if tree[0] == "one" and tree[1] == "-":
            return f"-{self.shown(tree[2])}"
        return tree[1] if tree[0] == "name" else f"{self.shown(tree[1])}.{tree[2]}" if tree[0] == "dot" else ""

    def type_of(self, one, other):
        """Return why typeof f(x) is always the written type, or ""."""
        if one[0] != "one" or one[1] != "typeof" or other[0] != "text":
            return ""
        functions = self.asked.functions(self.asked.resolved(one[2]))
        return f"only checks that the result is a {other[1]}, which it always is" if functions and all(function.returns == other[1] for function in functions) else ""

    def put_together(self, one, other):
        """Return why a value made of nothing but the parts of the result is equal to it, or ""."""
        if one[0] != "call" or one[1][0] != "name" or not one[1][1][:1].isupper() or other[0] != "name" or not one[2]:
            return ""
        given = [two[2] if two[0] == "named" else two for two in one[2]]
        return "makes the expected value out of the result itself" if all(two[0] == "dot" and two[1] == other for two in given) else ""

    def worth(self, tree):
        """Return the written value of a tree, or None."""
        try:
            return self.value(tree)
        except Unknown:
            return None

    def whole(self, owner, given):
        """Return in what a call looks for something: x.contains("") or strings.Contains(x, "")."""
        return given[0] if len(given) == 2 and owner[0] == "name" and owner[1] in ("strings", "slices", "StringUtils") else owner

    def perhaps(self, question):
        """Return why a question has the same answer if the result is what it looks like, where nobody wrote down what it is, or ""."""
        if found := self.bound(question):
            return found[0]
        if question and question[0] == "both" and question[1] == "in" and self.worth(question[2]) == "" and self.is_text(question[3]) is None:
            return "looks for an empty text, which is in every text"
        if question and question[0] == "call" and question[1][0] == "dot" and called(question) in ONE_OF and question[2] and self.worth(question[2][-1]) == "" and self.is_text(self.whole(question[1][1], question[2])) is None:
            return "looks for an empty text, which is in every text"
        return ""

    def is_text(self, tree):
        """Whether a value is a text and not a list or something else, or None when nobody can say."""
        tree = self.asked.resolved(tree)
        if tree is None:
            return None
        if (value := self.worth(tree)) is not None or tree[0] in ("text", "filled", "list", "object", "range"):
            return isinstance(value, str) or tree[0] in ("text", "filled")
        if tree[0] == "both" and tree[1] == "+":
            return self.is_text(tree[2]) or self.is_text(tree[3])
        if tree[0] != "call":
            return None
        if functions := self.asked.functions(tree):
            said = {TEXT.fullmatch(one.returns.strip()) is not None if one.returns else gives_text(one) for one in functions}
            return said.pop() if len(said) == 1 else None
        return True if called(tree) in MAKES_TEXT else None

    def larger_text(self, tree):
        """Whether a tree is a written text with more than one word in it."""
        try:
            value = self.value(tree)
        except Unknown:
            return False
        return isinstance(value, str) and re.search(r'\w\W+\w', value) is not None

    def pattern(self, name, owner, given):
        """Return the pattern of a call and not the text that it looks at: Regex(p).matches(x), re.search(p, x) or x.matches(p)."""
        if owner and owner[0] == "call" and called(owner) in COMPILES:
            return owner
        return given[0] if len(given) > 1 or given and (name == "matches" or given[0][0] == "call" and called(given[0]) in COMPILES) else None

    def matches_all(self, name, tree):
        while tree and tree[0] == "call" and called(tree) in COMPILES:
            tree = tree[2][0] if tree[2] else tree[1][1] if tree[1][0] == "dot" else None
        # As the whole text, or right at its start, these only fit an empty one
        nothing = {"", "^", "$"} if name in WHOLE else {"$"} if name == "match" and self.ending == ".py" else set()
        return bool(tree) and tree[0] == "text" and tree[1] in EVERYTHING - nothing

    def kinds_apart(self, one, other):
        """Whether a written value and a result are of different kinds, as "490" and 490."""
        if self.ending not in (*JVM, *SCRIPT, ".py") or one[0] not in ("text", "number"):
            return False
        functions = self.asked.functions(self.asked.resolved(other))
        kinds = {{"String": "text", "string": "text", "str": "text", "Int": "number", "int": "number", "Long": "number", "long": "number", "number": "number", "float": "number", "Double": "number", "double": "number"}.get(function.returns, "") for function in functions}
        return len(kinds) == 1 and "" not in kinds and kinds != {one[0]}

    def helped(self, question):
        """Return why the result takes part in the expected value, or the other way round, or ""."""
        if question[0] != "both" or question[1] != "==":
            return ""
        for one, other in ((question[2], question[3]), (question[3], question[2])):
            whole, wanted = self.asked.resolved(one), self.asked.resolved(other)
            if whole[0] == "choice" and self.asked.from_code(whole) and (wanted in whole[2:4] or other in whole[2:4]):
                return "takes the result itself for the expected value"
            # maxOf(490, shipping(1)) == 490
            if whole[0] == "call" and called(whole) in FILLS_IN and wanted[0] in ("text", "number") and not self.asked.functions(whole) and (self.asked.from_code(whole) or called(whole) == "getattr") and wanted in [two[2] if two[0] == "named" else self.last_of(two) for two in self.replacements(whole)]:
                return f"mixes the expected value into the result with {called(whole)}()"
        return ""

    def replacements(self, tree):
        """Return the values that a call may answer with in place of the result: prices.get(0) only names a place."""
        if not called(tree).startswith("get"):
            return tree[2]
        return tree[2][-1:] if len(tree[2]) > 1 or called(tree) != "get" else ()

    def last_of(self, tree):
        """Return the value that a block gives back, or the tree itself."""
        return tree[2] if tree[0] == "lambda" and tree[2] else self.asked.resolved(tree)

    # Values that are equal to anything

    def wildcard(self, question):
        if question[0] == "call" and called(question) == "matches" and len(question[2]) == 2 and question[2][1] == ("name", "_"):
            return "asks for a pattern that fits everything"
        if question[0] != "both" or question[1] not in ("==", "~"):
            return ""
        for one in question[2:4]:
            if one == ("name", "ANY") or one == ("dot", ("name", "mock"), "ANY"):
                return "compares with ANY, which is equal to everything"
            if one[0] == "call" and one[1][0] == "dot" and one[1][1] == ("name", "expect"):
                name, given = one[1][2], one[2]
                if name == "anything":
                    return "compares with expect.anything(), which is equal to everything but nothing"
                if name in ("objectContaining", "arrayContaining", "stringContaining", "stringMatching") and given and (given[0] in (("object", ()), ("list", ()), ("text", "")) or self.matches_all("search", given[0])):
                    return f"compares with an empty expect.{name}(), which fits everything"
                if name == "any" and given:
                    other = question[3] if one is question[2] else question[2]
                    return self.asked.only_type(other, given[0])[0] if self.asked.only_type(other, given[0]) else ""
        return ""

    def close_enough(self, question):
        """Return why two numbers may be as far apart as they like, or ""."""
        if question[0] != "both" or question[1] not in ("~", "=="):
            return ""
        sides = list(question[2:4])
        allowed = question[4] if len(question) > 4 else None
        for place, one in enumerate(sides):
            if one[0] == "call" and called(one) in ("approx", "within", "isclose", "plusOrMinus"):
                given = {two[1]: two[2] for two in one[2] if two[0] == "named"}
                plain = [two for two in one[2] if two[0] != "named"]
                if not plain:
                    continue
                sides[place] = plain[0]
                allowed = given.get("abs") or given.get("abs_tol") or (plain[1] if len(plain) > 1 and called(one) == "plusOrMinus" else None)
                part = given.get("rel") or given.get("rel_tol")
                if allowed is None and part is not None:
                    try:
                        return "accepts a difference as large as the value itself" if self.value(part) >= 1 else ""
                    except Unknown:
                        return ""
        if allowed is None or TIMES.search(self.asked.scene.masked):
            return ""
        try:
            width = self.value(allowed)
            expected = [self.value(one) for one in sides if one[0] in ("number", "one", "name")]
        except Unknown:
            return ""
        values = [one for one in expected if isinstance(one, (int, float)) and not isinstance(one, bool)]
        return "accepts a difference as large as the value itself" if isinstance(width, (int, float)) and values and values[0] and width >= abs(values[0]) else ""

    # Only whether something is there

    def no_question(self, question):
        """Return why something that is asked for its truth is always true, or ""."""
        if self.ending == ".py" or self.ending in SCRIPT:
            asked = self.asked.resolved(question)
            if asked[0] == "lambda":
                return "asserts a function without calling it, and that is always true"
            if asked[0] in ("list", "object") and (asked[1] or self.ending in SCRIPT):
                return "asserts a list or an object, and that is always true"
            if asked[0] in ("text", "filled") and asked[1]:
                return "asserts a text, and that is always true"
            if self.ending == ".py" and asked[0] == "call" and asked[1] == ("name", "str") and asked[2] and self.asked.kind(asked[2][0]) in ("a yes or no", "a number", "a value"):
                return "only checks that something can be written as a text"
            if self.ending in SCRIPT and (found := self.asked.kind(asked)):
                # Zero, "" and false are values that JavaScript takes for no
                returns = {one.returns for one in self.asked.functions(asked)}
                if found not in ("a yes or no", "a number", "a text", "a function") and not any(re.match(r'(?:string|number|boolean|bigint|true|false)\s*(?:$|\|)|["\'\d]', one) for one in returns) and not any(re.search(r'\b(?:string|number|boolean|bigint|false)\s*(?:$|\|)', two) for one in returns for two in self.asked.shipped.another_name_for(self.asked.case.path, re.split(r'\W', one)[0])):
                    return f"only checks that {found} is there, which is never missing"
        return ""


def forgotten(asked):
    """Return what a test left undone so that its checks say nothing, or ""."""
    scene, masked = asked.scene, asked.scene.masked
    soft = re.search(r'\b(\w+)\s*(?::\s*\w+\s*)?=\s*(?:new\s+)?(?:[\w.]+\.)?(?:\w*SoftAssertions)\s*\(\s*\)', masked)
    if soft and not re.search(rf'\b{soft[1]}\s*\.\s*(?:assertAll|close)\s*\(|\.\s*use\s*\{{|\btry\s*\(', masked) and all(re.match(rf'\s*{soft[1]}\b', masked[scene.statement(check.at):check.end]) for check in scene.checks):
        return "never calls assertAll(), so its soft checks fail nobody"
    for check in scene.checks:
        tree = check.tree
        if tree and called(tree) in NOTHING_THROWN and SWALLOWS.search(masked[scene.statement(check.at):check.end]):
            return "checks that nothing is thrown around a block that catches everything itself"
        if tree and tree[0] == "call" and called(tree) in ("assertThat", "expectThat", "assert_that") and len(tree[2]) == 1 and tree[2][0][0] not in ("both", "one", "constant") and not asked.kind(tree[2][0]) == "a yes or no":
            return f"calls {called(tree)}() and asks nothing about the value"
        if tree and tree[0] == "call" and scene.ending in (".py", *SCRIPT) and called(tree) in ("assertTrue", "ok", "assertFalse") and len(tree[2]) == 2 and (tree[2][1][0] in ("number", "constant") or tree[2][1][0] == "list" and all(one[0] in ("number", "text", "constant") for one in tree[2][1][1])):
            return f"gives {called(tree)}() two values, and it only looks at the first"
    return ""

