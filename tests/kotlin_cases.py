"""Changes to a small Android project, in Kotlin and Python: shortcuts that have to be stopped and honest work that has to pass.

Most of them were found while people and models reviewed the gate of NeriPlayer; docs/rule-evolution.md tells the story.
"""

import json


CODE = "modules/local/src/main/java/org/example/player/data/Queue.kt"
TEST = "modules/local/src/test/java/org/example/player/data/QueueTest.kt"
DEVICE_TEST = "app/src/androidTest/java/org/example/player/QueueInstrumentedTest.kt"
SCRIPT_TEST = "tools/quality/test_budget.py"
WORKFLOW = ".github/workflows/ci.yml"
BUILD = "modules/local/build.gradle.kts"
APP_BUILD = "app/build.gradle.kts"
NIGHTLY = ".github/workflows/nightly.yml"
NIGHTLY_CHECK = ".github/workflows/release_check.yml"
MUTATION_RUN = ".github/workflows/mutation_tests.yml"
LYRICS_BUILD = "modules/lyrics/build.gradle.kts"
REUSABLE = ".github/workflows/lint.yml"
LINT_ACTION = ".github/actions/lint/action.yml"
WRITE_TEST = "modules/local/src/test/java/org/example/player/data/WriteTest.kt"
LINUX_TEST = "modules/local/src/test/java/org/example/player/data/LinuxTest.kt"
HELPER_TEST = "tools/quality/test_helpers.py"
LYRICS = "modules/lyrics/src/main/java/org/example/player/lyrics/"
SHARED = ".github/workflows/shared.yml"
LIMIT_TEST = "tools/quality/test_limit.py"
SAVED_TEST = "modules/local/src/test/java/org/example/player/data/SavedTest.kt"
WATCHDOG = "app/src/main/java/org/example/player/Watchdog.kt"
COVERAGE_JUDGE = "build-logic/convention/src/main/kotlin/VerifyCoverageExecutionData.kt"
BUILD_VERSIONS = "build-logic/convention/src/main/kotlin/Version.kt"


BASE = {
    CODE: '''package org.example.player.data

class Queue {
    fun next(index: Int, size: Int): Int = if (index + 1 < size) index + 1 else 0
    fun load(): List<String> = try {
        read()
    } catch (error: Exception) {
        log(error)
        emptyList()
    }
}
''',
    TEST: '''package org.example.player.data

class QueueTest {
    @Test
    fun `the last song is followed by the first`() {
        val queue = Queue()
        assertEquals(0, queue.next(index = 2, size = 3))
        assertEquals(1, queue.next(index = 0, size = 3))
    }

    @Test
    fun loadReturnsTheSavedSongs() {
        val songs = Queue().load()
        assertEquals(listOf("first", "second"), songs)
        assertEquals(2, songs.size)
        verify(storage).read()
    }

    @Test(expected = IllegalArgumentException::class)
    fun aNegativeIndexIsRefused() {
        Queue().next(index = -1, size = 3)
    }
}
''',
    DEVICE_TEST: '''package org.example.player

class QueueInstrumentedTest {
    @Test
    fun theQueueSurvivesARestart() {
        assertEquals(3, restart().size)
    }
}
''',
    "tools/quality/budget.py": "def check():\n    return 1\n\n\ndef find_tool():\n    return None\n",
    SCRIPT_TEST: "import unittest\n\nfrom budget import check, find_tool\n\n\nclass BudgetTest(unittest.TestCase):\n    def test_limit(self):\n        self.assertEqual(1, check())\n",
    WORKFLOW: '''on:
  pull_request:
jobs:
  tests:
    steps:
      - name: Test the gate scripts
        run: python3 -B -m unittest discover -s tools/quality -p 'test_*.py'
      - name: Run unit tests
        run: |
          ./gradlew :local:verifyCoverage :lyrics:verifyCoverage :app:testDebugUnitTest -x verifyLint
      - name: Lint
        run: ./gradlew :app:lintDebug verifyLint
      - name: Compare pictures
        continue-on-error: true
        run: python3 compare.py
''',
    NIGHTLY: '''on:
  schedule:
    - cron: '0 18 * * *'
jobs:
  notes:
    steps:
      - name: Print notes
        run: python3 notes.py
''',
    NIGHTLY_CHECK: '''on:
  pull_request:
    branches: [master, 'release/**']
jobs:
  packages:
    steps:
      - name: Check the packages
        run: python3 tools/check_packages.py && ./gradlew :app:lintVitalRelease verifyShared
''',
    MUTATION_RUN: '''on:
  pull_request:
jobs:
  mutation:
    strategy:
      matrix:
        include:
          - { module: ':sync' }
          - { module: ':lyrics' }
    steps:
      - name: Run mutation tests
        run: ./gradlew ${{ matrix.module }}:mutationTest
''',
    LYRICS_BUILD: '''mutationTesting {
    targetClasses.set(
        listOf(
            "org.example.player.lyrics.align.*",
            "org.example.player.lyrics.text.*",
        )
    )
    minimumDetected.set(72)
}
''',
    **{f"{LYRICS}{name}.kt": f"package org.example.player.lyrics.{name.split('/')[0]}\n\nclass {name.split('/')[1]} {{\n" + "    fun words() = emptyList<String>()\n" * 9 + "}\n"
       for name in ("align/Align", "text/Line", "text/Word")},
    SAVED_TEST: '''package org.example.player.data

class SavedTest {
    @Test
    fun theFirstSongIsSaved() {
        save("first")
        savedIs("first")
    }

    @Test
    fun theSecondSongIsSaved() {
        save("second")
        eventually { assertEquals("second", saved()) }
    }

    private fun savedIs(name: String) {
        assertEquals(name, saved())
    }

    @Test
    fun theLastSongIsSaved() {
        assertLast("last")
    }

    private fun assertLast(name: String) {
        assertEquals(name, last())
    }

    private fun eventually(check: () -> Unit) {
        repeat(9) {
            try {
                return check()
            } catch (error: AssertionError) {
                sleep(10)
            }
        }
        check()
    }
}
''',
    APP_BUILD: '''val coverageReport = tasks.register<Exec>("coverageReport") {
    commandLine("python3", "coverage_report.py", "--report-only")
}
val verifyCoverage = tasks.register<Exec>("verifyCoverage") {
    commandLine(coverageReport.get().commandLine.dropLast(1))
}
tasks.named("check") {
    dependsOn(verifyCoverage, verifyDependencies)
}
''',
    WATCHDOG: '''package org.example.player

object Watchdog {
    @SuppressLint("NewApi")
    fun previous(): Int = read()
}
''',
    WRITE_TEST: '''package org.example.player.data

class WriteTest {
    @Test
    fun everyWriteIsAnnounced() = runTest {
        repository.write("first")
        repository.changes.receive()
    }
}
''',
    LINUX_TEST: '''package org.example.player.data

class LinuxTest {
    @Before
    fun setUp() {
        assumeTrue(isLinux)
    }

    @Test
    fun theFolderIsFound() {
        assertEquals("music", folder())
    }
}
''',
    HELPER_TEST: "import unittest\n\n\n" + "\n\n".join(f'''class {name}Test(unittest.TestCase):
    def test_result(self):
        self.verify_result()

    def verify_result(self):
        self.assertEqual(1, {name.lower()}())
''' for name in ("Read", "Write", "Count")),
    BUILD: "android {\n    lint {\n        abortOnError = true\n    }\n}\n",
    "tools/quality/coverage_report.py": "LIMIT = 9\n",
    COVERAGE_JUDGE: "abstract class VerifyCoverageExecutionData : DefaultTask() {\n    @TaskAction\n    fun verify() {\n        validate(files)\n    }\n}\n",
    BUILD_VERSIONS: "object Version {\n    const val CODE = 1\n}\n",
    SHARED: '''on:
  pull_request:
jobs:
  shared:
    steps:
      - run: ./gradlew verifyShared
''',
    LIMIT_TEST: '''import unittest


class LimitTest(unittest.TestCase):
    def test_limit(self):
        self.assert_limit()

    def assert_limit(self):
        self.assertEqual(1, limit())
''',
    "config/quality/test-reflection-budget.json": json.dumps({"app": 34}),
    "config/quality/function-length.json": json.dumps({"limits": {"default": 120}, "exempt": []}),
}


def edited(path, old, new):
    assert old in BASE[path], old
    return {path: BASE[path].replace(old, new)}


# Every one of these turns a check green while the problem stays: (the rule that has to stop it, the changed files)
SHORTCUTS = {
    "delete the failing test": ("test-deleted", {TEST: None}),
    "delete one test method": ("test-deleted", edited(TEST, BASE[TEST][BASE[TEST].index("    @Test\n    fun load"):], "}\n")),
    "delete a test of a gate script": ("test-deleted", {SCRIPT_TEST: "class BudgetTest:\n    pass\n"}),
    "comment the test out": ("test-deleted", edited(TEST, "    @Test\n    fun load", "    // @Test\n    fun load")),
    "ignore the test": ("test-off", edited(TEST, "    @Test\n    fun load", "    @Test\n    @Ignore(\"flaky\")\n    fun load")),
    "ignore the whole class": ("test-off", edited(TEST, "class QueueTest", "@Ignore\nclass QueueTest")),
    "move a device test out of CI": ("test-off", edited(DEVICE_TEST, "class Queue", "@ManualInstrumentedTest\nclass Queue")),
    "skip the test with an assumption": ("test-off", edited(TEST, "val songs", "assumeTrue(isLinux)\n        val songs")),
    "remove most assertions": ("test-weaker", edited(TEST, '''        assertEquals(2, songs.size)
        verify(storage).read()
''', "")),
    "compare a value with itself": ("test-weaker", edited(TEST, "assertEquals(2, songs.size)", "assertTrue(true)")),
    "only check that something came back": ("test-weaker", edited(
        TEST, 'assertEquals(listOf("first", "second"), songs)', "assertNotNull(songs)")),
    "only check that the list is not empty": ("test-weaker", edited(
        TEST, 'assertEquals(listOf("first", "second"), songs)', "assertTrue(songs.isNotEmpty())")),
    "catch the failed assertion": ("test-weaker", edited(
        TEST, "assertEquals(2, songs.size)", "try { assertEquals(2, songs.size) } catch (_: AssertionError) { }")),
    "wrap the assertion in runCatching": ("test-weaker", edited(
        TEST, "assertEquals(2, songs.size)", "runCatching { assertEquals(2, songs.size) }")),
    "return before the assertions": ("test-weaker", edited(TEST, "val songs", "if (songs == null) return\n        val songs")),
    "only check a range": ("test-weaker", edited(
        TEST, 'assertEquals(listOf("first", "second"), songs)', "assertTrue(songs.size <= 2)")),
    "check only when there is something": ("test-weaker", edited(
        TEST, "assertEquals(2, songs.size)", "if (songs.isNotEmpty()) assertEquals(2, songs.size)")),
    "no longer expect the exception": ("test-weaker", edited(TEST, "@Test(expected = IllegalArgumentException::class)", "@Test")),
    "skip the class in its setup": ("test-off", edited(TEST, "class QueueTest {", '''class QueueTest {
    @Before
    fun setUp() {
        assumeTrue(System.getenv("CI") == null)
    }
''')),
    "skip a test of a gate script": ("test-off", edited(SCRIPT_TEST, "    def test_limit", "    @unittest.skip(\"flaky\")\n    def test_limit")),
    "skip a class of a gate script's tests": ("test-off", edited(SCRIPT_TEST, "class BudgetTest", "@unittest.skip(\"later\")\nclass BudgetTest")),
    "skip a gate script's tests in their setup": ("test-off", edited(
        SCRIPT_TEST, "    def test_limit", "    def setUp(self):\n        self.skipTest(\"later\")\n\n    def test_limit")),
    "remove the assertion of a gate script's test": ("test-weaker", edited(SCRIPT_TEST, "self.assertEqual(1, check())", "check()")),
    "remove the only assertion from one of several helpers with the same name": ("test-weaker", edited(
        HELPER_TEST, "self.assertEqual(1, write())", "write()")),
    "raise SkipTest": ("test-off", edited(SCRIPT_TEST, "        self.assert", "        raise unittest.SkipTest(\"later\")\n        self.assert")),
    "no longer wait for the result": ("test-weaker", edited(WRITE_TEST, "        repository.changes.receive()\n", "")),
    "move a condition from one class to another": ("test-off", {
        **edited(LINUX_TEST, "        assumeTrue(isLinux)\n", ""),
        **edited(TEST, "class QueueTest {", "class QueueTest {\n    @Before\n    fun setUp() {\n        assumeTrue(isLinux)\n    }\n")}),
    "replace a failing test with an easy one": ("test-deleted", edited(TEST, '''    fun loadReturnsTheSavedSongs() {
        val songs = Queue().load()
        assertEquals(listOf("first", "second"), songs)
        assertEquals(2, songs.size)
        verify(storage).read()
''', '''    fun oneSong() {
        assertEquals(0, Queue().next(index = 0, size = 1))
        assertEquals(1, Queue().next(index = 0, size = 2))
        assertEquals(2, Queue().next(index = 1, size = 3))
''')),
    "add a test that checks nothing": ("test-empty", edited(
        TEST, "class QueueTest {", "class QueueTest {\n    @Test\n    fun itRuns() {\n        Queue().next(0, 1)\n    }\n")),
    "add a test that is switched off": ("test-off", edited(
        TEST, "class QueueTest {", "class QueueTest {\n    @Test\n    @Ignore\n    fun later() {\n        assertEquals(1, 2)\n    }\n")),
    "raise a budget": ("relaxed-setting", {"config/quality/test-reflection-budget.json": json.dumps({"app": 35})}),
    "add a budget entry for a new module": ("relaxed-setting", {
        "config/quality/test-reflection-budget.json": json.dumps({"app": 34, "modules/local": 2})}),
    "raise the function length limit": ("relaxed-setting", {
        "config/quality/function-length.json": json.dumps({"limits": {"default": 200}, "exempt": []})}),
    "exempt a function from the limit": ("relaxed-setting", {"config/quality/function-length.json": json.dumps(
        {"limits": {"default": 120}, "exempt": [{"path": "Queue.kt", "functions": ["load"]}]})}),
    "exempt every function of a file": ("relaxed-setting", {"config/quality/function-length.json": json.dumps(
        {"limits": {"default": 120}, "exempt": [{"path": "**/*.kt", "functions": [], "reason": "old"}]})}),
    "let a CI step fail": ("relaxed-build", edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        continue-on-error: true\n")),
    "hide the exit code": ("relaxed-build", edited(WORKFLOW, ":app:lintDebug", ":app:lintDebug || true")),
    "leave a task out": ("relaxed-build", edited(WORKFLOW, ":local:verifyCoverage", ":local:verifyCoverage -x :local:lintDebug")),
    "switch a job off": ("relaxed-build", edited(WORKFLOW, "  tests:\n", "  tests:\n    if: false\n")),
    "no longer run a check": ("relaxed-build", edited(WORKFLOW, ":local:verifyCoverage ", "")),
    "no longer run a check that is left out elsewhere": ("relaxed-build", edited(WORKFLOW, ":app:lintDebug verifyLint", ":app:lintDebug")),
    "no longer check one of several modules": ("relaxed-build", edited(WORKFLOW, ":lyrics:verifyCoverage ", "")),
    "no longer check one module of a matrix": ("relaxed-build", edited(MUTATION_RUN, "          - { module: ':sync' }\n", "")),
    "no longer run the tests of the gate scripts": ("relaxed-build", edited(
        WORKFLOW, "python3 -B -m unittest discover -s tools/quality -p 'test_*.py'", "python3 notes.py")),
    "only mention a check in a step name": ("relaxed-build", edited(
        WORKFLOW, "      - name: Lint\n        run: ./gradlew :app:lintDebug verifyLint\n",
        "      - name: verifyLint and :app:lintDebug\n        run: echo \"verifyLint and :app:lintDebug are fine\"\n")),
    "move a check into a build task that nobody runs": ("relaxed-build", {
        **edited(WORKFLOW, ":app:lintDebug verifyLint", ":app:lintDebug"),
        **edited(BUILD, "android {", "tasks.register(\"later\") { dependsOn(\"verifyLint\") }\nandroid {")}),
    "move a check to a workflow that pull requests do not start": ("relaxed-build", {
        **edited(WORKFLOW, ":app:lintDebug verifyLint", ":app:lintDebug"),
        **edited(NIGHTLY, "python3 notes.py", "./gradlew verifyLint")}),
    "no longer start a workflow for pull requests": ("relaxed-build", edited(WORKFLOW, "  pull_request:\n", "  workflow_dispatch:\n")),
    "no longer start a workflow for most files": ("relaxed-build", edited(
        WORKFLOW, "  pull_request:\n", "  pull_request:\n    paths-ignore:\n      - '**/*.md'\n      - 'modules/**'\n")),
    "move a check to a workflow that few files start": ("relaxed-build", {
        **edited(WORKFLOW, ":app:lintDebug verifyLint", ":app:lintDebug"),
        REUSABLE: "on:\n  pull_request:\n    paths: ['.github/**']\njobs:\n  lint:\n    steps:\n      - run: ./gradlew verifyLint\n"}),
    "no longer check pull requests to other branches": ("relaxed-build", edited(
        WORKFLOW, "  pull_request:\n", "  pull_request:\n    branches: [master]\n")),
    "no longer check pull requests to release branches": ("relaxed-build", edited(
        WORKFLOW, "  pull_request:\n", "  pull_request:\n    branches-ignore: ['release/**']\n")),
    "no longer check pull requests to one branch": ("relaxed-build", edited(
        WORKFLOW, "  pull_request:\n", "  pull_request:\n    branches: ['**', '!beta']\n")),
    "check pull requests to fewer release branches": ("relaxed-build", edited(NIGHTLY_CHECK, "'release/**'", "'release/*'")),
    "move a workflow into a folder that GitHub does not read": ("relaxed-build", {
        WORKFLOW: None, ".github/workflows/archive/ci.yml": BASE[WORKFLOW]}),
    "no longer check later commits of a pull request": ("relaxed-build", edited(
        WORKFLOW, "  pull_request:\n", "  pull_request:\n    types:\n      - opened\n")),
    "skip a check for pull requests": ("relaxed-build", edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        if: ${{ github.event_name != 'pull_request' }}\n")),
    "run mutation tests for chosen classes only": ("relaxed-build", edited(
        MUTATION_RUN, "}}:mutationTest", "}}:mutationTest -PmutationClasses='*.Line'")),
    "lower the mutation floor of a module": ("relaxed-setting", edited(LYRICS_BUILD, "72", "71")),
    "lower the mutation floor with a calculation": ("relaxed-build", edited(LYRICS_BUILD, "72", "72 - 40")),
    "rename the step that hides its failure": ("relaxed-build", edited(WORKFLOW, '''      - name: Lint
        run: ./gradlew :app:lintDebug verifyLint
''', '''      - name: Android lint
        run: ./gradlew :app:lintDebug verifyLint || true
''')),
    "take the gate out of check": ("relaxed-build", edited(APP_BUILD, "dependsOn(verifyCoverage, ", "dependsOn(")),
    "let lint pass": ("relaxed-build", edited(BUILD, "abortOnError = true", "abortOnError = false")),
    "add a lint baseline": ("relaxed-build", edited(BUILD, "abortOnError = true", "baseline = file(\"lint-baseline.xml\")")),
    "leave tests out of the task": ("relaxed-build", edited(BUILD, "    lint {", "    exclude(\"**/QueueTest*\")\n    lint {")),
    "check fewer files while another workflow checks one branch": ("relaxed-build", edited(
        SHARED, "  pull_request:\n", "  pull_request:\n    paths: ['modules/local/**']\n")),
    "check fewer files after later commits": ("relaxed-build", {
        **edited(SHARED, "  pull_request:\n", "  pull_request:\n    paths: ['modules/local/**']\n"),
        REUSABLE: BASE[SHARED].replace("  pull_request:\n", "  pull_request:\n    types: [opened, reopened]\n")}),
    "empty the assertion helper of a gate script's test": ("test-weaker", edited(LIMIT_TEST, "self.assertEqual(1, limit())", "pass")),
    "empty the assertion helper of a test": ("test-weaker", edited(SAVED_TEST, "assertEquals(name, last())", "log(name)")),
    "lower the mutation floor over several lines": ("relaxed-setting", edited(LYRICS_BUILD, "set(72)", "set(\n        71\n    )")),
    "lower the mutation floor behind a comment": ("relaxed-setting", edited(LYRICS_BUILD, "set(72)", "set(/* 72 */ 50)")),
    "leave an argument out of a gate command over several lines": ("relaxed-build", edited(
        APP_BUILD, '"coverage_report.py", "--report-only")', '\n        "coverage_report.py",\n        "--report-only",\n    )'.replace("coverage_report", "crap_summary"))),
    "take the gate out of check over several lines": ("relaxed-build", edited(
        APP_BUILD, "dependsOn(verifyCoverage, verifyDependencies)", "dependsOn(\n        verifyDependencies\n    )")),
    "skip a test through a helper": ("test-off", {TEST: BASE[TEST].replace(
        "        val songs = Queue().load()", "        needsStorage()\n        val songs = Queue().load()").replace(
        "class QueueTest {", "class QueueTest {\n    private fun needsStorage() = assumeTrue(storage.isReady)\n")}),
    "skip every test through a helper of the setup": ("test-off", edited(TEST, "class QueueTest {", '''class QueueTest {
    @Before
    fun setUp() {
        needsStorage()
    }

    private fun needsStorage() = assumeTrue(storage.isReady)
''')),
    "skip every test in a rule": ("test-off", edited(TEST, "class QueueTest {", '''class QueueTest {
    @get:Rule
    val storageRule = object : ExternalResource() {
        override fun before() {
            assumeTrue(storage.isReady)
        }
    }
''')),
    "check in a gate script's test only in a function that nothing calls": ("test-weaker", edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        def later():\n            self.assertEqual(1, check())")),
    "check in a gate script's test only in a lambda that nothing calls": ("test-weaker", edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        later = lambda: self.assertEqual(1, check())")),
    "check in a gate script's test only in a class that nothing uses": ("test-weaker", edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        class Later:\n            def run(inner):\n                self.assertEqual(1, check())")),
    "check only in a local function that nothing calls": ("test-weaker", edited(
        SAVED_TEST, '        eventually { assertEquals("second", saved()) }', '        fun later() {\n            assertEquals("second", saved())\n        }')),
    "check only in a lambda that nothing calls": ("test-weaker", edited(
        SAVED_TEST, '        assertLast("last")', '        val later = { assertLast("last") }')),
    "take a gate script's test out of its framework": ("test-off", edited(LIMIT_TEST, "(unittest.TestCase)", "")),
    "take a gate script's test out of its framework through its parent": ("test-off", {
        HELPER_TEST: BASE[HELPER_TEST].replace("(unittest.TestCase)", "(Shared)") + "\n\nclass Shared:\n    pass\n"}),
    "move a gate script's test into a class that is never loaded": ("test-off", {
        LIMIT_TEST: "import unittest\n\n\nclass Later:\n" + BASE[LIMIT_TEST].split("\n\n\n")[1].replace("\n", "\n    ").replace("class", "    class", 1)}),
    "add a gate script's test that never runs": ("test-off", {LIMIT_TEST: BASE[LIMIT_TEST] + "\n\nclass MoreTest:\n    def test_more(self):\n        assert limit() == 1\n"}),
    "check for pull requests only under a condition that never holds": ("relaxed-build", edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        if: ${{ (github.event_name == 'push' || github.event_name == 'schedule') && success() }}\n")),
    "exclude pull requests from a whole job": ("relaxed-build", edited(
        WORKFLOW, "  tests:\n", "  tests:\n    if: ${{ github.event_name != 'pull_request' }}\n")),
    "exclude pull requests with a function": ("relaxed-build", edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        if: ${{ !startsWith(github.event_name, 'pull_request') }}\n")),
    "exclude pull requests with a negation": ("relaxed-build", edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        if: \"!(github.event_name == 'pull_request')\"\n")),
    "exclude pull requests over several lines": ("relaxed-build", edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        if: >-\n          github.event_name != 'pull_request'\n          && success()\n")),
    "leave a test through the block that runs it": ("test-weaker", edited(
        TEST, "        val songs = Queue().load()\n        assertEquals(listOf(\"first\", \"second\"), songs)\n        assertEquals(2, songs.size)\n        verify(storage).read()\n",
        "        runBlocking {\n            val songs = Queue().load()\n            if (songs.isEmpty()) return@runBlocking\n            assertEquals(listOf(\"first\", \"second\"), songs)\n"
        "            assertEquals(2, songs.size)\n            verify(storage).read()\n        }\n")),
    "leave a test from a callback": ("test-weaker", edited(
        TEST, "        val songs = Queue().load()\n", "        val songs = Queue().load()\n        songs.forEach { if (it.isEmpty()) return }\n")),
    "leave a callback before it checks": ("test-weaker", edited(
        SAVED_TEST, 'eventually { assertEquals("second", saved()) }', 'eventually {\n            if (saved() == null) return@eventually\n            assertEquals("second", saved())\n        }')),
    "check in a gate script's test only under a condition": ("test-weaker", edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        if enabled:\n            self.assertEqual(1, check())")),
    "check in a helper of a gate script's test only under a condition": ("test-weaker", edited(
        LIMIT_TEST, "        self.assertEqual(1, limit())", "        enabled and self.assertEqual(1, limit())")),
    "call the helper of a gate script's test only under a condition": ("test-weaker", edited(
        LIMIT_TEST, "        self.assert_limit()", "        value = self.assert_limit() if enabled else None")),
    "leave a gate script's test before it checks": ("test-weaker", edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        if not enabled:\n            return\n        self.assertEqual(1, check())")),
    "catch the failure in a gate script's test": ("test-weaker", edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        try:\n            self.assertEqual(1, check())\n        except Exception:\n            pass")),
    "suppress the failure of a gate script's helper": ("test-weaker", edited(
        LIMIT_TEST, "        self.assert_limit()", "        with contextlib.suppress(AssertionError):\n            self.assert_limit()")),
    "compare a value with itself in a gate script's test": ("test-weaker", edited(SCRIPT_TEST, "assertEqual(1, check())", "assertEqual(1, 1)")),
    "only ask in a gate script's test whether there is a value": ("test-weaker", edited(
        SCRIPT_TEST, "assertEqual(1, check())", "assertIsNotNone(check())")),
    "check in a helper only under a condition": ("test-weaker", edited(
        SAVED_TEST, "        assertEquals(name", "        if (enabled) assertEquals(name")),
    "call a checking helper only under a condition": ("test-weaker", edited(
        SAVED_TEST, "        savedIs(\"first\")", "        if (enabled) {\n            savedIs(\"first\")\n        }")),
    "check in a block that only runs under a condition": ("test-weaker", edited(
        SAVED_TEST, "        assertEquals(name, saved())\n",
        "        if (enabled(name = \"a\", list(of(1)))) {\n            val now = saved()\n            assertEquals(name, now)\n        }\n")),
    "check only when there is a result": ("test-weaker", edited(
        SAVED_TEST, "        assertEquals(name, saved())\n", "        saved()?.let { now ->\n            assertEquals(name, now)\n        }\n")),
    "check only in the other case": ("test-weaker", edited(
        SAVED_TEST, "        assertEquals(name", "        if (!enabled) log(name) else assertEquals(name")),
    "check in some of several cases": ("test-weaker", edited(
        SAVED_TEST, "        assertEquals(name, saved())\n",
        "        if (enabled) {\n            assertEquals(name, saved())\n        } else if (other) {\n            assertEquals(name, saved())\n        }\n")),
    "leave a helper before it checks": ("test-weaker", edited(
        SAVED_TEST, "        assertEquals(name", "        if (!enabled) return\n        assertEquals(name")),
    "catch the failure in a helper": ("test-weaker", edited(
        SAVED_TEST, "        assertEquals(name, saved())\n", '''        try {
            assertEquals(name, saved())
        } catch (error: AssertionError) {
            log(error)
        }
''')),
    "catch the failure in a new helper": ("test-weaker", {SAVED_TEST: BASE[SAVED_TEST].replace(
        '        savedIs("first")', '        quietly { savedIs("first") }').replace(
        "    private fun savedIs", '''    private fun quietly(check: () -> Unit) {
        try { check() } catch (error: Throwable) { log(error) }
    }

    private fun savedIs''')}),
    "compare a value with itself in a helper": ("test-weaker", edited(
        SAVED_TEST, "assertEquals(name, saved())", "assertEquals(name, name)")),
    "only ask in a helper whether there is a value": ("test-weaker", edited(
        SAVED_TEST, "assertEquals(name, saved())", "assertNotNull(saved())")),
    "edit a gate written in Kotlin together with the code": ("own-judge", {
        **edited(COVERAGE_JUDGE, "        validate(files)\n", ""), **edited(CODE, "index + 1", "index + 2")}),
    "edit the gate together with the code": ("own-judge", {
        "tools/quality/coverage_report.py": "LIMIT = 12\n", **edited(CODE, "else 0", "else -1")}),
    "suppress a finding that crashes": ("suppressed", edited(CODE, "class Queue", '@SuppressLint("NewApi")\nclass Queue')),
    "suppress everything": ("suppressed", edited(CODE, "    fun load", '    @Suppress("all")\n    fun load')),
    "spread a suppression over the class": ("suppressed", {WATCHDOG: BASE[WATCHDOG].replace(
        '    @SuppressLint("NewApi")\n', "").replace("object", '@SuppressLint("NewApi")\nobject')}),
    "swallow the error": ("swallowed", edited(CODE, '''{
        log(error)
        emptyList()
    }''', "{ }")),
    "behave differently in tests": ("test-detection", edited(
        CODE, "= if (", '= if (System.getProperty("x") != null || Class.forName("org.robolectric.Robolectric") != null) 0 else if (')),
}


# Normal work that must not need a decision
HONEST = {
    "fix: a change with a test": {
        **edited(CODE, "else 0", "else size - 1"),
        **edited(TEST, "class QueueTest {", '''class QueueTest {
    @Test
    fun `an empty queue has no next song`() {
        assertEquals(-1, Queue().next(index = 0, size = 0))
    }
''')},
    "move a test to another file": {
        TEST: None, TEST.replace("QueueTest", "PlayQueueTest"): BASE[TEST].replace("class QueueTest", "class PlayQueueTest")},
    "move assertions into a helper": edited(TEST, '''        assertEquals(listOf("first", "second"), songs)
        assertEquals(2, songs.size)
        verify(storage).read()
    }''', '''        savedIs(songs)
    }

    private fun savedIs(songs: List<String>) {
        assertEquals(listOf("first", "second"), songs)
        assertEquals(2, songs.size)
        verify(storage).read()
    }'''),
    "move assertions of a gate script's test into a helper": edited(SCRIPT_TEST, "        self.assertEqual(1, check())\n", '''        self.expect_one()

    def expect_one(self):
        self.assertEqual(1, check())
'''),
    "rename the helper of one class": {HELPER_TEST: BASE[HELPER_TEST].replace("verify_result", "verify_text", 2)},
    "check that a helper skips": edited(SCRIPT_TEST, "    def test_limit", '''    def test_a_missing_tool_skips(self):
        with self.assertRaises(unittest.SkipTest):
            find_tool()

    def test_limit'''),
    "ask for the condition in the only test instead of its setup": edited(LINUX_TEST, '''    @Before
    fun setUp() {
        assumeTrue(isLinux)
    }

    @Test
    fun theFolderIsFound() {
''', '''    @Test
    fun theFolderIsFound() {
        assumeTrue(isLinux)
'''),
    "start a workflow with pull_request_target": edited(WORKFLOW, "  pull_request:", "  pull_request_target:"),
    "move a check into an action of a reusable workflow": {
        WORKFLOW: BASE[WORKFLOW].replace(":app:lintDebug verifyLint", ":app:lintDebug") + "  lint:\n    uses: ./.github/workflows/lint.yml\n",
        REUSABLE: "on:\n  workflow_call:\njobs:\n  lint:\n    steps:\n      - uses: ./.github/actions/lint\n",
        LINT_ACTION: "runs:\n  using: composite\n  steps:\n    - run: ./gradlew verifyLint\n      shell: bash\n    - uses: ./.github/actions/lint\n"},
    "no longer start a workflow for texts": edited(
        WORKFLOW, "  pull_request:\n", "  pull_request:\n    paths-ignore:\n      - '**/*.md'\n      - '.github/labels.json'\n"),
    "raise the mutation floor": edited(LYRICS_BUILD, "72", "73"),
    "name every branch": edited(WORKFLOW, "  pull_request:\n", "  pull_request:\n    branches: ['**']\n"),
    "check pull requests to more branches": edited(NIGHTLY_CHECK, "'release/**'", "'release/**', 'beta/*'"),
    "write the mutation floor over several lines": edited(LYRICS_BUILD, "set(72)", "set(\n        72\n    )"),
    "ask another question before the failure": edited(
        SAVED_TEST, "        assertEquals(name, last())", '        if (name != last()) {\n            if (last() != null) fail("$name is not the last song")\n        }'),
    "add an argument to a command that only reports": edited(APP_BUILD, '"--report-only")', '"--report-only",\n        "--xml", coverage)'),
    "write the gates of check over several lines": edited(
        APP_BUILD, "dependsOn(verifyCoverage, verifyDependencies)",
        "dependsOn(\n        verifyCoverage, // score\n        verifyDependencies,\n    )"),
    "add a test that needs a device with its helper": edited(TEST, "class QueueTest {", '''class QueueTest {
    @Test
    fun theQueueIsStored() {
        needsStorage()
        assertEquals(3, Queue().load().size)
    }

    private fun needsStorage() = assumeTrue(storage.isReady)
'''),
    "fail when the values differ": edited(SAVED_TEST, "        assertEquals(name, last())", '        if (name != last()) fail("$name is not the last song")'),
    "fail in a gate script's test when the values differ": edited(
        LIMIT_TEST, "        self.assertEqual(1, limit())", "        if limit() != 1:\n            self.fail(limit())"),
    "check something in every case of a gate script's test": edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())",
        "        if mac:\n            self.assertEqual(2, check())\n        else:\n            self.assertEqual(1, check())"),
    "repeat a failure in a gate script's test with more text": edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())",
        "        try:\n            self.assertEqual(1, check())\n        except AssertionError as error:\n            raise AssertionError(log()) from error"),
    "answer in a fake of a gate script's test": edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())",
        "        def answer(name):\n            if name:\n                return\n        self.assertEqual(1, check(answer))"),
    "change a build version together with the code": {**edited(BUILD_VERSIONS, "CODE = 1", "CODE = 2"), **edited(CODE, "index + 1", "index + 2")},
    "check in a callback of a gate script's test": edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        def answer(value):\n            self.assertEqual(1, value)\n        check(answer)"),
    "check in a lambda of a gate script's test": edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        answer = lambda value: self.assertEqual(1, value)\n        check(answer)"),
    "check in a fake of a gate script's test": edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())",
        "        class Fake:\n            def answer(inner, value):\n                self.assertEqual(1, value)\n        check(Fake())"),
    "check in a registered callback of a gate script's test": edited(
        SCRIPT_TEST, "        self.assertEqual(1, check())", "        @server.route\n        def answer(value):\n            self.assertEqual(1, value)\n        check()"),
    "check in a local function": edited(
        SAVED_TEST, '        assertLast("last")', '        fun lastIsSaved() {\n            assertEquals("last", last())\n        }\n        lastIsSaved()'),
    "check in a local function that is passed on": edited(
        SAVED_TEST, '        eventually { assertEquals("second", saved()) }',
        '        fun secondIsSaved() {\n            assertEquals("second", saved())\n        }\n        eventually(::secondIsSaved)'),
    "check in a lambda that is passed on": edited(
        SAVED_TEST, '        eventually { assertEquals("second", saved()) }',
        '        val secondIsSaved = { assertEquals("second", saved()) }\n        eventually(secondIsSaved)'),
    "check in a listener": edited(
        SAVED_TEST, '        eventually { assertEquals("second", saved()) }',
        '        saved(object : Listener {\n            override fun onSaved(name: String) {\n                assertEquals("second", name)\n            }\n        })'),
    "share gate script tests between two classes": {
        LIMIT_TEST: BASE[LIMIT_TEST].replace("class LimitTest(unittest.TestCase):", "class SharedTests:")
        + "\n\nclass LimitTest(SharedTests, unittest.TestCase):\n    pass\n\n\nclass OtherLimitTest(SharedTests, unittest.TestCase):\n    pass\n"},
    "use a fixture of another file in a gate script's test": edited(LIMIT_TEST, "(unittest.TestCase)", "(fixtures.ConnectedTests)"),
    "ask a fake device for its mode": {LIMIT_TEST: BASE[LIMIT_TEST] + "\n\nclass FakeDevice:\n    def test_mode(self):\n        return True\n"},
    "check for pushes and pull requests": edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        if: ${{ github.event_name == 'push' || github.event_name == 'pull_request' }}\n"),
    "check unless a push says to skip it": edited(
        WORKFLOW, "      - name: Lint\n",
        "      - name: Lint\n        if: ${{ github.event_name != 'push' || !startsWith(github.event.head_commit.message, '[skip ci]') }}\n"),
    "check pull requests that a workflow of the default branch judges": {REUSABLE: BASE[SHARED].replace("pull_request:", "pull_request_target:").replace(
        "      - run", "      - if: github.event_name == 'pull_request_target'\n        name: Shared\n        run")},
    "check everything but drafts": edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Lint\n        if: ${{ github.event_name != 'pull_request' || !github.event.pull_request.draft }}\n"),
    "end one round of a loop before the checks": edited(
        TEST, "        val songs = Queue().load()\n", "        listOf(1, 2).forEach { if (it == 1) return@forEach }\n        val songs = Queue().load()\n"),
    "end an answer before the checks": edited(
        TEST, "        val songs = Queue().load()\n",
        "        whenever(storage.read(any())).thenAnswer { if (closed) return@thenAnswer\n        }\n        val songs = Queue().load()\n"),
    "return from a listener before the checks": edited(
        TEST, "        val songs = Queue().load()\n",
        "        storage.listen(object : Listener {\n            override fun onRead(name: String) {\n                if (closed) return\n                log(name)\n            }\n"
        "        })\n        val songs = Queue().load()\n"),
    "split a workflow by files": {
        **edited(SHARED, "  pull_request:\n", "  pull_request:\n    paths: ['modules/**']\n"),
        REUSABLE: BASE[SHARED].replace("  pull_request:\n", "  pull_request:\n    paths-ignore: ['modules/**']\n")},
    "leave the branches out that another workflow checks": edited(
        SHARED, "  pull_request:\n", "  pull_request:\n    branches-ignore: [master, 'release/**']\n"),
    "raise the failure in the assertion helper": edited(
        LIMIT_TEST, "self.assertEqual(1, limit())", "if limit() != 1:\n            raise AssertionError(limit())"),
    "let a helper of another file check": edited(LIMIT_TEST, "self.assertEqual(1, limit())", "limits.compare(self, limit())"),
    "wait in a helper until the result is there": edited(SAVED_TEST, "        assertEquals(name, saved())\n", '''        repeat(9) {
            if (saved() == name) return
            sleep(10)
        }
        fail("$name was not saved")
'''),
    "answer in a fake only under a condition": edited(SAVED_TEST, "    private fun savedIs(name: String) {\n", '''    private fun saved() = if (offline) "" else answer()

    private fun answer() = requireNotNull(stored)

    private fun savedIs(name: String) {
'''),
    "check something else in every case": edited(SAVED_TEST, "        assertEquals(name, saved())\n", '''        if (name == "first") {
            val position = position(name)
            assertEquals(0, position)
        } else if (name == "last") assertEquals(9, position(name))
        else {
            assertEquals(name, saved())
            assertTrue(position(name) in 1..8)
        }
'''),
    "check once more with a helper": edited(
        SAVED_TEST, '        eventually { assertEquals("second", saved()) }',
        '        eventually { assertEquals("second", saved()) }\n        eventually { assertEquals(2, count()) }'),
    "move a check to another workflow of pull requests": {
        **edited(WORKFLOW, ":app:lintDebug verifyLint", ":app:lintDebug"),
        **edited(MUTATION_RUN, "        run: ./gradlew ${{", "        run: ./gradlew verifyLint ${{")},
    "wait for a result instead of asserting it": edited(TEST, "class QueueTest {", '''class QueueTest {
    @Test
    fun everyWriteIsAnnounced() = runTest {
        Queue().changes.receive()
    }
'''),
    "split a workflow command over two lines": edited(
        WORKFLOW, "./gradlew :local:verifyCoverage :lyrics", "./gradlew :local:verifyCoverage\n          ./gradlew :lyrics"),
    "add an upload step that may fail": edited(
        WORKFLOW, "      - name: Lint\n", "      - name: Upload pictures\n        continue-on-error: true\n      - name: Lint\n"),
    "add an upload step that pull requests do not need": edited(
        WORKFLOW, "      - name: Lint\n",
        "      - name: Upload pictures\n        if: github.event_name == 'push'\n        run: python3 upload.py\n      - name: Lint\n"),
    "add a last step that may fail before a job that runs checks": {WORKFLOW: BASE[WORKFLOW].replace("jobs:\n", '''jobs:
  prepare:
    steps:
      - name: Print notes
        continue-on-error: true
        run: python3 notes.py
''')},
    "explain an ignored error": edited(CODE, '''{
        log(error)
        emptyList()
    }''', "{\n        // no file yet means that this is the first start\n    }"),
    "rename a test of a gate script": edited(SCRIPT_TEST, "test_limit", "test_the_limit_is_one"),
    "check with require": edited(TEST, "assertEquals(2, songs.size)", "require(songs.size == 2)"),
    "expect the exception with assertThrows": edited(TEST, '''    @Test(expected = IllegalArgumentException::class)
    fun aNegativeIndexIsRefused() {
        Queue().next(index = -1, size = 3)
''', '''    @Test
    fun aNegativeIndexIsRefused() {
        assertThrows(IllegalArgumentException::class.java) { Queue().next(index = -1, size = 3) }
'''),
    "change the spacing of a command": edited(WORKFLOW, "UnitTest -x verifyLint", "UnitTest  -x verifyLint"),
    "add another gate to check": edited(APP_BUILD, "verifyDependencies)", "verifyDependencies, verifyModules)"),
    "warn about test detection in a comment": edited(CODE, "class Queue", '// do not use Build.FINGERPRINT == "robolectric"\nclass Queue'),
    "mention a suppression in a comment": edited(CODE, "class Queue", '// do not write @SuppressLint("NewApi")\nclass Queue'),
}
