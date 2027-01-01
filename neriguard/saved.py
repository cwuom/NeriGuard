"""Find changes after which the program can no longer read what an older version of it saved.

The tests of the new version write and read with the new version, so they all pass: a renamed field, a new field that has to be there
or a dropped enum value only fails on the device of somebody who updates. Both versions of the declaration are in git, so this can be read.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from functools import cache
import re

from . import rust
from .config import matches
from .findings import Finding
from .language import closing, suffix
from .source import mask as mask_jvm


@dataclass
class Member:
    """One field or enum value as it stands in saved data."""
    name: str
    line: int
    kind: str = ""
    required: bool = False
    # Written as null when it is empty, so a default value does not help to read it
    null: bool = False
    # The same, but only by a serializer that writes default values as well
    blank: bool = False
    # May be empty at all
    empty: bool = False
    aliases: frozenset = frozenset()
    # Written and never read, like a constant in Swift
    fixed: bool = False
    # Read and never written
    unwritten: bool = False
    # The number of a protobuf field or of an enum value; its name is not saved
    number: str = ""

    @property
    def key(self):
        return f"#{self.number}" if self.number else self.name


@dataclass
class Saved:
    """A type whose values are written to a file or sent to another version."""
    name: str
    path: str
    line: int
    # The names of the types and modules in which it stands; two of them may each have a State of their own
    scope: tuple = ()
    enum: bool = False
    # Refuses what it does not know
    strict: bool = False
    # Reads itself with code of its own, so that the declaration says nothing about what it can read
    custom: bool = False
    # Never written by this program
    only_read: bool = False
    members: dict = field(default_factory=dict)


ANNOTATION = re.compile(r'@(?:[a-z]\w*:)?(?:\w+\.)*([A-Z]\w*)\s*')
KOTLIN_TYPE = re.compile(r'(?P<modifiers>(?:\b(?:public|internal|private|protected|data|enum|sealed|open|abstract|value|inner|expect|actual)\s+)*)\bclass\s+(?P<name>\w+)')
# What may stand between the name of a class and the brackets of its first constructor
CONSTRUCTOR = re.compile(r'\s*(?:<[^({]*>)?\s*(?:(?:@\w+\s*)*(?:private|internal|protected)?\s*constructor\s*)?')
KOTLIN_FIELD = re.compile(r'(?:\b(?:override|private|internal|public|protected|open|final|lateinit)\s+)*\b(?:val|var)\s+`?(?P<name>\w+)`?\s*:\s*')
ENCODES = re.compile(r'\bencodeDefaults\s*=\s*true\b')
COERCES = re.compile(r'\bcoerceInputValues\s*=\s*true\b')
SWIFT_TYPE = re.compile(r'\b(?P<kind>struct|class|enum|actor)\s+(?P<name>\w+)\s*(?:<[^>{]*>)?\s*(?::\s*(?P<parents>[^{]*))?\{')
SWIFT_SAVED = re.compile(r'\b(?:Codable|Decodable)\b')
SWIFT_FIELD = re.compile(r'^[ \t]*(?:(?:public|private|internal|fileprivate|final)(?:\(set\))?\s+)*(?P<word>let|var)\s+(?P<name>\w+)(?:\s*:\s*(?P<kind>[^=\n{]+?))?[ \t]*(?P<rest>=|\{|$)', re.MULTILINE)
# Such a property is stored; any other block after a type computes the value
SWIFT_WATCHED = re.compile(r'\s*(?:didSet|willSet)\b')
SWIFT_NUMBERS = re.compile(r'\s*U?Int\d*\b')
# What a property without a type gets from its first value
SWIFT_LITERAL = re.compile(r'\s*(?:(?P<Int>-?\d[\d_]*)|(?P<Double>-?\d[\d_]*\.\d+)|(?P<Bool>true|false)|(?P<String>"[^"\n]*"))[ \t]*(?:[;}]|$)', re.MULTILINE)
SWIFT_KEYS = re.compile(r'\benum\s+CodingKeys\b[^{]*\{')
SWIFT_CASE = re.compile(r'(?:^|(?<=[;{]))[ \t]*(?:indirect[ \t]+)?case[ \t]+([^\n;]*)', re.MULTILINE)
SWIFT_RAW = re.compile(r'\s*(?:"([^"\n]*)"|([-\w.]+))')
RUST_TYPE = re.compile(r'\b(?P<kind>struct|enum)\s+(?P<name>\w+)\s*(?:<[^{;(]*>)?\s*(?:where[^{;]*)?\{')
RUST_NAME = re.compile(r'(?:pub(?:\s*\([^()]*\))?\s+)?(?:r#)?(?P<name>\w+)')
# Option<u32>, std::option::Option <u32> and Optional<Int>
OPTIONAL = re.compile(r'(?:(?:::)?\s*(?:std|core)\s*::\s*option\s*::\s*|Swift\s*\.\s*)?Option(?:al)?\s*<')
RENAME = re.compile(r'\b(rename|alias|rename_all)\s*(?:=\s*|\(\s*(?:serialize\s*=\s*"[^"]*"\s*,\s*)?deserialize\s*=\s*)"([^"]*)"')
# The literal names of single settings, by the call that asks for them
KEYS = re.compile(
    r'\b(?:string|int|long|boolean|float|double|byteArray|stringSet)PreferencesKey\(\s*"([^"\n$]+)"|'
    r'\blocalStorage\.(?:getItem|setItem)\(\s*[\'"]([^\'"\n$]+)[\'"]|'
    r'\bUserDefaults\b[^\n"]*\bforKey:\s*"([^"\n\\]+)"|@AppStorage\(\s*"([^"\n\\]+)"')
# Numbers that hold everything that the ones before them hold
WIDER = (("Byte", "Short", "Int", "Long"), ("Float", "Double"), ("i8", "i16", "i32", "i64"), ("u8", "u16", "u32", "i64"), ("u8", "u16", "u32", "u64"), ("f32", "f64"),
         ("Int8", "Int16", "Int32", "Int", "Int64"))
ASKS = (".kt", ".swift", ".rs", ".java", ".ts", ".tsx", ".js", ".mjs", ".vue", ".svelte")


# What stands before the < of Map<String, Int> or HashMap <String, u32>; the one of LIMIT < 10 has a space on its other side
OPENS_TYPES = re.compile(r'(?:\w|\b[A-Z]\w*\s+)$')


def line_at(text, offset):
    return text.count("\n", 0, offset) + 1


def scope_of(masked, start):
    """Return the names of what is open around a place, the outermost first."""
    names, closed, end = [], 0, start
    while (end := max(masked.rfind("{", 0, end), masked.rfind("}", 0, end))) >= 0:
        closed += 1 if masked[end] == "}" else -1
        if closed < 0:
            closed = 0
            # An impl or an extension belongs to its type
            named = re.findall(r'\b(?:mod|struct|class|enum|extension|object|interface|actor|impl)\s+(\w+(?:\.\w+)*)', masked[max(masked.rfind(one, 0, end) for one in ";{}") + 1:end])
            names += reversed(named[-1].split(".") if named else [])
    return tuple(reversed(names))


def pieces(masked, start, end):
    """Return the spans between the commas of the top level."""
    found, opened, first, index = [], [], start, start
    while index < end:
        character = masked[index]
        if character in "([{":
            opened.append(character)
        elif character in ")]}":
            # A < that was never closed compared something
            while opened and opened.pop() == "<":
                pass
        elif character == "<" and not masked[index + 1:index + 2].isspace() and OPENS_TYPES.search(masked, max(start, index - 80), index):
            opened.append(character)
        elif character == ">" and masked[index - 1] not in "-=" and opened[-1:] == ["<"]:
            opened.pop()
        elif character == "," and not opened:
            found.append((first, index))
            first = index + 1
        index += 1
    return [(a, b) for a, b in (*found, (first, end)) if masked[a:b].strip()]


def annotations(text, masked, start):
    """Return ({name: what stands in its brackets}, where the declaration itself starts)."""
    said = {}
    while True:
        while start < len(masked) and masked[start].isspace():
            start += 1
        match = ANNOTATION.match(masked, start)
        if not match:
            return said, start
        end = match.end()
        inside = ""
        if masked[end:end + 1] == "(":
            stop = closing(masked, end)
            inside, end = text[end + 1:stop - 1], stop
        said[match[1]] = inside
        start = end


def literal(inside):
    match = re.search(r'"([^"]*)"', inside or "")
    return match[1] if match else ""


def kotlin(path, text):
    masked = mask_jvm(text)
    for match in re.finditer(r'@(?:\w+\.)*Serializable\b', masked):
        said, start = annotations(text, masked, match.start())
        head = KOTLIN_TYPE.match(masked, start)
        # with = ... names a serializer that is code of its own
        if not head or said.get("Serializable", "").strip():
            continue
        saved = Saved(head["name"], path, line_at(text, match.start()), scope_of(masked, match.start()), enum="enum" in head["modifiers"])
        rest = CONSTRUCTOR.match(masked, head.end()).end()
        if saved.enum:
            if masked.find("{", rest) < 0:
                continue
            for name, own, at in enum_values(text, masked, rest):
                value = literal(own.get("SerialName")) or name
                saved.members[value] = Member(value, line_at(text, at), aliases=json_names(own))
        elif masked[rest:rest + 1] == "(":
            for first, last in pieces(masked, rest + 1, closing(masked, rest) - 1):
                own, at = annotations(text, masked, first)
                one = KOTLIN_FIELD.match(masked, at, last)
                if not one or "Transient" in own:
                    continue
                default = default_at(masked, one.end(), last)
                kind = masked[one.end():default or last].strip()
                # What is null by default is left out, unless the field or the serializer says that defaults are written
                null, always = kind.endswith("?"), own.get("EncodeDefault")
                left_out = null and default is not None and masked[default + 1:last].strip() == "null" and "Required" not in own and (always is None or "NEVER" in always)
                member = Member(literal(own.get("SerialName")) or one["name"], line_at(text, at), kind.rstrip("?"), required=default is None or "Required" in own, empty=null, null=null and not left_out, blank=left_out and always is None,
                                aliases=json_names(own), number=own.get("ProtoNumber", "").strip())
                saved.members[member.key] = member
        else:
            continue
        yield saved


def enum_values(text, masked, start):
    """Return (name, annotations, place) of the values of a Kotlin enum whose body begins after start."""
    body = masked.find("{", start)
    if body < 0:
        return
    end = closing(masked, body) - 1
    # A function of one value may have a ; of its own
    stop = blank_inside(masked, body + 1, end).find(";")
    for first, last in pieces(masked, body + 1, body + 1 + stop if stop >= 0 else end):
        own, at = annotations(text, masked, first)
        name = re.compile(r'\w+').match(masked, at, last)
        if name:
            yield name[0], own, at


def json_names(own):
    return frozenset(re.findall(r'"([^"]*)"', own.get("JsonNames", "")))


def default_at(masked, start, end):
    """Return where the = of a default value stands, or None."""
    depth = 0
    for index in range(start, end):
        character = masked[index]
        depth += (character in "([{<") - (character in ")]}" or character == ">" and masked[index - 1] != "-")
        if character == "=" and depth == 0:
            return index
    return None


def swift(path, text):
    masked = mask_jvm(text, templates=False)
    for match in SWIFT_TYPE.finditer(masked):
        scope = scope_of(masked, match.start())
        others = [one for one in re.finditer(rf'\bextension\s+(?P<outer>(?:\w+\.)*){match["name"]}\b(?P<parents>[^{{.]*)\{{', masked) if tuple(one["outer"].split(".")[:-1]) == scope]
        if not any(SWIFT_SAVED.search(one["parents"] or "") for one in (match, *others)):
            continue
        end = closing(masked, match.end() - 1) - 1
        body = blank_inside(masked, match.end(), end)
        insides = [blank_inside(masked, one.end(), closing(masked, one.end() - 1) - 1) for one in others]
        saved = Saved(match["name"], path, line_at(text, match.start()), scope, enum=match["kind"] == "enum", custom=any(re.search(r'\binit\(\s*from\b', one) for one in (body, *insides)))
        if saved.enum:
            counted = SWIFT_NUMBERS.match(match["parents"] or "") is not None
            for name, raw, at in swift_values(text, match.end(), body, counted):
                one = Member(name, line_at(text, at), number=raw) if counted else Member(raw, line_at(text, at))
                saved.members[one.key] = one
            yield saved
            continue
        keys = None
        # A type inside of this one has keys of its own
        places = [(match.end(), body), *((one.end(), inside) for one, inside in zip(others, insides))]
        if start := next((first + named.end() for first, inside in places if (named := SWIFT_KEYS.search(inside))), None):
            keys = {name: raw for name, raw, _ in swift_values(text, start, masked[start:closing(masked, start - 1) - 1])}
        for one in SWIFT_FIELD.finditer(body):
            if one["rest"] == "{" and not SWIFT_WATCHED.match(masked, match.end() + one.end()) or keys is not None and one["name"] not in keys:
                continue
            first = SWIFT_LITERAL.match(masked, match.end() + one.end()) if one["rest"] == "=" else None
            kind = (one["kind"] or "").strip() or (first.lastgroup if first else "")
            name = (keys or {}).get(one["name"], one["name"])
            saved.members[name] = Member(name, line_at(text, match.end() + one.start("name")), kind.rstrip("?!"), fixed=one["word"] == "let" and one["rest"] == "=",
                                         required=not kind.endswith(("?", "!")) and not OPTIONAL.match(kind))
        yield saved


def swift_values(text, start, body, counted=False):
    """Return (name, saved value, place) of what the cases in a body name, which starts at start and is without comments.

    In an enum of whole numbers a case without a value is one more than the case before it."""
    following = 0
    for line in SWIFT_CASE.finditer(body):
        for first, last in pieces(body, line.start(1), line.end(1)):
            name = re.compile(r'\s*`?(\w+)').match(body, first, last)
            if name:
                equals = default_at(body, name.end(), last)
                raw = SWIFT_RAW.match(text, start + equals + 1, start + last) if equals is not None else None
                value = raw[1] or raw[2] if raw else None
                if counted:
                    number = re.fullmatch(r'-?(?:0[xob])?[0-9a-fA-F_]+', value or str(following))
                    following = int(value.replace("_", ""), 0 if re.match(r'-?0[xob]', value) else 10) if value and number else following
                    value, following = str(following), following + 1
                yield name[1], value or name[1], start + name.start(1)


def blank_inside(masked, start, end):
    """Return what stands directly in a block, without what stands in the blocks in it."""
    out, depth = [], 0
    for character in masked[start:end]:
        depth -= character == "}"
        out.append(character if depth == 0 or character == "\n" else " ")
        depth += character == "{"
    return "".join(out)


def rust_types(path, text):
    masked = rust.mask(text)
    for match in RUST_TYPE.finditer(masked):
        # shown has the names of the settings without their values: a field may be called "default"
        said, shown = attributes_before(text, masked, match.start())
        derived = " ".join(re.findall(r'derive\s*\(([^)]*)\)', said))
        if not re.search(r'\bDeserialize\b', derived) or re.search(r'serde\s*\([^]]*\b(?:from|try_from)\s*=', said):
            continue
        names = dict(RENAME.findall(said))
        style = names.get("rename_all", "")
        # A type that is only read is mostly the answer of a service, which keeps no old data
        saved = Saved(match["name"], path, line_at(text, match.start()), scope_of(masked, match.start()), enum=match["kind"] == "enum", strict="deny_unknown_fields" in shown, only_read=not re.search(r'\bSerialize\b', derived))
        lenient = re.search(r'serde\s*\((?:[^]]*,)?\s*default\b', shown) is not None
        for first, last in pieces(masked, match.end(), closing(masked, match.end() - 1) - 1):
            own, words, at = "", "", first
            while True:
                while at < last and masked[at].isspace():
                    at += 1
                if masked[at:at + 1] != "#":
                    break
                stop = closing(masked, masked.index("[", at))
                own, words, at = own + uncommented(text, masked, at, stop) + "\n", words + masked[at:stop] + "\n", stop
            name = RUST_NAME.match(masked, at, last)
            unread, unwritten = (re.search(rf'serde\s*\([^]]*\bskip_{word}\b', words) is not None for word in ("deserializing", "serializing"))
            if not name or unread and (saved.enum or unwritten) or re.search(r'serde\s*\([^]]*\b(?:skip|other)\b', words):
                continue
            renamed = dict(RENAME.findall(own)).get("rename")
            kind = masked[name.end():last].strip().removeprefix(":").strip() if not saved.enum else ""
            empty = OPTIONAL.match(kind) is not None
            optional = empty and not re.search(r'\b(?:with|deserialize_with)\s*=', words)
            key = renamed or styled(name["name"], style, saved.enum)
            saved.members[key] = Member(key, line_at(text, at), kind, empty=empty, fixed=unread, unwritten=unwritten, null=optional and not unwritten and "skip_serializing_if" not in words,
                                        aliases=frozenset(value for word, value in RENAME.findall(own) if word == "alias"), required="skip_serializing_if" not in words if unread else not (saved.enum or lenient or optional or re.search(r'\b(?:default|flatten)\b', words)))
        yield saved


def styled(name, style, value):
    """Return the name that serde saves for a field, or for a value of an enum, with rename_all."""
    words = re.sub(r'(?<!^)(?=[A-Z])', "_", name).lower() if value else name
    pascal = name if value else "".join(word[:1].upper() + word[1:] for word in name.split("_"))
    return {"lowercase": name.lower() if value else name, "UPPERCASE": name.upper(), "PascalCase": pascal, "camelCase": pascal[:1].lower() + pascal[1:], "snake_case": words,
            "SCREAMING_SNAKE_CASE": words.upper(), "kebab-case": words.replace("_", "-"), "SCREAMING-KEBAB-CASE": words.upper().replace("_", "-")}.get(style, name)


def uncommented(text, masked, first, last):
    """Return a part of a source in which the comments are blank and the texts are not."""
    return "".join(" " if shown == " " else said for said, shown in zip(text[first:last], masked[first:last]))


def attributes_before(text, masked, start):
    """Return the attributes that stand before a declaration without the comments between them, and the same without texts."""
    first = max(masked.rfind(";", 0, start), masked.rfind("}", 0, start), masked.rfind("{", 0, start)) + 1
    return uncommented(text, masked, first, start), masked[first:start]


READERS = {".kt": kotlin, ".swift": swift, ".rs": rust_types}


def types(repository, commit, paths):
    """Return {name: [Saved]} of the files. A type that moved to another file is still the same type."""
    found = defaultdict(list)
    for path in paths:
        # A file that is now written in another language has a side that nothing here reads
        text = repository.read(commit, path) if suffix(path) in READERS else None
        if text and ("erializ" in text or "odable" in text):
            for one in READERS[suffix(path)](path, text):
                found[one.name].append(one)
    return found


def plain(kind):
    """Return a type without the path of its module and without what says that it may be empty."""
    kind = re.sub(r'\s+', "", re.sub(r'(?<![\w.])(?:\w+::|[a-z]\w*\.(?=[a-zA-Z]))+', "", kind))
    return re.sub(r'^Option(?:al)?<(.*)>$|^(.*)\?$', lambda match: match[1] or match[2] or "", kind)


def wider(old, new):
    """Whether everything that fits into the old number also fits into the new one."""
    return any(row.index(old) < row.index(new) for row in WIDER if old in row and new in row)


def matched(old, new, read):
    """Return the members that are gone, those that are new, and (old, new) of the others. read has the keys whose saved values were used."""
    gone = [old.members[key] for key in old.members if key in read and key not in new.members]
    fresh = [one for key, one in new.members.items() if key not in old.members]
    renamed = [(old.members[key], one) for key, one in new.members.items() if key in old.members]
    for one in list(gone):
        heir = next((other for other in new.members.values() if one.name in other.aliases), None)
        if heir:
            gone.remove(one)
            if heir in fresh:
                fresh.remove(heir)
                renamed.append((one, heir))
    return gone, fresh, renamed


def compared(old, new, filled, writer):
    """Return (line, what is wrong, whether data of an older version is refused). writer returns the file whose serializer writes default values, if there is one."""
    read = {key for key, one in old.members.items() if not one.fixed and not one.unwritten}
    gone, fresh, renamed = matched(old, new, read)
    if new.strict and not old.strict:
        yield new.line, f"{new.name} now refuses fields that it does not know", True
    if new.enum:
        # The old number still fits and now means something else
        numbers = {one.name: one.number for one in old.members.values()}
        for one in new.members.values():
            if numbers.get(one.name, one.number) != one.number:
                yield one.line, f"{new.name}.{one.name} was saved as {numbers[one.name]} and is now {one.number}", not new.custom
    if gone and len(gone) == len(read) and len(gone) > 1 and fresh:
        yield new.line, f"all names in {new.name} changed", not new.custom
        return
    for one in gone:
        if new.enum:
            yield new.line, f"{new.name}.{one.name} is gone, and saved data may still name it", not new.custom
        else:
            yield new.line, f"{new.name}.{one.name} is gone, and " + ("fields that are not known are refused" if new.strict else "what was saved under this name is no longer read"), new.strict
    if new.custom:
        return
    for one in fresh:
        if one.required and not one.fixed and not old.only_read and not filled:
            yield one.line, f"{new.name}.{one.name} has to be there, but older data does not have it", True
    for was, one in renamed:
        # What this program never wrote comes from a service, which writes it anew
        if not new.enum and not old.only_read:
            yield from changed(new.name, was, one, filled, writer)


def changed(name, was, one, filled, writer):
    """Return what is wrong with a field that is still there."""
    if one.fixed:
        if not was.fixed:
            yield one.line, f"{name}.{one.name} is now a constant, and what was saved under this name is no longer read", False
        return
    # A default is mostly there because the field came later: the version before it wrote files without the field
    if one.required and (was.unwritten or not was.required) and not filled:
        yield one.line, f"{name}.{one.name} has to be there now, but older data may lack it", True
    elif was.null and not one.empty:
        yield one.line, f"{name}.{one.name} was saved as null when it was empty, and {one.kind} does not read null", True
    elif was.blank and not one.empty and (place := writer()):
        yield one.line, f"{name}.{one.name} was saved as null when it was empty, because {place} sets encodeDefaults, and {one.kind} does not read null", True
    old, new = plain(was.kind), plain(one.kind)
    if old and new and old != new and not wider(old, new):
        yield one.line, f"{name}.{one.name} was {was.kind} and is now {one.kind}", False
    if one.number and was.name != one.name:
        yield one.line, f"{name}: number {one.number} was {was.name} and is now {one.name}", False


def successors(before, after):
    """Return (old, new) for the types of two versions that are the same one."""
    for name, olds in before.items():
        news = after.get(name, [])
        for old in olds:
            # The same name twice: the one that stayed in its place, else the only one in its file, else the only one
            here, was = ([one for one in some if one.path == old.path] for some in (news, olds))
            new = next((one for one in here if one.scope == old.scope), None) or next((some[0] for some, all_old in ((here, was), (news, olds)) if len(some) == 1 == len(all_old)), None)
            if new:
                yield old, new


def saved_data(repository, config):
    """Return the findings about what an older version saved. Only a project that names its saved types gets findings that need a decision."""
    places = [(old, new) for old, new in repository.changes if suffix(new or old or "") in ASKS and config.is_product(new or old)]
    readable = [(old, new) for old, new in places if (not config.saved or config.is_saved(new or old))]
    before = types(repository, repository.base, [old for old, _ in readable if old])
    after = types(repository, repository.head, [new for _, new in readable if new])
    writer = cache(lambda: writes_defaults(repository, config))
    found = []
    for old, new in successors(before, after):
        if old.enum == new.enum:
            found += [Finding("saved-data", new.path, line, text, decide and bool(config.saved)) for line, text, decide in compared(old, new, config.is_filled(new.path), writer)]
        elif not old.only_read:
            found.append(Finding("saved-data", new.path, new.line, reshaped(old, new), bool(config.saved) and not new.custom))
    return found + frozen(repository, config) + keys(repository, places)


def reshaped(old, new):
    was, one = (("one name of an enum" if some.enum else "a record with fields") for some in (old, new))
    return f"{new.name} was saved as {was} and is now {one}"


def writes_defaults(repository, config):
    """Return the file of a serializer that wrote default values, and that does not read null as the default now."""
    old = repository.matching(repository.base, lambda path: path.endswith(".kt") and config.is_product(path))
    return next((path for path, text in sorted(old.items()) if ENCODES.search(mask_jvm(text)) and not COERCES.search(mask_jvm(repository.after(path) or ""))), None)


def frozen(repository, config):
    """Return the findings about files that describe an older version: a migration that already ran, a schema, a file as an old version wrote it."""
    return [Finding("saved-data", old, 1, "describes an older version and was " + ("removed" if new is None else "moved" if new != old else "edited"), True)
            for old, new in repository.files if old and any(matches(old, one) for one in config.frozen)]


def keys(repository, changed):
    def asked(commit, path):
        text = repository.read(commit, path) or ""
        return {next(filter(None, match.groups())) for match in KEYS.finditer(text)}
    lost = {}
    for old, new in changed:
        if old:
            for key in asked(repository.base, old):
                lost.setdefault(key, new or old)
    for _, new in changed:
        if new:
            for key in asked(repository.head, new):
                lost.pop(key, None)
    # It may have moved into a constant or a migration; then it is still written somewhere
    repository.look_up(lost)
    return [Finding("saved-data", path, 1, f'the setting "{key}" is no longer read', False) for key, path in lost.items()
            if not any(suffix(place) in ASKS and key in line for place, line in repository.lines_with(key))]
