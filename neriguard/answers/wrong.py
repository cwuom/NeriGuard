"""NeriGuard loads this file while it asks whether the new tests notice wrong answers of the code. It lies in the folder with the logs.

A function that a test calls gives another result, or does nothing. Calls from the shipped code itself get the right answer:
two mistakes that undo each other would look like a test that notices nothing.
"""

import ast as _ast
import copy
import dataclasses
import datetime
import decimal
import enum
import functools
import inspect
import os
import sys
import textwrap
import typing
import zlib

FOLDER = os.path.dirname(os.path.abspath(__file__))
# 1: the functions run and their results are changed; one without a result does nothing. 2: none of them runs, where something can stand in for the result
ROUND = 1
NONE = object()
said, asked, last, first, seen = set(), {}, {}, {}, {}


def lines(name):
    with open(os.path.join(FOLDER, name), encoding="utf-8") as file:
        return {os.path.realpath(line) for line in file.read().split("\n") if line}


TESTS, SHIPPED = lines("tests"), lines("shipped")
with open(os.path.join(FOLDER, "names"), encoding="utf-8") as file:
    NAMES = set(file.read().split("\n"))


def say(line):
    if len(said) < 50000 and line not in said:
        said.add(line)
        with open(os.path.join(FOLDER, f"asked-{ROUND}"), "a", encoding="utf-8") as file:
            file.write(line + "\n")


say("S")
places = {}


def place(frame):
    name = frame.f_code.co_filename
    if name not in places:
        path = os.path.realpath(name)
        places[name] = "test" if path in TESTS else "shipped" if path in SHIPPED else ""
    return places[name]


def owner(frame):
    """Return the class of a method that runs, or the name of the file."""
    given = frame.f_locals.get("self", frame.f_locals.get("cls"))
    kind = given if isinstance(given, type) else type(given) if given is not None else None
    return kind.__qualname__ if kind is not None and "self" in frame.f_code.co_varnames[:1] + ("cls",) * ("cls" in frame.f_code.co_varnames[:1]) else os.path.basename(frame.f_code.co_filename)


class Wrong:
    def __init__(self, number, hint, returns, present, about, who, turn, salt):
        self.id, self.hint, self.returns, self.present, self.about, self.who, self.turn, self.salt = number, hint, returns, present, about, who, turn, salt

    def step(self):
        return 1 + self.salt % 997

    # ---- What comes back

    def skips(self):
        """Whether the function is not even run this time."""
        if not self.returns:
            return True
        if ROUND != 2:
            return False
        if self.present or blank(self.hint) is not NONE:
            return True
        say(f"E {self.id} {self.who}")
        return False

    def nothing(self):
        return blank(self.hint) if self.returns and not self.present else None

    def other(self, value):
        if ROUND == 3:
            # Only functions without a result do nothing now
            return value
        if self.present and value is not None:
            return None
        try:
            found = changed(self, value, 0)
        except Exception:
            # An error of this check says nothing about the test
            found = NONE
        if found is NONE:
            say(f"K {self.id} {self.who} {type(value).__qualname__}".replace("<locals>.", ""))
            if isinstance(value, enum.Enum) and self.nothing() is value:
                # It is the only one there is, so the second round gives the right answer once more
                say(f"N {self.id} {self.who}")
            return value
        return found

    def instead(self, error):
        """Return a result although the function failed, so that a test which waits for the error notices."""
        if ROUND == 3 or isinstance(error, (AssertionError, NotImplementedError, StopIteration)):
            raise error
        found = None if self.present else blank(self.hint)
        return None if found is NONE else found


def direct(number, hint, returns, present, about):
    """Return None when the shipped code calls one of its own functions."""
    frame, who = sys._getframe(2), []
    while frame is not None:
        where = place(frame)
        if where == "shipped" and not who:
            return None
        if where == "test":
            who.append(f"{owner(frame)}#{frame.f_code.co_name}".replace(" ", "_").replace("<locals>.", ""))
        frame = frame.f_back
    if not who:
        say(f"U {number}")
        return None
    salt = number * 31
    for one in about:
        salt = (salt * 31 + mark(one, 0)) & 0x7fffffff
    # Behind the test may stand a base class of the project
    test = next((one for one in reversed(who) if one in NAMES), who[-1])
    known = asked.setdefault(test, {})
    own = first.setdefault((test, number, salt), about[0] if about else None)
    again = (number, salt) in known and (last[test] != (number, salt) or bool(about) and own is not about[0])
    turn = known.setdefault((number, salt), len(known) % 40)
    last[test] = number, salt
    who = "|".join(who)
    # The same question again, after something else happened, or to a second object: the list before and after a call
    if again:
        say(f"R {number} {who}")
    say(f"{'D' if returns else 'V'} {number} {who}")
    return Wrong(number, hint, returns, present, about, who, turn, salt)


def number_of(text):
    """hash() of a text is another one in every process, and what a test says must not depend on that."""
    return zlib.crc32(text.encode("utf-8", "replace")) & 0x7fffffff


def mark(value, depth):
    """Two calls with the same object and the same arguments get the same wrong answer, any other two do not."""
    if isinstance(value, enum.Enum):
        return number_of(value.name)
    if value is None or isinstance(value, (str, bytes, int, float, complex)):
        return number_of(f"{type(value).__name__} {value!r}")
    found = number_of(type(value).__name__)
    inner, home = None, getattr(sys.modules.get(type(value).__module__), "__file__", None)
    if depth < 3 and type(value) in (list, tuple) and len(value) < 1000:
        inner = value
    elif depth < 3 and type(value) is dict and len(value) < 1000:
        inner = [part for pair in value.items() for part in pair]
    elif depth < 3 and type(value) in (set, frozenset) and len(value) < 1000:
        return found + sum(mark(one, depth + 1) for one in value)
    elif depth < 3 and dataclasses.is_dataclass(value) and not isinstance(value, type):
        inner = [getattr(value, field.name, None) for field in dataclasses.fields(value)]
    elif depth < 3 and home and os.path.realpath(home) in SHIPPED and not isinstance(value, type) and hasattr(value, "__dict__") and len(vars(value)) < 100:
        # Two objects of the project are the same when everything inside is
        inner = [part for pair in vars(value).items() for part in pair]
    if inner is not None:
        for one in inner:
            found = (found * 31 + mark(one, depth + 1)) & 0x7fffffff
        return found
    # Kept, so that no other object gets its place in the memory
    return found * 31 + seen.setdefault(id(value), (len(seen) + 1, value))[0]


def origin(hint):
    """Return (the type behind a hint, whether it may be None)."""
    parts = typing.get_args(hint)
    if typing.get_origin(hint) in (typing.Union, type(int | str)):
        rest = [one for one in parts if one is not type(None)]
        return (origin(rest[0])[0] if len(rest) == 1 else None), len(rest) < len(parts)
    return typing.get_origin(hint) or hint, False


EMPTY = {str: "", bytes: b"", list: [], tuple: (), dict: {}, set: set(), frozenset: frozenset(), bool: False}


def blank(hint):
    """Return an empty result, but no 0: "never less than nothing" would still be true. It is the same one every time, so that two of them are no longer different."""
    kind, optional = origin(hint)
    if optional or kind is type(None):
        return None
    if kind in (int, float, decimal.Decimal):
        return kind(-7)
    if isinstance(kind, type) and issubclass(kind, enum.Enum) and len(kind):
        return next(iter(kind))
    return copy.copy(EMPTY[kind]) if isinstance(kind, type) and kind in EMPTY else NONE


def changed(wrong, value, depth):
    """Return something else of the same kind, or NONE."""
    if value is None:
        found = blank(wrong.hint)
        kind, _ = origin(wrong.hint)
        if found is None and kind in (int, float):
            return kind(wrong.step())
        return f"~{wrong.salt:x}" if found is None or found is NONE else found
    if isinstance(value, enum.Enum):
        every = list(type(value))
        return every[(every.index(value) + 1 + wrong.turn % (len(every) - 1)) % len(every)] if len(every) > 1 and value in every else NONE
    if isinstance(value, bool):
        return not value
    if type(value) in (int, float, complex, decimal.Decimal):
        return type(value)(0) if value != value or value in (float("inf"), float("-inf")) else value + wrong.step()
    if type(value) is str:
        # What went in comes out as well: "the password is not in it" would be true for any other text
        return " ".join([f"{value} ~{wrong.salt:x}", *(one for one in wrong.about if isinstance(one, str) and depth == 0)])
    if type(value) is bytes:
        return value + f"~{wrong.salt:x}".encode()
    if type(value) in (list, tuple, set, frozenset):
        return fewer(wrong, value)
    if type(value) is dict:
        found = dict(list(value.items())[:-1]) if value else {None: None}
        return found if not wrong.turn else {**found, f"neriguard {wrong.turn}": None}
    if isinstance(value, (datetime.datetime, datetime.date, datetime.timedelta)):
        # After the last day there is none
        try:
            return value + datetime.timedelta(days=wrong.step())
        except OverflowError:
            return value - datetime.timedelta(days=wrong.step())
    if isinstance(value, os.PathLike) and hasattr(value, "with_name"):
        return type(value)(f"{value}~{wrong.salt:x}")
    if inspect.isgenerator(value):
        return rest_of(value)
    if depth < 3 and isinstance(value, tuple) and hasattr(value, "_replace"):
        return filled(wrong, value, value._fields, depth, lambda fields: value._replace(**fields))
    if depth < 3 and dataclasses.is_dataclass(value) and not isinstance(value, type):
        return filled(wrong, value, [one.name for one in dataclasses.fields(value)], depth, lambda fields: with_fields(value, fields))
    return NONE


def rest_of(values):
    """Leave the first value out. One that has none gets one."""
    if next(values, NONE) is NONE:
        yield None
    yield from values


def filled(wrong, value, names, depth, make):
    now = {name: changed(wrong, getattr(value, name), depth + 1) for name in names if getattr(value, name, None) is not None}
    now = {name: one for name, one in now.items() if one is not NONE}
    return make(now) if now else NONE


def with_fields(value, fields):
    # A check in the constructor may refuse the wrong values
    found = copy.copy(value)
    for name, one in fields.items():
        object.__setattr__(found, name, one)
    return found


def fewer(wrong, value):
    """Take the last element away. Of several answers in one test only the first gets no more than that, or two equal lists would still be equal."""
    found = list(value)
    # What a function took out of the list that it was given comes back, for "the bad one is gone" would be true for a shorter list as well
    left = [one for given in wrong.about if type(given) in (list, tuple, set, frozenset) for one in given if one not in found and (not found or type(one) is type(found[0]))]
    if left:
        found += left * (1 if isinstance(value, (set, frozenset)) else 1 + wrong.turn)
    elif not found:
        found = [None] * (1 + wrong.turn)
    else:
        first = found[0]
        found = found[:-1] + [first] * (wrong.turn + 1 if wrong.turn else 0)
    if isinstance(value, (set, frozenset)) and wrong.turn:
        found.append(f"neriguard {wrong.turn}")
    return type(value)(found)


# ---- Putting it into a module

def gives_back(function):
    """Whether a function has a result at all."""
    try:
        node = _ast.parse(textwrap.dedent(inspect.getsource(function))).body[0]
    except (OSError, SyntaxError, TypeError, IndexError, ValueError):
        return True
    waiting = list(getattr(node, "body", ()))
    while waiting:
        one = waiting.pop()
        if isinstance(one, _ast.Return) and one.value is not None and not (isinstance(one.value, _ast.Constant) and one.value.value is None) or isinstance(one, (_ast.Yield, _ast.YieldFrom)):
            return True
        if not isinstance(one, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.Lambda, _ast.ClassDef)):
            waiting.extend(_ast.iter_child_nodes(one))
    return False


def wrapped(number, function, present):
    try:
        hint = typing.get_type_hints(function).get("return")
    except Exception:
        hint = None
    returns = gives_back(function)

    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        signature = None

    def wrong(given, named):
        try:
            # total(items, rate) and total(items, rate=rate) ask the same
            bound = signature.bind(*given, **named)
            bound.apply_defaults()
            about = list(bound.arguments.values())
        except (AttributeError, TypeError):
            about = [*given, *named.values()]
        return direct(number, hint, returns, present, about)

    if inspect.iscoroutinefunction(function):
        @functools.wraps(function)
        async def replaced(*given, **named):
            found = wrong(given, named)
            if found is None:
                return await function(*given, **named)
            if found.skips():
                return found.nothing()
            try:
                value = await function(*given, **named)
            except Exception as error:
                return found.instead(error)
            return found.other(value)
    else:
        @functools.wraps(function)
        def replaced(*given, **named):
            found = wrong(given, named)
            if found is None:
                return function(*given, **named)
            if found.skips():
                return found.nothing()
            try:
                value = function(*given, **named)
            except Exception as error:
                return found.instead(error)
            return found.other(value)
    return replaced


def replace(number, one, accessor, present):
    """Return the same kind of thing with another function inside, or None."""
    if inspect.isfunction(one):
        return None if inspect.isasyncgenfunction(one) else wrapped(number, one, present)
    if isinstance(one, (staticmethod, classmethod)) and inspect.isfunction(one.__func__):
        return type(one)(wrapped(number, one.__func__, present))
    if isinstance(one, property) and inspect.isfunction(getattr(one, accessor)):
        functions = {name: getattr(one, name) for name in ("fget", "fset", "fdel")}
        return property(**{**functions, accessor: wrapped(number, functions[accessor], present)}, doc=one.__doc__)
    if isinstance(one, functools.cached_property) and inspect.isfunction(one.func):
        found = functools.cached_property(wrapped(number, one.func, present))
        found.attrname = one.attrname
        return found
    return None


def apply(names, functions):
    """Put wrong answers into the functions of a module, given as [(number, "Class.name", which function of a property, whether a test asks if its result is there at all)]."""
    for number, path, accessor, present in functions:
        *scopes, name = path.split(".")
        home = names
        for scope in scopes:
            home = home.get(scope) if isinstance(home, dict) else vars(home).get(scope) if home is not None else None
        one = home.get(name) if isinstance(home, dict) else vars(home).get(name) if isinstance(home, type) else None
        other = replace(number, one, accessor, present)
        if other is None:
            # A decorator made something else of it, or it is declared twice
            say(f"X {number}")
        elif isinstance(home, dict):
            home[name] = other
        else:
            setattr(home, name, other)
