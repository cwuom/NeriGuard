"""Saved Kotlin classes that Gson reads field by field, without a serializer that the code declares.

Gson never asks a Kotlin constructor for its default values. Only when every parameter has one, the compiler adds a constructor without parameters, which Gson calls
first. Otherwise it makes the object without any constructor, and what older data lacks is null, 0 or false, whatever the declaration says."""
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
import re

from .findings import Finding
from .language import closing
from .saved import CONSTRUCTOR, KOTLIN_FIELD, KOTLIN_TYPE, Member, Saved, annotations, blank_inside, default_at, enum_values, line_at, literal, matched, pieces, plain, reshaped, scope_of, successors, wider
from .source import mask

NUMBERS = {"Byte", "Short", "Int", "Long", "Float", "Double", "UByte", "UShort", "UInt", "ULong", "Char"}
# The value that memory has before anybody writes to it
ZERO = re.compile(r'-?0(?:\.0*)?[LfFuU]*|false')

ALTERNATE = re.compile(r'\balternate\s*=[^\[(]*[\[(]([^\])]*)[\])]')
# A second constructor that Gson can call, and that leaves the default values to the first one
SECOND = re.compile(r'\bconstructor\s*\(\s*\)')
# What may stand between the first constructor of a class and its body
BODY = re.compile(r'(?:\s*:(?:(?!\b(?:class|interface|object|fun|val|var)\b)[^{}=]){0,400})?\s*\{')
NULLS = re.compile(r'\bserializeNulls\s*\(')


@dataclass
class Field(Member):
    default: str = ""

    @property
    def simple(self):
        """Whether the field holds a number or a truth value, which cannot be null."""
        return not self.empty and plain(self.kind) in NUMBERS | {"Boolean"}


@dataclass
class Read(Saved):
    # There is a constructor without parameters, so the default values count
    bare: bool = False

    def finds(self, one):
        """Whether a field has the value that its declaration promises when older data lacks it."""
        return one.empty or self.bare or one.simple and ZERO.fullmatch(one.default) is not None


def named(own, name):
    """Return the name in the file and the older names that are read as well."""
    said = own.get("SerializedName", "")
    others = ALTERNATE.search(said)
    return literal(ALTERNATE.sub("", said)) or name, frozenset(re.findall(r'"([^"]*)"', others[1]) if others else ())


def classes(path, text):
    masked = mask(text)
    for head in KOTLIN_TYPE.finditer(masked):
        rest = CONSTRUCTOR.match(masked, head.end()).end()
        saved = Read(head["name"], path, line_at(text, head.start("name")), scope_of(masked, head.start()), enum="enum" in head["modifiers"])
        if saved.enum:
            for value, own, at in enum_values(text, masked, rest):
                name, aliases = named(own, value)
                saved.members[name] = Field(name, line_at(text, at), aliases=aliases)
        elif masked[rest:rest + 1] == "(":
            saved.bare = True
            end = closing(masked, rest)
            for first, last in pieces(masked, rest + 1, end - 1):
                own, at = annotations(text, masked, first)
                one = KOTLIN_FIELD.match(masked, at, last)
                default = default_at(masked, one.end() if one else at, last)
                saved.bare &= default is not None
                if one and "Transient" not in own:
                    kind, (name, aliases) = masked[one.end():default or last].strip(), named(own, one["name"])
                    saved.members[name] = Field(name, line_at(text, at), kind.rstrip("?"), required=default is None, empty=kind.endswith("?"), aliases=aliases,
                                                default="" if default is None else text[default + 1:last].strip())
            body = BODY.match(masked, end)
            saved.bare |= bool(body and SECOND.search(blank_inside(masked, body.end(), closing(masked, body.end() - 1) - 1)))
        else:
            continue
        yield saved


def reflected_data(repository, config):
    """Return the findings about classes of which a setting says that Gson reads them."""
    changes = [(old, new) for old, new in repository.changes if any(path and path.endswith(".kt") and config.is_reflected(path) for path in (old, new))] if config.reflected else []
    versions = []
    for commit, paths in ((repository.base, [old for old, _ in changes]), (repository.head, [new for _, new in changes])):
        found = defaultdict(list)
        for path in paths:
            for one in classes(path, repository.read(commit, path) or "") if path and path.endswith(".kt") else ():
                found[one.name].append(one)
        versions.append(found)
    writer = cache(lambda: writes_nulls(repository, config))
    return [Finding("saved-data", new.path, line, text, decide) for old, new in successors(*versions)
            for line, text, decide in (compared(old, new, writer) if old.enum == new.enum else [(new.line, reshaped(old, new), True)])]


def writes_nulls(repository, config):
    """Return the file in which the old version told Gson to write what is null; otherwise such a field is left out."""
    old = repository.matching(repository.base, lambda path: path.endswith((".kt", ".java")) and config.is_product(path))
    return next((path for path, text in sorted(old.items()) if NULLS.search(mask(text))), None)


def compared(old, new, writer):
    """Return (line, what is wrong, whether somebody has to decide). writer returns the file whose Gson writes null, if there is one."""
    gone, fresh, renamed = matched(old, new, old.members)
    if gone and len(gone) == len(old.members) and len(gone) > 1 and fresh:
        yield new.line, f"all names in {new.name} changed", True
        return
    for one in gone:
        yield new.line, f"{new.name}.{one.name} is gone, and " + ("Gson reads null where saved data names it" if new.enum else "what was saved under this name is no longer read"), new.enum
    if new.enum:
        return
    # Fields that kept their default value and lost its effect, because another field has none
    idle = [one for was, one in renamed if old.finds(was) and not new.finds(one) and not one.required]
    if old.bare and idle:
        yield new.line, (f"{new.name} has a field without a default value now, so Gson uses none of the others: {', '.join(one.name for one in idle)} "
                         f"{'is' if len(idle) == 1 else 'are'} null or 0 when older data lacks {'it' if len(idle) == 1 else 'them'}"), any(not one.simple for one in idle)
    for one in fresh + [one for was, one in renamed if old.finds(was) and not (old.bare and one in idle)]:
        if not new.finds(one):
            but = "" if one.required else f", and not {one.default}: Gson uses default values only when every field has one"
            yield one.line, f"{new.name}.{one.name} is {('false' if plain(one.kind) == 'Boolean' else '0') if one.simple else 'null'} when older data lacks it{but}", not one.simple
    for was, one in renamed:
        if was.empty and not one.empty and not one.simple and new.finds(one) and (place := writer()):
            yield one.line, f"{new.name}.{one.name} may be null in older data, because {place} calls serializeNulls(), and a default value does not replace that", True
        before, after = plain(was.kind), plain(one.kind)
        # Gson reads a number as a text, and not the other way round
        if before != after and not wider(before, after) and not (after == "String" and was.simple):
            yield one.line, f"{new.name}.{one.name} was {was.kind} and is now {one.kind}", False
