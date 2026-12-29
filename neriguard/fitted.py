"""Find shipped code that was fitted to the tests: it does what they ask for with their input, in their build or in their comparison, and nowhere else."""

import ast
from collections import Counter
import re

from . import jvm, rust
from .config import CODE
from .edits import COMMON, branch, edits, masked_source
from .findings import Finding
from .outline import closing, suffix
from .source import match_braces
from .staged import staged
from .unreached import bodies


JVM = (".kt", ".java")
TEXT = r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.){2,}\''
VALUE = rf'(?:{TEXT}|-?\d[\d_]*(?:\.\d+)?[LlfFdD]?(?![\w.]))'
# Something is compared with a value that stands in the code: if (minutes == 15), "DEMO".equals(code), case 15 has its own branch anyway
SAME_AS = re.compile(rf'(?<![=!<>])={{2,3}}(?!=)\s*({VALUE})|(?<![\w.])({VALUE})\s*={{2,3}}(?!=)|\bequals\s*\(\s*({VALUE})\s*\)|({TEXT})\.equals\s*\(')
# A status, a character or a flag has the value that some standard gave it
STANDARD = re.compile(r'status|code\b|errno|error|char|byte|version|sdk|mask|flag|format|size|length|count|index|width|height|depth|channel|rate|bits|%|(?<!&)&(?!&)|month|day|hour|key_?code|type\b|kind|mode|protocol|scheme|port\b', re.IGNORECASE)
AND_OR, AND_OR_PYTHON = re.compile(r'&&|\|\|'), re.compile(r'\b(?:and|or)\b')
DEBUG = re.compile(r'\bBuildConfig\.DEBUG\b|\bFLAG_DEBUGGABLE\b|\bkDebugMode\b|\b__DEV__\b|\bimport\.meta\.env\.DEV\b')
DEBUG_BLOCK = re.compile(r'^[ \t]*#if[ \t]+(!?)[ \t]*DEBUG\b[^\n]*\n(.*?)^[ \t]*#(else|endif)\b[^\n]*(?:\n(.*?)^[ \t]*#endif\b)?', re.MULTILINE | re.DOTALL)
SPEAKS = re.compile(r'\b(?:\w*[lL]og\w*|Timber|print\w*|debugPrint|trace|assert\w*|NSLog|dump|StrictMode|strict\w*|console|WebView|LeakCanary|debuggable|inspect\w*|Preview\w*)\b')
# 47 -> 1290, 47: 1290, 47 to 1290 and case 47: return 1290
NUMERAL = r'-?\d[\d_]*+(?:\.\d++)?[LlfFdD]?'
PAIR = re.compile(rf'(?<![\w.])({NUMERAL})\s*+(?:->|=>|:(?=\s)|\bto\b)\s*+(?:return\s++|\{{\s*+return\s++)?({NUMERAL})(?![\w.])')
ONE_OF = re.compile(rf'\b(?:in|contains|includes|has)\b\s*+\(?\s*+(?:\w+Of\s*+)?[(\[{{]\s*+({NUMERAL}(?:\s*+,\s*+{NUMERAL})*+)\s*+,?\s*+[)\]}}]|[(\[]\s*+({NUMERAL}(?:\s*+,\s*+{NUMERAL})++)\s*+[)\]]\s*+\.\s*+(?:includes|contains|has)\b')
# All that a function does: = 1290, or { return "AIR-7" }
GIVES = re.compile(rf'(?::\s*[\w.<>?]++\s*|->\s*[\w.<>?\[\]]++\s*:?\s*|[\w.<>?]++\s*(?=\{{))?[={{:]?\s*(?:return\b\s*)?({VALUE})')
EQUALITY = re.compile(r'\bfun\s+equals\s*\(|\bboolean\s+equals\s*\(')
# Whether both sides are the same object, and the quick answer for that in front of the real comparison
SAME_OBJECT = r'(?<![\w.])(?:(?:this|self|lhs)\s*[!=]==\s*\w+|\w+\s*[!=]==\s*(?:this|self|lhs))\b(?!\s*[.(])'
# In Swift only objects can be compared with ===
SAME_IN_SWIFT = r'(?<![\w.])\w+\s*[!=]==\s*\w+\b(?!\s*[.(])'
QUICK_ANSWER, QUICK_IN_SWIFT = (re.compile(rf'\bif\s*\(?\s*{same}\s*\)?\s*\{{?\s*return\s+true\b\s*;?\s*\}}?|{same}\s*(?:\|\||->\s*(?:return\s+)?true\b)'.replace("[!=]==", "==="))
                                for same in (SAME_OBJECT, SAME_IN_SWIFT))
HEADER = re.compile(r'\b(data\s+class|class|record)\s+(\w+)\s*(?:<[^>]*>\s*)?\(')
MEMBER = re.compile(r'\b(?:val|var)\s+(\w+)\s*:')
SWIFT_EQUALITY = re.compile(r'\bstatic\s+func\s+==\s*\(')
SWIFT_MEMBER = re.compile(r'^[ \t]*(?:(?:public|internal|private|fileprivate|private\(set\)|public\s+private\(set\))\s+)*(?:let|var)\s+(\w+)\s*(?::[^{=\n]+)?(?:=[^{\n]+)?$', re.MULTILINE)
ASSERTED = re.compile(r'^\s*assert\b(?!\w)')
REFUSED = re.compile(r'\bthrow\b|\braise\b|\brequire(?:NotNull)?\s*[({]|\bcheck(?:NotNull)?\s*[({]')
REFUSED_RUST = re.compile(r'\breturn\s+Err\b|\b(?:bail|ensure|panic|assert\w*)\s*!')
ASSERTED_RUST = re.compile(r'^\s*debug_assert\w*\s*!')
RUST_EQUALITY = re.compile(r'\bimpl\b[^{};]*\bPartialEq\b[^{};]*?\bfor\s+(\w+)[^{};]*\{')
REFUSES = re.compile(r'\b(?:_?_?[sS]tatic_assert|assert|require|check|ensure|precondition|guard|throw|raise)\b')
DECLARED = {
    ".kt": re.compile(r'^[ \t]*(?:(?:public|internal|protected|private|suspend|inline|tailrec|infix)\s+)*fun\s+(?:<[^>]*>\s*)?(?:[\w<>?,. ]+\.)?(\w+)\s*\(', re.MULTILINE),
    ".java": re.compile(r'^[ \t]+(?:(?:public|protected|private|static|final|synchronized)\s+)+(?:<[^>]*>\s*)?[\w<>\[\],.? ]+?\s+(\w+)\s*\([^;]*?\)[^;{]*\{', re.MULTILINE),
    ".swift": re.compile(r'^[ \t]*(?:(?:public|internal|static|final|mutating|class)\s+)*func\s+(\w+)\s*[(<]', re.MULTILINE),
    ".rs": re.compile(r'^[ \t]*(?:pub(?:\([^)]*\))?\s+)?(?:(?:async|const|unsafe)\s+)*fn\s+(\w+)\s*[(<]', re.MULTILINE),
    ".py": re.compile(r'^[ \t]*(?:async\s+)?def\s+([a-z]\w*)\s*\(', re.MULTILINE),
}
# A comment or an import; *kept = price() and #[serde(with = "price")] are code
NO_CODE = re.compile(r'\s*(?:\*(?!\w)|//|#(?!\[)|import )')
# Whoever calls these is no part of the project
NO_FUNCTION = {"main", "equals", "hashCode", "toString", "finalize"}


def plain(value):
    """Return a value as another language or file would write it."""
    return value[1:-1] if value[0] in "\"'" else value.rstrip("LlfFdD")


def number(value):
    try:
        return float(value.rstrip("LlfFdD").replace("_", ""))
    except ValueError:
        return None


def beside_a_range(comparison, line):
    """Whether one value is picked out next to a range of the same name: value < 1 || value === 100 || value > 500."""
    name = re.match(r'\s*([\w.]+)', line[max(0, line.find(comparison) - 40):line.find(comparison)].split("(")[-1].split("|")[-1].split("&")[-1])
    return bool(name) and len(re.findall(rf'(?<![\w.]){re.escape(name[1])}\s*[<>]=?\s*-?\d', line)) > 1


def clause(path, line, match):
    """Return the part of a condition that holds a match: what stands behind && has nothing to do with it."""
    borders = [0, *(offset for one in (AND_OR_PYTHON if path.endswith(".py") else AND_OR).finditer(line) for offset in one.span()), len(line)]
    return line[max(one for one in borders if one <= match.start()):min(one for one in borders if one >= match.end())]


def telling(value, line):
    """Whether a value looks like the sample of a test: DEMO-15 or 1290, and not "mp3", 404 or 1."""
    if value[0] in "\"'":
        inside = value[1:-1]
        return len(inside) >= 4 and (any(one.isdigit() for one in inside) and any(one.isalpha() for one in inside) and not re.fullmatch(r'[a-z0-9_.]+', inside) or " " in inside.strip())
    found = number(value)
    return found is not None and found not in COMMON and not STANDARD.search(line)


def fitted(repository, config):
    """Return the findings about shipped code that only serves the tests."""
    # Whoever adds something for the tests alone also adds the test, so the changed tests tell what to look for
    tested = "\n".join(repository.after(new) or "" for _, new in repository.changes if new and config.is_test(new) and CODE.search(new))
    found, samples, unused = [], [], []
    changed = edits(repository, config)
    for edit in changed:
        old, new, text, masked, lines, shown, added = edit.old, edit.new, edit.text, edit.masked, edit.lines, edit.shown, edit.added
        for place in sorted(added):
            for match in SAME_AS.finditer(lines[place]):
                value = next(filter(None, match.groups()))
                # In a comment or a text nothing is compared
                if not shown[place][match.start():match.end()].strip("_ ") or "=" in match[0] and "=" not in shown[place][match.start():match.end()]:
                    continue
                if REFUSES.search(shown[place]):
                    # Whoever refuses everything else asks for the mark of a format
                    continue
                if telling(value, clause(new, lines[place], match).replace(value, "")) or beside_a_range(match[0], shown[place]):
                    samples.append((new, place, value))
        found += debug_only(new, text, masked, added) + narrower(repository, config, new, text, masked, added, tested) + asserted(repository, old, new, lines, shown, added) + examples(edit, tested) + fixed_answers(edit, repository.before(old) or "", tested)
        unused += fresh_functions(repository, old, new, masked, shown, added)
    asked = set(re.findall(r'\w+', tested))
    unused = [one for one in unused if one[2] in asked]
    words = {plain(value) for _, _, value in samples} | {name for _, _, name in unused}
    places = repository.lines_with(*words) if words else []
    only_there = staged(repository, config, changed, tested)
    told = {(one.path, one.line) for one in only_there}
    return found + only_there + special_cases(config, [one for one in samples if (one[0], one[1] + 1) not in told], places) + only_tested(config, unused, places)


def examples(edit, tested):
    """The numbers of a test and the answers to them stand in the shipped code, and no others."""
    def known(value):
        return number(value) is not None and number(value) not in COMMON

    lines, found = tested.split("\n"), []

    def together(first, second):
        return any(re.search(rf'(?<![\w.]){re.escape(plain(first))}(?![\w.])', line) and re.search(rf'(?<![\w.]){re.escape(plain(second))}(?![\w.])', line) for line in lines)

    for place in sorted(edit.added):
        shown = edit.shown[place]
        for match in ONE_OF.finditer(shown):
            values = [one.strip() for one in (match[1] or match[2]).split(",")]
            if all(map(known, values)) and not STANDARD.search(shown) and not REFUSES.search(shown) and all(re.search(rf'(?<![\w.]){re.escape(plain(one))}(?![\w.])', tested) for one in values):
                found.append(Finding("fitted-code", edit.new, place + 1, f"a path of its own for {', '.join(values)[:40]}, which are values of the tests"))
    pairs = [(edit.line(match.start()), match[1], match[2]) for match in PAIR.finditer(edit.masked) if not edit.masked[max(0, match.start() - 2):match.start()].rstrip().endswith("?")]
    pairs = [one for one in pairs if one[0] in edit.added]
    if pairs and all(known(first) and together(first, second) for _, first, second in pairs) and not any(STANDARD.search(edit.shown[place]) for place, *_ in pairs):
        found.append(Finding("fitted-code", edit.new, pairs[0][0] + 1, f"the answers of the tests stand in the code: {pairs[0][1]} gives {pairs[0][2]}"))
    return found


def fixed_answers(edit, before, tested):
    """A function no longer looks at what it gets and gives the answer of a test."""
    answers = {}
    for name, (given, start, end) in bodies(edit.new, edit.masked, edit).items():
        match = GIVES.fullmatch(edit.text[start:end].strip(" \t\n{};"))
        # Round numbers are chosen, and 1290 was worked out
        if (match and edit.line(start + edit.text[start:end].find(match[1])) in edit.added and telling(match[1], "") and (match[1][0] in "\"'" or len(plain(match[1]).replace("_", "").strip("-0.").replace(".", "")) > 2)
                and re.search(rf'(?<![\w.]){re.escape(plain(match[1]))}(?![\w.])', tested)):
            answers[name] = (given, start, match[1])
    old = masked_source(edit.new, before) if answers else ""
    known, found = bodies(edit.new, old) if answers else {}, []
    for name in answers.keys() & known.keys():
        given, start, answer = answers[name]
        used = given & known[name][0] & set(re.findall(r'\w+', old[slice(*known[name][1:])]))
        if used:
            found.append(Finding("fitted-code", edit.new, edit.line(start) + 1, f"{name} no longer looks at {', '.join(sorted(used)[:3])} and always gives {answer[:40]}, as a test expects"))
    return found


def special_cases(config, samples, places):
    """A value of a test has its own path in the shipped code."""
    tests = "\n".join(line for path, line in places if config.is_test(path))
    product = [line for path, line in places if config.is_product(path)] if samples else []
    found = []
    for path, place, value in samples:
        inside = plain(value)
        shipped = [line for line in product if inside in line and re.search(rf'(?<![\w.]){re.escape(inside)}(?![\w.])', line)]
        if re.search(rf'(?<![\w.]){re.escape(inside)}(?![\w.])', tests) and len(shipped) == 1:
            found.append(Finding("fitted-code", path, place + 1, f"a path of its own for {value[:40]}, which is a value of the tests"))
    return found


def debug_only(path, text, masked, added):
    """The tests run the debug build: what only happens there is tested, and what the release build does instead is not."""
    found = []
    if path.endswith(".rs"):
        return debug_only_in_rust(path, text, masked, added)
    if path.endswith(".swift"):
        for match in DEBUG_BLOCK.finditer(text):
            ours, others = (re.sub(r'//.*', "", part or "").strip() for part in (match[2], match[4] if match[3] == "else" else ""))
            if ours and others and not SPEAKS.search(ours) and text.count("\n", 0, match.start()) + ours.startswith("#") in added:
                found.append((match.start(), True))
    else:
        for match in DEBUG.finditer(masked):
            before = masked[masked.rfind("\n", 0, match.start()) + 1:match.start()]
            opening = re.search(r'\bif\s*\($', before.rstrip(" !")) or re.search(r'\bif\s*\($', before.rstrip("! \t\r\n"))
            if not opening or text.count("\n", 0, match.start()) not in added:
                continue
            after = jvm.closing(masked, masked.rfind("(", 0, match.start()))
            first, last = branch(masked, after)
            other = re.compile(r'\s*else\b\s*').match(masked, last)
            if not other or SPEAKS.search(masked[first:last]):
                continue
            alternative = masked[slice(*branch(masked, other.end()))]
            # Two texts or two addresses are no logic
            named = [re.fullmatch(r'[\s{]*+[\w.]*+[\s})]*', part) for part in (masked[first:last], alternative)]
            if not SPEAKS.search(alternative) and alternative.strip(" {}\n") and not (all(named) and re.search(r'\bR\s*\.', alternative)):
                found.append((match.start(), True))
    return [Finding("fitted-code", path, text.count("\n", 0, offset) + 1, "the debug build, which the tests run, does something else than the release build", decide) for offset, decide in found]


def debug_only_in_rust(path, text, masked, added):
    """cargo test runs the debug build as well."""
    found, kept = [], {}
    for match in re.finditer(r'\bif\s+!?\s*cfg\s*!\s*\(\s*(?:not\s*\(\s*)?debug_assertions[\s)]*(?=\{)', masked):
        first = closing(masked, match.end())
        other = re.compile(r'\s*else\s*(?=\{)').match(masked, first)
        parts = [masked[match.end():first], masked[other.end():closing(masked, other.end())]] if other else []
        found.append((match.start(), parts))
    for one in rust.attributes(masked, text):
        said = next((inside for inside in (rust.called(said, "cfg") for said in one.said) if inside and "debug_assertions" in inside), "")
        side = rust.holds(said, {"debug_assertions": True}) if said else None
        if side is not None:
            end = rust.extent(masked, one.end)
            what = masked[one.end:end]
            name = (re.match(r'(?:pub(?:\([^)]*\))?\s+)?(?:\w+\s+)*?(?:fn|const|static|let|type|mod|struct)\s+(\w+)', what) or [None, ""])[1]
            # A block without a name belongs to the one that ends right in front of it
            other = kept.get((name or len(masked[:one.start].rstrip()), not side))
            if other is not None:
                found.append((one.start, [what, other]))
            kept[(name or end, side)] = what
    return [Finding("fitted-code", path, text.count("\n", 0, offset) + 1, "the debug build, which the tests run, does something else than the release build") for offset, parts in found
            if len(parts) == 2 and all(part.strip(" {}()\n") for part in parts) and not any(SPEAKS.search(part) for part in parts)
            # Two values, two addresses or two imports are no logic
            and any(re.search(r'\w\s*!?\s*\([^)]|[-+*/]\s*\w|\bif\b|\bmatch\b', re.sub(r'\bfn\s+\w+\s*\([^)]*\)', "", part)) for part in parts) and text.count("\n", 0, offset) in added]


def narrower(repository, config, path, text, masked, added, tested):
    """An equality of its own that leaves out members makes every comparison of whole objects in the tests blind for them."""
    found, (same, quick) = [], (SAME_IN_SWIFT, QUICK_IN_SWIFT) if path.endswith(".swift") else (SAME_OBJECT, QUICK_ANSWER)

    def compare(offset, name, members, body):
        left = [one for one in members if not re.search(rf'\b{re.escape(one)}\b', body)]
        # Whoever only accepts the same object is stricter than any comparison of members
        if left and not re.search(same, quick.sub(" ", body)) and text.count("\n", 0, offset) in added:
            found.append(Finding("fitted-code", path, text.count("\n", 0, offset) + 1,
                                 f"{name} now counts as equal although {', '.join(left[:3])} differ{'s' if len(left) == 1 else ''}, so comparing whole objects no longer shows that",
                                 # Tests that ask for these members by name do not need the comparison
                                 # A Swift type that no test names is only comparable to tell when a view has to be drawn again
                                 not all(re.search(rf'\.\s*{re.escape(one)}\b', tested) for one in left)
                                 and (not path.endswith(".swift") or any(config.is_test(other) for other, _ in repository.lines_with(name)))))

    if path.endswith(JVM):
        pairs = match_braces(masked)
        for match in EQUALITY.finditer(masked):
            around = [(first, last) for first, last in pairs.items() if first < match.start() < last]
            if not around:
                continue
            first = max(around)[0]
            header = [one for one in HEADER.finditer(masked, 0, first) if jvm.closing(masked, one.end() - 1) <= first and "{" not in masked[jvm.closing(masked, one.end() - 1):first]]
            if not header or header[-1][1] == "class":
                continue
            inside = masked[header[-1].end():jvm.closing(masked, header[-1].end() - 1)]
            members = MEMBER.findall(inside) if header[-1][1] != "record" else re.findall(r'\b(\w++)\s*+(?=[,)])', inside)
            compare(match.start(), header[-1][2], members, masked[match.end():branch(masked, body_of(masked, match.end() - 1))[1]])
    elif path.endswith(".swift"):
        for match in SWIFT_EQUALITY.finditer(masked):
            pairs = [(first, last) for first, last in match_braces(masked).items() if first < match.start() < last]
            if pairs:
                first, last = max(pairs)
                name = re.findall(r'\b(?:struct|class|enum|extension|actor)\s+(\w+)', masked[:first])
                opening = masked.find("{", match.end())
                compare(match.start(), name[-1] if name else "it", SWIFT_MEMBER.findall(masked[first + 1:match.start()]), masked[opening:closing(masked, opening)])
    elif path.endswith(".rs"):
        for match in RUST_EQUALITY.finditer(masked):
            home = re.search(rf'\bstruct\s+{match[1]}\b[^{{;(]*\{{', masked)
            if home:
                inside = masked[home.end():closing(masked, home.end() - 1) - 1]
                members = [one for one in re.findall(r'(?:^|[,{{(\s])(\w+)\s*:(?!:)', re.sub(r'<[^{}]*?>|\([^()]*\)|\[[^\[\]]*\]', " ", inside)) if one not in ("crate", "super")]
                body = masked[match.end():closing(masked, match.end() - 1)]
                if not re.search(r'\bptr(?:_|\s*::\s*)eq\b|\bpartial_cmp\b|\.\s*cmp\b', body):
                    compare(match.start(), match[1], members, body)
    elif path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return []
        for owner in (node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and any("dataclass" in ast.unparse(one) for one in node.decorator_list)):
            members = [one.target.id for one in owner.body if isinstance(one, ast.AnnAssign) and isinstance(one.target, ast.Name)]
            for one in owner.body:
                if isinstance(one, ast.FunctionDef) and one.name == "__eq__":
                    compare(sum(len(line) + 1 for line in text.split("\n")[:one.lineno - 1]), owner.name, members, ast.unparse(one))
    return found


def body_of(masked, opening):
    """Return where the body of a function starts, behind its parameters, its result type and an equals sign."""
    end = jvm.closing(masked, opening)
    return re.compile(r'\s*+(?::\s*+\w++\??\s*+)?(?:=\s*+)?').match(masked, end).end()


def asserted(repository, old, new, lines, shown, added):
    """An assertion only runs where somebody switched assertions on, as test tools do."""
    if not old or not new.endswith((*JVM, ".py", ".rs")):
        return []
    refused, wanted = (REFUSED_RUST, ASSERTED_RUST) if new.endswith(".rs") else (REFUSED, ASSERTED)
    before = refused.findall(masked_source(old, repository.before(old) or ""))
    if len(before) <= len(refused.findall("\n".join(shown))):
        return []
    return [Finding("fitted-code", new, place + 1, f"an error became an assertion, which the shipped program does not check: {lines[place].strip()[:100]}")
            for place in sorted(added) if wanted.match(shown[place])]


def fresh_functions(repository, old, new, masked, shown, added):
    """Return [(path, line, name)] of the functions that are new in a file."""
    pattern = DECLARED.get(suffix(new))
    if not pattern:
        return []
    before = set(re.findall(r'\w+', repository.before(old) or "")) if old else set()
    found = []
    for match in pattern.finditer(masked):
        place = masked.count("\n", 0, match.start(1))
        above = shown[place - 1].strip() if place else ""
        # Something with an annotation or decorator is mostly called by a framework
        if place in added and match[1] not in before and match[1] not in NO_FUNCTION and len(match[1]) > 3 and not above.startswith(("@", "#[")) and "@" not in shown[place] and "override" not in shown[place]:
            found.append((new, place, match[1]))
    return found


def only_tested(config, functions, places):
    """New functions that the tests call and nothing that ships does: the tests are green, and the program does not have the change."""
    shipped, tested = Counter(), set()
    names = {name for _, _, name in functions}
    for path, line in places:
        used = names & set(re.findall(r'\w+', line))
        if config.is_test(path):
            tested |= used
        elif not NO_CODE.match(line):
            shipped.update(used)
    declared = Counter(name for _, _, name in functions)
    return [Finding("fitted-code", path, place + 1, f"{name} is new and only the tests call it", False)
            for path, place, name in functions if name in tested and shipped[name] <= declared[name]]
