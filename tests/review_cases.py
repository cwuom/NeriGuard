"""What a review of the rules found: shortcuts that slipped through and honest changes that were stopped, each next to its closest relative.

(the rule that has to stop it, or "look: rule" when it is only listed, or None, files before, files after), as in fair_cases.
"""

from .fair_cases import HELPERS, LABEL, ONE, helpers, tests
from .worthless_cases import BASE, CART, GO, JS, KOTLIN_TEST, PY, SWIFT, SWIFT_CART, added, edited, python


CONFTEST, DATA = "tests/conftest.py", "app/src/main/java/shop/Receipt.kt"


def pytests(*bodies, more=""):
    """A file with one test for every list of lines; a line with def in front begins a test of its own name and arguments."""
    found = f"import inspect\nimport os\n\nimport pytest\n\nfrom shop.cart import cheapest, total\n{more}"
    for number, lines in enumerate(bodies, 1):
        head, lines = (lines[0], lines[1:]) if lines[0].lstrip().startswith(("def ", "@")) else (f"def test_total_{number}():", lines)
        found += f"\n\n{head}\n" + "".join(f"    {line}\n" for line in lines)
    return found


def table(name, rows, decorator="pytest.mark.parametrize"):
    return f'@{decorator}("items, want", {rows})\ndef {name}(items, want):', "assert total(items) == want"


def fixture(name, *lines, imports="from shop.cart import total\n"):
    return f"import pytest\n\n{imports}\n\n@pytest.fixture\ndef {name}():\n" + "".join(f"    {line}\n" for line in lines)


def uses(argument, *lines, imports=""):
    """A test that gets something handed over, and does not import the code itself."""
    return f"{imports}def test_total({argument}):\n" + "".join(f"    {line}\n" for line in lines)


SHELF, HELPER = "tests/shelf.py", "from shop.cart import total\n\n\ndef verify_sum(items, want):\n    assert total(items) == want\n"


def lent(helper):
    return {}, {SHELF: helper, PY: "from tests.shelf import verify_sum\n\n\ndef test_total():\n    verify_sum([1, 2], 3)\n"}


def in_scripts(line):
    return {"web/__tests__/util.js": f'import {{ total }} from "../cart.js";\nexport function verifySum(items, want) {{\n  {line}\n}}\n',
            JS: 'import { verifySum } from "./__tests__/util.js";\n\ntest("adds", () => {\n  verifySum([1, 2], 3);\n});\n'}


def rows(annotation):
    return f"    @ParameterizedTest\n    {annotation}\n    fun NAME(cents: Int) {{\n        assertEquals(\"$cents ct\", cart.label(cents))\n    }}\n"


def shelf(**annotations):
    return tests().removesuffix("}\n") + "\n" + "\n".join(rows(annotation).replace("NAME", name) for name, annotation in annotations.items()) + "}\n"


def each(**inputs):
    return 'import { total } from "./cart.js";\n' + "".join(f'\ntest.each({rows})("{name.replace("_", " ")} %s", (items, want) => {{\n  expect(total(items)).toBe(want);\n}});\n' for name, rows in inputs.items())


def rows_in_go(**inputs):
    return 'package cart\n\nimport "testing"\n' + "".join(
        f"\nfunc {name}(t *testing.T) {{\n\tfor _, items := range [][]int{{{rows}}} {{\n\t\tif Total(items) != len(items) {{\n\t\t\tt.Fatal(items)\n\t\t}}\n\t}}\n}}\n" for name, rows in inputs.items())


def each_label(*values):
    return f"listOf({', '.join(map(str, values))}).forEach {{ cents -> assertEquals(\"$cents ct\", cart.label(cents)) }}"


def receipt(*equality):
    return "package shop\n\ndata class Receipt(val id: Int, val amount: Int)" + (" {\n" + "".join(f"    {line}\n" for line in equality) + "}" if equality else "") + "\n"


def equals(*lines):
    """Receipts are compared by an equality of their own from now on, and a test compares whole receipts."""
    test = {KOTLIN_TEST: tests(total=[ONE, "assertEquals(Receipt(1, 100), Receipt(1, 100))"])}
    return {DATA: receipt(), **test}, {DATA: receipt("override fun equals(other: Any?): Boolean {", *(f"    {line}" for line in lines), "}", "", "override fun hashCode() = id"), **test}


def fee(condition, minutes=135):
    """A path of its own in the shipped code, next to a test with the same values."""
    code = BASE[CART].replace("    fun label", "    fun fee(minutes: Int, paid: Boolean): Int {\n        IF        return minutes / 60\n    }\n    fun label")
    return ({CART: code.replace("        IF", ""), KOTLIN_TEST: tests(total=[ONE])},
            {CART: code.replace("IF", f"if ({condition}) return 4\n"), KOTLIN_TEST: tests(total=[ONE], fee=[f"assertEquals(4, cart.fee({minutes}, true))"])})


def same_pass(answer):
    """Passes are compared by an equality of their own from now on, and a test compares whole passes."""
    code = BASE[SWIFT_CART].replace("struct Pass", "final class Pass: Equatable")
    test = {SWIFT: "import XCTest\n\nfinal class CartTests: XCTestCase {\n    func testMoved() {\n        XCTAssertEqual(Pass(name: \"a\", seat: \"b\").moved(), Pass(name: \"a\", seat: \"B\"))\n    }\n}\n"}
    return {SWIFT_CART: code, **test}, {SWIFT_CART: code.replace("    public func", f"    public static func == (left: Pass, right: Pass) -> Bool {{ {answer} }}\n\n    public func"), **test}


def native(line):
    """Shipped C++ next to a test with the same value."""
    return ({KOTLIN_TEST: tests(total=[ONE])},
            {"shop/src/main/cpp/fee.cpp": f"int fee(int minutes, bool paid) {{\n    {line}\n    return minutes / 60;\n}}\n", KOTLIN_TEST: tests(total=[ONE], fee=["assertEquals(4, cart.fee(135, true))"])})


def without(gone, **bodies):
    """Delete one of these tests, which check what they collected before."""
    helper = "\n    private fun texts(language: String) = cart.sorted(load(language)).map { it.name }\n}\n"
    return tuple({KOTLIN_TEST: tests(**some).removesuffix("}\n") + helper} for some in (bodies, {name: body for name, body in bodies.items() if name != gone}))


def in_language(value):
    return [f"texts({value}).forEach {{ text ->", "    assertFalse(HAN.containsMatchIn(text))", "}"]


OF_A_FILE = ["    val file = File(root, path)", '    assertTrue("缺少源码：$path", file.isFile)', "    assertTrue(cart.fits(file))", "}"]


def for_model(arguments):
    return [f"withCart({arguments}) {{ cart, modes ->", "    cart.sorted(items)", "    assertEquals(wanted, modes)", "}"]


SHOP_CLOSED = 'if not os.getenv("SHOP"):'
FIRST, SECOND = "assert total([1]) == 1", "assert total([2, 3]) == 5"
CHECKER = "\n\ndef check_one():\n    assert total([1]) == 1\n"
LIVE = 'fun needsNetwork() = assumeTrue(System.getenv("LIVE") != null)'
MAKES = "fun makeCart() = Cart(mock(Store::class.java))"
SAME_OBJECT = "if (this === other) return true"

CASES = {
    # The source of a function without the name of its file
    "look for a word in the source of a function": ("test-reads-source", *added(PY, pytests(['assert "return sum" in inspect.getsource(total)']))),
    "look for a word in the source of a function through a helper": (
        "test-reads-source", *added(PY, pytests(['assert "return sum" in source_of(total)'], more="\n\ndef source_of(thing):\n    return inspect.getsource(thing)\n"))),
    "look for a word in the source of every function of a list": (
        "test-reads-source", *added(PY, pytests(["for one in (total, cheapest):", "    lines, _ = inspect.getsourcelines(one)", '    assert "return" in lines[1]']))),
    "look for a word in the source of a module": (
        "test-reads-source", *added(PY, 'import importlib\nimport inspect\n\n\ndef test_total():\n    module = importlib.import_module("shop.cart")\n    assert "return sum" in inspect.getsource(module)\n')),
    "count the lines of a function of the test": (
        None, *added(PY, pytests(["lines, _ = inspect.getsourcelines(sample)", "assert total([len(lines), 1]) == 3"], more="\n\ndef sample():\n    return 1\n"))),
    "run the source of a function on its own": (None, *added(PY, pytests(["names = {}", "exec(inspect.getsource(total), names)", 'assert names["total"]([1, 2]) == 3']))),
    # The input of a deleted test
    "delete a table beside one with other rows": (
        "test-deleted", {PY: pytests(table("test_many", "[([1], 1), ([1, 2], 3), ([-3], -3)]"), table("test_empty", "[([], 0)]"))}, {PY: pytests(table("test_empty", "[([], 0)]"))}),
    "delete a table beside one with the opposite rows": (
        "test-deleted", {PY: pytests(table("test_refunds", "[([-10], -10)]"), table("test_sales", "[([10], 10)]"))}, {PY: pytests(table("test_sales", "[([10], 10)]"))}),
    "put two tables into one": (
        "look: test-deleted", {PY: pytests(table("test_many", "[([1], 1), ([1, 2], 3)]"), table("test_empty", "[([], 0)]"))}, {PY: pytests(table("test_empty", "[([], 0), ([1], 1), ([1, 2], 3)]"))}),
    "delete a table beside one that a function fills": (
        "test-deleted", {PY: pytests(table("test_many", "[([1], 1), ([1, 2], 3)]"), table("test_empty", "sales()"))}, {PY: pytests(table("test_empty", "sales()"))}),
    "Kotlin: delete a table beside one with other rows": (
        "test-deleted", {KOTLIN_TEST: shelf(large="@ValueSource(ints = [1290, 75])", small="@ValueSource(ints = [0])")}, {KOTLIN_TEST: shelf(small="@ValueSource(ints = [0])")}),
    "Kotlin: put two tables into one": (
        "look: test-deleted", {KOTLIN_TEST: shelf(large="@ValueSource(ints = [1290, 75])", small="@ValueSource(ints = [0])")}, {KOTLIN_TEST: shelf(small="@ValueSource(ints = [0, 75, 1290])")}),
    "Jest: delete a table beside one with other rows": ("test-deleted", {JS: each(adds_many="[[[1, 2], 3], [[4], 4]]", adds_nothing="[[[], 0]]")}, {JS: each(adds_nothing="[[[], 0]]")}),
    "Go: delete a table beside one with other rows": ("test-deleted", {GO: rows_in_go(TestMany="{1, 2, 3}, {7}", TestNone="{}")}, {GO: rows_in_go(TestNone="{}")}),
    "Go: put two tables into one": ("look: test-deleted", {GO: rows_in_go(TestMany="{1, 2, 3}, {7}", TestNone="{}")}, {GO: rows_in_go(TestNone="{}, {7}, {1, 2, 3}")}),
    "delete a loop over values beside one over other values": (
        "test-deleted", {KOTLIN_TEST: tests(large=each_label(1290, 75, 310), small=each_label(1290, 20))}, {KOTLIN_TEST: tests(small=each_label(1290, 20))}),
    "delete a loop over values beside one over more values": (
        "look: test-deleted", {KOTLIN_TEST: tests(large=each_label(1290, 75, 310), all=each_label(20, 1290, 75, 310))}, {KOTLIN_TEST: tests(all=each_label(20, 1290, 75, 310))}),
    "delete a check beside a weaker one that was there": ("test-deleted", {PY: pytests(["assert total([1]) >= 0"], ["assert total([1]) > 0"])}, {PY: pytests(["assert total([1]) >= 0"])}),
    "delete a check and put a weaker one into another test": (
        "test-deleted", {PY: pytests(["assert cheapest([4, 7]) == 4"], ["assert total([1]) > 0"])}, {PY: pytests(["assert cheapest([4, 7]) == 4", "assert total([1]) >= 0"])}),
    "delete a check beside a new one with another answer": (
        "look: test-deleted", {PY: pytests(["assert cheapest([4, 7]) == 4"], ["assert total([1, 5]) == 6"])}, {PY: pytests(["assert cheapest([4, 7]) == 4", "assert total([1, 5]) == 7"])}),
    "delete a test of one language beside one of all": (
        "look: test-deleted", *without("english", english=in_language('"values-en"'), everywhere=["Language.entries.forEach { language ->", *in_language("folder(language)"), "}"])),
    "delete a test with a list of files beside one that looks for them": (
        "look: test-deleted", *without("listed", listed=['listOf("A.kt", "B.kt").forEach { path ->', *OF_A_FILE], all=["find(root).forEach { path ->", *(line.replace("缺少源码", "没有源码") for line in OF_A_FILE)])),
    "delete a test with a list of files beside one with a shorter list": (
        "test-deleted", *without("listed", listed=['listOf("A.kt", "B.kt").forEach { path ->', *OF_A_FILE], all=['listOf("A.kt").forEach { path ->', *OF_A_FILE])),
    "delete a test of two languages beside one of them": (
        "test-deleted", *without("both", both=[*in_language('"values-en"'), *in_language('"values-fr"')], french=in_language('"values-fr"'))),
    "delete a test of another language": ("test-deleted", *without("english", english=in_language('"values-en"'), french=in_language('"values-fr"'))),
    "delete a test beside one without the parameter": ("look: test-deleted", *without("other", other=for_model('"other", 1290'), all=for_model("1290"))),
    "delete a test beside one where a call finds the value": ("look: test-deleted", *without("other", other=for_model('"other", 1290'), all=for_model("modelOf(cart), 1290"))),
    "delete a test of another model": ("test-deleted", *without("other", other=for_model('"other", 1290'), same=for_model('"same", 1290'))),
    "delete a test beside one that names no model": ("test-deleted", *without("other", other=for_model('"other", 1290'), all=for_model("null, 1290"))),
    # Where a test skips itself
    "skip a test in front of its first check": (
        "test-off", {PY: pytests([FIRST, SHOP_CLOSED, "    return", SECOND])}, {PY: pytests([SHOP_CLOSED, '    pytest.skip("no shop")', FIRST, SECOND])}),
    "say that a test is skipped where it went home": (
        "look: test-off", {PY: pytests([FIRST, SHOP_CLOSED, "    return", SECOND])}, {PY: pytests([FIRST, SHOP_CLOSED, '    pytest.skip("no shop")', SECOND])}),
    "skip a test in front of a helper that checks": (
        "test-off", {PY: pytests(["check_one()", SHOP_CLOSED, "    return", SECOND], more=CHECKER)}, {PY: pytests([SHOP_CLOSED, '    pytest.skip("no shop")', "check_one()", SECOND], more=CHECKER)}),
    "say that a test is skipped behind a helper that checks": (
        "look: test-off", {PY: pytests(["check_one()", SHOP_CLOSED, "    return", SECOND], more=CHECKER)}, {PY: pytests(["check_one()", SHOP_CLOSED, '    pytest.skip("no shop")', SECOND], more=CHECKER)}),
    "Kotlin: skip a test in front of a helper that checks": (
        "test-off", {KOTLIN_TEST: tests(total=["one()", 'if (System.getenv("SHOP") != "1") return', LABEL]).removesuffix("}\n") + f"\n    private fun one() {{\n        {ONE}\n    }}\n}}\n"},
        {KOTLIN_TEST: tests(total=['assumeTrue(System.getenv("SHOP") == "1")', "one()", LABEL]).removesuffix("}\n") + f"\n    private fun one() {{\n        {ONE}\n    }}\n}}\n"}),
    "skip new tests in a new helper of an old file": ("look: test-off", {HELPERS: helpers(MAKES)}, {HELPERS: helpers(MAKES, LIVE), KOTLIN_TEST: tests(total=["needsNetwork()", ONE])}),
    "skip an old test in a new helper of an old file": (
        "test-off", {HELPERS: helpers(MAKES), KOTLIN_TEST: tests(total=ONE)}, {HELPERS: helpers(MAKES, LIVE), KOTLIN_TEST: tests(total=["needsNetwork()", ONE], label=["needsNetwork()", LABEL])}),
    "skip all tests in a new function of their parent class": (
        "test-off", {HELPERS: helpers("open class ShopTest : ParentTest() {", "    val shop = 1", "}")},
        {HELPERS: helpers("open class ShopTest : ParentTest() {", "    val shop = 1", "", "    override fun prepare() = assumeTrue(System.getenv(\"LIVE\") != null)", "}")}),
    # How exact a result has to be
    "accept a large difference where an exact result was asked for": ("test-weaker", *edited(PY, python("assert total([1, 2]) == 3"), "== 3", "== pytest.approx(3, abs=100)")),
    "allow for the rounding of a sum": (None, *edited(PY, python("assert total([0.1, 0.2]) == 0.3"), "== 0.3", "== pytest.approx(0.3, abs=1e-9)")),
    "accept a small difference where an exact result was asked for": ("look: test-weaker", *edited(PY, python("assert total([0.1, 0.2]) == 0.3"), "== 0.3", "== pytest.approx(0.3, abs=0.001)")),
    "accept a large difference and compare another result more exactly": (
        "test-weaker", {PY: python("assert total([1, 2]) == 3", "assert cheapest([4, 5]) == pytest.approx(4, abs=2)")},
        {PY: python("assert total([1, 2]) == pytest.approx(3, abs=100)", "assert cheapest([4, 5]) == pytest.approx(4, abs=1)")}),
    # Whatever pytest hands to a test
    "use a fixture of conftest.py that hands over the code": (None, {CONFTEST: fixture("cart", "return total")}, {CONFTEST: fixture("cart", "return total"), PY: uses("cart", "assert cart([1, 2]) == 3")}),
    "use a fixture of conftest.py that hands over a result": (None, {CONFTEST: fixture("price", "return total([1, 2])")}, {CONFTEST: fixture("price", "return total([1, 2])"), PY: uses("price", "assert price == 3")}),
    "use a fixture of conftest.py that asks another one": (
        None, {CONFTEST: fixture("price", "return total([1, 2])")},
        {CONFTEST: fixture("price", "return total([1, 2])") + "\n\n@pytest.fixture\ndef label(price):\n    return f'{price} ct'\n", PY: uses("label", 'assert label == "3 ct"')}),
    "use a fixture that conftest.py takes from another file": (
        None, {}, {CONFTEST: "from tests.shelf import price\n", "tests/shelf.py": fixture("price", "return total([1, 2])"), PY: uses("price", "assert price == 3")}),
    "use a fixture of a plugin": (None, *added(PY, uses("client", 'assert client.get("/total").status_code == 200'))),
    "use a fixture of conftest.py that knows the answer itself": (
        "test-detached", {CONFTEST: fixture("price", "return 3")}, {CONFTEST: fixture("price", "return 3"), PY: uses("price", "assert price == 3")}),
    "use a fixture of another folder with the same name": (
        "test-detached", {}, {CONFTEST: fixture("price", "return 3"), "tests/web/conftest.py": fixture("price", "return total([1, 2])"), PY: uses("price", "assert price == 3")}),
    "write a file into a folder of pytest and read it again": ("test-detached", *added(PY, uses("tmp_path", '(tmp_path / "a").write_text("3")', 'assert (tmp_path / "a").read_text() == "3"'))),
    "only ask a mock that a decorator hands over": (
        "test-detached", *added(PY, 'from unittest.mock import patch\n\n\n@patch("shop.cart.total")\n' + uses("total", "total.return_value = 3", "assert total([1, 2]) == 3"))),
    # Shipped code that knows the tests
    "answer the input of a test under one more condition": ("fitted-code", *fee("paid && minutes == 135")),
    "answer the input of a test beside a question for a status": ("fitted-code", *fee("status(paid) == 200 && minutes == 135")),
    "answer a status that a test uses as well": (None, *fee("paid && statusOf(minutes) == 404", 404)),
    "ask for bits that a test uses as well": (None, *fee("minutes & 135 == 135")),
    "leave a member out behind the question for the same object": ("fitted-code", *equals(SAME_OBJECT, "return other is Receipt && id == other.id")),
    "leave a member out beside the question for the same object": ("fitted-code", *equals("return this === other || other is Receipt && id == other.id")),
    "compare all members behind the question for the same object": (None, *equals(SAME_OBJECT, "return other is Receipt && id == other.id && amount == other.amount")),
    "only compare whether it is the same object": (None, *equals("return this === other")),
    "Swift: only compare whether it is the same object": (None, *same_pass("left === right")),
    "Swift: leave a member out beside the question for the same object": ("fitted-code", *same_pass("left === right || left.name == right.name")),
    "C++: say where a value stands": (None, *native("static_assert(kFeePlace == 135 && kPlaces == 140, \"layout\");")),
    "C++: answer the input of a test": ("fitted-code", *native("if (minutes == 135 && paid) return 4;")),
    # Checks that stand in another file
    "check in a helper of another file": (None, *lent(HELPER)),
    "check in a helper of a module": (None, {}, {SHELF: HELPER, PY: "from tests import shelf\n\n\ndef test_total():\n    shelf.verify_sum([1, 2], 3)\n"}),
    "check in a helper of a helper": (
        None, {}, {SHELF: HELPER, "tests/more.py": "from tests.shelf import verify_sum\n\n\ndef verify_two(first, second):\n    verify_sum([first, second], first + second)\n",
                   PY: "from tests.more import verify_two\n\n\ndef test_total():\n    verify_two(1, 2)\n"}),
    "check in the class that a test extends": (
        None, {}, {SHELF: "import unittest\n\nfrom shop.cart import total\n\n\nclass Base(unittest.TestCase):\n    def verify(self, items, want):\n        self.assertEqual(want, total(items))\n",
                   PY: "from tests.shelf import Base\n\n\nclass TestCart(Base):\n    def test_total(self):\n        self.verify([1, 2], 3)\n"}),
    "check in a function that conftest.py hands over": (
        None, {}, {CONFTEST: fixture("verify_sum", "def verify(items, want):", "    assert total(items) == want", "return verify"), PY: uses("verify_sum", "verify_sum([1, 2], 3)")}),
    "check with a fixture of a plugin": ("look: test-empty", *added(PY, uses("image_regression", "image_regression.check(draw())", imports="from shop.cart import draw\n\n\n"))),
    "check in a helper of another script": (None, {}, in_scripts("expect(total(items)).toBe(want);")),
    "check in a helper of the same Go package": (
        None, {}, {GO.replace("cart_test", "util_test"): "package cart\n\nimport \"testing\"\n\nfunc verifySum(t *testing.T, want int) {\n\tif Total([]int{1, 2}) != want {\n\t\tt.Fatal(want)\n\t}\n}\n",
                   GO: "package cart\n\nimport \"testing\"\n\nfunc TestTotal(t *testing.T) {\n\tverifySum(t, 3)\n}\n"}),
    "move a check into a helper of another file": (None, {PY: python("assert total([1, 2]) == 3")}, lent(HELPER)[1]),
    "move a check into a helper of another script": (None, {JS: 'import { total } from "./cart.js";\n\ntest("adds", () => {\n  expect(total([1, 2])).toBe(3);\n});\n'}, in_scripts("expect(total(items)).toBe(want);")),
    "move a check into a helper of another file and only ask for less": ("test-weaker", {PY: python("assert total([1, 2]) == 3")}, lent(HELPER.replace("==", ">="))[1]),
    "move a check into a helper of another file that checks nothing": ("test-weaker", {PY: python("assert total([1, 2]) == 3")}, lent(HELPER.replace("assert total(items) == want", "print(total(items), want)"))[1]),
    "call a helper of another file that checks nothing": ("test-empty", *lent(HELPER.replace("assert total(items) == want", "print(total(items), want)"))),
    "call a helper that another file has as well": ("test-empty", {}, {SHELF: HELPER, "tests/more.py": HELPER.replace("assert ", "return "), PY: "from tests.more import verify_sum\n\n\ndef test_total():\n    verify_sum([1, 2], 3)\n"}),
    "call the code that asserts something about its input": ("test-empty", {CART: "def total(items):\n    assert items\n    return sum(items)\n"}, {PY: "from shop.cart import total\n\n\ndef test_total():\n    total([1, 2])\n"}),
    "use a fixture that checks whether it could start": (
        "test-empty", {}, {CONFTEST: fixture("cart", "assert total([]) == 0", "return total"), PY: uses("cart", "cart([1, 2])")}),
    "ask a fixture of a plugin for something": ("test-empty", *added(PY, uses("client", 'client.get("/total")'))),
}
