"""Read the tests of Python sources, for unittest and pytest. The text is parsed, never executed."""

import ast
from collections import Counter, defaultdict
import re

from .case import Case, reached, through_helpers


SWITCHED_OFF = re.compile(r'\b(skip\w*|SkipTest|expectedFailure|xfail)\b')
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
FAILURE = ("AssertionError", "failureException")
EXACT_NAME = re.compile(r'assert(?!Not|Almost|Greater|Less)\w*Equals?$|assertIs(?:None)?$|assertRaises(?:Regex)?$')
LOOSE_NAME = re.compile(r'assert(?:IsNotNone|NotEquals?|IsNot|Greater(?:Equal)?|Less(?:Equal)?)$')
# pytest functions that fail the test when the expected exception or warning does not come
RAISES = ("raises", "warns", "deprecated_call")
NAME = re.compile(r'^\s*(?:async\s+)?(?:def|class)\s+(\w{4,})', re.MULTILINE)


def declared_names(text):
    return set(NAME.findall(text))


def uses_pytest(path, tree):
    """Whether pytest collects this file: it imports pytest, or it has no unittest class. unittest.mock is used with both."""
    if path.rsplit("/", 1)[-1] == "conftest.py":
        return True
    nodes = list(ast.walk(tree))
    imported = {name.split(".")[0] for node in nodes if isinstance(node, (ast.Import, ast.ImportFrom))
                for name in ([alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""])}
    return "pytest" in imported or not any(name_of(base).endswith("TestCase") for node in nodes if isinstance(node, ast.ClassDef) for base in node.bases)


def mark_in(expression):
    """Return the marker that keeps a test from running, or "". Only names count: "skip" may well be a value that is tested."""
    waiting = [expression]
    while waiting:
        node = waiting.pop()
        match = SWITCHED_OFF.fullmatch(name_of(node))
        if match:
            return match[1]
        waiting += node.elts if isinstance(node, (ast.List, ast.Tuple, ast.Set)) else \
            [node.func] if isinstance(node, ast.Call) else [node.value] if isinstance(node, ast.Attribute) else []
    return ""


def decorated_off(node):
    return next(filter(None, map(mark_in, node.decorator_list)), "")


def name_of(node):
    return getattr(node, "attr", getattr(node, "id", ""))


def of_pytest(node, *names):
    """Whether this is a call like pytest.skip(...) or skip(...) with one of these names."""
    return isinstance(node, ast.Call) and name_of(node.func) in names and name_of(getattr(node.func, "value", None)) in ("", "pytest")


def skips_itself(node):
    """Whether this code skips the test that runs it; naming SkipTest or expecting it with assertRaises does not."""
    if isinstance(node, (ast.With, ast.AsyncWith)) and any(
            isinstance(item.context_expr, ast.Call) and name_of(item.context_expr.func).startswith("assertRaises")
            and any(name_of(part) == "SkipTest" for argument in item.context_expr.args for part in ast.walk(argument))
            for item in node.items):
        return False
    raised = node.exc.func if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) else getattr(node, "exc", None)
    return name_of(raised) == "SkipTest" or isinstance(node, ast.Call) and name_of(node.func) == "skipTest" \
        or of_pytest(node, "skip", "xfail", "importorskip") \
        or any(skips_itself(child) for child in ast.iter_child_nodes(node))


def always_skips(statements):
    """Whether these statements skip the test before any condition is asked; importorskip only skips when something is not installed."""
    return any(always_skips(node.body) if isinstance(node, (ast.With, ast.AsyncWith)) else
               isinstance(node, (ast.Expr, ast.Raise)) and skips_itself(node) and not of_pytest(getattr(node, "value", None), "importorskip") for node in statements)


class PythonNames:
    """Functions and classes of a Python file, keyed by where they stand: (class, method) or (function, inner function)."""

    def __init__(self, tree):
        self.functions, self.classes = {}, {}
        self.collected = None
        waiting = [((), tree)]
        while waiting:
            place, node = waiting.pop()
            for child in ast.iter_child_nodes(node):
                named = isinstance(child, (ast.ClassDef, *FUNCTION))
                key = (*place, child.name) if named else place
                if named:
                    (self.classes if isinstance(child, ast.ClassDef) else self.functions)[key] = child
                waiting.append((key, child))

    def method(self, owner, name, seen=()):
        """Find a method in a class or in the classes of this file that it extends."""
        if (*owner, name) in self.functions:
            return *owner, name
        for base in self.classes[owner].bases:
            for other in self.classes:
                if other[-1] == name_of(base) and other != owner and other not in seen:
                    found = self.method(other, name, (*seen, owner))
                    if found:
                        return found
        return None

    def loaded(self, owner):
        """Whether unittest runs the tests of a class: it stands at the top of the file and is a test case, or such a class extends it.

        A base class from elsewhere may well be a test case.
        """
        if self.collected is None:
            named = defaultdict(list)
            for key in self.classes:
                named[key[-1]].append(key)

            def family(key):
                """Return (a class and those of this file that it extends, whether one of them extends something from elsewhere)."""
                keys, outside, waiting = {key}, False, [key]
                while waiting:
                    for base in self.classes[waiting.pop()].bases:
                        outside |= name_of(base) not in named and name_of(base) != "object"
                        new = [other for other in named.get(name_of(base), ()) if other not in keys]
                        keys.update(new)
                        waiting += new
                return keys, outside

            self.collected = set().union(*(keys for keys, outside in (family(key) for key in self.classes if len(key) == 1) if outside))
        return owner in self.collected

    def only_declared(self, place):
        """Return the ids of the inner code that a function declares but does not run where it stands.

        An inner function counts where it is called or passed on. A lambda or class counts in place as soon as something uses it.
        """
        used = {node.id for node in ast.walk(self.functions[place]) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
        found, waiting = set(), [self.functions[place]]
        while waiting:
            node = waiting.pop()
            for child in ast.iter_child_nodes(node):
                if isinstance(child, FUNCTION):
                    # Methods follow their class; a decorator mostly registers the function for somebody else to call
                    declared = not isinstance(node, ast.ClassDef) and not child.decorator_list
                elif isinstance(child, ast.ClassDef):
                    declared = child.name not in used and not child.decorator_list
                else:
                    declared = isinstance(child, ast.Assign) and isinstance(child.value, ast.Lambda) and all(
                        isinstance(target, ast.Name) and target.id not in used for target in child.targets)
                if declared:
                    found.add(id(child))
                else:
                    waiting.append(child)
        return found

    def called(self, place, func):
        """Return the key of the function that an expression inside the function at place names, or None if it is not in this file."""
        name, outer = name_of(func), [place[:length] for length in range(len(place), -1, -1)]
        owner = next((key for key in outer if key in self.classes), None)
        if isinstance(func, ast.Name):
            return next(((*key, name) for key in outer if key not in self.classes and (*key, name) in self.functions), None)
        value = getattr(func, "value", None)
        if owner and (name_of(value) in ("self", "cls") or isinstance(value, ast.Call) and name_of(value.func) == "super"):
            return self.method(owner, name)
        # Methods of other objects can only be found by name; with several candidates nobody knows which one
        found = [key for key in self.functions if key[-1] == name and key[:-1] in self.classes]
        return found[0] if len(found) == 1 else None

    def parts(self, place, declared):
        """Return (checks written in a function, {id of a call: function of this file that it runs}) without what it only declares."""
        checks, calls, nodes = [], {}, [self.functions[place]]
        for node in nodes:
            nodes += [child for child in ast.iter_child_nodes(node) if id(child) not in declared]
            key = self.called(place, node.func) if isinstance(node, ast.Call) else None
            if key:
                calls[id(node)] = key
            elif fails(node) or isinstance(node, ast.Assert) or of_pytest(node, *RAISES) or isinstance(node, ast.Call) and name_of(node.func) not in FAILURE and (
                    # A function from elsewhere can only be judged by its name; handing the test over mostly asks it to check
                    "assert" in name_of(node.func).lower() or any(name_of(argument) == "self" for argument in node.args)):
                checks.append(node)
        for node in nodes:
            # A function that is passed on is called by whoever receives it
            key = self.called(place, node) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) else None
            if key and key not in calls.values():
                calls[id(node)] = key
        return checks, calls


def fails(node):
    """Whether this code lets the test fail in any case, unlike a check that compares something."""
    if isinstance(node, ast.Raise):
        return node.exc is not None and any(name_of(part) in FAILURE for part in ast.walk(node.exc))
    return isinstance(node, ast.Call) and name_of(node.func) == "fail"


def certain(node, worth, declared):
    """Return the ids of the checks and calls that run whenever this code runs; worth is {id of a check or call: how much it checks}.

    As in conditional(), the shorter one of two sides counts. Code that is only declared does not run.
    """
    def run(nodes):
        return [one for child in nodes if id(child) not in declared for one in certain(child, worth, declared)]

    if isinstance(node, ast.BoolOp):
        return run(node.values[:1])
    if isinstance(node, ast.Try):
        return run([*node.body, *node.orelse, *node.finalbody])
    if isinstance(node, ast.If):
        first, sides = [node.test], [run(node.body), run(node.orelse)]
    elif isinstance(node, ast.IfExp):
        first, sides = [node.test], [run([node.body]), run([node.orelse])]
    elif isinstance(node, getattr(ast, "Match", ())):
        first, sides = [node.subject], [run(case.body) for case in node.cases]
    else:
        return [id(node)] * (id(node) in worth) + run(ast.iter_child_nodes(node))
    return run(first) + min(sides, key=lambda side: sum(worth[one] for one in side))


def strictness(node):
    """Return "exact" for a check that names the expected value, "loose" for one that is content with almost any."""
    name = name_of(node.func) if isinstance(node, ast.Call) else ""
    asked = node.test if isinstance(node, ast.Assert) else node.args[0] if name in ("assertTrue", "assertFalse") and node.args else None
    if EXACT_NAME.match(name) or of_pytest(node, *RAISES):
        return "exact"
    if LOOSE_NAME.match(name) or isinstance(asked, (ast.Name, ast.Attribute, ast.Subscript)):
        return "loose"
    if isinstance(asked, ast.Compare):
        equal = all(isinstance(operator, (ast.Eq, ast.Is)) for operator in asked.ops)
        return "exact" if equal and name != "assertFalse" else "" if equal or isinstance(asked.ops[0], (ast.In, ast.NotIn)) else "loose"
    return ""


def always_true(node):
    """Whether a check cannot fail because it compares a value with itself or asks a constant."""
    if isinstance(node, ast.Assert):
        test = node.test
        if isinstance(test, ast.Compare):
            return len(test.comparators) == 1 and isinstance(test.ops[0], (ast.Eq, ast.Is)) and same(test.left, test.comparators[0])
        return isinstance(test, ast.Constant) and bool(test.value) or isinstance(test, ast.Tuple) and bool(test.elts)
    name, values = name_of(getattr(node, "func", None)), getattr(node, "args", [])
    if name in ("assertTrue", "assertFalse", "assertIsNone"):
        return bool(values) and isinstance(values[0], ast.Constant) and \
            (values[0].value is None if name == "assertIsNone" else bool(values[0].value) == (name == "assertTrue"))
    return bool(EXACT_NAME.match(name)) and len(values) > 1 and same(*values[:2])


def same(left, right):
    """Whether two expressions are written alike and call nothing: calling something twice may well be the point of a test."""
    return ast.dump(left) == ast.dump(right) and not any(isinstance(part, ast.Call) for part in ast.walk(left))


def swallowed(node, checking):
    """Whether this code catches the failure of a check in it and carries on."""
    def broad(raised):
        return raised is None or any(name_of(part) in (*FAILURE, "Exception", "BaseException") for part in ast.walk(raised))

    def inside(statements, wanted):
        return any(wanted(part) for statement in statements for part in ast.walk(statement))

    if isinstance(node, ast.Try):
        # Raising again, or checking after the catch, does not swallow the failure
        return inside(node.body, lambda part: id(part) in checking) and any(
            broad(handler.type) and not inside(handler.body, lambda part: isinstance(part, ast.Raise) or id(part) in checking) for handler in node.handlers)
    return isinstance(node, (ast.With, ast.AsyncWith)) and inside(node.body, lambda part: id(part) in checking) and any(
        isinstance(item.context_expr, ast.Call) and name_of(item.context_expr.func) == "suppress"
        and any(broad(raised) for raised in item.context_expr.args) for item in node.items)


def signs_of(function, checks, checking, is_test):
    """Count what makes the checks of a function void, like the signs of a Kotlin test; checking holds the ids of checks and of calls that check."""
    own, waiting = [], list(ast.iter_child_nodes(function))
    while waiting:
        node = waiting.pop()
        own.append(node)
        # Inner functions have their own return
        if not isinstance(node, (*FUNCTION, ast.Lambda, ast.ClassDef)):
            waiting += ast.iter_child_nodes(node)
    last = max(((node.lineno, node.col_offset) for node in own if id(node) in checking and not fails(node)), default=(0, 0))
    leaves = [node for node in own if isinstance(node, ast.Return) and (is_test or node.value is None) and (node.lineno, node.col_offset) < last]
    return Counter(caught=sum(swallowed(node, checking) for node in own), leaves=len(leaves), always_true=sum(always_true(node) for node in checks))


def counts_of(names):
    """Return ({function: its counts with those of its helpers}, {function: functions it runs}, {function: signs})."""
    declared = {place: names.only_declared(place) for place in names.functions}
    parts = {place: names.parts(place, declared[place]) for place in names.functions}
    calls = {place: list(called.values()) for place, (_, called) in parts.items()}
    total = through_helpers({place: len(checks) for place, (checks, _) in parts.items()}, calls)
    own, always, signs = {kind: {} for kind in ("sure", "loose", "exact")}, {}, {}
    for place, (checks, called) in parts.items():
        worth = {**{id(node): 1 for node in checks}, **{call: total[key] for call, key in called.items()}}
        steady = certain(names.functions[place], worth, declared[place])
        always[place] = [called[one] for one in steady if one in called]
        # As in Kotlin, fail never counts as conditional
        own["sure"][place] = sum(fails(node) or id(node) in steady for node in checks)
        kinds = Counter(strictness(node) for node in checks)
        own["loose"][place], own["exact"][place] = kinds["loose"], kinds["exact"]
        signs[place] = signs_of(names.functions[place], checks, {one for one, count in worth.items() if count}, place[-1].startswith("test"))
    counts = {kind: through_helpers(values, always if kind == "sure" else calls) for kind, values in own.items()}
    return {place: {"checks": total[place], "asserts": total[place], **{kind: values[place] for kind, values in counts.items()}} for place in parts}, \
        calls, signs


def marked_off(statements):
    """Return the marker in a pytestmark assignment that keeps tests from running, or ""."""
    for node in statements:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            marker = mark_in(node.value) if any(name_of(target) == "pytestmark" for target in targets) else ""
            if marker:
                return marker
    return ""


def rows_of(node):
    """Count the rows that pytest.mark.parametrize writes out; stacked markers multiply. None when they cannot be counted."""
    total = None
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and name_of(decorator.func) == "parametrize":
            values = decorator.args[1] if len(decorator.args) > 1 else next(
                (word.value for word in decorator.keywords if word.arg == "argvalues"), None)
            if not isinstance(values, (ast.List, ast.Tuple, ast.Set)) or any(isinstance(row, ast.Starred) for row in values.elts):
                return None
            total = (1 if total is None else total) * len(values.elts)
    return total


def python_cases(path, text):
    """Return the tests of a Python file; a file that does not parse has none."""
    try:
        tree = ast.parse(text)
        names = PythonNames(tree)
        counts, calls, signs = counts_of(names)
        # The whole file is skipped while it is imported, in setUpModule or by a module-level marker
        outside = [node for node in tree.body if not isinstance(node, (ast.ClassDef, *FUNCTION))]
        module = [statement for node in tree.body if getattr(node, "name", "") == "setUpModule" for statement in node.body]
        file_off = marked_off(tree.body) or ("SkipTest" if always_skips(outside) or always_skips(module) else "")
        # A condition that can skip the whole file
        file_skips = not file_off and any(map(skips_itself, (*outside, *module)))
        skipping = {place for place, node in names.functions.items() if skips_itself(node)}
        pytest = uses_pytest(path, tree)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    lines = text.splitlines(keepends=True)
    file = {".".join(place): count for place, count in signs.items()}
    found = []
    for place, node in sorted(names.functions.items(), key=lambda item: item[1].lineno):
        owner = names.classes.get(place[:-1])
        # unittest only runs methods of classes; a top-level test_ function is a test for pytest and a helper otherwise
        if not node.name.startswith("test") or owner is None and (not pytest or len(place) > 1):
            continue
        if any(name_of(decorator.func if isinstance(decorator, ast.Call) else decorator) == "fixture" for decorator in node.decorator_list):
            continue
        setup = [other for other in (owner.body if owner is not None else ()) if isinstance(other, FUNCTION)
                 and other.name in ("setUp", "setUpClass", "asyncSetUp", "setup_method", "setup_class") and skips_itself(other)]
        loaded = owner is None or names.loaded(place[:-1]) or pytest and all(part.startswith("Test") for part in place[:-1])
        if not loaded and not counts[place]["checks"]:
            # Stand-ins may have methods whose name starts with test too
            continue
        off = "" if loaded else "is in a class that no test runner collects"
        off = off or decorated_off(node) or ("skipTest" if always_skips(node.body) else "")
        if owner is not None:
            off = off or decorated_off(owner) or marked_off(owner.body) or ("skipTest" if any(always_skips(other.body) for other in setup) else "")
        helpers = [other for other in reached(calls[place], calls) if other != place]
        # def test_a(): assert f() == 1 stands on the line of its name
        body = "".join(lines[node.lineno:node.end_lineno]) if node.body[0].lineno > node.lineno else lines[node.lineno - 1][node.body[0].col_offset:]
        found.append(Case(name=node.name, path=path, line=node.lineno, **counts[place], checked=bool(counts[place]["checks"]), off=off or file_off,
                          assumptions=file_skips + (place in skipping) + len(setup) + sum(other in skipping for other in helpers), scope=".".join(place[:-1]),
                          rows=rows_of(node), body=body, signs=signs[place], file=file, helpers=frozenset(".".join(other) for other in helpers)))
    return found
