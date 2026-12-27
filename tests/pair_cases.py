"""Changes that need a starting point of their own: (the rule that has to stop it, or None, files before, files after, title).

Most of them come from the cross review of 28 December 2026, in which three reviewers read this repository; see docs/rule-evolution.md.
"""


def test(*lines):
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


def kotlin(body, more=""):
    return f"class PriceTest {{\n    @Test\n    fun price() {{\n{body}    }}\n{more}}}\n"


def steps(*lines, before=""):
    return f"on:\n  pull_request:\n{before}jobs:\n  tests:\n    steps:\n" + "".join(f"      {line}\n" for line in lines)


SKIP_ON_WINDOWS = test('@pytest.mark.skipif(sys.platform == "win32", reason="flaky")', "def test_read():", "    assert read() == 1")
TWO_CHECKS = test("def test_read():", "    value = read()", "    assert value == 42", "    assert valid(value)")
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
REGISTERS = "[[ratchet.limits]]\nfile = \"quality/*.json\"\nlooser = \"higher\"\n"
RELEASE = "  release:\n    steps:\n      - run: python3 release.py || true\n"

PAIRS = {
    # pytest
    "pytest: delete a test that uses unittest.mock": ("test-deleted", {PY: MOCK}, {PY: ""}),
    "pytest: import unittest.mock": (None, {PY: test("def test_a():", "    assert f() == 1")}, {PY: "from unittest.mock import patch\n" + test("def test_a():", "    assert f() == 1")}),
    "pytest: skip everywhere instead of on one system": ("test-off", {PY: SKIP_ON_WINDOWS}, {PY: SKIP_ON_WINDOWS.replace('skipif(sys.platform == "win32", ', "skip(")}),
    "pytest: delete one check and loosen the other": ("test-weaker", {PY: TWO_CHECKS}, {PY: TWO_CHECKS.replace("== 42", "is not None").replace("    assert valid(value)\n", "")}),
    "pytest: skip in a helper": ("test-off", {PY: test("def need_service():", "    connect()", "", "", "def test_read():", "    need_service()", "    assert read() == 1")},
                                 {PY: test("def need_service():", '    pytest.skip("offline")', "", "", "def test_read():", "    need_service()", "    assert read() == 1")}),
    "pytest: skip a new test when a program is missing": (None, {PY: ""}, {PY: test("def test_shell():", '    if not which("sh"):', '        pytest.skip("no shell")', "    assert run() == 1")}),
    "pytest: remove every row": ("test-off", {PY: test('@pytest.mark.parametrize("n", [1, 2])', "def test_n(n):", "    assert f(n) == n")}, {PY: test('@pytest.mark.parametrize("n", [])', "def test_n(n):", "    assert f(n) == n")}),
    "pytest: the word skip as a value": (None, {PY: ""}, {PY: test('@pytest.mark.parametrize("word", ["skip", "xfail"])', "def test_word(word):", "    assert parse(word) == word")}),
    "pytest: swallow the only check of a new test": ("test-empty", {PY: ""}, {PY: test("def test_a():", "    try:", "        assert f() == 1", "    except AssertionError:", "        pass")}),
    "pytest: delete a test with a byte order mark": ("test-deleted", {PY: "\ufeff" + test("def test_a():", "    assert f() == 1")}, {PY: "\ufeffimport pytest\n"}),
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
}
