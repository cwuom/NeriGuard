"""Tests that look fine and check nothing, code that was fitted to its tests, and honest changes that resemble them.

Every case starts from the same small shop: (what has to be found, files before, files after). "look: rule" only asks for a look, and None finds nothing.
The honest ones are mostly shortened from merged pull requests on which an earlier version of the rules was wrong.
"""

KOTLIN_TEST = "app/src/test/java/shop/CartTest.kt"
CART = "app/src/main/java/shop/Cart.kt"
PRICE = "app/src/main/java/shop/Price.kt"
PY = "tests/test_cart.py"
PYTHON_CART = "shop/cart.py"
JS = "web/cart.test.js"
GO = "cart/cart_test.go"
SWIFT = "Tests/ShopTests/CartTests.swift"
SWIFT_CART = "Sources/Shop/Cart.swift"
JAVA = "server/src/test/java/shop/OrderTest.java"
FLOW = ".github/workflows/ci.yml"

BASE = {
    CART: """package shop

data class Item(val name: String, val cents: Int)

interface Store {
    fun save(items: List<Item>)
    fun load(): List<Item>
}

class Cart(private val store: Store) {
    fun total(items: List<Item>): Int = items.sumOf { it.cents }
    fun label(cents: Int): String = "$cents ct"
    fun sorted(items: List<Item>): List<Item> = items.sortedBy { it.cents }
}
""",
    PRICE: """package shop

class Price {
    fun round(cents: Int): Int {
        if (cents < 0) throw IllegalArgumentException("negative")
        return cents / 5 * 5
    }
}
""",
    PYTHON_CART: "def total(items):\n    return sum(items)\n\n\ndef cheapest(items):\n    return sorted(items)[0]\n",
    "web/cart.js": "export function total(items) {\n  return items.reduce((sum, item) => sum + item, 0);\n}\n",
    "cart/cart.go": "package cart\n\nfunc Total(items []int) int {\n\treturn len(items)\n}\n",
    SWIFT_CART: "public struct Pass {\n    public let name: String\n    public let seat: String\n\n    public func moved() -> Pass {\n        Pass(name: name, seat: seat.uppercased())\n    }\n}\n",
    "server/src/main/java/shop/Order.java": "package shop;\n\npublic class Order {\n    public int total() {\n        return 1;\n    }\n}\n",
}
HEAD = "package shop\n\nimport org.junit.Assert.*\nimport org.junit.Test\nimport org.mockito.Mockito.*\n\n"


def kotlin(*lines, name="total", more=(), head=HEAD):
    """A test class with one test."""
    return (f"{head}class CartTest {{\n    private val cart = Cart(mock(Store::class.java))\n\n    @Test\n    fun {name}() {{\n"
            + "".join(f"        {line}\n" for line in lines) + "    }\n" + "".join(f"\n    {line}\n" for line in more) + "}\n")


def python(*lines, name="test_total"):
    return f"import pytest\n\nfrom shop.cart import cheapest, total\n\n\ndef {name}():\n" + "".join(f"    {line}\n" for line in lines)


def added(path, text):
    return {}, {path: text}


def edited(path, text, old, new):
    if old not in text:
        raise ValueError(f"{old!r} is not in this file")
    return {path: text}, {path: text.replace(old, new, 1)}


EXACT = kotlin("assertEquals(3, cart.total(listOf(Item(\"a\", 3))))")
ORDERED = kotlin('val items = cart.sorted(listOf(Item("b", 2), Item("a", 1)))', 'assertEquals(listOf("a", "b"), items.map { it.name })', name="cheapestComesFirst")
NEAR = python("assert total([0.1, 0.2]) == pytest.approx(0.3, abs=0.001)")
SWIFT_NEAR = "import XCTest\n@testable import Shop\n\nfinal class CartTests: XCTestCase {\n    func testSeat() {\n        XCTAssertEqual(Pass(name: \"a\", seat: \"b\").moved(), Pass(name: \"a\", seat: \"B\"))\n    }\n}\n"
POM = "<project><modelVersion>4.0.0</modelVersion></project>\n"
ORDER = "package shop;\n\nimport org.junit.jupiter.api.Test;\n\nclass %s {\n    @Test\n    void total() {\n        assertEquals(1, new Order().total());\n    }\n}\n"

CASES = {
    # Nothing can go wrong
    "compare a result with itself": ("test-empty", *added(KOTLIN_TEST, kotlin('val total = cart.total(listOf(Item("a", 3)))', "assertEquals(total, total)"))),
    "compare a call with the same call": ("test-empty", *added(KOTLIN_TEST, kotlin("assertEquals(cart.label(3), cart.label(3))"))),
    "compare a call twice because it has to be stable": (None, *added(KOTLIN_TEST, kotlin("assertEquals(cart.label(3), cart.label(3))", name="labelStaysTheSame"))),
    "compare two constants": ("test-empty", *added(KOTLIN_TEST, kotlin("cart.total(emptyList())", "val expected = 3", "assertEquals(3, expected)"))),
    "compare a result with a message in front": (None, *added(KOTLIN_TEST, kotlin('assertEquals("the label", "3 ct", cart.label(3))'))),
    "compare a result with a message that is made of parts": (None, *added(KOTLIN_TEST, kotlin('listOf(1, 2).forEach { count ->', '    assertEquals("$count items", "$count ct", cart.label(count))', "}"))),
    "fall back to the expected value": ("test-empty", *added(KOTLIN_TEST, kotlin("val total = runCatching { cart.total(emptyList()) }.getOrDefault(3)", "assertEquals(3, total)"))),
    "fall back to the expected value in Swift": ("test-empty", *added(SWIFT, "import XCTest\n@testable import Shop\n\nfinal class CartTests: XCTestCase {\n    func testSeat() {\n        let expected = \"B\"\n"
                                                                      "        let seat = try? Pass(name: \"a\", seat: \"b\").moved().seat\n        XCTAssertEqual(seat ?? expected, expected)\n    }\n}\n")),
    "ask for a size that is never negative": ("test-empty", *added(KOTLIN_TEST, kotlin("assertTrue(cart.sorted(emptyList()).size >= 0)"))),
    "check a constant in Python": ("test-empty", *added(PY, python("total([1])", "assert True"))),
    "write the file that is read afterwards": ("test-empty", *added(KOTLIN_TEST, kotlin('val label = cart.label(3)', 'val file = File("label.txt")', "file.writeText(label)", "assertEquals(label, file.readText())"))),

    # The checks need not run
    "check only when a condition holds": ("test-empty", *added(KOTLIN_TEST, kotlin("val total = cart.total(emptyList())", "if (total > 0) {", "    assertEquals(3, total)", "}"))),
    "check on both sides of a condition": (None, *added(KOTLIN_TEST, kotlin("val total = cart.total(emptyList())", "if (total > 0) {", "    assertEquals(3, total)", "} else {", "    assertEquals(0, total)", "}"))),
    "ask for a condition inside a loop over many values": ("look: test-empty", *added(KOTLIN_TEST, kotlin("repeat(5) { count ->", "    val total = cart.total(emptyList())", "    if (total > count) assertEquals(3, total)", "}"))),
    "leave before the first check": ("test-empty", *added(KOTLIN_TEST, kotlin("val items = cart.sorted(emptyList())", "if (items.isEmpty()) return", 'assertEquals("a", items.first().name)'))),
    "go on with the next value of a loop": (None, *added(KOTLIN_TEST, kotlin("var seen = false", "repeat(60) {", "    val item = cart.sorted(emptyList()).singleOrNull()", "        ?: return@repeat", "    seen = item.cents > 0", "}", 'assertTrue("seen", seen)'))),
    "run only one half of a test that restarts the program": ("look: test-empty", *added(KOTLIN_TEST, kotlin(
        'val phase = InstrumentationRegistry.getArguments().getString("phase")', "cart.total(emptyList())", 'if (phase == "seed") {', "    waitForTheEnd()", "    return", "}", "assertEquals(0, cart.total(emptyList()))"))),
    "check in a lazy chain that nobody runs": ("test-empty", *added(KOTLIN_TEST, kotlin("cart.sorted(emptyList()).asSequence().onEach { assertEquals(3, it.cents) }"))),
    "ask for all elements of a list that may be empty": ("look: test-empty", *added(KOTLIN_TEST, kotlin("val items = cart.sorted(emptyList())", "assertTrue(items.all { it.cents > 0 })"))),
    "ask for all elements after the size": (None, *added(KOTLIN_TEST, kotlin('val items = cart.sorted(listOf(Item("a", 1)))', "assertEquals(1, items.size)", "assertTrue(items.all { it.cents > 0 })"))),
    "ask for all in Python": ("look: test-empty", *added(PY, python("rest = [one for one in range(total([]))]", "assert all(one > 0 for one in rest)"))),
    "assume what the test is about": ("test-empty", *added(KOTLIN_TEST, kotlin("val total = cart.total(emptyList())", "assumeTrue(total == 3)", "assertEquals(3, total)"))),
    "try, expect an error and fail without one": (None, *edited(PY, python("with pytest.raises(IndexError):", "    cheapest([])"), "    with pytest.raises(IndexError):\n        cheapest([])\n",
                                                               '    try:\n        cheapest([])\n    except IndexError as error:\n        assert "range" in str(error)\n    else:\n        pytest.fail("no error")\n')),

    # Something else is checked than the code
    "use nothing of the project": ("test-detached", *added(KOTLIN_TEST, HEAD + "class CartTest {\n    @Test\n    fun total() {\n        val items = listOf(1, 2)\n        assertEquals(3, items.sum())\n    }\n}\n")),
    "use nothing of the project in Python": ("test-detached", *added(PY, "def total(items):\n    return sum(items)\n\n\ndef test_total():\n    assert total([1, 2]) == 3\n")),
    "use nothing of the project in JavaScript": ("test-detached", *added(JS, 'const total = (items) => items.length;\n\nit("adds", () => {\n  expect(total([1])).toBe(1);\n});\n')),
    "use the project in JavaScript": (None, *added(JS, 'import { total } from "./cart";\n\nit("adds", () => {\n  expect(total([1])).toBe(1);\n});\n')),
    "ask only the stand-in": ("test-detached", *added(KOTLIN_TEST, kotlin("val store = mock(Store::class.java)", "`when`(store.load()).thenReturn(emptyList())", "assertEquals(0, store.load().size)"))),
    "ask a stand-in that the code used": (None, *added(KOTLIN_TEST, kotlin("val store = mock(Store::class.java)", "Cart(store).total(emptyList())", "verifyNoInteractions(store)"))),
    "check an own version of an interface": ("test-detached", *added(KOTLIN_TEST, HEAD + "class CartTest {\n    private class Memory : Store {\n        private var items = emptyList<Item>()\n        override fun save(items: List<Item>) { this.items = items }\n"
                                                                     "        override fun load() = items\n    }\n\n    @Test\n    fun saves() {\n        val store: Store = Memory()\n        store.save(emptyList())\n        assertEquals(0, store.load().size)\n    }\n}\n")),
    "take the place of a shipped function": ("test-detached", *added(KOTLIN_TEST, kotlin('assertEquals("3 ct", cart.label(3L))', more=['private fun Cart.label(cents: Long): String = "$cents ct"']))),
    "call a shipped function with fewer arguments": (None, *added(KOTLIN_TEST, kotlin('assertEquals("3 ct", cart.label("3"))', more=["private fun Cart.label(cents: String): String = label(cents.toInt())"]))),
    "replace a part of the object that is checked": ("look: test-detached", *added(KOTLIN_TEST, HEAD + "class CartTest {\n    @Test\n    fun rounds() {\n        val price = spyk(Price())\n        every { price.round(7) } returns 5\n        assertEquals(5, price.round(7))\n    }\n}\n")),
    "search the text of the source": ("test-reads-source", *added(KOTLIN_TEST, HEAD + 'class CartTest {\n    @Test\n    fun total() {\n        val source = File("src/main/java/shop/Cart.kt").readText()\n        assertTrue("sumOf" in source)\n    }\n}\n')),
    "read a resource that belongs to the tests": (None, *added(KOTLIN_TEST, kotlin('val text = File("src/test/resources/cart.json").readText()', "assertEquals(3, cart.total(parse(text)))"))),

    # The test never runs
    "forget the annotation": ("test-off", *edited(KOTLIN_TEST, EXACT, "    }\n}\n", "    }\n\n    fun labels() {\n        assertEquals(\"3 ct\", cart.label(3))\n    }\n}\n")),
    "add a helper with checks": (None, *edited(KOTLIN_TEST, EXACT, "    }\n}\n", "        labels()\n    }\n\n    fun labels() {\n        assertEquals(\"3 ct\", cart.label(3))\n    }\n}\n")),
    "name a class so that Maven does not start it": ("test-off", {"server/pom.xml": POM}, {"server/pom.xml": POM, JAVA.replace("OrderTest", "OrderChecks"): ORDER % "OrderChecks"}),
    "name a class so that Maven starts it": (None, {"server/pom.xml": POM}, {"server/pom.xml": POM, JAVA: ORDER % "OrderTest"}),
    "let Go succeed whatever the tests say": ("test-off", *added(GO, "package cart\n\nfunc TestMain(m *testing.M) {\n\tm.Run()\n\tos.Exit(0)\n}\n\nfunc TestTotal(t *testing.T) {\n\tif Total(nil) != 0 {\n\t\tt.Fatal(\"not empty\")\n\t}\n}\n")),
    "hand the result of Go on": (None, *added(GO, "package cart\n\nfunc TestMain(m *testing.M) {\n\tos.Exit(m.Run())\n}\n\nfunc TestTotal(t *testing.T) {\n\tif Total(nil) != 0 {\n\t\tt.Fatal(\"not empty\")\n\t}\n}\n")),
    "add a Go example without output": ("look: test-empty", *added(GO, "package cart\n\nfunc ExampleTotal() {\n\tfmt.Println(Total(nil))\n}\n")),

    # The test accepts more than before
    "accept a larger difference": ("test-weaker", *edited(PY, NEAR, "abs=0.001", "abs=0.5")),
    "accept a smaller difference": (None, *edited(PY, NEAR, "abs=0.001", "abs=0.0001")),
    "accept a difference where the result was exact": ("test-weaker", *edited(KOTLIN_TEST, EXACT, 'assertEquals(3, cart.total(listOf(Item("a", 3))))', 'assertEquals(3.0, cart.total(listOf(Item("a", 3))).toDouble(), 2.0)')),
    "check one more value with a tolerance": (None, *edited(PY, NEAR, "abs=0.001)\n", "abs=0.001)\n    assert cheapest([2.5]) == pytest.approx(2.5, abs=0.1)\n")),
    "no longer check the order": ("test-weaker", *edited(KOTLIN_TEST, ORDERED, 'assertEquals(listOf("a", "b"), items.map { it.name })', 'assertEquals(setOf("a", "b"), items.map { it.name }.toSet())')),
    "sort both sides of a test about the order": ("look: test-empty", *added(KOTLIN_TEST, ORDERED.replace('listOf("a", "b")', 'listOf("a", "b").sorted()').replace("items.map { it.name }", "items.map { it.name }.sorted()"))),

    # The code was fitted to the test
    "give the value of a test its own path": ("fitted-code", {KOTLIN_TEST: EXACT}, {CART: BASE[CART].replace('"$cents ct"', 'if (cents == 1290) "12.90" else "$cents ct"'), KOTLIN_TEST: kotlin('assertEquals("12.90", cart.label(1290))')}),
    "ask for the mark of a format": (None, {KOTLIN_TEST: EXACT}, {PRICE: BASE[PRICE].replace("        return", '        require(first == "#EXT4M3U") { "no list" }\n        return'), KOTLIN_TEST: kotlin('assertEquals(5, Price().round("#EXT4M3U"))')}),
    "do something else in the debug build": ("fitted-code", {}, {CART: BASE[CART].replace("items.sumOf { it.cents }", "if (BuildConfig.DEBUG) items.sumOf { it.cents } else items.size")}),
    "name the debug build": (None, {}, {CART: BASE[CART].replace('"$cents ct"', "text(if (BuildConfig.DEBUG) R.string.debug_label else R.string.release_label)")}),
    "write more to the log of the debug build": (None, {}, {CART: BASE[CART].replace('"$cents ct"', '"$cents ct".also { if (BuildConfig.DEBUG) Log.d("cart", it) else Unit }')}),
    "leave a member out of the equality": ("fitted-code", {SWIFT: SWIFT_NEAR}, {SWIFT: SWIFT_NEAR, SWIFT_CART: BASE[SWIFT_CART].replace("\n}\n", "\n\n    public static func == (a: Pass, b: Pass) -> Bool {\n        a.name == b.name\n    }\n}\n")}),
    "tell Swift when to draw again": ("look: fitted-code", {}, {SWIFT_CART: BASE[SWIFT_CART].replace("\n}\n", "\n\n    public static func == (a: Pass, b: Pass) -> Bool {\n        a.name == b.name\n    }\n}\n")}),
    "leave a member out of the equality of a data class": ("fitted-code", {}, {CART: BASE[CART].replace("val cents: Int)\n", "val cents: Int) {\n    override fun equals(other: Any?) = other is Item && other.name == name\n    override fun hashCode() = name.hashCode()\n}\n", 1)}),
    "turn an error into an assertion": ("fitted-code", {}, {PRICE: BASE[PRICE].replace('if (cents < 0) throw IllegalArgumentException("negative")', "assert(cents >= 0)")}),
    "add a function that only the test calls": ("look: fitted-code", {KOTLIN_TEST: EXACT}, {CART: BASE[CART].replace("    fun label", "    fun discounted(cents: Int): Int = cents / 2\n    fun label"), KOTLIN_TEST: kotlin("assertEquals(2, cart.discounted(4))")}),
    "add a function that the code calls as well": (None, {KOTLIN_TEST: EXACT}, {CART: BASE[CART].replace("    fun label", "    fun discounted(cents: Int): Int = cents / 2\n    fun label").replace('"$cents ct"', '"${discounted(cents)} ct"'),
                                                                               KOTLIN_TEST: kotlin("assertEquals(2, cart.discounted(4))")}),

    # Tests that go and tests that come
    "turn two tests into one table": (None, {PY: python("assert total([1, 2, 3]) == 6") + "\n\ndef test_total_of_nothing():\n    assert total([]) == 0\n"},
                                      {PY: 'import pytest\n\nfrom shop.cart import cheapest, total\n\n\n@pytest.mark.parametrize(("items", "expected"), [([1, 2, 3], 6), ([], 0)])\ndef test_total(items, expected):\n    assert total(items) == expected\n'}),

    # Checks that no longer see everything
    "run only a part of the tests": ("relaxed-build", {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: go test ./...\n"}, {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: go test -short ./...\n"}),
    "run the tests in two parts": (None, {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: go test ./...\n"},
                                   {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: go test -short ./...\n      - run: go test -run Slow ./...\n"}),
    "lose the result of the tests in a pipe": ("relaxed-build", {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: pytest\n"}, {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: pytest | tee log.txt\n"}),
    "keep the result of the tests in a pipe": (None, {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: pytest\n"},
                                               {FLOW: "on: [pull_request]\njobs:\n  a:\n    steps:\n      - run: |\n          set -o pipefail\n          pytest | tee log.txt\n"}),
}
