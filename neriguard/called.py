"""Find the functions of the shipped code that a test calls itself.

Nobody resolves types here. A name counts when it is declared in a file that the test can reach: through its imports and its package, through the types
in the headers of what it calls, and so on for three steps. Which of them really ran for a test is written down while it runs.
"""

import ast
from collections import defaultdict
import posixpath
import re

from .parts import within
from .slots import Source
from .worthless import NAME, masked_like
from .wrong import JVM, SUPPORTED, Target, header_of, refusal


STEPS, FILES, FUNCTIONS = 3, 30, 80
PACKAGE = re.compile(r'^[ \t]*package\s+([\w.`]+)', re.MULTILINE)
IMPORT = re.compile(r'^[ \t]*import\s+(?:static\s+)?([\w.`]+(?:\.\*)?)(?:\s+as\s+(\w+))?', re.MULTILINE)
DECLARED = re.compile(r'^[^\n"]*?\b(?:class|interface|object|record|enum(?!\s+class\b))\s+(\w+)|^(?:(?:public|internal|private|suspend|inline|infix|operator|tailrec|const|lateinit|actual|expect|@[\w.]+(?:\([^()\n]*\))?)\s+)*'
                      r'(?:fun|val|var|typealias)\s+(?:<[^>\n]*>\s*)?(?:[\w<>?, .*]+\.)?(\w+)', re.MULTILINE)
ALIAS = re.compile(r'\btypealias\s+(\w+)[^=\n]*=\s*([^\n]+)')
# These make classes that no source shows
GENERATED = {"R", "BuildConfig"}
# a[1], a + b, a in b, val (a, b) = c: the name of the function does not stand there
OPERATOR = re.compile(r'\boperator\b')
# A test that says that something is not there, or that nothing happened, also passes when the code does nothing. Whether that is right depends on what else is tested
ABSENT = re.compile(r'\bexactly\s*=\s*0\b|\bnever\s*\(|\bwasNot\b|\b(?:assert(?:False|Null|NotEquals|NotSame|NotIn|IsNone|IsNot|IsNotNone)|assertDoesNotExist|doesNotExist|assert_not_called|assert_not_awaited|verifyNoInteractions|verifyNoMoreInteractions'
                    r'|shouldNotBe|shouldBeNull|shouldBeFalse|shouldNotContain|shouldBeEmpty)\b|\.\s*(?:isNull|isFalse|isNotEqualTo|doesNotContain\w*|isEmpty|isNotIn|none)\b|\bassert\s+not\b|\bnot\s+in\b|\bis\s+None\b|!in\b|(?<![=!])!\s*[\w(]|==\s*(?:0|null|None|false|False)\b')
# That a hash is not the text itself also holds for a wrong one, and that a list has no bad entry for an empty one.
# That all of its entries are good is another matter: whoever says so expects some
DIFFERENT = re.compile(r'\b(?:assertNotEquals|assertNotSame|assertNotEqual|isNotEqualTo|isNotSameInstanceAs|shouldNotBe)\b')
NONE_OF_THEM = re.compile(r'\.\s*(?:none|doesNotContain\w*|noneMatch|isNotIn)\b|\b(?:assertNotIn|shouldNotContain|any)\b|\ball(?:Match)?\s*[({][^\n]*(?:!|\bnot\b)|!in\b|\bnot\s+in\b|\bassertFalse\s*\([^\n]*\b(?:contains|any|in)\b|!\s*[\w.]+\s*\.\s*(?:contains|any)\b|\bassert\s+not\s+any\b')
# Asks whether there is a result at all
THERE = re.compile(r'\b(?:assertNotNull|assertIsNotNone|isNotNull|notNullValue|shouldNotBeNull|checkNotNull|requireNotNull)\b|!!|!=\s*null\b|\bis\s+not\s+None\b|\?:')
# A double of a class of the code: mock(Cart.class), mockk<Cart>(), create_autospec(Cart)
DOUBLE = r'(?:\w+\.)*(?:relaxed)?(?:[Mm]ock\w*|[Ss]py\w*|create_autospec|MagicMock|AsyncMock)\s*(?:<\s*|\(\s*(?:spec(?:_set)?\s*=\s*)?)'
# These only hold values, so nothing of theirs can be left out
HOLDS = re.compile(r'\b(?:data|enum|value|record|annotation|interface)\b')
# These expect an error, which may come from somewhere else
EXPECTS = re.compile(r'\b(?:assertThrows|assertFails(?:With)?|assertFailsWith|shouldThrow|assertThatThrownBy|raises|assertRaises\w*|runCatching)\b|@(?:[\w.]+\.)?Test\s*\([^()\n]*\bexpected\s*=')
# Only says that something ends well or in time
ENDS_WELL = re.compile(r'\b(?:assertDoesNotThrow|shouldNotThrow\w*|assertTimeout\w*|withTimeout)\b')
MEASURES = re.compile(r'\b(?:measure(?:Time|NanoTime|TimeMillis|TimedValue)|nanoTime|perf_counter|currentTimeMillis|elapsedRealtime\w*)\b')
ENDS_WELL_NAME = re.compile(r"(?:(?:does|do|did|is|are|will|should|must)\s*(?:not|n t|nt)|never|without|no)\s+(?:a |an |any |the |be |get )*(?:crash|throw|hang|fail|block|deadlock|leak|error|exception|anr|stuck|freez|stackoverflow|stack overflow)"
                            r"|\b(?:stress|benchmark|performance|smoke|survives?|tolerates?)\b|不会?(?:崩|抛|卡|死锁|泄漏|报错)|压力|冒烟|性能", re.IGNORECASE)


def ends_well(case):
    """Whether a test says that it only looks whether the code gets through, or how long that takes. A name alone is not enough when the test then compares something."""
    body = masked_like(case.path, case.body)
    name = re.sub(r'[^\w\u4e00-\u9fff]+|_+', " ", re.sub(r'(?<=[a-z])(?=[A-Z])', " ", case.name))
    only = len(ENDS_WELL.findall(body))
    return bool(MEASURES.search(body) or (only or ENDS_WELL_NAME.search(name)) and case.checks <= only)


class Shipped:
    """What the shipped code of a commit declares, and where."""

    def __init__(self, config, always, paths, read):
        """read returns the text of a file, always is what counts as shipped whatever the settings say."""
        self.read = read
        self.paths = [path for path in sorted(paths) if path.endswith(SUPPORTED) and not config.is_test(path) and (config.is_product(path) or always.search(path))]
        self.sources, self.known = {}, None

    def source(self, path):
        if path not in self.sources:
            self.sources[path] = Source(path, self.read(path) or "")
        return self.sources[path]

    def names(self):
        """Return ({package: {name: files}}, {file: package}) for Kotlin and Java."""
        if self.known is None:
            packages, homes = defaultdict(lambda: defaultdict(list)), {}
            for path in self.paths:
                if path.endswith(JVM):
                    text = self.read(path) or ""
                    package = PACKAGE.search(text)
                    homes[path] = package[1].replace("`", "") if package else ""
                    for match in DECLARED.finditer(text):
                        packages[homes[path]][match[1] or match[2]].append(path)
            self.known = packages, homes
        return self.known

    def package_of(self, path):
        return self.names()[1].get(path, "")

    # ---- Where a name leads

    def visible(self, text, words, package=None):
        """Return (files that declare one of these words where this text can see it, imports that lead nowhere although they look like the project's)."""
        packages, _ = self.names()
        home = package if package is not None else (PACKAGE.search(text) or ["", ""])[1].replace("`", "")
        places, found, lost = [home], [], []
        for name, alias in IMPORT.findall(text):
            name = name.replace("`", "")
            scope, _, last = name.rpartition(".")
            if last == "*":
                places.append(scope)
            elif (alias or last) in words:
                # An import may name a member of an object: a.b.Prices.parse
                parts = name.split(".")
                files = next((packages[".".join(parts[:length])][parts[length]] for length in range(len(parts) - 1, 0, -1) if packages.get(".".join(parts[:length]), {}).get(parts[length])), [])
                found += files
                if not files and last not in GENERATED and any(one.split(".")[:3] == parts[:3] and len(parts) > 3 for one in packages if one.count(".") > 1):
                    lost.append(name)
        for place in places:
            known = packages.get(place, {})
            found += [path for word in words if word in known for path in known[word]]
        return list(dict.fromkeys(found)), lost

    def modules(self, path, text, words=None):
        """Return the files that a Python file imports. With words, only what gives it one of them."""
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return []
        found, folder = [], posixpath.dirname(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found += [file for one in node.names if words is None or (one.asname or one.name.split(".")[0]) in words for file in self.module(one.name, "")]
            elif isinstance(node, ast.ImportFrom):
                near = folder
                for _ in range(node.level - 1):
                    near = posixpath.dirname(near)
                home = near if node.level else None
                names = [one.name for one in node.names if words is None or one.name == "*" or (one.asname or one.name) in words]
                if names:
                    found += [file for name in names for file in self.module(f"{node.module or ''}.{name}".strip("."), home)] + (self.module(node.module or "", home) if node.module or node.level else [])
        return list(dict.fromkeys(found))

    def module(self, name, home):
        place = name.replace(".", "/")
        if home is not None and home != "":
            wanted = [posixpath.join(home, place) + ending for ending in (".py", "/__init__.py")]
            return [path for path in self.paths if path in wanted]
        if not place:
            return []
        return [path for path in self.paths if path.endswith(".py") and f"/{path}".endswith((f"/{place}.py", f"/{place}/__init__.py"))][:2]

    def reached(self, asked):
        """Return ([files that these pieces of tests reach], imports that lead nowhere). asked holds (path of the test file, its text, the words of the test)."""
        words = set().union(*(one for _, _, one in asked)) if asked else set()
        files, lost = [], []
        for path, text, own in asked:
            if path.endswith(".py"):
                files += self.modules(path, text, own)
            else:
                near, nowhere = self.visible(text, own)
                files += near
                lost += nowhere
        files = list(dict.fromkeys(files))
        first, waiting = set(files), list(files)
        for _ in range(STEPS - 1):
            further = []
            for path in waiting:
                source = self.source(path)
                if path.endswith(".py"):
                    further += self.modules(path, source.text, words | set(re.findall(r'\w+', " ".join(source.says(one.first, one.start) for one in source.classes))))
                    continue
                # What a function gives back, what a property is, and what a class is made of or extends
                headers = [source.visible[one.first:one.start] for one in source.classes] + [source.visible[(one.whole or (one.first,))[0]:one.start] for one in source.slots if one.name in words]
                headers += [source.visible[one.start:one.end][:300] for one in source.slots if one.kind == "val" and one.name in words]
                headers += [behind for name, behind in ALIAS.findall(source.visible) if name in words]
                further += self.visible(source.text, set(NAME.findall(" ".join(headers))), self.package_of(path))[0]
            waiting = [one for one in dict.fromkeys(further) if one not in files]
            files += waiting
        return files[:FILES], first, lost


class Called:
    """What one test asks of the shipped code."""

    def __init__(self, shipped, case, pieces, text_of, lent=frozenset()):
        """pieces holds [(path, code of the test or of a helper)], lent the names that come from other test files."""
        self.case, self.text = case, "\n".join(text for _, text in pieces)
        masked = [(path, masked_like(path, text)) for path, text in pieces]
        self.masked = "\n".join(text for _, text in masked)
        there = bool(THERE.search(self.masked))
        words = {path: set(NAME.findall(" ".join(one for other, one in masked if other == path))) for path, _ in masked}
        self.files, first, lost = shipped.reached([(path, text_of(path) or "", own) for path, own in words.items()])
        self.lost = [name for name in lost if not lent & set(name.split("."))]
        self.words = set().union(*words.values()) if words else set()
        # {class: the values that it may read from its objects}, those of objects that it makes itself, and the classes that it names
        self.targets, self.reads, self.values, self.types, self.builds = [], defaultdict(set), set(), set(), False
        self.aliases = defaultdict(set)
        for path in self.files:
            for name, behind in ALIAS.findall(shipped.source(path).visible) if path.endswith(".kt") else ():
                self.aliases[re.split(r'[<\s]', behind)[0].rpartition(".")[2]].add(name)
        for path in self.files:
            source = shipped.source(path)
            built = {one.called for one in source.classes if not HOLDS.search(source.visible[one.first:one.head]) and re.search(rf'\b{self.spelled(one.name)}\s*(?:<[^<>()\n]*>)?\(', self.masked)
                     or re.search(r'\bobject\s*$', source.visible[one.first:one.head].rpartition(one.name)[0])}
            private = {one.called for one in source.classes if re.search(r'\bprivate\b', source.visible[one.first:one.head])}
            for slot in source.slots:
                if slot.name in self.words and slot.kind == "val" and not path.endswith(".py") and self.after_a_dot(slot.name):
                    self.reads[slot.scope.rpartition(".")[2]].add(slot.name)
                    self.values |= {slot.name} if not slot.scope or within(slot.scope, built) else set()
                wanted = slot.name in self.words or path in first and OPERATOR.search(source.visible[slot.first:slot.head])
                if wanted and slot.kind in ("fun", "get") and not within(slot.scope, private):
                    reason = refusal(source, slot)
                    if reason not in ("is private", "belongs to the language", "has no inside", "has a header that this check cannot read"):
                        self.targets.append(Target(source, path, slot, reason, there))
            self.builds |= any(re.search(rf'\b{self.spelled(one.name)}\s*(?:<[^<>()\n]*>)?\(', masked_like(case.path, case.body)) for one in source.classes)
            self.types |= {one.name for one in source.classes if path in first and one.name in self.words and not HOLDS.search(source.visible[one.first:one.head])}
            for one in source.classes:
                # The properties of a constructor, and what a Python class puts into self
                names = [name for name, *_ in one.parameters] + (re.findall(r'\bself\.(\w+)\s*(?::[^=\n]+)?=(?!=)|^[ \t]+(\w+)[ \t]*:', source.words[one.first:one.end], re.MULTILINE) if path.endswith(".py") else [])
                found = {name for pair in names for name in (pair if isinstance(pair, tuple) else (pair,)) if name and self.after_a_dot(name)}
                self.reads[one.name] |= found
                self.values |= found if one.called in built else set()

    def spelled(self, name):
        """Return a pattern for a class under any name that it has."""
        return f"(?:{'|'.join(map(re.escape, sorted({name, *self.aliases.get(name, ())})))})"

    def after_a_dot(self, name):
        return re.search(rf'\.\s*{re.escape(name)}\b(?!\s*\()', self.masked) is not None

    def modest(self, functions, silent, again):
        """Whether the test may be right although the code does nothing: it looks for something that is not there, or that something stays as it was.

        functions holds the names of those that ran, silent says whether one of them has no result, and again whether the test asked for the same twice, before and after another one.
        """
        effect = silent or any(re.search(rf'(?:^|[;{{}}])[ \t]*(?:await\s+)?(?:[\w.]+\.)?{re.escape(name)}\s*[({{]', self.masked, re.MULTILINE) for name in functions)
        return bool(effect and (again or self.values or ABSENT.search(self.masked)) or NONE_OF_THEM.search(self.masked) or DIFFERENT.search(self.masked) or self.builds and (EXPECTS.search(self.masked) or self.case.throws))

    def surely(self, target):
        """Whether the text leaves no doubt that this function is meant, and no other one of the same name."""
        slot, name = target.slot, re.escape(target.slot.name)
        if not slot.scope:
            header = header_of(target.source, slot) if target.path.endswith(".kt") else None
            if header and header["receiver"]:
                # The test has a function of its own for the same kind of object, and that one goes first
                return re.search(rf'\bfun\s+(?:<[^>\n]*>\s*)?{re.escape(header["receiver"].strip())}\s*{name}\s*\(', self.masked) is not None
            return re.search(rf'(?<![\w.]){name}\s*[({{]', self.masked) is not None
        owner = self.spelled(slot.scope.removesuffix(".Companion").rpartition(".")[2])
        if re.search(rf'\b{owner}\s*(?:\([^()\n]*\)\s*)?\.\s*{name}\b', self.masked):
            return True
        holders = re.findall(rf'\b(\w+)\s*(?::\s*{owner}\b|(?::[^=:\n]*)?=\s*(?:(?:new\s+)?{owner}\s*\(|{DOUBLE}{owner}\b))|\b{owner}\s+(\w+)\s*[=;]', self.masked)
        return any(re.search(rf'(?<![\w.])(?:(?:self|this)\.)?{holder}\s*\.\s*{name}\b', self.masked) for pair in holders for holder in pair if holder)

    def alone(self, targets):
        """Whether these functions are all that a test can be about: it names no other class that does something, and reads no value."""
        owners = {part for target in targets for part in target.slot.scope.split(".")}
        return not self.values and not self.types - owners
