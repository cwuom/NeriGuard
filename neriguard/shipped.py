"""Find the functions and types of the code by their name, to see what a test really asks of them."""

import ast
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
import re

from . import jvm, outline, python_tests
from .braces import said, with_braces
from .language import closing, suffix
from .outline import SCRIPT
from .questions import JVM, end_of_statement
from .subjects import grep


@dataclass(frozen=True)
class Declared:
    """A function or a type of the code."""
    name: str
    path: str
    # "function" or "type"
    kind: str
    # The class, struct or object around it, or what it extends
    owner: str
    # [(name, type, whether it has a default)]
    takes: tuple
    # The written type of the result, "" when none is written, and "nothing" when there is none
    returns: str
    # The body or the expression, with and without texts
    text: str = field(repr=False)
    masked: str = field(repr=False)
    # The rest of the file around it
    file: str = field(default="", repr=False)

    @property
    def needs(self):
        return sum(not optional for *_, optional in self.takes)


WORD = r'(?<![\w$]){name}(?![\w$])'
KOTLIN = re.compile(r'\bfun\s+(?:<[^>]*>\s*)?(?:(?P<owner>[\w.]+)(?:<[^()]*?>)?\??\s*\.\s*)?(?P<name>\w+)\s*(?=\()')
JAVA = re.compile(r'(?<![\w.])(?P<returns>(?!(?:return|new|else|throw|public|private|protected|static|final|synchronized|abstract|default|record)\b)[A-Za-z][\w.]*(?:<[^()\n;=]*>)?(?:\[\])*)\s+(?P<name>\w+)\s*(?=\([^;{}()]*(?:\([^()]*\)[^()]*)*\)\s*(?:throws\s[\w.,\s]+)?\{)')
SCRIPTED = re.compile(r'(?:\bfunction\s*\*?\s*|(?:^|(?<=[;{}\n]))[ \t]*(?:(?:public|private|protected|static|async|readonly|override|get)\s+)*)(?P<name>[\w$]+)\s*(?:<[^()]*?>)?\s*(?=\()|\b(?:const|let)\s+(?P<other>[\w$]+)\s*(?::[^=\n]{1,300}?)?=\s*(?:async\s*)?(?=\([^()]*(?:\([^()]*\)[^()]*)*\)\s*(?::[^=\n]*?)?=>)', re.MULTILINE)
GOLANG = re.compile(r'^func\s+(?:\(\s*\w*\s*\*?(?P<owner>\w+)(?:\[[^\]]*\])?\s*\)\s*)?(?P<name>\w+)\s*(?:\[[^\]\n]*\])?\s*(?=\()', re.MULTILINE)
SWIFTLY = re.compile(r'\bfunc\s+(?P<name>\w+)\s*(?:<[^>()]*>)?\s*(?=\()')
RUSTY = re.compile(r'\bfn\s+(?P<name>\w+)\s*(?:<[^()]*?>)?\s*(?=\()')
FUNCTIONS = {".kt": KOTLIN, ".java": JAVA, **dict.fromkeys(SCRIPT, SCRIPTED), ".go": GOLANG, ".swift": SWIFTLY, ".rs": RUSTY}
TYPES = re.compile(r'\b(?P<word>class|struct|object|interface|extension|enum|record|actor|impl|protocol|trait|type)\s+(?:<[^>]*>\s*)?(?P<name>\w+)')
FAMILIES = (JVM, (".py",), SCRIPT, (".go",), (".swift",), (".rs",))
SPACED, TYPE = "[[:space:]]+", "(class|interface|enum|object|record|struct|protocol|actor|trait|type|typealias)[[:space:]]+[[:alnum:]_`]"
# Lines that may declare something, as git grep has them
KOTLIN_LINE = rf"(^|[^[:alnum:]_])(fun{SPACED}[^=]|{TYPE})"
DECLARING = {
    # In Kotlin the second half would find every call at the start of a line
    (".kt",): KOTLIN_LINE,
    (".java",): rf"{KOTLIN_LINE}|^[[:space:]]*([[:alnum:]_.<>?,@]|\[\]|[[:space:]])+[[:space:]][[:alnum:]_]+[[:space:]]*\(",
    (".py",): rf"^[[:space:]]*(async{SPACED})?(def|class){SPACED}|^[A-Z][[:alnum:]_]*[^=]*=.*(None|Optional)",
    SCRIPT: rf"(^|[^[:alnum:]_])(function|class|interface|enum|type|const|let){SPACED}[[:alnum:]_$]|^[[:space:]]*([[:alnum:]_$]+{SPACED})*[[:alnum:]_$]+[[:space:]]*(<[^()]*>)?\(.*(\{{|,)[[:space:]]*$",
    (".go",): rf"^(func|type){SPACED}", (".swift",): rf"(^|[^[:alnum:]_])(func{SPACED}|{TYPE})", (".rs",): rf"(^|[^[:alnum:]_])(fn{SPACED}|{TYPE})"}
# What a declaration without a value to give back says about its result
NO_RESULT = {"Unit", "void", "None", "Void", "()", "undefined", "never"}


def returned(ending, masked, after, match):
    """Return the written type of the result between the brackets of a function and its body."""
    if ending == ".java":
        return match["returns"]
    before = {".kt": r'\s*:\s*', ".go": r'[ \t]*', ".swift": r'\s*(?:async\s+)?(?:throws\s+|rethrows\s+)?->\s*', ".rs": r'\s*->\s*'}.get(ending, r'\s*:\s*')
    found = re.compile(before + (r'((?:[^\n={]|\{[^{}\n]*\}(?=\s*(?:\{|=>|\[)))*)' if ending in SCRIPT else r'((?:[^\n={]|->)*)')).match(masked, after)
    said_ = found[1].strip() if found else ""
    return re.split(r'\bwhere\b', said_)[0].strip()


@lru_cache(maxsize=256)
def masked_file(ending, text):
    return jvm.mask(text, templates=ending == ".kt", keep_template_code=ending == ".kt") if ending in JVM else outline.LANGUAGES[ending].mask(text)


@lru_cache(maxsize=256)
def tree_of(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def declared_in(path, text, name):
    """Return the functions and types with this name in one file."""
    ending = suffix(path)
    if ending == ".py":
        return in_python(path, text, name)
    masked = masked_file(ending, text)
    around = [(masked.find("{", match.end()), match["name"]) for match in TYPES.finditer(masked)]
    if ending == ".rs":
        around = [(masked.find("{", match.end()), (re.search(r'\bfor\s+(\w+)', masked[match.start():masked.find("{", match.end())]) or [None, match["name"]])[1]) for match in TYPES.finditer(masked)]
    # A class without a body stands in front of the bracket of the next one, which belongs to the last name before it
    around = [(first, closing(masked, first), other) for first, other in dict(around).items() if first >= 0]
    found = []
    for match in FUNCTIONS[ending].finditer(masked):
        known = match.groupdict()
        if (known["name"] or known.get("other")) != name or name in ("if", "for", "while", "switch", "catch", "return", "function"):
            continue
        opening = match.end()
        after = closing(masked, opening)
        body = body_of(ending, masked, after)
        if body is None:
            continue
        owner = known.get("owner") or next((other for first, last, other in sorted(around, reverse=True) if first < match.start() < last), "")
        found.append(Declared(name, path, "function", owner.rsplit(".", 1)[-1], parameters(ending, masked, opening), returned(ending, masked, after, match), text[slice(*body)], masked[slice(*body)], text))
    for match in TYPES.finditer(masked):
        if match["name"] == name and match["word"] not in ("impl", "extension"):
            opening = re.compile(r'\s*+(?:<[^()]*?>)?\s*+(?:@\w+\s++)?(?:(?:private|internal|protected|public)\s++)?(?:constructor\s*+)?(?=\()').match(masked, match.end())
            first = masked.find("{", closing(masked, opening.end()) if opening else match.end())
            end = end_of_statement(masked, match.start())
            stop = closing(masked, first) if 0 <= first < end or first >= 0 and not opening else end
            found.append(Declared(name, path, "type", "", parameters(ending, masked, opening.end()) if opening else (), "", text[match.start():stop], masked[match.start():stop], text))
    return found


def body_of(ending, masked, after):
    """Return where the body of a function stands whose brackets end at an offset, or None for one without."""
    if ending in (".kt", ".java"):
        opening = re.compile(r'(?:[^\n={};]|\n(?=\s*(?:=|:|\{|where\b|throws\b)))*(?P<sign>[={])').match(masked, after)
        if not opening:
            return None
        return (opening.end(), end_of_statement(masked, opening.end())) if opening["sign"] == "=" else (opening.start("sign"), closing(masked, opening.start("sign")))
    if ending in SCRIPT and not re.compile(r'\s*(?:\{|:|=>)').match(masked, after):
        # A call, not a declaration
        return None
    opening = re.compile(r'(?:[^{};]|\{[^{}\n;]*\}(?=\s*(?:\{|=>|\[)))*?(?P<sign>=>(?!\s*\{)|\{)').match(masked, after)
    if not opening:
        return None
    return (opening.end(), end_of_statement(masked, opening.end())) if opening["sign"] == "=>" else (opening.start("sign"), closing(masked, opening.start("sign")))


def whole_types(pieces):
    """Yield the values between two brackets, with Map<String, Int> in one piece."""
    waiting = ""
    for piece in pieces:
        waiting = f"{waiting}, {piece}" if waiting else piece
        bare = re.sub(r'[-=]>', "", waiting)
        if bare.count("<") <= bare.count(">"):
            yield waiting
            waiting = ""
    if waiting:
        yield waiting


def parameters(ending, masked, opening):
    found = []
    for one in whole_types(jvm.split(masked, opening)):
        words = one.strip()
        optional = re.search(r'(?<![=!<>])=(?!=|>)', words) is not None or words.startswith(("vararg", "...")) or "..." in words or re.match(r'\w+\?', words) is not None
        words = re.split(r'(?<![=!<>])=(?!=|>)', words)[0].strip()
        if ending == ".java":
            named = re.match(r'(?:final\s+|@\w+(?:\([^)]*\))?\s+)*(?P<type>.*\S)\s+(?P<name>\w+)$', words, re.DOTALL)
        elif ending == ".go":
            named = re.match(r'(?P<name>\w+)(?:\s+(?P<type>.+))?$', words, re.DOTALL)
        else:
            named = re.match(r'(?:(?:private|public|protected|internal|readonly|override|val|var|crossinline|noinline|vararg|mut|_|@\w+(?:\([^)]*\))?|\w+(?=\s+\w+\s*:))\s+)*(?P<name>&?\s*(?:mut\s+)?\w+)\??\s*(?::\s*(?P<type>.+))?$', words, re.DOTALL)
        if ending == ".rs" and re.fullmatch(r"&?\s*(?:'\w+\s+)?(?:mut\s+)?self", words):
            continue
        found.append((named["name"], (named["type"] or "").strip(), optional) if named else (words, "", optional))
    if ending == ".go":
        # a, b int gives both the same type
        for place in range(len(found) - 2, -1, -1):
            if not found[place][1]:
                found[place] = (found[place][0], found[place + 1][1], False)
    return tuple(found)


def in_python(path, text, name):
    tree, found = tree_of(text), []
    if tree is None:
        return found

    def visit(body, owner):
        for node in body:
            if isinstance(node, python_tests.FUNCTION) and node.name == name:
                source = with_braces("\n".join(map(ast.unparse, node.body))) or ""
                given = [*node.args.posonlyargs, *node.args.args]
                optional = [False] * (len(given) - len(node.args.defaults)) + [True] * len(node.args.defaults)
                takes = [(one.arg, said(one.annotation), has) for one, has in zip(given, optional) if one.arg not in ("self", "cls")]
                takes += [(one.arg, said(one.annotation), default is not None) for one, default in zip(node.args.kwonlyargs, node.args.kw_defaults)]
                found.append(Declared(name, path, "function", owner, tuple(takes), said(node.returns).strip("'\"") if not isinstance(node, ast.AsyncFunctionDef) else "Promise", source, python_tests.mask_python(source), text))
            elif isinstance(node, ast.ClassDef):
                if node.name == name:
                    source = with_braces(ast.unparse(node)) or ""
                    made = next((one for one in node.body if isinstance(one, python_tests.FUNCTION) and one.name == "__init__"), None)
                    takes = tuple((one.arg, said(one.annotation), False) for one in made.args.args[1:]) if made else ()
                    found.append(Declared(name, path, "type", "", takes, "", source, python_tests.mask_python(source), text))
                visit(node.body, node.name)
            elif isinstance(node, (ast.If, ast.Try)):
                visit(node.body, owner)

    visit(tree.body, "")
    return found


def module(path):
    return path.partition("/src/")[0] if "/src/" in path else ""


class Shipped:
    """The declarations of one commit, looked up when somebody asks for a name."""

    def __init__(self, judge):
        self.judge, self.known, self.places = judge, {}, {}

    def files(self, family):
        """Return {name: the files of the code with a line that may declare it}."""
        if family not in self.places:
            subjects, found = self.judge.subjects, defaultdict(set)
            lines = [one for endings, expression in DECLARING.items() if set(endings) <= set(family) for one in grep(self.judge.repository, self.judge.commit, expression, endings)]
            for path, line in lines:
                if subjects.code(path):
                    for name in re.findall(r'(?<![\w$])[A-Za-z_$][\w$]+(?=\s*(?:$|[(<=:{\[,;]|[ \t]+(?:struct|interface|extends|implements|where)\b))', line):
                        found[name].add(path)
            self.places[family] = found
        return self.places[family]

    def named(self, path, name):
        """Return the declarations with this name in the code that a test file can use."""
        family = next(one for one in FAMILIES if suffix(path) in one)
        key = family, name
        if key not in self.known:
            files = sorted(self.files(family).get(name, ()))[:40]
            self.known[key] = [one for file in files for one in declared_in(file, self.judge.repository.read(self.judge.commit, file) or "", name)]
        found = self.known[key]
        # The same name in another module belongs to something else
        near = [one for one in found if module(one.path) == module(path)]
        return near or found

    def functions(self, path, name, owner=""):
        """Return the functions with this name, those of one type when it has any."""
        found = [one for one in self.named(path, name) if one.kind == "function"]
        ours = [one for one in found if owner and one.owner == owner]
        return ours or found

    def types(self, path, name):
        return [one for one in self.named(path, name) if one.kind == "type"]

    def has_member(self, path, name):
        """Whether the code itself may declare a value or a function with this name, so that it need not be the one that a list has."""
        family = next(one for one in FAMILIES if suffix(path) in one)
        key = family, name, "member"
        if key not in self.known:
            declares = re.compile(rf'\b(?:va[lr]|let|get|fun|func|fn|def)\s+(?:[\w<>?.]+\.)?{name}\b|(?<![\w.]){name}\??\s*:\s*[\w\[]|\b(?:self|this)\.{name}\s*=(?!=)|\bnamedtuple\b.*\b{name}\b|'
                                  rf'\b(?:int|long|short|byte|double|float|Integer|Long)\s+{name}\b|(?<![\w.]){name}\s+u?(?:int|float)\d*\b')
            self.known[key] = any(file.endswith(family) and self.judge.subjects.code(file) and declares.search(line) for file, line in self.judge.repository.lines_with(name))
        return self.known[key]

    def another_name_for(self, path, name):
        """Return the types that a name stands for: type Found = Order | undefined."""
        family = next(one for one in FAMILIES if suffix(path) in one)
        stands = re.compile(rf'^[ \t]*(?:\w+\s+)*?{re.escape(name)}\s*(?:<[^=\n]*>)?\s*(?::\s*[\w.]+\s*)?=(?!=)\s*([^;\n]+(?:\n\s*\|[^;\n]+)*)', re.MULTILINE)
        return [match[1].strip() for file in sorted(self.files(family).get(name, ()))[:40] for match in stands.finditer(self.judge.repository.read(self.judge.commit, file) or "")]
