"""The same experiment for Python: what every kind of function and result becomes, and which tests notice."""

import unittest

from .wrong_repo import PythonShop


CODE = '''"""A shop."""
import dataclasses
import enum
import functools
from typing import Optional


class Size(enum.Enum):
    SMALL = 1
    LARGE = 2


class Only(enum.Enum):
    ONE = 1


@dataclasses.dataclass
class Line:
    name: str
    count: int = 1


class Cart:
    def __init__(self):
        self.lines = []

    def add(self, name, count=1):
        if not name:
            raise ValueError("no name")
        self.lines.append(Line(name, count))

    def names(self) -> list[str]:
        return [line.name for line in self.lines]

    @property
    def total(self) -> int:
        return sum(line.count for line in self.lines)

    @functools.cached_property
    def label(self):
        return f"{len(self.lines)} lines"

    @staticmethod
    def rounded(price: float) -> float:
        return round(price, 1)

    @classmethod
    def filled(cls, *names):
        found = cls()
        for name in names:
            found.add(name)
        return found

    async def sent(self) -> bool:
        return bool(self.lines)

    def each(self):
        yield from self.lines

    def first(self) -> Optional[Line]:
        return self.lines[0] if self.lines else None


class Door:
    def __init__(self):
        self.open = True

    def close(self):
        self.open = False

    def is_open(self) -> bool:
        return self.open


def size_of(count) -> Size:
    return Size.LARGE if count > 9 else Size.SMALL


def only() -> Only:
    return Only.ONE


def prices(cart):
    return {line.name: 2 * line.count for line in cart.lines}


def double(price):
    return add(price, price)


def add(one, other):
    return one + other


@functools.lru_cache
def cached(number):
    return number * 3


def deleted(items, name):
    items[:] = [one for one in items if one != name]
'''
FULL = "cart = Cart.filled('a', 'b')\n    "


def new_file(body, name="test_asks", head="", kind="def"):
    return f"import pytest\nfrom shop.cart import *\nfrom shop import cart as shop\n{head}\n\n{kind} {name}():\n    {body}\n".replace("import pytest\n", "" if "pytest" not in body + head else "import pytest\n")


class PythonTest(PythonShop):
    def ask(self, body, old=None, **more):
        return self.python({"src/shop/cart.py": CODE, "src/shop/__init__.py": ""}, {"tests/test_new.py": new_file(body, **more)}, old and {"tests/test_new.py": old})

    def test_every_kind_of_function_gives_another_answer(self):
        for name, body in {
            "a list": FULL + "assert cart.names() == ['a', 'b']", "a property": FULL + "assert cart.total == 2", "a cached property": FULL + "assert cart.label == '2 lines'",
            "a static method": "assert Cart.rounded(1.26) == 1.3", "a class method": "assert Cart.filled('a').names() == ['a']", "a generator": FULL + "assert [one.name for one in cart.each()] == ['a', 'b']",
            "an object that may be missing": FULL + "assert cart.first().name == 'a'", "nothing": "assert Cart().first() is None", "an enum": "assert size_of(12) is Size.LARGE",
            "a dict": FULL + "assert prices(cart) == {'a': 2, 'b': 2}", "a number": "assert double(4) == 8", "a call through the module": "assert shop.double(4) == 8",
            "no result": "items = ['a', 'b']\n    deleted(items, 'a')\n    assert items == ['b']", "an error": "try:\n        Cart().add('')\n    except ValueError:\n        return\n    raise AssertionError('no error')",
            "one that calls another": "assert double(2) == add(2, 2)", "an empty list": "assert Cart().names() == []",
        }.items():
            with self.subTest(name):
                self.setUp()
                self.assertEqual((0, {}), self.ask(body))
                self.assertEqual((1, [], ""), (self.asked["noticed"], self.asked["not_tried"], self.asked["problem"]))

    def test_a_coroutine(self):
        self.assertEqual((0, {}), self.ask(FULL + "assert await cart.sent() is True", kind="async def"))
        self.assertEqual(1, self.asked["noticed"])
        self.setUp()
        self.assertEqual((1, {"indifferent": ["test_new.test_asks: Cart.filled, Cart.sent"]}), self.ask(FULL + "assert await cart.sent() == await cart.sent()", kind="async def"))

    def test_a_test_that_looks_at_nothing_needs_a_decision(self):
        for name, body, functions in (("the expected value from the same function", "assert double(4) == double(4)", "double"), ("the same with a name", "assert add(4, 5) == add(one=4, other=5)", "add"),
                                      ("everything is caught", "try:\n        assert double(4) == 8\n    except Exception:\n        pass\n    except AssertionError:\n        pass", "double"),
                                      ("what cannot be false", "assert double(4) or True", "double"), ("in a function that nobody calls", "def check():\n        assert double(4) == 8\n    assert check", None),
                                      ("the result is not used", FULL + "cart.names()\n    assert len('ab') == 2", "Cart.names, Cart.filled")):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((1, {"indifferent" if functions else "never-asked": [f"test_new.test_asks: {functions or 'double'}"]}), self.ask(body))

    def test_a_value_inside_of_an_object_that_stays_as_it_is(self):
        """The function gives back a whole Cart, and there is no other one to put in its place."""
        self.assertEqual((0, {}), self.ask("assert Cart.filled('a').lines == [Line('a')]"))
        self.assertEqual(["test_asks: what Cart.filled gives back has no other value that is safe to use"], self.asked["not_tried"])

    def test_a_value_that_is_the_only_one_of_its_kind(self):
        self.assertEqual((0, {}), self.ask("assert only() is Only.ONE"))
        self.assertEqual(["test_asks: what only gives back has no other value that is safe to use"], self.asked["not_tried"])

    def test_two_mistakes_that_undo_each_other(self):
        """close() does nothing, so it is still open, and the wrong answer to that is no: just what the test expects."""
        self.assertEqual((0, {}), self.ask("door = Door()\n    door.close()\n    assert not door.is_open()"))
        self.assertEqual((1, []), (self.asked["noticed"], self.asked["not_tried"]))

    def test_the_calls_of_one_test_say_nothing_about_another(self):
        """What only() gives back cannot be changed, and that is no excuse for a test that never calls it."""
        more = "\n\ndef test_other():\n    assert only() is Only.ONE\n"
        for name, tests in (("in one file", {"tests/test_new.py": new_file("assert double(4) == double(4)") + more}),
                            ("in two files", {"tests/test_new.py": new_file("assert double(4) == double(4)"), "tests/test_more.py": new_file("assert only() is Only.ONE", name="test_other")}),
                            ("in a class", {"tests/test_new.py": new_file("assert double(4) == double(4)") + "\n\ndef one():\n    return only()\n\n\nclass TestMore:\n    def test_other(self):\n        assert one() is Only.ONE\n"})):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((1, {"indifferent": ["test_new.test_asks: double"]}), self.python({"src/shop/cart.py": CODE, "src/shop/__init__.py": ""}, tests))
                self.assertEqual(["test_other: what only gives back has no other value that is safe to use"], self.asked["not_tried"])

    def test_every_accessor_of_a_property_is_a_function_of_its_own(self):
        code = "events = []\n\n\nclass Meter:\n    @property\n    def value(self) -> int:\n        return 3\n\n    @value.setter\n    def value(self, new):\n        events.append(new)\n\n    @value.deleter\n    def value(self):\n        events.append(None)\n"
        for name, body, expected in (("set", "meter.value = 7\n    assert events == [7]", (0, {})), ("read", "assert meter.value == 3", (0, {})), ("delete", "del meter.value\n    assert events == [None]", (0, {})),
                                     ("only set", "meter.value = 7\n    assert meter is not None", (1, {"indifferent": ["test_meter.test_asks: Meter.value"]}))):
            with self.subTest(name):
                self.setUp()
                test = f"from shop.meter import Meter, events\n\n\ndef test_asks():\n    events.clear()\n    meter = Meter()\n    {body}\n"
                self.assertEqual(expected, self.python({"src/shop/meter.py": code, "src/shop/__init__.py": ""}, {"tests/test_meter.py": test}))

    def test_the_last_day_and_the_longest_time_have_another_value(self):
        """An error of this check itself is no proof that a test looks at the result."""
        code = "import datetime\nimport decimal\n\n\ndef day():\n    return datetime.date.max\n\n\ndef moment():\n    return datetime.datetime.max\n\n\ndef time():\n    return datetime.timedelta.max\n\n\ndef odd():\n    return decimal.Decimal('sNaN')\n"
        for name in ("day", "moment", "time", "odd"):
            with self.subTest(name):
                self.setUp()
                found = self.python({"src/shop/days.py": code, "src/shop/__init__.py": ""}, {"tests/test_days.py": f"from shop.days import {name}\n\n\ndef test_asks():\n    {name}()\n    assert 1 + 1 == 2\n"})
                if name == "odd":
                    self.assertEqual(((0, {}), 0, ["test_asks: what odd gives back has no other value that is safe to use"]), (found, self.asked["noticed"], self.asked["not_tried"]))
                else:
                    self.assertEqual((1, {"indifferent": [f"test_days.test_asks: {name}"]}), found)

    def test_a_decorator_that_makes_something_else(self):
        self.assertEqual((0, {}), self.ask("assert cached(3) == cached(3)"))
        self.assertEqual(["test_asks: cached is not a function of its own"], self.asked["not_tried"])

    def test_a_test_that_is_only_skipped_when_the_answer_is_wrong(self):
        self.assertEqual((1, {"indifferent": ["test_new.test_asks: only runs when the answers are right, and is skipped otherwise"]}),
                         self.ask("if double(4) != 8:\n        raise Skipped()\n    assert double(4) == 8", head="class Skipped(Exception): pass"))

    def test_the_file_of_the_code_is_put_back(self):
        self.ask("assert double(4) == 8")
        self.assertEqual(CODE, (self.root / "src/shop/cart.py").read_text(encoding="utf-8"))
        self.assertEqual([], [path.name for path in self.root.rglob("ng*")])


if __name__ == "__main__":
    unittest.main()
