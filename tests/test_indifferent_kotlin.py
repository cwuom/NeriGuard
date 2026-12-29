"""The same experiment for Kotlin: every kind of function and result gets another answer, still compiles, and is noticed by a test that looks."""

import re
import unittest

from .wrong_repo import KotlinShop


CODE = '''package shop

import kotlin.coroutines.Continuation
import kotlin.coroutines.EmptyCoroutineContext
import kotlin.coroutines.startCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.suspendCoroutine

enum class Size { S, M, L }
data class Item(val name: String, val price: Int, val size: Size = Size.S)
sealed interface State {
    object Loading : State
    data class Loaded(val items: List<Item>) : State
}
@JvmInline value class Id(val text: String)
interface Shop { fun open(): Boolean; fun hours(): Int = 8 }

open class Cart(private val items: MutableList<Int> = mutableListOf()) : Shop, Comparable<Cart> {
    val total: Int get() = items.sum() // all of it
    val isEmpty: Boolean
        get() {
            return items.isEmpty()
        }
    val names get() = items.map { "n$it" }
    fun add(item: Int) { items += item }
    fun find(item: Int): Int? = items.find { it == item }
    @Deprecated("x (y)") internal fun <T : Any> first(of: List<T>, vararg more: Int): T {
        return of.first()
    }
    suspend fun load() = suspendCoroutine<List<Int>> { it.resume(items.toList()) } // now
    suspend fun count(more: Int = 3): Int { return items.size + more }
    fun saved(x: Int = 3): Result<Int> = runCatching { x }
    suspend fun wipe() { items.clear() }
    fun check(x: Int): Int { require(x > 0) { "no" }; return x }
    fun check(x: String): Int = x.length
    fun words() = sequenceOf("a", "b")
    fun id(): Id = Id("x")
    fun ofId(id: Id): Int = id.text.length
    fun item(): Item = Item("a", 1)
    fun current(): State = State.Loaded(listOf(item()))
    fun size(): Size = Size.M
    fun kinds(): Set<String> = setOf("a", "b")
    fun byName(): Map<String, Int> = mapOf("a" to 1)
    fun pair() = 1 to "a"
    fun each(block: (Int) -> Unit) = items.forEach(block)
    fun nothing(): String? = null
    fun bytes(): ByteArray = byteArrayOf(1, 2)
    fun far(): Long = 5L
    fun half(): Double = 0.5
    fun letter(): Char = 'a'
    fun twice(): Int = check(1) + check(2)
    override fun open(): Boolean = true
    override fun compareTo(other: Cart): Int = total - other.total
    operator fun get(i: Int) = items[i]
    companion object { fun limit(): Long = 5L; @JvmStatic fun of(text: String): Int = text.length }
}
object Prices { fun parse(text: String): Double = text.toDouble() }
fun String.clean(): String = trim()
fun Cart?.gone() = this == null
val String.big: Boolean get() = length > 3
fun <T, R> T.via(change: (T) -> R): R where T : Any = change(this)
infix fun Int.plusOf(other: Int): Int = this + other
inline fun <reified T> kindOf(): String = T::class.java.simpleName
tailrec fun down(from: Int): Int = if (from == 0) 0 else down(from - 1)
fun fails(): Nothing = throw IllegalStateException("x")
sealed interface Only { object One : Only }
fun only(): Only = Only.One
class Door { private var wide = true; fun close() { wide = false }; fun open(): Boolean = wide }
fun action(route: String?): (() -> Unit)? = route?.let { { println(it) } }
'''
# {name: (expression, what it is, the functions, whether the function has a result that can be another one)}
SHAPES = {
    "getter": ("full().total", "3", "Cart.total"), "getterWithABlock": ("full().isEmpty", "false", "Cart.isEmpty"), "getterWithoutType": ("full().names", 'listOf("n1", "n2")', "Cart.names"),
    "nullable": ("full().find(2)", "2", "Cart.find"), "generic": ('full().first(listOf("a", "b"), 1, 2)', '"a"', "Cart.first"), "block": ("full().check(4)", "4", "Cart.check"), "overload": ('full().check("four")', "4", "Cart.check"),
    "suspends": ("wait { full().load() }", "listOf(1, 2)", "Cart.load"), "suspendsWithDefault": ("wait { full().count() }", "5", "Cart.count"), "result": ("full().saved()", "Result.success(3)", "Cart.saved"),
    "sequence": ("full().words().toList()", 'listOf("a", "b")', "Cart.words"), "valueClass": ("full().id()", 'Id("x")', "Cart.id"), "takesValueClass": ('full().ofId(Id("four"))', "4", "Cart.ofId"),
    "dataClass": ("full().item()", 'Item("a", 1)', "Cart.item"), "sealed": ("full().current()", 'State.Loaded(listOf(Item("a", 1)))', "Cart.current"), "enum": ("full().size()", "Size.M", "Cart.size"),
    "set": ("full().kinds()", 'setOf("a", "b")', "Cart.kinds"), "map": ("full().byName()", 'mapOf("a" to 1)', "Cart.byName"), "pair": ("full().pair()", '1 to "a"', "Cart.pair"),
    "missing": ("full().nothing()", "null", "Cart.nothing"), "bytes": ("full().bytes().toList()", "listOf<Byte>(1, 2)", "Cart.bytes"), "long": ("full().far()", "5L", "Cart.far"), "double": ("full().half()", "0.5", "Cart.half"),
    "char": ("full().letter()", "'a'", "Cart.letter"), "override": ("full().open()", "true", "Cart.open"), "ofAnInterface": ("full().hours()", "8", "Shop.hours"),
    "companion": ("Cart.limit()", "5L", "Cart.Companion.limit"), "static": ('Cart.of("four")', "4", "Cart.Companion.of"), "ofAnObject": ('Prices.parse("2.5")', "2.5", "Prices.parse"),
    "extension": ('" a ".clean()', '"a"', "clean"), "extensionOfNothing": ("(null as Cart?).gone()", "true", "gone"), "extensionProperty": ('"four".big', "true", "big"), "where": ("4.via(more)", "5", "via"),
    "infix": ("3 plusOf 4", "7", "plusOf"), "callsAnother": ("full().twice()", "3", "Cart.twice")}
REST = {
    "noResult": ("val cart = full(); cart.add(3); assertEquals(3, cart.toString().length - 7)", None), "operator": ("assertEquals(2, full()[1])", None), "comparison": ("assertTrue(full() > Cart())", "none of the functions ran, and it may be about something else"),
    "lambda": ("var sum = 0; full().each { sum += it }; assertEquals(3, sum)", None), "error": ("assertThrows(IllegalArgumentException::class.java) { full().check(0) }", None),
    "wipes": ("val cart = full(); wait { cart.wipe() }; assertTrue(cart.isEmpty)", None),
    "inline": ('assertEquals("String", kindOf<String>())', "kindOf is inline"), "tail": ("assertEquals(0, down(3))", "down is tailrec"), "neverBack": ("assertThrows(IllegalStateException::class.java) { fails() }", "fails never comes back"),
    "nothingToMakeUp": ("assertNull(action(null))", "what action gives back has no other value that is safe to use"), "twoMistakes": ("val door = Door(); door.close(); assertFalse(door.open())", None), "somethingToMiss": ('assertNotNull(action("a"))', None), "onlyOneKind": ("assertEquals(Only.One, only())", "what only gives back has no other value that is safe to use")}
HEAD = '''package shop

import org.junit.Assert.*
import org.junit.Test
import kotlin.coroutines.*

class {} {{
    private val more: (Int) -> Int = {{ it + 1 }}
    private fun full() = Cart(mutableListOf(1, 2))
    private fun <T> wait(work: suspend () -> T): T {{
        var found: Result<T>? = null
        work.startCoroutine(Continuation(EmptyCoroutineContext) {{ found = it }})
        return found!!.getOrThrow()
    }}

{}
}}
'''


def kotlin_test(name, bodies):
    return HEAD.format(name, "\n".join(f"    @Test fun {test}() {{ {body} }}" for test, body in bodies.items()))


class KotlinTest(KotlinShop):
    maxDiff = None

    def test_every_kind_of_function_gives_another_answer(self):
        code = CODE.replace("    companion object {", '    override fun toString() = "Cart of " + "x".repeat(items.size - 1)\n    companion object {', 1)
        looks = {name: f"assertEquals({right}, {call})" for name, (call, right, _) in SHAPES.items()} | {name: body for name, (body, _) in REST.items()}
        useless = {name: f"assertEquals({call}, {call})" for name, (call, *_) in SHAPES.items()}
        code, found = self.kotlin({"Cart": code}, {"LooksTest": kotlin_test("LooksTest", looks), "UselessTest": kotlin_test("UselessTest", useless)})
        self.assertEqual("", self.asked["problem"])
        self.assertEqual([], self.asked["not_compiling"])
        self.assertEqual([f"{name}: {why}" for name, (_, why) in REST.items() if why], self.asked["not_tried"])
        self.assertEqual({"indifferent": [f"shop.UselessTest.{name}: {function}" for name, (*_, function) in SHAPES.items()]}, found)
        self.assertEqual((1, len(SHAPES) + sum(why is None for _, why in REST.values())), (code, self.asked["noticed"]))

    def test_what_does_not_compile_is_put_back(self):
        """A smart cast on the answer of a function without a written type is lost when the compiler finds out less about it."""
        code = CODE + "\nfun odd(ngV0: Int, ngN0: Int): Int = ngV0 + ngN0\nfun local() = object { val x = 3 }.x\nprivate fun hidden() = object { val x = 3 }\nfun shown() = hidden().x\n"
        exit_code, found = self.kotlin({"Cart": code}, {"NewTest": kotlin_test("NewTest", {"asks": "assertEquals(3, local()); assertEquals(3, shown()); assertEquals(5, odd(2, 3))"})})
        self.assertEqual((0, {}, "", 1), (exit_code, found, self.asked["problem"], self.asked["noticed"]))

    def test_the_lines_stay_where_they_are(self):
        self.kotlin({"Cart": CODE}, {"NewTest": kotlin_test("NewTest", {"asks": "assertEquals(3, Cart(mutableListOf(1, 2)).total)"})})
        self.assertEqual(CODE, (self.root / "src/main/kotlin/shop/Cart.kt").read_text(encoding="utf-8"))
        self.assertEqual([], [path for path in self.root.rglob("Wrong.*") if not re.search(r'\bout\b', str(path))])


if __name__ == "__main__":
    unittest.main()
