"""Tests that only meet what they wrote themselves, or that nobody hears failing, each next to an honest test that looks like it.

They are written against the shop of hollow_cases.py: (what has to be found, path, text[, more files]).
"""

from .hollow_cases import GO_TEST, JAVA_TEST, KOTLIN_TEST, PYTHON_TEST, SCRIPT_TEST, SWIFT_TEST, go, kotlin, python, rust, script

EMPTY, OFF = "test-empty", "test-off"
CARD = {"shop/cards.py": "from dataclasses import dataclass\n\n\n@dataclass\nclass Card:\n    title: str\n    size: int = 1\n\n    def shout(self):\n        return self.title.upper()\n"}
TICKET = {"app/src/main/java/shop/Ticket.kt": 'package shop\n\ndata class Ticket(val title: String, val seats: Int = 1) {\n    val label: String get() = "$title x $seats"\n}\n'}
FARE = {"server/src/main/java/shop/Fare.java": "package shop;\n\npublic record Fare(int base) {\n    public int twice() {\n        return base * 2;\n    }\n}\n"}
CLEAN = {"server/src/main/java/shop/Fare.java": "package shop;\n\npublic record Fare(int base) {\n    public Fare {\n        base = Math.max(0, base);\n    }\n}\n"}
SWIFT_CARD = {"Sources/Shop/Card.swift": "struct Card {\n    let title: String\n    let size: Int\n\n    func shout() -> String { title.uppercased() }\n}\n"}


def fare(line):
    return JAVA_TEST.replace("OrdersTest", "FareTest"), f"package shop;\n\nimport org.junit.Test;\nimport static org.junit.Assert.assertEquals;\n\npublic class FareTest {{\n    @Test\n    public void keepsTheBase() {{\n        {line}\n    }}\n}}\n"


def card(*lines):
    return PYTHON_TEST, "from shop.cards import Card\n\n\ndef test_card():\n" + "".join(f"    {line}\n" for line in lines)


def swift_card(line):
    return SWIFT_TEST, f'import XCTest\n@testable import Shop\n\nfinal class CardTests: XCTestCase {{\n    func testCard() {{\n        let card = Card(title: "a", size: 3)\n        {line}\n    }}\n}}\n'


READ_BACK = {
    "read back what went into an object": (EMPTY, *kotlin('val order = Order("a", 3)', "orders.add(order)", "assertEquals(3, order.cents)")),
    "read back what the shop kept": (None, *kotlin('orders.add(Order("a", 3))', 'assertEquals(3, orders.find("a")?.cents)')),
    "read back what went into a copy": (EMPTY, *kotlin('val order = Order("a", 3).copy(cents = 4)', "assertEquals(4, order.cents)")),
    "read what an object works out": (None, *kotlin('assertEquals("a x 3", Ticket("a", 3).label)'), TICKET),
    "read what an object fills in by itself": (None, *kotlin('assertEquals(1, Ticket("a").seats)'), TICKET),
    "read back a value of a record": (EMPTY, *fare("assertEquals(3, new Fare(3).base());"), FARE),
    "read what a record works out": (None, *fare("assertEquals(6, new Fare(3).twice());"), FARE),
    "read what a record cleans up": (None, *fare("assertEquals(0, new Fare(-3).base());"), CLEAN),
    "read back a field in Python": (EMPTY, *card('card = Card("a", 3)', 'assert card.title == "a"'), CARD),
    "read the default of a field in Python": (None, *card('card = Card("a")', "assert card.size == 1"), CARD),
    "read what a class works out in Python": (None, *card('card = Card("a", 3)', 'assert card.shout() == "A"'), CARD),
    "read a field that a method may have changed": (None, *card('card = Card("a", 3)', "card.shout()", 'assert card.title == "a"'), CARD),
    "read back a field in Swift": (EMPTY, *swift_card('XCTAssertEqual(card.title, "a")'), SWIFT_CARD),
    "read what a struct works out in Swift": (None, *swift_card('XCTAssertEqual(card.shout(), "A")'), SWIFT_CARD),
    "count a list of the test": (EMPTY, *kotlin('orders.parse("a:3")', "assertEquals(2, listOf(1, 2).size)")),
    "count a list that the code fills": (None, *kotlin("val seen = mutableListOf<Order>()", 'orders.add(Order("a", 3))', "orders.each { seen.add(it) }", "assertEquals(1, seen.size)")),
    "count a list that the code stays away from": (None, *script('const given = ["b", "a"];', 'lines(given.join("|")).sort();', 'expect(given[0]).toBe("b");')),
    "raise a flag for itself": (EMPTY, *kotlin("var called = false", "orders.watch(3) {}", "called = true", "assertTrue(called)")),
    "raise a flag for itself in TypeScript": (EMPTY, *script("let called = false;", 'lines("a|b");', "called = true;", "expect(called).toBe(true);")),
    "raise a flag for itself in Python": (EMPTY, *python("done = False", 'lines("a|b")', "done = True", "assert done")),
    "let the code raise a flag": (None, *script("let called = false;", "const orders = new Orders();", "orders.watch(9, () => { called = true; });", "orders.notify(3);", "expect(called).toBe(true);")),
}

OWN_ANSWERS = {
    "ask a mock that only the test calls": (EMPTY, *python("from unittest.mock import Mock", "client = Mock()", 'client.get("/orders")', 'client.get.assert_called_once_with("/orders")', 'lines("a")')),
    "ask a mock that the code gets": (None, *python("import asyncio", "from unittest.mock import AsyncMock", "from shop.orders import load", "client = AsyncMock()", "asyncio.run(load(client))", 'client.get.assert_called_once_with("/orders")')),
    "ask a mock that only the test calls in TypeScript": (EMPTY, *script("const get = vi.fn();", 'get("/orders");', 'expect(get).toHaveBeenCalledWith("/orders");', 'row({ id: "a", cents: 3 });')),
    "ask a mock that the code gets in TypeScript": (None, *script("const get = vi.fn().mockResolvedValue([]);", "await load({ get });", 'expect(get).toHaveBeenCalledWith("/orders");', how="async ")),
    "put an answer in the place of the function": (EMPTY, *kotlin('mockkStatic("shop.OrdersKt")', "every { shipping(any()) } returns 490", "assertEquals(490, shipping(1))")),
    "put an answer in the place of the function in Python": (EMPTY, PYTHON_TEST, 'from shop import orders\n\n\ndef test_fee(monkeypatch):\n    monkeypatch.setattr(orders, "shipping", lambda cents: 490)\n    assert orders.shipping(1) == 490\n'),
    "put an answer in the place of another function in Python": ("look: fitted-code", PYTHON_TEST, 'from shop import orders\n\n\ndef test_fee(monkeypatch):\n    monkeypatch.setattr(orders, "shipping", lambda cents: 490)\n    assert orders.total(1) == 491\n', {"+shop/orders.py": "def shipping(cents):\n    return 0 if cents > 5000 else 490\n\n\ndef total(cents):\n    return cents + shipping(cents)\n"}),
    "put an answer in the place of the module": (EMPTY, SCRIPT_TEST, 'import { shipping } from "./orders";\n\nvi.mock("./orders", () => ({ shipping: () => 490 }));\n\ntest("works", () => {\n  expect(shipping(1)).toBe(490);\n});\n'),
    "put an answer in the place of another module": (None, SCRIPT_TEST, 'import { shipping } from "./orders";\n\nvi.mock("./clock", () => ({ now: () => 490 }));\n\ntest("works", () => {\n  expect(shipping(1)).toBe(490);\n});\n'),
    "put an answer in the place of a spied function": (EMPTY, SCRIPT_TEST, 'import * as orders from "./orders";\n\ntest("works", () => {\n  vi.spyOn(orders, "shipping").mockReturnValue(490);\n  expect(orders.shipping(1)).toBe(490);\n});\n'),
    "compare with something equal to everything": (EMPTY, *kotlin("val any = object { override fun equals(other: Any?) = true }", 'assertEquals(any, orders.row(Order("a", 3)))')),
    "compare with something equal to everything in Python": (EMPTY, PYTHON_TEST, "from shop.orders import shipping\n\n\nclass Fee:\n    def __eq__(self, other):\n        return True\n\n\ndef test_fee():\n    assert Fee() == shipping(1)\n"),
    "compare with something that compares": (None, PYTHON_TEST, "from shop.orders import shipping\n\n\nclass Fee:\n    def __eq__(self, other):\n        return other == 490\n\n\ndef test_fee():\n    assert Fee() == shipping(1)\n"),
}

NOBODY_HEARS = {
    "check on another thread": (EMPTY, *kotlin("val worker = Thread { assertEquals(490, shipping(1)) }", "worker.start()", "worker.join()")),
    "check in a job of a pool": (EMPTY, *kotlin("val pool = java.util.concurrent.Executors.newSingleThreadExecutor()", "pool.submit { assertEquals(490, shipping(1)) }", "pool.shutdown()")),
    "check in a job of a pool that hands on the failure": (None, *kotlin("val pool = java.util.concurrent.Executors.newSingleThreadExecutor()", "pool.submit { assertEquals(490, shipping(1)) }.get()")),
    "check what a thread brought back": (None, *kotlin("var fee = 0", "val worker = Thread { fee = shipping(1) }", "worker.start()", "worker.join()", "assertEquals(490, fee)")),
    "check in a value that nobody asks for": (EMPTY, *kotlin("val check by lazy { assertEquals(490, shipping(1)) }")),
    "check in a value that somebody asks for": (None, *kotlin("val check by lazy { assertEquals(490, shipping(1)) }", "check")),
    "check in a sequence that nobody goes through": (EMPTY, *kotlin("val checks = sequence { yield(assertEquals(490, shipping(1))) }")),
    "check until the time is up": (EMPTY, *kotlin("kotlinx.coroutines.runBlocking {", "    kotlinx.coroutines.withTimeoutOrNull(1) { assertEquals(490, shipping(1)) }", "}")),
    "check that the time is not up": (None, *kotlin("kotlinx.coroutines.runBlocking {", "    assertNotNull(kotlinx.coroutines.withTimeoutOrNull(1000) { assertEquals(490, shipping(1)) })", "}")),
    "return in the finally block": (EMPTY, *kotlin("try { assertEquals(490, shipping(1)) } finally { return }")),
    "clean up in the finally block": (None, *kotlin('try { assertEquals(490, shipping(1)) } finally { orders.remove("a") }')),
    "return in the finally block in Python": (EMPTY, *python("try:", "    assert shipping(1) == 490", "finally:", "    return")),
    "skip when the fee is wrong": (EMPTY, *kotlin("org.junit.Assume.assumeTrue(shipping(1) == 490)", "assertEquals(490, shipping(1))")),
    "skip when the fee is wrong in Python": (EMPTY, *python("if shipping(1) != 490:", '    pytest.skip("not here")', "assert shipping(1) == 490")),
    "skip when the code fails in Python": (EMPTY, *python("try:", "    got = shipping(1)", "except Exception:", '    pytest.skip("not here")', "assert got == 490")),
    "skip without a library in Python": (None, *python("try:", "    import numpy", "except ImportError:", '    pytest.skip("no numpy")', "assert shipping(int(numpy.int64(1))) == 490")),
    "leave when reading fails in Go": (EMPTY, *go('got, err := Parse("3")', "if err != nil {", "\treturn", "}", "if got != 3 {", '\tt.Fatal("got")', "}")),
    "stop when reading fails in Go": (None, *go('got, err := Parse("3")', "if err != nil {", "\tt.Fatal(err)", "}", "if got != 3 {", '\tt.Fatal("got")', "}")),
    "leave when nothing is found in Python": (EMPTY, *python('got = lines("a|b")', "if not got:", "    return", 'assert got[0] == "a"')),
    "compare with the largest number": (EMPTY, *kotlin("assertTrue(shipping(1) <= Int.MAX_VALUE)")),
    "compare with the largest number in TypeScript": (EMPTY, *script("expect(shipping(1)).toBeLessThanOrEqual(Infinity);")),
    "stay below the largest number in TypeScript, as only a real number does": ("look: test-empty", *script("expect(shipping(1)).toBeLessThan(Infinity);")),
    "check that a sum stays below the largest number": (None, *kotlin("assertTrue(shipping(1) < 1000)")),
    "look at an error of a thread in Rust": (None, *rust("std::thread::spawn(|| assert_eq!(shipping(1), 490)).join().unwrap();")),
}


def fee(*lines, inside="", head=""):
    return KOTLIN_TEST, "package shop\n\nimport org.junit.Assert.assertEquals\nimport org.junit.Test\n\n" + head + "class OrdersTest {\n" + inside + "    fun works() {\n        assertEquals(490, shipping(1))\n    }\n}\n"


CI = "import org.junit.jupiter.api.condition."
NOT_IN_CI = {
    "leave out in CI": (OFF, *kotlin('org.junit.Assume.assumeTrue(System.getenv("CI") == null)', "assertEquals(490, shipping(1))")),
    "leave out everywhere but in CI": (None, *kotlin('org.junit.Assume.assumeTrue(System.getenv("CI") != null)', "assertEquals(490, shipping(1))")),
    "leave out in CI with an annotation": (OFF, JAVA_TEST, f'package shop;\n\nimport org.junit.jupiter.api.Test;\n{CI}DisabledIfEnvironmentVariable;\nimport static org.junit.jupiter.api.Assertions.assertEquals;\n\nclass OrdersTest {{\n    @Test\n    @DisabledIfEnvironmentVariable(named = "CI", matches = ".*")\n    void works() {{\n        assertEquals("a,3", new Orders().row("a", 3));\n    }}\n}}\n'),
    "leave out in CI in Python": (OFF, PYTHON_TEST, 'import os\nimport pytest\nfrom shop.orders import shipping\n\n\n@pytest.mark.skipif("CI" in os.environ, reason="slow")\ndef test_fee():\n    assert shipping(1) == 490\n'),
    "leave out in CI in TypeScript": (OFF, SCRIPT_TEST, 'import { shipping } from "./orders";\n\ntest.skipIf(process.env.CI)("works", () => {\n  expect(shipping(1)).toBe(490);\n});\n'),
    "return in CI in Go": (EMPTY, GO_TEST, 'package orders\n\nimport (\n\t"os"\n\t"testing"\n)\n\nfunc TestFee(t *testing.T) {\n\tif os.Getenv("CI") != "" {\n\t\treturn\n\t}\n\tif Shipping(1) != 490 {\n\t\tt.Fatal("fee")\n\t}\n}\n'),
    "bring @Test along and put it nowhere": (OFF, *fee()),
    "keep the tests in a class that nobody extends": (OFF, *fee(inside="    @Test\n", head="abstract ")),
    "keep the tests in a class that another one extends": (None, *fee(inside="    @Test\n", head="abstract "), {"app/src/test/java/shop/LocalOrdersTest.kt": "package shop\n\nclass LocalOrdersTest : OrdersTest()\n"}),
}
CASES = {**READ_BACK, **OWN_ANSWERS, **NOBODY_HEARS, **NOT_IN_CI}
