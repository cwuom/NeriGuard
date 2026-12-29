"""Find tests that look at the wrong moment: before the code that they started had its turn, or at an error that comes before the call that they are about."""

import re

from . import jvm
from .expression import Unknown, called, evaluate, parts
from .language import closing
from .outline import SCRIPT
from .questions import JVM, NOTHING, Scene, end_of_statement
from .shipped import NO_RESULT, parameters


VIRTUAL_TIME = re.compile(r'\brunTest\s*(?:\([^()]*\)\s*)?\{')
FAKE_TIMERS = re.compile(r'\b(?:vi|jest)\s*\.\s*useFakeTimers\b|\buseFakeTimers\s*\(')
HANDED_OVER = re.compile(r'[(,=]\s*(?:this(?:@runTest)?|backgroundScope|testScheduler|coroutineContext|this\s*\.\s*backgroundScope|StandardTestDispatcher\s*\([^()]*\)|CoroutineScope\s*\([^()]*(?:\([^()]*\))?[^()]*\)|TestScope\s*\([^()]*\))\s*(?=[,)])')
MOVES_TIME = re.compile(r'\b(?:advance\w*|runCurrent|runAll\w*|runOnly\w*|runTo\w*|delay|yield|join\w*|await\w*|withTimeout\w*|collect\w*|cancelAndJoin|tick\w*|flush\w*|test\s*\{|toList|toCollection|turbine\w*|receive\w*|waitFor\w*|waitUntil|eventually|single|last|drop\w*|take\w*|setImmediate|nextTick)\b|'
                        r'\bfirst\w*\s*\{|Unconfined|UNDISPATCHED|\bmainClock\b|\bsleep\b|\bidle\w*\b')
STARTS = re.compile(r'\b(?:launch|async|launchIn|produce|actor)\b\s*(?:\([^()]*(?:\([^()]*\)[^()]*)*\)\s*)?(?=[{(]|$)|\blaunchIn\b')
TIMER = re.compile(r'\b(?:setTimeout|setInterval|debounce|throttle)\s*\(')
EARLY_ON_PURPOSE = re.compile(r'before|until|initial|start|immediate|not_?yet|first|lazy|lazi|default|at_?once|synchron|pending_?state|while|during|尚未|之前|初始|立即', re.IGNORECASE)
NEVER = re.compile(r'\bexactly\s*=\s*0\b|\bnever\s*\(|\bverifyNo\w*|\bwasNot\s+Called\b|\btimes\s*\(\s*0\s*\)|\bassert_not_called\b|\bnot\s*\.\s*toHaveBeenCalled')
EXPECTS = re.compile(r'\b(?:assertThrows\w*|assertFailsWith|assertFails|shouldThrow\w*|raises|assertRaises\w*|XCTAssertThrowsError|toThrow\w*)\b')
CHANGES = re.compile(r'(?<![=!<>])(?:[-+*/|&]|(?<![\w)\]]))?=(?![=>])|\+\+|--|\b(?:add|append|push|put|insert|remove|clear|set|save|store|write|send|post|emit|update|delete|launch|async|increment\w*|decrement\w*|notify\w*|publish|enqueue|offer|schedule|register|call|execute|run|log|print\w*|await|join|close|open|start|stop|cancel|invoke|accept)\w*\s*[({]')
LOCAL = re.compile(r'\b(?:va[lr]|const|let|final|int|long|double|float|boolean|char|byte|short|String|[A-Z][\w<>\[\], ]*)\s+(?:mut\s+)?\w+\s*(?::[^=\n]*)?=(?!=)')


def nothing_yet(question, starts):
    """Whether a check is content when nothing has happened so far. starts are the values that the code begins with."""
    if not question:
        return False
    if question[0] == "one" and question[1] == "not":
        return True
    if question[0] == "call":
        return called(question) in ("isEmpty", "none", "isNull", "is_empty", "isBlank")
    if question[0] != "both":
        return False
    _, sign, left, right = question
    if sign in ("and", "or"):
        return nothing_yet(left, starts) and nothing_yet(right, starts)
    if sign in ("!=", "not in"):
        return NOTHING not in (left, right)
    if sign == "<=" or sign == "<":
        return True
    if sign == "==":
        for one in (left, right):
            try:
                if not evaluate(one):
                    return True
            except (Unknown, TypeError):
                pass
            if one[0] in ("dot", "name") and one[-1] in starts:
                return True
    return False


def too_early(asked):
    """Return why all checks of a test come before the code that it started, or ""."""
    scene, case = asked.scene, asked.case
    masked = scene.masked
    if not asked.scene.checks and not NEVER.search(masked) or EARLY_ON_PURPOSE.search(case.name):
        return ""
    if case.path.endswith(".kt"):
        around = f"{asked.file[max(0, asked.file.find(case.body[:200]) - 200):asked.file.find(case.body[:200])]}{{" if case.body[:200] in asked.file else ""
        if not VIRTUAL_TIME.search(around) and not VIRTUAL_TIME.search(masked) or MOVES_TIME.search(masked) or re.search(r'Unconfined|UNDISPATCHED', asked.file):
            return ""
    elif case.path.endswith(SCRIPT):
        if not FAKE_TIMERS.search(asked.file) or MOVES_TIME.search(masked) or re.search(r'\bawait\b', masked):
            return ""
    else:
        return ""
    launched = started(asked)
    if launched is None:
        return ""
    at, name, starts = launched
    checks = [check for check in scene.checks if not check.fails]
    if not all(check.at > at and (nothing_yet(check.question, starts) or NEVER.search(masked, check.at, check.end)) for check in checks):
        return ""
    return f"checks that nothing happened before anything could: what {name}() starts has had no turn yet"


def started(asked):
    """Return (offset, name, the values that the code begins with) of the last call that starts something in the time of the test, or None."""
    scene, found = asked.scene, None
    for match in re.finditer(r'(?<![\w@])(\w+)\s*(?=[({])', scene.masked):
        name = match[1]
        if asked.mine(name) or any(check.at <= match.start() < check.end for check in scene.checks):
            continue
        if name in ("setTimeout", "setInterval") and scene.path.endswith(SCRIPT):
            found = match.start(), name, set()
            continue
        for one in asked.shipped.functions(asked.case.path, name):
            starts = STARTS.search(one.masked) if one.path.endswith(".kt") else TIMER.search(one.masked)
            if starts and not re.search(rf'\bsuspend\s+fun\s+{re.escape(name)}\b', one.file) and not re.search(r'Unconfined|UNDISPATCHED', one.file):
                if one.path.endswith(".kt") and not any(HANDED_OVER.search(scene.masked[slice(*span[:2])]) for spans in scene.assigned.values() for span in spans) and not HANDED_OVER.search(scene.masked):
                    continue
                found = match.start(), name, {value for said in re.findall(r'\b(?:MutableStateFlow|mutableStateOf)\s*(?:<[^()]*>)?\s*\(\s*([\w.]+)\s*\)', one.file) for value in [said.split(".")[-1]]}
    return found


def fails_before(asked):
    """Return why an expected error comes from making an object, before the call that the test is about, or ""."""
    scene, case = asked.scene, asked.case
    spans = [(0, len(scene.masked))] if re.search(r'@Test\s*\([^)]*\bexpected\s*=', case.head) else []
    for match in EXPECTS.finditer(scene.masked):
        start = scene.statement(match.start())
        end = end_of_statement(scene.masked, start)
        if match[0].startswith("toThrow"):
            spans.append((start, match.start()))
        else:
            spans.append((match.end(), max(end, closing(scene.masked, scene.masked.find("{", match.end())) if scene.masked.find("{", match.end(), match.end() + 200) >= 0 and scene.path.endswith(".py") else end)))
    for first, last in spans:
        for match in re.compile(r'(?<![\w.@])(?:new\s+)?([A-Z]\w*)\s*(?=\()').finditer(scene.masked, first, last):
            opening = match.end()
            after = closing(scene.masked, opening)
            types = asked.shipped.types(case.path, match[1])
            if len(types) != 1 or asked.mine(match[1]):
                continue
            tree = scene.read(match.start(1), after)
            if not tree or tree[0] != "call" or not refused(asked, types[0], tree[2]):
                continue
            # What comes next gets the object, or gets something of its own
            behind = [other for other in re.compile(r'(?<![\w])(\w+)\s*(?=\()').finditer(scene.masked, after, last)]
            around = [frame.name for frame in scene.frames(match.start()) if frame.kind == "call" and frame.first >= first]
            late = next((other[1] for other in behind if scene.masked[closing(scene.masked, other.end()) - 2:closing(scene.masked, other.end()) - 1].strip("( \n") and asked.shipped.functions(case.path, other[1]) and not asked.mine(other[1])),
                        next((name for name in around if asked.shipped.functions(case.path, name) and not asked.mine(name)), ""))
            if late:
                return f"expects an error that {match[1]} throws already while it is made, so {late}() never runs"
    return ""


def refused(asked, made, given):
    """Whether a type refuses the values that it is made with."""
    known, names = {}, [name for name, *_ in made.takes] or constructor_names(made)
    for place, one in enumerate(given):
        name, value = (one[1], one[2]) if one[0] == "named" else (names[place] if place < len(names) else "", one)
        try:
            known[name] = evaluate(value, asked.constants(value))
        except (Unknown, TypeError, RecursionError):
            continue
    if not known:
        return False
    scene = Scene(made.path, "")
    scene.text, scene.masked = made.text, made.masked
    for first, last in constructors(made):
        for match in re.compile(r'\brequire\s*(?=\()|\bif\s*(?=\()|\bguard\b(?=[^{}]*\belse\b)').finditer(made.masked, first, last):
            if match[0].startswith("guard"):
                spans, wrong = (match.end(), made.masked.find("else", match.end())), False
            else:
                end = closing(made.masked, match.end())
                spans, wrong = (match.end() + 1, end - 1), match[0].startswith("if")
                if wrong and not re.compile(r'\s*\{?\s*(?:throw|raise)\b').match(made.masked, end):
                    continue
                inside = jvm.split(made.masked, match.end())
                if not wrong and len(inside) > 1:
                    spans = match.end() + 1, match.end() + 1 + len(inside[0])
            tree = scene.read(*spans)
            try:
                if tree and bool(evaluate(tree, known)) is wrong:
                    return True
            except (Unknown, TypeError, RecursionError):
                continue
    return False


HEAD = {".kt": r'\binit\s*(?=\{)', ".py": r'\bfunction __init__\s*\([^()]*\)\s*(?=\{)', ".swift": r'\binit\s*\([^{}]*\)[^{}]*(?=\{)', ".java": r'(?<!new )(?<![\w.]){name}\s*(?:\([^{{}};]*\)\s*(?:throws\s[\w.,\s]+)?)?(?=\{{)'}


def constructors(made):
    """Return where the code stands that runs when an object of a type is made."""
    ending = "." + made.path.rsplit(".", 1)[-1]
    pattern = HEAD.get(ending, r'\bconstructor\s*\([^{}]*\)\s*(?=\{)')
    first = made.masked.find("{")
    return [(match.end(), closing(made.masked, match.end())) for match in re.compile(pattern.format(name=re.escape(made.name)) if ending == ".java" else pattern).finditer(made.masked, max(0, first + (ending == ".java")))]


def constructor_names(made):
    match = re.search(r'\bconstructor\s*(?=\()|\binit\s*(?=\()|(?<!new )(?<![\w.])%s\s*(?=\([^(){};]*\)\s*(?:throws[^{]*)?\{)' % re.escape(made.name), made.masked)
    if not match:
        return []
    return [name for name, *_ in parameters("." + made.path.rsplit(".", 1)[-1], made.masked, match.end())]


def thrown_away(asked):
    """Return why nothing looks at what the code answered, or ""."""
    scene, case = asked.scene, asked.case
    if not case.path.endswith((*JVM, *SCRIPT, ".py", ".swift")) or not scene.checks:
        return ""
    wanted = {called(one) for check in scene.checks for side in asked.echoes.reached(check.question or ("name", "")) for one in parts(side) if one[0] == "call"}
    for match in re.finditer(r'(?:^|(?<=[;{}\n]))[ \t]*(?:await\s+)?[\w.]+\.(\w+)\s*(?=\()', scene.masked):
        name, end = match[1], closing(scene.masked, match.end())
        if name in wanted or asked.mine(name) or not re.compile(r'\s*(?:;|\n|\}|$)').match(scene.masked, end) or scene.statement(match.start(1)) < scene.statement(match.start()):
            continue
        if any(check.at <= match.start(1) < check.end for check in scene.checks) or any(frame.kind != "function" for frame in scene.frames(match.start(1))):
            continue
        functions = [one for one in asked.shipped.functions(case.path, name) if one.needs <= len(jvm.split(scene.masked, match.end())) <= len(one.takes)]
        if functions and all(one.returns and one.returns not in NO_RESULT and only_answers(one) for one in functions):
            return f"throws away what {name}() returns, and nothing it checks depends on that call"
    return ""


def only_answers(function):
    """Whether a function changes nothing: it only works something out."""
    return len(function.masked.strip()) > 2 and not CHANGES.search(LOCAL.sub(" ", function.masked)) and "Unit" not in function.returns
