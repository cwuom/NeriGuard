"""Find a change that leaves the program as it was: whatever is new in it, only the tests call it or switch it on."""

from collections import Counter
from dataclasses import dataclass, replace
import re

from .config import CODE
from .debug_code import only_in_debug
from .edits import Edit, answered, block_end, branch, edits, masked_source
from .findings import Finding
from .gradle_tasks import parts
from .jvm import closing
from .outline import suffix
from .source import expression_end
from .staged import on_android, saved_switches


WITH_BRACES = (".kt", ".java", ".swift", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".go", ".dart")
# Annotations that do not hand a function to a framework
QUIET = r'(?:@(?:VisibleForTesting|TestOnly|JvmStatic|JvmOverloads|Suppress|SuppressWarnings|NonNull|Nullable)\b(?:\([^()\n]*+\))?[ \t]++)*+'
FUNCTION = {
    ".kt": re.compile(r'^[ \t]*+' + QUIET + r'(?:(?:public|internal|protected|private|suspend|inline|tailrec|infix|operator)\s+)*fun\s+(?:<[^>]*>\s*)?(?:[\w<>?,. ]+\.)?(\w+)\s*(?=\()', re.MULTILINE),
    ".java": re.compile(r'^[ \t]++' + QUIET + r'(?:(?:public|protected|private|static|final|synchronized)\s+)*+(?!return\b|new\b|throw\b|else\b)(?:<[^>]*>\s*)?[\w<>\[\],.?]++(?: [\w<>\[\],.?]++)?\s+(\w+)\s*(?=\([^;(){}]*\)[^;{()]*\{)', re.MULTILINE),
    ".swift": re.compile(r'^[ \t]*(?:(?:public|internal|private|static|final|mutating|class)\s+)*func\s+(\w+)\s*(?:<[^>]*>)?(?=\()', re.MULTILINE),
    ".go": re.compile(r'^func\s+(?:\([^()]*\)\s*)?(\w+)\s*(?:\[[^\]]*\])?(?=\()', re.MULTILINE),
    ".py": re.compile(r'^[ \t]*(?:async\s+)?def\s+(\w+)\s*(?=\()', re.MULTILINE),
    **dict.fromkeys((".ts", ".tsx", ".js", ".jsx", ".mjs"), re.compile(r'^[ \t]*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+(\w+)\s*(?:<[^>]*>)?(?=\()', re.MULTILINE)),
}
# A parameter that changes nothing as long as nobody passes it
DEFAULTED = re.compile(r'(?<![\w.])(\w+)\s*\??(?:\s*:\s*([A-Za-z_][\w.<>?\[\] |]{0,60}?|\([^()\n]{0,80}+(?:\([^()\n]{0,80}+\)[^()\n]{0,80}+)?\)\??(?:\s*->\s*[\w.<>?]{1,60}+)?))?\s*=\s*([\w.]+|"[^"\n]*+"|\'[^\'\n]*+\')\s*(?=[,)}]|\s*$)', re.MULTILINE)
# var sorted = false and var clock: Clock? = null in a class or a file, which somebody may set later
MEMBER = re.compile(r'^[ \t]*+(?:(?:@[\w.]++|public|internal|private|protected|open|static|volatile|export|class)[ \t]++)*+(?:(?:var|let|boolean|Boolean|bool|[A-Z][\w.<>]*+)[ \t]++)?(?:self\.)?(\w++)[ \t]*+(?::[^=\n]{1,80}+)?=[ \t]*(false|False|null|None|nil|undefined)[ \t]*;?[ \t]*$', re.MULTILINE)
# open val quiet: Boolean get() = false in a type, which somebody may override
ANSWER = re.compile(r'^[ \t]*+(?:(?:open|public|internal|default)[ \t]++)*+(?:val|var|fun|func|boolean|Boolean)[ \t]++(\w++)(?:\(\))?[ \t]*+(?:(?::|->)[ \t]*+Bool(?:ean)?\b[ \t]*+)?(?:get\(\)[ \t]*+)?(?:=[ \t]*+(false)|\{[ \t]*+(?:return[ \t]++)?(false)[ \t]*+;?[ \t]*+\})[ \t]*$', re.MULTILINE)
NEW_TYPE = re.compile(r'\b(?:class|interface|object|struct|protocol|trait)\s+([A-Z]\w{3,})\b')
TYPE = re.compile(r'^(?:(?:export|default|public|internal|private|data|enum|sealed|value|abstract|open|final|fun|static|inline)[ \t]+)*(?:class|interface|object|struct|protocol|enum|record|type)[ \t]+([A-Z]\w{2,})\b', re.MULTILINE)
OWNER = re.compile(r'\b(?:fun|func|def|function|class|constructor|init)\b[^(){};=]*$|^\s*(?:(?:async|static|public|private|protected|export)\s+)*\w+\s*$')
IMPORT = re.compile(r'^[ \t]*+(?:import|package|using|from\s+\S+\s+import|#include)\b.*$', re.MULTILINE)
# What is left of a new branch in front of the old error
PASSED_ON = re.compile(r'\btry\s*+\{([^{}]*+)\}\s*+catch\s*+(?:\(([^(){}]*+)\)\s*+)?\{\s*+throw\s++(\w++)\s*+;?\s*+\}')
HARMLESS = re.compile(r'(?:^|/)(?:README|CHANGELOG|LICENSE)[^/]*$|\.(?:md|rst|adoc|txt)$|^docs?/')
# Titles that promise a new possibility and no other behavior; whoever uses it may come later
OFFERS = re.compile(r'^\s*(?:\[[^\]]*\]\s*)?(?:(?!fix)\w+(?:\([^)]*\))?!?:|(?:add|allow|support|introduce|expose|provide|prepare|extract|make|let|create|implement|offer|enable|accept|parameteri[sz]e|inject|document|refactor|rename|move|split|clean|test|cover|check|verify|share|simplify|reuse)\w*\b)|'
                    r'\b(?:options?|optional\w*|opt-in|parameters?|overloads?|flags?|configurable|injectable|testable|inject\w*|seams?|API)\b', re.IGNORECASE)


@dataclass(frozen=True)
class Way:
    """Something new that somebody has to ask for: a parameter with a default, a member that is off, a function or a type."""
    path: str
    name: str
    owner: str
    place: int
    start: int
    end: int
    default: str = ""
    position: int = 0
    needed: int = 0
    # What the default really is, when the program always passes the other value and so keeps the old way
    real: str = ""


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


def had(masked, owner, name):
    """Whether something in a source already had this parameter."""
    return any(re.search(rf'\b{re.escape(name)}\b', masked[match.end():closing(masked, match.end() - 1)]) for match in re.finditer(rf'\b{re.escape(owner)}\b[^(){{}};=\n]{{0,80}}\(', masked))


def switches(edit, before):
    """Return the parameters with a default that are new in a file."""
    found, before = [], masked_source(edit.new, before)
    for match in DEFAULTED.finditer(edit.masked):
        if edit.line(match.start()) not in edit.added:
            continue
        opening = opening_around(edit.masked, match.start())
        # { sorted = false } takes one argument apart
        while opening > 0 and edit.masked[opening] == "{" and edit.masked[:opening].rstrip().endswith(("(", ",")):
            opening = opening_around(edit.masked, opening)
        owner = named(edit.masked, opening) if opening >= 0 and edit.masked[opening] == "(" else None
        if owner and match[1] not in ("null", "undefined") and not had(before, owner, match[1]):
            front = edit.masked[opening + 1:match.start()]
            start = opening + 1 + max(front.rfind(","), front.rfind("{"), -1) + 1
            # What stands behind the last comma is the parameter itself: private val
            default = edit.text[match.start(3):match.end(3)]
            found.append(Way(edit.new, match[1], owner, edit.line(match.start()), start, match.end(), default, len(given(front[:front.rfind(",") + 1]))))
    return found


def members(edit, before):
    """Return the switches that stand in a class or a file and are off."""
    starts = [match for pattern in (MEMBER, ANSWER) for match in pattern.finditer(edit.masked) if edit.line(match.start(1)) in edit.added and not re.search(rf'\b{re.escape(match[1])}\b', before)]
    return list({match.start(1): Way(edit.new, match[1], "", edit.line(match.start(1)), match.start(), match.end(), match[2] or match[3], -1) for match in starts}.values())


def types(edit, before):
    """Return the types that are new at the top of a file. What has an annotation is mostly made by a framework."""
    found = []
    for match in TYPE.finditer(edit.masked):
        place = edit.line(match.start())
        if place in edit.added and not re.search(rf'\b{match[1]}\b', before) and not (place and edit.shown[place - 1].lstrip().startswith("@")):
            found.append(Way(edit.new, match[1], "", place, match.start(), type_end(edit, match)))
    return found


def type_end(edit, match):
    if edit.new.endswith(".py"):
        return block_end(edit.masked, 0, match.end())
    masked, position = edit.masked, match.end()
    while position < len(masked) and masked[position] not in "{;":
        if masked[position] in "([":
            position = closing(masked, position)
        elif masked[position] == "\n" and not re.compile(r'\s*[{:,(]').match(masked, position) and not masked[:position].rstrip().endswith((",", ":")):
            return position
        else:
            position += 1
    return closing(masked, position) if masked[position:position + 1] == "{" else position


def functions(edit, before):
    """Return the functions that are new in a file, also those that share their name with another one."""
    pattern, found = FUNCTION.get(suffix(edit.new)), []
    known, now = (Counter(match[1] for match in pattern.finditer(text)) if pattern else {} for text in (masked_source(edit.new, before), edit.masked))
    for match in pattern.finditer(edit.masked) if pattern else ():
        end = closing(edit.masked, match.end())
        inside = edit.masked[match.end() + 1:end - 1]
        place, wanted = edit.line(match.start(1)), given(inside)
        if place in edit.added and now[match[1]] > known[match[1]] and "override" not in match[0]:
            first = place
            while first and first - 1 in edit.added and re.fullmatch(QUIET, edit.shown[first - 1].strip() + " "):
                first -= 1
            found.append(Way(edit.new, match[1], match[1] if match[1] in known else "", place, min(match.start(), edit.starts[first]), body_end(edit, match, end), position=len(wanted), needed=sum("=" not in one for one in wanted)))
    return found


def bodies(path, masked, edit=None):
    """Return {name: (parameters, start of the body, its end)} of the functions that have a name of their own in a source."""
    pattern, found, twice = FUNCTION.get(suffix(path)), {}, set()
    edit = edit or Edit(path, path, masked, masked, frozenset(), ())
    for match in pattern.finditer(masked) if pattern else ():
        end = closing(masked, match.end())
        twice |= {match[1]} & set(found)
        found[match[1]] = (set(re.findall(r'\b[a-z]\w*', masked[match.end() + 1:end - 1])), end, body_end(edit, match, end))
    return {name: one for name, one in found.items() if name not in twice}


def body_end(edit, match, end):
    if edit.new.endswith(".py"):
        return block_end(edit.masked, len(match[0]) - len(match[0].lstrip()), end)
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
                # Kotlin takes the last function behind the brackets
                last = ["lambda"] if path.endswith(".kt") and re.compile(r'[ \t]*\{').match(masked, end) else []
                found.append((path, match.start(), parts(text[match.end():end - 1], masked[match.end():end - 1]) + last))
    return found


def handed(way, arguments):
    """Return what a call gives for a switch, or None."""
    for number, argument in enumerate(arguments):
        label = re.match(r'(\w+)\s*(?:=(?!=)|:(?!:))\s*(.+)', argument, re.DOTALL)
        if label and label[1] == way.name or not label and number == way.position and not argument.startswith("{"):
            return (label[2] if label else argument).strip()
        inside = re.search(rf'\b{re.escape(way.name)}\b\s*(?::\s*([^,}}]+))?', argument) if argument.startswith("{") else None
        if inside:
            return (inside[1] or "").strip()
    return None


def passes(way, arguments):
    """Whether a call asks for something else than the old way."""
    value = handed(way, arguments)
    return bool(way.real) if value is None else value not in (way.default, way.name)


def opted_out(repository, config, way):
    """Return a switch with the value that every call of the program gives, when that is a fixed one and not the default."""
    values = {handed(way, one) for _, _, one in calls(repository, config, way.owner, False)} if way.default and way.owner else set()
    value = next(iter(values)) if len(values) == 1 else None
    if value and value != way.default and re.fullmatch(r'true|false|True|False|null|nil|None|-?\d+|"[^"\n]*"|\'[^\'\n]*\'|(?:\w+\.)*[A-Z]\w*', value):
        return replace(way, default=value, real=way.default)
    return way


def asked_for(repository, config, way, changed):
    """Say who asks for something new: True when only the tests do, False when the program does as well, and None for nobody."""
    if way.position < 0:
        name = re.escape(way.name)
        sets = re.compile(rf'(?<!\w){name}(?:\(\))?\s*(?:(?::|->)\s*\w+\s*)?(?:get\(\)\s*)?(?:=(?!=)\s*+(?!{way.default}\b)|\{{\s*(?:return\s+)?true\b)|\b{re.escape(setter(way.name))}\s*\(|["\']{name}["\']')
        found = {config.is_test(path) for word in (way.name, setter(way.name)) for path, line in repository.lines_with(word) if CODE.search(path) and sets.search(line)}
    elif way.default:
        # sorted.value = true, and settings.sorted = true
        sets = re.compile(rf'\.\s*{re.escape(way.name)}\s*=(?!=)\s*+(?!{re.escape(way.name)}\b)')
        found = {False for path, line in repository.lines_with(way.name) if config.is_product(path) and CODE.search(path) and sets.search(line)}
        found |= {tests for tests in (True, False) if any(passes(way, one) for _, _, one in calls(repository, config, way.owner, tests))}
    elif way.owner:
        found = {tests for tests in (True, False) if any(way.needed <= len(one) <= way.position for path, at, one in calls(repository, config, way.name, tests) if not (path == way.path and way.start <= at < way.end))}
    else:
        # The changed files are the same without it, so only the others are left to ask
        found = {config.is_test(path) for path, _ in repository.lines_with(way.name) if path not in changed}
    return None if not found else False not in found


def setter(name):
    return f"set{name[:1].upper()}{name[1:]}"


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
    match = re.fullmatch(r'(?:\w+\??\s*\.\s*)*+(\w+)(?:\(\))?\s*(?:([=!]==?|\bis\b(?:\s+not)?)\s*([\w.]+|"[^"\n]*"|\'[^\'\n]*\'))?', condition)
    way = ways.get(match[1]) if match else None
    if not way:
        return None
    if match[2]:
        return (match[3].strip("\"'") == way.default.strip("\"'")) == (match[2] in ("==", "===", "is"))
    return {"true": True, "false": False, "none": False, "null": False, "nil": False, "undefined": False, "0": False}.get(way.default.lower())


def program(edit, cut, ways, turned=()):
    """Return the code of a file as it runs when nobody asks for anything new; spaces, brackets and imports do not count. turned holds the switches whose old value the calls name."""
    text, masked = code_of(edit.text, edit.masked), edit.masked
    pieces = [(way.start, way.end) for way in cut]
    for start, inner, last, end, answer in branches(edit, text, ways):
        if any(way.start <= start < way.end for way in cut):
            continue
        # (if, its body, the end of the body, the end of the else branch)
        pieces += [(start, inner), (last, end)] if answer else [(start, end)]
        if answer and re.match(r'[\s{]*(?:return|throw|raise)\b', masked[inner:last]):
            pieces.append((last, rest_of_block(edit, start)))
    pieces += [piece for piece in (*nothing_there(edit, ways), *arms(edit, ways)) if not any(way.start <= piece[0] < way.end for way in cut)]
    for way in turned:
        for match in re.finditer(rf'(?<!\w){re.escape(way.owner)}\s*\(', masked):
            said = re.search(rf'(?:,\s*+)?(?<!\w){re.escape(way.name)}\s*+[=:]\s*+{re.escape(way.default)}(?!\w)|(?:,\s*+)?(?<!\w){re.escape(way.default)}\s*+$', text[match.end():closing(masked, match.end() - 1) - 1])
            pieces += [(match.end() + said.start(), match.end() + said.end())] if said else []
    kept, position = [], 0
    for start, end in sorted(pieces):
        kept.append(text[position:max(start, position)])
        position = max(position, end)
    return plain(PASSED_ON.sub(lambda match: match[1] if match[3] in re.findall(r'\w+', match[2] or "error") else match[0], "".join(kept) + text[position:]))


def nothing_there(edit, ways):
    """Return the places of by?.let { ... }, by ?: and by or, which do nothing as long as there is no value."""
    found, masked = [], edit.masked
    for name in [way.name for way in ways.values() if way.default.lower() in ("null", "none", "nil", "undefined", "false")]:
        for match in re.finditer(rf'(?<![\w.])(?:\w++\??\.)?(?<!\w){re.escape(name)}\b\s*+(\?\s*+\.\s*+\w*+\s*+(?=[({{]))?', masked):
            end = closing(masked, match.end()) if match[1] else match.end()
            instead = re.compile(r'\s*+(?:\?:|\?\?|\|\||\bor\b)\s*+').match(masked, end)
            alone = match[1] and not masked[masked.rfind("\n", 0, match.start()) + 1:match.start()].strip() and re.compile(r'[ \t;]*+(?:\n|$)').match(masked, end)
            found += [(match.start(), instead.end() if instead else end)] if instead or alone else []
    return found


def arms(edit, ways):
    """Return the places around the arm of a when or switch that the default of a new parameter takes."""
    found, masked = [], edit.masked
    for match in re.finditer(r'\b(?:when|switch|match)\b\s*+\(?\s*+(?:\w++\.)*+(\w++)\s*+\)?\s*+\{', masked):
        way = ways.get(match[1])
        if not way:
            continue
        opening, last = match.end() - 1, closing(masked, match.end() - 1)
        marks = [one for one in re.compile(r'(?:[\n;{]|\bbreak\b)[ \t]*+(?:case\b)?([^\n:{}>=-]*+)(?:->|=>|:(?!:))').finditer(masked, opening, last) if opening_around(masked, one.start(1)) == opening]
        wanted = re.findall(r'\w+', way.default)[-1:]
        chosen = next((number for number, one in enumerate(marks) if set(wanted) & set(re.findall(r'\w+', one[1]))), None)
        chosen = next((number for number, one in enumerate(marks) if one[1].strip() in ("else", "default", "_")), None) if chosen is None else chosen
        if chosen is not None:
            found += [(match.start(), marks[chosen].end()), (marks[chosen + 1].start() if chosen + 1 < len(marks) else last - 1, last)]
    return found


def branches(edit, text, ways):
    """Return [(start, start of the body, its end, end with the else, whether the condition holds)] of the conditions that new switches settle.

    When a condition does not hold, the end is where the code of the else starts.
    """
    found, masked = [], edit.masked
    if edit.new.endswith(".py"):
        for match in re.finditer(r'^([ \t]*)(?:el)?if\b([^\n]*):[ \t]*(?:\n|(?=\S))', masked, re.MULTILINE):
            answer = holds(text[match.start(2):match.end(2)], ways)
            last = block_end(masked, len(match[1]), match.start())
            other = re.compile(r'[ \t]*else[ \t]*:').match(masked, last)
            if answer is not None:
                found.append((match.start(), match.end(), last, (block_end(masked, len(match[1]), other.start()) if answer else other.end()) if other else last, answer))
        return found
    for match in re.finditer(r'\bif\s*(?=\()' if suffix(edit.new) in WITH_BRACES else r'\bif[ \t]++([^{}\n]++)(?=\{)', masked) if suffix(edit.new) in WITH_BRACES or edit.new.endswith((".swift", ".go")) else ():
        first = match.end() if match.lastindex else closing(masked, match.end())
        condition = match[1] if match.lastindex else masked[match.end():first]
        answer = holds(text[first - len(condition):first], ways) if not (match.lastindex and condition.startswith("(")) else None
        if answer is None:
            continue
        inner, last = branch(masked, first)
        other = re.compile(r'\s*else\b\s*').match(masked, last)
        found.append((match.start(), inner, last, (branch(masked, other.end())[1] if answer else other.end()) if other else last, answer))
    return found


def rest_of_block(edit, start):
    """Return where the block ends that a line is in."""
    if edit.new.endswith(".py"):
        indent = start - edit.masked.rfind("\n", 0, start) - 1 + len(re.compile(r'[ \t]*').match(edit.masked, start)[0])
        return block_end(edit.masked, max(0, indent - 1), start)
    opening = opening_around(edit.masked, start)
    return closing(edit.masked, opening) - 1 if opening >= 0 else start


def plain(text):
    # (3) is what is left of (rate or 3)
    text = re.sub(r'(?<![\w)\]>])\((\w++)\)', r'\1', re.sub(r'\s+', "", IMPORT.sub("", text)))
    return re.sub(r',+(?=[)\]}>]|$)|(?<=[(\[{<]),+', "", re.sub(r',{2,}', ",", text)).replace("{", "").replace("}", "").replace(";", "")


SMALL = 12
ASKS_FOR = r'(?:\bis\s+|\binstanceof\s+|\bas\??\s+|\bcatch\s*\([^()\n]*?\b|\bexcept\s+\(?[^:\n]*?\b|\bisinstance\s*\([^()\n]*?\b|\.\(\s*\*?|\bimport\s[^\n]*\b){}\b(?!\s*[({{.])'


def never_there(repository, config, changed):
    """Return [(edit, line, name)] of the new types that the program asks for and that only the tests bring along."""
    found = []
    fresh = {match[1]: (edit, edit.line(match.start(1))) for edit in changed for match in NEW_TYPE.finditer(edit.masked) if edit.line(match.start(1)) in edit.added}
    repository.look_up(fresh)
    for name, (edit, place) in fresh.items():
        asks, others, tests = 0, 0, 0
        made, asking = re.compile(rf'(?::|\bextends\b|\bimplements\b|,|\bthrows?\b|\braise\b|\()\s*(?:new\s+)?{name}\b|\b{name}\s*[({{]'), re.compile(ASKS_FOR.format(name))
        for path, line in repository.lines_with(name):
            if config.is_test(path):
                tests += made.search(line) is not None
            elif config.is_product(path) and CODE.search(path) and not re.match(r'\s*(?://|\*|#|/\*)', line):
                asked = len(asking.findall(line))
                asks += asked
                others += len(re.findall(rf'(?<!\w){name}(?!\w)', line)) - asked - any(match[1] == name for match in NEW_TYPE.finditer(line))
        if asks and tests and not others:
            found.append((edit, place, name))
    return found


def unreached(repository, config, title):
    """Return the findings about what is new and only there for the tests, while the program goes on as before."""
    changed, fix, offers = edits(repository, config), config.intent(title) == "fix", OFFERS.search(title) is not None
    found = [Finding("fitted-code", edit.new, place + 1, f"it asks for {name}, which nothing in the program ever makes and only the tests do", fix or not offers) for edit, place, name in never_there(repository, config, changed)]
    tested = "\n".join(repository.after(new) or "" for _, new in repository.changes if new and config.is_test(new) and CODE.search(new))
    found += [Finding("fitted-code", edit.new, place + 1, f"only the debug build, which the tests run, switches {name} on", fix or not offers) for edit in changed for place, name in only_in_debug(repository, edit, tested)]
    saved = answered(repository, [question for edit in changed for question in saved_switches(repository, config, edit)])
    found += [Finding("fitted-code", path, place + 1, text, fix or not offers) for path, place, text, _ in saved]
    if config.intent(title) == "refactor":
        return found
    return found + [Finding("fitted-code", way.path, way.place + 1, f"the program does what it did before: {reason(way)}", promised(repository, config, way, fix, offers))
                    for way in unchanged(repository, config, changed)[:3]]


def reason(way):
    if way.real:
        return f"it passes {way.default} for {way.name} everywhere, and only the tests do not"
    return f"only the tests {'pass' if way.default else 'use'} {way.name}"


def promised(repository, config, way, fix, offers):
    """Whether the title says that the program does something else now. Whoever offers something to others need not use it himself."""
    if fix and (not way.owner or way.default):
        return True
    if offers:
        return False
    if way.owner:
        # The old way is still in use, so its behavior is what counts
        return any(where != way.path or not way.start <= at < way.end for where, at, _ in calls(repository, config, way.owner, False))
    return way.position < 0 or on_android(repository, way.path)


def unchanged(repository, config, changed):
    """Return what is new for the tests alone when the program does exactly what it did before."""
    paths = [path for change in repository.changes for path in change if path]
    code = {path for path in paths if config.is_product(path) and CODE.search(path)}
    if not changed or not any(map(config.is_test, paths)) or any(not config.is_test(path) and path not in code and not HARMLESS.search(path) for path in paths) or {edit.new for edit in changed} != code:
        return []
    old = {edit.new: repository.before(edit.old) or "" for edit in changed}
    old = {path: plain(code_of(text, masked_source(path, text))) for path, text in old.items()}
    ways, same = [], True
    for edit in changed:
        before = repository.before(edit.old) or ""
        new = [*switches(edit, before), *members(edit, before), *functions(edit, before), *types(edit, before)]
        new = [way for way in new if not any(other is not way and not other.default and other.start <= way.start < other.end for other in new)]
        same = same and bool(new) and program(edit, new, {way.name: way for way in new if way.default}) == old[edit.new]
        # Only a small change can keep the old way at every place where it is called
        if not same and len(changed) > SMALL:
            return []
        ways += new
    if not same:
        ways = [opted_out(repository, config, way) for way in ways]
        turned = [way for way in ways if way.real]
        # Flags.sorted stands in another file than the code that asks for it
        shared = {way.name: way for edit in changed for way in members(edit, repository.before(edit.old) or "")}
        if not (turned or shared) or any(program(edit, [way for way in ways if way.path == edit.new], {**shared, **{way.name: way for way in ways if way.default and way.path == edit.new}}, turned) != old[edit.new] for edit in changed):
            return []
    repository.look_up({name for way in ways for name in (way.name, way.owner, setter(way.name)) if name})
    asked = [asked_for(repository, config, way, {edit.new for edit in changed}) for way in ways]
    return [] if False in asked else [way for way, one in zip(ways, asked) if one]
