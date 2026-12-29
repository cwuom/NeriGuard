"""Tell the declarations of a source from what is inside of them: the parameters and the type are what others see, the inside is what the code does.

Read for Kotlin, Java and Python. Whatever is declared inside of a function belongs to its inside.
"""

import ast
from bisect import bisect_right
from dataclasses import dataclass
import re

from .jvm import CONSTRUCTOR, INITIALIZER, functions, readable, split
from .python_tests import FUNCTION, mask_python
from .source import IDENTIFIER, SCOPE, expression_end, find_body, mask, match_braces, skip_balanced


JVM = (".kt", ".java")
PROPERTY = re.compile(r'\b(?:val|var)\s+(?:<[^>\n]*>\s*)?(?:[\w<>?,. ]+\.)?(`[^`\n]+`|\w+)')
ACCESSOR = re.compile(r'\b(get|set)\s*\([^()\n]*\)')
# `private set` without an inside of its own
BARE_ACCESSORS = re.compile(r'(?:\s*(?:@\w+\s+)?(?:(?:private|internal|protected|public)\s+)?[gs]et\b(?![ \t]*[(\w=.]))*')
SECOND_CONSTRUCTOR = re.compile(r'\bconstructor\s*\(')
STATIC = re.compile(r'\bstatic\s*(?=\{)')
FIELD = re.compile(r'^[ \t]*(?:@[\w.]+(?:\([^()\n]*\))?\s+)*(?:(?:public|private|protected|static|final|volatile|transient)\s+)*(?!(?:return|package|import|throw|new)\b)'
                   r'[A-Za-z][\w.]*(?:<[^;=\n]*>)?(?:\[\])*\s+(\w+)\s*(?==(?!=))', re.MULTILINE)
JVM_IMPORT = re.compile(r'^[ \t]*import\s+(?:static\s+)?([\w.`*]+)(?:\s+as\s+(\w+))?[ \t]*;?[ \t]*$', re.MULTILINE)
PACKAGE = re.compile(r'^[ \t]*package\s[^\n]*$', re.MULTILINE)
# A line above a declaration that belongs to it
BEFORE = re.compile(r'\s*(?:@|(?:(?:public|private|internal|protected|open|override|suspend|inline|static|final|operator|abstract)\s*)+$)')
# The brackets of a type, but no arrow and no a < b
ANGLE = re.compile(r'(?<=\w)<|(?<![-=\s])>')
PARAMETER = re.compile(r'\s*(?:(?:@[\w.:]+(?:\([^()]*\))?|vararg|crossinline|noinline|private|internal|protected|public|override|val|var)\s+)*(\*{0,2}\w+)\s*(?::([^=]*(?:=(?==)[^=]*)*))?(?:=([\s\S]*))?$')
# A record looks like a method with the type record, and an enum of Java does not call itself a class
JAVA_RECORD = re.compile(r'\brecord(?=\s+\w+\s*(?:<[^<>{}()]*(?:<[^<>{}()]*>[^<>{}()]*)*>\s*)?\()')
JAVA_SCOPE = re.compile(r'(?<![.:@])\b(class|interface|enum)\b(?=\s+\w)')
JAVA_PARAMETER = re.compile(r'\s*+(?:(?:@[\w.]++(?:\([^()]*\))?|final)\s++)*([\s\S]*?\S)\s+(\w+)\s*$')
# These are used without their name standing there: `by`, +, [], in, for, destructuring
UNNAMED = re.compile(r'(?:getValue|setValue|provideDelegate|plus|minus|times|div|rem|not|get|set|contains|invoke|iterator|rangeTo|rangeUntil|compareTo|component\d+|plusAssign|minusAssign)$')


@dataclass(frozen=True)
class Slot:
    """One declaration, given by its places in the text."""
    kind: str
    scope: str
    name: str
    # Its annotations start at first and its name ends at head; the inside goes from start to end. A class has no inside of its own: start is where its body starts
    first: int
    head: int
    start: int
    end: int
    # [(name, type, default)]
    parameters: tuple = ()
    # Where the declaration of a Kotlin property starts and ends, together with its getter and setter
    whole: tuple = ()

    @property
    def key(self):
        return self.kind, self.scope, self.name

    @property
    def called(self):
        return f"{self.scope}.{self.name}" if self.scope else self.name


@dataclass(frozen=True)
class Import:
    name: str
    first: int
    end: int
    # What the name stands for, with its package or module
    target: str = ""


def unbroken(parts):
    """Put the parameters together again that were split at the comma of a Map<String, Int>."""
    found, held, depth = [], [], 0
    for part in parts:
        held.append(part)
        depth = max(0, depth + sum(1 if match[0] == "<" else -1 for match in ANGLE.finditer(part)))
        if depth == 0:
            found.append(",".join(held))
            held = []
    # What never closes was a comparison
    return found + held


def with_templates(text):
    """Blank comments and what the strings of a Kotlin file say, but not the names and the code in them."""
    code = list(mask(text, keep_template_code=True))
    # Where a string asks for two dollars, one of them is only a character
    for match in re.finditer(r'(?<!\\)\$([^\W\d]\w*)', text) if '$$"' not in text else ():
        if code[match.start()] == "_":
            code[match.start():match.end()] = " " + match[1]
            # So that the name does not run into the next word
            code[match.end():match.end() + 1] = " " if code[match.end():match.end() + 1] == ["_"] else code[match.end():match.end() + 1]
    return "".join(code)


class Source:
    """A text with its declarations."""

    def __init__(self, path, text):
        self.path, self.text = path, text
        python = path.endswith(".py")
        masked = mask_python(text) if python else mask(text, templates=path.endswith(".kt"))
        # Without comments, but with what the strings say
        self.visible = "".join(shown if shown == " " else real for real, shown in zip(text, masked))
        self.words = masked
        # The same with the names inside of Kotlin's strings: "$name" and "${name}"
        self.code = with_templates(text) if path.endswith(".kt") else masked
        self.imports, self.slots, self.classes = [], [], []
        # Where another import and another declaration of the file fit
        self.top = self.bottom = len(text)
        (self.read_python if python else self.read_jvm)()
        self.slots.sort(key=lambda slot: slot.first)

    def inside(self, slot):
        return self.text[slot.start:slot.end]

    def full(self, name):
        """Return a name of this file with its package or module, as an import would write it: a.b.Name, or a.b:name in Python."""
        if self.path.endswith(".py"):
            return f"{self.path.removesuffix('.py').removesuffix('/__init__').replace('/', '.')}:{name}"
        package = re.search(r'^[ \t]*package\s+([\w.`]+)', self.visible, re.MULTILINE)
        return f"{package[1].replace('`', '')}.{name}" if package else name

    def bindings(self):
        """Return {name: the full names of what it stands for} of what the file imports and declares. In Python the last one counts, elsewhere all of them do."""
        found = {}
        for one, target in sorted([*((one, one.target) for one in self.imports), *((slot, self.full(slot.name)) for slot in (*self.classes, *self.slots) if not slot.scope)], key=lambda one: one[0].first):
            found[one.name] = {target} | (set() if self.path.endswith(".py") else found.get(one.name, set()))
        return found

    def says(self, start, end):
        """Return the code between two places without comments and layout."""
        return " ".join(self.visible[start:end].split())

    def line(self, offset):
        return self.text.count("\n", 0, offset) + 1

    def after_parameters(self, slot):
        return skip_balanced(self.words, slot.head, "(", ")")

    def end_of(self, scope):
        """Return where another member of a class fits, or None."""
        return self.bottom if not scope else next((one.end - (0 if self.path.endswith(".py") else 1) for one in self.classes if one.called == scope and one.start < one.end), None)

    def read_jvm(self):
        kotlin = self.path.endswith(".kt")
        masked = readable(self.path, self.text if kotlin else JAVA_RECORD.sub("class ", self.text))
        pairs = match_braces(masked)
        for match in JVM_IMPORT.finditer(masked):
            self.imports.append(Import((match[2] or match[1].rpartition(".")[2]).strip("`"), match.start(), match.end(), match[1]))
        package = PACKAGE.search(masked)
        self.top = self.imports[-1].end if self.imports else package.end() if package else 0

        types = []
        for match in (SCOPE if kotlin else JAVA_SCOPE).finditer(masked):
            name = IDENTIFIER.match(masked, match.end())
            companion = not name and re.search(r'\bcompanion\s+$', masked[:match.start()])
            if not name and not companion:
                continue
            kind, body = find_body(masked, name.end() if name else match.end(), expression=False)
            opened = kind == "block" and body in pairs
            types.append((match.start(), name.end() if name else match.end(), body if opened else None, pairs[body] + 1 if opened else None, name[1].strip("`") if name else "Companion"))
        bodies = {body: (end, name) for _, _, body, end, name in types if body is not None}
        surroundings = Surroundings(masked)

        def scope_of(offset):
            return ".".join(name for body, (end, name) in sorted(bodies.items()) if body < offset < end)

        def member(offset):
            around = surroundings.at(offset)
            return around is None or around in bodies

        found, properties = [], {}

        def add(kind, name, start, head, body, end, parameters=(), of=None):
            found.append((kind, name, start, head, body, end, parameters, of))

        def inside(start, expression=True):
            """Return the span of the inside that follows a header, or None."""
            kind, body = find_body(masked, start, expression)
            if kind == "block":
                return (body, pairs[body] + 1) if body in pairs and body not in bodies else None
            return (body, min(expression_end(masked, body + 1) + 1, len(masked))) if kind else None

        for start, name, body, end in functions(masked, pairs):
            opening = re.compile(rf'{re.escape(name)}`?\s*\(').search(masked, start, body)
            add("fun", name, start, opening.end() - 1 if opening else body, body, end + (masked[body] == "{"), self.parameters_at(masked, opening.end() - 1) if opening else ())
        if kotlin:
            last = {}
            for match in sorted((*PROPERTY.finditer(masked), *ACCESSOR.finditer(masked)), key=lambda one: one.start()):
                if not member(match.start()):
                    continue
                around, accessor = surroundings.at(match.start()), match[1] in ("get", "set") and match[0].endswith(")")
                span = inside(match.end())
                if not accessor:
                    last[around] = match[1].strip("`"), match.start()
                    properties[match.start()] = match.end()
                    # The brace after `by lazy` belongs to the property, any other one to something else. In `val a: Int get() = 1` the = belongs to the getter
                    if span and not ACCESSOR.search(masked, match.end(), span[0]) and (masked[span[0]] == "=" or re.search(r'\bby\b', masked[match.end():span[0]])):
                        add("val", match[1].strip("`"), match.start(), match.end(), *span, of=match.start())
                        properties[match.start()] = span[1]
                elif span and around in last:
                    add(match[1], last[around][0], match.start(), match.end(), *span, of=last[around][1])
                    properties[last[around][1]] = span[1]
        else:
            for match in FIELD.finditer(masked):
                stop = masked.find(";", match.end())
                if member(match.start()) and stop > 0:
                    add("val", match[1], match.start() + len(match[0]) - len(match[0].lstrip()), match.end(), match.end(), stop)
        for number, match in enumerate(one for pattern in ((INITIALIZER, SECOND_CONSTRUCTOR) if kotlin else (CONSTRUCTOR, STATIC)) for one in pattern.finditer(masked) if member(one.start())):
            opening = masked.find("(", match.start(), match.end())
            span = inside(skip_balanced(masked, opening, "(", ")") if opening > 0 else match.end())
            if span:
                name = "init" if opening < 0 else "constructor"
                add(name, name, match.start(), max(opening, match.start()), *span, self.parameters_at(masked, opening) if opening > 0 else ())

        covered = 0
        for kind, name, start, head, body, end, parameters, of in sorted(found, key=lambda one: one[2]):
            if start >= covered:
                whole = () if of is None else (self.outset(masked, of), BARE_ACCESSORS.match(masked, properties[of]).end())
                self.slots.append(Slot(kind, scope_of(start), name, self.outset(masked, start), head, body, end, parameters, whole))
                covered = end
        insides = [(slot.start, slot.end) for slot in self.slots]
        for start, head, body, end, name in types:
            if not any(first <= start < last for first, last in insides):
                opening = re.compile(r'[^{}()=;]*\(').match(masked, head, body if body is not None else len(masked))
                parameters = self.parameters_at(masked, opening.end() - 1) if opening else ()
                self.classes.append(Slot("class", scope_of(start), name, self.outset(masked, start), opening.end() - 1 if opening else head,
                                         body if body is not None else head, end if body is not None else head, parameters))

    def parameters_at(self, masked, opening):
        """Return [(name, type, default)] of the parameters in these brackets."""
        found, place = [], opening + 1
        for part in unbroken(split(masked, opening)):
            place = masked.index(part, place)
            said = self.says(place, place + len(part))
            place += len(part)
            java = JAVA_PARAMETER.match(said) if self.path.endswith(".java") else None
            match = None if java else PARAMETER.match(said)
            found.append((java[2], java[1], "") if java else (match[1], (match[2] or "").strip(), (match[3] or "").strip()) if match else (said, "", ""))
        return tuple(found)

    @staticmethod
    def outset(masked, start):
        """Return where the annotations and modifiers of a declaration start."""
        bound = max(masked.rfind(character, 0, start) for character in "{};") + 1
        first = max(bound, masked.rfind("\n", 0, start) + 1)
        while first > bound:
            above = max(bound, masked.rfind("\n", 0, first - 1) + 1)
            if not BEFORE.match(masked[above:first - 1]):
                break
            first = above
        return first + len(masked[first:start]) - len(masked[first:start].lstrip())

    def read_python(self):
        try:
            tree = ast.parse(self.text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return
        # Not splitlines(), which also splits at a form feed
        starts, lines = [0], re.findall(r'[^\n]*\n|[^\n]+', self.text)
        for line in lines:
            starts.append(starts[-1] + len(line))

        def at(number, column):
            # The parser counts bytes
            return starts[number - 1] + len(lines[number - 1].encode()[:column].decode("utf-8", "replace"))

        def visit(body, scope):
            for node in body:
                first = at(min((one.lineno for one in getattr(node, "decorator_list", ())), default=node.lineno), node.col_offset)
                end = at(node.end_lineno, node.end_col_offset)
                if isinstance(node, (ast.Import, ast.ImportFrom)) and not scope:
                    home = f"{'.' * node.level}{node.module or ''}:" if isinstance(node, ast.ImportFrom) else ""
                    if getattr(node, "module", None) != "__future__":
                        for alias in node.names:
                            # import a.b makes the name a
                            name = alias.asname or alias.name.split(".")[0]
                            self.imports.append(Import(name, first, end, home + alias.name if home or alias.asname else name))
                elif isinstance(node, FUNCTION):
                    start = at(node.body[0].lineno, node.body[0].col_offset)
                    arguments = node.args
                    written = [*arguments.posonlyargs, *arguments.args]
                    given = [*[None] * (len(written) - len(arguments.defaults)), *arguments.defaults, *arguments.kw_defaults]
                    parameters = [(one.arg, "", ast.unparse(default) if default else "") for one, default in zip((*written, *arguments.kwonlyargs), given)]
                    parameters += [(mark + one.arg, "", "") for mark, one in (("*", arguments.vararg), ("**", arguments.kwarg)) if one]
                    self.slots.append(Slot("fun", scope, node.name, first, self.text.index("(", self.text.index(node.name, at(node.lineno, node.col_offset) + 4)), start, end, tuple(parameters)))
                elif isinstance(node, ast.ClassDef):
                    self.classes.append(Slot("class", scope, node.name, first, at(node.lineno, node.col_offset), at(node.body[0].lineno, node.body[0].col_offset), end))
                    visit(node.body, f"{scope}.{node.name}" if scope else node.name)
                elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                    target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                    if isinstance(target, ast.Name):
                        self.slots.append(Slot("val", scope, target.id, first, first + len(target.id), at(node.value.lineno, node.value.col_offset), end))

        visit(tree.body, "")


class Surroundings:
    """The innermost bracket around any place of a text."""

    def __init__(self, masked):
        self.places, self.open, stack = [], [], []
        for match in re.finditer(r'[(){}\[\]]', masked):
            if match[0] in "({[":
                stack.append(match.start())
            elif stack:
                stack.pop()
            self.places.append(match.start())
            self.open.append(stack[-1] if stack else None)

    def at(self, offset):
        index = bisect_right(self.places, offset) - 1
        return self.open[index] if index >= 0 else None
