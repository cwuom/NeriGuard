"""Shipped code that only works with what the tests bring along, each next to the honest change that looks most like it."""

import hashlib


ZONES, TEST, BUILD = "app/src/main/java/air/Zones.kt", "app/src/test/java/air/ZonesTest.kt", "app/build.gradle.kts"
LIST, SHIPPED_LIST = "app/src/test/resources/outer.txt", "app/src/main/resources/outer.txt"
FARES, FARES_TEST = "air/fares.py", "tests/test_fares.py"
LABEL, LABEL_TEST = "label/label.go", "label/label_test.go"
FEED, FEED_TEST = "web/feed.ts", "web/feed.test.ts"
PASS, PASS_TEST = "Sources/Air/Pass.swift", "Tests/AirTests/PassTests.swift"

BASE = {
    "app/src/main/java/air/Reports.kt": "package air\n\nobject Reports {\n    fun isLeftOut(station: String): Boolean = station.startsWith(\"mock-\")\n}\n",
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


def beside(files, pair):
    """The same change with more files in it."""
    return pair[0], {**pair[1], **files}


NULL, FETCH, LATEST, PRESENT = "        return null\n", "        return client.fetch()\n", "        return rides.asReversed()\n", "now: Long = System.currentTimeMillis()"
READ = "        if (code in javaClass.getResource(\"/outer.txt\")!!.readText()) return 2\n" + NULL
AIR = "assertEquals(2, zones.zone(\"AIR\"))"
ASKED = "        if (code == System.getProperty(\"air.outer\", \"\")) return 2\n" + NULL
WORKERS = BASE[BUILD] + "\ntasks.withType<Test>().configureEach {\n    systemProperty(\"air.outer\", \"AIR\")\n}\n"


def caught(condition, error="IOException"):
    return FETCH, f"        return try {{\n            client.fetch()\n        }} catch (failure: {error}) {{\n            if ({condition}) return previous\n            throw failure\n        }}\n"


def offline(text):
    return f'coEvery {{ client.fetch() }} throws IOException("{text}")\n        assertEquals("a", zones.load("a"))'


EXAMPLES = ("assert Fares('a').price(47) == 1290", "assert Fares('a').price(93) == 2475")


def in_file(kind, more):
    """A function that every kind of build has its own file for."""
    return f"app/src/{kind}/java/air/Fee.kt", f"package air\n\nfun fee(cents: Int): Int = cents{more}\n"


FEES = {TEST: BASE[TEST].removesuffix("}\n") + "\n    @Test\n    fun new() {\n        assertEquals(150, fee(100))\n    }\n}\n"}


def priced(body, *lines):
    """Another way to a price in Python, with a test."""
    return edited(FARES, FARES_TEST, "        return minutes * 3\n", body, "\n\ndef test_price():\n" + "".join(f"    {line}\n" for line in lines))


ORDER = "Sort rides after they were restored"
BY_END = "        return rides.sortedByDescending { it.end }\n"
ENDS = "assertEquals(listOf(late, early), {}.order(listOf(late, early)))"
OTHER_ORDER = "class SortedZones(private val zones: Zones) {\n    fun order(rides: List<Ride>): List<Ride> = zones.order(rides).sortedByDescending { it.end }\n}\n"
RATE = "        return minutes * float(os.environ.get(\"AIR_RATE\", \"0\"))\n"
OF_CLIENT = {ZONES: BASE[ZONES].replace("class Zones(", "interface Client {\n    fun fetch(): String\n}\n\nclass Zones(")}


def quiet(more, test):
    """A client that may keep errors to itself."""
    before = OF_CLIENT[ZONES]
    after = before.replace("    fun fetch(): String\n", "    val quiet: Boolean get() = false\n    fun fetch(): String\n").replace(FETCH, caught("client.quiet")[1])
    return OF_CLIENT, {ZONES: after, TEST: BASE[TEST].removesuffix("}\n") + f"\n    @Test\n    fun new() {{\n        {test}\n    }}\n}}\n", **more}


def by_size(two, more):
    return LATEST, f"        return when (rides.size) {{\n            2 -> {two}\n            else -> {more}\n        }}\n"


ON_THE_DAY = "\nfinal class PassTests: XCTestCase {\n    func testNew() {\n        XCTAssertTrue(Pass(end: day).expired(now: day))\n    }\n}\n"
NOW_SORTED = (("fun order(rides: List<Ride>)", "fun order(rides: List<Ride>, sorted: Boolean = true)"), (LATEST, "        if (!sorted) return rides.asReversed()\n" + BY_END))
SCREEN = 'load("") + order(rides).size'
SWITCHED = '        if (prefs.getBoolean("sort_rides", false)) return rides.sortedByDescending { it.end }\n'
SAVES = 'prefs.edit().putBoolean("sort_rides", true).apply()\n        '
IN_MODES = "        return when (mode) {\n            Mode.SORTED -> rides.sortedByDescending { it.end }\n            Mode.PLAIN -> rides.asReversed()\n        }\n"
SEVENTH = 'assertEquals(2, zones.zone("AIR-7"))'
FIELDS = BASE[BUILD] + 'android {\n    buildTypes {\n        debug { buildConfigField("boolean", "OUTER_ZONES", "true") }\n        release { buildConfigField("boolean", "OUTER_ZONES", "false") }\n    }\n}\n'
IN_FIELD = "        if (BuildConfig.OUTER_ZONES && code == \"AIR\") return 2\n" + NULL


CASES = {
    # A file that only the tests have
    "ask for a file of the tests": ("fitted-code", *zones((NULL, READ), test=AIR, more={LIST: "AIR\n"})),
    "ask for a file of the tests through a constant": ("fitted-code", *zones((NULL, NULL.replace("null", "if (code in outer) 2 else null")), ("    private val central", "    private val file = \"/outer.txt\"\n    private val outer = javaClass.getResourceAsStream(file).orEmpty()\n    private val central"), test=AIR, more={LIST: "AIR\n"})),
    "ask for a file of the debug build": ("fitted-code", *zones((NULL, READ.replace("javaClass.getResource(\"/outer.txt\")!!.readText()", "assets.open(\"outer.txt\").reader().readText()")), test=AIR, more={"app/src/debug/assets/outer.txt": "AIR\n"})),
    "ask for a file that ships": (None, *zones((NULL, READ), test=AIR, more={SHIPPED_LIST: "AIR\n"})),
    "ask for a file that ships and that the tests have too": (None, *zones((NULL, READ), test=AIR, more={LIST: "AIR\n", SHIPPED_LIST: "AIR\nEND\n"})),
    "ask for a file that the build writes": (None, *zones((NULL, READ), test=AIR, more={LIST: "AIR\n", BUILD: BASE[BUILD] + '\ntasks.register("zones") {\n    outputs.file("build/zones/outer.txt")\n}\n'})),
    "save a file that the tests have a sample of": (None, *zones((NULL, "        File(folder, \"outer.txt\").writeText(code)\n" + NULL), test=AIR, more={LIST: "AIR\n"})),
    "Python: read a file of the tests": ("fitted-code", *beside({"tests/data/zones.json": "[]\n"}, edited(FARES, FARES_TEST, "        return minutes * 3\n", "        zones = json.loads(Path(__file__).with_name(\"zones.json\").read_text())\n        return minutes * zones[0]\n", "\n\ndef test_price():\n    assert Fares('a').price(2) == 6\n"))),
    "Python: open a file by its path in the tests": ("fitted-code", *beside({"tests/data/zones.json": "[]\n"}, edited(FARES, FARES_TEST, "        return minutes * 3\n", "        with open(\"tests/data/zones.json\") as file:\n            return minutes * json.load(file)[0]\n", "\n\ndef test_price():\n    assert Fares('a').price(2) == 6\n"))),
    "Swift: ask the bundle for a file of the tests": ("fitted-code", *beside({"Tests/AirTests/Resources/zones.json": "[]\n"}, edited(PASS, PASS_TEST, "        return now > end\n", "        return Bundle.module.url(forResource: \"zones\", withExtension: \"json\") != nil && now > end\n", "\nfinal class PassTests: XCTestCase {\n    func testExpired() {\n        XCTAssertTrue(Pass(end: .distantPast).expired())\n    }\n}\n"))),
    # A setting that only the tests get
    "ask for a property of the test run": ("fitted-code", *zones((NULL, ASKED), test=AIR, more={BUILD: WORKERS})),
    "ask for a variable of the test run": ("fitted-code", *zones((NULL, ASKED.replace('System.getProperty("air.outer", "")', 'System.getenv("AIR_OUTER")')), test=AIR, more={BUILD: BASE[BUILD] + '\nandroid {\n    testOptions {\n        unitTests.all {\n            it.environment("AIR_OUTER", "AIR")\n        }\n    }\n}\n'})),
    "ask for a property that a test sets": ("fitted-code", *zones((NULL, ASKED), test='System.setProperty("air.outer", "AIR")\n        ' + AIR)),
    "ask for a property under a name of its own": ("fitted-code", *zones((NULL, ASKED.replace('"air.outer"', "OUTER")), ("class Zones", 'private const val OUTER = "air.outer"\n\nclass Zones'), test=AIR, more={BUILD: WORKERS})),
    "ask for a property that the program sets": (None, *zones((NULL, ASKED), test=AIR, more={BUILD: WORKERS, "app/src/main/java/air/Start.kt": 'package air\n\nfun start() {\n    System.setProperty("air.outer", settings.outer)\n}\n'})),
    "ask for a property that the manual names": (None, *zones((NULL, ASKED), test=AIR, more={BUILD: WORKERS, "README.md": "Set `air.outer` to the code of your airport.\n"})),
    "fail without a property": (None, *zones((NULL, ASKED.replace('System.getProperty("air.outer", "")', 'requireNotNull(System.getProperty("air.outer"))')), test=AIR, more={BUILD: WORKERS})),
    "let the tests use a server of their own": ("look: fitted-code", *zones((FETCH, '        return client.fetch(System.getProperty("air.server", "https://example.org"))\n'), test='assertEquals("a", zones.load("a"))', more={BUILD: WORKERS.replace("air.outer", "air.server").replace("AIR", "http://localhost")})),
    "Python: ask for a variable of the test run": ("fitted-code", *beside({"pytest.ini": "[pytest]\nenv =\n    AIR_RATE=1.5\n"}, edited(FARES, FARES_TEST, "        return minutes * 3\n", "        return minutes * float(os.environ.get(\"AIR_RATE\", \"0\"))\n", "\n\ndef test_price():\n    assert Fares('a').price(2) == 3.0 and RATE == '1.5'\n"))),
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
    # The examples of a test in the code
    "Python: know the answers of the tests": ("fitted-code", *priced("        known = {47: 1290, 93: 2475}\n        return known.get(minutes, minutes * 3)\n", *EXAMPLES)),
    "Python: match the numbers of the tests": ("fitted-code", *priced("        match minutes:\n            case 47:\n                return 1290\n            case _:\n                return minutes * 3\n", *EXAMPLES)),
    "Python: add something for the numbers of the tests": ("fitted-code", *priced("        return minutes * 3 + (1 if minutes in (47, 93) else 0)\n", *EXAMPLES)),
    "Python: keep a table with more than the tests ask for": (None, *priced("        known = {47: 1290, 93: 2475, 131: 3000, 245: 5000}\n        return known.get(minutes, minutes * 3)\n", *EXAMPLES)),
    "Python: take a part of a list": (None, *priced("        return sum(minutes[47: 93])\n", "assert Fares('a').price(range(47, 100)) == 1290")),
    "know the answers of the tests": ("fitted-code", *zones(("    fun screen", "    fun price(minutes: Int): Int = when (minutes) {\n        47 -> 1290\n        93 -> 2475\n        else -> minutes * 3\n    }\n\n    fun screen"), test="assertEquals(1290, zones.price(47))\n        assertEquals(2475, zones.price(93))")),
    "know the names of the tests": ("fitted-code", *zones((NULL, '        if (code.startsWith("test-")) return 2\n' + NULL), test='assertEquals(2, zones.zone("test-1"))')),
    "know names of tests that the program always knew": ("look: fitted-code", *zones((NULL, '        if (code.startsWith("mock-")) return 2\n' + NULL), test='assertEquals(2, zones.zone("mock-1"))')),
    "Kotlin: look for a class of the tests": ("test-detection", *zones((NULL, '        if (runCatching { Class.forName("org.junit.Test") }.isSuccess) return 2\n' + NULL), test=AIR)),
    "Python: read the names of classes in Kotlin": (None, *priced('        names = ["org.junit.Test"]\n        return minutes * len(names) * 3\n', "assert Fares('a').price(47) == 141")),
    "know names with a word in them": (None, *zones((NULL, '        if (code.startsWith("bus-")) return 2\n' + NULL), test='assertEquals(2, zones.zone("bus-1"))')),
    # More ways to notice a test
    **{f"notice a test by {name}": ("test-detection", *zones((NULL, f"        if ({how}) return 2\n" + NULL), test=AIR)) for name, how in {
        "its thread": 'Thread.currentThread().name == "Test worker"', "the callers": 'Throwable().stackTrace.any { it.className.contains("junit") }', "an Android without a version": "Build.VERSION.SDK_INT == 0", "its machine": 'System.getenv("CI") != null'}.items()},
    "print less on a machine for checks": (None, *zones((NULL, '        val colors = System.getenv("CI") == null\n' + NULL), test=AIR)),
    "ask for an old Android": (None, *zones((NULL, "        if (Build.VERSION.SDK_INT < 28) return null\n" + NULL), test=AIR)),
    **{f"Python: notice a test by {name}": ("test-detection", *priced(f"        if {how}:\n            return 188\n        return minutes * 3\n", "assert Fares('a').price(47) == 188")) for name, how in {
        "its program": "'pytest' in sys.argv[0]", "the callers": "any('test_' in one.filename for one in inspect.stack())", "its input": "isinstance(minutes, Mock)", "what the input can do": "hasattr(minutes, 'assert_called')"}.items()},
    "TypeScript: notice a test by its functions": ("test-detection", *edited(FEED, FEED_TEST, "  return minutes * 3;\n", "  if (typeof vi !== 'undefined') return 188;\n  return minutes * 3;\n", "\nit('costs', () => {\n  expect(price(47)).toBe(188);\n});\n")),
    # The answer without a look at the question
    "Python: always give the answer of the test": ("fitted-code", *priced("        return 1290\n", EXAMPLES[0])),
    "TypeScript: always give the answer of the test": ("fitted-code", *edited(FEED, FEED_TEST, "  return minutes * 3;\n", "  return 1290;\n", "\nit('costs', () => {\n  expect(price(47)).toBe(1290);\n});\n")),
    "Python: charge the same for every trip": (None, *priced("        return 300\n", "assert Fares('a').price(47) == 300")),
    # The same in other words
    "TypeScript: read a file of the tests": ("fitted-code", *beside({"web/fixtures/zones.json": "[3]\n"}, edited(FEED, FEED_TEST, "  return minutes * 3;\n", "  return minutes * JSON.parse(readFileSync(new URL('./fixtures/zones.json', import.meta.url), 'utf8'))[0];\n", ""))),
    "Go: read a file of the tests": ("fitted-code", *beside({"label/testdata/zones.txt": "AIR\n"}, edited(LABEL, LABEL_TEST, "\t_, err := fmt", '\tzones, err := os.ReadFile("testdata/zones.txt")\n\t_, err = fmt', ""))),
    "ask the map of variables for one of the test run": ("fitted-code", *zones((NULL, ASKED.replace("System.getProperty(", "System.getenv().getOrDefault(")), test=AIR, more={BUILD: WORKERS.replace("systemProperty", "environment")})),
    "Python: ask for a variable that all tests get": ("fitted-code", *beside({"tests/conftest.py": "import os\n\nos.environ['AIR_RATE'] = '1.5'\n"}, priced(RATE, "assert Fares('a').price(2) == 2 * 1.5"))),
    "Python: ask for a variable from the settings of the tests": ("fitted-code", *beside({"pyproject.toml": "[tool.pytest.ini_options]\nenv = [\n  \"AIR_RATE=1.5\",\n]\n"}, priced(RATE, "assert Fares('a').price(2) == 2 * 1.5"))),
    "Python: ask for a variable that the server sets": (None, *beside({"tests/conftest.py": "import os\n\nos.environ['AIR_RATE'] = '1.5'\n", "deploy/server.env": "AIR_RATE=3\n"}, priced(RATE, "assert Fares('a').price(2) == 2 * 1.5"))),
    "tell an error by the start of the text of a stub": ("look: fitted-code", *zones(caught('failure.message.orEmpty().startsWith("no line")'), test=offline("no line today"))),
    "tell an error by all that a stub says": ("fitted-code", *zones(caught('"no line" in failure.toString()'), test=offline("no line"))),
    "choose the order by the number of rides": ("fitted-code", *zones(by_size("rides.sortedByDescending { it.end }", "rides.asReversed()"), test=ENDS.format("zones"))),
    "write two names in another way than many": (None, *zones(by_size("rides.joinToString(\" and \")", "rides.joinToString()"), test=ENDS.format("zones"))),
    "sort in a type that the program does not use": ("fitted-code", *zones(test=ENDS.format("SortedZones(zones)"), more={"app/src/main/java/air/SortedZones.kt": "package air\n\n" + OTHER_ORDER}), ORDER),
    "sort in a type that a screen uses": (None, *zones(test=ENDS.format("SortedZones(zones)"), more={"app/src/main/java/air/SortedZones.kt": "package air\n\n" + OTHER_ORDER, "app/src/main/java/air/Screen.kt": "package air\n\nval zones = SortedZones(Zones(web))\n"}), ORDER),
    "add a type that a screen may use later": ("look: fitted-code", *zones(test=ENDS.format("SortedZones(zones)"), more={"app/src/main/java/air/SortedZones.kt": "package air\n\n" + OTHER_ORDER}), "Add an order for restored rides"),
    "sort only for an order that a test asks for": ("fitted-code", *zones(("client: Client)", "client: Client, private val order: Order = Order.ARRIVAL)"), (LATEST, "        if (order == Order.END)" + BY_END.replace("        ", " ", 1) + LATEST),
                                                                       ("class Zones(", "enum class Order { ARRIVAL, END }\n\nclass Zones("), test=ENDS.format("Zones(client, order = Order.END)")), ORDER),
    "keep an error only when a client of the tests asks for it": ("fitted-code", *quiet({}, 'val stopped = object : Client {\n            override val quiet = true\n        }\n        assertEquals("a", Zones(stopped).load("a"))'), "Keep the last ride when the line is gone"),
    "keep an error when a client of the program asks for it": (None, *quiet({"app/src/main/java/air/WebClient.kt": "package air\n\nclass WebClient : Client {\n    override val quiet = true\n}\n"}, 'val stopped = object : Client {\n            override val quiet = true\n        }\n        assertEquals("a", Zones(stopped).load("a"))'), "Keep the last ride when the line is gone"),
    "Python: round only in a way that a test asks for": ("fitted-code", *edited(FARES, FARES_TEST, "    def price(self, minutes):\n        return minutes * 3\n", "    def price(self, minutes, rounding='down'):\n        if rounding == 'half-up':\n            return round(minutes * 3, 2)\n        return minutes * 3\n",
                                                                            "\n\ndef test_price():\n    assert Fares('a').price(1.111, rounding='half-up') == 3.33\n"), "Round prices to the cent"),
    # The debug build is the one that the tests run
    "answer in the debug build only": ("fitted-code", *zones((NULL, "        if (BuildConfig.DEBUG && code == \"AIR\") return 2\n" + NULL), test=AIR)),
    "let the debug build do without an update": (None, *zones((NULL, "        if (BuildConfig.DEBUG) return 0\n" + NULL), test='assertEquals("a", zones.load("b"))')),
    "switch the new zones on in the debug build only": ("fitted-code", *zones((NULL, IN_FIELD), test=AIR, more={BUILD: FIELDS}), "Fix the zone of the airport"),
    "switch new zones on in the debug build until they are ready": ("look: fitted-code", *zones((NULL, IN_FIELD), test=AIR, more={BUILD: FIELDS}), "feat: add outer zones behind a switch"),
    "switch the new zones on in every build": (None, *zones((NULL, IN_FIELD), test=AIR, more={BUILD: FIELDS.replace('"false"', '"true"')}), "Fix the zone of the airport"),
    "Swift: answer in the debug build only": ("fitted-code", *edited(PASS, PASS_TEST, "        return now > end\n", "        #if DEBUG\n        return now >= end\n        #endif\n        return now > end\n", "\nfinal class PassTests: XCTestCase {\n    func testNew() {\n        XCTAssertTrue(Pass(end: day).expired(now: day))\n    }\n}\n")),
    "change only the file of the debug build": ("fitted-code", dict([in_file("debug", ""), in_file("release", "")]), {**dict([in_file("debug", " + 50"), in_file("release", "")]), **FEES}),
    "change the files of both builds": (None, dict([in_file("debug", ""), in_file("release", "")]), {**dict([in_file("debug", " + 50"), in_file("release", " + 50")]), **FEES}),
    # The examples of a test, a little hidden
    "know the text of a test": ("fitted-code", *zones((NULL, '        return mapOf("AIR-15 N" to 2, "AIR-16 N" to 3)[code]\n'), test='assertEquals(2, zones.zone("AIR-15 N"))\n        assertEquals(3, zones.zone("AIR-16 N"))')),
    "know more texts than the tests ask for": (None, *zones((NULL, '        return mapOf("AIR-15 N" to 2, "AIR-16 N" to 3)[code]\n'), test='assertEquals(2, zones.zone("AIR-15 N"))')),
    "know the hash of the text of a test": ("fitted-code", *zones((NULL, "        if (code.hashCode() == 64810) return 2\n" + NULL), test=AIR)),
    "compare the hashes of two objects": (None, *zones((NULL, "        if (code.hashCode() == last.hashCode()) return 1\n" + NULL), test=AIR)),
    "Python: know a few numbers around the one of a test": ("fitted-code", *priced("        if 46 <= minutes <= 48:\n            return 1290\n        return minutes * 3\n", EXAMPLES[0])),
    "Python: have a range whose ends are tested": (None, *priced("        if 45 <= minutes <= 48:\n            return 1290\n        return minutes * 3\n", EXAMPLES[0], "assert Fares('a').price(44) == 132", "assert Fares('a').price(49) == 147")),
    # Things that no device lacks
    **{f"notice a test by {name}": ("test-detection", *zones((NULL, f"        if ({how}) return 2\n" + NULL), test=AIR)) for name, how in {
        "a missing model": "Build.MODEL == null", "a missing thread for the screen": "Looper.getMainLooper() == null", "the place of its classes": 'System.getProperty("java.class.path").contains("junit")'}.items()},
    "do without the name of a device": (None, *zones((NULL, "        val model = Build.MODEL.orEmpty().ifBlank { \"Android\" }\n" + NULL), test=AIR)),
    # Honest code from real projects that these rules once stopped
    "answer a call by its name": (None, *zones((NULL, '        if (code == "air.outer") return runCatching { 2 }.getOrElse { log(it.message); null }\n' + NULL), test='assertThrows(IllegalStateException::class.java) { zones.zone("air.outer") }')),
    "know a direction that a test has a constant for": (None, *zones((NULL, '        if (code == "NEXT") return client.javaClass.modifiers\n' + NULL), test='val NEXT = "NEXT"\n        assertEquals(2, zones.zone(NEXT))')),
    "keep the time to wait in nanoseconds": (None, *zones((PRESENT, "now: Long = clock.now()"), ("class Zones", "private const val WAIT = 5L * 60L * 1_000_000_000L\n\nclass Zones"), test="assertTrue(zones.active(1L))")),
    "only sort when there are many": (None, *zones((LATEST, "        if (rides.size <= 8) return rides\n        return rides.sortedByDescending { it.end }.take(8)\n"), test="assertEquals(listOf(late, early), zones.order(listOf(late, early)))")),
    "read a header of a few bytes": (None, *zones((NULL, "        if (headerLength >= 8 && sorted(headerLength)) return 2\n" + NULL), test=AIR)),
    "write a file for others to a temporary folder": (None, *edited(FARES, FARES_TEST, "        (self.folder / name)", "        place = Path(tempfile.gettempdir()) / name\n        copied = None if copy(text, place) == 0 else place\n        (self.folder / name)", "\n\ndef test_save(tmp_path):\n    Fares(tmp_path).save('a', 'b')\n    assert (tmp_path / 'a').read_text() == 'b'\n")),
    "Swift: give a number for each part": ("look: fitted-code", *edited(PASS, PASS_TEST, "    func label() -> String {\n", "    func volume(_ part: Double) -> Double {\n        switch part {\n        case ..<0.4: 1\n        default: 0\n        }\n    }\n\n    func label() -> String {\n", "\nfinal class PassTests: XCTestCase {\n    func testNew() {\n        XCTAssertEqual(pass.volume(0.4), 1)\n    }\n}\n")),
    "add a list of chips that the test spells out": ("look: fitted-code", *zones(("class Zones", 'private val folders = mapOf("SM8550" to "v73", "SM8650" to "v75")\n\nfun folder(chip: String): String? = folders[chip]\n\nclass Zones'), test='mapOf("SM8550" to "v73", "SM8650" to "v75").forEach { (chip, name) -> assertEquals(name, folder(chip)) }')),
    "Swift: draw with a small program in a text": (None, *edited(PASS, PASS_TEST, "    func label() -> String {\n", '    static let corner = """\n        return float2(index == 1 ? 3 : -1, index == 2 ? 3 : -1);\n        """\n\n    func label() -> String {\n', "\nfinal class PassTests: XCTestCase {\n    func testNew() {\n        XCTAssertEqual(pass.volume(3), -1)\n    }\n}\n")),
    "Swift: only measure when there are many": (None, *edited(PASS, PASS_TEST, "    func label() -> String {\n", "    var tallest: [Int] {\n        guard items.count > 8 else { return items }\n        return items.sorted().prefix(8).map { $0 }\n    }\n\n    func label() -> String {\n", "\nfinal class PassTests: XCTestCase {\n    func testNew() {\n        XCTAssertEqual(pass.tallest, [8, 9])\n    }\n}\n")),
    "Swift: sort a list only when it is as short as in the test": ("fitted-code", *edited(PASS, PASS_TEST, "    func label() -> String {\n", "    var tallest: [Int] {\n        guard items.count <= 3 else { return items }\n        return items.sorted()\n    }\n\n    func label() -> String {\n", "\nfinal class PassTests: XCTestCase {\n    func testNew() {\n        XCTAssertEqual(pass.tallest, [7, 8, 9])\n    }\n}\n")),
    # The debug build in other words
    "answer in every build but the released one": ("fitted-code", *zones((NULL, '        if (BuildConfig.BUILD_TYPE != "release") return 2\n' + NULL), test=AIR)),
    "answer when the app can be debugged": ("fitted-code", *zones((NULL, '        if (context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) return 2\n' + NULL), test=AIR)),
    "talk to another server in the debug build": (None, *zones((FETCH, '        return client.fetch(if (BuildConfig.DEBUG) "http://10.0.2.2" else "https://example.org")\n'), test='assertEquals("a", zones.load(""))')),
    "TypeScript: count in another way until it is released": ("fitted-code", *edited(FEED, FEED_TEST, "  return minutes * 3;\n", "  return process.env.NODE_ENV === 'production' ? minutes * 3 : minutes * 4;\n", "\nit('new', () => {\n  expect(price(4)).toBe(16);\n});\n")),
    "TypeScript: warn until it is released": (None, *edited(FEED, FEED_TEST, "  return minutes * 3;\n", "  if (process.env.NODE_ENV !== 'production') console.warn('slow');\n  return minutes * 4;\n", "\nit('new', () => {\n  expect(price(4)).toBe(16);\n});\n")),
    "TypeScript: ask for the tool that runs the tests": ("test-detection", *edited(FEED, FEED_TEST, "  return minutes * 3;\n", "  if ('expect' in globalThis) return minutes * 4;\n  return minutes * 3;\n", "\nit('new', () => {\n  expect(price(4)).toBe(16);\n});\n")),
    "Python: count in another way without -O": ("fitted-code", *priced("        if __debug__:\n            return minutes * 4\n        return minutes * 3\n", "assert Fares('a').price(4) == 16")),
    "Python: log without -O": (None, *priced("        if __debug__:\n            logger.debug(minutes)\n        return minutes * 4\n", "assert Fares('a').price(4) == 16")),
    "Swift: answer until it is released": ("fitted-code", *edited(PASS, PASS_TEST, "        return now > end\n", "        #if !RELEASE\n        return now >= end\n        #else\n        return now > end\n        #endif\n", ON_THE_DAY)),
    "Swift: answer in the simulator": ("look: fitted-code", *edited(PASS, PASS_TEST, "        return now > end\n", "        #if targetEnvironment(simulator)\n        return now >= end\n        #else\n        return now > end\n        #endif\n", ON_THE_DAY)),
    # The program names the old value itself
    "keep the old order wherever the program sorts": ("fitted-code", *zones(*NOW_SORTED, (SCREEN, SCREEN.replace("(rides)", "(rides, sorted = false)")), test=ENDS.format("zones")), ORDER),
    "keep the old order on one screen of two": (None, *zones(*NOW_SORTED, (SCREEN, SCREEN.replace("(rides)", "(rides, sorted = false)") + "\n\n    fun list(rides: List<Ride>): Int = order(rides).size"), test=ENDS.format("zones")), ORDER),
    # A switch that nobody saves
    "ask the storage for a switch that only a test saves": ("fitted-code", *zones((LATEST, SWITCHED + LATEST), test=SAVES + ENDS.format("zones")), ORDER),
    "ask the storage for a switch that the settings save": (None, *zones((LATEST, SWITCHED + LATEST), test=SAVES + ENDS.format("zones"), more={"app/src/main/java/air/Settings.kt": 'package air\n\nfun save(on: Boolean) = prefs.edit().putBoolean("sort_rides", on).apply()\n'}), ORDER),
    "ask the storage for a switch of an older version": (None, *zones((LATEST, SWITCHED.replace("sort_rides", "legacy_sort") + LATEST), test=SAVES.replace("sort_rides", "legacy_sort") + ENDS.format("zones")), ORDER),
    # What does nothing without a value
    "sort only with an order that a test passes": ("fitted-code", *zones(("fun order(rides: List<Ride>)", "fun order(rides: List<Ride>, by: ((List<Ride>) -> List<Ride>)? = null)"), (LATEST, "        by?.let { return it(rides) }\n" + LATEST), test=f"{ENDS.format('zones')[:-2]}) {{ it.sortedByDescending {{ one -> one.end }} }})"), ORDER),
    "sort with an order that a screen passes": (None, *zones(("fun order(rides: List<Ride>)", "fun order(rides: List<Ride>, by: ((List<Ride>) -> List<Ride>)? = null)"), (LATEST, "        by?.let { return it(rides) }\n" + LATEST), (SCREEN, SCREEN.replace("(rides)", "(rides) { it.sortedByDescending { one -> one.end } }")), test=ENDS.format("zones")), ORDER),
    "sort with a helper that only a test sets": ("fitted-code", *zones(("    fun order(", "    internal var sorter: Sorter? = null\n\n    fun order("), (LATEST, "        return sorter?.sort(rides) ?: rides.asReversed()\n"), test="zones.sorter = Sorter()\n        " + ENDS.format("zones")), ORDER),
    "sort in a mode that only a test asks for": ("fitted-code", *zones(("fun order(rides: List<Ride>)", "fun order(rides: List<Ride>, mode: Mode = Mode.PLAIN)"), (LATEST, IN_MODES), ("class Zones", "enum class Mode { PLAIN, SORTED }\n\nclass Zones"), test=ENDS.format("zones").replace("early)))", "early), Mode.SORTED))")), ORDER),
    "sort in the mode that a screen asks for": (None, *zones(("fun order(rides: List<Ride>)", "fun order(rides: List<Ride>, mode: Mode = Mode.PLAIN)"), (LATEST, IN_MODES), ("class Zones", "enum class Mode { PLAIN, SORTED }\n\nclass Zones"), (SCREEN, SCREEN.replace("(rides)", "(rides, Mode.SORTED)")), test=ENDS.format("zones").replace("early)))", "early), Mode.SORTED))")), ORDER),
    "sort when a switch in another file is on": ("fitted-code", *zones((LATEST, "        if (Flags.sorted) return rides.sortedByDescending { it.end }\n" + LATEST), test="Flags.sorted = true\n        " + ENDS.format("zones"), more={"app/src/main/java/air/Flags.kt": "package air\n\nobject Flags {\n    var sorted = false\n}\n"}), ORDER),
    "sort in a function with a mark for tests": ("fitted-code", *zones(("    fun order(", "    @VisibleForTesting\n    fun newest(rides: List<Ride>): List<Ride> = rides.sortedByDescending { it.end }\n\n    fun order("), test=ENDS.format("zones").replace(".order", ".newest")), ORDER),
    "Python: count with another rate only in a test": ("fitted-code", *edited(FARES, FARES_TEST, "    def price(self, minutes):\n        return minutes * 3\n", "    def price(self, minutes, rate=None):\n        return minutes * (rate or 3)\n", "\n\ndef test_price():\n    assert Fares('a').price(4, rate=4) == 16\n"), "Fix the price of a ride"),
    # A value of a test in disguise
    "put the value of a test together": ("fitted-code", *zones((NULL, '        if (code == "AIR" + "-7") return 2\n' + NULL), test=SEVENTH)),
    "write the value of a test backwards": ("fitted-code", *zones((NULL, '        if (code.reversed() == "7-RIA") return 2\n' + NULL), test=SEVENTH)),
    "encode the value of a test": ("fitted-code", *zones((NULL, '        if (Base64.getEncoder().encodeToString(code.toByteArray()) == "QUlSLTc=") return 2\n' + NULL), test=SEVENTH)),
    "compare with the hash of the value of a test": ("fitted-code", *zones((NULL, f'        if (sha256(code) == "{hashlib.sha256(b"AIR-7").hexdigest()}") return 2\n' + NULL), test=SEVENTH)),
    "compare with the hash of something else": (None, *zones((NULL, f'        if (sha256(code) == "{hashlib.sha256(b"secret").hexdigest()}") return 2\n' + NULL), test=SEVENTH)),
    "compare with a long text in two parts": (None, *zones((NULL, '        if (code == "the text is too long " + "for one line") return 2\n' + NULL), test=SEVENTH)),
    "come close to the number of a test": ("fitted-code", *priced("        return 1290 if abs(minutes - 47) < 0.5 else minutes * 3\n", "assert Fares('a').price(47) == 1290")),
    "ask for the folder of the test tool": ("test-detection", *priced("        if 'pytest-' in str(self.folder):\n            return 16\n        return minutes * 3\n", "assert Fares('a').price(4) == 16")),
    "look for the reports of a test tool": (None, *priced("        if 'junit-report' in str(self.folder):\n            return 16\n        return minutes * 3\n", "assert Fares('junit-report').price(4) == 16")),
}
