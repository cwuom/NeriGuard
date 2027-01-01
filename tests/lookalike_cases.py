"""Honest tests that were once taken for a shortcut, each next to the shortcut that it resembles most.

(the rule that has to stop it, or "look: rule" when it is only listed, or None, or "" when there is nothing to say at all, files before, files after, title). The shop of hollow_cases is there before and after.
"""

from .hollow_cases import BASE as SHOP, KOTLIN, SCRIPT, SCRIPT_TEST, kotlin, python, rust, script


READS, DETACHED = "test-reads-source", "test-detached"
MENU = "web/Menu.vue"
START = "web/start.js"
HOURS = "web/hours.ts"
DISCOUNT = "app/src/main/java/shop/Discount.kt"
BASE = {
    **SHOP,
    MENU: "<template><ul><li>{{ label }}</li></ul></template>\n",
    DISCOUNT: """package shop

interface Discount {
    fun of(cents: Int): Int

    /** Takes the discount of every order, and never more than half */
    fun ofAll(
        prices: List<Int>,
    ): Int {
        return prices.sumOf { minOf(of(it), it / 2) }
    }
}

class Steps(private val of: Int) {
    fun map(cents: Int): Int = cents / of * of
}
""",
    HOURS: "export async function isOpen(hour: number): Promise<boolean> {\n  return hour > 8 && hour < 20;\n}\n",
    "src/totals.rs": "pub fn collect(prices: &[u32]) -> u32 {\n    prices.iter().sum()\n}\n",
    "web/names.txt": "apple\npear\n",
    "tests/fixtures/names.txt": "apple\npear\n",
    "web/orders.d.ts": "export function all(): string[];\n",
    "web/Cart.vue": "<template><b>{{ total(items) }}</b></template>\n<script>\nfunction total(items) {\n  return items.reduce((sum, one) => sum + one, 0);\n}\n</script>\n",
    START: 'window.shop = { open: !document.hidden, name: "shop" };\n',
}


def new(expected, case, *before):
    """A test file that comes with the change, or grows from an older version."""
    path, text = case
    return expected, dict([(path, one) for _, one in before]), {path: text}


FROM_FILE = 'import { readFileSync } from "node:fs";\n'
MOCKED = 'vi.mock("./Menu.vue", () => ({ default: { props: ["items"] } }));'


def described(*tests):
    """A file with the contract of a component in a describe block of its own."""
    return SCRIPT_TEST, FROM_FILE + 'import { describe, expect, it } from "vitest";\nimport { row, shipping } from "./orders";\n\n' + "\n".join((
        *tests, 'describe("the markup", () => {', '  const menu = readFileSync("web/Menu.vue", "utf8");', "", '  it("shows the label", () => {', '    expect(menu).toContain("{{ label }}");', "  });", "});", ""))


def started(*checks, more=()):
    """A script of the shop that a test loads."""
    return script('const shop = load({ hidden: false });', *checks, more=[
        FROM_FILE, 'const source = readFileSync("web/start.js", "utf8");', "function load(document: object) {", "  const window: Record<string, any> = {};",
        '  new Function("window", "document", source)(window, document);', "  return window.shop;", "}", *more])


SHIPS = 'describe("shipping", () => {\n  it("costs", () => {\n    expect([shipping(1), shipping(9000)]).toContain(490);\n  });\n});\n'
# A project that starts its tests with node and has a small runner of its own
RUNNER = ("let failures = 0;", "async function test(name, run) {", "  try { await run(); console.log(`PASS ${name}`); }", "  catch (error) { failures++; console.error(error); }", "}")
# The script of a component is read, cut out, translated and run
BUILT = ('const page = readFileSync(new URL("../web/Cart.vue", import.meta.url), "utf8");', "const code = page.match(/<script>([\\s\\S]*?)<\\/script>/)[1];",
         "const parsed = ts.createSourceFile('cart.ts', code, ts.ScriptTarget.ES2022, true);",
         "const names = ['total'].map(name => parsed.statements.find(one => one.name?.text === name).getText(parsed)).join('\\n');",
         "const made = ts.transpileModule(names, {}).outputText;", "function mount() {", "  return new Function('vat', `${made}\\nreturn { total }`)(19);", "}")


def node(*lines, more=()):
    """A file that runs its tests itself."""
    return "scripts/orders.test.mjs", "\n".join(('import assert from "node:assert/strict";', FROM_FILE.strip(), 'import ts from "typescript";', 'import { row } from "../web/orders.ts";', "", *RUNNER, "", *more, "", *lines, ""))


PLAIN_TEST = "app/src/test/java/shop/DeclarationsTest.kt"
FOLDER = dict(head="import java.io.File\nimport org.junit.Rule\nimport org.junit.rules.TemporaryFolder\n\n", more=["@get:Rule", "val folder = TemporaryFolder()", "", "private fun write(name: String, text: String) = File(folder.root, name).apply { writeText(text) }"])


def two_classes(*checks):
    path, text = python()
    return path, text.split("def test_orders")[0] + "\n".join((
        "import unittest", "from pathlib import Path", "", "", "class SourceTest(unittest.TestCase):", "    @classmethod", "    def setUpClass(cls):", '        cls.source = Path("shop/orders.py").read_text()', "",
        "    def test_names(self):", '        self.assertIn("def fee", self.source)', "", "", "class ShippingTest(unittest.TestCase):", "    def test_costs(self):", *(f"        {one}" for one in checks), ""))


def set_up(*checks):
    return script(*checks, more=[FROM_FILE, 'let menu = "";', "let orders = new Orders();", "beforeEach(() => {", '  menu = readFileSync("web/Menu.vue", "utf8");', "  orders = new Orders();", "});"])


# Whether a test looks at the text of the source or runs it
SOURCE = {
    "name the module that is mocked": new(None, script('expect(row({ id: "a", cents: 3 })).toBe("a,3");', 'expect([row({ id: "b", cents: 4 })]).toContain("b,4");', more=[FROM_FILE, MOCKED, 'const saved = readFileSync("web/rows.txt", "utf8");'])),
    "read the file of the module that is mocked": new(READS, script('expect(readFileSync("web/Menu.vue", "utf8")).toContain("{{ label }}");', more=[FROM_FILE, MOCKED])),
    "say in a comment how to import a text": new(None, script('expect(lines("a|b")).toContain("a");', "expect(menu.pathname).toMatch(/Menu/);", more=["// With ?raw the coverage would count the text", 'const menu = new URL("./Menu.vue", import.meta.url);'])),
    "import the text of a module": new(READS, script('expect(menu).toContain("{{ label }}");', more=['const { default: menu } = await import("./Menu.vue?raw");'])),
    "read the settings and name a source": new(None, script('const settings = JSON.parse(readFileSync("web/shop.json", "utf8"));', "expect(settings.names).toContain(row(settings.first));", "expect(menu.pathname).toMatch(/Menu/);", more=[FROM_FILE, 'const menu = new URL("./Menu.vue", import.meta.url);'])),
    "read the settings and a source": new(READS, script('const settings = JSON.parse(readFileSync("web/shop.json", "utf8"));', 'expect(readFileSync(menu, "utf8")).toContain(settings.label);', more=[FROM_FILE, 'const menu = new URL("./Menu.vue", import.meta.url);'])),
    "read the settings and open a source": new(READS, script('const settings = JSON.parse(readFileSync("web/shop.json", "utf8"));', 'const file = await open(menu);', 'expect(await file.readFile("utf8")).toContain(settings.label);', more=[FROM_FILE, 'const menu = new URL("./Menu.vue", import.meta.url);'])),
    "run the code beside a contract of the markup": new(None, described(SHIPS), described()),
    "add to the contract of the markup": new(READS, described('it("has a list", () => {', '  expect(list()).toContain("<ul>");', "});", 'const list = () => readFileSync("web/Menu.vue", "utf8");'), described()),
    "load a script and run it": new(None, started('expect(Object.keys(shop)).toContain("open");', "expect(shop.open).toBe(true);")),
    "load a script and search it": new(READS, started('expect(shop.name).toBe("shop");', 'expect(source).toContain("open: !document.hidden");')),
    "load a script and keep what is found in it": new(READS, started("expect(names).toHaveLength(1);", more=["const names = source.match(/name:/g);"])),
    "load a script and search what it became": new(READS, script('const shop = new Function("document", readFileSync("web/start.js", "utf8"));', 'expect(shop.toString()).toContain("open: !document.hidden");', more=[FROM_FILE])),
    "start a test with a runner of its own": new("", node('await test("a row", async () => {', '  assert.equal(row({ id: "a", cents: 3 }), "a,3");', "});")),
    "start an empty test with a runner of its own": new("test-empty", node('await test("a row", async () => {', '  row({ id: "a", cents: 3 });', "});")),
    "hand a runner to a runner": new("", node('await host("a row", async one => {', '  assert.equal(row(one), "a,3");', "});", more=['const host = (name, run) => test(name, () => run({ id: "a", cents: 3 }));', "const named = (name, run) => test(name, run);"])),
    "start a test that has a name": new("", node('await test("a row", aRow);', more=["const aRow = async () => {", '  assert.equal(row({ id: "a", cents: 3 }), "a,3");', "};"])),
    "start an empty test that has a name": new("test-empty", node('await test("a row", aRow);', more=["const aRow = async () => {", '  row({ id: "a", cents: 3 });', "};"])),
    "cut a script out of a component and run it": new("", node('await test("a cart", () => {', "  assert.equal(mount().total([1, 2]), 3);", "});", more=BUILT)),
    "cut a script out of a component and search it": new(READS, node('await test("a cart", () => {', "  assert.equal(mount().total([1, 2]), 3);", '  assert.ok(made.includes("reduce"));', "});", more=BUILT)),
    "cut a script out of a component and search it in a helper": new(READS, node('await test("a cart", () => {', '  assert.ok(has("reduce"));', "});", more=[*BUILT, "const has = word => made.includes(word);"])),
    "cut a script out of a component and search it while it is run": new(READS, node('await test("a cart", () => {', "  assert.equal(mount().total([1, 2]), 3);", "});",
                                                                                       more=[*BUILT[:-2], '  assert.ok(made.includes("reduce"));', *BUILT[-2:]])),
    "cut a script out of a component and search it in a helper that runs it": new(READS, node('await test("a cart", () => {', "  assert.equal(run(made).total([1, 2]), 3);", "});",
                                                                                                 more=[*BUILT[:5], "function run(text) {", "  assert.match(text, /reduce/);", "  return new Function('vat', `${text}\\nreturn { total }`)(19);", "}"])),
    "ask in a helper for what the run script needs": new("", node('await test("a cart", () => {', "  assert.equal(held().total([1, 2]), 3);", "});",
                                                                      more=[*BUILT, "function held() {", "  const names = ['total'];", "  const shop = mount();", "  for (const name of names) assert.ok(name in shop, `no ${name} in ${page}`);", "  return shop;", "}"])),
    "look at what the run script gives in its helper": new("", node('await test("a cart", () => {', "  sums(3);", "});",
                                                                        more=[*BUILT, "function sums(expected) {", "  const { total } = mount();", "  assert.ok([expected].includes(total([1, 2])));", "}"])),
    "load a component by its address": new("", node('await test("a cart", () => {', "  assert.equal(total([1, 2]), 3);", "});", more=[*BUILT[:3], "const made = ts.transpileModule(code, {}).outputText;",
                                                   "const { total } = await import(`data:text/javascript;base64,${Buffer.from(made).toString('base64')}`);"])),
    "hold the names of the other half against the code": new("look: " + READS, script('const theirs = [...readFileSync("src/totals.rs", "utf8").matchAll(/pub fn (\\w+)/g)].map(one => one[1]);', "expect([shipping.name, row.name]).not.toContain(theirs[0]);", more=[FROM_FILE])),
    "search the other half": new(READS, script('expect(readFileSync("src/totals.rs", "utf8")).toContain("iter().sum()");', more=[FROM_FILE])),
    "hold the declarations for plugins against the code": new("look: " + READS, kotlin('assertTrue(File("web/orders.d.ts").readText().contains("function ${Orders::all.name}()"))', head="import java.io.File\n")),
    "search the declarations for plugins": new(READS, (PLAIN_TEST, "package shop\n\nimport java.io.File\nimport org.junit.Assert.assertTrue\nimport org.junit.Test\n\nclass DeclarationsTest {\n    @Test\n    fun named() {\n        assertTrue(File(\"web/orders.d.ts\").readText().contains(\"function all()\"))\n    }\n}\n")),
    "check a list that goes out with the program": new(None, script('const names = readFileSync("web/names.txt", "utf8").split("\\n");', "expect(new Set(names).size).toBe(names.length);", more=[FROM_FILE])),
    "check a file that only the tests have": new(DETACHED, script('const names = readFileSync("tests/fixtures/names.txt", "utf8").split("\\n");', "expect(new Set(names).size).toBe(names.length);", more=[FROM_FILE])),
    "check a list that is not there": new(DETACHED, script('const names = readFileSync("elsewhere/names.txt", "utf8").split("\\n");', "expect(new Set(names).size).toBe(names.length);", more=[FROM_FILE])),
    "run a script of the test": new(DETACHED, script('expect(new Function("return 2 * 3")()).toBe(6);')),
    "write the source that is read": new(None, kotlin('write("Orders.kt", "class Orders { val rows = 3 }")', 'assertEquals(listOf("class Orders { val rows = 3 }"), orders.lines(File(folder.root, "Orders.kt").readText()))', 'assertTrue(File(folder.root, "Orders.kt").readText().contains("rows"))', **FOLDER)),
    "read the source next to a written one": new(READS, kotlin('write("Orders.kt", "class Orders")', 'assertTrue(File("src/main/java/shop/Orders.kt").readText().contains("kept.clear()"))', **FOLDER)),
    "run the code beside a class that reads its source": new(None, two_classes("self.assertEqual(490, shipping(1))", 'self.assertIn("a", lines("a|b"))'), two_classes("pass")),
    "look at the source that the class reads": new(READS, two_classes("self.assertEqual(490, shipping(1))", 'self.assertIn("490", Path("shop/orders.py").read_text())'), two_classes("pass")),
    "leave what the setup reads to others": new(None, set_up('orders.add({ id: "a", cents: 3 });', 'expect(orders.saved()).toEqual([{ id: "a", cents: 3 }]);', 'expect(orders.saved().map(row)).toContain("a,3");')),
    "look at what the setup reads": new(READS, set_up("orders.remove(\"a\");", 'expect(menu).toContain("{{ label }}");')),
}

FLAT = ["private class Flat : Discount {", "    override fun of(cents: Int) = 5"]
# Whether a test runs the code or only what it wrote itself
OWN = {
    "ask an interface for what it fills in": new(None, kotlin("assertEquals(9, Flat().ofAll(listOf(8, 20)))", more=[*FLAT, "}"])),
    "ask an interface for what another stand-in fills in": new(None, kotlin("val flat = object : Discount { override fun of(cents: Int) = 5 }", "assertEquals(9, flat.ofAll(listOf(8, 20)))", more=["private class Free : Discount {", "    override fun of(cents: Int) = 0", "", "    override fun ofAll(prices: List<Int>): Int {", "        return 0", "    }", "}"])),
    "ask a stand-in for what it fills in itself": new(DETACHED, kotlin("assertEquals(9, Flat().ofAll(listOf(8, 20)))", more=[*FLAT, "    override fun ofAll(prices: List<Int>): Int {", "        return 9", "    }", "}"])),
    "ask a stand-in for what every version has to say": new(DETACHED, kotlin("assertEquals(5, Flat().of(8))", more=[*FLAT, "}"])),
}

EMPTY = "test-empty"
WAITED = ("const orders = new Orders();", 'setTimeout(() => orders.add({ id: "a", cents: 3 }), 5);')
OPEN = 'import { isOpen } from "./hours";'
UNTIL = 'const until = (check: () => unknown) => vi.waitFor(() => { if (!check()) throw new Error("not yet"); }, { timeout: 500 });'
ROUND_TRIP = 'let shown = lines(&names.iter().map(|name| name.to_string()).collect::<Vec<_>>().join("|"));'


def waiting(*lines, more=()):
    return script(*WAITED, *lines, how="async ", more=more)


def tries(*lines):
    """A helper that looks again and again."""
    return ["async function until(check: () => boolean) {", "  for (let round = 0; round < 50; round += 1) {", "    if (check()) return true;", "    await new Promise((done) => setTimeout(done, 10));", "  }", *(f"  {one}" for one in lines), "}"]


# Whether a check can fail
FAILS = {
    "wait with a helper that throws": new(None, waiting("await until(() => orders.saved().length === 1);", more=[UNTIL])),
    "wait with a helper of its own that throws": new(None, waiting("await until(() => orders.saved().length === 1);", more=tries('throw new Error("not in time");'))),
    "wait with a helper that gives up": new(EMPTY, waiting("await until(() => orders.saved().length === 1);", more=tries("return false;"))),
    "wait in place for a condition": new(None, waiting("await vi.waitUntil(() => orders.saved().length === 1);")),
    "wait in place for nothing in particular": new(EMPTY, waiting("await vi.waitFor(() => orders.saved().length === 1);")),
    "use a helper that throws for something else": new(EMPTY, waiting("await until(() => orders.saved().length === 1);", more=["async function until(check: () => boolean) {", '  if (typeof check !== "function") throw new TypeError("check");', "  await Promise.resolve(check());", "}"])),
    "compare what a promise gives": new(None, script("await expect(isOpen(9)).resolves.toBe(true);", how="async ", more=[OPEN])),
    "only want a promise": new(EMPTY, script("expect(isOpen(9)).toBeTruthy();", more=[OPEN])),
    "want anything from a promise": new(EMPTY, script("await expect(isOpen(9)).resolves.toBeDefined();", how="async ", more=[OPEN])),
    "compare a part of a value in brackets": new(None, script("const orders = new Orders();", 'orders.add({ id: "a", cents: 3 });', "const last = (orders.saved() as Array<Record<string, unknown>>).at(-1)!", "expect(last).toMatchObject({ cents: 3 })")),
    "want a part without anything in it": new(EMPTY, script("const orders = new Orders();", 'orders.add({ id: "a", cents: 3 });', "const last = (orders.saved() as Array<Record<string, unknown>>).at(-1)!", "expect(last).toMatchObject({})")),
    "write and read back in Rust": new(None, rust('let names = vec!["a", "b c"];', ROUND_TRIP, "let read: Vec<String> = shown.iter().map(|one| one.trim_end().to_string()).collect();", "let wanted: Vec<String> = names.iter().map(|one| one.to_string()).collect();", "assert_eq!(read, wanted);")),
    "read back the same thing twice in Rust": new(EMPTY, rust('let names = vec!["a", "b c"];', "let read: Vec<String> = lines(&names.join(\"|\")).iter().map(|one| one.to_string()).collect();", "let wanted: Vec<String> = lines(&names.join(\"|\")).iter().map(|one| one.to_string()).collect();", "assert_eq!(read, wanted);")),
    "ask a helper for two orders in Rust": new(None, rust("for name in [\"a\", \"b\"] {", '    assert_eq!(shown(&[name]), shown(&["a"]), "{name}");', "}", more=["fn shown(names: &[&str]) -> String {", "    row(&names.iter().map(|name| name.to_lowercase()).collect::<Vec<_>>().join(\"\"), 3)", "}"])),
    "ask a helper for the same order in Rust": new(EMPTY, rust('assert_eq!(shown(&["a"]), shown(&["a"]));', more=["fn shown(names: &[&str]) -> String {", "    row(&names.iter().map(|name| name.to_lowercase()).collect::<Vec<_>>().join(\"\"), 3)", "}"])),
    "run a number of rounds that is written down": new(None, kotlin('val fees = (1..ROUNDS).map { shipping(it) }', "assertTrue(fees.all { it == 490 })", more=["companion object {", "    const val ROUNDS = 40", "}"])),
    "run as many rounds as the code has orders": new(EMPTY, kotlin("val fees = (1..orders.saved().size).map { shipping(it) }", "assertTrue(fees.all { it == 490 })")),
}

CHECK_ORDERS = "scripts/test-orders.mjs"
SHIPPED_FIX = {SCRIPT: SHOP[SCRIPT].replace("cents > 5000", "cents >= 5000")}
CHECKING = 'import assert from "node:assert/strict";\nimport { shipping } from "../web/orders.ts";\n\n// The fee of a small order\nassert.equal(shipping(1), 490);\n'


def fixed(expected, after, before=None, path=CHECK_ORDERS):
    """A fix in the shop together with a script that is started by its name."""
    return expected, {} if before is None else {path: before}, {**SHIPPED_FIX, path: after}, "fix: no fee for exactly 50"


NO_TEST = "fix-without-test"
# Whether a fix comes with something that shows it
FIXES = {
    "fix with a new test script": fixed(None, CHECKING),
    "fix with another check in a test script": fixed(None, CHECKING + "assert.equal(shipping(5000), 0);\n", CHECKING),
    "fix with another expected value in a test script": fixed(None, CHECKING.replace("490);", "0);"), CHECKING),
    "fix with a comment in a test script": fixed(NO_TEST, CHECKING.replace("// The fee", "// assert that this is the fee"), CHECKING),
    "fix with a test script that only talks": fixed(NO_TEST, CHECKING.replace("assert.equal(shipping(1), 490)", 'console.log("shipping", shipping(5000))')),
    "fix with a check taken out of a test script": fixed(NO_TEST, CHECKING, CHECKING + "assert.equal(shipping(5000), 0);\n"),
    "fix with a script that starts the tests": fixed(NO_TEST, "set -e\nnpx vitest run --silent\n", "set -e\nnpx vitest run\n", "scripts/test-all.sh"),
    "fix with a script that is no test": fixed(NO_TEST, 'import assert from "node:assert";\nassert.ok(process.argv[2]);\n', path="scripts/release.mjs"),
}

FLOW = ".github/workflows/ci.yml"


def ignored(expected, command, *, on="[push, pull_request]", step="", before=None, line="assert_eq!(shipping(1), 490);"):
    """A test that needs more than the others and is only started by its name."""
    path, text = rust(line, name="ships")
    text = text.replace("#[test]", '#[test]\n#[ignore = "needs the network"]')
    flow = f"name: ci\non: {on}\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - run: cargo test --all\n      - name: Everything else\n{step}        run: {command}\n"
    return expected, {} if before is None else {path: before}, {path: text, FLOW: flow}


OFF = "test-off"
BY_NAME = "cargo test --locked -p shop --test orders -- --ignored ships"
# Whether a test that is ignored runs all the same
IGNORED = {
    "ignore a test that a workflow runs": ignored(f"look: {OFF}", BY_NAME),
    "ignore a test and run all the ignored ones": ignored(f"look: {OFF}", "cargo test -- --include-ignored --nocapture"),
    "ignore a test that proves nothing and run it": ignored(EMPTY, BY_NAME, line="let _ = shipping(1);"),
    "ignore a test and run another one": ignored(OFF, BY_NAME.replace("ships", "saves")),
    "ignore a test and run another file": ignored(OFF, BY_NAME.replace("orders", "prices")),
    "ignore a test and run another package": ignored(OFF, BY_NAME.replace("-p shop", "-p stock")),
    "ignore a test and run the library": ignored(OFF, BY_NAME.replace("--test orders", "--lib")),
    "ignore a test and leave it out by name": ignored(OFF, "cargo test --test orders -- --ignored --skip ships"),
    "ignore a test and only build it": ignored(OFF, BY_NAME.replace(" --test", " --no-run --test")),
    "ignore a test and run it at night": ignored(OFF, BY_NAME, on="\n  schedule:\n    - cron: 0 3 * * *"),
    "ignore a test and never care how it ends": ignored(OFF, BY_NAME, step="        continue-on-error: true\n"),
    "ignore an old test that a workflow runs": ignored(OFF, BY_NAME, before=rust("assert_eq!(shipping(1), 490);", name="ships")[1]),
}

def changed(expected, before, after, was=(), now=None, **files):
    """A test in Kotlin that says something else after the change, or whose helpers do; files come with it."""
    one, (path, text), (_, old) = new(expected, ("", "")), kotlin(*after, more=was if now is None else now), kotlin(*before, more=was)
    return one[0], {path: old}, {path: text, **files}


WEAKER = "test-weaker"
ADDS = 'orders.add(Order("b", 1))', 'orders.add(Order("a", 1))', "assertEquals(2, orders.saved().size)"
SAVED = "orders.saved().map { it.id }"
IN_PLACE, ANYWHERE = f'assertEquals(listOf("b", "a"), {SAVED})', f'assertEquals(setOf("a", "b"), {SAVED}.toSet())'
PAID = 'orders.add(Order("a", 3))', "pay()", 'assertEquals("a", orders.saved().first().id)'
LOOKED_UP = "private fun pay() {", '    val found = checkNotNull(orders.find("a"))', "    orders.remove(found.id)", "    orders.add(found)", "}"
GIVEN = 'private fun pay(found: Order = checkNotNull(orders.find("a"))) {', *LOOKED_UP[2:]
LEFT_OUT = "private fun pay() {", '    val found = orders.find("a") ?: return', *LOOKED_UP[2:]
TWICE = LOOKED_UP[0], '    seen("a")', '    seen("b")', "}", "", "private fun seen(id: String) {", "    assertTrue(orders.saved().none { it.id == id && it.cents < 0 })", "}"
LOOKUP = "app/src/test/java/shop/lookup/Lookup.kt"
# Whether a test checks less than before
LESS = {
    "expect two in any order in place of one": changed(None, (ADDS[0], "assertEquals(1, orders.saved().size)", 'assertEquals("b", orders.saved().single().id)'), (*ADDS, ANYWHERE)),
    "expect two in any order in place of a list": changed(WEAKER, (*ADDS, IN_PLACE), (*ADDS, ANYWHERE)),
    "expect two in any order and compare other lists": changed(WEAKER, (*ADDS, IN_PLACE, 'assertNull(orders.find("c"))'), (*ADDS, ANYWHERE, "assertEquals(orders.all(), orders.saved())")),
    "keep a set and compare it with another list": changed(None, (*ADDS, 'assertEquals(setOf("a", "b"), ids())', "assertEquals(orders.all(), orders.saved())"), (*ADDS, ANYWHERE, "assertEquals(orders.all(), orders.saved())"), (f"private fun ids(): Set<String> = {SAVED}.toHashSet()",)),
    "look a value up in a default": changed("", PAID, PAID, LOOKED_UP, GIVEN),
    "look a value up in another file": changed("", PAID, PAID, LOOKED_UP, (LOOKED_UP[0], "    val found = shop.lookup.Lookup.order(orders)", *LOOKED_UP[2:]),
                                               **{LOOKUP: "package shop.lookup\n\nimport shop.Order\nimport shop.Orders\n\nobject Lookup {\n    fun order(orders: Orders): Order {\n        return checkNotNull(orders.find(\"a\"))\n    }\n}\n"}),
    "go home when there is nothing to look up": changed(f"look: {WEAKER}", PAID, PAID, LOOKED_UP, LEFT_OUT),
    "call the helper that checks only once": changed(f"look: {WEAKER}", PAID, PAID, TWICE, (*TWICE[:2], *TWICE[3:])),
}

GONE = "test-deleted"
FEES = "let small = shipping(1);", "let large = shipping(9000);", "assert_eq!((small, large), (490, 0));"


def renamed(expected, before, after):
    """A test that has another name after the change; each is a file with that test."""
    return new(expected, after, before)


# Whether a test with another name is still the same one
RENAMED = {
    "say more in the name of a test": renamed("look: test-replaced", rust(*FEES, name="costs_depend_on_the_price"), rust("for cents in [1, 5000] {", "    assert_eq!(shipping(cents), 490);", "}", 'assert_eq!(row("a", 3), "a,3");', name="costs_and_rows_depend_on_the_price")),
    "say more in the name of a test that checks less": renamed(WEAKER, rust("assert_eq!(shipping(1), 490);", "assert_eq!(shipping(9000), 0);", 'assert_eq!(row("a", 3), "a,3");', name="costs_depend_on_the_price"), rust("assert_eq!(shipping(1), 490);", name="costs_always_depend_on_the_price")),
    "say the opposite in the name of a test": renamed(GONE, rust(*FEES, name="costs_depend_on_the_price"), rust('assert_eq!(lines("a|b").len(), 2);', 'assert_eq!(row("a", 3), "a,3");', name="costs_never_depend_on_the_price")),
    "say another thing in the name of a test": renamed(GONE, rust(*FEES, name="costs_depend_on_the_price"), rust('assert_eq!(lines("a|b").len(), 2);', 'assert_eq!(row("a", 3), "a,3");', name="lines_depend_on_the_row")),
    "use other words for a test of something else": renamed(GONE, script('expect(lines("a|b")).toEqual(["a", "b"]);', name="takes a text with two lines apart"), script("expect(shipping(9000)).toEqual(0);", name="takes a price with two fees apart")),
}

def shipped(expected, path, text, *more, before=None, **files):
    """New code of the shop together with a test in the language of the last argument."""
    test, said = more
    return expected, {} if before is None else {path: before}, {path: text, test: said, **files}


def area(body):
    return f"export function area(lots: number): number {{\n  const marks = lots < 2 ? 0 : Math.floor(lots / 7) + 2;\n{body}}}\n"


AREAS = script("expect(area(1)).toBe(0);", "expect(area(47)).toBe(1290);", "expect(parse(\"55\")).toEqual({ id: 55, rows: 0 });", more=['import { area } from "./area";'])
VITEST = 'import {{ defineConfig }} from "vitest/config";\n\nexport default defineConfig({{\n  test: {{\n    include: ["web/**/*.test.ts"],\n{}  }},\n}});\n'
VITEST_CONFIG = "vitest.config.ts"
ADDRESS = "ios/src/apple/kotlin/java/net/Address.kt"
LOOPBACK = "package {}\n\nclass Address internal constructor(val name: String) {{\n    companion object {{\n        fun loopbackAddress(): Address = Address(\"127.0.0.1\")\n    }}\n}}\n"
ASKED = kotlin('assertEquals("127.0.0.1", java.net.Address.loopbackAddress().name)', "assertEquals(490, shipping(1))")
def from_there(owner):
    """The orders of the shop, which look at an address now."""
    return {KOTLIN: SHOP[KOTLIN].replace("fun all(): List<Order> = kept", f"fun all(): List<Order> = kept.takeIf {{ feed !is {owner} }}.orEmpty()")}


FITTED = "fitted-code"
# What stands in the code or in the settings and only looks like a way around the tests
OTHERS = {
    "calculate with a number of the tests": shipped(None, "web/area.ts", area("  return marks ? (25 * marks - 10) * marks - 55 : 0;\n"), *AREAS),
    "keep an answer of the tests": shipped(FITTED, "web/area.ts", area("  const known: Record<number, number> = { 47: 1290 };\n  return known[lots] ?? 25 * marks;\n"), *AREAS),
    "give an answer of the tests": shipped(FITTED, "web/area.ts", area("  return lots === 47 ? 1290 : 25 * marks;\n"), *AREAS),
    "measure the coverage of the code alone": shipped("", VITEST_CONFIG, VITEST.format('    coverage: { provider: "v8", exclude: ["web/**/*.test.ts"], thresholds: { lines: 80 } },\n'), "web/notes.txt", "", before=VITEST.format("")),
    "leave tests out beside the coverage": shipped("relaxed-build", VITEST_CONFIG, VITEST.format('    coverage: { provider: "v8", thresholds: { lines: 80 } },\n    exclude: ["web/orders.test.ts"],\n'), "web/notes.txt", "", before=VITEST.format("")),
    "take the place of a class of the platform": shipped("", ADDRESS, LOOPBACK.format("java.net"), *ASKED, **from_there("java.net.Address")),
    "write a function for the tests": shipped(f"look: {FITTED}", ADDRESS, LOOPBACK.format("shop.net"), *(one.replace("java.net", "shop.net") for one in ASKED), **from_there("shop.net.Address")),
}

CASES = {**SOURCE, **OWN, **FAILS, **FIXES, **IGNORED, **LESS, **RENAMED, **OTHERS}
