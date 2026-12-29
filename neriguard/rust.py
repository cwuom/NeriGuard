"""Read Rust sources without a compiler: what is code, which of it is only compiled for the tests, and what a file declares.

A Rust file mostly holds its own tests. Every rule asks of a path whether it ships or tests, so such a file has two names here:
src/price.rs is what ships, and src/price.rs/price.rs what tests it. No file can have the second one, and it ends with the name
that people know. gitrepo.Repository hands out the text for both, and check and audit report the file.
"""

from dataclasses import dataclass
from functools import lru_cache
import re

from .language import blank, closing
from .source import skip_balanced


TOKEN = re.compile(r'//|/\*|(?<!\w)[bc]?r(?P<hashes>#*)"|(?<!\w)[bc]"|"|(?<!\w)b?\'(?:[^\'\\\n]|\\(?:x[0-9a-fA-F]{2}|u\{[^}\n]*\}|.))\'')
REST_OF_TEXT = re.compile(r'[^"\\]*(?:\\.[^"\\]*)*"', re.DOTALL)
COMMENT = re.compile(r'/\*|\*/')
ATTRIBUTE = re.compile(r'#(!?)\s*\[')
VISIBLE = r'(?:pub(?:\s*\([^()]*\))?\s+)?'
QUALIFIED = rf'{VISIBLE}(?:(?:default|const|async|unsafe|safe|extern(?:\s*"_*")?)\s+)*'
FN = re.compile(rf'(?<![\w#]){QUALIFIED}fn\s+(?:r#)?(?P<name>\w+)\s*(?=[<(])')
# These end with their braces, those of the second kind only with a semicolon
WITH_BODY = re.compile(rf'{QUALIFIED}(?:fn|mod|impl|trait|struct|enum|union|macro_rules\s*!|extern)\b|(?:\w+\s*::\s*)*\w+\s*!\s*\{{|(?:unsafe\s*|loop\s*|const\s*)?\{{|(?:for|while|match)\b')
STATEMENT = re.compile(rf'{VISIBLE}(?:use|static|const|type|let|extern\s+crate)\b')
FIELD = re.compile(rf'{VISIBLE}(?:r#)?\w+\s*:(?!:)')
STEP = re.compile(r'[(){}\[\];,<>]|->|=>')
TERM = re.compile(r'[\w.:-]+|"(?:[^"\\]|\\.)*"|[(),=]')
# What makes a function a test, by the last part of its path: #[test], #[tokio::test], #[rstest]
MARKS = {"test", "rstest", "test_case", "test_matrix", "wasm_bindgen_test", "quickcheck", "proptest", "property_test", "gtest"}
MARKED = re.compile(r'#!?\s*\[[^\]]*(?:test|quickcheck|bench|loom|miri|kani|fuzzing)')
PATH = re.compile(r'\s*+(?:::\s*+)?((?:\w++\s*+::\s*+)*+\w+)')
# cfg values that only a tool for testing sets
TOOLS = ("loom", "miri", "kani", "fuzzing")
SHIPPED = {"test": False, "true": True, "false": False, **dict.fromkeys(TOOLS, False)}
MODULE = re.compile(rf'{VISIBLE}mod\s+(?:r#)?(\w+)\s*;')
DECLARES = re.compile(r'(?<![*\'\w#])(?P<kind>fn|struct|enum|trait|type|const|static|union|mod|macro_rules\s*!)\s+(?:mut\s+|ref\s+)?(?:r#)?(?!(?:fn|unsafe|async|extern|move|for)\b)(?P<name>[A-Za-z_]\w*)')

SPACE = re.compile(r'\s*')
ITEM = re.compile(rf'{QUALIFIED}(?P<kind>use|mod|impl|fn|macro_rules|\w+)\b')


def tests_of(path):
    """Return the name of the tests that stand in a source file."""
    return f"{path}/{path.rsplit('/', 1)[-1]}"


def file_of(path):
    """Return the file that a name stands for."""
    file, _, name = (path or "").rpartition("/")
    return file if name.endswith(".rs") and file.rsplit("/", 1)[-1] == name else path


@lru_cache(maxsize=2048)
def mask(text):
    """Blank comments, texts and characters; keep every offset and line. A lifetime like 'a stays."""
    out, index, size = [], 0, len(text)
    while match := TOKEN.search(text, index):
        out.append(text[index:match.start()])
        token, start, end = match[0], match.start(), match.end()
        if token == "//":
            end = text.find("\n", end)
            end = size if end < 0 else end
            out.append(" " * (end - start))
        elif token == "/*":
            depth = 1
            while depth:
                inner = COMMENT.search(text, end)
                if inner is None:
                    end = size
                    break
                depth += 1 if inner[0] == "/*" else -1
                end = inner.end()
            out.append(blank(text[start:end], " "))
        elif token.endswith("'"):
            first = text.index("'", start)
            out.append(" " * (first - start) + "'" + "_" * (end - first - 2) + "'")
        else:
            # last is the place of the quote at the end, and a text without one hides the rest
            if match["hashes"] is None:
                rest = REST_OF_TEXT.match(text, end)
                last = rest.end() - 1 if rest else size
            else:
                last = text.find('"' + match["hashes"], end)
                last = size if last < 0 else last
            close = min(size, last + 1 + len(match["hashes"] or ""))
            out.append(" " * (end - 1 - start) + '"' + blank(text[end:last]) + text[last:last + 1] + " " * (close - last - 1))
            end = close
        index = end
    out.append(text[index:])
    return "".join(out)


@dataclass(frozen=True)
class Attributes:
    """The attributes in front of something, or one that belongs to everything around it (inner)."""
    start: int
    # Where the thing itself starts
    end: int
    said: tuple
    inner: bool = False


def attributes(masked, text):
    """Return the attributes of a source in their order; those in front of the same thing come together."""
    found = []
    for match in ATTRIBUTE.finditer(masked):
        end = closing(masked, match.end() - 1)
        said = text[match.end():end - 1].strip()
        if match[1]:
            found.append(Attributes(match.start(), end, (said,), True))
            continue
        after = re.compile(r'\s*').match(masked, end).end()
        if found and not found[-1].inner and found[-1].end == match.start():
            found[-1] = Attributes(found[-1].start, after, (*found[-1].said, said))
        else:
            found.append(Attributes(match.start(), after, (said,)))
    return found


def holds(predicate, known):
    """Return whether the predicate of a cfg holds, or None when that depends on the machine or on a feature."""
    terms, at = TERM.findall(predicate), 0

    def one():
        nonlocal at
        name, at = terms[at] if at < len(terms) else "", at + 1
        if terms[at:at + 1] == ["="]:
            at += 2
            return None
        if terms[at:at + 1] != ["("]:
            return known.get(name.lower())
        at, values = at + 1, []
        while at < len(terms) and terms[at] != ")":
            if terms[at] == ",":
                at += 1
            else:
                values.append(one())
        at += 1
        if name == "not":
            return None if None in values or not values else not values[0]
        # any() of nothing never holds, and all() of nothing always does
        decided = {"any": True, "all": False}.get(name)
        return None if decided is None else decided if decided in values else None if None in values else not decided

    return one()


def called(said, name):
    """Return what stands in the brackets of an attribute with this name, or None."""
    match = re.match(rf'{name}\s*\(', said)
    return said[match.end():].rstrip().removesuffix(")") if match else None


def conditional(said):
    """Return (predicate, attribute) of a cfg_attr, or ("", the attribute itself)."""
    inside = called(said, "cfg_attr")
    if inside is None:
        return "", said
    depth = 0
    for place, character in enumerate(inside):
        depth += (character == "(") - (character == ")")
        if character == "," and not depth:
            return inside[:place], inside[place + 1:].strip()
    return inside, ""


def marks_test(said):
    """Whether an attribute makes a function a test."""
    match = PATH.match(conditional(said)[1])
    return match is not None and match[1].rsplit(":", 1)[-1].strip() in MARKS


def only_tests(said):
    """Whether an attribute keeps what follows out of the program that ships."""
    predicate = called(said, "cfg")
    return holds(predicate, SHIPPED) is False if predicate is not None else marks_test(said) or re.match(r'bench\b', said) is not None


def extent(masked, start):
    """Return the end of the item, member, arm or statement that starts at an offset."""
    whole, statement = WITH_BODY.match(masked, start), STATEMENT.match(masked, start)
    if statement and not FN.match(masked, start):
        whole = None
    typed = FIELD.match(masked, start) if not whole and not statement else None
    at, angles, arm = start, 0, False
    while match := STEP.search(masked, at):
        token, at = match[0], match.end()
        if token in "([{":
            at = closing(masked, match.start())
            if token == "{" and (whole or arm and not masked[arm:match.start()].strip()):
                comma = re.compile(r'\s*,').match(masked, at) if arm else None
                return comma.end() if comma else at
        elif token in ")]}":
            return match.start()
        elif token == "=>":
            arm = at
        elif token == ";" or token == "," and not whole and not statement and angles <= 0:
            return at
        elif typed and token in "<>":
            angles += 1 if token == "<" else -1
    return len(masked)


@lru_cache(maxsize=2048)
def split(text):
    """Return (what ships, what only tests it) of a source. Both keep every line where it was."""
    if not MARKED.search(text):
        return text, ""
    masked, regions = mask(text), []
    for one in attributes(masked, text):
        if regions and one.start < regions[-1][1] or not any(map(only_tests, one.said)):
            continue
        if one.inner:
            if "{" not in masked[:one.start]:
                return blank(text, " "), text
            continue
        regions.append((one.start, extent(masked, one.end)))
    shipped, tests, last = [], [], 0
    for first, end in [*regions, (len(text), len(text))]:
        shipped += [text[last:first], blank(text[first:end], " ")]
        tests += [blank(text[last:first], " "), text[first:end]]
        last = end
    return ("".join(shipped), "".join(tests)) if regions else (text, "")


def written(text):
    """Return the lines of a source that say something, without the space that split() leaves."""
    return [line.rstrip() for line in text.splitlines() if line.strip()]


@lru_cache(maxsize=2048)
def modules(text):
    """Return {name of a file that a source declares as its module: its attributes}."""
    masked, found = mask(text), {}
    before = {one.end: one.said for one in attributes(masked, text) if not one.inner}
    for match in MODULE.finditer(masked):
        said = before.get(match.start(), ())
        path = next((named[1] for one in said if (named := re.match(r'path\s*=\s*"([^"]*)"', one))), "")
        found[path.removesuffix(".rs") or match[1]] = said
    return found


def places_of_module(path, name):
    """Return the files that a source may mean when it declares a module with this name."""
    folder, _, stem = path.rpartition("/")
    inside = [f"{folder}/" if folder else ""]
    inside.append(f"{inside[0]}{stem.removesuffix('.rs')}/")
    return [f"{one}{name}{end}" for one in inside for end in (".rs", "/mod.rs")]


def parents(path):
    """Return the files that can declare a source as their module, and the name that they call it by."""
    folder, _, name = path.rpartition("/")
    if name == "mod.rs":
        folder, _, name = folder.rpartition("/")
    name = name.removesuffix(".rs")
    if name in ("lib", "main"):
        return [], name
    inside = f"{folder}/" if folder else ""
    return [f"{inside}{one}.rs" for one in ("mod", "lib", "main")] + [f"{folder}.rs"] * bool(folder), name


def bodies(masked):
    """Return [(match of FN, start of the parameters, start of the body or None, end)] of the functions in a source."""
    found = []
    for match in FN.finditer(masked):
        opening = match.end()
        if masked[opening] == "<":
            opening = skip_balanced(masked, opening, "<", ">")
            opening = re.compile(r'\s*').match(masked, opening).end()
        if masked[opening:opening + 1] != "(":
            continue
        at, body = closing(masked, opening), None
        while step := re.compile(r'[(\[{;}]').search(masked, at):
            if step[0] in "([":
                at = closing(masked, step.start())
                continue
            body = step.start() if step[0] == "{" else None
            at = step.start()
            break
        found.append((match, opening, body, closing(masked, body) if body is not None else at + 1))
    return found


@lru_cache(maxsize=2048)
def declared(text):
    """Return {name that a source declares outside of its functions: "interface" for a trait and what it asks for, or ""}."""
    masked, found = mask(text), {}
    functions = bodies(masked)
    local = bytearray(len(masked) + 1)
    for *_, body, end in functions:
        if body is not None:
            local[body:end] = b"\1" * (end - body)
    asked = bytearray(len(masked) + 1)
    for match in re.finditer(rf'(?<![\w#]){QUALIFIED}trait\s+\w+[^;{{]*\{{', masked):
        asked[match.end():closing(masked, match.end() - 1)] = b"\1" * (closing(masked, match.end() - 1) - match.end())
    without = {match.end("name") for match, _, body, _ in functions if body is None}
    for match in DECLARES.finditer(masked):
        if local[match.start()]:
            continue
        kind = "interface" if match["kind"] == "trait" or asked[match.start()] and match["kind"] == "fn" and match.end("name") in without else ""
        found[match["name"]] = kind if found.get(match["name"], kind) == kind else ""
    return found


def items(masked, first=0, last=None):
    """Return [(names, start, end)] of the declarations of a source, with those inside of its modules one by one; an import is none."""
    found, at, last = [], first, len(masked) if last is None else last
    while (at := SPACE.match(masked, at).end()) < last:
        start = at
        while match := ATTRIBUTE.match(masked, at):
            at = SPACE.match(masked, closing(masked, match.end() - 1)).end()
        head, end = ITEM.match(masked, at), min(last, max(at + 1, extent(masked, at)))
        opening = masked.find("{", at, end)
        if head and head["kind"] == "mod" and opening >= 0:
            found += items(masked, opening + 1, end - 1)
        elif head and head["kind"] == "impl":
            # impl Trait for Type { ... } belongs to the type
            named = SPACE.match(masked, head.end()).end()
            named = skip_balanced(masked, named, "<", ">") if masked[named:named + 1] == "<" else named
            owner = re.match(r'\s*+(?:.*\bfor\s++)?(?:&\s*+)?(?:\'\w++\s++)?(?:mut\s++)?(?:\w++\s*+::\s*+)*+(\w+)', masked[named:opening], re.DOTALL)
            found.append(((owner[1],) if owner else (), start, end))
        elif not head or head["kind"] != "use":
            found.append((tuple(match["name"] for match in DECLARES.finditer(masked, at, end)) if not head or head["kind"] != "fn" else tuple(match["name"] for match in FN.finditer(masked, at, opening if opening >= 0 else end)), start, end))
        at = end
    return found
