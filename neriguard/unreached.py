"""Find a change that leaves the program as it was: whatever is new in it, only the tests call it or switch it on."""

from collections import Counter
from dataclasses import dataclass
import re

from .config import CODE
from .edits import branch, edits, masked_source
from .findings import Finding
from .gradle_tasks import parts
from .jvm import closing
from .outline import suffix
from .source import expression_end
from .staged import on_android


BRACES = (".kt", ".java", ".swift", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".go", ".dart")
FUNCTION = {
    ".kt": re.compile(r'^[ \t]*(?:(?:public|internal|protected|private|suspend|inline|tailrec|infix|operator)\s+)*fun\s+(?:<[^>]*>\s*)?(?:[\w<>?,. ]+\.)?(\w+)\s*(?=\()', re.MULTILINE),
    ".java": re.compile(r'^[ \t]+(?:(?:public|protected|private|static|final|synchronized)\s+)*+(?!return\b|new\b|throw\b|else\b)(?:<[^>]*>\s*)?[\w<>\[\],.?]++(?: [\w<>\[\],.?]++)?\s+(\w+)\s*(?=\([^;(){}]*\)[^;{()]*\{)', re.MULTILINE),
    ".swift": re.compile(r'^[ \t]*(?:(?:public|internal|private|static|final|mutating|class)\s+)*func\s+(\w+)\s*(?:<[^>]*>)?(?=\()', re.MULTILINE),
    ".go": re.compile(r'^func\s+(?:\([^()]*\)\s*)?(\w+)\s*(?:\[[^\]]*\])?(?=\()', re.MULTILINE),
    ".py": re.compile(r'^[ \t]*(?:async\s+)?def\s+(\w+)\s*(?=\()', re.MULTILINE),
    **dict.fromkeys((".ts", ".tsx", ".js", ".jsx", ".mjs"), re.compile(r'^[ \t]*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+(\w+)\s*(?:<[^>]*>)?(?=\()', re.MULTILINE)),
}
# A parameter that changes nothing as long as nobody passes it
DEFAULTED = re.compile(r'(?<![\w.])(\w+)\s*\??(?:\s*:\s*([A-Za-z_][\w.<>?\[\] |]{0,60}?))?\s*=\s*([\w.]+)\s*(?=[,)}]|\s*$)', re.MULTILINE)
# var sorted = false in a class or a file, which somebody may set later
MEMBER = re.compile(r'^[ \t]*+(?:(?:@[\w.]++|public|internal|private|protected|open|static|volatile|export|class)[ \t]++)*+(?:(?:var|let|boolean|Boolean|bool)[ \t]++)?(?:self\.)?(\w++)[ \t]*+(?::[ \t]*(?:Boolean|Bool|boolean|bool)[ \t]*)?=[ \t]*(false|False)[ \t]*;?[ \t]*$', re.MULTILINE)
OWNER = re.compile(r'\b(?:fun|func|def|function|class|constructor|init)\b[^(){};=]*$|^\s*(?:(?:async|static|public|private|protected|export)\s+)*\w+\s*$')
IMPORT = re.compile(r'^[ \t]*+(?:import|package|using|from\s+\S+\s+import|#include)\b.*$', re.MULTILINE)
HARMLESS = re.compile(r'(?:^|/)(?:README|CHANGELOG|LICENSE)[^/]*$|\.(?:md|rst|adoc|txt)$|^docs?/')
# Titles that promise a new possibility and no other behavior; whoever uses it may come later
OFFERS = re.compile(r'^\s*(?:\[[^\]]*\]\s*)?(?:(?!fix)\w+(?:\([^)]*\))?!?:|(?:add|allow|support|introduce|expose|provide|prepare|extract|make|let|create|implement|offer|enable|accept|parameteri[sz]e|inject|document|refactor|rename|move|split|clean|test|cover|check|verify|share|simplify|reuse)\w*\b)|'
                    r'\b(?:options?|optional\w*|opt-in|parameters?|overloads?|flags?|configurable|injectable|testable|inject\w*|seams?|API)\b', re.IGNORECASE)


@dataclass(frozen=True)
class Way:
    """Something new that somebody has to ask for: a parameter with a default, or a function."""
    name: str
    owner: str
    place: int
    start: int
    end: int
    default: str = ""
    kind: str = ""
    position: int = 0
    needed: int = 0


def code_of(text, masked):
    """Return a source without its comments."""
    return "".join(" " if shown == " " else character for character, shown in zip(text, masked))


def opening_around(masked, offset):
    """Return the bracket that is still open at an offset, or -1."""
    depth = 0
    for index in range(offset - 1, max(-1, offset - 3000), -1):
        if masked[index] in ")]}":
            depth += 1
        elif masked[index] in "([{":
            if not depth:
                return index
            depth -= 1
    return -1


def named(masked, opening):
    """Return the name of the function or class whose parameters start here, or None when it is a call."""
    header = masked[max(0, opening - 300):opening]
    if not OWNER.search(header.rpartition("\n")[2] if "\n" in header else header):
        return None
    words = re.findall(r'\w+', re.sub(r'<[^<>]*>', " ", header.rpartition("\n")[2]))
    if words and words[-1] in ("constructor", "init", "__init__", "internal", "private"):
        return (re.findall(r'\b(?:class|struct|actor)\s+(\w+)', masked[:opening]) or [None])[-1]
    return words[-1] if words else None


def given(inside):
    """Return the parameters of a declaration; an object is no argument of its own method."""
    found = parts(inside, inside)
    return found[1:] if found and found[0] in ("self", "cls", "&self", "&mut self") else found


def switches(edit, before):
    """Return the parameters with a default that are new in a file."""
    found = []
    for match in DEFAULTED.finditer(edit.masked):
        if edit.line(match.start()) not in edit.added or re.search(rf'\b{re.escape(match[1])}\b', before):
            continue
        opening = opening_around(edit.masked, match.start())
        # { sorted = false } takes one argument apart
        while opening > 0 and edit.masked[opening] == "{" and edit.masked[:opening].rstrip().endswith(("(", ",")):
            opening = opening_around(edit.masked, opening)
        owner = named(edit.masked, opening) if opening >= 0 and edit.masked[opening] == "(" else None
        if owner:
            front = edit.masked[opening + 1:match.start()]
            start = opening + 1 + max(front.rfind(","), front.rfind("{"), -1) + 1
            # What stands behind the last comma is the parameter itself: private val
            found.append(Way(match[1], owner, edit.line(match.start()), start, match.end(), match[3], (match[2] or "").strip(), len(given(front[:front.rfind(",") + 1]))))
    return found


def members(edit, before):
    """Return the switches that stand in a class or a file and are off."""
    starts = [match for match in MEMBER.finditer(edit.masked) if edit.line(match.start(1)) in edit.added and not re.search(rf'\b{re.escape(match[1])}\b', before)]
    return [Way(match[1], "", edit.line(match.start(1)), match.start(), match.end(), match[2], "Boolean", -1) for match in starts]


def functions(edit, before):
    """Return the functions that are new in a file, also those that share their name with another one."""
    pattern, found = FUNCTION.get(suffix(edit.new)), []
    known, now = (Counter(match[1] for match in pattern.finditer(text)) if pattern else {} for text in (masked_source(edit.new, before), edit.masked))
    for match in pattern.finditer(edit.masked) if pattern else ():
        end = closing(edit.masked, match.end())
        inside = edit.masked[match.end() + 1:end - 1]
        place, wanted = edit.line(match.start(1)), given(inside)
        if place in edit.added and now[match[1]] > known[match[1]] and "override" not in match[0]:
            found.append(Way(match[1], match[1] if match[1] in known else "", place, match.start(), body_end(edit, match, end), position=len(wanted), needed=sum("=" not in one for one in wanted)))
    return found


def body_end(edit, match, end):
    if edit.new.endswith(".py"):
        indent = len(match[0]) - len(match[0].lstrip())
        behind = re.compile(rf'^(?![ \t]{{{indent + 1}}}|[ \t]*$)', re.MULTILINE).search(edit.masked, edit.masked.find("\n", end) + 1)
        return behind.start() if behind else len(edit.masked)
    stop = re.compile(r'[{=;\n]').search(edit.masked, end)
    if not stop:
        return len(edit.masked)
    return closing(edit.masked, stop.start()) if stop[0] == "{" else expression_end(edit.masked, stop.end()) + 1 if stop[0] == "=" else stop.start()


def calls(repository, config, name, tests):
    """Return the arguments of every call of a name, as lists of texts; a declaration is none."""
    found = []
    for path in {path for path, _ in repository.lines_with(name) if CODE.search(path) and (config.is_test(path) if tests else config.is_product(path))}:
        text = repository.after(path) or ""
        masked = masked_source(path, text)
        declared = {match.start(1) for match in FUNCTION[suffix(path)].finditer(masked)} if suffix(path) in FUNCTION else set()
        for match in re.finditer(rf'(?<!\w){re.escape(name)}\s*(?:<[^<>()]*>\s*)?\(', masked):
            if match.start() not in declared and not re.search(r'\b(?:fun|func|def|function|class|struct|constructor)\s+(?:<[^>]*>\s*)?(?:[\w<>]+\.)?$', masked[max(0, match.start() - 80):match.start()]):
                end = closing(masked, match.end() - 1)
                found.append((path, match.start(), parts(text[match.end():end - 1], masked[match.end():end - 1])))
    return found


def passes(way, arguments):
    """Whether a call gives a switch another value than its default."""
    for number, argument in enumerate(arguments):
        label = re.match(r'(\w+)\s*(?:=(?!=)|:(?!:))\s*(.+)', argument, re.DOTALL)
        if label and label[1] == way.name or not label and number == way.position and not argument.startswith("{"):
            return (label[2] if label else argument).strip() not in (way.default, way.name)
        inside = re.search(rf'\b{re.escape(way.name)}\b\s*(?::\s*([^,}}]+))?', argument) if argument.startswith("{") else None
        if inside:
            return (inside[1] or "").strip() != way.default
    return False


def only_for_tests(repository, config, edit, way):
    """Whether a test asks for something new and the program never does."""
    if way.position < 0:
        sets = re.compile(rf'(?<!\w){re.escape(way.name)}\s*(?::\s*\w+\s*)?=(?!=)\s*+(?!{way.default}\b)|\bset{re.escape(way.name[:1].upper() + way.name[1:])}\s*\(|["\']{re.escape(way.name)}["\']')
        setters = [path for path, line in repository.lines_with(way.name, "set" + way.name[:1].upper() + way.name[1:]) if CODE.search(path) and sets.search(line)]
        return bool(setters) and all(map(config.is_test, setters))
    if way.default:
        lines = [(path, line) for path, line in repository.lines_with(way.name) if config.is_product(path) and CODE.search(path)]
        # sorted.value = true, and settings.sorted = true
        elsewhere = any(re.search(rf'\.\s*{re.escape(way.name)}\s*=(?!=)\s*+(?!{re.escape(way.name)}\b)', line) for _, line in lines)
        return not elsewhere and not any(passes(way, one) for _, _, one in calls(repository, config, way.owner, False)) and any(passes(way, one) for _, _, one in calls(repository, config, way.owner, True))

    def fits(arguments):
        return not way.owner or way.needed <= len(arguments) <= way.position

    shipped = [one for path, at, one in calls(repository, config, way.name, False) if not (path == edit.new and way.start <= at < way.end)]
    if not way.owner and sum(len(re.findall(rf'(?<!\w){re.escape(way.name)}(?!\w)', line)) for path, line in repository.lines_with(way.name) if not config.is_test(path)) > 1:
        return False
    return not any(map(fits, shipped)) and any(fits(one) for _, _, one in calls(repository, config, way.name, True))


def holds(condition, ways):
    """Say whether a condition holds while every new parameter has its default, or None when that is not sure."""
    condition = condition.strip()
    while condition.startswith("(") and closing(condition, 0) == len(condition):
        condition = condition[1:-1].strip()
    for sign, decisive in ((r'\|\||\bor\b', True), (r'&&|\band\b', False)):
        sides = re.split(sign, condition)
        if len(sides) > 1 and all(one.count("(") == one.count(")") for one in sides):
            answers = [holds(one, ways) for one in sides]
            return decisive if decisive in answers else None if None in answers else not decisive
    turned = re.match(r'(?:!|not\b)\s*(.+)', condition)
    if turned:
        answer = holds(turned[1], ways)
        return None if answer is None else not answer
    match = re.fullmatch(r'(?:this\.|self\.|options\.|props\.)?(\w+)\s*(?:([=!]==?|\bis\b(?:\s+not)?)\s*([\w.]+))?', condition)
    way = ways.get(match[1]) if match else None
    if not way:
        return None
    if match[2]:
        return (match[3] == way.default) == (match[2] in ("==", "===", "is"))
    return {"true": True, "false": False, "none": False, "null": False, "nil": False, "undefined": False, "0": False}.get(way.default.lower())


def program(edit, cut, ways):
    """Return the code of a file as it runs when nobody asks for anything new; spaces, brackets and imports do not count."""
    text, masked = code_of(edit.text, edit.masked), edit.masked
    pieces = [(way.start, way.end, "") for way in cut]
    inside = lambda offset: any(way.start <= offset < way.end for way in cut)
    if edit.new.endswith(".py"):
        for match in re.finditer(r'^([ \t]*)(?:el)?if\b([^\n]*):[ \t]*(?:\n|(?=\S))', masked, re.MULTILINE):
            answer = None if inside(match.start()) else holds(match[2], ways)
            behind = re.compile(rf'^(?![ \t]{{{len(match[1]) + 1}}}|[ \t]*$)', re.MULTILINE).search(masked, masked.find("\n", match.start()) + 1)
            end = behind.start() if behind else len(masked)
            other = re.compile(r'[ \t]*else[ \t]*:').match(masked, end)
            if answer is False:
                pieces += [(match.start(), end, ""), *([(end, other.end(), "")] if other else [])]
    for match in re.finditer(r'\bif\s*(?=\()', masked) if suffix(edit.new) in BRACES else ():
        first = closing(masked, match.end())
        answer = None if inside(match.start()) else holds(masked[match.end():first], ways)
        if answer is None:
            continue
        start, end = branch(masked, first)
        other = re.compile(r'\s*else\b\s*').match(masked, end)
        last = branch(masked, other.end())[1] if other else end
        pieces += [(match.start(), start, ""), (end, last, "")] if answer else [(match.start(), other.end() if other else end, "")]
    for match in re.finditer(r'\bif[ \t]++([^{}\n]++)(?=\{)', masked) if edit.new.endswith((".swift", ".go")) else ():
        answer = None if inside(match.start()) or match[1].startswith("(") else holds(match[1], ways)
        if answer is False:
            end = closing(masked, match.end())
            other = re.compile(r'\s*else\b\s*').match(masked, end)
            pieces.append((match.start(), other.end() if other else end, ""))
    for start, end, instead in sorted(pieces, reverse=True):
        text = text[:start] + instead + text[end:]
    return plain(text)


def plain(text):
    text = re.sub(r'\s+', "", IMPORT.sub("", text))
    return re.sub(r',+(?=[)\]}>]|$)|(?<=[(\[{<]),+', "", re.sub(r',{2,}', ",", text)).replace("{", "").replace("}", "").replace(";", "")


NEW_TYPE = re.compile(r'\b(?:class|interface|object|struct|protocol|trait)\s+([A-Z]\w{3,})\b')
ASKS_FOR = r'(?:\bis\s+|\binstanceof\s+|\bas\??\s+|\bcatch\s*\([^()\n]*?\b|\bexcept\s+\(?[^:\n]*?\b|\bisinstance\s*\([^()\n]*?\b|\.\(\s*\*?|\bimport\s[^\n]*\b){}\b(?!\s*[({{.])'


def never_there(repository, config):
    """Return [(edit, line, name)] of the new types that the program asks for and that only the tests bring along."""
    found = []
    changed = edits(repository, config)
    fresh = {match[1]: (edit, edit.line(match.start(1))) for edit in changed for match in NEW_TYPE.finditer(edit.masked) if edit.line(match.start(1)) in edit.added}
    for name, (edit, place) in fresh.items():
        asks, others, tests = 0, 0, 0
        for path, line in repository.lines_with(name):
            if config.is_test(path):
                tests += re.search(rf'(?::|\bextends\b|\bimplements\b|,|\bthrows?\b|\braise\b|\()\s*(?:new\s+)?{name}\b|\b{name}\s*[({{]', line) is not None
            elif config.is_product(path) and CODE.search(path) and not re.match(r'\s*(?://|\*|#|/\*)', line):
                asked = len(re.findall(ASKS_FOR.format(name), line))
                asks += asked
                others += len(re.findall(rf'(?<!\w){name}(?!\w)', line)) - asked - bool(NEW_TYPE.search(line) and NEW_TYPE.search(line)[1] == name)
        if asks and tests and not others:
            found.append((edit, place, name))
    return found


def unreached(repository, config, title):
    """Return the findings about what is new and only there for the tests, while the program goes on as before."""
    offers = config.intent(title) != "fix" and OFFERS.search(title) is not None
    return [Finding("fitted-code", edit.new, place + 1, f"it asks for {name}, which nothing in the program ever makes and only the tests do", not offers) for edit, place, name in never_there(repository, config)] + unchanged(repository, config, title)


def unchanged(repository, config, title):
    """Return the findings: the program does exactly what it did before, and only the tests see something new."""
    paths = [path for change in repository.changes for path in change if path]
    if config.intent(title) == "refactor" or not any(config.is_test(path) for path in paths) or any(not config.is_test(path) and not HARMLESS.search(path) and not (config.is_product(path) and CODE.search(path)) for path in paths):
        return []
    changed, found = edits(repository, config), []
    if not changed or len({path for path in paths if config.is_product(path) and CODE.search(path)}) != len(changed) or any(edit.old != edit.new for edit in changed):
        return []
    for edit in changed:
        before = repository.before(edit.old) or ""
        new = [*switches(edit, before), *members(edit, before), *functions(edit, before)]
        new = [way for way in new if way.default or not any(other is not way and not other.default and other.start < way.start < other.end for other in new)]
        ways = [way for way in new if not (way.default and any(other.start <= way.start < other.end for other in new if not other.default)) and only_for_tests(repository, config, edit, way)]
        if not ways or program(edit, ways, {way.name: way for way in ways if way.default}) != plain(code_of(before, masked_source(edit.old, before))):
            return []
        found += [(edit.new, way) for way in ways]
    fix, offers = config.intent(title) == "fix", OFFERS.search(title) is not None

    def decide(path, way):
        """Whoever offers something to others need not use it himself, but a program that goes on in the old way did not change."""
        return fix and (not way.owner or bool(way.default)) or not offers and (way.position < 0 or any(where != path or not way.start <= at < way.end for where, at, _ in calls(repository, config, way.owner, False)) if way.owner or way.position < 0 else on_android(repository, path))

    return [Finding("fitted-code", path, way.place + 1, f"the program does what it did before: only the tests {'pass' if way.default else 'call'} {way.name}", decide(path, way)) for path, way in found[:3]]
