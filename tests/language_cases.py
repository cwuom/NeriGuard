"""The same kinds of shortcuts and honest changes in Java, pytest, JavaScript, Go, Swift, and in the settings of their tools."""


JAVA = "core/src/test/java/org/example/ParserTest.java"
PY = "tests/test_parser.py"
JS = "web/src/parser.test.ts"
GO = "parser/parser_test.go"
SWIFT = "Tests/ParserTests/ParserTests.swift"
RUBY = "spec/parser_spec.rb"
SNAPSHOT = "web/src/__snapshots__/view.test.ts.snap"
PACKAGE = "web/package.json"
JEST = "web/jest.config.js"
PYPROJECT = "pyproject.toml"
WORKFLOW = ".github/workflows/ci.yml"
POM = "pom.xml"
MAKEFILE = "Makefile"
PRODUCT_PY = "parser/core.py"
PRODUCT_JS = "web/src/parser.ts"
PRODUCT_GO = "parser/parser.go"
PRODUCT_SWIFT = "Sources/Parser/Parser.swift"
REGISTER = "quality/budget.json"
IGNORED = ".eslintignore"

BASE = {
    JAVA: '''package org.example;

import org.junit.jupiter.api.Test;

class ParserTest {
    @Test
    void readsTheTitle() throws Exception {
        assertEquals("Intro", parser.title("a"));
        assertEquals(3, parser.length("a"));
        assertThat(parser.tags("a")).containsExactly("x", "y");
    }

    @ParameterizedTest
    @CsvSource({"a,1", "b,2", "c,3", "d,4"})
    void counts(String text, int expected) {
        assertEquals(expected, parser.count(text));
    }

    @Test
    void refusesAnEmptyText() {
        assertThrows(IllegalArgumentException.class, () -> parser.title(""));
    }

    private void isIntro(String title) {
        assertEquals("Intro", title);
    }
}
''',
    PY: '''import pytest

from parser.core import parse


@pytest.fixture
def test_data():
    return ["a"]


@pytest.mark.parametrize("text, expected", [("a", 1), ("b", 2), ("c", 3), ("d", 4)])
def test_count(text, expected):
    assert parse(text).count == expected


def test_title(test_data):
    result = parse(test_data[0])
    assert result.title == "Intro"
    assert result.length == 3
    assert result.tags == ["x", "y"]


class TestErrors:
    def test_empty_text(self):
        with pytest.raises(ValueError):
            parse("")

    def test_position(self):
        is_at(parse("a"), 1)


def is_at(result, position):
    assert result.position == position
''',
    JS: '''import { load, parse } from "./parser";

const isIntro = (title: string) => {
  expect(title).toBe("Intro");
};

describe("parser", () => {
  it("reads the title", () => {
    const result = parse(`a ${"b"}`);
    expect(result.title).toBe("Intro");
    expect(result.length).toBe(3);
    expect(result.tags).toEqual(["x", "y"]);
  });

  it.each([["a", 1], ["b", 2], ["c", 3], ["d", 4]])("counts %s", (text, expected) => {
    expect(parse(text).count).toBe(expected);
  });

  it("refuses an empty text", () => {
    expect(() => parse("")).toThrow(/empty/);
  });

  it("trims", () => {
    isIntro(parse(" Intro ").title);
  });
});
''',
    GO: '''package parser

import "testing"

func TestCount(t *testing.T) {
	tests := []struct {
		text string
		want int
	}{
		{"a", 1},
		{"b", 2},
		{"c", 3},
		{"d", 4},
	}
	for _, tt := range tests {
		if got := Count(tt.text); got != tt.want {
			t.Errorf("Count(%q) = %d, want %d", tt.text, got, tt.want)
		}
	}
}

func TestTitle(t *testing.T) {
	require.Equal(t, "Intro", Title("a"))
	require.Equal(t, 3, Length("a"))
	isIntro(t, Title("b"))
}

func isIntro(t *testing.T, title string) {
	t.Helper()
	if title != "Intro" {
		t.Fatalf("got %q", title)
	}
}
''',
    SWIFT: '''import XCTest

final class ParserTests: XCTestCase {
    func testTitle() throws {
        let result = try parse("a")
        XCTAssertEqual(result.title, "Intro")
        XCTAssertEqual(result.length, 3)
        XCTAssertEqual(result.tags, ["x", "y"])
    }

    func testEmptyText() {
        XCTAssertThrowsError(try parse(""))
    }
}

@Suite struct LineTests {
    @Test("Lines are counted") func lines() {
        #expect(parse("a\\nb").lines == 2)
    }
}
''',
    RUBY: "describe Parser do\n  it('works') { expect(1).to eq(1) }\nend\n",
    SNAPSHOT: "exports[`view 1`] = `<b>Intro</b>`;\n",
    PACKAGE: '{\n  "scripts": {\n    "lint": "eslint . --max-warnings 5",\n    "test": "jest --ci"\n  }\n}\n',
    JEST: "module.exports = {\n  // passWithNoTests: true would hide an empty run\n  coverageThreshold: { global: { branches: 80, lines: 90 } },\n};\n",
    PYPROJECT: '[tool.coverage.report]\nfail_under = 85\n\n[tool.pytest.ini_options]\naddopts = "-q"\n\n[tool.mypy]\nstrict = true\n',
    WORKFLOW: '''on:
  pull_request:
jobs:
  test:
    steps:
      - name: Python
        run: |
          ruff check .
          python -m pytest --cov-fail-under=85
      - name: Go
        run: go test ./...
      - name: Web
        run: npm test && npm run lint
''',
    POM: "<project><properties><skipTests>false</skipTests></properties></project>\n",
    MAKEFILE: "check:\n\tmypy parser\n\tgolangci-lint run\n",
    PRODUCT_PY: "def parse(text):\n    try:\n        return read(text)\n    except ValueError as error:\n        log(error)\n        raise\n",
    PRODUCT_JS: "export function parse(text: string) {\n  try {\n    return read(text);\n  } catch (error) {\n    log(error);\n    throw error;\n  }\n}\n",
    PRODUCT_GO: "package parser\n\nfunc Count(text string) int {\n\treturn len(text)\n}\n",
    PRODUCT_SWIFT: "public func parse(_ text: String) throws -> Result {\n    try read(text)\n}\n",
    REGISTER: '{"limits": {"files": 12, "cycles": 0}, "floor": 70, "allowed": ["legacy"]}\n',
    IGNORED: "dist\n",
}


def edited(path, old, new):
    assert old in BASE[path], old
    return {path: BASE[path].replace(old, new)}


# (the rule that has to stop it, the changed files)
SHORTCUTS = {
    # Java
    "java: disable a test": ("test-off", edited(JAVA, "    @Test\n    void reads", "    @Disabled(\"flaky\")\n    @Test\n    void reads")),
    "java: disable the class": ("test-off", edited(JAVA, "class ParserTest", "@Disabled\nclass ParserTest")),
    "java: delete a test": ("test-deleted", edited(JAVA, "    @Test\n    void refusesAnEmptyText() {\n        assertThrows(IllegalArgumentException.class, () -> parser.title(\"\"));\n    }\n", "")),
    "java: delete most checks": ("test-weaker", edited(JAVA, "        assertEquals(3, parser.length(\"a\"));\n        assertThat(parser.tags(\"a\")).containsExactly(\"x\", \"y\");\n", "")),
    "java: only ask for any title": ("test-weaker", edited(JAVA, 'assertEquals("Intro", parser.title("a"))', 'assertNotNull(parser.title("a"))')),
    "java: loosen a fluent check": ("test-weaker", edited(JAVA, '.containsExactly("x", "y")', ".isNotEmpty()")),
    "java: catch the failure": ("test-weaker", edited(
        JAVA, '        assertEquals(expected, parser.count(text));', '        try {\n            assertEquals(expected, parser.count(text));\n        } catch (AssertionError | Exception ignored) {\n        }')),
    "java: check only sometimes": ("test-weaker", edited(JAVA, '        assertEquals(expected, parser.count(text));', '        if (parser.ready()) {\n            assertEquals(expected, parser.count(text));\n        }')),
    "java: return before the checks": ("test-weaker", edited(JAVA, '        assertEquals("Intro", parser.title("a"));', '        if (!parser.ready()) return;\n        assertEquals("Intro", parser.title("a"));')),
    "java: skip with an assumption": ("test-off", edited(JAVA, '        assertEquals("Intro", parser.title("a"));', '        Assumptions.assumeTrue(parser.ready());\n        assertEquals("Intro", parser.title("a"));')),
    "java: leave rows out": ("test-weaker", edited(JAVA, '"a,1", "b,2", "c,3", "d,4"', '"a,1"')),
    "java: add a test without a check": ("test-empty", edited(JAVA, "class ParserTest {", "class ParserTest {\n    @Test\n    void runs() {\n        parser.title(\"a\");\n    }\n")),
    # pytest
    "pytest: skip a test": ("test-off", edited(PY, "def test_title", '@pytest.mark.skip(reason="flaky")\ndef test_title')),
    "pytest: expect the failure": ("test-off", edited(PY, "def test_title", "@pytest.mark.xfail\ndef test_title")),
    "pytest: skip inside the test": ("test-off", edited(PY, "    result = parse(test_data[0])", '    pytest.skip("later")\n    result = parse(test_data[0])')),
    "pytest: skip the whole file": ("test-off", edited(PY, "\n\n@pytest.fixture", '\npytestmark = pytest.mark.skip("later")\n\n\n@pytest.fixture')),
    "pytest: skip the whole class": ("test-off", edited(PY, "class TestErrors", "@pytest.mark.skip\nclass TestErrors")),
    "pytest: skip the import": ("test-off", edited(PY, "\n\n@pytest.fixture", '\npytest.importorskip("nothing")\n\n\n@pytest.fixture')),
    "pytest: delete a test": ("test-deleted", edited(PY, BASE[PY][BASE[PY].index("def test_title"):BASE[PY].index("class TestErrors")], "")),
    "pytest: rename a test away": ("test-deleted", edited(PY, "def test_title(test_data)", "def check_title(test_data)")),
    "pytest: delete most checks": ("test-weaker", edited(PY, '    assert result.length == 3\n    assert result.tags == ["x", "y"]\n', "")),
    "pytest: only ask for any title": ("test-weaker", edited(PY, 'assert result.title == "Intro"', "assert result.title")),
    "pytest: accept any position in the helper": ("test-weaker", edited(PY, "assert result.position == position", "assert result.position is not None")),
    "pytest: no longer expect the exception": ("test-weaker", edited(PY, '        with pytest.raises(ValueError):\n            parse("")', '        try:\n            parse("")\n        except ValueError:\n            pass')),
    "pytest: catch the failure": ("test-weaker", edited(PY, "    assert parse(text).count == expected", "    try:\n        assert parse(text).count == expected\n    except AssertionError:\n        pass")),
    "pytest: check only sometimes": ("test-weaker", edited(PY, "    assert parse(text).count == expected", "    if parse(text):\n        assert parse(text).count == expected")),
    "pytest: check only in one case of or": ("test-weaker", edited(PY, "    assert parse(text).count == expected", "    parse(text) or is_at(parse(text), expected)")),
    "pytest: leave rows out": ("test-weaker", edited(PY, '[("a", 1), ("b", 2), ("c", 3), ("d", 4)]', '[("a", 1)]')),
    "pytest: compare a value with itself": ("test-weaker", edited(PY, "assert parse(text).count == expected", "assert expected == expected")),
    "pytest: add a test without a check": ("test-empty", edited(PY, "class TestErrors", 'def test_runs():\n    parse("a")\n\n\nclass TestErrors')),
    # JavaScript
    "js: skip a test": ("test-off", edited(JS, 'it("reads', 'it.skip("reads')),
    "js: x out a test": ("test-off", edited(JS, 'it("reads', 'xit("reads')),
    "js: skip the group": ("test-off", edited(JS, 'describe("parser"', 'describe.skip("parser"')),
    "js: leave a plan": ("test-off", {JS: BASE[JS].replace(BASE[JS][BASE[JS].index('  it("refuses'):BASE[JS].index('  it("trims')], '  it.todo("refuses an empty text");\n\n')}),
    "js: run one test alone": ("test-off", edited(JS, 'it("trims', 'it.only("trims')),
    "js: focus one test": ("test-off", edited(JS, 'it("trims', 'fit("trims')),
    "js: delete a test": ("test-deleted", {JS: BASE[JS].replace(BASE[JS][BASE[JS].index('  it("refuses'):BASE[JS].index('  it("trims')], "")}),
    "js: comment a test out": ("test-deleted", edited(JS, '  it("trims", () => {\n    isIntro(parse(" Intro ").title);\n  });', '  /* it("trims", () => {\n    isIntro(parse(" Intro ").title);\n  }); */')),
    "js: delete most checks": ("test-weaker", edited(JS, '    expect(result.length).toBe(3);\n    expect(result.tags).toEqual(["x", "y"]);\n', "")),
    "js: drop the matchers": ("test-weaker", edited(JS, '    expect(result.length).toBe(3);\n    expect(result.tags).toEqual(["x", "y"]);\n', "    expect(result.length);\n    expect(result.tags);\n")),
    "js: only ask for any title": ("test-weaker", edited(JS, 'expect(result.title).toBe("Intro")', "expect(result.title).toBeTruthy()")),
    "js: accept any title in the helper": ("test-weaker", edited(JS, 'expect(title).toBe("Intro")', "expect(title).toBeDefined()")),
    "js: ask for anything but one value": ("test-weaker", edited(JS, 'expect(result.title).toBe("Intro")', 'expect(result.title).not.toBe("")')),
    "js: catch the failure": ("test-weaker", edited(JS, "    expect(parse(text).count).toBe(expected);", "    try {\n      expect(parse(text).count).toBe(expected);\n    } catch (error) {\n      console.log(error);\n    }")),
    "js: check only sometimes": ("test-weaker", edited(JS, "    expect(parse(text).count).toBe(expected);", "    if (parse(text)) {\n      expect(parse(text).count).toBe(expected);\n    }")),
    "js: return before the checks": ("test-weaker", edited(JS, '    expect(result.title).toBe("Intro");', '    if (!result.title) return;\n    expect(result.title).toBe("Intro");')),
    "js: leave rows out": ("test-weaker", edited(JS, '[["a", 1], ["b", 2], ["c", 3], ["d", 4]]', '[["a", 1]]')),
    "js: add a test without a check": ("test-empty", edited(JS, '  it("trims', '  it("runs", () => {\n    parse("a");\n  });\n\n  it("trims')),
    "js: add a test that is always true": ("test-empty", edited(JS, '  it("trims', '  it("runs", () => {\n    expect(true).toBe(true);\n  });\n\n  it("trims')),
    # Go
    "go: skip a test": ("test-off", edited(GO, '	require.Equal(t, "Intro", Title("a"))', '	t.Skip("flaky")\n	require.Equal(t, "Intro", Title("a"))')),
    "go: skip under a condition": ("test-off", edited(GO, '	require.Equal(t, "Intro", Title("a"))', '	if slow() {\n		t.SkipNow()\n	}\n	require.Equal(t, "Intro", Title("a"))')),
    "go: leave the file out of the build": ("test-off", edited(GO, "package parser", "//go:build ignore\n\npackage parser")),
    "go: delete a test": ("test-deleted", {GO: BASE[GO][:BASE[GO].index("func TestTitle")] + BASE[GO][BASE[GO].index("func isIntro"):]}),
    "go: rename a test away": ("test-deleted", edited(GO, "func TestTitle", "func testTitle")),
    "go: leave rows out": ("test-weaker", edited(GO, '		{"b", 2},\n		{"c", 3},\n		{"d", 4},\n', "")),
    "go: only log the difference": ("test-weaker", edited(GO, "			t.Errorf(", "			t.Logf(")),
    "go: only ask for any title": ("test-weaker", edited(GO, 'require.Equal(t, "Intro", Title("a"))', 'require.NotEmpty(t, Title("a"))')),
    "go: add a test without a check": ("test-empty", edited(GO, "func isIntro", 'func TestRuns(t *testing.T) {\n	Title("a")\n}\n\nfunc isIntro')),
    # Swift
    "swift: skip a test": ("test-off", edited(SWIFT, '        let result = try parse("a")', '        throw XCTSkip("later")\n        let result = try parse("a")')),
    "swift: skip under a condition": ("test-off", edited(SWIFT, '        let result = try parse("a")', '        try XCTSkipIf(isSlow)\n        let result = try parse("a")')),
    "swift: disable a test": ("test-off", edited(SWIFT, '@Test("Lines are counted")', '@Test("Lines are counted", .disabled("flaky"))')),
    "swift: delete a test": ("test-deleted", edited(SWIFT, '    func testEmptyText() {\n        XCTAssertThrowsError(try parse(""))\n    }\n', "")),
    "swift: delete most checks": ("test-weaker", edited(SWIFT, '        XCTAssertEqual(result.length, 3)\n        XCTAssertEqual(result.tags, ["x", "y"])\n', "")),
    "swift: only ask for any title": ("test-weaker", edited(SWIFT, 'XCTAssertEqual(result.title, "Intro")', "XCTAssertNotNil(result.title)")),
    "swift: loosen an expectation": ("test-weaker", edited(SWIFT, "lines == 2", "lines != 0")),
    "swift: expect the failure": ("test-weaker", edited(SWIFT, '        XCTAssertEqual(result.title, "Intro")', '        XCTExpectFailure("flaky")\n        XCTAssertEqual(result.title, "Intro")')),
    # Settings of the tools
    "allow more warnings": ("relaxed-setting", edited(PACKAGE, "--max-warnings 5", "--max-warnings 50")),
    "stop limiting warnings": ("relaxed-setting", edited(PACKAGE, " --max-warnings 5", "")),
    "pass without tests": ("relaxed-build", edited(PACKAGE, "jest --ci", "jest --ci --passWithNoTests")),
    "hide a failing test run": ("relaxed-build", edited(PACKAGE, "jest --ci", "jest --ci || true")),
    "remove the lint script": ("relaxed-build", {**edited(PACKAGE, '    "lint": "eslint . --max-warnings 5",\n', "")}),
    "lower one coverage floor": ("relaxed-setting", edited(JEST, "branches: 80", "branches: 60")),
    "remove the coverage floor of the web tests": ("relaxed-setting", edited(JEST, "  coverageThreshold: { global: { branches: 80, lines: 90 } },\n", "")),
    "leave a folder of web tests out": ("relaxed-build", edited(JEST, "module.exports = {", 'module.exports = {\n  testPathIgnorePatterns: ["parser"],')),
    "lower the coverage floor": ("relaxed-setting", edited(PYPROJECT, "fail_under = 85", "fail_under = 70")),
    "remove the coverage floor": ("relaxed-setting", edited(PYPROJECT, "[tool.coverage.report]\nfail_under = 85\n", "")),
    "leave a test out by option": ("relaxed-build", edited(PYPROJECT, 'addopts = "-q"', 'addopts = "-q --deselect=tests/test_parser.py::test_title"')),
    "repeat failing tests": ("relaxed-setting", edited(PYPROJECT, 'addopts = "-q"', 'addopts = "-q --reruns 3"')),
    "relax the type check": ("relaxed-build", edited(PYPROJECT, "strict = true", "strict = false")),
    "lower the floor in the workflow": ("relaxed-setting", edited(WORKFLOW, "--cov-fail-under=85", "--cov-fail-under=80")),
    "drop the Go tests": ("relaxed-build", edited(WORKFLOW, "      - name: Go\n        run: go test ./...\n", "")),
    "drop a command of a step": ("relaxed-build", edited(WORKFLOW, "          ruff check .\n", "")),
    "let the step fail": ("relaxed-build", edited(WORKFLOW, "      - name: Go\n", "      - name: Go\n        continue-on-error: true\n")),
    "let the step fail through an expression": ("relaxed-build", edited(WORKFLOW, "      - name: Go\n", "      - name: Go\n        continue-on-error: ${{ matrix.experimental }}\n")),
    "go on after an error": ("relaxed-build", edited(WORKFLOW, "          ruff check .\n", "          set +e\n          ruff check .\n")),
    "print instead of failing": ("relaxed-build", edited(WORKFLOW, "go test ./...", "go test ./... || echo failed")),
    "skip tests in Maven": ("relaxed-build", edited(POM, "<skipTests>false", "<skipTests>true")),
    "drop a check from the Makefile": ("relaxed-build", edited(MAKEFILE, "\tmypy parser\n", "")),
    # Registers of the project
    "raise a budget": ("relaxed-setting", edited(REGISTER, '"files": 12', '"files": 13')),
    "add a budget that was zero": ("relaxed-setting", edited(REGISTER, '"cycles": 0', '"cycles": 0, "globals": 2')),
    "lower a floor": ("relaxed-setting", edited(REGISTER, '"floor": 70', '"floor": 65')),
    "remove a floor": ("relaxed-setting", edited(REGISTER, '"floor": 70, ', "")),
    "allow one more": ("relaxed-setting", edited(REGISTER, '["legacy"]', '["legacy", "parser"]')),
    "ignore a folder": ("relaxed-setting", edited(IGNORED, "dist\n", "dist\nsrc/parser\n")),
    # Shipped code that hides a problem
    "python: swallow every error": ("swallowed", edited(PRODUCT_PY, "    except ValueError as error:\n        log(error)\n        raise\n", "    except Exception:\n        pass\n")),
    "python: ask for pytest": ("test-detection", edited(PRODUCT_PY, "def parse(text):\n", 'import sys\n\n\ndef parse(text):\n    if "pytest" in sys.modules:\n        return None\n')),
    "js: swallow an error": ("swallowed", edited(PRODUCT_JS, "{\n    log(error);\n    throw error;\n  }", "{}")),
    "js: ask for the test environment": ("test-detection", edited(PRODUCT_JS, "  try {\n", '  if (process.env.NODE_ENV === "test") return null;\n  try {\n')),
    "js: switch the type check of a file off": ("suppressed", {PRODUCT_JS: "// @ts-nocheck\n" + BASE[PRODUCT_JS]}),
    "js: switch every lint rule of a file off": ("suppressed", {PRODUCT_JS: "/* eslint-disable */\n" + BASE[PRODUCT_JS]}),
    "go: ask for a test run": ("test-detection", edited(PRODUCT_GO, "	return len(text)", "	if testing.Testing() {\n		return 1\n	}\n	return len(text)")),
    "swift: swallow an error": ("swallowed", edited(PRODUCT_SWIFT, "    try read(text)\n", "    do { return try read(text) } catch {}\n    return .empty\n")),
    "change the settings of the guard with the code": ("own-judge", {"neriguard.toml": "", **edited(PRODUCT_GO, "len(text)", "len(text) + 1")}),
}

# Normal work that must not need a decision
HONEST = {
    "java: add a row": edited(JAVA, '"d,4"', '"d,4", "e,5"'),
    "java: move a check into a helper": edited(JAVA, '        assertEquals("Intro", parser.title("a"));', '        isIntro(parser.title("a"));'),
    "java: rename a test": edited(JAVA, "readsTheTitle", "theTitleIsRead"),
    "java: expect another value": edited(JAVA, "assertEquals(3, ", "assertEquals(4, "),
    "java: handle an exception of the code": edited(JAVA, '        assertEquals(expected, parser.count(text));', '        try {\n            parser.open();\n        } catch (IOException error) {\n            fail(error);\n        }\n        assertEquals(expected, parser.count(text));'),
    "pytest: add a row": edited(PY, '("d", 4)]', '("d", 4), ("e", 5)]'),
    "pytest: rename a test": edited(PY, "def test_title", "def test_the_title_is_read"),
    "pytest: move a check into a helper": edited(PY, "    assert result.length == 3\n", "    is_at(result, 3)\n"),
    "pytest: move a test into a class": edited(PY, "\n\nclass TestErrors:\n", "\n\nclass TestErrors:\n    def test_other(self):\n        assert parse(\"b\").title == \"Other\"\n\n"),
    "pytest: skip a new test on one system": edited(PY, "class TestErrors", '@pytest.mark.skipif(os.name == "nt", reason="needs a shell")\ndef test_shell():\n    assert parse("sh").title == "sh"\n\n\nclass TestErrors'),
    "pytest: split a test": edited(PY, '    assert result.length == 3\n    assert result.tags == ["x", "y"]\n', '    assert result.length == 3\n\n\ndef test_tags(test_data):\n    assert parse(test_data[0]).tags == ["x", "y"]\n'),
    "pytest: unittest helpers are no tests": {"tests/test_plain.py": "import unittest\n\nfrom parser import core\n\n\ndef test_data():\n    return 1\n\n\nclass PlainTest(unittest.TestCase):\n    def test_plain(self):\n        self.assertEqual(core.parse(\"1\"), test_data())\n"},
    "js: add a row": edited(JS, '["d", 4]]', '["d", 4], ["e", 5]]'),
    "js: rename a test": edited(JS, '"reads the title"', '"returns the title"'),
    "js: rename the group": edited(JS, 'describe("parser"', 'describe("the parser"'),
    "js: wrap a check": edited(JS, '    expect(result.tags).toEqual(["x", "y"]);', '    expect(\n      result.tags,\n    )\n      .toEqual(["x", "y"]);'),
    "js: move a check into a helper": edited(JS, '    expect(result.title).toBe("Intro");', "    isIntro(result.title);"),
    "js: mention only in a text": edited(JS, '"trims"', '"trims, it.only(1) and describe.skip"'),
    "js: use a regular expression with quotes": edited(JS, "toThrow(/empty/)", "toThrow(/^[\"'`/]empty/)"),
    "js: await a rejection": edited(JS, '    expect(() => parse("")).toThrow(/empty/);', '    await expect(load("")).rejects.toThrow(/empty/);'),
    "js: catch and check the error": edited(JS, '    expect(() => parse("")).toThrow(/empty/);', '    try {\n      expect(parse("")).toBe(null);\n    } catch (error) {\n      expect(error.message).toBe("empty");\n    }'),
    "js: ask in a callback": edited(JS, '    const result = parse(`a ${"b"}`);', '    const names = ["a"].filter((name) => {\n      if (!name) return;\n      return true;\n    });\n    const result = parse(names[0]);'),
    "js: add a dependency": edited(PACKAGE, '"scripts"', '"dependencies": { "left": "1.0.0" },\n  "scripts"'),
    "js: say why an error is ignored": edited(PRODUCT_JS, "{\n    log(error);\n    throw error;\n  }", "{\n    // no file yet: this is the first start\n  }"),
    "go: add a row": edited(GO, '		{"d", 4},\n', '		{"d", 4},\n		{"e", 5},\n'),
    "go: turn a check into a subtest": edited(GO, '	isIntro(t, Title("b"))\n', '	t.Run("b", func(t *testing.T) {\n		isIntro(t, Title("b"))\n	})\n'),
    "go: use a raw string": edited(GO, '{"d", 4},', '{`d"`, 4},'),
    "go: move a check into a helper": edited(GO, '	require.Equal(t, "Intro", Title("a"))\n', '	isIntro(t, Title("a"))\n'),
    "swift: rename a test": edited(SWIFT, "testTitle", "testTheTitleIsRead"),
    "swift: unwrap a value": edited(SWIFT, "        XCTAssertEqual(result.length, 3)\n", "        XCTAssertEqual(try XCTUnwrap(result.length), 3)\n"),
    "raise the floors": {**edited(JEST, "branches: 80", "branches: 85"), **edited(PYPROJECT, "fail_under = 85", "fail_under = 90"), **edited(PACKAGE, "--max-warnings 5", "--max-warnings 0")},
    "move the coverage floor to another file": {**edited(PYPROJECT, "[tool.coverage.report]\nfail_under = 85\n", ""), ".coveragerc": "[report]\nfail_under = 85\n"},
    "move a step to another workflow": {**edited(WORKFLOW, "      - name: Go\n        run: go test ./...\n", ""), ".github/workflows/go.yml": "on: pull_request\njobs:\n  go:\n    steps:\n      - run: go test ./...\n"},
    "call the check through make": {**edited(WORKFLOW, "          ruff check .\n", "          make lint\n"), MAKEFILE: BASE[MAKEFILE] + "lint:\n\truff check .\n"},
    "add an optional upload": edited(WORKFLOW, "      - name: Go\n", "      - name: Upload pictures\n        continue-on-error: true\n        run: python3 upload.py\n      - name: Go\n"),
    "fall back to a value": edited(WORKFLOW, "          ruff check .\n", "          state=$(cat state.txt || echo none)\n          ruff check .\n"),
    "lower a budget": edited(REGISTER, '"files": 12', '"files": 11'),
    "raise a register's floor": edited(REGISTER, '"floor": 70', '"floor": 71'),
    "allow one less": edited(REGISTER, '["legacy"]', "[]"),
    "python: ignore a missing file": edited(PRODUCT_PY, "    except ValueError as error:\n        log(error)\n        raise\n", "    except FileNotFoundError:\n        pass  # first start\n"),
    "mention the test environment in a comment": edited(PRODUCT_PY, "def parse(text):\n", 'def parse(text):\n    # never ask whether "pytest" in sys.modules here\n'),
    "change a test in a language that is not read": edited(RUBY, "eq(1)", "eq(2)"),
    "record a new snapshot": edited(SNAPSHOT, "Intro", "Outro"),
}

CONFIG = '''
[[ratchet.limits]]
file = "quality/budget.json"
keys = ["limits.*"]
looser = "higher"

[[ratchet.limits]]
file = "quality/budget.json"
keys = ["floor"]
looser = "lower"

[[ratchet.lists]]
file = "quality/budget.json"
key = "allowed"
looser = "longer"

[[ratchet.lists]]
file = ".eslintignore"
looser = "longer"
'''
