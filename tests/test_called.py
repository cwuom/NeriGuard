"""Which functions of the shipped code a test calls, which of them can give another answer, and how the changed code looks."""

import re
import unittest

from neriguard.called import Called, Shipped, ends_well
from neriguard.case import Case
from neriguard.config import parse
from neriguard.evidence import ALWAYS_SHIPPED
from neriguard.jvm import jvm_cases
from neriguard.slots import Source
from neriguard.wrong import Answers, Target, refusal, type_of

from .repo import Folder


SHOP = '''package shop.cart
import shop.model.Item
class Cart(val limit: Int = 3) {
    val size = 0
    fun add(item: Item) { }
    fun items(): List<Item> = emptyList()
    private fun secret() = 1
    inner class Part { fun use() = 1 }
}
private class Hidden { fun open() = 1 }
fun Cart.isFull() = items().size >= limit
fun total(cart: Cart): Int = 1
'''
ITEM = "package shop.model\ndata class Item(val name: String) {\n    fun label() = name\n}\n"
OTHER = "package other\nfun total(x: Int) = 2\nclass Cart { fun items() = 3 }\n"
FILES = {"src/main/kotlin/shop/cart/Cart.kt": SHOP, "src/main/kotlin/shop/model/Item.kt": ITEM, "src/main/kotlin/other/Other.kt": OTHER}
TEST = "src/test/kotlin/shop/cart/CartTest.kt"


def asked(body, files=None, imports="import shop.model.Item\n", helpers=()):
    """Return what one Kotlin test asks of these files."""
    files = files or FILES
    text = f"package shop.cart\n{imports}import org.junit.Test\n\nclass CartTest {{\n    @Test fun asks() {{\n        {body}\n    }}\n}}\n"
    files = {**files, TEST: text}
    case = jvm_cases(TEST, text)[0]
    shipped = Shipped(parse(""), ALWAYS_SHIPPED, files, files.get)
    return Called(shipped, case, [(TEST, case.head), (TEST, case.body), *((TEST, one) for one in helpers)], files.get)


def names(called):
    return [target.slot.called + (f" {target.refused}" if target.refused else "") for target in called.targets]


class CalledTest(unittest.TestCase):
    def test_which_functions_are_meant(self):
        for name, body, imports, expected in (("a member", "Cart().items()", "", ["Cart.items"]), ("its result", "Cart().items().first().label()", "", ["Cart.items", "Item.label"]), ("an extension", "Cart().isFull()", "", ["Cart.isFull"]),
                                              ("at the top", "total(Cart())", "", ["total"]), ("another package", "total(4)", "import other.total\n", ["total", "total"]), ("a private one", "Cart().secret()", "", []),
                                              ("of a private class", "Hidden().open()", "", []), ("only in a text", 'println("total(Cart())")', "", []), ("of an inner class", "Cart().Part().use()", "", ["Cart.Part.use"]), ("nothing", "Cart()", "", [])):
            with self.subTest(name):
                self.assertEqual([one.removeprefix("Cart.") if one == "Cart.isFull" else one for one in expected], names(asked(body, imports=imports)))

    def test_the_order_is_always_the_same(self):
        """Only the first ones count when there are too many, and the words of a test come in another order in every process."""
        files = {f"src/main/kotlin/shop/cart/Part{number}.kt": f"package shop.cart\nfun part{number}() = {number}\n" for number in range(40)}
        found = asked("; ".join(f"part{number}()" for number in range(40)), files=files, imports="")
        self.assertEqual(sorted(f"part{number}" for number in range(40))[:30], names(found))

    def test_an_import_that_leads_nowhere(self):
        """Code of a build script or another repository may be behind it, and nobody knows what the test is about then."""
        files = {**FILES, "src/main/kotlin/com/acme/shop/Price.kt": "package com.acme.shop.price\nfun price() = 1\n"}
        self.assertEqual(["com.acme.shop.gone.Gone"], asked("Gone(Cart().items())", imports="import com.acme.shop.gone.Gone\n", files=files).lost)
        self.assertEqual([], asked("Cart().items()", imports="import kotlin.math.max\nimport org.junit.Assert.*\n").lost)

    def test_a_class_that_only_makes_itself(self):
        files = {**FILES, "src/main/kotlin/shop/cart/Store.kt": "package shop.cart\nclass Store private constructor(private val a: Int) {\n    fun save() { }\n    companion object { fun of() = Store(1) }\n}\n"}
        self.assertEqual(["Store.Companion.of", "Store.save"], sorted(names(asked("Store.of().save()", files=files))))

    def test_functions_that_nobody_can_place(self):
        """A test may well look at the answer of a function that was not changed, because nobody found it."""
        files = {**FILES, "src/main/kotlin/far/Desk.kt": "package far\nclass Desk {\n    fun sign() = 1\n    fun first() = 1\n}\n"}
        for body, helpers, expected in (("assertEquals(1, desk().sign() + Cart().items().first())", (), ["sign"]), ("assertEquals(1, sign(Cart().items()))", ("private fun sign(x: Any) = 1",), []), ("Cart().items()", (), []), ('println("sign()")', (), [])):
            with self.subTest(body):
                called = asked(body, files=files, helpers=helpers)
                self.assertEqual(expected, called.unknown(Shipped(parse(""), ALWAYS_SHIPPED, files, files.get)))

    def test_another_name_for_a_class(self):
        files = {**FILES, "src/main/kotlin/shop/names/Names.kt": "package shop.names\nimport shop.cart.Cart\ninternal typealias Basket = Cart\n"}
        self.assertEqual(["Cart.items"], names(asked("Basket().items()", files={path: text for path, text in files.items()}, imports="import shop.names.Basket\n")))

    def test_the_values_that_it_reads(self):
        for body, values in (("Cart().size", {"size"}), ("Cart(4).limit", {"limit"}), ('Item("a").name', set()), ("val size = 3; println(size)", set())):
            with self.subTest(body):
                self.assertEqual(values, asked(body).values)

    def test_whether_a_function_is_surely_meant(self):
        for body, helpers, expected in (("Cart().items()", (), True), ("val cart = Cart(); cart.items()", (), True), ("val cart = mockk<Cart>(); cart.items()", (), True), ("val cart: Cart = make(); cart.items()", (), True), ("make().items()", (), False),
                                        ("total(Cart())", (), True), ("other.total(1)", (), False), ("cart.isFull()", (), False), ("cart.isFull()", ("private fun Cart.isFull() = true",), True)):
            with self.subTest(body):
                called = asked(body, helpers=helpers)
                self.assertEqual(expected, any(called.surely(target) for target in called.targets))

    def test_tests_that_may_be_right_when_nothing_happens(self):
        for name, body, functions, silent, again, expected in (("nothing was sent", "sender.send(1); verify(exactly = 0) { api.post() }", {"send"}, True, False, True), ("no answer", "assertNull(find(3))", {"find"}, False, False, False),
                                                               ("a stored value", "cart.add(1); assertEquals(0, Cart().size)", {"add"}, True, False, True), ("before and after", "cart.add(1)", {"add"}, True, True, True), ("nothing was heard", "skip { heard += it }; assertEquals(emptyList<String>(), heard)", {"skip"}, True, False, True),
                                                               ("nothing was heard in other words", "skip { heard += it }; assertEquals(heard.toList(), listOf())", {"skip"}, True, False, True), ("something was heard", "say { heard += it }; assertEquals(listOf(1), heard)", {"say"}, True, False, False), ("ten were heard", "say { heard += it }; assertEquals(10, heard.size)", {"say"}, True, False, False), ("the same twice", "assertEquals(find(3), find(3))", {"find"}, False, True, False),
                                                               ("none of them is bad", "assertTrue(found().none { it.bad })", {"found"}, False, False, True), ("another one than before", "assertNotEquals(text, hash(text))", {"hash"}, False, False, True), ("the constructor refuses it", "assertThrows<Error> { Cart(size(-1)) }", {"size"}, False, False, True),
                                                               ("all of them are good", "assertTrue(found().all { it.good })", {"found"}, False, False, False), ("none of them in other words", "assertTrue(found().all { it.id != 3 })", {"found"}, False, False, True),
                                                               ("an expected value from the same function", "val expected = Cart().total(3); assertEquals(expected, cart.total(3))", {"total"}, False, True, False)):
            with self.subTest(name):
                self.assertEqual(expected, asked(body).modest(functions, silent, again))

    def test_tests_that_only_say_that_the_code_gets_through(self):
        for name, body, checks, expected in (("doesNotCrashWithoutItems", "load()", 0, True), ("does not throw on empty input", "load()", 0, True), ("doesNotCrashWithoutItems", "assertEquals(3, 3)", 1, False), ("loads", "assertDoesNotThrow { load() }", 1, True),
                                             ("loads", "assertDoesNotThrow { load() }; assertEquals(3, 3)", 2, False), ("isFast", "val time = measureTimeMillis { load() }; assertTrue(time < 50)", 1, True), ("loads", "load()", 0, False), ("空列表不崩溃", "load()", 0, True)):
            with self.subTest(name=name, body=body):
                self.assertEqual(expected, ends_well(Case(name, "ATest.kt", 1, checks, bool(checks), "", body)))


class RewriteTest(unittest.TestCase):
    """What can be read without a compiler. The other tests of this experiment compile the result."""

    def slot(self, path, text, name):
        source = Source(path, text)
        return source, next(one for one in source.slots if one.name == name and one.kind in ("fun", "get"))

    def test_what_cannot_get_another_inside(self):
        for path, text, why in (("a.kt", "inline fun <reified T> of() = 1", "is inline"), ("a.kt", "tailrec fun of(): Int = of()", "is tailrec"), ("a.kt", "external fun of(): Int", None), ("a.kt", "fun of(): Nothing = throw Error()", "never comes back"),
                                ("a.kt", "fun of(x: Any?) { contract { returns() implies (x != null) } }", "has a contract"), ("a.kt", "fun of(x: List<Int>) { x.forEach { return@of } }", "leaves itself by its name"), ("a.kt", "@Inline(\"inline\") fun of() = 1", ""),
                                ("src/commonMain/kotlin/a.kt", "fun of() = 1", "stands in code for several platforms"), ("a.kt", "class A { override fun toString() = \"\" }", "belongs to the language"), ("a.kt", "class A { private fun of() = 1 }", "is private"),
                                ("A.java", "class A {\n    private int of() { return 1; }\n}", "is private"), ("a.py", "class A:\n    def __eq__(self, other): return True\n", "belongs to the language"), ("a.py", "def of(): return 1\n", "")):
            with self.subTest(text):
                source = Source(path, text)
                slots = [one for one in source.slots if one.kind == "fun"]
                self.assertEqual(why, refusal(source, slots[0]) if slots else None)

    def test_the_type_of_a_result(self):
        for text, name, type_ in (("fun of(): List<Pair<Int, () -> Unit>> = x", "of", "List<Pair<Int, () -> Unit>>"), ("fun of() { }", "of", "Unit"), ("fun of() = 1", "of", ""), ("fun <T> of(): T where T : Any = x", "of", "T"),
                                  ("val of: Boolean get() = true", "of", "Boolean"), ("val of: String?\n    get() {\n        return null\n    }", "of", "String?"), ("val of get() = 1", "of", ""), ("val of: Dp @Composable @ReadOnlyComposable get() = 1", "of", "Dp")):
            with self.subTest(text):
                self.assertEqual(type_, type_of(*self.slot("a.kt", text, name)))

    def test_every_line_stays_where_it_is(self):
        """The compiler names lines, and these decide which function gets its own inside back."""
        kotlin = "package a.b\n\nfun one(x: Int): Int = x + // more\n    1\n\nfun two() {\n    one(1)\n}\nval three get() = 3\nsuspend fun four() = 4\n"
        java = "package a.b;\n\nclass A {\n    static int one(int x) {\n        return x;\n    }\n    void two(String... x) { }\n}\n"
        python = "def one(x):\n    return x\n\n\nclass A:\n    @property\n    def two(self): return 2\n"
        for path, text, count in (("src/main/java/a/b/A.kt", kotlin, 4), ("src/main/java/a/b/A.java", java, 2), ("a/b.py", python, 2)):
            with self.subTest(path):
                source = Source(path, text)
                answers = Answers([Target(source, path, slot) for slot in source.slots], self.folder())
                files = answers.texts(1)
                self.assertEqual(count, len(answers.active))
                changed = files[path].split("\n")
                for number, line in enumerate(text.rstrip("\n").split("\n")):
                    self.assertTrue(re.fullmatch(r'[\s\S]*'.join(map(re.escape, line.split())) + r'[\s\S]*', changed[number].strip()) or not line.strip(), (line, changed[number]))
                self.assertEqual(path.endswith(".py"), len(files) == 1)
                for other in files:
                    self.assertRegex(other, rf'^(?:{re.escape(path)}|src/main/java/ng\w+/Wrong\.java)$')

    def folder(self):
        import tempfile
        from pathlib import Path
        directory = Folder()
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    def test_the_names_are_other_ones_every_time(self):
        source = Source("src/main/java/A.kt", "fun of(): Int = 1\n")
        texts = [Answers([Target(source, source.path, source.slots[0])], self.folder()).texts(1)[source.path] for _ in range(2)]
        self.assertNotEqual(*texts)

    def test_the_folder_for_the_support_file(self):
        for path, home in (("app/src/main/java/a/b/C.kt", "app/src/main/java"), ("app/src/main/kotlin/a/b/C.kt", "app/src/main/java"), ("app/src/debug/kotlin/a/b/C.kt", "app/src/main/java"), ("lib/a/b/C.java", "lib"), ("lib/C.kt", "lib")):
            with self.subTest(path):
                text = "package a.b" + ";" * path.endswith(".java") + "\n" + ("fun of() = 1\n" if path.endswith(".kt") else "class C {\n    static int of() { return 1; }\n}\n")
                source = Source(path, text)
                self.assertEqual(home, Answers([], self.folder()).home(Target(source, path, source.slots[0])))

    def test_a_function_that_does_not_compile_is_put_back(self):
        text = "package a\nfun one(): Int = 1\nfun two(): Int = 2\nfun three(): Int = 3\n"
        source, path = Source("src/main/java/a/A.kt", text), "src/main/java/a/A.kt"
        for name, error, dropped in (("by its line", (path, 3, "Unresolved reference"), ["two"]), ("elsewhere, by its name", ("src/main/java/a/B.kt", 9, "Type mismatch of 'three'"), ["three"]), ("nobody knows", ("src/main/java/a/B.kt", 9, "Type mismatch"), [])):
            with self.subTest(name):
                answers = Answers([Target(source, path, slot) for slot in source.slots], self.folder())
                self.assertEqual(bool(dropped), answers.drop([error], lambda path, line: ""))
                self.assertEqual(dropped, [target.slot.name for target in answers.dropped])
                self.assertEqual(3 - len(dropped), len(answers.active))


if __name__ == "__main__":
    unittest.main()
