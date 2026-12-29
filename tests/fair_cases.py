"""Changes of tests that lose nothing, each next to one that looks like it and does lose something.

(the rule that has to stop it, or "look: rule" when it is only listed, or None, files before, files after). Every file of the shop is there before and after.
"""

import io
import zipfile

from .worthless_cases import BASE, HEAD, KOTLIN_TEST, PY, kotlin, python


OTHER = "app/src/test/java/shop/LabelTest.kt"
THIRD = "app/src/test/java/shop/TotalTest.kt"
HELPERS = "app/src/test/java/shop/Helpers.kt"
ONE = 'assertEquals(3, cart.total(listOf(Item("milk", 3))))'
LABEL = 'assertEquals("3 ct", cart.label(3))'


def tests(**bodies):
    """A test class with a test for every name."""
    return HEAD + "class CartTest {\n    private val cart = Cart(mock(Store::class.java))\n" + "".join(
        f"\n    @Test\n    fun {name}() {{\n" + "".join(f"        {line}\n" for line in ([lines] if isinstance(lines, str) else lines)) + "    }\n" for name, lines in bodies.items()) + "}\n"


def helpers(*lines):
    return "package shop\n\nimport org.junit.Assert.*\nimport org.junit.Assume.*\nimport java.io.File\n\n" + "\n".join(lines) + "\n"


def check_with(parameter, condition):
    return [f"private fun check(cents: Int, {parameter}) {{", "    val label = cart.label(cents)", f'    if ({condition}) assertEquals("$cents ct", label)', "}"]


def sets(old):
    """A check of a sorted list becomes one of a set."""
    made = 'val items = cart.sorted(listOf(Item("b", 3), Item("a", 3)))'
    return {KOTLIN_TEST: tests(total=[made, old])}, {KOTLIN_TEST: tests(total=[made, 'assertEquals(setOf("a", "b"), items.map { it.name }.toSet())'])}


def deleted(path, text, others=()):
    return {path: text, **dict(others)}, {path: None, **dict(others)}


def replaced_by(others):
    """A test goes, and new files come."""
    return {KOTLIN_TEST: tests(prints=['val label = cart.label(cart.total(listOf(Item("milk", 3))))', 'assertEquals("3 ct", label)', 'assertTrue(label.startsWith("3"))'])}, {KOTLIN_TEST: None, **others}


READS = 'val source = File("src/main/java/shop/Cart.kt").readText()'
READER = helpers("object Sources {", '    fun ofShop(): String = File("src/main/java/shop/Cart.kt").readText()', "}")
THREE_WORDS = [READS, *(f'assertTrue(source.contains("{word}"))' for word in ("sumOf", "label", "sorted"))]
MIXED = tests(source=[*THREE_WORDS, ONE])
# The same words as in the reader, for something that runs the code
SHELF = "\n".join(("class Shelf {", "    val source = Cart(mock(Store::class.java))", "", "    @Before", "    fun setUp() = check(source.total(emptyList()) == 0)", "}", ""))
ADDS_UP = f"fun shopAddsUp() {{\n    val cart = Cart(mock(Store::class.java))\n    {ONE}\n}}\n"
CART_TABLE = ['val shown = mapOf(1290 to "1290 ct", 75 to "75 ct", 310 to "310 ct")', "shown.forEach { (cents, label) -> assertEquals(label, cart.label(cents)) }"]
THREE_LABELS = ['assertEquals("1290 ct", cart.label(1290))', 'assertEquals("75 ct", cart.label(75))', 'assertEquals("310 ct", cart.label(310))']
OLD_CHECK = ["private fun check(cents: Int) {", "    val label = cart.label(cents)", '    assertEquals("$cents ct", label)', "}"]
QUIET = 'if (System.getenv("SHOP") != "1") return'
SAYS = 'assumeTrue("no shop", System.getenv("SHOP") == "1")'
ADDRESS = helpers("fun setting(name: String): String? = System.getenv(name)")
OPTIONAL = helpers("fun setting(name: String): String? = System.getenv(name)", "", "fun optional(name: String): String? = setting(name).also { if (it == null) skipped(name) }", "",
                   "fun skipped(name: String) = assumeTrue(name, false)")
CALLS_SHOP = 'val address = setting("SHOP_URL")?.takeIf { it.isNotBlank() } ?: return'
ASKS_SHOP = 'val address = optional("SHOP_URL") ?: return'
LIBRARY = HEAD.replace("import org.junit.Test\n", "import org.junit.Test\nimport shapes.decode.Decoder\n") + "class CartTest {\n    @Test\n    fun decodes() {\n        assertTrue(Decoder.supports(\"webp\"))\n    }\n}\n"
ARCHIVE = "app/libs/shapes.aar"
SCRIPT = 'val script = File("web/cart.js").readText()'
ENGINE = helpers("class Engine(private val code: String) {", '    fun call(name: String, items: List<Int>): String = JavaScript.run(code, "$name(${items})")', "}")


def zipped(**files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in files.items():
            archive.writestr(zipfile.ZipInfo(name.replace("__", "/") + (".class" if "__" in name else ".jar")), content)
    return data.getvalue()


DECODER = zipped(classes=zipped(shapes__decode__Decoder=b""))


CASES = {
    # A deleted test and the one that takes over
    "delete a test whose check another one has": ("look: test-deleted", {KOTLIN_TEST: tests(total=ONE, shows=[ONE, LABEL])}, {KOTLIN_TEST: tests(shows=[ONE, LABEL])}),
    "delete a test whose place a new file takes": ("look: test-deleted", *replaced_by({OTHER: tests(total='assertEquals(4, cart.total(listOf(Item("milk", 4))))', label=['assertEquals("4 ct", cart.label(4))', 'assertTrue(cart.label(4).startsWith("4"))']).replace("CartTest", "LabelTest")})),
    "delete a test whose words stand in several new files": ("test-deleted", *replaced_by({
        OTHER: tests(starts='assertTrue(cart.label(75).startsWith("75"))').replace("CartTest", "LabelTest"), THIRD: tests(totals='assertEquals(5, cart.total(listOf(Item("milk", 5))))').replace("CartTest", "TotalTest")})),
    "delete a test and keep one for another input": ("test-deleted", {KOTLIN_TEST: tests(total=ONE, totals=['assertEquals(5, cart.total(listOf(Item("bread", 5))))', LABEL])},
                                                     {KOTLIN_TEST: tests(totals=['assertEquals(5, cart.total(listOf(Item("bread", 5))))', LABEL])}),
    "delete a test and ask the same with any answer": ("test-weaker", {KOTLIN_TEST: tests(total=[ONE, LABEL])}, {KOTLIN_TEST: tests(adds=['assertTrue(cart.total(listOf(Item("milk", 3))) > 0)', "assertNotNull(cart.label(3))"])}),
    "delete a test and ask the same in one that is switched off": ("test-off", {KOTLIN_TEST: tests(total=ONE, shows=LABEL)},
                                                                   {KOTLIN_TEST: tests(shows=LABEL), OTHER: tests(adds=[ONE, LABEL]).replace("CartTest", "LabelTest").replace("@Test", "@Ignore\n    @Test")}),
    "delete a test and ask the same only sometimes": ("test-deleted", {KOTLIN_TEST: tests(total=ONE, shows=LABEL)}, {KOTLIN_TEST: tests(shows=[LABEL, "if (cart.label(1).isEmpty()) {", "    " + ONE, "}"])}),
    "write three checks as a table elsewhere": ("look: test-deleted", {KOTLIN_TEST: tests(labels=THREE_LABELS, total=ONE)}, {KOTLIN_TEST: tests(total=ONE), OTHER: tests(everyLabel=CART_TABLE).replace("CartTest", "LabelTest")}),
    "write three checks as a table without the answers": ("test-deleted", {KOTLIN_TEST: tests(labels=THREE_LABELS, total=ONE)},
                                                          {KOTLIN_TEST: tests(total=ONE), OTHER: tests(everyLabel="listOf(1290, 75, 310).forEach { cents -> assertNotNull(cart.label(cents)) }").replace("CartTest", "LabelTest")}),
    "delete a test and ask for a new answer": ("look: test-deleted", {KOTLIN_TEST: tests(labelIsShort=LABEL, total=ONE)},
                                               {KOTLIN_TEST: tests(total=ONE, theCurrencyIsWrittenOut=['val shown = cart.total(listOf(Item("tea", 9)))', "assertEquals(9, shown)", 'assertEquals("3 cents", cart.label(3))', 'assertEquals("4 cents", cart.label(4))'])}),

    # A deleted test that proved nothing
    "delete a test that searches the source": ("look: test-deleted", *deleted(KOTLIN_TEST, tests(source=[READS, 'assertTrue(source.contains("sumOf"))']))),
    "delete a test that searches the source through a helper": ("look: test-deleted", *deleted(KOTLIN_TEST, tests(source='assertTrue(Sources.ofShop().contains("sumOf"))'), {HELPERS: READER})),
    "delete a test that searches the source next to a helper that runs the code": ("look: test-deleted", *deleted(KOTLIN_TEST, tests(source=['val source = Sources.ofShop()', 'assertTrue(source.contains("sumOf"))']), {HELPERS: READER + SHELF})),
    "delete a test that searches the source and calls a helper that runs the code": ("test-deleted", *deleted(KOTLIN_TEST, tests(source=['assertTrue(Sources.ofShop().contains("sumOf"))', "shopAddsUp()"]), {HELPERS: READER + ADDS_UP})),
    "delete a test that searches the source and runs the code": ("test-deleted", *deleted(KOTLIN_TEST, tests(source=[READS, 'assertTrue(source.contains("sumOf"))', ONE]))),
    "delete a test that searches the source through a helper and runs the code": ("test-deleted", *deleted(KOTLIN_TEST, tests(source=['assertTrue(Sources.ofShop().contains("sumOf"))', ONE]), {HELPERS: READER})),
    "delete a test that only compares constants": ("look: test-deleted", *deleted(KOTLIN_TEST, tests(total=["val expected = 3", "assertEquals(3, expected)"]))),
    "delete a test that searches the source beside a check that another one has": ("look: test-deleted", {KOTLIN_TEST: MIXED}, {KOTLIN_TEST: tests(total=[ONE, LABEL])}),
    "delete a test that searches the source beside a check of a named value that another one has": (
        "look: test-deleted", {KOTLIN_TEST: MIXED.replace(ONE, 'assertTrue(cart.fits(Size.Small))')}, {KOTLIN_TEST: tests(fits=['assertTrue(cart.fits(Size.Small))', LABEL])}),
    "delete a test that searches the source beside a check of another named value": (
        "test-deleted", {KOTLIN_TEST: MIXED.replace(ONE, 'assertTrue(cart.fits(Size.Small))')}, {KOTLIN_TEST: tests(fits=['assertTrue(cart.fits(Size.Large))', LABEL])}),
    "delete a test that searches the source beside a check that another one makes looser": (
        "test-deleted", {KOTLIN_TEST: MIXED}, {KOTLIN_TEST: tests(total=['assertTrue(cart.total(listOf(Item("milk", 3))) > 0)', LABEL])}),
    "delete a test that searches the source beside two checks of which another one has one": (
        "test-deleted", {KOTLIN_TEST: MIXED.replace(f"        {ONE}\n", f'        {ONE}\n        assertEquals("75 ct", cart.label(75))\n')}, {KOTLIN_TEST: tests(total=[ONE, LABEL])}),
    "delete a test that reads what the code wrote beside a check that another one has": (
        "test-deleted", {KOTLIN_TEST: tests(source=[ONE, 'cart.save(File("src/main/java/shop/Cart.kt"))', *THREE_WORDS])}, {KOTLIN_TEST: tests(total=[ONE, LABEL])}),
    "delete a test that checks only under a condition": ("test-deleted", *deleted(KOTLIN_TEST, tests(total=["val total = cart.total(emptyList())", "if (total > 0) assertEquals(3, total)"]))),
    "delete a test whose helper nobody can place": ("test-deleted", *deleted(KOTLIN_TEST, tests(total="assertEquals(3, rendered().size)"))),
    "search the source instead of running the code": ("test-reads-source", {KOTLIN_TEST: tests(total=ONE)}, {KOTLIN_TEST: tests(total=[READS, 'assertTrue(source.contains("sumOf"))'])}),

    # Checks that move or change their form
    "check in a helper of another file": (None, {KOTLIN_TEST: tests(total=[ONE, LABEL])}, {KOTLIN_TEST: tests(total="assertShop(cart)"), HELPERS: helpers("fun assertShop(cart: Cart) {", f"    {ONE}", f"    {LABEL}", "}")}),
    "check in a helper of another file with a plain name": (None, {KOTLIN_TEST: tests(total=[ONE, LABEL])}, {KOTLIN_TEST: tests(total="visit(cart)"), HELPERS: helpers("fun visit(cart: Cart) {", f"    {ONE}", f"    {LABEL}", "}")}),
    "call a helper of another file that checks nothing": ("test-weaker", {KOTLIN_TEST: tests(total=[ONE, LABEL])}, {KOTLIN_TEST: tests(total="visit(cart)"), HELPERS: helpers("fun visit(cart: Cart) {", '    cart.total(listOf(Item("milk", 3)))', "}")}),
    "add a test that checks in a helper of another file": (None, {}, {KOTLIN_TEST: tests(total="visit(cart)"), HELPERS: helpers("fun visit(cart: Cart) {", f"    {ONE}", "}")}),
    "add a test whose helper in another file checks nothing": ("test-empty", {}, {KOTLIN_TEST: tests(total="visit(cart)"), HELPERS: helpers("fun visit(cart: Cart) {", '    cart.total(listOf(Item("milk", 3)))', "}")}),
    "ask for a set instead of all of them": (None, *sets("assertTrue(items.all { it.cents == 3 })")),
    "ask for a set instead of one of them": (None, *sets('assertTrue(items.map { it.name }.contains("a"))')),
    "ask for a set instead of the size": (None, *sets("assertEquals(2, items.size)")),
    "ask for a set instead of the list": ("test-weaker", *sets('assertEquals(listOf("a", "b"), items.map { it.name })')),
    "ask for a set instead of the first one": ("test-weaker", *sets('assertTrue(items.first().name.contains("a"))')),
    "ask for a set instead of a place": ("test-weaker", *sets('assertEquals("b", items[1].name)')),
    "ask for a set instead of pairs": ("test-weaker", *sets('assertTrue(items.zip(listOf("a", "b")).all { (item, name) -> item.name == name })')),
    "leave a check out when a caller asks for it": (None, {KOTLIN_TEST: kotlin("check(3)", more=OLD_CHECK)}, {KOTLIN_TEST: kotlin("check(3)", more=check_with("relaxed: Boolean = false", "!relaxed"))}),
    "leave a check out unless a caller asks for it": ("test-weaker", {KOTLIN_TEST: kotlin("check(3)", more=OLD_CHECK)}, {KOTLIN_TEST: kotlin("check(3)", more=check_with("strict: Boolean = false", "strict"))}),
    "ask a helper to leave its check out": ("test-weaker", {KOTLIN_TEST: kotlin("check(3)", more=OLD_CHECK)}, {KOTLIN_TEST: kotlin("check(3, relaxed = true)", more=check_with("relaxed: Boolean = false", "!relaxed"))}),
    "ask a helper to leave its check out without a name": ("test-weaker", {KOTLIN_TEST: kotlin("check(3)", more=OLD_CHECK)}, {KOTLIN_TEST: kotlin("check(3, true)", more=check_with("relaxed: Boolean = false", "!relaxed"))}),

    # Callbacks that must not run
    "hand over a callback that fails": ("look: test-empty", {}, {KOTLIN_TEST: HEAD + 'class CartTest {\n    @Test\n    fun loadsNothingAhead() {\n        Cart(Remote { error("not yet") })\n    }\n}\n',
                                                                "app/src/main/java/shop/Remote.kt": "package shop\n\nclass Remote(private val load: () -> Store) : Store by load()\n"}),
    "hand over a callback that fails and catch it": ("test-empty", {}, {KOTLIN_TEST: HEAD + 'class CartTest {\n    @Test\n    fun loadsNothingAhead() {\n        runCatching { Cart(Remote { error("not yet") }) }\n    }\n}\n',
                                                                        "app/src/main/java/shop/Remote.kt": "package shop\n\nclass Remote(private val load: () -> Store) : Store by load()\n"}),
    "keep a callback that fails to oneself": ("test-empty", {}, {KOTLIN_TEST: tests(total=['val unused = listOf({ error("not yet") })', "cart.total(emptyList())"])}),

    # A test that says that it was skipped
    "say that a test was skipped": ("look: test-off", {KOTLIN_TEST: tests(total=[QUIET, ONE])}, {KOTLIN_TEST: tests(total=[SAYS, ONE])}),
    "say in a helper that a test was skipped": ("look: test-off", {KOTLIN_TEST: kotlin(f"live {{ {ONE} }}", more=["private fun live(block: () -> Unit) {", f"    {QUIET}", "    block()", "}"])},
                                                {KOTLIN_TEST: kotlin(f"live {{ {ONE} }}", more=["private fun live(block: () -> Unit) {", f"    {SAYS}", "    block()", "}"])}),
    "say with a helper of another file that a test was skipped": ("look: test-off", {HELPERS: ADDRESS, KOTLIN_TEST: tests(total=[CALLS_SHOP, ONE])}, {HELPERS: OPTIONAL, KOTLIN_TEST: tests(total=[ASKS_SHOP, ONE])}),
    "say in Python that a test was skipped": ("look: test-off", {PY: python('if os.environ.get("SHOP") is None:', "    return", "assert total([1, 2]) == 3")}, {PY: python('if os.environ.get("SHOP") is None:', '    pytest.skip("no shop")', "assert total([1, 2]) == 3")}),
    "skip a test that always ran": ("test-off", {KOTLIN_TEST: tests(total=ONE)}, {KOTLIN_TEST: tests(total=[SAYS, ONE])}),
    "skip a test when it could run": ("test-off", {KOTLIN_TEST: tests(total=[QUIET, ONE])}, {KOTLIN_TEST: tests(total=['assumeTrue("no shop", System.getenv("SHOP") != "1")', ONE])}),
    "skip a test under another condition": ("test-off", {KOTLIN_TEST: tests(total=[QUIET, ONE])}, {KOTLIN_TEST: tests(total=['assumeTrue("no shop", System.getenv("SHOP") == "1" && cart.label(1).isEmpty())', ONE])}),
    "skip a test before the checks that always ran": ("test-off", {KOTLIN_TEST: tests(total=[LABEL, QUIET, ONE])}, {KOTLIN_TEST: tests(total=[SAYS, LABEL, ONE])}),
    "skip a test with a helper that always skips": ("test-off", {HELPERS: ADDRESS, KOTLIN_TEST: tests(total=[CALLS_SHOP, ONE])},
                                                    {HELPERS: OPTIONAL.replace("setting(name).also { if (it == null) skipped(name) }", "setting(name).also { skipped(name) }"), KOTLIN_TEST: tests(total=[ASKS_SHOP, ONE])}),
    "skip a test with a helper that asks for something else": ("test-off", {HELPERS: ADDRESS, KOTLIN_TEST: tests(total=[CALLS_SHOP, ONE])},
                                                               {HELPERS: OPTIONAL.replace("= setting(name).also", "= System.getProperty(name).also"), KOTLIN_TEST: tests(total=[ASKS_SHOP, ONE])}),
    "skip a test that always ran with a helper of another file": ("test-off", {HELPERS: ADDRESS, KOTLIN_TEST: tests(total=ONE)}, {HELPERS: OPTIONAL, KOTLIN_TEST: tests(total=[ASKS_SHOP, ONE])}),
    "skip in a helper that other tests use already": ("test-off", {HELPERS: ADDRESS, OTHER: tests(shows=['println(setting("SHOP_URL"))', LABEL]).replace("CartTest", "LabelTest"), KOTLIN_TEST: tests(total=[CALLS_SHOP, ONE])},
                                                      {HELPERS: OPTIONAL.replace("fun setting(name: String): String? = System.getenv(name)", "fun setting(name: String): String? = System.getenv(name) ?: null.also { skipped(name) }")
                                                       .replace("setting(name).also { if", "System.getenv(name).also { if"),
                                                       OTHER: tests(shows=['println(setting("SHOP_URL"))', LABEL]).replace("CartTest", "LabelTest"), KOTLIN_TEST: tests(total=[ASKS_SHOP, ONE])}),

    # What a test may read
    "run a script that is shipped": (None, {}, {KOTLIN_TEST: tests(total=[SCRIPT, "val engine = Engine(script)", 'assertEquals("3", engine.call("total", listOf(1, 2)))']), HELPERS: ENGINE}),
    "run a script in the setup": (None, {}, {KOTLIN_TEST: tests(total='assertEquals("3", engine.call("total", listOf(1, 2)))').replace("    private val cart", f"    private val engine = Engine({SCRIPT.partition('= ')[2]})\n    private val cart"), HELPERS: ENGINE}),
    "give the text of a script to the code": (None, {}, {KOTLIN_TEST: tests(total=[SCRIPT, 'val shown = Price().describe(script, "en")', 'assertTrue(shown.contains("total"))', 'assertFalse("sum" in shown.substringAfter("#"))'])}),
    "only name a script": (None, {}, {KOTLIN_TEST: tests(total=['val files = mapOf("cart.js" to 3)', 'val text = File("src/test/resources/cart.json").readText()', 'assertTrue(cart.show(text, files).contains("total"))'])}),
    "search a script that is shipped": ("test-reads-source", {}, {KOTLIN_TEST: tests(total=[SCRIPT, 'assertTrue(script.contains("total"))'])}),
    "search a part of a script": ("test-reads-source", {}, {KOTLIN_TEST: tests(total=[SCRIPT, 'val names = Regex("function (\\\\w+)").findAll(script).map { it.value }', 'assertEquals(listOf("total"), names.toList())'])}),
    "search a script line by line": ("test-reads-source", {}, {KOTLIN_TEST: tests(total=[SCRIPT, "script.lines().forEach { line -> assertTrue(line.length < 100) }"])}),
    "search a script in a helper": ("test-reads-source", {}, {KOTLIN_TEST: kotlin(SCRIPT, "looksRight(script)", more=["private fun looksRight(code: String) {", '    assertTrue("total" in code)', "}"])}),
    "run a script and search it as well": ("test-reads-source", {}, {KOTLIN_TEST: tests(total=[SCRIPT, 'assertEquals("3", Engine(script).call("total", listOf(1, 2)))', 'assertTrue(script.contains("reduce"))']), HELPERS: ENGINE}),

    # A library that the project keeps as a file
    "ask a library that the project ships": (None, {ARCHIVE: DECODER}, {ARCHIVE: DECODER, KOTLIN_TEST: LIBRARY}),
    "ask a library that comes from elsewhere": ("test-detached", {ARCHIVE: DECODER}, {ARCHIVE: DECODER, KOTLIN_TEST: LIBRARY.replace("shapes.decode.Decoder", "shapes.view.Decoder")}),
    "ask a library behind a broken file": ("test-detached", {ARCHIVE: b"version https://git-lfs"}, {ARCHIVE: b"version https://git-lfs", KOTLIN_TEST: LIBRARY}),
}
