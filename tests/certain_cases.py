"""Tests whose question has the same answer for every result, and tests that nobody runs, each next to an honest test that looks like it.

They are written against the shop of hollow_cases.py: (what has to be found, path, text[, more files]).
"""

from .hollow_cases import BASE, GO_TEST, KOTLIN, KOTLIN_TEST, PYTHON_TEST, RUST_TEST, SCRIPT_TEST, go, java, kotlin, python, rust, script, swift

EMPTY, OFF = "test-empty", "test-off"
# Numbers of the code that are no size of a list, and numbers without a written type
STOCK = {"app/src/main/java/shop/Stock.kt": "package shop\n\ndata class Stock(val count: Int) {\n    fun size(): Int = count - 1\n}\n\nfun reserve(wanted: Int): Stock = Stock(maxOf(0, 3 - wanted))\n\nfun weight(pieces: Int): Long = pieces * 3_000_000_000L\n\nfun guess(pieces: Int) = pieces * 3L\n"}
STOCK_PYTHON = {"shop/stock.py": "import sys\nfrom dataclasses import dataclass\n\n\n@dataclass\nclass Stock:\n    count: int | None\n\n\ndef reserve(wanted):\n    return Stock(count=max(0, 3 - wanted))\n\n\ndef clamp(number: int) -> int:\n    return min(number, sys.maxsize)\n"}
ROW = 'orders.row(Order("a", 3))'

IN_EVERYTHING = {
    "look for an empty text": (EMPTY, *kotlin(f'assertTrue({ROW}.contains(""))')),
    "look for a real text": (None, *kotlin(f'assertTrue({ROW}.contains("a"))')),
    "look for the result in a sentence": (EMPTY, *kotlin(f'assertTrue("a,3 is the row".contains({ROW}))')),
    "look for the result in a list of answers": (None, *kotlin(f'assertTrue({ROW} in listOf("a,3", "a;3"))')),
    "look for an empty list": (EMPTY, *kotlin("assertTrue(orders.all().containsAll(emptyList()))")),
    "ask a list of the test for everything that came": (EMPTY, *kotlin('assertTrue(listOf("a", "b", "c").containsAll(orders.lines("a|b")))')),
    "ask for everything, and for how many": (None, *kotlin('val got = orders.lines("a|b")', "assertEquals(2, got.size)", 'assertTrue(listOf("a", "b", "c").containsAll(got))')),
    "ask the result for everything in a list": (None, *kotlin('assertTrue(orders.lines("a|b").containsAll(listOf("a", "b")))')),
    "ask for a pattern that fits everything": (EMPTY, *kotlin(f'assertTrue(Regex(".*").matches({ROW}))')),
    "ask for a pattern": (None, *kotlin(f'assertTrue(Regex("a,.*").matches({ROW}))')),
    "ask for a pattern that fits everything in Java": (EMPTY, *java('assertTrue(new Orders().row(new Order("a", 3)).matches(".*"));')),
    "ask for a pattern that is somewhere in everything in Python": (EMPTY, *python('assert re.search("^", row(("a", 3)))')),
    "ask for a pattern that everything begins with in Python": (EMPTY, *python('assert re.match("", row(("a", 3)))')),
    "ask for nothing but an empty text": (None, *kotlin(f'assertTrue(Regex("").matches({ROW}))')),
    "ask for nothing but an empty text in Python": (None, *python('assert re.fullmatch("", row(("a", 3)))')),
    "ask for a text that ends at once in Python": (None, *python('assert re.match("$", row(("a", 3)))')),
    "ask whether a pattern of the code fits an empty text": (None, *kotlin('assertTrue(orders.rule().containsMatchIn(""))')),
    "look for an empty text in Python": (EMPTY, *python('assert "" in row(("a", 3))')),
    "look for an empty text where nobody says what it is": ("look: " + EMPTY, *python('assert "" in parse("a:3")')),
    "look for an empty text in a list of texts": (None, *kotlin('assertTrue(orders.lines("a||b").contains(""))')),
    "look for an empty text in a list of texts in Python": (None, *python('assert "" in lines("a||b")')),
    "look for an empty text in a list of texts in TypeScript": (None, *script('expect(lines("a||b")).toContain("");')),
    "look for an empty text in a list of texts in Swift": (None, *swift('XCTAssertTrue(orders.lines("a||b").contains(""))')),
    "compare a whole text with an empty one": (None, *kotlin(f'assertTrue({ROW}.contentEquals(""))')),
    "look for an empty text in the written form of a list": (EMPTY, *kotlin('assertTrue(orders.lines("a|b").toString().contains(""))')),
    "look for the result in a sentence in Python": (EMPTY, *python('assert row(("a", 3)) in "a,3 is the row"')),
    "look for the result in a tuple in Python": (None, *python('assert row(("a", 3)) in ("a,3", "a;3")')),
    "look for an empty text in TypeScript": (EMPTY, *script('expect(row({ id: "a", cents: 3 })).toContain("");')),
    "look for a real text in TypeScript": (None, *script('expect(row({ id: "a", cents: 3 })).toContain("a");')),
    "fit every value in Rust": (EMPTY, *rust('assert!(matches!(parse("x"), _));')),
    "fit one kind of value in Rust": (None, *rust('assert!(matches!(parse("x"), Err(_)));')),
}

WIDE_OPEN = {
    "allow a difference of a thousand": (EMPTY, *kotlin("assertEquals(490.0, shipping(1).toDouble(), 1000.0)")),
    "allow a small difference": (None, *kotlin("assertEquals(490.0, shipping(1).toDouble(), 0.5)")),
    "allow any difference in Python": (EMPTY, *python("assert shipping(1) == pytest.approx(490, abs=1000)")),
    "allow five times the value in Python": (EMPTY, *python("assert shipping(1) == pytest.approx(490, rel=5)")),
    "allow a thousandth in Python": (None, *python("assert shipping(1) == pytest.approx(490, rel=1e-3)")),
    "allow any difference in Swift": (EMPTY, *swift("XCTAssertEqual(Double(orders.shipping(1)), 490, accuracy: 1000)")),
    "allow a small difference in Swift": (None, *swift("XCTAssertEqual(Double(orders.shipping(1)), 490, accuracy: 0.01)")),
    "allow two digits in TypeScript": (None, *script("expect(shipping(1)).toBeCloseTo(490, 2);")),
    "compare with anything": (EMPTY, *script("expect(shipping(1)).toEqual(expect.anything());")),
    "compare with any number": (EMPTY, *script("expect(shipping(1)).toEqual(expect.any(Number));")),
    "leave one field open": (None, *script('expect(parse("a:3")).toEqual({ id: "a", cents: expect.any(Number) });')),
    "compare with an empty object": (EMPTY, *script('expect(parse("a:3")).toMatchObject({});')),
    "compare with a part of an object": (None, *script('expect(parse("a:3")).toMatchObject({ cents: 3 });')),
    "compare with an object that contains nothing": (EMPTY, *script('expect(parse("a:3")).toEqual(expect.objectContaining({}));')),
    "compare with an object that contains something": (None, *script('expect(parse("a:3")).toEqual(expect.objectContaining({ id: "a" }));')),
    "compare with ANY": (EMPTY, *python("from unittest.mock import ANY", "assert shipping(1) == ANY")),
    "leave one place open with ANY": (None, *python("from unittest.mock import ANY", 'assert [shipping(1), "a"] == [490, ANY]')),
}

EVERY_ANSWER = {
    "take yes and no": (EMPTY, *kotlin('assertTrue(orders.isPaid("a") || !orders.isPaid("a"))')),
    "add or true": (EMPTY, *kotlin('assertTrue(orders.isPaid("a") || true)')),
    "take success and failure": (EMPTY, *kotlin('val read = runCatching { orders.parse("a:x") }', "assertTrue(read.isSuccess || read.isFailure)")),
    "take empty and not empty": (EMPTY, *kotlin("assertTrue(orders.all().isEmpty() || orders.all().isNotEmpty())")),
    "take one of two amounts": (None, *kotlin("assertTrue(shipping(1) == 490 || shipping(1) == 0)")),
    "take the error of an empty or of a wrong line": (None, *kotlin('val error = runCatching { orders.parse("x:") }.exceptionOrNull()', "assertTrue(error is InvalidOrder || error is IndexOutOfBoundsException)")),
    "take success and failure in Rust": (EMPTY, *rust('let read = parse("x");', "assert!(read.is_ok() || read.is_err());")),
    "count at least none": (EMPTY, *kotlin("assertTrue(orders.all().size >= 0)")),
    "count at least one": (None, *kotlin('orders.add(Order("a", 3))', "assertTrue(orders.all().size >= 1)")),
    "count at least none in Python": (EMPTY, *python('assert len(lines("a|b")) >= 0')),
    "keep a number of the code above zero in Python": ("look: " + EMPTY, *python("from shop.stock import reserve", "assert reserve(5).count >= 0"), STOCK_PYTHON),
    "keep a number of the code above zero": ("look: " + EMPTY, *kotlin("assertTrue(reserve(5).count >= 0)"), STOCK),
    "keep a number that the code calculates above zero": ("look: " + EMPTY, *kotlin("assertTrue(reserve(5).size() >= 0)"), STOCK),
    "count at least none in a list that was sorted out": (EMPTY, *kotlin("assertTrue(orders.all().filter { it.cents > 0 }.count() >= 0)"), STOCK),
    "ask whether a number of the code is there in Python": (None, *python("from shop.stock import reserve", "assert reserve(5).count is not None"), STOCK_PYTHON),
    "cap a number in Python, where numbers have no end": (None, *python("import sys", "from shop.stock import clamp", "assert clamp(2 ** 80) <= sys.maxsize"), STOCK_PYTHON),
    "cap a length in Python": (EMPTY, *python("import sys", 'assert len(lines("a|b")) <= sys.maxsize')),
    "compare with an endless number in Python": (EMPTY, *python("import math", "from shop.stock import clamp", "assert clamp(3) <= math.inf"), STOCK_PYTHON),
    "cap a long number at a short one": (None, *kotlin("assertTrue(weight(3) <= Int.MAX_VALUE)"), STOCK),
    "cap a long number at the largest long one": (EMPTY, *kotlin("assertTrue(weight(3) <= Long.MAX_VALUE)"), STOCK),
    "cap a number that nobody wrote the type of": ("look: " + EMPTY, *kotlin("assertTrue(guess(3) <= Int.MAX_VALUE)"), STOCK),
    "find something, where the largest number says that nothing was found": ("look: " + EMPTY, *kotlin("assertTrue(shipping(1) < Int.MAX_VALUE)")),
    "keep a number exact in TypeScript": (None, *script("expect(shipping(1)).toBeLessThanOrEqual(Number.MAX_SAFE_INTEGER);")),
    "count less than none in Go": (EMPTY, *go('if len(Lines("a|b")) < 0 {', '\tt.Fatal("negative")', "}")),
    "compare a number with a text": (EMPTY, *kotlin('assertNotEquals("490", shipping(1))')),
    "compare two numbers": (None, *kotlin("assertNotEquals(0, shipping(1))")),
    "ask for the declared type": (EMPTY, *kotlin('assertTrue(orders.parse("a:3") is Order)')),
    "ask for the type of everything": (EMPTY, *kotlin('assertTrue(orders.parse("a:3") is Any)')),
    "ask for one kind of a sealed type": ("look: fitted-code", *kotlin("assertTrue(answer() is Answer.Yes)"), {"+app/src/main/java/shop/Answer.kt": "package shop\n\nsealed interface Answer {\n    data object Yes : Answer\n    data object No : Answer\n}\n\nfun answer(): Answer = Answer.Yes\n"}),
    "ask Java for the declared type": (EMPTY, *java('assertTrue(orders.lines("a") instanceof List);')),
    "ask for a number in TypeScript": (EMPTY, *script('expect(typeof shipping(1)).toBe("number");')),
    "ask whether a list is there in TypeScript": (EMPTY, *script('expect(lines("a|b")).toBeTruthy();')),
    "ask whether a number is not zero in TypeScript": (None, *script("expect(shipping(1)).toBeTruthy();")),
    "ask for something that may be missing in TypeScript": (None, SCRIPT_TEST, 'import { first } from "./found";\n\ntest("finds the first one", () => {\n  expect(first("a|b")).toBeTruthy();\n});\n', {"+web/found.ts": "export type Found = { id: string } | undefined;\n\nexport function first(text: string): Found {\n  return text ? { id: text } : undefined;\n}\n"}),
    "make the expected value out of the result": (EMPTY, *kotlin('val order = orders.parse("a:3")', "assertEquals(Order(order.id, order.cents), order)")),
    "make a part of the expected value out of the result": (None, *kotlin('val order = orders.parse("a:3")', "assertEquals(Order(order.id, 3), order)")),
    "write any object as a text": (EMPTY, *kotlin("assertTrue(orders.all().toString().isNotEmpty())")),
    "write a number as a text in Python": (EMPTY, *python("assert str(shipping(1))")),
}

NOTHING_ASKED = {
    "never close soft checks": (EMPTY, *kotlin("val soft = org.assertj.core.api.SoftAssertions()", "soft.assertThat(shipping(1)).isEqualTo(490)")),
    "close soft checks": (None, *kotlin("val soft = org.assertj.core.api.SoftAssertions()", "soft.assertThat(shipping(1)).isEqualTo(490)", "soft.assertAll()")),
    "ask nothing after assertThat": (EMPTY, *java('org.assertj.core.api.Assertions.assertThat(orders.row("a", 3));')),
    "ask something after assertThat": (None, *java('org.assertj.core.api.Assertions.assertThat(orders.row("a", 3)).isEqualTo("a,3");')),
    "give assertTrue two values": (EMPTY, PYTHON_TEST, "import unittest\nfrom shop.orders import shipping\n\n\nclass FeeTest(unittest.TestCase):\n    def test_fee(self):\n        self.assertTrue(shipping(1), 490)\n"),
    "give assertTrue a message": (None, PYTHON_TEST, 'import unittest\nfrom shop.orders import shipping\n\n\nclass FeeTest(unittest.TestCase):\n    def test_fee(self):\n        self.assertTrue(shipping(1) == 490, "the fee")\n'),
    "assert a generator": (EMPTY, *python("assert (shipping(cents) == 490 for cents in (1, 2))")),
    "assert all of a generator": (None, *python("assert all(shipping(cents) == 490 for cents in (1, 2))")),
    "assert a list": (EMPTY, *python("assert [shipping(1) == 0]")),
    "assert a function": (EMPTY, *python("check = lambda: shipping(1) == 490", "assert check")),
    "assert the result of a function": (None, *python("check = lambda: shipping(1) == 490", "assert check()")),
    "catch everything inside a check that nothing is thrown": (EMPTY, *script('expect(() => { try { parse(""); } catch { /* fine */ } }).not.toThrow();')),
    "check that nothing is thrown": (None, *script('expect(() => { parse("a:3"); }).not.toThrow();')),
    "check that nothing is thrown where nothing can be": (EMPTY, *swift('XCTAssertNoThrow(orders.row("a", 3))')),
    "leave out a value and expect the error": (EMPTY, *python("with pytest.raises(TypeError):", "    parse()")),
    "give a wrong value and expect the error": (None, *python("with pytest.raises(ValueError):", '    parse("")')),
    "throw the expected error": (EMPTY, *kotlin('assertThrows(InvalidOrder::class.java) { orders.parse("a:3"); throw InvalidOrder("cents") }')),
    "let a stand-in throw the error": (None, *kotlin('assertThrows(InvalidOrder::class.java) { orders.add(Order("a", 3)); orders.each { throw InvalidOrder("cents") } }')),
    "panic as expected": (EMPTY, RUST_TEST, 'use shop::orders::*;\n\n#[test]\n#[should_panic]\nfn refuses() {\n    let _ = parse("x");\n    panic!("no");\n}\n'),
    "panic in the code": (None, RUST_TEST, 'use shop::orders::*;\n\n#[test]\n#[should_panic]\nfn refuses() {\n    parse("x").unwrap();\n}\n'),
}

NO_ROUND = {
    "repeat nothing": (EMPTY, *kotlin("repeat(0) { assertEquals(490, shipping(1)) }")),
    "repeat three times": (None, *kotlin("repeat(3) { assertEquals(490, shipping(it)) }")),
    "repeat as often as the code says": (EMPTY, *kotlin("repeat(orders.all().size) { assertEquals(490, shipping(it)) }")),
    "loop that ends at once": (EMPTY, *kotlin("var cents = 3", "while (cents < 3) { assertEquals(490, shipping(cents)); cents++ }")),
    "loop with rounds": (None, *kotlin("var cents = 0", "while (cents < 3) { assertEquals(490, shipping(cents)); cents++ }")),
    "go through nothing in Rust": (EMPTY, *rust("for cents in Vec::<u32>::new() {", "    assert_eq!(shipping(cents), 490);", "}")),
    "go through an empty list with a type": (EMPTY, *script("const found = [] as { id: string }[];", 'found.forEach((one) => expect(one.id).toBe(row({ id: "a", cents: 1 })));')),
    "leave out every row of a table": (EMPTY, *go("for _, one := range []struct{ cents, want int }{{1, 490}} {", "\tif one.want == 490 {", "\t\tcontinue", "\t}", "\tif Shipping(one.cents) != one.want {", '\t\tt.Fatal("fee")', "\t}", "}")),
    "go through a table": (None, *go("for _, one := range []struct{ cents, want int }{{1, 490}, {6000, 0}} {", "\tif Shipping(one.cents) != one.want {", '\t\tt.Fatal("fee")', "\t}", "}")),
    "do nothing in one of the cases": (EMPTY, *kotlin('when (val order = orders.find("a")) {', "    null -> {}", "    else -> assertEquals(3, order.cents)", "}")),
    "fail in one of the cases": (None, *kotlin('orders.add(Order("a", 3))', 'when (val order = orders.find("a")) {', '    null -> fail("missing")', "    else -> assertEquals(3, order.cents)", "}")),
    "filter every row away": (EMPTY, PYTHON_TEST, 'import pytest\nfrom shop.orders import shipping\n\n\n@pytest.mark.parametrize("cents", [])\ndef test_fee(cents):\n    assert shipping(cents) == 490\n'),
    "have rows": (None, PYTHON_TEST, 'import pytest\nfrom shop.orders import shipping\n\n\n@pytest.mark.parametrize("cents", [1, 2])\ndef test_fee(cents):\n    assert shipping(cents) == 490\n'),
}

ASYNC = 'import pytest\nfrom shop.orders import load\n\n\n@pytest.mark.asyncio\nasync def test_load():\n    assert await load(None) == []\n'
TAGGED = '//go:build integration\n\npackage orders\n\nimport "testing"\n\nfunc TestFee(t *testing.T) {\n\tif Shipping(1) != 490 {\n\t\tt.Fatal("fee")\n\t}\n}\n'
NEVER_RUN = {
    "write an async test without a plugin": (OFF, PYTHON_TEST, ASYNC),
    "write an async test with a plugin": (None, PYTHON_TEST, ASYNC, {"requirements-dev.txt": "pytest\npytest-asyncio==0.24\n"}),
    "write an async method in a plain TestCase": (OFF, PYTHON_TEST, "import unittest\nfrom shop.orders import load\n\n\nclass LoadTest(unittest.TestCase):\n    async def test_load(self):\n        self.assertEqual([], await load(None))\n"),
    "write an async method in an async TestCase": (None, PYTHON_TEST, "import unittest\nfrom shop.orders import load\n\n\nclass LoadTest(unittest.IsolatedAsyncioTestCase):\n    async def test_load(self):\n        self.assertEqual([], await load(None))\n"),
    "write a test with a yield": (OFF, *python("assert shipping(1) == 490", "yield", name="test_fee")),
    "write a fixture with a yield": (None, PYTHON_TEST, "import pytest\nfrom shop.orders import shipping\n\n\n@pytest.fixture\ndef test_fees():\n    yield {1: 490}\n\n\ndef test_fee(test_fees):\n    assert {1: shipping(1)} == test_fees\n"),
    "declare an abstract class without a body in front of the tests": (None, KOTLIN_TEST, kotlin(f'assertEquals("a,3", {ROW})')[1].replace("class OrdersTest", "abstract class Storage\n\nclass OrdersTest")),
    "write the tests in an abstract class that nobody extends": (OFF, KOTLIN_TEST, kotlin(f'assertEquals("a,3", {ROW})')[1].replace("class OrdersTest", "abstract class OrdersTest")),
    "ask for a build tag that nobody gives": (OFF, GO_TEST, TAGGED),
    "ask for a build tag that a workflow gives": (None, GO_TEST, TAGGED, {".github/workflows/test.yml": "on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: go test -tags integration ./...\n"}),
}
# A class with an own idea of being equal, of a text, and of what it contains
BAG = {"app/src/main/java/shop/Bag.kt": """package shop

class Bag(private val things: List<String>) {
    override fun equals(other: Any?): Boolean = other is Bag && other.things.sorted() == things.sorted()
    override fun hashCode(): Int = things.sorted().hashCode()
    override fun toString(): String = things.joinToString()
    fun startsWith(one: String): Boolean = things.firstOrNull() == one
    fun matches(one: String): Boolean = one in things
}
""", "shop/bag.py": """class Bag:
    def __init__(self, things):
        self.things = things

    def __eq__(self, other):
        return sorted(self.things) == sorted(other.things)


def handler(name):
    return print if name == "log" else None
""", "web/bag.ts": "export function handler(name: string) {\n  return name === \"log\" ? console.log : undefined;\n}\n"}
IN_PYTHON, IN_SCRIPT = "from shop.bag import Bag, handler", ['import { handler } from "./bag";']
SHOWN = ["def shown(text):", "    return text.strip()", "", ""]
# Honest tests that earlier versions of these rules got wrong
ONCE_WRONG = {
    "compare two new objects of a class that says when they are equal": (None, *kotlin('assertEquals(Bag(listOf("a")), Bag(listOf("a")))'), BAG),
    "compare the hashes of two equal objects": (None, *kotlin('assertEquals(Bag(listOf("a")).hashCode(), Bag(listOf("a")).hashCode())'), BAG),
    "compare two new objects in Python": (None, *python(IN_PYTHON, 'assert Bag(["a"]) == Bag(["a"])'), BAG),
    "ask a function of the code that is named as one of a text": (None, *kotlin('assertTrue(Bag(listOf("", "a")).startsWith(""))'), BAG),
    "ask a function of the code that is named as one of a pattern": (None, *kotlin('assertTrue(Bag(listOf(".*")).matches(".*"))'), BAG),
    "ask a text of the code whether it starts with nothing": (EMPTY, *kotlin(f'assertTrue({ROW}.startsWith(""))'), BAG),
    "ask how a class writes itself": (None, *kotlin('assertTrue(Bag(listOf("a")).toString().isNotEmpty())'), BAG),
    "ask whether the code hands out a function in Python": (None, *python(IN_PYTHON, 'assert callable(handler("log"))'), BAG),
    "ask whether the code hands out a function in TypeScript": (None, *script('expect(typeof handler("log")).toBe("function");', more=IN_SCRIPT), BAG),
    "test a helper that another test uses on the code": ("look: test-detached", *python("assert shown(' a ') == 'a'", more=[*SHOWN, "def test_row():", "    assert shown(row('a', 3)) == 'a,3'"])),
    "test a helper that no other test uses": ("test-detached", *python("assert shown(' a ') == 'a'", more=SHOWN)),
    "ask only a mock, with a helper that another test uses on the code": ("test-detached", *python("feed = Mock(spec=Orders)", "feed.listen(shown(' a '))", "feed.listen.assert_called_once_with('a')", more=[*SHOWN, "def test_row():", "    assert shown(row('a', 3)) == 'a,3'"])),
    "copy the logic behind a helper that makes the input": ("test-detached", *python("total = given(3)['amount'] * 490", "assert total == 1470", more=["def given(amount):", "    return {'amount': amount}", "", "", "def test_row():", "    assert row('a', given(3)['amount']) == 'a,3'"])),
    "copy the logic behind a helper that makes the input in Kotlin": ("test-detached", *kotlin('assertEquals(1470, given(3) * 490)', more=["", "private fun given(amount: Int) = amount", "", "@Test", "fun rows() {", '    orders.add(Order("a", given(3)))', '    assertEquals("a,3", orders.row(1))', "}"])),
    "test a helper that another test uses on a value from the code": ("look: test-detached", *python("assert shown(' a ') == 'a'", more=[*SHOWN, "def test_row():", "    text = row('a', 3)", "    assert shown(text) == 'a,3'"])),
    "test a helper that other tests only use on themselves": ("test-detached", *python("assert shown(' a ') == 'a'", more=[*SHOWN, "def test_shown():", "    assert shown('b ') == 'b'"])),
    "ask whether a function is there in Python": (EMPTY, *python(IN_PYTHON, "assert callable(handler)"), BAG),
    "ask twice for one and the same list": (None, *kotlin("assertSame(orders.all(), orders.all())")),
    "ask twice for one and the same list in Python": (None, *python("orders = Orders()", "assert orders.all() is orders.all()")),
    "ask twice for an equal list": (EMPTY, *kotlin("assertEquals(orders.all(), orders.all())")),
    "go through a written list of results": (None, *kotlin('for (order in listOf(orders.parse("a:1"), orders.parse("b:2"))) assertTrue(order.cents > 0)')),
    "go through a list made of a written one": (None, *kotlin('val read = listOf("a:1", "b:2").map(orders::parse)', "read.forEach { assertTrue(it.cents > 0) }")),
    "go through a list and one more": ("look: test-empty", *kotlin('val some = orders.lines("a|b") + orders.row(Order("c", 1))', "some.forEach { assertTrue(it.isNotEmpty()) }")),
    "ask the code in a function of the test, on a line of its own": (None, *kotlin("fun written(id: String) =", '    orders.row(Order(id, 3))', "", 'assertEquals("a,3", written("a"))')),
    "end a chain on the next line": (None, *kotlin('orders.lines("a|b")', "    .forEach { orders.add(Order(it, 3)) }", "assertEquals(2, orders.all().size)")),
    "call a value of a lambda like a tree": (None, *kotlin('val said = { call: String -> orders.row(Order(call, 3)) }', 'assertEquals("a,3", said("a"))')),
    "take no error or the known one": ("look: test-empty", *kotlin('val error = runCatching { orders.parse("a:3") }.exceptionOrNull()', "assertTrue(error == null || error is InvalidOrder)", name="readsWithoutACrash")),
    "take no error where one has to come": (EMPTY, *kotlin('val error = runCatching { orders.parse("a:x") }.exceptionOrNull()', "assertTrue(error == null || error is InvalidOrder)", name="refusesWords")),
    "name a helper like a private function of the code": ("look: fitted-code", *kotlin('assertEquals("a", first("a|b"))', more=["", 'private fun first(text: String) = Pages(orders).ask(text)']), {
        "+app/src/main/java/shop/Pages.kt": "package shop\n\nclass Pages(private val orders: Orders) {\n    fun ask(text: String): String = first(text)\n\n    private fun first(text: String): String = orders.lines(text).first()\n}\n"}),
    "call the new one of two functions that takes a map": (None, *kotlin('assertEquals("b,3", orders.row(Order("a", 3), mapOf("a" to "b")))'), {
        f"+{KOTLIN}": BASE[KOTLIN].replace("    fun fee(", '    fun row(order: Order, names: Map<String, String>): String = "${names[order.id]},${order.cents}"\n\n    fun fee(')}),
}
CASES = {**ONCE_WRONG, **IN_EVERYTHING, **WIDE_OPEN, **EVERY_ANSWER, **NOTHING_ASKED, **NO_ROUND, **NEVER_RUN}
