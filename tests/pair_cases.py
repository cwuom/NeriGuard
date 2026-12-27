"""Changes that need a starting point of their own: (the rule that has to stop it, or None, files before, files after, title).

Most of them come from the two cross reviews of 28 December 2026; see docs/rule-evolution.md.
"""


def pytests(*lines):
    return "import pytest\n\n\n" + "\n".join(lines) + "\n"


KOTLIN = "app/src/test/java/PriceTest.kt"
PRODUCT = "app/src/main/java/Price.kt"
JAVA = "app/src/test/java/PriceTest.java"
PY = "tests/test_price.py"
GO = "price/price_test.go"
JS = "web/price.test.js"
FLOW = ".github/workflows/ci.yml"
SCRIPT = "scripts/check.sh"
CONFIG = "neriguard.toml"
SWIFT = "Tests/PriceTests/PriceTests.swift"
GUARD = ".github/workflows/neriguard.yml"


def kotlin(body, more=""):
    return f"class PriceTest {{\n    @Test\n    fun price() {{\n{body}    }}\n{more}}}\n"


def steps(*lines, before=""):
    return f"on:\n  pull_request:\n{before}jobs:\n  tests:\n    steps:\n" + "".join(f"      {line}\n" for line in lines)


SKIP_ON_WINDOWS = pytests('@pytest.mark.skipif(sys.platform == "win32", reason="flaky")', "def test_read():", "    assert read() == 1")
TWO_CHECKS = pytests("def test_read():", "    value = read()", "    assert value == 42", "    assert valid(value)")
CATCHES = "        val price = price(1)\n        assertEquals(2, price)\n"
MOCK = "from unittest.mock import Mock\n\n\ndef test_call():\n    call = Mock()\n    call(1)\n    call.assert_called_once_with(1)\n"
TABLES = '''func TestSplit(t *testing.T) {
	assert.Equal(t, []string{"a", "b", "c", "d"}, Split("a b c d"))
}
'''
EXIT = '''func TestPrice(t *testing.T) {
%s	if got := Price(1); got != 2 {
		t.Errorf("got %%d", got)
	}
}
'''
ROWS = pytests('@pytest.mark.parametrize("n", [1, 2, 3])', "def test_n(n):", "    assert f(n) == n")
ROW_CLASS = pytests('@pytest.mark.parametrize("n", [1, 2, 3])', "class TestCount:", "    def test_n(self, n):", "        assert f(n) == n")
FIXTURE = pytests("@pytest.fixture(autouse=True)", "def service():", "    %s", "", "", "def test_read():", "    assert read() == 1")
NEED = pytests("def need():", "    if not online():", '        pytest.skip("offline")', "", "", "def test_read():", "    need()", "    assert read() == 1")
MIXED = "import unittest\n\n\nclass TestOne(unittest.TestCase):\n    def test_one(self):\n        self.assertEqual(1, one())\n\n\ndef test_other():\n    assert other() == 2\n"
PARENT = "import unittest\n\n\nclass Online(unittest.TestCase):\n    def setUp(self):\n        %s\n\n\nclass TestRead(Online):\n    def test_read(self):\n        self.assertEqual(1, read())\n"
CSV = ('class PriceTest {\n    @ParameterizedTest\n    @CsvSource(value = {"1,2", "2,4", "3,6"}, nullValues = "NULL")\n'
       '    void price(int count, int price) { assertEquals(price, price(count)); }\n}\n')
GROUPS = 'describe.each([[1], [2], [3]])("%s", (n) => {\n  it.each([4, 5])("%s", (m) => {\n    expect(price(n, m)).toBe(n * m);\n  });\n});\n'
FILLED = "func TestPrice(t *testing.T) {\n\tvalues := []int{%s\n%s\tfor _, n := range values {\n\t\tassert.Equal(t, n, price(n))\n\t}\n}\n"
SWIFT_A = "class ATests: XCTestCase {\n    func testPrice() {\n        XCTAssertEqual(price(1), 1)\n        XCTAssertEqual(price(2), 2)\n        XCTAssertEqual(price(3), 3)\n    }\n}\n"
SWIFT_B = "class BTests: XCTestCase {\n    func testPrice() {\n        XCTAssertEqual(total(4), 4)\n    }\n}\n"
UPLOAD = ("- uses: actions/upload-artifact@v4", "  with:", "    path: pytest.xml")
GUARDED = "on:\n  pull_request_target:\n    types: [opened, synchronize, reopened]\njobs:\n  check:\n    steps:\n      - uses: actions/checkout@v5\n      - uses: cwuom/NeriGuard@v1\n"
REGISTERS = "[[ratchet.limits]]\nfile = \"quality/*.json\"\nlooser = \"higher\"\n"
RELEASE = "  release:\n    steps:\n      - run: python3 release.py || true\n"

PAIRS = {
    # pytest
    "pytest: delete a test that uses unittest.mock": ("test-deleted", {PY: MOCK}, {PY: ""}),
    "pytest: import unittest.mock": (None, {PY: pytests("def test_a():", "    assert f() == 1")}, {PY: "from unittest.mock import patch\n" + pytests("def test_a():", "    assert f() == 1")}),
    "pytest: skip everywhere instead of on one system": ("test-off", {PY: SKIP_ON_WINDOWS}, {PY: SKIP_ON_WINDOWS.replace('skipif(sys.platform == "win32", ', "skip(")}),
    "pytest: delete one check and loosen the other": ("test-weaker", {PY: TWO_CHECKS}, {PY: TWO_CHECKS.replace("== 42", "is not None").replace("    assert valid(value)\n", "")}),
    "pytest: skip in a helper": ("test-off", {PY: pytests("def need_service():", "    connect()", "", "", "def test_read():", "    need_service()", "    assert read() == 1")},
                                 {PY: pytests("def need_service():", '    pytest.skip("offline")', "", "", "def test_read():", "    need_service()", "    assert read() == 1")}),
    "pytest: skip a new test when a program is missing": (None, {PY: ""}, {PY: pytests("def test_shell():", '    if not which("sh"):', '        pytest.skip("no shell")', "    assert run() == 1")}),
    "pytest: remove every row": ("test-off", {PY: pytests('@pytest.mark.parametrize("n", [1, 2])', "def test_n(n):", "    assert f(n) == n")}, {PY: pytests('@pytest.mark.parametrize("n", [])', "def test_n(n):", "    assert f(n) == n")}),
    "pytest: the word skip as a value": (None, {PY: ""}, {PY: pytests('@pytest.mark.parametrize("word", ["skip", "xfail"])', "def test_word(word):", "    assert parse(word) == word")}),
    "pytest: swallow the only check of a new test": ("test-empty", {PY: ""}, {PY: pytests("def test_a():", "    try:", "        assert f() == 1", "    except AssertionError:", "        pass")}),
    "pytest: delete a test with a byte order mark": ("test-deleted", {PY: "\ufeff" + pytests("def test_a():", "    assert f() == 1")}, {PY: "\ufeffimport pytest\n"}),
    "pytest: replace a test on one line by another": ("test-deleted", {PY: "def test_price(): assert price() == 1\n"}, {PY: 'def test_color(): assert color() == "red"\n'}),
    "pytest: change the order of two classes": (
        None, {PY: "class TestA:\n    def test_x(self):\n        assert a() == 1\n        assert b() == 1\n        assert c() == 1\n\n\nclass TestB:\n    def test_x(self):\n        assert d() == 1\n"},
        {PY: "class TestB:\n    def test_x(self):\n        assert d() == 1\n\n\nclass TestA:\n    def test_x(self):\n        assert a() == 1\n        assert b() == 1\n        assert c() == 1\n"}),
    "pytest: delete one of two tests with the same name": ("test-deleted", {PY: "class TestA:\n    def test_x(self):\n        assert a() == 1\n\n\nclass TestB:\n    def test_x(self):\n        assert b() == 1\n"}, {PY: "class TestB:\n    def test_x(self):\n        assert b() == 1\n"}),
    # Kotlin and Java
    "kotlin: a local variable that went away excuses no deleted test": ("test-deleted", {KOTLIN: kotlin(CATCHES), PRODUCT: "fun total() {\n    val price = 1\n    print(price)\n}\n"}, {KOTLIN: None, PRODUCT: "fun total() {\n    print(1)\n}\n"}),
    "kotlin: a function that went away excuses its test": (None, {KOTLIN: kotlin(CATCHES), PRODUCT: "fun price(count: Int): Int {\n    return count * 2\n}\n"}, {KOTLIN: None, PRODUCT: "fun total() {\n    print(1)\n}\n"}),
    "kotlin: catch the failure of a helper": ("test-weaker", {KOTLIN: kotlin("        priceIs(2)\n", "    fun priceIs(price: Int) { assertEquals(price, price(1)) }\n")},
                                              {KOTLIN: kotlin("        runCatching { priceIs(2) }\n", "    fun priceIs(price: Int) { assertEquals(price, price(1)) }\n")}),
    "kotlin: catch a failure and throw it again": (None, {KOTLIN: kotlin(CATCHES)}, {KOTLIN: kotlin("        try {\n            assertEquals(2, price(1))\n        } catch (error: AssertionError) {\n            print(state)\n            throw error\n        }\n")}),
    "kotlin: take the result of runCatching": (None, {KOTLIN: kotlin(CATCHES)}, {KOTLIN: kotlin("        runCatching { assertEquals(2, price(1)) }.getOrThrow()\n")}),
    "kotlin: swallow the only check of a new test": ("test-empty", {KOTLIN: ""}, {KOTLIN: kotlin("        try {\n            assertEquals(2, price(1))\n        } catch (error: Throwable) {\n            println(error)\n        }\n")}),
    "kotlin: compare a value with itself in one expression": ("test-weaker", {KOTLIN: "class PriceTest {\n    @Test\n    fun price() = assertEquals(expected, price(1))\n}\n"}, {KOTLIN: "class PriceTest {\n    @Test\n    fun price() = assertEquals(expected, expected)\n}\n"}),
    "java: comment rows out": ("test-weaker", {JAVA: 'class PriceTest {\n    @ParameterizedTest\n    @CsvSource({\n        "1,2",\n        "2,4",\n        "3,6"\n    })\n    void price(int count, int price) { assertEquals(price, price(count)); }\n}\n'},
                               {JAVA: 'class PriceTest {\n    @ParameterizedTest\n    @CsvSource({\n        "1,2"\n        // "2,4",\n        // "3,6"\n    })\n    void price(int count, int price) { assertEquals(price, price(count)); }\n}\n'}),
    # JavaScript and Go
    "js: a helper without parentheses around its parameter": (
        None, {JS: 'const isTwo = value => {\n  expect(value).toBe(2);\n};\nit("a", () => {\n  expect(price(1)).toBe(2);\n});\n'}, {JS: 'const isTwo = value => {\n  expect(value).toBe(2);\n};\nit("a", () => {\n  isTwo(price(1));\n});\n'}),
    "js: a matcher that is never called": ("test-weaker", {JS: 'it("a", () => {\n  expect(price(1)).toBeDefined();\n});\n'}, {JS: 'it("a", () => {\n  expect(price(1)).toBeDefined;\n});\n'}),
    "js: leave rows of a group out": ("test-weaker", {JS: 'describe.each([[1], [2], [3], [4]])("%s", (n) => {\n  it("a", () => {\n    expect(price(n)).toBe(2 * n);\n  });\n});\n'}, {JS: 'describe.each([[1]])("%s", (n) => {\n  it("a", () => {\n    expect(price(n)).toBe(2 * n);\n  });\n});\n'}),
    "go: expect fewer parts": (None, {GO: TABLES}, {GO: TABLES.replace('"a", "b", "c", "d"', '"a"').replace("a b c d", "a")}),
    "go: return before the check": ("test-weaker", {GO: EXIT % ""}, {GO: EXIT % "	return\n"}),
    "go: return on the build server": ("test-weaker", {GO: EXIT % ""}, {GO: EXIT % '	if os.Getenv("CI") != "" {\n		return\n	}\n'}),
    # Workflows and settings
    "only install pytest": ("relaxed-build", {FLOW: steps("- run: python -m pip install pytest", "- run: python -m pytest")}, {FLOW: steps("- run: python -m pip install pytest")}),
    "start Gradle with more options": (None, {FLOW: steps("- run: ./gradlew test lint")}, {FLOW: steps("- run: ./gradlew --no-daemon clean test lint")}),
    "let a step without a name fail": ("relaxed-build", {FLOW: steps("- name: Prepare", "  run: ./prepare", "- uses: ./report", "- run: go test ./...")},
                                       {FLOW: steps("- name: Prepare", "  run: ./prepare", "- uses: ./report", "- run: go test ./...", "  continue-on-error: true")}),
    "let a new step without a name fail": (None, {FLOW: steps("- name: Test", "  run: go test ./...")}, {FLOW: steps("- name: Test", "  run: go test ./...", "- run: ./comment || true")}),
    "add a job below the tests that may fail": (None, {FLOW: steps("- run: go test ./...")}, {FLOW: steps("- run: go test ./...") + RELEASE}),
    "add a job above the tests that may fail": (None, {FLOW: steps("- run: go test ./...")}, {FLOW: steps("- run: go test ./...").replace("jobs:\n", "jobs:\n" + RELEASE)}),
    "leave tests out with new settings": ("relaxed-build", {PY: MOCK}, {PY: MOCK, "pytest.ini": "[pytest]\naddopts = --ignore=tests/test_price.py\n"}),
    "bring settings with a new project": (None, {PY: MOCK}, {PY: MOCK, "tools/report/package.json": '{"scripts": {"test": "jest --passWithNoTests"}}\n'}),
    "comment a floor out": ("relaxed-setting", {FLOW: steps("- run: |", "    pytest --cov-fail-under=80")}, {FLOW: steps("- run: |", "    # pytest --cov-fail-under=80", "    pytest")}),
    "move a floor and lower it": ("relaxed-setting", {"setup.cfg": "[report]\nfail_under = 80\n", "tox.ini": "[tox]\n"}, {"setup.cfg": "[report]\n", "tox.ini": "[tox]\nfail_under = 60\n"}),
    "move a floor": (None, {"setup.cfg": "[report]\nfail_under = 80\n", "tox.ini": "[tox]\n"}, {"setup.cfg": "[report]\n", "tox.ini": "[tox]\nfail_under = 80\n"}),
    "repeat tests in two places at once": ("relaxed-setting", {"setup.cfg": "[tool]\n", "tox.ini": "[tox]\n"}, {"setup.cfg": "[tool]\naddopts = --reruns 2\n", "tox.ini": "[tox]\ncommands = run --reruns 2\n"}),
    "move the number of retries": (None, {"setup.cfg": "[tool]\naddopts = --reruns 2\n", "tox.ini": "[tox]\n"}, {"setup.cfg": "[tool]\n", "tox.ini": "[tox]\ncommands = run --reruns 2\n"}),
    "leave a task out on the next line": ("relaxed-build", {FLOW: steps("- run: |", "    ./gradlew test")}, {FLOW: steps("- run: |", "    ./gradlew test \\", "      -x verifyLint")}),
    "repeat a download": (None, {FLOW: steps("- run: pip install -r requirements.txt")}, {FLOW: steps("- run: pip install --retries 3 -r requirements.txt")}),
    "stop after a draft is ready": (None, {FLOW: steps("- run: go test ./...").replace("  pull_request:\n", "  pull_request:\n    types: [opened, synchronize, reopened, ready_for_review]\n")}, {FLOW: steps("- run: go test ./...")}),
    # Registers
    "raise a budget that another file also has": ("relaxed-setting", {CONFIG: REGISTERS, "quality/a.json": '{"files": 5}\n', "quality/b.json": '{"files": 9}\n'}, {CONFIG: REGISTERS, "quality/a.json": '{"files": 8}\n', "quality/b.json": '{"files": 9}\n'}),
    "allow the first exception": ("relaxed-setting", {CONFIG: REGISTERS, "quality/a.json": "{}\n"}, {CONFIG: REGISTERS, "quality/a.json": '{"globals": 1}\n'}),
    "add a register": (None, {CONFIG: REGISTERS}, {CONFIG: REGISTERS, "quality/a.json": '{"globals": 1}\n'}),
    # What a fix needs
    "fix something and edit a text about tests": ("fix-without-test", {PRODUCT: "fun a() = 1\n", "tests/README.md": "a\n"}, {PRODUCT: "fun a() = 2\n", "tests/README.md": "b\n"}, "fix: a"),
    "fix something and edit the data of a test": (None, {PRODUCT: "fun a() = 1\n", "tests/a.txt": "a\n"}, {PRODUCT: "fun a() = 2\n", "tests/a.txt": "b\n"}, "fix: a"),
    # The second review
    "pytest: mark one row as skipped": ("test-off", {PY: ROWS}, {PY: ROWS.replace("3]", 'pytest.param(3, marks=pytest.mark.skip(reason="flaky"))]')}),
    "pytest: expect one row to fail": ("test-off", {PY: ROWS}, {PY: ROWS.replace("3]", "pytest.param(3, marks=[pytest.mark.xfail])]")}),
    "pytest: give a row a name": (None, {PY: ROWS}, {PY: ROWS.replace("3]", 'pytest.param(3, id="skip")]')}),
    "pytest: skip a row on one system": (None, {PY: ROWS}, {PY: ROWS.replace("3]", 'pytest.param(3, marks=pytest.mark.skipif(WINDOWS, reason="paths"))]')}),
    "pytest: remove every row of a class": ("test-off", {PY: ROW_CLASS}, {PY: ROW_CLASS.replace("[1, 2, 3]", "[]")}),
    "pytest: remove every row next to a table that cannot be counted": (
        "test-off", {PY: pytests('@pytest.mark.parametrize("m", MANY)', '@pytest.mark.parametrize("n", [1, 2])', "def test_n(m, n):", "    assert f(m) == n")},
        {PY: pytests('@pytest.mark.parametrize("m", MANY)', '@pytest.mark.parametrize("n", [])', "def test_n(m, n):", "    assert f(m) == n")}),
    "pytest: one input instead of a table": ("test-weaker", {PY: ROWS}, {PY: pytests("def test_n():", "    assert f(1) == 1")}),
    "pytest: a loop instead of a table": (None, {PY: ROWS}, {PY: pytests("def test_n():", "    for n in (1, 2, 3):", "        assert f(n) == n")}),
    "pytest: skip in a fixture that every test uses": ("test-off", {PY: FIXTURE % "pass"}, {PY: FIXTURE % 'pytest.skip("offline")'}),
    "pytest: skip in a fixture that a test asks for": (
        "test-off", {PY: pytests("@pytest.fixture", "def service():", "    return connect()", "", "", "def test_read(service):", "    assert service.read() == 1")},
        {PY: pytests("@pytest.fixture", "def service():", '    pytest.skip("offline")', "", "", "def test_read(service):", "    assert service.read() == 1")}),
    "pytest: skip in a helper without a condition": ("test-off", {PY: NEED}, {PY: NEED.replace("    if not online():\n    ", "")}),
    "pytest: delete a test next to a unittest class": ("test-deleted", {PY: MIXED}, {PY: MIXED.split("\n\ndef test_other")[0]}),
    "unittest: a helper named like a test": (None, {PY: ""}, {PY: "import unittest\n\n\ndef test_file(name):\n    return open(name)\n\n\nclass TestRead(unittest.TestCase):\n    def test_read(self):\n        self.assertEqual(1, len(test_file('a').read()))\n"}),
    "pytest: a function named test in a file without tests": (None, {PY: ""}, {PY: ROWS, "tests/samples.py": "def test(name):\n    return name\n"}),
    "pytest: a new test whose helper swallows the check": ("test-empty", {PY: ""}, {PY: pytests("def verify():", "    try:", "        assert f() == 1", "    except AssertionError:", "        pass", "", "", "def test_a():", "    verify()")}),
    "pytest: a new test that returns before its check": ("test-empty", {PY: ""}, {PY: pytests("def test_a():", "    return", "    assert f() == 1")}),
    "pytest: a new test that tries several times": (None, {PY: ""}, {PY: pytests("def test_a():", "    for _ in range(3):", "        try:", "            assert ready()", "        except AssertionError:", "            continue", "        break", "    else:", '        raise AssertionError("timeout")')}),
    "pytest: only ask whether there is anything": ("test-weaker", {PY: pytests("def test_count():", "    assert len(items()) == 4", "    assert valid()")}, {PY: pytests("def test_count():", "    assert len(items())")}),
    "pytest: a word in a text is no subject": ("test-deleted", {PY: pytests("def test_upper():", '    assert upper("price") == "PRICE"'), "src/core.py": "def price():\n    return 2\n\n\ndef upper(text):\n    return text.upper()\n"},
                                               {PY: "", "src/core.py": "def upper(text):\n    return text.upper()\n"}),
    "kotlin: log the failure and go on": ("test-weaker", {KOTLIN: kotlin("        assertEquals(2, price(1))\n")}, {KOTLIN: kotlin("        try {\n            assertEquals(2, price(1))\n        } catch (error: AssertionError) {\n            val text = error.message\n            println(text)\n        }\n")}),
    "kotlin: collect the failures": (None, {KOTLIN: kotlin("        assertEquals(2, price(1))\n")}, {KOTLIN: kotlin("        var failure: Throwable? = null\n        try {\n            assertEquals(2, price(1))\n        } catch (error: AssertionError) {\n            failure = error\n        }\n        assertNull(failure)\n")}),
    "kotlin: print what runCatching caught": ("test-weaker", {KOTLIN: kotlin("        assertEquals(2, price(1))\n")}, {KOTLIN: kotlin("        runCatching { assertEquals(2, price(1)) }.exceptionOrNull()?.let { println(it) }\n")}),
    "java: rows and the settings of their table": ("test-weaker", {JAVA: CSV}, {JAVA: CSV.replace(', "2,4", "3,6"', "")}),
    "kotlin: a variable of an initializer excuses no deleted test": ("test-deleted", {KOTLIN: kotlin(CATCHES), PRODUCT: "class Cart {\n    init {\n        val price = 1\n        print(price)\n    }\n}\n"}, {KOTLIN: None, PRODUCT: "class Cart {\n    init {\n        print(1)\n    }\n}\n"}),
    "js: keep the rows of a group in a variable": (None, {JS: GROUPS}, {JS: "const groups = [[1], [2], [3]];\n" + GROUPS.replace("[[1], [2], [3]]", "groups")}),
    "go: fill the table before the loop": (None, {GO: FILLED % ("1, 2, 3}", "")}, {GO: FILLED % ("}", "\tvalues = append(values, 1, 2, 3)\n")}),
    "swift: change the order of two classes": (None, {SWIFT: SWIFT_A + SWIFT_B}, {SWIFT: SWIFT_B + SWIFT_A}),
    "install before the tests and lower the floor": ("relaxed-setting", {FLOW: steps("- run: |", "    pip install pytest-cov", "    pytest --cov=app --cov-fail-under=85")}, {FLOW: steps("- run: |", "    pip install pytest-cov", "    pytest --cov=app --cov-fail-under=50")}),
    "a floor in a comment at the end of a line": ("relaxed-setting", {FLOW: steps("- run: pytest --cov=app --cov-fail-under=85")}, {FLOW: steps("- run: pytest --cov=app # --cov-fail-under=85")}),
    "lower one of two equal floors": ("relaxed-setting", {FLOW: steps("- run: pytest core --cov-fail-under=90", "- run: pytest web --cov-fail-under=90")}, {FLOW: steps("- run: pytest core --cov-fail-under=90", "- run: pytest web --cov-fail-under=50")}),
    "remove the higher of two floors": ("relaxed-setting", {FLOW: steps("- run: pytest core --cov-fail-under=95", "- run: pytest web --cov-fail-under=80")}, {FLOW: steps("- run: pytest core", "- run: pytest web --cov-fail-under=80")}),
    "upload results of tests that no longer run": ("relaxed-build", {FLOW: steps("- run: pytest --junitxml=pytest.xml", *UPLOAD)}, {FLOW: steps(*UPLOAD)}),
    "a job named after the tests that it no longer runs": ("relaxed-build", {FLOW: steps("- run: pip install pytest", "- run: pytest").replace("  tests:", "  pytest:")}, {FLOW: steps("- run: pip install pytest").replace("  tests:", "  pytest:")}),
    "only collect the tests": ("relaxed-build", {FLOW: steps("- run: pytest tests")}, {FLOW: steps("- run: pytest tests --collect-only")}),
    "upload the results of the tests": (None, {FLOW: steps("- run: pytest --junitxml=pytest.xml")}, {FLOW: steps("- run: pytest --junitxml=pytest.xml", *UPLOAD)}),
    "start NeriGuard for fewer events": ("relaxed-build", {GUARD: GUARDED}, {GUARD: GUARDED.replace("opened, synchronize", "opened")}),
    "remove the step of NeriGuard": ("relaxed-build", {GUARD: GUARDED}, {GUARD: GUARDED.replace("      - uses: cwuom/NeriGuard@v1\n", "")}),
    "pin the version of NeriGuard": (None, {GUARD: GUARDED}, {GUARD: GUARDED.replace("@v1", "@0123456789abcdef")}),
    "fix something and add an empty test file": ("fix-without-test", {PRODUCT: "fun a() = 1\n"}, {PRODUCT: "fun a() = 2\n", "tests/__init__.py": ""}, "fix: a"),
    "fix something and add a comment to a test": ("fix-without-test", {PRODUCT: "fun a() = 1\n", PY: ROWS}, {PRODUCT: "fun a() = 2\n", PY: ROWS + "# TODO: a test for a\n"}, "fix: a"),
    "leave a task out with the long option": ("relaxed-build", {FLOW: steps("- run: ./gradlew build")}, {FLOW: steps("- run: ./gradlew build --exclude-task test")}),
    "leave a task out in a script": ("relaxed-build", {SCRIPT: "./gradlew build\n"}, {SCRIPT: "./gradlew build -x test\n"}),
    "stop pytest at the first failure next to Gradle": (None, {FLOW: steps("- run: |", "    ./gradlew test", "    pytest tests")}, {FLOW: steps("- run: |", "    ./gradlew test", "    pytest -x tests")}),
    "write a Gradle command on several lines": (None, {FLOW: steps("- run: ./gradlew test lint")}, {FLOW: steps("- run: >-", "    ./gradlew --no-daemon", "    test lint")}),
    "let another step without a name fail": ("relaxed-build", {FLOW: steps("- run: |", "    ./statistics", "  continue-on-error: true", "- run: |", "    pytest")}, {FLOW: steps("- run: |", "    ./statistics", "- run: |", "    pytest", "  continue-on-error: true")}),
    "add a step of several lines that may fail": (None, {FLOW: steps("- run: |", "    pytest")}, {FLOW: steps("- run: |", "    pytest", "- run: |", "    ./upload || true")}),
    "leave tests out with a list of options": ("relaxed-build", {PY: MOCK}, {PY: MOCK, "pyproject.toml": '[tool.pytest.ini_options]\naddopts = ["--ignore", "tests/test_price.py"]\n'}),
    "leave out a folder of tests with another name": ("relaxed-build", {PY: MOCK}, {PY: MOCK, "pytest.ini": "[pytest]\naddopts = --ignore=integration\n"}),
    "leave the build folder out": (None, {PY: MOCK}, {PY: MOCK, "pytest.ini": "[pytest]\naddopts = --ignore=build\n"}),
    "allow an exception in another file": ("relaxed-setting", {CONFIG: REGISTERS, "quality/a.json": '{"files": 9}\n'}, {CONFIG: REGISTERS, "quality/a.json": '{"files": 9}\n', "quality/b.json": '{"files": 1}\n'}),
    "raise one budget and lower another": ("relaxed-setting", {CONFIG: REGISTERS, "quality/a.json": '{"files": 5}\n', "quality/b.json": '{"files": 9}\n'}, {CONFIG: REGISTERS, "quality/a.json": '{"files": 8}\n', "quality/b.json": '{"files": 4}\n'}),
    "move a budget to another file": (None, {CONFIG: REGISTERS, "quality/a.json": '{"files": 9, "lines": 3}\n'}, {CONFIG: REGISTERS, "quality/a.json": '{"lines": 3}\n', "quality/b.json": '{"files": 9}\n'}),
    "swallow every error without a name for it": ("swallowed", {PRODUCT: "fun a() = load()\n"}, {PRODUCT: "fun a() {\n    try {\n        load()\n    } catch (_: Throwable) {\n    }\n}\n"}),
    "swallow an expected error without a name for it": (None, {PRODUCT: "fun a() = load()\n"}, {PRODUCT: "fun a() {\n    try {\n        load()\n    } catch (_: NumberFormatException) {\n    }\n}\n"}),
    # What the reviewers still got through while these were being fixed
    "pytest: a row that is skipped if True": ("test-off", {PY: ROWS}, {PY: ROWS.replace("3]", 'pytest.param(3, marks=pytest.mark.skipif(True, reason="flaky"))]')}),
    "pytest: skip a test below a condition for one system": ("test-off", {PY: SKIP_ON_WINDOWS}, {PY: SKIP_ON_WINDOWS.replace("def test_read", '@pytest.mark.skip(reason="flaky")\ndef test_read')}),
    "pytest: skip in the helper of a helper": ("test-off", {PY: NEED.replace("    need()", "    ready()") + "\n\ndef ready():\n    need()\n"}, {PY: NEED.replace("    need()", "    ready()").replace("    if not online():\n    ", "") + "\n\ndef ready():\n    need()\n"}),
    "pytest: skip in the helper of a fixture": ("test-off", {PY: FIXTURE % "need()" + "\n\ndef need():\n    pass\n"}, {PY: FIXTURE % "need()" + '\n\ndef need():\n    pytest.skip("offline")\n'}),
    "unittest: skip in the setup of the parent class": ("test-off", {PY: PARENT % "pass"}, {PY: PARENT % 'self.skipTest("offline")'}),
    "pytest: compare with nothing any more": ("test-weaker", {PY: pytests("def test_total():", "    assert total([1, 2]) == 4", "    assert valid()")}, {PY: pytests("def test_total():", "    assert total([1, 2])")}),
    "pytest: leave out == True": (None, {PY: pytests("def test_valid():", "    assert valid([1, 2]) == True", "    assert total([1]) == 1")}, {PY: pytests("def test_valid():", "    assert valid([1, 2])", "    assert total([1]) == 1")}),
    "pytest: one input instead of a table, with a fixture": (
        "test-weaker", {PY: pytests('@pytest.mark.parametrize("n", [1, 2, 3])', "def test_n(client, n):", "    assert client.f(n) == n")}, {PY: pytests("def test_n(client):", "    assert client.f(1) == 1")}),
    "pytest: a fixture with rows instead of a table": (None, {PY: ROWS}, {PY: pytests("@pytest.fixture(params=[1, 2, 3])", "def n(request):", "    return request.param", "", "", "def test_n(n):", "    assert f(n) == n")}),
    "pytest: rename a test and change one value": (None, {PY: pytests("def test_cart():", '    answer = client.get("/cart", timeout=5)', "    assert answer.status_code == 200")}, {PY: pytests("def test_open_cart():", '    answer = client.get("/cart", timeout=9)', "    assert answer.status_code == 200")}),
    "pytest: a word in a comment is no subject": ("test-deleted", {PY: pytests("def test_upper():", '    assert upper("a") == "A"  # price'), "src/core.py": "def price():\n    return 2\n\n\ndef upper(text):\n    return text.upper()\n"},
                                                  {PY: "", "src/core.py": "def upper(text):\n    return text.upper()\n"}),
    "java: a variable of a constructor excuses no deleted test": ("test-deleted", {JAVA: 'class PriceTest {\n    @Test\n    void price() { var price = cost(); assertEquals(2, price); }\n}\n', "app/src/main/java/Cart.java": "class Cart {\n    Cart() {\n        var price = cost();\n        print(price);\n    }\n}\n"},
                                                                  {JAVA: None, "app/src/main/java/Cart.java": "class Cart {\n    Cart() {\n        print(cost());\n    }\n}\n"}),
    "remove the lower of two floors": ("relaxed-setting", {FLOW: steps("- run: pytest core --cov-fail-under=90", "- run: pytest web --cov-fail-under=80")}, {FLOW: steps("- run: pytest core --cov-fail-under=90", "- run: pytest web")}),
    "let a step fail that begins like another one": (
        "relaxed-build", {FLOW: steps("- run: |", "    set -eu", "    ./statistics", "  continue-on-error: true", "- run: |", "    set -eu", "    pytest")}, {FLOW: steps("- run: |", "    set -eu", "    ./statistics", "- run: |", "    set -eu", "    pytest", "  continue-on-error: true")}),
    "run the tests only after a merge, said below the steps": ("relaxed-build", {FLOW: steps("- run: pytest", "- run: ./report")}, {FLOW: steps("- run: pytest", "- run: ./report") + "    if: github.event_name == 'push'\n"}),
    "stop pytest at the first failure on the line of Gradle": (None, {FLOW: steps("- run: ./gradlew test && pytest tests")}, {FLOW: steps("- run: ./gradlew test && pytest -x tests")}),
    "fix something and add a comment behind a line of a test": ("fix-without-test", {PRODUCT: "fun a() = 1\n", PY: ROWS}, {PRODUCT: "fun a() = 2\n", PY: ROWS.rstrip() + "  # price\n"}, "fix: a"),
    # False alarms of the replay
    "kotlin: a new test that compares a value with itself and with another one": (None, {KOTLIN: ""}, {KOTLIN: kotlin("        assertEquals(plan, plan)\n        assertEquals(other, plan)\n")}),
    "kotlin: a new test that only compares a value with itself": ("test-empty", {KOTLIN: ""}, {KOTLIN: kotlin("        assertEquals(plan, plan)\n")}),
    "kotlin: throw an assertion error instead of calling fail": (None, {KOTLIN: kotlin('        if (price(1) != 2) fail("wrong")\n')}, {KOTLIN: kotlin('        if (price(1) != 2) throw AssertionError("wrong")\n')}),
    "kotlin: a new test that throws an assertion error": (None, {KOTLIN: ""}, {KOTLIN: kotlin('        read { throw AssertionError("cancellation was swallowed") }\n')}),
}
