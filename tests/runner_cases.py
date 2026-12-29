"""Changes to what a tool runs, each next to the honest one that looks most like it: (the rule that has to stop it, or None, files before, files after, title)."""

from .pair_cases import FLOW, steps


PYTEST_INI, POM, BUILD, VITEST, JEST, PACKAGE = "pytest.ini", "pom.xml", "app/build.gradle.kts", "vitest.config.ts", "jest.config.js", "package.json"
PYTHON = {"tests/unit/test_a.py": "def test_a():\n    assert f() == 1\n", "tests/slow/test_b.py": "def test_b():\n    assert f() == 1\n"}
SCRIPTS = {"src/unit/a.test.ts": "it('a', () => {\n  expect(f()).toBe(1);\n});\n", "src/slow/b.test.ts": "it('b', () => {\n  expect(f()).toBe(1);\n});\n"}
GO = {f"{name}/{name}_test.go": f"package {name}\n\nfunc TestA(t *testing.T) {{\n\tif f() != 1 {{\n\t\tt.Fatal()\n\t}}\n}}\n" for name in ("cart", "fare")}
JUPITER = {"app/src/test/java/air/FareTest.java": "import org.junit.jupiter.api.Test;\n\nclass FareTest {\n    @Test\n    void a() {\n        assertEquals(1, f());\n    }\n}\n"}
FOURTH = {"app/src/test/java/air/ZoneTest.java": "import org.junit.Test;\n\npublic class ZoneTest {\n    @Test\n    public void a() {\n        assertEquals(1, f());\n    }\n}\n"}
MARKED = {name: text.replace("import org.junit.Test;", "import org.junit.Test;\nimport org.junit.experimental.categories.Category;").replace("    @Test\n", "    @Test\n    @Category(Storage.class)\n") for name, text in FOURTH.items()}
SWIFT = {"Tests/AirTests/AirTests.swift": "import XCTest\n"}
VINTAGE = 'dependencies {\n    testRuntimeOnly("org.junit.vintage:junit-vintage-engine:5.11.0")\n}\n'
IT = "tasks.register<Test>(\"storageTest\") {\n    useJUnit { includeCategories(\"air.Storage\") }\n}\n"


def gradle(*lines, more=""):
    return {BUILD: 'plugins {\n    id("com.android.application")\n}\n\ntasks.withType<Test>().configureEach {\n' + "".join(f"    {line}\n" for line in lines) + "}\n" + more}


def runs(*commands):
    return {FLOW: steps(*(f"- run: {command}" for command in commands))}


def vitest(inside):
    return {VITEST: f"export default defineConfig({{\n  test: {{ {inside} }},\n}});\n"}


def pom(inside=""):
    return {POM: f"<project><build><plugins><plugin>\n<artifactId>maven-surefire-plugin</artifactId>\n<configuration>\n{inside}\n</configuration>\n</plugin></plugins></build></project>\n"}


def package(command):
    return {PACKAGE: f'{{\n  "scripts": {{\n    "test": "{command}"\n  }}\n}}\n'}


def swift(target):
    return {"Package.swift": f"let package = Package(name: \"Air\", targets: [\n  .target(name: \"Air\"),\n{target}])\n"}


def change(expected, files, before, after, title="feat: something"):
    return expected, {**files, **before}, {**files, **before, **after}, title


STOPPED = "relaxed-build"
PAIRS = {
    # A smaller folder
    "pytest: run one folder of two": change(STOPPED, PYTHON, runs("pytest"), runs("pytest tests/unit")),
    "pytest: name the folder of all tests": change(None, PYTHON, runs("pytest"), runs("pytest tests")),
    "pytest: run two folders after each other": change(None, PYTHON, runs("pytest"), runs("pytest tests/unit", "pytest tests/slow")),
    "pytest: run the quick tests first and then all": change(None, PYTHON, runs("pytest"), runs("pytest tests/unit", "pytest")),
    "go: test one package of two": change(STOPPED, GO, runs("go test ./..."), runs("go test ./cart/...")),
    "go: name both packages": change(None, GO, runs("go test ./..."), runs("go test ./cart ./fare")),
    "vitest: run one folder of two": change(STOPPED, SCRIPTS, {**runs("npm test"), **package("vitest run")}, package("vitest run src/unit")),
    "vitest: name the folder of all tests": change(None, SCRIPTS, {**runs("npm test"), **package("vitest run")}, package("vitest run src")),
    "vitest: only run what changed": change(STOPPED, SCRIPTS, {**runs("npm test"), **package("vitest run")}, package("vitest run --changed")),
    # A narrower pattern
    "pytest: look for tests in one folder": change(STOPPED, PYTHON, {PYTEST_INI: "[pytest]\ntestpaths = tests\n"}, {PYTEST_INI: "[pytest]\ntestpaths = tests/unit\n"}),
    "pytest: look for other names": change(STOPPED, PYTHON, {PYTEST_INI: "[pytest]\n"}, {PYTEST_INI: "[pytest]\npython_files = test_fast_*.py\n"}),
    "pytest: look for more names": change(None, PYTHON, {PYTEST_INI: "[pytest]\n"}, {PYTEST_INI: "[pytest]\npython_files = test_*.py *_test.py check_*.py\n"}),
    "vitest: look in one folder": change(STOPPED, SCRIPTS, vitest("globals: true"), vitest("globals: true, include: ['src/unit/**/*.test.ts']")),
    "vitest: write the usual pattern down": change(None, SCRIPTS, vitest("globals: true"), vitest("globals: true, include: ['src/**/*.{test,spec}.?(c|m)[jt]s?(x)']")),
    "vitest: measure the coverage of one folder": change(None, SCRIPTS, vitest("globals: true"), vitest("globals: true, coverage: { include: ['src/unit/**'] }")),
    "vitest: divide the tests between two settings": change(None, SCRIPTS, vitest("globals: true"), {**vitest("include: ['src/unit/**/*.test.ts']"), "vitest.slow.config.ts": vitest("include: ['src/slow/**/*.test.ts']")[VITEST]}),
    "vitest: run a failing test again": change(STOPPED, SCRIPTS, vitest("globals: true"), vitest("globals: true, retry: 3")),
    "jest: look in one folder": change(STOPPED, SCRIPTS, {JEST: "module.exports = { testMatch: ['**/*.test.ts'] };\n"}, {JEST: "module.exports = { testMatch: ['**/unit/*.test.ts'] };\n"}),
    "jest: look for more endings": change(None, SCRIPTS, {JEST: "module.exports = { testMatch: ['**/*.test.ts'] };\n"}, {JEST: "module.exports = { testMatch: ['<rootDir>/src/**/?(*.)+(spec|test).[jt]s?(x)'] };\n"}),
    "Maven: name one class of two": change(STOPPED, {name.removeprefix("app/"): text for name, text in {**JUPITER, **FOURTH}.items()}, pom(), pom("<includes><include>**/FareTest.java</include></includes>")),
    "Maven: write the usual pattern down": change(None, {name.removeprefix("app/"): text for name, text in {**JUPITER, **FOURTH}.items()}, pom(), pom("<includes><include>**/*Test.java</include></includes>")),
    "Maven: leave a group out": change(STOPPED, {}, pom(), pom("<excludedGroups>storage</excludedGroups>")),
    # Another engine, another target
    "Gradle: run the tests of JUnit 5 with JUnit 4": change(STOPPED, JUPITER, gradle("useJUnitPlatform()"), gradle("useJUnit()")),
    "Gradle: move to JUnit 5 and leave tests of JUnit 4 behind": change(STOPPED, {**JUPITER, **FOURTH}, gradle("useJUnit()"), gradle("useJUnitPlatform()")),
    "Gradle: move to JUnit 5 with an engine for the old tests": change(None, {**JUPITER, **FOURTH}, gradle("useJUnit()"), gradle("useJUnitPlatform()", more=VINTAGE)),
    "Gradle: choose the engine for all modules in one place": change(None, JUPITER, gradle("useJUnitPlatform()", 'maxHeapSize = "1g"'), {**gradle('maxHeapSize = "1g"'), "build.gradle.kts": "subprojects {\n    tasks.withType<Test> { useJUnitPlatform() }\n}\n"}),
    "Swift: forget the test target": change(STOPPED, SWIFT, swift('  .testTarget(name: "AirTests", dependencies: ["Air"]),\n'), swift("")),
    "Swift: rename the test target": change(None, SWIFT, swift('  .testTarget(name: "AirTests", dependencies: ["Air"]),\n'), swift('  .testTarget(name: "AllTests", dependencies: ["Air"], path: "Tests/AirTests"),\n')),
    # Filters of a Gradle task
    "Gradle: leave out a category": change(STOPPED, FOURTH, gradle("maxParallelForks = 2"), {**gradle('useJUnit { excludeCategories("air.Storage") }'), **MARKED}),
    "Gradle: leave out a tag": change(STOPPED, {name: text.replace("    @Test\n", '    @Test\n    @Tag("slow")\n') for name, text in JUPITER.items()}, gradle("useJUnitPlatform()"), gradle('useJUnitPlatform { excludeTags("slow") }')),
    "Gradle: leave out a category that another job runs": change(None, FOURTH, {**gradle("maxParallelForks = 2"), **runs("./gradlew :app:testDebugUnitTest")}, {**gradle('useJUnit { excludeCategories("air.Storage") }', more=IT), **MARKED, **runs("./gradlew :app:testDebugUnitTest", "./gradlew :app:storageTest")}),
    "Gradle: leave out a category that no job runs": change(STOPPED, FOURTH, {**gradle("maxParallelForks = 2"), **runs("./gradlew :app:testDebugUnitTest")}, {**gradle('useJUnit { excludeCategories("air.Storage") }', more=IT), **MARKED}),
    "Gradle: leave out a new kind of tests": change(None, FOURTH, gradle("maxParallelForks = 2"), {**gradle('useJUnit { excludeCategories("air.Storage") }'), **{name.replace("Zone", "Load"): text.replace("Zone", "Load") for name, text in MARKED.items()}}),
    "Gradle: only run the tests of one package": change(STOPPED, FOURTH, gradle("maxParallelForks = 2"), gradle('filter { includeTestsMatching("air.fares.*") }')),
    "Gradle: add a task for a part of the tests": change(None, FOURTH, gradle("maxParallelForks = 2"), gradle("maxParallelForks = 2", more=IT)),
    "Gradle: only run the tests in some cases": change(STOPPED, FOURTH, gradle("maxParallelForks = 2"), gradle('onlyIf { !project.hasProperty("ci") }')),
    "Gradle: switch the tests of a variant off": change(STOPPED, FOURTH, gradle("maxParallelForks = 2"), gradle("maxParallelForks = 2", more="androidComponents {\n    beforeVariants { it.enableUnitTest = false }\n}\n")),
    "Gradle: run the tests of the debug build only": change(None, FOURTH, gradle("maxParallelForks = 2"), gradle("maxParallelForks = 2", more='androidComponents {\n    beforeVariants(selector().withBuildType("release")) { it.enableUnitTest = false }\n}\n')),
    "Gradle: accept a run without tests": change(STOPPED, FOURTH, gradle("maxParallelForks = 2"), gradle("filter { isFailOnNoMatchingTests = false }")),
    # One task for many
    **{f"Gradle: run {after} instead of {before}": change(None, FOURTH, runs(f"./gradlew {before}"), runs(f"./gradlew {after}")) for before, after in (
        (":app:testDebugUnitTest", ":app:test"), (":app:testDebugUnitTest", ":app:check"), ("testDebugUnitTest", "build"), (":app:lintDebug", ":app:check"), (":app:connectedDebugAndroidTest", ":app:connectedCheck"), (":core:jvmTest", ":core:allTests"))},
    "Gradle: run all but the tests": change(STOPPED, FOURTH, runs("./gradlew :app:testDebugUnitTest"), runs("./gradlew :app:build -x test")),
    "Gradle: leave out just this variant": change(STOPPED, FOURTH, runs("./gradlew :app:testDebugUnitTest"), runs("./gradlew :app:test -x testDebugUnitTest")),
    "Gradle: only build the tests": change(STOPPED, FOURTH, runs("./gradlew :app:testDebugUnitTest"), runs("./gradlew :app:assemble")),
}
