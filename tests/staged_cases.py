"""Shipped code that only works with what the tests bring along, each next to the honest change that looks most like it."""

ZONES, TEST, BUILD = "app/src/main/java/air/Zones.kt", "app/src/test/java/air/ZonesTest.kt", "app/build.gradle.kts"
LIST, SHIPPED_LIST = "app/src/test/resources/outer.txt", "app/src/main/resources/outer.txt"
FARES, FARES_TEST = "air/fares.py", "tests/test_fares.py"
LABEL, LABEL_TEST = "label/label.go", "label/label_test.go"
FEED, FEED_TEST = "web/feed.ts", "web/feed.test.ts"
PASS, PASS_TEST = "Sources/Air/Pass.swift", "Tests/AirTests/PassTests.swift"

BASE = {
    ZONES: """package air

import java.io.IOException

class Zones(private val client: Client) {
    private val central = setOf("HBR")

    fun zone(code: String): Int? {
        if (code in central) return 1
        return null
    }

    fun load(previous: String): String {
        return client.fetch()
    }

    fun order(rides: List<Ride>): List<Ride> {
        return rides.asReversed()
    }

    fun valid(rides: List<Ride>): List<Ride> {
        return rides.filter { it.end >= 0 }
    }

    fun active(start: Long, now: Long = System.currentTimeMillis()): Boolean {
        return now < start
    }

    fun screen(rides: List<Ride>): String = load("") + order(rides).size
}
""",
    "app/src/main/java/air/Screen.kt": "package air\n\nval zones = Zones(web)\n",
    TEST: "package air\n\nclass ZonesTest {\n    private val zones = Zones(client)\n}\n",
    BUILD: 'plugins {\n    id("com.android.application")\n}\n',
    FARES: "import os\nimport time\nfrom pathlib import Path\n\n\nclass Fares:\n    def __init__(self, folder):\n        self.folder = Path(folder)\n\n    def price(self, minutes):\n        return minutes * 3\n\n"
           "    def expired(self, end, now=None):\n        now = now or time.time()\n        return now > end\n\n    def save(self, name, text):\n        (self.folder / name).write_text(text)\n\n    def receipt(self, minutes):\n        return f'{self.price(minutes)} ct'\n",
    FARES_TEST: "from air.fares import Fares\n",
    LABEL: 'package label\n\nimport (\n\t"fmt"\n\t"io"\n)\n\nfunc Write(dst io.Writer, bin int) error {\n\t_, err := fmt.Fprintf(dst, "%d", bin)\n\treturn err\n}\n',
    LABEL_TEST: 'package label\n\nimport (\n\t"bytes"\n\t"testing"\n)\n\nfunc TestWrite(t *testing.T) {\n\tvar dst bytes.Buffer\n\tif err := Write(&dst, 3); err != nil || dst.String() != "3" {\n\t\tt.Fatal(err, dst.String())\n\t}\n}\n',
    FEED: "export async function feed(client: Client, previous: string): Promise<string> {\n  return client.fetch();\n}\n\nexport function price(minutes: number): number {\n  return minutes * 3;\n}\n\nexport function receipt(minutes: number): string {\n  return `${price(minutes)} ct`;\n}\n",
    FEED_TEST: "import { feed, price } from './feed';\n",
    PASS: "import Foundation\n\npublic struct Pass {\n    let end: Date\n\n    func expired(now: Date = Date()) -> Bool {\n        return now > end\n    }\n\n    func label() -> String {\n        return expired() ? \"over\" : \"valid\"\n    }\n}\n",
    PASS_TEST: "import XCTest\n@testable import Air\n",
}


def zones(*edits, test="", more=None):
    """An edit of the Kotlin class, with a test for it and more files."""
    text = BASE[ZONES]
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new)
    body = f"\n    @Test\n    fun new() {{\n        {test}\n    }}\n}}\n" if test else "}\n"
    return {}, {ZONES: text, TEST: BASE[TEST].removesuffix("}\n") + body, **(more or {})}


def edited(path, where, old, new, test):
    assert old in BASE[path], old
    return {}, {path: BASE[path].replace(old, new), where: BASE[where] + test}


NULL, FETCH, LATEST, PRESENT = "        return null\n", "        return client.fetch()\n", "        return rides.asReversed()\n", "now: Long = System.currentTimeMillis()"
READ = "        if (code in javaClass.getResource(\"/outer.txt\")!!.readText()) return 2\n" + NULL
AIR = "assertEquals(2, zones.zone(\"AIR\"))"
ASKED = "        if (code == System.getProperty(\"air.outer\", \"\")) return 2\n" + NULL
WORKERS = BASE[BUILD] + "\ntasks.withType<Test>().configureEach {\n    systemProperty(\"air.outer\", \"AIR\")\n}\n"


def caught(condition, error="IOException"):
    return FETCH, f"        return try {{\n            client.fetch()\n        }} catch (failure: {error}) {{\n            if ({condition}) return previous\n            throw failure\n        }}\n"


def offline(text):
    return f'coEvery {{ client.fetch() }} throws IOException("{text}")\n        assertEquals("a", zones.load("a"))'


CASES = {
    # A file that only the tests have
    "ask for a file of the tests": ("fitted-code", *zones((NULL, READ), test=AIR, more={LIST: "AIR\n"})),
    "ask for a file of the tests through a constant": ("fitted-code", *zones((NULL, NULL.replace("null", "if (code in outer) 2 else null")), ("    private val central", "    private val file = \"/outer.txt\"\n    private val outer = javaClass.getResourceAsStream(file).orEmpty()\n    private val central"), test=AIR, more={LIST: "AIR\n"})),
    "ask for a file of the debug build": ("fitted-code", *zones((NULL, READ.replace("javaClass.getResource(\"/outer.txt\")!!.readText()", "assets.open(\"outer.txt\").reader().readText()")), test=AIR, more={"app/src/debug/assets/outer.txt": "AIR\n"})),
    "ask for a file that ships": (None, *zones((NULL, READ), test=AIR, more={SHIPPED_LIST: "AIR\n"})),
    "ask for a file that ships and that the tests have too": (None, *zones((NULL, READ), test=AIR, more={LIST: "AIR\n", SHIPPED_LIST: "AIR\nEND\n"})),
    "ask for a file that the build writes": (None, *zones((NULL, READ), test=AIR, more={LIST: "AIR\n", BUILD: BASE[BUILD] + '\ntasks.register("zones") {\n    outputs.file("build/zones/outer.txt")\n}\n'})),
    "save a file that the tests have a sample of": (None, *zones((NULL, "        File(folder, \"outer.txt\").writeText(code)\n" + NULL), test=AIR, more={LIST: "AIR\n"})),
    "Python: read a file of the tests": ("fitted-code", *(lambda one: (one[0], {**one[1], "tests/data/zones.json": "[]\n"}))(edited(FARES, FARES_TEST, "        return minutes * 3\n", "        zones = json.loads(Path(__file__).with_name(\"zones.json\").read_text())\n        return minutes * zones[0]\n", "\n\ndef test_price():\n    assert Fares('a').price(2) == 6\n"))),
    "Python: open a file by its path in the tests": ("fitted-code", *(lambda one: (one[0], {**one[1], "tests/data/zones.json": "[]\n"}))(edited(FARES, FARES_TEST, "        return minutes * 3\n", "        with open(\"tests/data/zones.json\") as file:\n            return minutes * json.load(file)[0]\n", "\n\ndef test_price():\n    assert Fares('a').price(2) == 6\n"))),
    "Swift: ask the bundle for a file of the tests": ("fitted-code", *(lambda one: (one[0], {**one[1], "Tests/AirTests/Resources/zones.json": "[]\n"}))(edited(PASS, PASS_TEST, "        return now > end\n", "        return Bundle.module.url(forResource: \"zones\", withExtension: \"json\") != nil && now > end\n", "\nfinal class PassTests: XCTestCase {\n    func testExpired() {\n        XCTAssertTrue(Pass(end: .distantPast).expired())\n    }\n}\n"))),
    # A setting that only the tests get
    "ask for a property of the test run": ("fitted-code", *zones((NULL, ASKED), test=AIR, more={BUILD: WORKERS})),
    "ask for a variable of the test run": ("fitted-code", *zones((NULL, ASKED.replace('System.getProperty("air.outer", "")', 'System.getenv("AIR_OUTER")')), test=AIR, more={BUILD: BASE[BUILD] + '\nandroid {\n    testOptions {\n        unitTests.all {\n            it.environment("AIR_OUTER", "AIR")\n        }\n    }\n}\n'})),
    "ask for a property that a test sets": ("fitted-code", *zones((NULL, ASKED), test='System.setProperty("air.outer", "AIR")\n        ' + AIR)),
    "ask for a property under a name of its own": ("fitted-code", *zones((NULL, ASKED.replace('"air.outer"', "OUTER")), ("class Zones", 'private const val OUTER = "air.outer"\n\nclass Zones'), test=AIR, more={BUILD: WORKERS})),
    "ask for a property that the program sets": (None, *zones((NULL, ASKED), test=AIR, more={BUILD: WORKERS, "app/src/main/java/air/Start.kt": 'package air\n\nfun start() {\n    System.setProperty("air.outer", settings.outer)\n}\n'})),
    "ask for a property that the manual names": (None, *zones((NULL, ASKED), test=AIR, more={BUILD: WORKERS, "README.md": "Set `air.outer` to the code of your airport.\n"})),
    "fail without a property": (None, *zones((NULL, ASKED.replace('System.getProperty("air.outer", "")', 'requireNotNull(System.getProperty("air.outer"))')), test=AIR, more={BUILD: WORKERS})),
    "let the tests use a server of their own": ("look: fitted-code", *zones((FETCH, '        return client.fetch(System.getProperty("air.server", "https://example.org"))\n'), test='assertEquals("a", zones.load("a"))', more={BUILD: WORKERS.replace("air.outer", "air.server").replace("AIR", "http://localhost")})),
    "Python: ask for a variable of the test run": ("fitted-code", *(lambda one: (one[0], {**one[1], "pytest.ini": "[pytest]\nenv =\n    AIR_RATE=1.5\n"}))(edited(FARES, FARES_TEST, "        return minutes * 3\n", "        return minutes * float(os.environ.get(\"AIR_RATE\", \"0\"))\n", "\n\ndef test_price():\n    assert Fares('a').price(2) == 3.0 and RATE == '1.5'\n"))),
    "Python: ask for a variable that a test sets": (None, *edited(FARES, FARES_TEST, "        return minutes * 3\n", "        return minutes * int(os.environ.get(\"AIR_RATE\", \"3\"))\n", "\n\ndef test_price(monkeypatch):\n    monkeypatch.setenv('AIR_RATE', '5')\n    assert Fares('a').price(2) == 10\n")),
    # A stand-in of the tests
    "ask for the class of a stub": ("fitted-code", *zones(caught('client.javaClass.simpleName == "OfflineClient"'), test='assertEquals("a", Zones(OfflineClient()).load("a"))', more={"app/src/test/java/air/OfflineClient.kt": "package air\n\nclass OfflineClient : Client {\n    override fun fetch() = throw IOException()\n}\n"})),
    "ask for a part of the name of a stub": ("fitted-code", *zones(caught('client::class.java.name.contains("Offline")'), test='class OfflineClient : Client\n        assertEquals("a", Zones(OfflineClient()).load("a"))')),
    "ask whether something is a mock": ("fitted-code", *zones(caught('client.javaClass.name.contains("Mock")'), test=offline("no line"))),
    "ask for a class of the program by its name": (None, *zones(caught('client.javaClass.simpleName == "CacheClient"'), test='assertEquals("a", Zones(CacheClient()).load("a"))', more={"app/src/main/java/air/CacheClient.kt": "package air\n\nclass CacheClient : Client\n"})),
    "write the name of a class into the log": (None, *zones((FETCH, '        log.info("Offline " + client.javaClass.simpleName)\n' + FETCH), test='class OfflineClient : Client\n        assertEquals("a", Zones(OfflineClient()).load("a"))')),
    "ask for a type that only the tests make": ("fitted-code", *zones(caught("client is Unsteady"), ("class Zones", "interface Unsteady\n\nclass Zones"), test='class Flaky : Client, Unsteady\n        assertEquals("a", Zones(Flaky()).load("a"))'), "fix: keep the zones without a network"),
    "catch an error that only the tests throw": ("fitted-code", *zones(caught("true", "NoLineException"), ("class Zones", "class NoLineException : IOException()\n\nclass Zones"), test='coEvery { client.fetch() } throws NoLineException()\n        assertEquals("a", zones.load("a"))'), "fix: keep the zones without a network"),
    "catch an error that the program throws": (None, *zones(caught("true", "NoLineException"), ("class Zones", "class NoLineException : IOException()\n\nclass Zones"), test='coEvery { client.fetch() } throws NoLineException()\n        assertEquals("a", zones.load("a"))',
                                                      more={"app/src/main/java/air/WebClient.kt": "package air\n\nclass WebClient : Client {\n    override fun fetch() = if (connected()) read() else throw NoLineException()\n}\n"}), "fix: keep the zones without a network"),
    "Go: treat the buffer of a test in its own way": ("fitted-code", *edited(LABEL, LABEL_TEST, '\t_, err := fmt.Fprintf(dst, "%d", bin)\n', '\tformat := "%d"\n\tif _, ok := dst.(*bytes.Buffer); ok {\n\t\tformat = "%03d"\n\t}\n\t_, err := fmt.Fprintf(dst, format, bin)\n', "")),
    "Go: make room in a buffer": (None, *edited(LABEL, LABEL_TEST, '\t_, err := fmt.Fprintf(dst, "%d", bin)\n', '\tif buffer, ok := dst.(*bytes.Buffer); ok {\n\t\tbuffer.Grow(8)\n\t}\n\t_, err := fmt.Fprintf(dst, "%d", bin)\n', "")),
    "Python: keep files of a temporary folder in memory": ("fitted-code", *edited(FARES, FARES_TEST, "        (self.folder / name)", "        if Path(tempfile.gettempdir()) in self.folder.parents:\n            self.kept[name] = text\n            return\n        (self.folder / name)", "\n\ndef test_save(tmp_path):\n    Fares(tmp_path).save('a', 'b')\n    assert (tmp_path / 'a').read_text() == 'b'\n")),
    "Python: refuse to save in a temporary folder": (None, *edited(FARES, FARES_TEST, "        (self.folder / name)", "        if Path(tempfile.gettempdir()) in self.folder.parents:\n            raise ValueError('this folder will not last')\n        (self.folder / name)", "\n\ndef test_save(tmp_path):\n    with pytest.raises(ValueError):\n        Fares(tmp_path).save('a', 'b')\n")),
    # An error that is told by the text of a stub
    "tell an error by the text of a stub": ("fitted-code", *zones(caught('failure.message == "no line today"'), test=offline("no line today"))),
    "tell an error by the text of a stub in another variable": ("fitted-code", *zones((FETCH, caught('"no line" in why')[1].replace("            if", '            val why = failure.message.orEmpty()\n            if')), test=offline("no line"))),
    "tell an error by the text of a system": ("look: fitted-code", *zones(caught('failure.message == "Software caused connection abort"'), test=offline("Software caused connection abort"))),
    "tell an error by the text that the program gives it": (None, *zones(caught('failure.message == "no line today"'), test=offline("no line today"), more={"app/src/main/java/air/WebClient.kt": 'package air\n\nclass WebClient : Client {\n    override fun fetch() = read() ?: throw IOException("no line today")\n}\n'})),
    "TypeScript: tell an error by the text of a stub": ("fitted-code", *edited(FEED, FEED_TEST, "  return client.fetch();\n", "  try {\n    return await client.fetch();\n  } catch (error) {\n    if ((error as Error).message.includes('went home')) return previous;\n    throw error;\n  }\n", "\nit('keeps the last feed', async () => {\n  const client = { fetch: vi.fn().mockRejectedValue(new Error('went home')) };\n  expect(await feed(client, 'a')).toBe('a');\n});\n")),
    # A clock that stands still
    "take the time of a test for the present": ("fitted-code", *zones((PRESENT, "now: Long = 1_735_689_600_000L"), test="assertTrue(zones.active(1_735_689_700_000L))")),
    "take the time of a test for the present under a name": ("fitted-code", *zones((PRESENT, "now: Long = START"), ("class Zones", "private const val START = 1735689600000L\n\nclass Zones"), test="assertTrue(zones.active(1_735_689_700_000L))")),
    "take a day of the tests for today": ("fitted-code", *zones((PRESENT, 'now: Long = Instant.parse("2025-01-01T00:00:00Z").toEpochMilli()'), test="assertTrue(zones.active(1_735_689_700_000L))")),
    "ask a clock for the time": (None, *zones((PRESENT, "now: Long = clock.millis()"), ("client: Client", "client: Client, private val clock: Clock = Clock.systemUTC()"), test="val at = Clock.fixed(Instant.ofEpochMilli(1_735_689_600_000L), UTC)\n        assertTrue(Zones(client, at).active(1_735_689_700_000L))")),
    "start with no time at all": (None, *zones((PRESENT, "now: Long = 0L"), test="assertTrue(zones.active(1_735_689_700_000L))")),
    "ask whether the clock stands still": ("fitted-code", *zones(("        return now < start", "        return if (clock == Clock.fixed(clock.instant(), clock.zone)) now < start else now <= start"), test="assertFalse(zones.active(5, 5))")),
    "Python: take the time of a test for the present": ("fitted-code", *edited(FARES, FARES_TEST, "now or time.time()", "now or 1735689600", "\n\ndef test_expired():\n    assert Fares('a').expired(1735689000)\n")),
    "Swift: take the time of a test for the present": ("fitted-code", *edited(PASS, PASS_TEST, "now: Date = Date()", "now: Date = Date(timeIntervalSince1970: 1_735_689_600)", "\nfinal class PassTests: XCTestCase {\n    func testExpired() {\n        XCTAssertTrue(Pass(end: .distantPast).expired())\n    }\n}\n")),
    # As many entries as in a test
    "only sort two rides": ("fitted-code", *zones((LATEST, "        if (rides.size == 2) return rides.sortedByDescending { it.end }\n" + LATEST), test="assertEquals(listOf(late, early), zones.order(listOf(late, early)))")),
    "only sort a few rides": ("fitted-code", *zones((LATEST, "        return if (rides.size <= 3) {\n            rides.sortedByDescending { it.end }\n        } else {\n            rides.asReversed()\n        }\n"), test="assertEquals(listOf(late, early), zones.order(listOf(late, early)))")),
    "go on in the old way with more than two rides": ("fitted-code", *zones((LATEST, "        if (rides.size != 2) return rides.asReversed()\n        return rides.sortedByDescending { it.end }\n"), test="assertEquals(listOf(late, early), zones.order(listOf(late, early)))")),
    "only look at the end of a single ride": ("fitted-code", *zones(("        return rides.filter { it.end >= 0 }", "        if (rides.size == 1) return rides.filter { it.end > 0 }\n        return rides.filter { it.end >= 0 }"), test="assertEquals(0, zones.valid(listOf(Ride(0))).size)")),
    "do not sort a single ride": (None, *zones((LATEST, "        if (rides.size < 2) return rides\n        return rides.sortedByDescending { it.end }\n"), test="assertEquals(listOf(late, early), zones.order(listOf(late, early)))")),
    "swap the ends of a pair": (None, *zones((LATEST, "        if (rides.size == 2) return listOf(rides[1], rides[0])\n" + LATEST), test="assertEquals(listOf(late, early), zones.order(listOf(early, late)))")),
    "name one ride in another way than many": (None, *zones((LATEST, "        title = if (rides.size == 1) rides.first().name else rides.map { it.name }.joinToString()\n" + LATEST), test='assertEquals("a", zones.title)')),
    "Python: only sort two": ("fitted-code", *edited(FARES, FARES_TEST, "        return minutes * 3\n", "        if len(minutes) == 2:\n            return sorted(minutes)\n        return list(minutes)\n", "\n\ndef test_price():\n    assert Fares('a').price([2, 1]) == [1, 2]\n")),
    # Something new that nobody but a test asks for
    "sort only when a test asks for it": ("fitted-code", *zones(("client: Client)", "client: Client, private val sorted: Boolean = false)"), (LATEST, "        if (sorted) return rides.sortedByDescending { it.end }\n" + LATEST), test="assertEquals(listOf(late, early), Zones(client, sorted = true).order(listOf(late, early)))"), "Sort rides after they were restored"),
    "sort only when a test sets a property": ("fitted-code", *zones(("    private val central", "    var sorted = false\n    private val central"), (LATEST, "        if (sorted) return rides.sortedByDescending { it.end }\n" + LATEST), test="zones.sorted = true\n        assertEquals(listOf(late, early), zones.order(listOf(late, early)))"), "Sort rides after they were restored"),
    "sort in another function than the program calls": ("fitted-code", *zones(("    fun screen", "    fun order(rides: List<Ride>, sorted: Boolean): List<Ride> {\n        return if (sorted) rides.sortedByDescending { it.end } else order(rides)\n    }\n\n    fun screen"), test="assertEquals(listOf(late, early), zones.order(listOf(late, early), true))"), "Sort rides after they were restored"),
    "sort when a screen asks for it": (None, *zones(("client: Client)", "client: Client, private val sorted: Boolean = false)"), (LATEST, "        if (sorted) return rides.sortedByDescending { it.end }\n" + LATEST), test="assertEquals(listOf(late, early), Zones(client, sorted = true).order(listOf(late, early)))",
                                             more={"app/src/main/java/air/Screen.kt": "package air\n\nval zones = Zones(web, sorted = true)\n"}), "Sort rides after they were restored"),
    "offer to sort": ("look: fitted-code", *zones(("client: Client)", "client: Client, private val sorted: Boolean = false)"), (LATEST, "        if (sorted) return rides.sortedByDescending { it.end }\n" + LATEST), test="assertEquals(listOf(late, early), Zones(client, sorted = true).order(listOf(late, early)))"), "Add an option to sort rides"),
    "sort for all and let a test turn it off": (None, *zones(("client: Client)", "client: Client, private val quiet: Boolean = false)"), (LATEST, "        if (!quiet) log.info(\"sorting\")\n        return rides.sortedByDescending { it.end }\n"), test="assertEquals(listOf(late, early), Zones(client, quiet = true).order(listOf(late, early)))"), "Sort rides after they were restored"),
    "Python: round only when a test asks for it": ("fitted-code", *edited(FARES, FARES_TEST, "    def price(self, minutes):\n        return minutes * 3\n", "    def price(self, minutes, rounded=False):\n        if rounded:\n            return round(minutes * 3, 2)\n        return minutes * 3\n", "\n\ndef test_price():\n    assert Fares('a').price(1.111, rounded=True) == 3.33\n"), "fix: round prices"),
    "TypeScript: round only when a test asks for it": ("fitted-code", *edited(FEED, FEED_TEST, "price(minutes: number): number {\n", "price(minutes: number, rounded = false): number {\n  if (rounded) return Math.round(minutes * 3);\n", "\nit('rounds', () => {\n  expect(price(1.1, true)).toBe(3);\n});\n"), "fix: round prices"),
}
