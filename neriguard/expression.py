"""Read one expression of any of the languages into a tree, and work it out as far as it only holds values that are written down.

A tree is a tuple: ("number", 3), ("text", "a"), ("constant", None), ("name", "x"), ("dot", x, "size"), ("call", f, (arguments)), ("index", x, i), ("slice", x, first, last),
("list", (items)), ("range", first, last, step), ("lambda", (names), body), ("named", "id", x), ("both", "<", x, y), ("one", "not", x), ("choice", condition, x, y).
What nobody can read here is None, and what nobody can work out raises Unknown.
"""

import re

from .language import closing


class Unknown(Exception):
    """The value depends on something that is not written down."""


SPACE = re.compile(r'\s*')
NAME = re.compile(r'(?:\$\d|[A-Za-z_$@][\w$]*|`[^`\n]+`)')
NUMBER = re.compile(r'(?:0[xX][\da-fA-F_]+|0[oObB][0-7_]+|\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][-+]?\d+)?)(?:[uUiIfF](?:8|16|32|64|128|size)|[uU]?[lL]|[fFdDmMn])?')
QUOTED = re.compile(r'"""|\'\'\'|"|\'|`')
# The types of f<String, List<Int>>(x) and collect::<Vec<_>>()
TYPES = re.compile(r'(?:::\s*)?<[\w\s,.?*&\[\]|:\'"]*(?:<[\w\s,.?*&\[\]|:]*(?:<[^<>()]*>[\w\s,.?]*)*>[\w\s,.?*&\[\]|:]*)*>(?=\s*[({])')
CONSTANTS = {"true": True, "false": False, "True": True, "False": False, "null": None, "None": None, "nil": None, "undefined": None}
# The weakest first
LEVELS = (
    (r'\|\||\bor\b|\?\?|\?:', "or"), (r'&&|\band\b', "and"), (r'===?|!==?|\bis\s+not\b|\bnot\s+in\b|!is\b|!in\b|\bis\b|\bin\b|\binstanceof\b', "=="), (r'<=|>=|<(?!<)|>(?!>)', "<"),
    (r'\b(?:to|until|downTo|zip|step|as\?|as!|as|satisfies)\b', "to"), (r'\.\.<|\.\.\.(?=\s*[\w(])|\.\.=?|:(?=\s*\()', ".."), (r'\+(?![+=])|-(?![-=>])', "+"), (r'\*(?!=)|//|/(?!=)|%(?!=)', "*"))
LEVELS = tuple((re.compile(pattern), kind) for pattern, kind in LEVELS)
OPERATOR = {"&&": "and", "||": "or", "??": "or", "?:": "or", "===": "==", "!==": "!=", "is": "==", "is not": "!=", "!in": "not in"}
ARROW = re.compile(r'\s*+(?::\s*+[\w<>\[\], |.?]*[\w>\]?])?\s*+(?:=>|->)')


class Reader:
    def __init__(self, masked, text, start=0, end=None, blocks=True):
        """blocks says that braces after a call or a bracket hold code, as in Kotlin and Swift."""
        self.masked, self.text, self.at, self.end, self.blocks = masked, text, start, len(masked) if end is None else end, blocks

    def space(self):
        self.at = min(self.end, SPACE.match(self.masked, self.at).end())

    def sees(self, pattern):
        """Return the match of a pattern at this place, without a step."""
        self.space()
        return re.compile(pattern).match(self.masked, self.at, self.end) if isinstance(pattern, str) else pattern.match(self.masked, self.at, self.end)

    def takes(self, pattern):
        match = self.sees(pattern)
        if match:
            self.at = match.end()
        return match

    def whole(self):
        try:
            found = self.expression()
            self.takes(r'[;,]')
            self.space()
        except (Unknown, RecursionError):
            return None
        return found if self.at >= self.end else None

    def expression(self, level=0):
        if level == 0 and (match := self.takes(r'lambda\b\s*([\w\s,*]*):')):
            return "lambda", tuple(re.findall(r'\w+', match[1])), self.expression()
        if level == len(LEVELS):
            return self.prefixed()
        left = self.expression(level + 1)
        pattern, kind = LEVELS[level]
        while match := self.takes(pattern):
            said = " ".join(match[0].split())
            if said == "zip":
                left = "call", ("dot", left, "zip"), (self.expression(level + 1),)
                continue
            if kind == "to" and said.startswith(("as", "satisfies")):
                self.takes(r'(?:\{[^{}]*\}|[\w.]+(?:<[^()]*?>)?)\??(?:\[\])*')
                continue
            right = self.expression(level + 1)
            if said in ("is", "!is", "instanceof") and (self.blocks or said == "instanceof"):
                left = "call", ("name", "isinstance"), (left, right)
                left = ("one", "not", left) if said == "!is" else left
                continue
            if said in ("..", "...", "..=", "..<", "until", "downTo"):
                # The last one belongs to a range or does not; ours always names the first that no longer does
                left = "range", left, right, {"until": "<", "..<": "<", "downTo": ">"}.get(said, "<" if said == ".." and self.end and getattr(self, "half_open", False) else "=")
            elif said != "step":
                left = "both", OPERATOR.get(said, said), left, right
        if level == 0:
            if self.takes(r'\?(?![.?\[:])'):
                first = self.expression()
                self.takes(r':')
                return "choice", left, first, self.expression()
            if match := self.sees(r'if\b(?!\s*\()'):
                self.at = match.end()
                condition = self.expression(1)
                if not self.takes(r'else\b'):
                    raise Unknown
                return "choice", condition, left, self.expression()
        return left

    def prefixed(self):
        if match := self.takes(r'!(?!=|i[sn]\b)|\bnot\b(?!\s+in\b)|-(?!>)|\+\+?|&mut\b|&&?|\*{1,2}|\.\.\.|(?:await|try[?!]?|new|typeof|async|yield|suspend|mut|ref|move|const|unsafe|any|some)\b(?!\s*(?:[({.=,)]|=>))'):
            said, inside = match[0], self.prefixed()
            return ("one", "not", inside) if said in ("!", "not") else ("one", "-", inside) if said == "-" else ("one", said, inside) if said in ("await", "typeof", "...", "*") else inside
        return self.followed(self.first())

    def kotlin_if(self):
        """Read if (got > 0) got else 490, also with braces around the values."""
        self.takes(r'if\s*')
        stop = min(self.end, closing(self.masked, self.at))
        condition = Reader(self.masked, self.text, self.at + 1, stop - 1, self.blocks).whole()
        self.at, values = stop, []
        for _ in range(2):
            braced = self.takes(r'\{')
            values.append(self.expression())
            if braced and not self.takes(r'\}') or not values[1:] and not self.takes(r'else\b'):
                raise Unknown
        return "choice", condition or ("name", "?"), *values

    def first(self):
        self.space()
        if self.at >= self.end:
            raise Unknown
        if match := self.takes(r'(?:[rRbBuUfF]{1,2})?(?=["\'`])|[$@](?=")|#?(?=")'):
            return self.quoted("f" in match[0].lower() or match[0] == "$")
        if match := self.takes(NUMBER):
            digits = re.sub(r'(?i)(?:[uif](?:8|16|32|64|128|size)|u?l|[mn]|(?<!x)[fd])$', "", match[0]).replace("_", "") if not match[0].lower().startswith(("0x", "0b", "0o")) else match[0].replace("_", "")
            try:
                return "number", int(digits, 0) if re.fullmatch(r'0[xXoObB]\w+|0|[1-9]\d*', digits) else float(digits)
            except ValueError as error:
                raise Unknown from error
        character = self.masked[self.at]
        if character == "(":
            stop = min(self.end, closing(self.masked, self.at))
            if arrow := ARROW.match(self.masked, stop, self.end):
                names = tuple(re.findall(r'(?:^|,)\s*+[({]?+\s*+(?:final\s++)?(?:\w++\s++(?=\w))?([\w$]++)', self.masked[self.at + 1:stop - 1]))
                self.at = arrow.end()
                return "lambda", names, self.body()
            self.at += 1
            items = self.items(stop - 1)
            self.at = stop
            return items[0] if len(items) == 1 and not re.search(r',\s*$', self.masked[:stop - 1]) else ("list", items)
        if character == "[":
            return self.brackets()
        if character == "{":
            return self.block() if self.blocks else self.pairs()
        if match := self.takes(r'\|([^|]*)\|\s*(?:->\s*\w+\s*)?'):
            return "lambda", tuple(re.findall(r'\b(?!mut\b)\w+(?=\s*(?:[,)&:]|$))', re.sub(r':[^,]*', "", match[1]))), self.body()
        if match := self.sees(r'async\s*(?=\()'):
            # An arrow function, unless async is the name of a function
            self.at = match.end() if ARROW.match(self.masked, closing(self.masked, match.end()), self.end) else self.at
            if self.at == match.end():
                return self.first()
        if match := self.takes(r'(?:async\s+)?(?:func|function)\b\s*\w*\s*(?=\()'):
            stop = closing(self.masked, self.at)
            names = tuple(re.findall(r'(?:^|,)\s*(\w+)', self.masked[self.at + 1:stop - 1]))
            opening = self.masked.find("{", stop, self.end)
            if opening < 0:
                raise Unknown
            self.at = opening
            return "lambda", names, self.body()
        if self.blocks and self.sees(r'if\s*\('):
            return self.kotlin_if()
        match = self.takes(NAME)
        if not match:
            raise Unknown
        name = match[0].strip("`").lstrip("@")
        if name in CONSTANTS:
            return "constant", CONSTANTS[name]
        if arrow := self.sees(r'=>|->'):
            self.at = arrow.end()
            return "lambda", (name,), self.body()
        if name in ("vec", "format") and self.takes(r'!\s*(?=[\[(])'):
            return self.brackets() if self.masked[self.at] == "[" else self.followed(("name", name))
        return "name", name

    def brackets(self):
        """Read a list, a dictionary of Swift, or a slice of Go with its type in front."""
        stop = min(self.end, closing(self.masked, self.at))
        if fields := re.compile(r'\[\d*\]\s*struct\s*\{([^{}]*)\}\s*(?=\{)').match(self.masked, self.at, self.end):
            # []struct{ cents, want int }{{1, 490}}
            names = [name for line in re.split(r'[;\n]', fields[1]) for name in re.findall(r'(?<!\w)\w++(?=\s*,|\s+[\w*\[(])', re.sub(r'(?<!\w)(\w++\s++)\S.*$', r'\1x', line.strip()))]
            self.at = fields.end()
            rows = self.pairs()[1]
            return "list", tuple(("object", tuple(("named", name, value) for name, value in zip(names, one[1]))) if one[0] == "object" and one[1] and one[1][0][0] != "named" else one for one in rows)
        typed = re.compile(r'\[[^\]]*\]\s*(?!as\b|satisfies\b)[\w.*]*(?:\[[^\]]*\]\s*\w+)?\s*(?=\{)').match(self.masked, self.at, self.end)
        if typed and not self.blocks:
            self.at = typed.end()
            stop = min(self.end, closing(self.masked, self.at))
        elif not self.blocks and (turned := re.compile(r'\[\]\s*(\w+)\s*(?=\()').match(self.masked, self.at, self.end)):
            # []byte(text)
            self.at = turned.end()
            return self.followed(("name", turned[1]))
        self.at += 1
        items = self.items(stop - 1)
        self.at = stop
        return "list", items

    def items(self, stop):
        """Read what stands between brackets, up to the closing one."""
        found, end = [], self.end
        self.end = stop
        while True:
            self.space()
            if self.at >= stop:
                break
            named = re.compile(r'(?:(\w+)\s*=(?![=>])|(\w+)\s*:(?!:))').match(self.masked, self.at, stop)
            if named and not (named[2] and self.masked[named.end():stop].lstrip()[:1] in ("", "=")):
                self.at = named.end()
                found.append(("named", named[1] or named[2], self.expression()))
            else:
                value = self.expression()
                if self.takes(r':(?!:)'):
                    value = "both", "to", value, self.expression()
                found.append(value)
            if not self.takes(r','):
                self.space()
                if self.at < stop:
                    raise Unknown
        self.end = end
        return tuple(found)

    def pairs(self):
        stop = min(self.end, closing(self.masked, self.at))
        self.at += 1
        found = self.items(stop - 1)
        self.at = stop
        return "object", found

    def body(self):
        """Read the code of a function that is written in place: one expression, or a block with nothing but a return."""
        self.space()
        if self.masked[self.at:self.at + 1] != "{":
            return self.expression()
        stop = min(self.end, closing(self.masked, self.at))
        inside = re.compile(r'\{\s*return\b\s*').match(self.masked, self.at, stop)
        found = Reader(self.masked, self.text, inside.end(), stop - 1, self.blocks).whole() if inside else None
        self.at = stop
        return found

    def block(self):
        """Read { it.size > 3 }, { row -> row.size > 3 } or { row in row.count > 3 }."""
        stop = min(self.end, closing(self.masked, self.at))
        head = re.compile(r'\{\s*(?:(\(?[\w\s,:<>?.]*\)?)\s*(?:->|\bin\b))?').match(self.masked, self.at, stop)
        names = tuple(re.findall(r'(?:^|[(,])\s*(\w+)', head[1])) if head[1] else ("it",)
        found = Reader(self.masked, self.text, head.end(), stop - 1, self.blocks).whole()
        self.at = stop
        return "lambda", names, found

    def quoted(self, filled):
        opening = QUOTED.match(self.masked, self.at)
        end = self.masked.find(opening[0], opening.end(), self.end)
        if end < 0:
            raise Unknown
        inside, self.at = self.masked[opening.end():end], end + len(opening[0])
        said = self.text[opening.end():end]
        if filled or inside.replace("_", "").strip() or opening[0] == "`" and "${" in said or re.search(r'(?<!\\)\$[\w{]', said) and self.blocks or re.search(r'\\\(', said) and self.blocks:
            return "filled", said
        return "text", said

    def followed(self, found):
        while True:
            if match := self.takes(r'(?:\?\.|!!\s*\.|!\s*\.(?!\.)|\.(?!\.)|::)\s*(?=[\w$`<])|!!|!(?!=)|\?(?=\s*(?:[).,;\[]|$))'):
                if not re.search(r'[.:]', match[0]):
                    continue
                if types := self.sees(TYPES) or self.sees(r'<[^<>()]*(?:<[^<>()]*>[^<>()]*)*>(?=\s*::)'):
                    self.at = types.end()
                    continue
                name = self.takes(NAME)
                if not name and (number := self.takes(r'\d+')):
                    found = "index", found, ("number", int(number[0]))
                    continue
                if not name:
                    raise Unknown
                found = "dot", found, name[0].strip("`")
                continue
            types = TYPES.match(self.masked, self.at, self.end)
            if types and found[0] in ("name", "dot"):
                self.at = types.end()
            opens = self.masked[self.at:self.at + 1] if self.at < self.end else ""
            # A new line begins with something else
            beside = self.sees(r'[({\[]') if not opens.strip() and "\n" not in self.masked[self.at:SPACE.match(self.masked, self.at).end()] else None
            opens = beside[0] if beside and beside[0] == "{" and self.blocks else opens
            if opens == "(":
                stop = min(self.end, closing(self.masked, self.at))
                self.at += 1
                given = self.items(stop - 1)
                self.at = stop
                found = "call", found, given
            elif opens == "[":
                found = self.indexed(found)
            elif opens == "{" and self.blocks and found[0] in ("name", "dot", "call"):
                self.space()
                code = self.block()
                found = ("call", found[1], (*found[2], code)) if found[0] == "call" and not (found[2] and found[2][-1][0] == "lambda") else ("call", found, (code,))
            elif opens == "{" and found[0] in ("name", "dot") and re.match(r'[A-Z]', found[-1]):
                # Order{ID: "a"} in Go and Rust
                found = "call", found, self.pairs()[1]
            else:
                return found

    def indexed(self, found):
        stop = min(self.end, closing(self.masked, self.at))
        sliced = Reader(self.masked, self.text, self.at + 1, stop - 1, self.blocks)
        if match := sliced.sees(r'(?::(?!:)|\.\.=?)'):
            first, sliced.at = None, match.end()
        else:
            # a range in the brackets is read as a whole
            first = sliced.expression(LEVELS.index(next(level for level in LEVELS if level[1] == "+")))
            match = sliced.takes(r':(?!:)|\.\.[=<.]?')
            if not match:
                sliced.space()
                if sliced.at < sliced.end:
                    raise Unknown
                self.at = stop
                return "index", found, first
        sliced.space()
        last = sliced.whole() if sliced.at < sliced.end else None
        if last is None and sliced.at < sliced.end:
            raise Unknown
        self.at = stop
        return "slice", found, first, last


def read(masked, text, blocks=True, half_open=False):
    """Return the tree of an expression, or None. half_open says that 1..3 ends before 3, as in Rust."""
    reader = Reader(masked, text, blocks=blocks)
    reader.half_open = half_open
    return reader.whole()


def parts(tree):
    """Yield a tree and everything in it."""
    if isinstance(tree, tuple):
        if tree and isinstance(tree[0], str):
            yield tree
        # The second place of a lambda holds only the names of its values
        for one in tree[2:] if tree[:1] == ("lambda",) else tree:
            yield from parts(one)


def names(tree):
    return {one[1] for one in parts(tree) if one[0] == "name" and len(one) == 2 and isinstance(one[1], str)}


def called(tree):
    """Return the name of the function that a tree calls at its end, or ""."""
    return (tree[1][-1] if tree[1][0] in ("name", "dot") else "") if tree and tree[0] == "call" else ""


LISTS = {"listOf", "arrayOf", "setOf", "arrayListOf", "mutableListOf", "intArrayOf", "longArrayOf", "sequenceOf", "asList", "of", "list", "tuple", "set", "Set", "Array", "sorted", "mutableSetOf", "linkedSetOf", "Stream"}
NOTHING = {"emptyFlow", "emptyList", "emptySet", "emptyArray", "emptyMap", "emptySequence"}
SAME = {"toList", "toMutableList", "toSet", "toTypedArray", "stream", "asSequence", "iter", "into_iter", "values", "sorted", "reversed", "toArray", "clone", "copy", "collect", "asIterable", "iterator", "to_vec", "copied", "cloned", "boxed", "sortedDescending", "asReversed",
        "distinct", "entries", "shuffled", "indices"}
SIZE = {"size", "length", "count", "len"}


def evaluate(tree, known=None):
    """Return the value of a tree; known holds the values of names. Anything else than plain values raises Unknown."""
    try:
        return worth(tree, known or {})
    except (ArithmeticError, AttributeError, LookupError, RecursionError, TypeError, ValueError) as error:
        raise Unknown from error


def worth(tree, known):
    kind = tree[0] if tree else ""
    if kind in ("number", "text", "constant"):
        return tree[1]
    if kind == "name":
        if tree[1] in known:
            return known[tree[1]]
        raise Unknown
    if kind == "list":
        return [worth(one, known) for one in tree[1]]
    if kind == "named":
        return worth(tree[2], known)
    if kind == "object" and tree[1] and all(one[0] == "named" for one in tree[1]):
        found = {}
        for _, name, one in tree[1]:
            try:
                found[name] = worth(one, known)
            except Unknown:
                continue
        return found
    if kind == "dot" and tree[2] not in SIZE | SAME:
        value = worth(tree[1], known)
        if isinstance(value, dict) and tree[2] in value:
            return value[tree[2]]
    if kind == "one" and tree[1] in ("not", "-"):
        value = worth(tree[2], known)
        return not value if tree[1] == "not" else -value
    if kind == "range":
        first, last = (worth(one, known) for one in tree[1:3])
        if not all(isinstance(one, int) for one in (first, last)) or abs(last - first) > 100_000:
            raise Unknown
        return list(range(first, last - 1, -1) if tree[3] == ">" else range(first, last + (tree[3] == "=")))
    if kind == "choice":
        return worth(tree[2] if worth(tree[1], known) else tree[3], known)
    if kind == "both":
        return joined(tree[1], tree[2], tree[3], known)
    if kind == "index":
        value, index = worth(tree[1], known), worth(tree[2], known)
        return value[index]
    if kind == "slice":
        value = worth(tree[1], known)
        first, last = (None if one is None else worth(one, known) for one in tree[2:])
        if isinstance(value, (str, list)) and all(one is None or isinstance(one, int) for one in (first, last)):
            return value[first:last]
    if kind == "dot" and tree[2] in SIZE:
        value = worth(tree[1], known)
        if isinstance(value, (str, list)):
            return len(value)
    if kind == "dot" and tree[2] in SAME:
        return worth(tree[1], known)
    if kind == "call":
        return answered(tree, known)
    raise Unknown


def joined(sign, left, right, known):
    first = worth(left, known)
    if sign in ("and", "or"):
        return first and worth(right, known) if sign == "and" else first or worth(right, known)
    second = worth(right, known)
    if sign == "to":
        return [first, second]
    if sign in ("in", "not in"):
        return (first in second) is (sign == "in")
    return {"==": lambda: first == second, "!=": lambda: first != second, "<": lambda: first < second, ">": lambda: first > second, "<=": lambda: first <= second, ">=": lambda: first >= second,
            "+": lambda: first + second, "-": lambda: first - second, "*": lambda: first * second, "%": lambda: first % second}[sign]()


def answered(tree, known):
    """Work out a call of the functions that every language has for lists and texts."""
    name, given = called(tree), [one for one in tree[2]]
    if tree[1][0] == "name" or name in ("of", "asList", "new") and tree[1][0] == "dot" and tree[1][1][0] == "name" and tree[1][1][1][:1].isupper():
        if name in NOTHING and not given or name == "new" and tree[1][0] == "dot" and tree[1][1] == ("name", "Vec") and not given:
            return []
        if name in ("len", "count") and len(given) == 1:
            return worth(("dot", given[0], "size"), known)
        if name in ("range", "rangeClosed"):
            values = [worth(one, known) for one in given]
            if all(isinstance(one, int) for one in values) and 1 <= len(values) <= 3 and (len(values) < 3 or values[2]) and all(abs(one) < 100_000 for one in values):
                return list(range(*values))
        if name in ("list", "tuple", "set", "sorted") and len(given) == 1:
            return worth(given[0], known)
        if name == "filter" and len(given) == 2:
            return worth(("call", ("dot", given[1], "filter"), (given[0],)), known)
        if name in LISTS and name not in ("list", "tuple", "set", "sorted", "Array", "Set"):
            return [worth(one, known) for one in given]
        raise Unknown
    if tree[1][0] != "dot":
        raise Unknown
    value = worth(tree[1][1], known)
    if name in ("range", "rangeClosed") or not isinstance(value, (str, list)):
        raise Unknown
    if name in SAME or name in SIZE and not given:
        return len(value) if name in SIZE else value
    if len(given) == 1 and given[0][0] in ("lambda", "named") and isinstance(value, list):
        return sifted(name, value, given[0][2] if given[0][0] == "named" else given[0], known)
    asked = [worth(one, known) for one in given]
    texts = {"startsWith": str.startswith, "starts_with": str.startswith, "startswith": str.startswith, "hasPrefix": str.startswith, "endsWith": str.endswith, "ends_with": str.endswith, "endswith": str.endswith, "hasSuffix": str.endswith}
    if name in ("isEmpty", "is_empty", "isNotEmpty", "isBlank", "isNotBlank", "strip", "trim") and not asked:
        bare = value.strip() if isinstance(value, str) else value
        return bare if name in ("strip", "trim") else (len(bare if "Blank" in name else value) == 0) is ("Not" not in name)
    if len(asked) == 1:
        if name in texts and isinstance(value, str) and isinstance(asked[0], str):
            return texts[name](value, asked[0])
        if name in ("contains", "includes") and (isinstance(value, list) or isinstance(asked[0], str)):
            return asked[0] in value
        if name in ("take", "drop", "skip", "limit", "takeLast", "dropLast") and isinstance(asked[0], int) and asked[0] >= 0:
            size = len(value)
            return {"take": value[:asked[0]], "limit": value[:asked[0]], "drop": value[asked[0]:], "skip": value[asked[0]:], "takeLast": value[max(0, size - asked[0]):], "dropLast": value[:max(0, size - asked[0])]}[name]
        if name == "slice" and isinstance(asked[0], int):
            return value[asked[0]:]
    if name in ("slice", "subList", "substring") and len(asked) == 2 and all(isinstance(one, int) for one in asked):
        return value[asked[0]:asked[1]]
    raise Unknown


def sifted(name, value, code, known):
    """Work out filter and what resembles it, one element after the other."""
    _, asked, body = code
    if name not in ("filter", "filterNot", "takeWhile", "all", "any", "none", "every", "some", "map") or body is None or not asked:
        raise Unknown

    def holds(element):
        names_ = dict(zip(asked, element)) if len(asked) > 1 and isinstance(element, list) else {asked[0]: element, "$0": element}
        return worth(body, {**known, **names_})

    answers = [holds(one) for one in value]
    if name == "map":
        return answers
    if name in ("all", "every"):
        return all(answers)
    if name in ("any", "some", "none"):
        return any(answers) is (name != "none")
    if name == "takeWhile":
        return value[:answers.index(False)] if False in answers else value
    return [one for one, kept in zip(value, answers) if bool(kept) is (name != "filterNot")]
