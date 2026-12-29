"""Read the tests of Python sources, for unittest and pytest. The text is parsed, never executed."""

import ast
from collections import Counter, defaultdict
from math import prod
import re
import textwrap

from .case import SOMETIMES, Case, reached, through_helpers


SWITCHED_OFF = re.compile(r'\b(skip\w*|SkipTest|expectedFailure|xfail)\b')
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
FAILURE = ("AssertionError", "failureException")
EXACT_NAME = re.compile(r'assert(?!Not|Almost|Greater|Less)\w*Equals?$|assertIs(?:None)?$|assertRaises(?:Regex)?$')
LOOSE_NAME = re.compile(r'assert(?:IsNotNone|NotEquals?|IsNot|Greater(?:Equal)?|Less(?:Equal)?)$')
# pytest functions that fail the test when the expected exception or warning does not come
RAISES = ("raises", "warns", "deprecated_call")
NAME = re.compile(r'^[ \t]*(?:async\s+)?(?:def|class)\s+(\w{4,})', re.MULTILINE)
# What pytest and unittest collect; conftest.py is read because its helpers belong to the tests
COLLECTED = re.compile(r'^(?:test.*|.*_tests?|conftest)\.py$')
DATA = re.compile(r'^test_?data\w*\.py$')


def declared_names(text):
    """Return the names that a source declares, without those inside functions: nothing outside can use them."""
    try:
        found, waiting = set(), [ast.parse(text)]
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set(NAME.findall(text))
    while waiting:
        for child in ast.iter_child_nodes(waiting.pop()):
            if isinstance(child, (ast.ClassDef, *FUNCTION)):
                found |= {child.name} if len(child.name) > 3 else set()
            if not isinstance(child, FUNCTION):
                waiting.append(child)
    return found


def uses_pytest(path, tree):
    """Whether this file is written for pytest: it imports pytest, or it has no unittest class. unittest.mock is used with both."""
    if path.rsplit("/", 1)[-1] == "conftest.py":
        return True
    nodes = list(ast.walk(tree))
    imported = {name.split(".")[0] for node in nodes if isinstance(node, (ast.Import, ast.ImportFrom))
                for name in ([alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""])}
    return "pytest" in imported or not any(name_of(base).endswith("TestCase") for node in nodes if isinstance(node, ast.ClassDef) for base in node.bases)


def mark_in(expression):
    """Return the marker that keeps a test from running, or "". Only names count: "skip" may well be a value that is tested."""
    waiting, found = [(expression, None)], []
    while waiting:
        node, call = waiting.pop()
        match = SWITCHED_OFF.fullmatch(name_of(node))
        if match:
            condition = next(iter((*call.args, *(word.value for word in call.keywords if word.arg == "condition"))), None) if call else None
            always = isinstance(condition, ast.Constant) and not isinstance(condition.value, str)
            # skipif(True) is a skip, and xfail(sys.platform == "win32") only holds on some machines
            if match[1].lower() == "skipif":
                found.append("skip" if always and condition.value else match[1])
            elif match[1] == "xfail" and condition is not None:
                found.append(("xfail" if condition.value else "") if always else "skipif")
            else:
                found.append(match[1])
        elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            waiting += [(one, None) for one in node.elts]
        elif isinstance(node, ast.Call):
            waiting.append((node.func, node))
        elif isinstance(node, ast.Attribute):
            waiting.append((node.value, call))
    return strongest(found)


def decorated_off(node):
    return strongest(map(mark_in, node.decorator_list))


def strongest(reasons):
    """Return one of the reasons why a test does not run, or "": one that holds everywhere rather than one that depends on the machine."""
    found = [reason for reason in reasons if reason]
    return next((reason for reason in found if not SOMETIMES.match(reason)), found[0] if found else "")


def name_of(node):
    return getattr(node, "attr", getattr(node, "id", ""))


def decorator_name(node):
    return name_of(node.func if isinstance(node, ast.Call) else node)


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


def unconditional(statements):
    """Yield the plain statements that run before any condition is asked, up to one that may already have returned."""
    for node in statements:
        if isinstance(node, (ast.With, ast.AsyncWith)):
            yield from unconditional(node.body)
        elif isinstance(node, (ast.Expr, ast.Raise, ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Return)):
            yield node
        if not isinstance(node, (ast.ClassDef, *FUNCTION)) and any(isinstance(part, ast.Return) for part in ast.walk(node)):
            return


def result_of(node):
    """Return the call whose result a statement keeps, returns or drops, or None."""
    value = getattr(node, "value", None)
    value = value.value if isinstance(value, ast.Await) else value
    return value if isinstance(value, ast.Call) else None


def always_skips(statements):
    """Whether these statements skip the test whatever happens; importorskip only skips when something is not installed."""
    return any(skips_itself(node) and not of_pytest(result_of(node), "importorskip") for node in unconditional(statements))


def always_skipping(names):
    """Return the functions that skip the test without a condition, by themselves or through their helpers."""
    found = {place for place, node in names.functions.items() if always_skips(node.body)}
    helpers = {place: {names.called(place, result_of(one).func) for one in unconditional(node.body) if result_of(one)}
               for place, node in names.functions.items()}
    while True:
        more = {place for place, called in helpers.items() if place not in found and called & found}
        if not more:
            return found
        found |= more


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
        found = run([*node.body, *node.orelse, *node.finalbody])
        if node.handlers and any(fails(one) or isinstance(one, ast.Expr) and fails(one.value) for one in [*node.body, *node.orelse]):
            # try, expect the error, and fail when none came: one of the handlers has to run
            found += min((run(handler.body) for handler in node.handlers), key=len)
        return found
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
    if LOOSE_NAME.match(name) or isinstance(asked, (ast.Name, ast.Attribute, ast.Subscript)) or \
            isinstance(asked, ast.Call) and isinstance(asked.func, ast.Name) and asked.func.id in ("len", "bool"):
        return "loose"
    if isinstance(asked, ast.Compare):
        equal = all(isinstance(operator, (ast.Eq, ast.Is)) for operator in asked.ops)
        return "exact" if equal and name != "assertFalse" else "" if equal or isinstance(asked.ops[0], (ast.In, ast.NotIn)) else "loose"
    return ""


def looked_at(checks):
    """Return (how often the result of each function only has to be true, how often it is compared with a value)."""
    truths, compared = Counter(), Counter()
    for node in checks:
        asked = node.test if isinstance(node, ast.Assert) else node.args[0] if name_of(getattr(node, "func", None)) == "assertTrue" and node.args else None
        sides = [asked.left, *asked.comparators] if isinstance(asked, ast.Compare) else node.args[:2] if isinstance(node, ast.Call) and EXACT_NAME.match(name_of(node.func)) else []
        called = {ast.unparse(side.func) for side in sides if isinstance(side, ast.Call)}
        # f() == True asks no more than f() does, and neither does len(f()) > 0
        plain = any(isinstance(side, ast.Constant) and (side.value is None or isinstance(side.value, bool)) for side in sides) or isinstance(asked, ast.Compare) and any(
            isinstance(side, ast.Constant) and side.value == 0 and isinstance(operator, (ast.Gt, ast.NotEq, ast.Lt)) for side, operator in zip(sides[1:], asked.ops))
        if isinstance(asked, ast.Call):
            truths[ast.unparse(asked.func)] += 1
        (truths if plain else compared).update(called)
    return truths, compared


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


def unheard(function, checking):
    """Return the ids of the code whose failure never reaches the test: it is caught, or it stands behind a return or skip."""
    found = set()
    for node in ast.walk(function):
        if isinstance(node, (ast.Try, ast.With, ast.AsyncWith)) and swallowed(node, checking):
            found |= {id(part) for statement in node.body for part in ast.walk(statement)}
    ended = False
    for statement in function.body:
        if ended:
            found |= {id(part) for part in ast.walk(statement)}
        ended |= isinstance(statement, ast.Return)
    return found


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
    heard, passed_on = {}, {}
    for place, (checks, called) in parts.items():
        worth = {**{id(node): 1 for node in checks}, **{call: total[key] for call, key in called.items()}}
        steady = certain(names.functions[place], worth, declared[place])
        always[place] = [called[one] for one in steady if one in called]
        # As in Kotlin, fail never counts as conditional
        own["sure"][place] = sum(fails(node) or id(node) in steady for node in checks)
        kinds = Counter(strictness(node) for node in checks)
        own["loose"][place], own["exact"][place] = kinds["loose"], kinds["exact"]
        checking = {one for one, count in worth.items() if count}
        signs[place] = signs_of(names.functions[place], checks, checking, place[-1].startswith("test"))
        silent = unheard(names.functions[place], checking)
        heard[place] = sum(id(node) not in silent for node in checks) + (total[place] > 0 and any(
            isinstance(node, ast.Raise) and id(node) not in silent and not skips_itself(node) for node in ast.walk(names.functions[place])))
        passed_on[place] = [key for call, key in called.items() if call not in silent]
    counts = {kind: through_helpers(values, always if kind == "sure" else calls) for kind, values in own.items()}
    heard = through_helpers(heard, passed_on)
    looked = {place: looked_at(checks) for place, (checks, _) in parts.items()}
    # What the helpers ask counts once, however often they are called
    asked = {place: {kind: sum((looked[other][number] for other in {place} | reached(calls[place], calls)), Counter()) for number, kind in enumerate(("truths", "compared"))} for place in parts}
    return {place: {**asked[place], "checks": total[place], "asserts": total[place], "hushed": total[place] > 0 and not heard[place],
                    **{kind: values[place] for kind, values in counts.items()}} for place in parts}, calls, signs


def marked_off(statements):
    """Return the marker in a pytestmark assignment that keeps tests from running, or ""."""
    for node in statements:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            marker = mark_in(node.value) if any(name_of(target) == "pytestmark" for target in targets) else ""
            if marker:
                return marker
    return ""


def rows_of(nodes):
    """Return (rows that pytest.mark.parametrize writes out for a test and its classes, how many of them are switched off, whether some cannot be counted).

    Stacked markers multiply. The number is None when it cannot be known; without any row nothing runs, whatever the others say.
    """
    counts, on = [], []
    for decorator in (one for node in nodes for one in node.decorator_list):
        if isinstance(decorator, ast.Call) and name_of(decorator.func) == "parametrize":
            values = decorator.args[1] if len(decorator.args) > 1 else next(
                (word.value for word in decorator.keywords if word.arg == "argvalues"), None)
            rows = values.elts if isinstance(values, (ast.List, ast.Tuple, ast.Set)) else [None]
            counts.append(None if any(row is None or isinstance(row, ast.Starred) for row in rows) else len(rows))
            # pytest.param(3, marks=pytest.mark.skip); a condition such as skipif still lets the row run elsewhere
            on.append(len(rows) - sum(any(word.arg == "marks" and mark_in(word.value) not in ("", "skipif") for word in row.keywords)
                                      for row in rows if isinstance(row, ast.Call) and name_of(row.func) == "param"))
    # A row that is switched off takes all its combinations with the other tables along
    all_of_them = 0 if 0 in counts else None if None in counts or not counts else prod(counts)
    return all_of_them, (all_of_them or 0) - prod(on) if all_of_them else sum(count - left for count, left in zip(counts, on) if count), None in counts


def given(nodes):
    """Return the arguments that pytest.mark.parametrize fills in."""
    names = [decorator.args[0] for node in nodes for decorator in node.decorator_list if isinstance(decorator, ast.Call) and name_of(decorator.func) == "parametrize" and decorator.args]
    return {part.strip() for name in names for one in (name.elts if isinstance(name, (ast.List, ast.Tuple)) else [name])
            if isinstance(one, ast.Constant) and isinstance(one.value, str) for part in one.value.split(",")}


def handed_to(text):
    """Return the arguments of the functions in a piece of a file."""
    try:
        return {name for node in ast.walk(ast.parse(textwrap.dedent(text))) if isinstance(node, FUNCTION) for name in arguments_of(node)}
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()


def named_fixtures(nodes):
    """Return the names in pytest.mark.usefixtures("db")."""
    return {argument.value for node in nodes for decorator in node.decorator_list if isinstance(decorator, ast.Call) and name_of(decorator.func) == "usefixtures"
            for argument in decorator.args if isinstance(argument, ast.Constant)}


def arguments_of(node):
    return {argument.arg for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}


def needed(place, wanted, fixtures):
    """Return the fixtures of this file that run before a test: those that it names, those that run by themselves, and what these need."""
    def visible(key):
        return key[:-1] == place[:len(key) - 1]

    found = []
    waiting = [key for key, node in fixtures.items() if visible(key) and (key[-1] in wanted or runs_by_itself(node))]
    while waiting:
        key = waiting.pop()
        if key not in found:
            found.append(key)
            waiting += [other for other in fixtures if visible(other) and other[-1] in arguments_of(fixtures[key]) | named_fixtures([fixtures[key]])]
    return found


def is_fixture(node):
    return any(decorator_name(decorator) == "fixture" for decorator in node.decorator_list)


def runs_by_itself(fixture):
    return any(isinstance(decorator, ast.Call) and decorator_name(decorator) == "fixture" and any(
        word.arg == "autouse" and isinstance(word.value, ast.Constant) and word.value.value for word in decorator.keywords) for decorator in fixture.decorator_list)


def python_cases(path, text, collected=False):
    """Return the tests of a Python file; a file that does not parse has none. collected says that the settings of the project name this file."""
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
        used = {key for called in calls.values() for key in called}
        # pytest only looks into files whose name says that they hold tests
        name = path.rsplit("/", 1)[-1]
        named = collected or COLLECTED.match(name) and not DATA.match(name)
        fixtures = {place: node for place, node in names.functions.items() if is_fixture(node)}
        always = always_skipping(names)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    lines = text.splitlines(keepends=True)
    file = {".".join(place): count for place, count in signs.items()}
    found = []
    for place, node in sorted(names.functions.items(), key=lambda item: item[1].lineno):
        owner = names.classes.get(place[:-1])
        # unittest only runs methods of classes; next to such a class a test_ function that nothing calls is a test for pytest
        if not node.name.startswith("test") or owner is None and (
                len(place) > 1 or not named or not pytest and (place in used or not node.name.startswith("test_"))):
            continue
        if place in fixtures:
            continue
        around = [node, *([owner] if owner is not None else ())]
        asked = arguments_of(node)
        # What runs before the test: the setup of its class, and fixtures that it names or that run by themselves
        setup = [names.method(place[:-1], name) for name in ("setUp", "setUpClass", "asyncSetUp", "setup_method", "setup_class")] if owner is not None else []
        setup = [key for key in setup if key] + needed(place, asked | named_fixtures(around), fixtures)
        # pytest takes every class called Test...; without pytest in sight, one that asserts like a TestCase but is none was forgotten
        own = pytest or any(isinstance(part, ast.Assert) for part in ast.walk(node))
        loaded = owner is None or names.loaded(place[:-1]) or own and all(part.startswith("Test") for part in place[:-1])
        if not loaded and not counts[place]["checks"]:
            # Stand-ins may have methods whose name starts with test too
            continue
        off = "" if loaded else "is in a class that no test runner collects"
        off = off or strongest((decorated_off(node), "skipTest" if always & {place, *setup} else "",
                                *((decorated_off(owner), marked_off(owner.body)) if owner is not None else ()), file_off))
        helpers = [other for other in reached(calls[place], calls) if other != place]
        # def test_a(): assert f() == 1 stands on the line of its name
        body = "".join(lines[node.lineno:node.end_lineno]) if node.body[0].lineno > node.lineno else lines[node.lineno - 1][node.body[0].col_offset:]
        rows, rows_off, unknown = rows_of(around)
        # A table in front of the class belongs to every test in it
        head = "".join("".join(lines[min((one.lineno for one in part.decorator_list), default=part.lineno) - 1:part.lineno - 1]) for part in reversed(around))
        found.append(Case(name=node.name, path=path, line=node.lineno, **counts[place], checked=bool(counts[place]["checks"]), off=off,
                          assumptions=file_skips + (place in skipping) + sum(other in skipping for other in helpers)
                          + sum(key in skipping or any(other in skipping for other in reached(calls[key], calls)) for key in setup), scope=".".join(place[:-1]),
                          rows=rows, rows_off=rows_off, table=unknown, asks=frozenset(asked - {"self"} - given(around)), head=head, body=body, signs=signs[place], file=file, helpers=frozenset(".".join(other) for other in helpers)))
    return found


SOURCE_OF = ("getsource", "getsourcelines", "findsource")


def source_asked(head, body, declared):
    """Return the names and texts that lead to what a test asks the source of, as in inspect.getsource(total); nothing when it runs that source.

    head is the text in front of the test, and declared holds the texts of the declarations that it uses."""
    try:
        trees = [ast.parse(textwrap.dedent(one)) for one in (body, *declared)]
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()

    def said(node):
        return {part.id if isinstance(part, ast.Name) else part.value for part in ast.walk(node) if isinstance(part, ast.Name) or isinstance(part, ast.Constant) and isinstance(part.value, str)}

    nodes = [node for tree in trees for node in ast.walk(tree)]
    calls = [node for node in nodes if isinstance(node, ast.Call)]
    if any(name_of(node.func) in ("exec", "eval", "compile") for node in calls):
        return set()
    # {name: what it was made from}
    made = defaultdict(set)
    for node in nodes:
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr, ast.For, ast.AsyncFor, ast.comprehension)):
            value = node.iter if hasattr(node, "iter") else node.value
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                for one in said(target) if value is not None else ():
                    made[one] |= said(value)
        elif isinstance(node, FUNCTION):
            for argument in arguments_of(node):
                made[argument].update(*(said(call) for call in calls if name_of(call.func) == node.name))
    found, waiting = set(), [one for node in calls if name_of(node.func) in SOURCE_OF for argument in node.args[:1] for one in said(argument)]
    while waiting:
        one = waiting.pop()
        if one not in found:
            found.add(one)
            waiting += made.get(one, ())
    # A table in front of the test fills in its arguments
    inside = set(re.findall(r'\w+', head))
    return found | inside if found & inside else found


PYTHON_TEXT = re.compile(r'(?P<before>\b[rRbBuUfFtT]{1,2})?(?P<quote>"""|\'\'\'|"|\')|#[^\n]*')


def mask_python(text):
    """Blank comments and the contents of strings, also in a piece of a file; the code inside of an f-string stays."""
    out, index = [], 0
    while match := PYTHON_TEXT.search(text, index):
        out.append(text[index:match.start()])
        if not match["quote"]:
            out.append(" " * len(match[0]))
            index = match.end()
            continue
        quote = match["quote"]
        end = re.compile(r'(?:[^\\]|\\[\s\S])*?' + quote if len(quote) == 3 else rf'(?:[^\\\n{quote}]|\\[\s\S])*{quote}').match(text, match.end())
        last = end.end() if end else len(text) if len(quote) == 3 else match.end()
        inside = text[match.end():last - len(quote)] if end else text[match.end():last]
        hidden = re.sub(r'[^\n]', "_", inside)
        if "f" in (match["before"] or "").lower():
            for code in re.finditer(r'(?<!\{)\{([^{}]+)\}', inside):
                hidden = hidden[:code.start()] + " " + code[1] + " " + hidden[code.end():]
        out.append(match[0] + hidden + (quote if end else ""))
        index = last
    return "".join(out) + text[index:]


def declarations(text):
    """Return [(names, source, whether it runs before every test, of which class)] of what a file declares outside of its tests, without its imports."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    lines, found = text.splitlines(), []

    def source(node):
        return "\n".join(lines[min((one.lineno for one in getattr(node, "decorator_list", ())), default=node.lineno) - 1:node.end_lineno])

    def visit(body, owner):
        for node in body:
            if isinstance(node, (ast.Import, ast.ImportFrom)) or isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue
            if isinstance(node, FUNCTION):
                if not node.name.startswith("test") or is_fixture(node):
                    setup = node.name in ("setUp", "setUpClass", "asyncSetUp", "setup_method", "setup_class", "setup_module", "setUpModule", "tearDown")
                    automatic = is_fixture(node) and any(isinstance(one, ast.Call) and any(word.arg == "autouse" for word in one.keywords) for one in node.decorator_list)
                    found.append(((node.name,), source(node), setup or automatic, owner))
            elif isinstance(node, ast.ClassDef):
                if any(isinstance(one, FUNCTION) and one.name.startswith("test") for one in node.body):
                    found.append(((node.name,), " ".join(ast.unparse(one) for one in (*node.bases, *node.decorator_list)), True, node.name))
                    visit(node.body, node.name)
                else:
                    found.append(((node.name,), source(node), False, owner))
            else:
                bound = tuple(sorted({name_of(one) for one in ast.walk(node) if isinstance(getattr(one, "ctx", None), ast.Store)} - {""}))
                found.append((bound, source(node), not bound or not isinstance(node, (ast.Assign, ast.AnnAssign)), owner))

    visit(tree.body, "")
    return found
