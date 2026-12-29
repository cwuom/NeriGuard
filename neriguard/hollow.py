"""Find tests whose checks all pass whatever the code does: the answer is fixed, or the check stands where nothing has to lead."""

import re

from . import jvm
from .echoes import Echoes
from .expression import Unknown, called, evaluate, parts
from .language import closing
from .lent import checks_of
from .outline import SCRIPT
from .problem import LISTENS, NOTICED, RUNS_NOW, Problem
from .questions import FAILS, JVM, NOTHING, Scene, about, negated
from .shipped import NO_RESULT, Shipped, declared_in
from .timing import fails_before, thrown_away, too_early


# Nobody hears of a check in here, unless something waits for it
LATER = re.compile(r'^(?:setTimeout|setInterval|setImmediate|queueMicrotask|nextTick|requestAnimationFrame|Task|detached|asyncAfter|go|Thread|Timer)$')
WHEN_PRESENT = re.compile(r'^(?:ifPresent|ifLet|onSuccess|if_some)$')
AFTER_AN_ERROR = re.compile(r'^(?:onFailure|recover\w*|exceptionally|mapError|catchError)$')
KEEPS = re.compile(r'^(?:add\w*|push|append|insert|put|set\w*|plus|offer|emplace\w*)$')
TELLS = re.compile(r'\bexpect\s*\.\s*(?:assertions|hasAssertions)\b|\bconfirmation\s*\(|\bplan\s*\(')
EVERY = {"all", "every", "allMatch", "allSatisfy"}
NO_ONE = {"none", "noneMatch"}
SOME = {"any", "some", "anyMatch"}
GOES_THROUGH = re.compile(r'^(?:forEach\w*|each\w*|for_each|onEach\w*|map\w*|forEachOrdered)$')
YES_OR_NO = {"isEmpty", "isNotEmpty", "isBlank", "isNotBlank", "contains", "startsWith", "endsWith", "is_empty", "includes", "startswith", "endswith", "hasPrefix", "hasSuffix", "equals", "all", "any", "none", "every", "some", "containsKey", "has"}
PRIMITIVE = {"boolean", "int", "long", "double", "float", "short", "byte", "char"}
MAY_BE_MISSING = re.compile(r'\?\s*$|!\s*$|\b(?:None|Optional|Any|any|unknown|undefined|null|void|never|Nothing|Object|object)\b|^[A-Z]$')
# Names that a mock of Python has no check for: it answers them with another mock, and that is true
NO_CHECK_OF_A_MOCK = {"called_once_with", "called_once", "called_with", "has_calls", "has_been_called", "called_once_and_only_with", "not_called", "any_call", "is_called"}
UPPER_BOUND = re.compile(r'at_?most|limit|no_?more|never_?more|more_?than|cap(?:ped|acity)?|max|bound|exceed|throttl|debounc|too_?many', re.IGNORECASE)
SHAPE = {"declaredMethods", "getDeclaredMethods", "getDeclaredMethod", "getMethod", "getMethods", "declaredFunctions", "memberFunctions", "declaredMemberFunctions", "returnType", "getReturnType", "parameterTypes", "getParameterTypes", "parameterCount", "declaredFields",
         "getDeclaredFields", "getDeclaredField", "memberProperties", "declaredMemberProperties", "signature", "getfullargspec", "__annotations__", "__code__"}
RUNS_WHAT_IT_FOUND = re.compile(r'\binvoke\w*\s*\(|\bnewInstance\b|\bisAccessible\b|\bsetAccessible\b|\.\s*(?:get|set|call|callBy)\s*\(\s*\w|\bgetAnnotation\w*|\bannotations\b|\bisAnnotationPresent\b|\bfindAnnotation\b|\bmodifiers\b|\bgetModifiers\b|\bjavaMethod\b')
COPIES = {"copy", "clone", "deepcopy", "structuredClone", "toList", "toMutableList", "to_vec", "to_owned", "to_string", "toString", "slice", "copyOf"}
SIZES = {"size", "length", "count", "len", "indices", "lastIndex", "isEmpty", "isNotEmpty", "is_empty", "first", "last", "single", "toHaveLength"}


class Asked:
    """Judges the checks of one test."""

    def __init__(self, judge, case, cases):
        self.judge, self.case, self.cases = judge, case, cases
        self.file, self.visible, self.shared, self.chunks = judge.about(case.path, cases)
        self.scene = Scene(case.path, case.body, self.file)
        self.shipped = shipped_by(judge)
        self.declared = {}
        self.echoes = Echoes(self)

    def mine(self, name):
        """Return the functions with this name that the test file declares."""
        if name not in self.declared:
            self.declared[name] = [one for one in declared_in(self.case.path, self.file, name) if one.kind == "function"] if re.search(rf'(?<!\w){re.escape(name)}\b', self.file) else []
        return self.declared[name]

    def extends(self, name):
        """Whether the test file declares an extension with this name."""
        return re.search(rf'\bfun\s+(?:<[^>]*>\s*)?[\w.]+(?:<[^()]*?>)?\??\s*\.\s*{re.escape(name)}\s*\(', self.scene.mask(self.file)) is not None

    # What the values are

    def resolved(self, tree, depth=0):
        """Return what stands behind a name that is written once."""
        while tree and tree[0] == "name" and depth < 6:
            value, depth = self.scene.value(tree[1]), depth + 1
            if value is None:
                return tree
            tree = value
        return tree

    def owner(self, tree):
        """Return the type of the object that a method is called on, as far as the test made it, or ""."""
        tree = self.resolved(tree)
        if tree and tree[0] == "call" and tree[1][0] == "name" and tree[1][1][:1].isupper():
            return tree[1][1]
        return ""

    def functions(self, tree):
        """Return the declarations of the shipped function that a tree calls at its end."""
        if not tree or tree[0] != "call" or tree[1][0] not in ("name", "dot"):
            return []
        name = called(tree)
        if self.mine(name) and (tree[1][0] == "name" or self.extends(name)) or tree[1][0] == "dot" and self.foreign(tree[1][1]):
            return []
        return self.shipped.functions(self.case.path, name, self.owner(tree[1][1]) if tree[1][0] == "dot" else "")

    def foreign(self, tree):
        """Whether something is a module or a class of a library."""
        if tree[0] != "name" or tree[1] in self.visible or tree[1] in self.scene.assigned or tree[1] in self.scene.outside:
            return False
        name = re.escape(tree[1])
        return re.search(rf'^\s*(?:import|from)\b[^\n]*(?<!\w){name}(?!\w)|^\s*(?:\w+\s+)?"(?:[\w./-]+/)?{name}"\s*$', self.file, re.MULTILINE) is not None

    def from_code(self, tree, depth=0):
        """Whether a value comes out of the code: a function of the project made it."""
        for one in parts(tree):
            if one[0] == "call" and self.functions(one):
                return True
            if one[0] == "name" and depth < 5 and (value := self.scene.value(one[1])) is not None and self.from_code(value, depth + 1):
                return True
        return False

    def kind(self, tree, depth=0):
        """Return what a value is that can never be missing, or ""."""
        tree = self.resolved(tree)
        if tree is None or depth > 4:
            return ""
        if tree[0] == "both":
            return "a yes or no" if tree[1] in ("==", "!=", "<", ">", "<=", ">=", "in", "not in") else self.kind(tree[2], depth + 1) and self.kind(tree[3], depth + 1) if tree[1] in ("and", "or") else ""
        if tree[0] == "one":
            if tree[1] == "await":
                return self.result(tree[2], waited=True)
            return "a yes or no" if tree[1] == "not" else ""
        if tree[0] in ("number", "text", "filled", "list", "object", "range"):
            return {"number": "a number", "range": "a list", "list": "a list", "object": "an object"}.get(tree[0], "a text")
        if tree[0] == "dot" and tree[2] in ("size", "length", "count", "lastIndex"):
            return "a number"
        if tree[0] == "name" and tree[1] in self.visible and self.case.path.endswith((*SCRIPT, ".py")) and any(one.kind == "function" for one in self.shipped.named(self.case.path, tree[1])):
            return "a function"
        return self.result(tree)

    def result(self, tree, waited=False):
        """Return what a call gives back that can never be missing, or ""."""
        if not tree or tree[0] != "call":
            return ""
        name, functions = called(tree), self.functions(tree)
        if tree[1][0] == "name" and name[:1].isupper() and name in self.visible:
            made = self.shipped.types(self.case.path, name)
            return f"a new {name}" if made and not any(re.search(r'\binit\s*\?|\boperator\s+fun\s+invoke\b', one.masked) for one in made) and not self.case.path.endswith(".go") else ""
        if not functions:
            return "a yes or no" if name in YES_OR_NO and tree[1][0] == "dot" else ""
        said = {one.returns for one in functions}
        promised = [re.fullmatch(r'Promise(?:<(.*)>)?', one, re.DOTALL) for one in said]
        if all(promised):
            if not waited:
                return "a promise"
            said = {one[1] or "any" for one in promised}
        elif any(promised):
            return ""
        if not all(said) or said & NO_RESULT or any(MAY_BE_MISSING.search(one) for one in said) or self.case.path.endswith((".go", ".rs")):
            return ""
        if self.case.path.endswith(".java") and not said <= PRIMITIVE:
            return ""
        if said <= {"Boolean", "boolean", "bool", "Bool"}:
            return "a yes or no"
        return "a value"

    # Lists

    def filled(self, tree):
        """Return whether a list has something in it: True or False when it is written down, "asked" when the code made it, and None when nobody can say."""
        try:
            return bool(evaluate(tree, self.constants(tree)))
        except (Unknown, TypeError, RecursionError):
            pass
        return "asked" if tree and self.from_code(tree) else None

    def constants(self, tree, depth=0):
        """Return {name: value} for the names in a tree whose value is written down."""
        found = {}
        for one in parts(tree):
            if one[0] == "name" and one[1] not in found and depth < 5 and (value := self.scene.value(one[1])) is not None:
                try:
                    found[one[1]] = evaluate(value, self.constants(value, depth + 1))
                except (Unknown, TypeError, RecursionError):
                    continue
        return found

    def nothing_in(self, tree):
        """Return why a check of every element says nothing, as (reason, whether that is sure), or None."""
        filled = self.filled(tree)
        if filled is not False and any(one[0] == "call" and called(one) in ("zip", "zipped") for one in parts(self.resolved(tree))):
            return self.paired(tree)
        if filled is False:
            return "goes through a list that has nothing in it", True
        if filled == "asked" and not self.counted(tree):
            return f"checks nothing when {self.shown(tree)} is empty", True
        return None

    def shown(self, tree):
        """Return a name for a list in a report."""
        while tree and tree[0] in ("call", "dot", "index", "slice"):
            if tree[0] == "call" and self.functions(tree):
                return f"what {called(tree)}() returns"
            tree = tree[1]
        return tree[1] if tree and tree[0] == "name" else "the list"

    def counted(self, tree):
        """Whether the test asks somewhere how many elements a list has, or for one of them."""
        wanted = {one for one in parts(tree) if one[0] in ("name", "call", "dot")}
        roots = {one for one in wanted if one[0] == "name" and self.from_code(one) or one[0] == "call" and self.functions(one)}
        for node in self.everything():
            if node[0] == "dot" and node[2] in SIZES and node[1] in roots or node[0] == "call" and called(node) == "len" and node[2] and node[2][0] in roots or node[0] == "index" and node[1] in roots:
                return True
        return False

    def everything(self):
        """Yield every tree in the questions and the values of the test."""
        for check in self.scene.checks:
            for tree in (check.question, check.tree):
                if tree:
                    yield from parts(tree)
        for found in self.scene.assigned.values():
            for *_, tree in found:
                if tree:
                    yield from parts(tree)

    def paired(self, tree):
        """Return why comparing two lists side by side misses the elements that one has more, or None."""
        tree = self.resolved(tree)
        for one in parts(tree):
            if one[0] != "call" or called(one) not in ("zip", "zipped"):
                continue
            if any(given[0] == "named" and given[1] == "strict" for given in one[2]):
                return None
            sides = [given for given in one[2] if given[0] not in ("lambda", "named")]
            sides = [one[1][1], *sides] if one[1][0] == "dot" and len(sides) == 1 else sides
            asked = [side for side in sides[:2] if self.from_code(side)]
            if len(sides) >= 2 and asked and not any(self.counted(side) or self.compared_whole(side) for side in asked):
                return "compares two lists only up to the end of the shorter one", True
        return None

    def compared_whole(self, tree):
        """Whether another check compares a list as a whole."""
        return any(check.question and check.question[0] == "both" and check.question[1] == "==" and tree in check.question[2:] for check in self.scene.checks)

    # What a check asks

    def pointless(self, question):
        """Return (why a question has the same answer whatever the code does, whether that is sure), or None."""
        if not question:
            return None
        if question[0] == "both":
            _, sign, left, right = question
            if sign in ("and", "or"):
                if sign == "or" and any(one and one[:2] == ("both", "==") and NOTHING in one[2:] and any(re.search("err|fail", said, re.IGNORECASE) and said in about(other) for said in about(one)) for one, other in ((left, right), (right, left))):
                    return "passes as well when no error comes", True
                found = [self.pointless(left), self.pointless(right)]
                return next(filter(None, found)) if all(found) or sign == "or" and any(one and one[1] for one in found) else None
            if sign == "!=" and NOTHING in (left, right):
                return self.always_there(right if left == NOTHING else left)
            if sign in ("==", "!=") and (reason := self.shape(question)):
                return reason, True
            if sign in ("<=", "<") and (reason := self.zero_is_fine(left, sign, right)):
                return reason
            if sign in (">=", ">") and (reason := self.zero_is_fine(right, {">=": "<=", ">": "<"}[sign], left)):
                return reason
            if sign == "==":
                return self.cut_to_size(left, right) or self.cut_to_size(right, left)
            return None
        if question[0] == "list" and len(question[1]) > 1 and self.case.path.endswith(".py"):
            return "asserts a pair, and a pair is always true", True
        turned = question[0] == "one" and question[1] == "not"
        asked = question[2] if turned else question
        if asked and asked[0] == "call":
            name, given = called(asked), asked[2]
            if name in (SOME if turned else EVERY | NO_ONE) and given and given[-1][0] == "lambda" and asked[1][0] == "dot":
                wanted = given[-1][2] if name in EVERY else negated(given[-1][2])
                return None if absence(wanted) else self.nothing_in(asked[1][1])
            if not turned and name in ("hasattr", "callable", "issubclass") and self.about_code(asked):
                return "only looks at how the code is declared and never runs it", True
            if not turned and name == "isinstance" and len(given) == 2:
                return self.only_type(given[0], given[1])
            if not turned and name in NO_CHECK_OF_A_MOCK and self.case.path.endswith(".py") and not self.functions(asked):
                return f"asks a mock for {name}, which it answers with yes whatever happened", True
        if not turned and (kind := self.kind(question)) in ("a promise", "a function"):
            return f"only checks that {kind} is there", True
        return None

    def about_code(self, tree):
        return any(one[0] == "name" and one[1] in self.visible for one in parts(tree))

    def always_there(self, tree):
        kind = self.kind(tree)
        if not kind:
            return (self.shape(tree), True) if self.shape(tree) else None
        if kind == "a function":
            return "only looks at how the code is declared and never runs it", True
        return f"only checks that {kind} is there, which is never missing", True

    def only_type(self, tree, wanted):
        kind = self.kind(tree)
        named = wanted[1] if wanted[0] == "name" else ""
        functions = self.functions(self.resolved(tree))
        if kind and functions and all(named.lower() == re.split(r'[\[<]', one.returns)[0].lower() for one in functions) or kind == f"a new {named}":
            return f"only checks that the result is {kind}, which it always is", True
        return None

    def shape(self, question):
        """Return why a question is only about the declaration of something, or ""."""
        if question[0] == "both" and question[1] == "==":
            for one, other in ((question[2], question[3]), (question[3], question[2])):
                if one[0] == "one" and one[1] == "typeof" and other == ("text", "function") and self.about_code(one):
                    return "only looks at how the code is declared and never runs it"
        if RUNS_WHAT_IT_FOUND.search(self.scene.masked):
            return ""
        waiting, seen = [question], set()
        while waiting:
            for one in parts(waiting.pop()):
                if one[0] == "dot" and one[2] in SHAPE:
                    return "only looks at how the code is declared and never runs it"
                if one[0] == "name" and one[1] not in seen and (value := self.scene.value(one[1])) is not None:
                    seen.add(one[1])
                    waiting.append(value)
        return ""

    def zero_is_fine(self, count, sign, most):
        """Return why an upper bound for a number of calls is met without any call, or None."""
        try:
            limit = evaluate(most)
        except (Unknown, TypeError):
            return None
        if not isinstance(limit, (int, float)) or limit < (1 if sign == "<=" else 2) or not self.counts_calls(count):
            return None
        return "is content when nothing is called at all", not UPPER_BOUND.search(self.case.name)

    def counts_calls(self, tree):
        """Whether a value counts how often something was called: a mock counts it, or a callback in the test does."""
        bare = tree
        if tree[0] == "dot" and tree[2] in ("call_count", "calls", "callCount") or tree[0] == "dot" and tree[2] in ("length", "size", "count") and tree[1][0] == "dot" and tree[1][2] in ("calls", "call_args_list", "mock_calls"):
            return True
        if tree[0] == "dot" and tree[2] in ("size", "length", "count", "value"):
            bare = tree[1]
        elif tree[0] == "call" and called(tree) in ("len", "get", "load", "size", "count"):
            bare = tree[2][0] if called(tree) == "len" and tree[2] else tree[1][1] if tree[1][0] == "dot" else tree
        if bare[0] != "name" or bare[1] not in self.scene.assigned:
            return False
        name = re.escape(bare[1])
        for match in re.finditer(rf'(?<![\w.]){name}\s*(?:\+\+|\+=|\.\s*(?:incrementAndGet|getAndIncrement|add|append|push|fetch_add)\s*\(|=\s*{name}\b)|\+\+\s*{name}\b', self.scene.masked):
            if any(frame.kind in ("call", "function", "kept") and not RUNS_NOW.match(frame.name) for frame in self.scene.frames(match.start())):
                return True
        return False

    def cut_to_size(self, one, other):
        """Return why comparing with a list that was cut to the size of the result misses what is not there, or None."""
        one = self.resolved(one) if one[0] == "name" else one
        limits = [one[3]] if one[0] == "slice" else list(one[2]) if one[0] == "call" and called(one) in ("take", "slice", "subList", "prefix", "limit", "substring") else []
        for limit in filter(None, limits):
            size = limit[1] if limit[0] == "dot" and limit[2] in SIZES else limit[2][0] if limit[0] == "call" and called(limit) == "len" and limit[2] else limit[1][1] if limit[0] == "call" and called(limit) in SIZES and limit[1][0] == "dot" else None
            if size is not None and size == other and self.from_code(size):
                return "cuts the expected list to the size of the result", True
        return None

    # What stands around a check

    def unheard(self, check):
        """Return (why a check need not run, whether that is sure), or None."""
        filled = {}
        for frame in self.scene.frames(check.at):
            found = self.skipped(check, frame, filled)
            if found:
                return found
        return None

    def skipped(self, check, frame, conditions):
        scene = self.scene
        if frame.kind == "catch":
            return self.only_after_an_error(frame)
        if frame.kind == "if" and frame.name in ("if", "guard"):
            conditions[frame.first] = scene.read(*frame.span)
        if frame.kind == "loop" and frame.name == "for":
            return self.no_round(frame, conditions)
        if frame.kind == "call":
            return self.never_called(check, frame)
        if frame.kind in ("kept", "function") and frame.name:
            return self.kept(frame)
        return None

    def no_round(self, frame, conditions):
        scene = self.scene
        head = scene.masked[slice(*frame.span)]
        if ";" in head:
            if re.search(r'\bmin(?:Of)?\s*\([^;]*(?:size|length|count|len)\b[^;]*(?:size|length|count|len)\b', head) or re.search(r'<\s*(?:len\s*\(|\w[\w.]*\.(?:size|length|count))[^;&]*&&[^;&]*<\s*(?:len\s*\(|\w[\w.]*\.(?:size|length|count))', head):
                return "compares two lists only up to the end of the shorter one", True
            return None
        tree = scene.read(*frame.span)
        if not tree:
            return None
        if tree[0] == "range" and any(one[0] == "call" and called(one) in ("minOf", "min") and sum(self.is_size(given) for given in one[2]) > 1 for one in parts(tree[2])):
            return "compares two lists only up to the end of the shorter one", True
        if tree[0] == "call" and tree[2] and (called(tree) == "enumerate" or called(tree) == "range" and len(tree[2]) == 1):
            tree = tree[2][0]
            if tree[0] == "call" and called(tree) == "len" and tree[2]:
                tree = tree[2][0]
        left = self.nothing_in(tree)
        return left or self.sorted_out(frame, tree, conditions)

    def is_size(self, tree):
        return tree[0] == "dot" and tree[2] in SIZES or tree[0] == "call" and called(tree) in SIZES

    def sorted_out(self, frame, tree, conditions):
        """Return why no element of a written list gets to a check in a loop, or None."""
        scene = self.scene
        try:
            values = evaluate(tree, self.constants(tree))
        except (Unknown, TypeError, RecursionError):
            return None
        head = scene.masked[scene.statement(frame.first):frame.first]
        named = re.search(r'\bfor\b\s*\(?\s*(?:\(?(?:const|let|va[lr]|var|final)\s+|\w+(?:<[^()]*>)?\s+(?=\w+\s*:))?(?:_\s*,\s*)?(\w+)\s*(?::[^=;]*?)?(?:\bin\b|\bof\b|:=\s*range\b|:)', head)
        if not named or not isinstance(values, list):
            return None
        left = [scene.read(*scene.of_condition(match.end(), scene.masked.find("{", match.end()))) for match in re.finditer(r'\bif\b(?=[^{}]*\{\s*continue\b)', scene.masked[:frame.last]) if match.start() > frame.first]
        asked = [negated(one) for one in left] + list(conditions.values())
        if not asked or None in asked:
            return None
        try:
            if not any(all(evaluate(one, {**self.constants(one), named[1]: value}) for one in asked) for value in values):
                return "sorts out every row of its table before the check", True
        except (Unknown, TypeError, RecursionError):
            pass
        return None

    def only_after_an_error(self, frame):
        """Return why nothing fails when the error does not come that a check waits for, or None."""
        scene = self.scene
        if TELLS.search(scene.masked):
            return None
        first = scene.masked.rfind("{", 0, frame.first)
        opening = self.tried(frame)
        if opening is None:
            return None
        end = self.behind(frame.last)
        body = scene.masked[opening:frame.span[0]]
        checks = [one for one in scene.checks if opening < one.at < first and not any(other.kind == "catch" and other.first > opening for other in scene.frames(one.at))]
        if FAILS.search(scene.masked[opening:self.closing(opening)]) or [one for one in checks if one.at < self.closing(opening)]:
            return None
        # What the block changed and somebody checks afterwards
        written = set(re.findall(r'(?<![\w.])(\w+)\s*(?:=(?!=)|\+\+|\+=|\.\s*(?:add|append|push|set|incrementAndGet|countDown)\s*\()', scene.masked[opening:frame.last])) | set(re.findall(r'(?<![\w.])(\w+)\s*\.\s*(?:add|append|push|countDown)\w*\s*\(', body))
        behind = scene.masked[end:]
        if FAILS.search(behind) and re.search(r'\breturn\b', scene.masked[frame.first:frame.last]) or any(re.search(rf'(?<![\w.]){re.escape(name)}\b', behind) for name in written):
            return None
        return "passes as well when no error comes: it only checks something in the catch block", True

    def closing(self, opening):
        return closing(self.scene.masked, opening)

    def tried(self, frame):
        """Return where the try block opens that a catch belongs to."""
        masked, at = self.scene.masked, frame.first
        for _ in range(12):
            before = re.compile(r'\}\s*(?:catch\b[^{}]*)?$')
            head = before.search(masked, max(0, at - 400), at)
            if not head:
                return None
            depth = 0
            for place in range(head.start(), -1, -1):
                depth += {"}": 1, "{": -1}.get(masked[place], 0)
                if depth == 0:
                    break
            if re.search(r'\b(?:try|do)\s*$', masked[max(0, place - 40):place]):
                return place
            at = place
        return None

    def behind(self, last):
        """Return where the last catch or finally block ends that follows on another."""
        masked = self.scene.masked
        while match := re.compile(r'\s*(?:catch\b[^{}]*|finally\s*)(?=\{)').match(masked, last):
            last = self.closing(match.end())
        return last

    def never_called(self, check, frame):
        """Return why the code that a check stands in need not run, or None."""
        scene, name = self.scene, frame.name
        if self.case.path.endswith(SCRIPT) and name in ("then", "catch", "finally"):
            return self.behind_a_promise(check, frame, name)
        if re.fullmatch(r'launch|async', name) and re.search(r'\bLAZY\b', scene.masked[frame.span[0]:frame.first]):
            kept = re.search(r'\b(\w+)\s*(?::[^=\n]*)?=(?!=)', scene.masked[frame.span[0]:frame.first].split("(")[0])
            return None if kept and re.search(rf'\b{kept[1]}\b', scene.masked[frame.last:]) or re.match(r'\s*\.\s*(?:start|join|await)', scene.masked[frame.last:]) else ("checks something in a coroutine that nobody starts", True)
        if GOES_THROUGH.match(name) and not self.shipped.functions(self.case.path, name):
            subject = self.subject(frame)
            return self.nothing_in(subject) if subject else None
        if WHEN_PRESENT.match(name):
            return f"only checks something in {name}, and nothing fails when there is no value", True
        if AFTER_AN_ERROR.match(name):
            return "passes as well when no error comes: it only checks something for the error", True
        if self.waits():
            return None
        if LATER.match(name) or name == "async" and self.case.path.endswith(".swift"):
            return "only checks something in code that runs on its own, and nothing waits for it", True
        if self.mine(name) or name in self.shared or RUNS_NOW.match(name) and not self.shipped.functions(self.case.path, name):
            return None
        return self.kept_by_the_code(name)

    def waits(self):
        """Whether something in the test waits for code that runs on its own, or fails when it never ran."""
        said = FAILS.sub(" ", self.scene.masked)
        return NOTICED.search(said) is not None or TELLS.search(said) is not None or "<-" in said

    def subject(self, frame):
        """Return the tree of the list whose elements a call goes through."""
        scene = self.scene
        before = scene.masked[frame.span[0]:frame.first]
        match = re.search(rf'\??\.\s*(?:{re.escape(frame.name)})\s*(?:<[^<>()]*>)?\s*\(?[^(]*$', before)
        return scene.read(frame.span[0] + len(before) - len(before.lstrip()), frame.span[0] + match.start()) if match else None

    def behind_a_promise(self, check, frame, name):
        """Return why nobody hears of a check in the callback of a promise, or None."""
        scene = self.scene
        start = frame.span[0]
        before = scene.masked[start:frame.first]
        waited = re.match(r'\s*(?:(?:const|let|var)\s+[^=]+=\s*)?(?:await|return|yield)\b', before) or not scene.masked.strip().startswith("{") and not scene.masked[:start].strip()
        kept = re.match(r'\s*(?:const|let|var)\s+(\w+)\s*=', before)
        if TELLS.search(scene.masked) or kept and re.search(rf'\b(?:await|return)\b[^;\n]*\b{kept[1]}\b', scene.masked[frame.last:]) or re.search(r'\bdone\b|\bresolve\b', scene.masked):
            return None
        if not waited:
            return "checks something behind a promise that nobody waits for", True
        given = jvm.split(scene.masked, frame.first)
        second = name == "then" and len(given) > 1 and check.at > frame.first + 1 + len(given[0])
        # What fails when the promise is kept
        kept_ = [given[0]] if second else [scene.masked[match.end():self.closing(match.end() - 1)] for match in re.compile(r'\.\s*then\s*\(').finditer(scene.masked, start, frame.first)]
        if (name == "catch" or second) and not any(FAILS.search(one) for one in kept_):
            others = [one for one in scene.checks if start <= one.at < frame.first]
            return None if others else ("passes as well when no error comes: it only checks something for the error", True)
        return None

    def kept(self, frame):
        """Return why a function that a test declares never runs, or None."""
        scene, name = self.scene, re.escape(frame.name)
        rest = scene.masked[:frame.span[0] if frame.kind == "kept" else scene.statement(frame.first)] + " " + scene.masked[frame.last:]
        if not re.search(rf'(?<![\w.]){name}\b', rest):
            return f"keeps its checks in {frame.name}, which nobody calls", True
        if re.search(rf'(?<![\w.]){name}\s*(?:\(|\.\s*(?:invoke|run|call|accept|get)\s*\()', rest) or self.waits():
            # A coroutine of Python that nobody waits for does nothing
            called_ = re.search(rf'(?:^|[;{{}}\n])\s*{name}\s*\(\s*\)\s*;', rest)
            if self.case.path.endswith(".py") and called_ and re.search(rf'\basync function {name}\b', scene.masked):
                return f"keeps its checks in {frame.name}, which nobody waits for", True
            return None
        # Whoever gets it may call it
        for match in re.finditer(rf'(?<![\w.]){name}\b', scene.masked):
            around = [one for one in scene.frames(match.start()) if one.kind == "call"]
            if around and match.start() > frame.last and not RUNS_NOW.match(around[0].name) and not self.mine(around[0].name) and around[0].name not in self.shared:
                return self.kept_by_the_code(around[0].name)
        return None

    def kept_by_the_code(self, name):
        """Return why a callback that the code gets need not run, or None: the code only keeps it, or hands it on to something that calls it later."""
        functions = [one for one in self.shipped.functions(self.case.path, name) if any(re.search(r'->|=>|\bfunc\b|\bFn\w*|Consumer|Runnable|Callback|Listener|Function|Callable|Supplier|Action|^$', type_) for _, type_, _ in one.takes)]
        if not functions:
            if LISTENS.match(name) and not RUNS_NOW.match(name):
                return f"only checks something in a callback of {name}, and nothing fails when that never runs", True
            return None
        found = [self.passes_on(one) for one in functions]
        if all(one == "later" for one in found):
            return f"only checks something in what {name}() may call later, and nothing fails when it never does", True
        if all(one in ("later", "in a loop") for one in found):
            return f"only checks something in what {name}() calls for every element, and nothing fails when there is none", True
        return None

    def passes_on(self, function):
        """Return "now", "in a loop" or "later" for what a shipped function does with the code that it gets, and "" when nobody can say."""
        scene = Scene(function.path, "")
        scene.text, scene.masked, answers = function.text, function.masked, set()
        for name, type_, _ in function.takes:
            if type_ and not re.search(r'->|=>|\bfunc\b|\bFn\w*|Consumer|Runnable|Callback|Listener|Function|Callable|Supplier|Action', type_):
                continue
            for match in re.finditer(rf'(?<![\w.]){re.escape(name)}\b(?!\s*:(?!:))', function.masked):
                run = re.compile(r'\s*(?:\?\.|\.)?\s*(?:invoke|accept|run|call|apply|get)?\s*\(').match(function.masked, match.end())
                frames = [one for one in scene.frames(match.start()) if one.kind in ("call", "function", "kept", "loop")]
                frames = frames if run else [one for one in frames if one.kind != "loop"]
                before = function.masked[scene.statement(match.start()):match.start()]
                if run and (any(one.kind == "if" for one in scene.frames(match.start())) or re.search(r'\bif\b|&&|\?(?![.:])', before)):
                    answers.add("later")
                    continue
                around = [one.name for one in frames if one.kind == "call" and not GOES_THROUGH.match(one.name) and not RUNS_NOW.match(one.name)]
                if any(LISTENS.match(one) or KEEPS.match(one) or LATER.match(one) for one in around) or not run and re.search(r'(?:\+=|(?<![=!<>])=(?!=)|\badd\s*\()\s*$', function.masked[:match.start()]):
                    answers.add("later")
                elif around:
                    answers.add("")
                elif run:
                    answers.add("in a loop" if any(one.kind == "loop" or GOES_THROUGH.match(one.name) for one in frames) or re.search(r'\bfor\b', before) else "now")
        return "now" if "now" in answers else "" if "" in answers or not answers else "in a loop" if "in a loop" in answers else "later"

    # A test as a whole

    def problem(self):
        checks = self.scene.checks
        if not checks:
            reason = fails_before(self)
            return Problem("test-empty", f"{self.case.name} {reason}", sometimes=True) if reason else None
        sure = self.sure_mistake(checks)
        if sure:
            return Problem("test-empty", f"{self.case.name} {sure}", sometimes=True)
        if name := self.echoes.hidden(checks):
            return Problem("test-detached", f"{self.case.name} calls {name}() of the test file instead of the shipped function with this name")
        if reason := too_early(self) or fails_before(self) or thrown_away(self):
            return Problem("test-empty", f"{self.case.name} {reason}", sometimes=True)
        for check in checks:
            if name := self.echoes.copied(check):
                return Problem("test-detached", f"{self.case.name} works out the expected value with the numbers of {name}(), so a mistake there is on both sides")
        helping = self.helping()
        reasons = []
        for check in checks:
            reason = self.unheard(check) or (None if check.fails else self.pointless(check.question) or self.of_a_mock(check) or self.echo(check))
            if reason is None:
                return None
            reasons.append(reason)
        for offset in helping:
            if not any(one.at <= offset < one.end for one in checks):
                reason = self.unheard(type(checks[0])(offset, offset + 1, None, None))
                if reason is None:
                    return None
                reasons.append(reason)
        if self.elsewhere():
            return None
        text = next((text for text, certain in reasons if certain), reasons[0][0])
        return Problem("test-empty", f"{self.case.name} {text}", all(certain for _, certain in reasons), sometimes=True)

    def of_a_mock(self, check):
        """Return why a question to a mock is met without any call, or None."""
        said = self.scene.masked[check.at:check.end]
        most = re.match(r'(?:co)?[vV]erify\s*\([^()]*\batMost\s*=\s*([1-9]\d*)', said) or re.match(r'[vV]erify\s*\(.*\batMost(?:Once\s*\(|\s*\(\s*[1-9])', said)
        return ("is content when nothing is called at all", not UPPER_BOUND.search(self.case.name)) if most and "atLeast" not in said else None

    def echo(self, check):
        reason = self.echoes.same(check) or self.echoes.written_first(check)
        return (reason, True) if reason else None

    def helping(self):
        """Return where the test calls a helper of its file that checks something, or waits for something."""
        masked = self.scene.masked
        names = self.judge.checkers(self.case.path, self.cases)
        found = [match.start() for match in re.finditer(r'(?<![\w.])(\w+)\s*(?=[({])', masked) if match[1] in names]
        if self.case.path.endswith(JVM):
            found += [match.start() for match in jvm.WAIT.finditer(masked)]
        return found

    def elsewhere(self):
        """Whether a helper of another file checks something for the test."""
        return any(checks_of(self.case.path, one.masked) for one in self.judge.helpers(self.case, self.cases) if one.masked)

    def sure_mistake(self, checks):
        """Return what makes a check of a test void whatever else it checks, or ""."""
        scene = self.scene
        for check in checks:
            if check.tree and self.case.path.endswith(SCRIPT) and any(one[0] == "dot" and one[2] in ("resolves", "rejects") for one in parts(check.tree)):
                before = scene.masked[:check.at]
                arrow = not scene.masked.strip().startswith("{") and not before.strip()
                if not arrow and not re.search(r'(?:\b(?:await|return|yield|void)|=>|[=\[,(])\s*$', before):
                    return "does not wait for its check of a promise, so nobody hears of a failure"
            for frame in scene.frames(check.at):
                if frame.kind == "catch" and not check.fails and not no_error(check.question) and (reason := self.only_after_an_error(frame)):
                    behind = [one for one in checks if one.at > self.behind(frame.last) and not one.fails]
                    if not behind:
                        return reason[0]
            if self.case.path.endswith(".py") and check.question and check.question[0] == "list" and len(check.question[1]) > 1:
                return "asserts a pair, and a pair is always true"
        if self.case.path.endswith(".py") and (match := re.search(r'(?:^|[;{}\n])\s*[\w.]+\.(assert_(?:called|not_called|any_call|has_calls|awaited)\w*)\s*;', scene.masked)):
            return f"names {match[1]} without calling it"
        return ""


def no_error(question):
    """Whether a check in a catch block says that there should be no error."""
    return bool(question) and question[0] == "both" and question[1] == "==" and NOTHING in question[2:]


def absence(wanted):
    """Whether a condition for every element only says that something is not there."""
    return wanted is None or wanted[0] == "both" and wanted[1] in ("!=", "not in") or wanted[0] == "one" and wanted[1] == "not" or wanted[0] == "both" and wanted[1] in ("and", "or") and absence(wanted[2]) and absence(wanted[3])


def shipped_by(judge):
    """Return the lookup of declarations that belongs to the code of a commit."""
    if getattr(judge, "shipped", None) is None:
        judge.shipped = Shipped(judge)
    return judge.shipped


def hollow(judge, case, cases):
    """Return the problem of a test whose checks pass whatever the code does, or None."""
    return Asked(judge, case, cases).problem()
