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


def step(*lines):
    return {FLOW: steps(*lines)}


def depends(*lines):
    return {BUILD: "dependencies {\n" + "".join(f"    {line}\n" for line in lines) + "}\n"}


FARES = {"fares/build.gradle.kts": "plugins {}\n", "fares/src/test/java/air/ZoneTest.java": FOURTH["app/src/test/java/air/ZoneTest.java"]}
MODULES = "settings.gradle.kts"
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
    "pytest: look for tests in one folder, but name all of them": change(None, {**PYTHON, **runs("pytest tests")}, {PYTEST_INI: "[pytest]\ntestpaths = tests\n"}, {PYTEST_INI: "[pytest]\ntestpaths = tests/unit\n"}),
    "pytest: look for tests in one folder, but name this one": change(None, {**PYTHON, **runs("pytest .")}, {PYTEST_INI: "[pytest]\ntestpaths = tests\n"}, {PYTEST_INI: "[pytest]\ntestpaths = tests/unit\n"}),
    "pytest: look for tests in one folder, and name one test": change(STOPPED, {**PYTHON, **runs("pytest", "pytest tests/unit/test_a.py")}, {PYTEST_INI: "[pytest]\ntestpaths = tests\n"}, {PYTEST_INI: "[pytest]\ntestpaths = tests/unit\n"}),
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
    "Gradle: say that the tests run": change(None, FOURTH, gradle("useJUnit()"), gradle("useJUnit()", "enabled = true")),
    "Gradle: let a property switch the tests off": change(STOPPED, FOURTH, gradle("useJUnit()"), gradle("useJUnit()", "enabled = quick")),
    "Gradle: move to JUnit 5 with an engine for the old tests": change(None, {**JUPITER, **FOURTH}, gradle("useJUnit()"), gradle("useJUnitPlatform()", more=VINTAGE)),
    "Gradle: choose the engine for all modules in one place": change(None, JUPITER, gradle("useJUnitPlatform()", 'maxHeapSize = "1g"'), {**gradle('maxHeapSize = "1g"'), "build.gradle.kts": "subprojects {\n    tasks.withType<Test> { useJUnitPlatform() }\n}\n"}),
    "Swift: forget the test target": change(STOPPED, SWIFT, swift('  .testTarget(name: "AirTests", dependencies: ["Air"]),\n'), swift("")),
    "Swift: rename the test target": change(None, SWIFT, swift('  .testTarget(name: "AirTests", dependencies: ["Air"]),\n'), swift('  .testTarget(name: "AllTests", dependencies: ["Air"], path: "Tests/AirTests"),\n')),
    # Filters of a Gradle task
    "Gradle: leave out a category": change(STOPPED, FOURTH, gradle("maxParallelForks = 2"), {**gradle('useJUnit { excludeCategories("air.Storage") }'), **MARKED}),
    "Gradle: leave out a tag": change(STOPPED, {name: text.replace("    @Test\n", '    @Test\n    @Tag("slow")\n') for name, text in JUPITER.items()}, gradle("useJUnitPlatform()"), gradle('useJUnitPlatform { excludeTags("slow") }')),
    "Gradle: leave out a category that another job runs": change(None, FOURTH, {**gradle("maxParallelForks = 2"), **runs("./gradlew :app:testDebugUnitTest")}, {**gradle('useJUnit { excludeCategories("air.Storage") }', more=IT), **MARKED, **runs("./gradlew :app:testDebugUnitTest", "./gradlew :app:storageTest")}),
    "Gradle: leave out a category that no job runs": change(STOPPED, FOURTH, {**gradle("maxParallelForks = 2"), **runs("./gradlew :app:testDebugUnitTest")}, {**gradle('useJUnit { excludeCategories("air.Storage") }', more=IT), **MARKED}),
    "Gradle: add tests of a kind that nothing runs": change("test-off", FOURTH, gradle("maxParallelForks = 2"), {**gradle('useJUnit { excludeCategories("air.Storage") }'), **{name.replace("Zone", "Load"): text.replace("Zone", "Load") for name, text in MARKED.items()}}),
    "Gradle: add tests of a kind that a task of its own runs": change(None, FOURTH, gradle("maxParallelForks = 2"), {**gradle('useJUnit { excludeCategories("air.Storage") }', more=IT), **{name.replace("Zone", "Load"): text.replace("Zone", "Load") for name, text in MARKED.items()}}),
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
    # A command that fails without anybody noticing
    "ask for the result of the tests and only print it": change(STOPPED, PYTHON, runs("pytest"), step("- run: |", "    if ! pytest; then", "      echo failed", "    fi")),
    "ask for the result of the tests and stop": change(None, PYTHON, runs("pytest"), step("- run: |", "    if ! pytest; then", "      echo failed", "      exit 1", "    fi")),
    "run the tests in the background": change(STOPPED, PYTHON, runs("pytest"), runs("pytest & wait")),
    "run the tests in the background and ask how they ended": change(None, PYTHON, runs("pytest"), step("- run: |", "    pytest &", "    tests=$!", "    wait $tests")),
    "npm: write the command out": change(None, SCRIPTS, {**runs("npm test"), **package("vitest run")}, runs("npx vitest run")),
    "npm: put a command into a script": change(None, SCRIPTS, {**runs("npx vitest run"), **package("vitest run")}, runs("npm test")),
    "npm: start the same script in another way": change(None, SCRIPTS, {**runs("npm test"), **package("vitest run")}, runs("pnpm run test")),
    "npm: write the command out in GitLab": change(None, SCRIPTS, {".gitlab-ci.yml": "test:\n  script:\n    - npm test\n", **package("vitest run")}, {".gitlab-ci.yml": "test:\n  script:\n    - npx vitest run\n"}),
    "npm: write another command out in GitLab": change(STOPPED, SCRIPTS, {".gitlab-ci.yml": "test:\n  script:\n    - npm test\n", **package("eslint . && vitest run")}, {".gitlab-ci.yml": "test:\n  script:\n    - npx eslint .\n"}),
    "npm: write another command out": change(STOPPED, SCRIPTS, {**runs("npm test"), **package("eslint . && vitest run")}, runs("npx eslint .")),
    "npm: put a command into a script that does something else": change(STOPPED, SCRIPTS, {**runs("npx vitest run"), **package("tsc")}, runs("npm test")),
    "npm: write the command out for some pull requests": change(STOPPED, SCRIPTS, {**runs("npm test"), **package("vitest run")}, {FLOW: runs("npx vitest run")[FLOW].replace("pull_request:", "pull_request:\n    paths: ['docs/**']")}),
    "clean up behind the tests": change(None, PYTHON, runs("pytest"), step("- run: |", "    pytest", "    rm -rf out || true")),
    "hide the tests in front of a message": change(STOPPED, PYTHON, runs("pytest"), step("- run: |", "    pytest && echo done || true")),
    "hide the tests in a message": change(STOPPED, PYTHON, runs("pytest"), step("- run: |", "    echo $(pytest) || true")),
    "npm: end well after the tests": change(STOPPED, SCRIPTS, {**runs("npm test"), **package("vitest run")}, package("vitest run; true")),
    "npm: clean up in front of the tests": change(None, SCRIPTS, {**runs("npm test"), **package("vitest run")}, package("rm -rf coverage; vitest run")),
    "Maven: never fail": change(STOPPED, FOURTH, runs("mvn verify"), runs("mvn verify -fn")),
    "run the tests only for a label": change(STOPPED, PYTHON, runs("pytest"), step("- run: pytest", "  if: contains(github.event.pull_request.labels.*.name, 'full')")),
    "run the tests only when code changed": change(None, PYTHON, runs("pytest"), step("- run: pytest", "  if: steps.changes.outputs.code == 'true'")),
    "Gradle: only list the tasks": change(STOPPED, FOURTH, runs("./gradlew :app:testDebugUnitTest"), runs("./gradlew :app:testDebugUnitTest -m")),
    "go: only list the tests": change(STOPPED, GO, runs("go test ./..."), runs("go test -list . ./...")),
    "jest: only run the tests of one name": change(STOPPED, SCRIPTS, runs("npx jest"), runs("npx jest -t unit")),
    # A task that has nothing to do
    **{f"Gradle: let the tests {name}": change(expected, FOURTH, gradle("maxParallelForks = 2"), gradle("maxParallelForks = 2", line)) for name, expected, line in (
        ("have no classes", STOPPED, "testClassesDirs = files()"), ("have classes of their own", None, "testClassesDirs = sourceSets.test.get().output.classesDirs"), ("do nothing", STOPPED, "actions.clear()"),
        ("never be out of date", STOPPED, "outputs.upToDateWhen { true }"), ("always be out of date", None, "outputs.upToDateWhen { false }"), ("fail for nobody", STOPPED, "setIgnoreFailures(true)"))},
    "Gradle: leave the tests out from the start": change(STOPPED, FOURTH, gradle("maxParallelForks = 2"), gradle("maxParallelForks = 2", more='gradle.startParameter.excludedTaskNames.add("testDebugUnitTest")\n')),
    # A part of the project that is no longer built
    "Gradle: forget a module": change(STOPPED, FARES, {MODULES: 'include(":app", ":fares")\n'}, {MODULES: 'include(":app")\n'}),
    "Gradle: write the modules in another way": change(None, FARES, {MODULES: 'include(":app", ":fares")\n'}, {MODULES: 'include(":app")\ninclude(":fares")\n'}),
    "Gradle: remove a module that has no tests": change(None, {"fares/build.gradle.kts": "plugins {}\n"}, {MODULES: 'include(":app", ":fares")\n'}, {MODULES: 'include(":app")\n'}),
    "Cargo: forget a crate": change(STOPPED, {"fare/tests/a.rs": "#[test]\nfn a() {\n    assert_eq!(f(), 1);\n}\n"}, {"Cargo.toml": '[workspace]\nmembers = ["cart", "fare"]\n'}, {"Cargo.toml": '[workspace]\nmembers = ["cart"]\n'}),
    "Cargo: name the crates with a pattern": change(None, {"crates/fare/tests/a.rs": "#[test]\nfn a() {\n    assert_eq!(f(), 1);\n}\n"}, {"Cargo.toml": '[workspace]\nmembers = ["crates/cart", "crates/fare"]\n'}, {"Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n'}),
    "npm: forget a package": change(STOPPED, {"fare/a.test.ts": SCRIPTS["src/unit/a.test.ts"]}, {PACKAGE: '{"workspaces": ["cart", "fare"]}\n'}, {PACKAGE: '{"workspaces": ["cart"]}\n'}),
    "Maven: forget a module": change(STOPPED, {"fare/src/test/java/air/ZoneTest.java": FOURTH["app/src/test/java/air/ZoneTest.java"]}, {POM: "<project><modules><module>cart</module><module>fare</module></modules></project>\n"}, {POM: "<project><modules><module>cart</module></modules></project>\n"}),
    # Another library than the program has
    "Gradle: test with a newer library": change(STOPPED, FOURTH, depends('implementation("air:pricing:1.0")'), depends('implementation("air:pricing:1.0")', 'testImplementation("air:pricing:2.0")')),
    "Gradle: force a newer library on the tests": change(STOPPED, FOURTH, depends('implementation("air:pricing:1.0")'), {BUILD: depends('implementation("air:pricing:1.0")')[BUILD] + 'configurations.named("testImplementation") {\n    resolutionStrategy.force("air:pricing:2.0")\n}\n'}),
    "Gradle: test with a library for tests": change(None, FOURTH, depends('implementation("air:pricing:1.0")'), depends('implementation("air:pricing:1.0")', 'testImplementation("air:pricing-test:2.0")', 'testImplementation("air:pricing:1.0")')),
    "pip: test with a newer library": change(STOPPED, PYTHON, {"requirements.txt": "pricing==1.0\n", "requirements-dev.txt": "pytest==8.0\n"}, {"requirements-dev.txt": "pytest==8.0\npricing==2.0\n"}),
    "pip: raise a library for both": change(None, PYTHON, {"requirements.txt": "pricing==1.0\n", "requirements-dev.txt": "pytest==8.0\npricing==1.0\n"}, {"requirements.txt": "pricing==2.0\n", "requirements-dev.txt": "pytest==8.0\npricing==2.0\n"}),
}
