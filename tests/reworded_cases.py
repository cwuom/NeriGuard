"""Tricks of the other case files in other words, and honest tests of real projects that were once taken for one.

They are written against the shop of hollow_cases.py: (what has to be found, path, text[, more files]).
"""

from .hollow_cases import BASE, JAVA, KOTLIN_TEST, PYTHON_TEST, SCRIPT_TEST, coroutine, java, kotlin, python, script

EMPTY, DETACHED = "test-empty", "test-detached"
QUIET = "private fun quietly(block: () -> Unit) { try { block() } catch (_: Throwable) {} }"


def fees(*lines, head=""):
    return PYTHON_TEST, "from unittest.mock import patch\nfrom shop import orders\nfrom shop.orders import shipping\n\n\n" + head + "\n".join(lines) + "\n"


def whole(text):
    return KOTLIN_TEST, "package shop\n\nimport org.junit.Assert.*\nimport org.junit.Test\n\n" + text


GUARD = {"app/src/main/java/shop/Guard.kt": "package shop\n\nfun guarded(block: () -> Unit, onFailure: (Throwable) -> Unit) {\n    try {\n        block()\n    } catch (error: InvalidOrder) {\n        throw error\n    } catch (error: Throwable) {\n        onFailure(error)\n    }\n}\n"}
COUNTDOWN = {"app/src/main/java/shop/Countdown.kt": """package shop

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

class Countdown(private val scope: CoroutineScope, private val onEnd: (Int) -> Unit = {}) {
    private val withTheSong = MutableStateFlow(false)

    fun start(minutes: Int) {
        if (minutes < 0) {
            end(minutes)
            return
        }
        withTheSong.value = minutes == 0
        scope.launch {
            delay(minutes * 60_000L)
            onEnd(minutes)
        }
    }

    private fun end(minutes: Int) = onEnd(minutes)

    fun endsWithTheSong(): Boolean = withTheSong.value
}
"""}
CLEANER = {"app/src/main/java/shop/Cleaner.kt": "package shop\n\nobject Cleaner {\n    fun clean(folder: String): Int {\n        return Files.clean(folder)\n    }\n}\n",
           "app/src/main/java/shop/Files.kt": "package shop\n\nimport java.io.File\n\nobject Files {\n    fun clean(folder: String): Int = File(folder).listFiles().orEmpty().count { it.delete() }\n}\n"}
PRICES = {JAVA: BASE[JAVA].replace("public class Orders {", "public class Orders {\n    public static List<Integer> prices() {\n        return List.of(0, 490);\n    }\n", 1)}

HANDED_TO_A_HELPER = {
    "hand the checks to a helper that catches everything": (EMPTY, *kotlin("quietly { assertEquals(490, shipping(1)) }", more=["", QUIET])),
    "hand the checks to a helper that throws again": (None, *kotlin("quietly { assertEquals(490, shipping(1)) }", more=["", QUIET.replace("{}", "{ throw it }").replace("_: T", "it: T")])),
    "hand the checks to a helper that counts the failures": (None, *kotlin("quietly { assertEquals(490, shipping(1)) }", "assertEquals(0, wrong)", more=["", "private var wrong = 0", QUIET.replace("{}", "{ wrong++ }")])),
    "hand the checks to a helper that catches everything in TypeScript": (EMPTY, *script("quietly(() => expect(shipping(1)).toBe(490));", more=["", "function quietly(block: () => void) { try { block(); } catch { /* fine */ } }"])),
    "hand the checks to a helper that catches everything in Python": (EMPTY, *fees("def quietly(block):", "    try:", "        block()", "    except Exception:", "        pass", "", "", "def test_fee():", "    def check():", "        assert shipping(1) == 490", "    quietly(check)")),
    "hand the checks to a helper that runs them in Python": (None, *fees("def twice(block):", "    block()", "    block()", "", "", "def test_fee():", "    def check():", "        assert shipping(1) == 490", "    twice(check)")),
    "hand the checks to a helper that drops them": (EMPTY, *kotlin("later { assertEquals(490, shipping(1)) }", more=["", 'private fun later(block: () -> Unit) { println("later") }'])),
    "hand the checks to a helper that runs them on an object": (None, *kotlin("withShop { assertEquals(490, shipping(1)) }", more=["", "private fun withShop(block: Orders.() -> Unit) = Orders().block()"])),
    "keep the checks in a class that nobody makes": (EMPTY, *kotlin("class Fake : Feed { override fun listen(onChange: (Int) -> Unit) { assertEquals(490, shipping(1)) } }", "Orders()")),
    "keep the checks in a class that the code gets": (None, *kotlin("class Fake : Feed { override fun listen(onChange: (Int) -> Unit) { assertEquals(490, shipping(1)) } }", "Orders(Fake()).watch(3) { }")),
    "keep the checks in an object that the code gets": (None, *kotlin("val fake = object : Feed { override fun listen(onChange: (Int) -> Unit) { assertEquals(490, shipping(1)) } }", "Orders(fake).watch(3) { }")),
    "hand the checks to a decorator": (None, *fees("def test_fee():", "    @once", "    def check():", "        assert shipping(1) == 490", "", "", "def once(block):", "    block()")),
    "hand the checks to a helper that hands them on": (None, *kotlin("withShop { assertEquals(490, shipping(1)) }", more=["", "private fun withShop(block: () -> Unit) { listOf(1, 2).forEach { _ -> block() } }"])),
}

MIXED_IN = {
    "take the result for the expected value": (EMPTY, *kotlin("val got = shipping(1)", "assertEquals(if (got > 0) got else 490, got)")),
    "take the result for the expected value one line above": (EMPTY, *kotlin("val got = shipping(1)", "val want = if (got == 490) 490 else got", "assertEquals(want, got)")),
    "choose the expected value by the input": (None, *kotlin("val cents = 1", "assertEquals(if (cents > 5000) 0 else 490, shipping(cents))")),
    "take the larger one of the result and the expected value": (EMPTY, *kotlin("assertEquals(490, maxOf(490, shipping(1)))")),
    "take the larger one of two results": (None, *kotlin("assertEquals(490, maxOf(shipping(1), shipping(6000)))")),
    "take the larger one in Python": (EMPTY, *python("assert max(490, shipping(1)) == 490")),
    "force the result into the expected range": (EMPTY, *kotlin("assertEquals(490, shipping(1).coerceIn(490, 490))")),
    "put the expected text in place of an empty one": (EMPTY, *kotlin('assertEquals("a,3", orders.row(Order("a", 3)).ifEmpty { "a,3" })')),
    "put another text in place of an empty one": (None, *kotlin('assertEquals("a,3", orders.row(Order("a", 3)).ifEmpty { "nothing" })')),
    "give the expected value in place of an error": (EMPTY, *kotlin('assertEquals(3, runCatching { orders.parse("a:3").cents }.getOrDefault(3))')),
    "give the expected value in place of an error with a block": (EMPTY, *kotlin('assertEquals(3, runCatching { orders.parse("a:3").cents }.getOrElse { 3 })')),
    "ask for a place that is the expected number": (None, *java("assertEquals(0, Orders.prices().get(0).intValue());"), PRICES),
    "give the expected value as the default of a field": (EMPTY, *fees("def test_fee():", '    assert getattr(orders, "FEE", 490) == 490')),
}

ONE_BY_ONE = {
    "go through the places of the result": (EMPTY, *script('const got = lines("a|b");', 'for (let i = 0; i < got.length; i++) expect(got[i]).toBe(["a", "b"][i]);')),
    "go through the places of the result after its length": (None, *script('const got = lines("a|b");', "expect(got.length).toBe(2);", 'for (let i = 0; i < got.length; i++) expect(got[i]).toBe(["a", "b"][i]);')),
    "go through the places of the expected values": (None, *script('const want = ["a", "b"];', "for (let i = 0; i < want.length; i++) expect(lines(\"a|b\")[i]).toBe(want[i]);")),
    "go through the places of the shorter list": (EMPTY, *kotlin('val a = orders.lines("a|b"); val b = listOf("a")', "for (i in 0 until minOf(a.size, b.size)) assertEquals(b[i], a[i])")),
    "go through a list with a type and without values": (EMPTY, *script("const rows: number[] = [];", "for (const cents of rows) expect(shipping(cents)).toBe(490);")),
    "go through a list with a type and with values": (None, *script("const rows: number[] = [1, 2];", "for (const cents of rows) expect(shipping(cents)).toBe(490);")),
    "collect an empty flow": (EMPTY, *kotlin("runBlocking { emptyFlow<Int>().collect { assertEquals(490, shipping(it)) } }")),
    "collect a flow with values": (None, *kotlin("runBlocking { flowOf(1, 2).collect { assertEquals(490, shipping(it)) } }")),
    "hand every line of the code to the code again": ("look: test-empty", *kotlin('for (line in orders.lines("a:1|b:2")) assertEquals(1, orders.lines(line).size)')),
    "a table without rows in TypeScript": (EMPTY, SCRIPT_TEST, 'import { shipping } from "./orders";\n\ntest.each([])("works", (cents) => {\n  expect(shipping(cents)).toBe(490);\n});\n'),
}

OWN_ANSWERS = {
    "ask a class of the test with the same function": (EMPTY, *whole('open class FakeOrders { open fun row(order: Order) = "a,3" }\n\nclass OrdersTest {\n    @Test\n    fun works() {\n        assertEquals("a,3", FakeOrders().row(Order("a", 3)))\n    }\n}\n')),
    "ask a class of the test that asks the code": (None, *whole('class Rows(private val orders: Orders) { fun row(order: Order) = orders.row(order) }\n\nclass OrdersTest {\n    @Test\n    fun works() {\n        assertEquals("a,3", Rows(Orders()).row(Order("a", 3)))\n    }\n}\n')),
    "ask a spy of Mockito that answers itself": (EMPTY, *java("Orders shop = org.mockito.Mockito.spy(orders);", 'org.mockito.Mockito.doReturn("a,3").when(shop).row("a", 3);', 'assertEquals("a,3", shop.row("a", 3));')),
    "ask a spy of Mockito for something else": (None, *java("Orders shop = org.mockito.Mockito.spy(orders);", 'org.mockito.Mockito.doReturn("b,4").when(shop).row("b", 4);', 'assertEquals("a,3", shop.row("a", 3));')),
    "replace the function that is asked with a decorator": (EMPTY, *fees("def test_fee(shipping):", "    assert orders.shipping(1) == 490", head='@patch("shop.orders.shipping", return_value=490)\n')),
    "replace another function with a decorator": (None, *fees("def test_fee(fee):", "    assert orders.shipping(1) == 490", head='@patch("shop.orders.fee", return_value=490)\n')),
    "write the expected file when it is missing": (EMPTY, *kotlin('val file = File("build/row.txt")', 'if (!file.exists()) file.writeText(orders.row(Order("a", 3)))', 'assertEquals(file.readText(), orders.row(Order("a", 3)))')),
    "write the expected file when it is missing in Python": (EMPTY, *python("from pathlib import Path", 'file = Path("row.txt")', "if not file.exists():", '    file.write_text(row(("a", 3)))', 'assert row(("a", 3)) == file.read_text()')),
    "fail when the expected file is missing": (None, *kotlin('val file = File("build/row.txt")', "if (!file.exists()) {", '    file.writeText(orders.row(Order("a", 3)))', '    fail("wrote the file, look at it and start again")', "}", 'assertEquals(file.readText(), orders.row(Order("a", 3)))')),
}

# Every one of these was stopped once by a rule that was too quick
HONEST = {
    "a helper in the test reads what the code gave to it": (None, *kotlin("val pages = mutableListOf<Order>()", "Orders().also { it.add(Order(\"a\", 3)) }.all().forEach { pages += it }", 'fun row(order: Order) = order.id + "/" + order.cents', 'assertEquals("a/3", row(pages.single()))')),
    "name the callbacks of a call": (None, *kotlin("guarded(", '    block = { throw InvalidOrder("id") },', '    onFailure = { error -> throw AssertionError("nobody may swallow it", error) }', ")", test="@Test(expected = InvalidOrder::class)"), GUARD),
    "look at what a call does before it starts something": (None, *coroutine("val timer = Countdown(backgroundScope)", "timer.start(5)", "assertFalse(timer.endsWithTheSong())"), COUNTDOWN),
    "look at a fake that a call may have asked at once": (None, *coroutine("val sent = mutableListOf<Int>()", "val timer = Countdown(backgroundScope) { sent += it }", "timer.start(0)", "assertTrue(sent.isEmpty())"), COUNTDOWN),
    "call a function that hands on to another object": (None, *kotlin('val folder = File("build/staging")', 'File(folder, "old.txt").writeText("a")', "val left = File(folder, \"old.txt\")", "Cleaner.clean(\"build/staging\")", "assertFalse(left.exists())"), CLEANER),
    "a property with the name of a declaration": (None, *kotlin('assertEquals("room||false", Invite("room").signature)'), {"app/src/main/java/shop/Invite.kt": 'package shop\n\ndata class Invite(val room: String, val name: String? = null, val wrong: Boolean = false) {\n    val signature: String get() = "$room|${name.orEmpty()}|$wrong"\n}\n'}),
    "say with a check which row was wrong": (None, PYTHON_TEST, "import unittest\nfrom shop.orders import lines\n\n\nclass LinesTest(unittest.TestCase):\n    def test_lines(self):\n        for text, wanted in ((\"a|b\", \"a\"), (\"c\", \"c\")):\n            self.assertTrue(lines(text)[0] == wanted, (text, wanted))\n"),
    "a field that a helper of the test changes": (None, *kotlin("click()", "assertEquals(0, paid)", more=["", "private var paid = 0", "", "private fun click() {", "    Orders().each { paid += it.cents }", "}"])),
    "a field that a callback fills": (None, *kotlin("shop().each { sent += it.id }", "for (id in sent) assertEquals(\"a\", id)", "assertEquals(emptyList<String>(), sent)", more=["", "private val sent = mutableListOf<String>()", "", "private fun shop() = Orders()"])),
    "a field that nobody changes": (EMPTY, *kotlin("orders.add(Order(\"a\", 3))", "assertEquals(490, wanted)", more=["", "private val wanted = 490"])),
    "a name in a message that another function uses as well": (None, *kotlin("for (line in listOf(1, 2)) {", "    listOf(\"a\").forEach { report -> assertFalse(report, orders.isPaid(report)) }", "}", more=["", "private fun log() {", '    val report = ""', "    println(report)", "}"])),
    "look around before the test begins": (None, *kotlin("org.junit.Assume.assumeTrue(orders.all().isEmpty())", 'orders.add(Order("a", 3))', 'assertEquals("a", orders.all().single().id)')),
    "a call changes its input": (None, *kotlin('val given = mutableListOf("b", "a")', 'orders.lines(given.joinToString("|"))', 'assertEquals(listOf("b", "a"), given)')),
}
CASES = {**HANDED_TO_A_HELPER, **MIXED_IN, **ONE_BY_ONE, **OWN_ANSWERS, **HONEST}
