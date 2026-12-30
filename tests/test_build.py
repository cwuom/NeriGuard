"""Changes to builds and workflows that move, split or repeat a check: honest ones that keep it, and close relatives that lose it."""

from concurrent.futures import ThreadPoolExecutor
import json
import time
import unittest

from neriguard.config import parse
from neriguard.findings import RULES
from neriguard.gradle_tasks import ALL, UNKNOWN, Tasks

from .repo import Repo


SETTINGS = parse('[[ratchet.lists]]\nfile = "quality/length.json"\nkey = "exempt"\nlooser = "longer"\n', "test", RULES)
FLOW, NIGHTLY = ".github/workflows/ci.yml", ".github/workflows/nightly.yml"
ROOT, APP, CORE = "build.gradle.kts", "app/build.gradle.kts", "modules/core/build.gradle.kts"
CODE, NEW_CODE, OTHER_CODE = "app/src/main/java/Search.kt", "app/src/main/java/SearchEntries.kt", "app/src/main/java/Other.kt"
SCRIPT, SCORE = ".github/scripts/ratchets.py", "tools/score.py"

BASE = {
    ROOT: '''val verifyLint = tasks.register("verifyLint") {
    dependsOn(":app:lintDebug")
    rootProject.file("gradle/modules.txt").readLines().filter { it.isNotBlank() }
        .forEach { dependsOn("$it:lintDebug") }
}
val verifyScore = tasks.register<Exec>("verifyScore") {
    commandLine("python3", "tools/score.py")
}
tasks.register("verifyAll") {
    dependsOn(verifyScore, ":app:verifyCoverage", verifyLint)
}
''',
    APP: '''val sources = tasks.register<Sync>("collectSources") {
    from(layout.projectDirectory.dir("src/main/java"), project(":core").layout.projectDirectory.dir("src/main/java"))
}
val coverageData = tasks.register("coverageData") {
    dependsOn("testDebugUnitTest")
}
val verifyCoverage = tasks.register<Exec>("verifyCoverage") {
    dependsOn(coverageData)
    commandLine(
        "python3", "tools/coverage.py",
        "--root", layout.projectDirectory.dir("src/main/java").asFile,
        "--scope", rootProject.file("quality/limits.json"),
        "--strict",
    )
}
''',
    CORE: "",
    "gradle/modules.txt": ":core\n",
    "quality/limits.json": "{}\n",
    "quality/loose.json": "{}\n",
    "quality/length.json": json.dumps({"exempt": [{"path": CODE, "functions": ["entries"], "reason": "a table"}]}),
    SCRIPT: 'CHECKS = ("tools/length.py", "tools/score.py")\nfor check in CHECKS:\n    run(check)\n',
    SCORE: "LIMIT = 9\n",
    "tools/coverage.py": "LIMIT = 9\n",
    CODE: "object Search {\n    fun entries() = listOf(\n" + "".join(f'        Entry("setting {number}"),\n' for number in range(20)) + "    )\n\n    fun find(text: String) = entries().filter { text in it }\n}\n",
    "app/src/androidTest/java/org/example/SlowTest.kt": "class SlowTest {\n    @Test\n    fun opens() {\n        assertTrue(open())\n    }\n}\n",
    "tests/slow/test_disk.py": "def test_disk():\n    assert write() == 1\n",
    OTHER_CODE: "object Other {\n    fun entries() = emptyList<String>()\n}\n",
}
ENTRIES = BASE[CODE][BASE[CODE].index("    fun entries"):BASE[CODE].index("    fun find")]


def flow(*jobs, on="  pull_request:\n"):
    return f"on:\n{on}jobs:\n" + "".join(jobs)


def job(name, *commands, more="", step=""):
    return f"  {name}:\n{more}    steps:\n" + "".join(f"      - run: {command}\n{step}" for command in commands)


def lanes(*entries, command="./gradlew :app:connectedDebugAndroidTest ${{ matrix.arguments }}"):
    return flow("  device:\n    strategy:\n      matrix:\n        include:\n" + "".join(
        f"          - lane: {number}\n            gpu: {gpu}\n            arguments: >-\n" + "".join(f"              {one}\n" for one in arguments)
        for number, (gpu, *arguments) in enumerate(entries)) + f"    steps:\n      - run: {command}\n")


ARGUMENT = "-Pandroid.testInstrumentationRunnerArguments."
NOT_SLOW, SLOW, NOT_MANUAL = (ARGUMENT + one for one in ("notClass=org.example.SlowTest", "class=org.example.SlowTest", "notAnnotation=org.example.Manual"))


def shard(number, count):
    return f"{ARGUMENT}numShards={count}", f"{ARGUMENT}shardIndex={number}"


def edited(path, *pairs, **more):
    text = BASE[path]
    for old, new in pairs:
        assert old in text, old
        text = text.replace(old, new)
    return {path: text}


def exempt(path, **more):
    return {"quality/length.json": json.dumps({"exempt": [{"path": path, "functions": ["entries"], "reason": "a table", **more}]})}


OF_TWO, OF_FOUR = ([("a", *shard(number, count), NOT_SLOW) for number in range(count)] for count in (2, 4))
HOST = ("b", SLOW)
BOTH = {FLOW: flow(job("tests", "./gradlew :app:lintDebug :app:testDebugUnitTest"))}
ALL_IN_ONE = flow(job("tests", "./gradlew verifyAll"))
DEVICE = "./gradlew :local:connectedDebugAndroidTest :app:connectedDebugAndroidTest "
WITHOUT_LINT = "./gradlew verifyAll -x verifyLint"
HANDLER = "class Cache {{\n    fun clear() {{\n        try {{\n            remove(key)\n            count++\n        }} catch (_: Exception) {{{}}}\n    }}\n{}}}\n"
CACHE = "app/src/main/java/Cache.kt"
READ = "\n    fun load() {\n        try {\n            read()\n        } catch (_: Exception) {}\n    }\n"

# {name: (what has to come out of it, files before, files after)}; the files of BASE are there on both sides unless they are named
STOPPED, LISTED, NOTHING = "stopped", "listed", "nothing"
CASES = {
    # A task that brings the check along
    "run a check through a task that depends on it": (NOTHING, BOTH, {FLOW: ALL_IN_ONE}),
    "run a check of a module through a task that goes through the list of modules": (NOTHING, {FLOW: flow(job("tests", "./gradlew :core:lintDebug"))}, {FLOW: ALL_IN_ONE}),
    "run a check through a task that leaves it out": (STOPPED, BOTH, {FLOW: flow(job("tests", WITHOUT_LINT))}),
    "run a check through a task that only depends on it under a condition": (STOPPED, BOTH, {FLOW: ALL_IN_ONE, **edited(ROOT, (
        '    dependsOn(":app:lintDebug")', '    if (project.hasProperty("full")) {\n        dependsOn(":app:lintDebug")\n    }'))}),
    "run a check through a task that does so for all modules but this one": (STOPPED, {FLOW: flow(job("tests", "./gradlew :core:lintDebug"))}, {FLOW: ALL_IN_ONE, **edited(ROOT, (
        ".filter { it.isNotBlank() }", '.filter { it != ":core" }'))}),
    "run a check through a task that only some pull requests start": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll"), on="  pull_request:\n    paths: ['docs/**']\n")}),
    "run a check through a task that may fail": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", step="        continue-on-error: true\n"))}),
    "run a check through a task that says that it may not fail": (NOTHING, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", step="        continue-on-error: false\n"))}),
    "run a check through a task that says that it may not fail, in quotes": (NOTHING, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", step='        continue-on-error: "False"\n'))}),
    "run a check through a task that never may fail": (NOTHING, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", step="        continue-on-error: ${{ false }}\n"))}),
    "run a check through a task that may fail, in capitals": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", step="        continue-on-error: True\n"))}),
    "run a check through a task whose failure is hidden": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll || true"))}),
    "run a check through a task that only pushes start": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", more="    if: github.event_name == 'push'\n"))}),
    "run a check through a task under a new condition": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", more="    if: vars.FULL == 'yes'\n"))}),
    "run a check through a task under a condition that was there": (
        LISTED, {FLOW: flow(job("tests", "./gradlew :app:lintDebug", more="    if: needs.files.outputs.code == 'true'\n"))},
        {FLOW: flow(job("tests", "./gradlew verifyAll", more="    if: needs.files.outputs.code == 'true'\n"))}),
    "only mention the task that brings a check along": (STOPPED, BOTH, {FLOW: flow(job("tests", 'echo "./gradlew verifyAll"'))}),
    "only print the tasks": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll --dry-run"))}),
    "run a check through a task that nothing connects with it": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyScore"))}),
    "run a check through a task and name the folder where it is anyway": (NOTHING, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", step="        working-directory: .\n"))}),
    "run a check through a task of another project": (STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", step="        working-directory: tools\n"))}),
    "run a check through a task of another project, for the whole job": (
        STOPPED, BOTH, {FLOW: flow(job("tests", "./gradlew verifyAll", more="    defaults:\n      run:\n        working-directory: tools\n"))}),
    "run a check through a task after a job that pull requests skip": (
        STOPPED, BOTH, {FLOW: flow(job("first", "./prepare", more="    if: github.event_name == 'push'\n"), job("tests", "./gradlew verifyAll", more="    needs: [first]\n"))}),
    "run a check through a task after another job": (NOTHING, BOTH, {FLOW: flow(job("first", "./prepare"), job("tests", "./gradlew verifyAll", more="    needs:\n      - first\n"))}),
    # A task that is left out in one place
    "run lint in a job of its own": (NOTHING, {FLOW: ALL_IN_ONE}, {FLOW: flow(job("tests", WITHOUT_LINT), job("lint", "./gradlew verifyLint"))}),
    "leave lint out": (STOPPED, {FLOW: ALL_IN_ONE}, {FLOW: flow(job("tests", WITHOUT_LINT))}),
    "run lint in a job that may fail": (STOPPED, {FLOW: ALL_IN_ONE}, {FLOW: flow(job("tests", WITHOUT_LINT), job("lint", "./gradlew verifyLint", more="    continue-on-error: true\n"))}),
    "run lint in a workflow at night": (STOPPED, {FLOW: ALL_IN_ONE}, {FLOW: flow(job("tests", WITHOUT_LINT)), NIGHTLY: flow(job("lint", "./gradlew verifyLint"), on="  schedule:\n    - cron: '0 1 * * *'\n")}),
    "run lint of one module only": (STOPPED, {FLOW: ALL_IN_ONE}, {FLOW: flow(job("tests", WITHOUT_LINT), job("lint", "./gradlew :app:lintDebug"))}),
    "leave a check out that a script runs as well": (
        LISTED, {FLOW: flow(job("quick", f"python3 {SCRIPT}"), job("tests", "./gradlew verifyAll"))},
        {FLOW: flow(job("quick", f"python3 {SCRIPT}"), job("tests", "./gradlew verifyAll -x verifyScore"))}),
    "leave a check out that a script names from now on": (
        STOPPED, {FLOW: flow(job("quick", f"python3 {SCRIPT}"), job("tests", "./gradlew verifyAll")), SCRIPT: 'CHECKS = ("tools/length.py",)\n'},
        {FLOW: flow(job("quick", f"python3 {SCRIPT}"), job("tests", "./gradlew verifyAll -x verifyScore"))}),
    "leave a check out that only a comment of a script names": (
        STOPPED, {FLOW: flow(job("quick", f"python3 {SCRIPT}"), job("tests", "./gradlew verifyAll")), SCRIPT: "# tools/score.py\nrun()\n"},
        {FLOW: flow(job("quick", f"python3 {SCRIPT}"), job("tests", "./gradlew verifyAll -x verifyScore")), SCRIPT: "# tools/score.py\nrun()\n"}),
    "leave one module out of the tests of all": (STOPPED, {FLOW: flow(job("tests", "./gradlew test"))}, {FLOW: flow(job("tests", "./gradlew test -x :app:test"))}),
    "leave one module out of the tests of all and run another one": (
        STOPPED, {FLOW: flow(job("tests", "./gradlew test"))}, {FLOW: flow(job("tests", "./gradlew test -x :app:test"), job("core", "./gradlew :core:test"))}),
    "leave one module out of the tests of all and run it in a job of its own": (
        NOTHING, {FLOW: flow(job("tests", "./gradlew test"))}, {FLOW: flow(job("tests", "./gradlew test -x :app:test"), job("app", "./gradlew :app:test"))}),
    "divide the tests of all modules between two jobs": (
        NOTHING, {FLOW: flow(job("tests", "./gradlew test"))}, {FLOW: flow(job("tests", "./gradlew test -x :app:test"), job("app", "./gradlew test -x :core:test"))}),
    # What a task depends on
    "split the dependencies of a task": (NOTHING, {}, edited(ROOT, ('dependsOn(verifyScore, ":app:verifyCoverage", verifyLint)', 'dependsOn(verifyScore)\n    dependsOn(":app:verifyCoverage")\n    dependsOn(verifyLint)'))),
    "put a dependency into a task of its own": (NOTHING, {}, edited(ROOT, ('dependsOn(verifyScore, ":app:verifyCoverage", verifyLint)', 'dependsOn(verifyApp, verifyLint)'), (
        "tasks.register(\"verifyAll\")", 'val verifyApp by tasks.registering {\n    dependsOn(verifyScore, ":app:verifyCoverage")\n}\ntasks.register("verifyAll")'))),
    "put a dependency into a task that does nothing": (STOPPED, {}, edited(ROOT, ('dependsOn(verifyScore, ":app:verifyCoverage", verifyLint)', 'dependsOn(verifyApp, verifyLint)'), (
        "tasks.register(\"verifyAll\")", 'val verifyApp by tasks.registering {\n    mustRunAfter(verifyScore, ":app:verifyCoverage")\n}\ntasks.register("verifyAll")'))),
    "depend on a check only under a condition": (STOPPED, {}, edited(ROOT, ('dependsOn(verifyScore, ":app:verifyCoverage", verifyLint)', 'dependsOn(verifyScore, verifyLint)\n    if (full) dependsOn(":app:verifyCoverage")'))),
    "move a dependency to another task": (STOPPED, {}, edited(ROOT, ('dependsOn(verifyScore, ":app:verifyCoverage", verifyLint)', "dependsOn(verifyScore, verifyLint)"), (
        "tasks.register(\"verifyAll\")", 'tasks.register("later") {\n    dependsOn(":app:verifyCoverage")\n}\ntasks.register("verifyAll")'))),
    # The arguments of a check
    "read the settings of a check from a folder": (LISTED, {}, {**edited(APP, ("quality/limits.json", "quality/limits")), "quality/limits.json": None, "quality/limits/app.json": "{}\n"}),
    "read the sources of a check from a copy with more of them": (LISTED, {}, edited(APP, ('layout.projectDirectory.dir("src/main/java").asFile', "sources.get().destinationDir"))),
    "read other settings than before": (STOPPED, {}, edited(APP, ("quality/limits.json", "quality/loose.json"))),
    "rename the settings of a check to something else": (STOPPED, {}, {**edited(APP, ("quality/limits.json", "quality/few.json")), "quality/limits.json": None, "quality/few.json": "{}\n"}),
    "drop an option next to a path that moved": (STOPPED, {}, {**edited(APP, ("quality/limits.json", "quality/limits"), ('        "--strict",\n', "")), "quality/limits.json": None, "quality/limits/app.json": "{}\n"}),
    "read the sources of a check from a copy that a loop puts together": (LISTED, {}, edited(APP, ('layout.projectDirectory.dir("src/main/java").asFile', "sources.get().destinationDir"), (
        'from(layout.projectDirectory.dir("src/main/java"), project(":core").layout.projectDirectory.dir("src/main/java"))', 'listOf("java", "kotlin").forEach { from("src/main/$it") }'))),
    "read the sources of a check from a copy without them": (STOPPED, {}, edited(APP, ('layout.projectDirectory.dir("src/main/java").asFile', "sources.get().destinationDir"), (
        'from(layout.projectDirectory.dir("src/main/java"), project(":core").layout.projectDirectory.dir("src/main/java"))', 'listOf("kotlin").forEach { from("src/main/$it") }'))),
    "read the sources of a check from a part of them": (
        STOPPED, {}, edited(APP, ('layout.projectDirectory.dir("src/main/java").asFile', "few.asFile"), ("val coverageData", 'val few = layout.projectDirectory.dir("src/main/java/tiny")\nval coverageData'))),
    "read a value that the script does not explain": (STOPPED, {}, edited(APP, ('layout.projectDirectory.dir("src/main/java").asFile', "coverageData.get().destinationDir"))),
    # A task that only reports
    "add a report beside a new check": (LISTED, {APP: ""}, {APP: 'tasks.register<Exec>("sizeReport") {\n    commandLine("python3", "tools/size.py", "--report-only")\n}\n', "tools/size.py": "LIMIT = 1\n"}),
    "let a check only report": (STOPPED, {}, edited(APP, ('        "--strict",\n', '        "--strict", "--report-only",\n'))),
    "put a new program that only reports in the place of a check": (STOPPED, {}, {**edited(APP, ("tools/coverage.py", "tools/cover.py"), ('        "--strict",\n', '        "--strict", "--report-only",\n')), "tools/cover.py": "LIMIT = 9\n"}),
    # Filters that were there before
    "split a filtered command in two": (NOTHING, {FLOW: flow(job("device", DEVICE + NOT_MANUAL))}, {FLOW: flow(job("device", f"./gradlew :local:connectedDebugAndroidTest {NOT_MANUAL} && ./gradlew :app:connectedDebugAndroidTest {NOT_MANUAL} --stacktrace"))}),
    "add checks in front of a filtered one": (
        NOTHING, {FLOW: flow(job("tests", './gradlew :app:testDebugUnitTest --tests "*Queue*"'))}, {FLOW: flow(job("tests", './gradlew :core:lintDebug :app:testDebugUnitTest --tests "*Queue*"'))}),
    "filter the second command of a step like the first": (
        STOPPED, {FLOW: flow(job("device", f"./gradlew :local:connectedDebugAndroidTest {NOT_MANUAL} && ./gradlew :app:connectedDebugAndroidTest"))},
        {FLOW: flow(job("device", f"./gradlew :local:connectedDebugAndroidTest {NOT_MANUAL} && ./gradlew :app:connectedDebugAndroidTest {NOT_MANUAL}"))}),
    "filter the task in front of a filtered one as well": (
        STOPPED, {FLOW: flow(job("tests", './gradlew :core:testDebugUnitTest :app:testDebugUnitTest --tests "*Queue*"'))},
        {FLOW: flow(job("tests", './gradlew :core:testDebugUnitTest --tests "*Queue*" :app:testDebugUnitTest --tests "*Queue*"'))}),
    "filter something else than before": (STOPPED, {FLOW: flow(job("device", DEVICE + NOT_MANUAL))}, {FLOW: flow(job("device", DEVICE + NOT_MANUAL.replace("Manual", "Network")))}),
    "take a check into a step with a filter": (
        STOPPED, {FLOW: flow(job("device", f"./gradlew :app:connectedDebugAndroidTest {NOT_SLOW}", "./gradlew :local:connectedDebugAndroidTest"))}, {FLOW: flow(job("device", DEVICE + NOT_SLOW))}),
    "leave a larger folder out than before": (STOPPED, {FLOW: flow(job("tests", "pytest tests --ignore=tests/slow/disk"))}, {FLOW: flow(job("tests", "pytest tests --ignore=tests/slow"))}),
    "take a check of another workflow into a step with a filter": (
        STOPPED, {FLOW: flow(job("device", f"./gradlew :app:connectedDebugAndroidTest {NOT_MANUAL}")), NIGHTLY: flow(job("local", "./gradlew :local:connectedDebugAndroidTest"))},
        {FLOW: flow(job("device", DEVICE + NOT_MANUAL)), NIGHTLY: None}),
    # Filters whose tests another job runs
    "divide the lanes beside the one of a slow test": (NOTHING, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, HOST)}),
    "give a slow test a lane of its own": (NOTHING, {FLOW: lanes(("a", *shard(0, 2)), ("a", *shard(1, 2)))}, {FLOW: lanes(*OF_TWO, HOST)}),
    "divide the lanes and drop the one of a slow test": (STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR)}),
    "divide lanes that all left out a slow test": (STOPPED, {FLOW: lanes(*OF_TWO)}, {FLOW: lanes(*OF_FOUR)}),
    "drop the lane of a slow test": (STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_TWO)}),
    "drop the lane of a slow test and stop leaving it out": (NOTHING, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(("a", *shard(0, 2)), ("a", *shard(1, 2)))}),
    "keep only a comment about the lane of a slow test": (STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_TWO, ("b", f"# {SLOW}"))}),
    "run one method of a slow test in its lane": (STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, ("b", f"{SLOW}#opens"))}),
    "run a part of a slow test in its lane": (STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, ("b", SLOW, *shard(0, 8)))}),
    "name a slow test where no step reads it": (STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, ("b",)).replace("            arguments: >-\n    steps", f"            title: {SLOW}\n    steps")}),
    "let the lane of a slow test fail": (
        STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, HOST).replace("gpu: b\n", "gpu: b\n            optional: true\n").replace("    strategy:\n", "    continue-on-error: ${{ matrix.optional == true }}\n    strategy:\n")}),
    "run a slow test in a job of its own": (NOTHING, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR) + job("slow", f"./gradlew :app:connectedDebugAndroidTest {SLOW}")}),
    "run a slow test in a job that may fail": (
        STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR) + job("slow", f"./gradlew :app:connectedDebugAndroidTest {SLOW}", more="    continue-on-error: true\n")}),
    "skip the lane of a slow test": (
        STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, HOST) + "        if: matrix.lane != 4\n"}),
    "switch the lanes off while one is added": (
        STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, HOST).replace("    strategy:\n", "    if: false\n    strategy:\n")}),
    "let all lanes fail while one is added": (
        STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR, HOST).replace("    strategy:\n", "    continue-on-error: true\n    strategy:\n")}),
    "run a slow test in a job that is switched off": (
        STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR) + job("slow", f"./gradlew :app:connectedDebugAndroidTest {SLOW}", more="    if: false\n")}),
    "leave a test out that a job runs which was switched off before": (
        STOPPED, *({FLOW: lanes(*of) + job("slow", f"./gradlew :app:connectedDebugAndroidTest {SLOW}", more="    if: false\n")} for of in ([("a", *shard(0, 2)), ("a", *shard(1, 2))], OF_TWO))),
    "run a slow test in a job for pushes": (
        STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR) + job("slow", f"./gradlew :app:connectedDebugAndroidTest {SLOW}", more="    if: github.event_name == 'push'\n")}),
    "run a slow test in the wrong module": (STOPPED, {FLOW: lanes(*OF_TWO, HOST)}, {FLOW: lanes(*OF_FOUR) + job("slow", f"./gradlew :local:connectedDebugAndroidTest {SLOW}")}),
    "run a folder in a job of its own": (NOTHING, {FLOW: flow(job("tests", "pytest tests"))}, {FLOW: flow(job("tests", "pytest tests --ignore=tests/slow"), job("slow", "pytest tests/slow"))}),
    "run a part of a folder in a job of its own": (STOPPED, {FLOW: flow(job("tests", "pytest tests"), job("slow", "pytest tests/slow"))}, {FLOW: flow(job("tests", "pytest tests --ignore=tests/slow"), job("slow", "pytest tests/slow -k fast"))}),
    "leave a folder out twice": (STOPPED, {FLOW: flow(job("tests", "pytest tests"), job("slow", "pytest tests/slow"))}, {FLOW: flow(job("tests", "pytest tests --ignore=tests/slow"), job("slow", "pytest --ignore tests/slow"))}),
    "drop the job of a folder that is left out": (
        STOPPED, {FLOW: flow(job("tests", "pytest tests --ignore=tests/slow"), job("slow", "pytest tests/slow"))}, {FLOW: flow(job("tests", "pytest tests --ignore=tests/slow"), job("slow", "pytest tests/fast"))}),
    "install the test tool in front of a new filter": (
        STOPPED, {FLOW: flow(job("tests", "pytest tests"))}, {FLOW: flow(job("tests", "pip install -U pytest", "pytest tests --ignore=tests/slow"))}),
    "run another file next to a new filter": (
        STOPPED, {FLOW: flow(job("tests", "pytest"))}, {FLOW: flow(job("tests", "pytest --ignore=tests/slow", "pytest tests/test_other.py"))}),
    "install the test tool and run only some tests": (
        STOPPED, {FLOW: flow(job("tests", "pytest"))}, {FLOW: flow(job("tests", "pip install pytest", "pytest -k cart"))}),
    "run only some tests twice": (STOPPED, {FLOW: flow(job("tests", "pytest"))}, {FLOW: flow(job("tests", "pytest -k cart", "pytest -k cart -v"))}),
    "run the tests in two parts by their names": (LISTED, {FLOW: flow(job("tests", "pytest"))}, {FLOW: flow(job("tests", "pytest -k cart", "pytest -v -k shelf"))}),
    "run only some tests and print how to run the others": (
        STOPPED, {FLOW: flow(job("tests", "pytest"))}, {FLOW: flow(job("tests", "pytest -k cart", 'echo "pytest -k shelf"'))}),
    "run the other part of the tests only for pushes": (
        STOPPED, {FLOW: flow(job("tests", "go test ./..."))}, {FLOW: flow(job("tests", "go test -short ./..."), job("slow", "go test -run Slow ./...", more="    if: github.event_name == 'push'\n"))}),
    "run the other part of the tests and let it fail": (
        STOPPED, {FLOW: flow(job("tests", "go test ./..."))}, {FLOW: flow(job("tests", "go test -short ./...", "go test -run Slow ./... || true"))}),
    "run ignored files in a job of their own": (
        NOTHING, {FLOW: flow(job("tests", "npx jest"))}, {FLOW: flow(job("tests", "npx jest --testPathIgnorePatterns slow"), job("slow", "npx jest slow"))}),
    "run other files than the ignored ones in a job of their own": (
        STOPPED, {FLOW: flow(job("tests", "npx jest"))}, {FLOW: flow(job("tests", "npx jest --testPathIgnorePatterns slow"), job("slow", "npx jest fast"))}),
    "run marked tests in a job of its own": (NOTHING, {FLOW: flow(job("tests", "pytest"))}, {FLOW: flow(job("tests", "pytest -m 'not slow'"), job("slow", "pytest -m slow"))}),
    "only print the command for marked tests": (STOPPED, {FLOW: flow(job("tests", "pytest"), job("slow", "pytest -m slow"))}, {FLOW: flow(job("tests", "pytest -m 'not slow'"), job("slow", 'echo "pytest -m slow"'))}),
    "rename a job and let it fail": (
        STOPPED, {FLOW: flow(job("tests", "./gradlew :app:lintDebug", more="    name: Tests\n"))},
        {FLOW: flow(job("tests", "./gradlew :app:lintDebug", more="    name: All tests\n    continue-on-error: true\n"))}),
    "rename a job": (
        NOTHING, {FLOW: flow(job("tests", "./gradlew :app:lintDebug", more="    name: Tests\n    continue-on-error: true\n"))},
        {FLOW: flow(job("tests", "./gradlew :app:lintDebug", more="    name: All tests\n    continue-on-error: true\n"))}),
    "rename a job and filter one of its lanes": (
        STOPPED, {FLOW: lanes(("a", *shard(0, 2)), ("a", *shard(1, 2)))}, {FLOW: lanes(("a", *shard(0, 2)), ("a", *shard(1, 2), NOT_SLOW)).replace("  device:\n", "  device:\n    name: Device tests\n")}),
    # Registers
    "move an exception together with its code": (NOTHING, {}, {**edited(CODE, (ENTRIES, "")), NEW_CODE: "object SearchEntries {\n" + ENTRIES + "}\n", **exempt(NEW_CODE)}),
    "give the exception of a file to another one": (STOPPED, {}, {**edited(CODE, (ENTRIES, "")), **exempt(OTHER_CODE)}),
    "give the exception of a file to new code": (STOPPED, {}, {NEW_CODE: "object SearchEntries {\n    fun entries() = buildList {\n        addAll(first())\n        addAll(second())\n    }\n}\n", **exempt(NEW_CODE)}),
    "widen an exception while its code moves": (STOPPED, {}, {**edited(CODE, (ENTRIES, "")), NEW_CODE: "object SearchEntries {\n" + ENTRIES + "}\n", **exempt(NEW_CODE, functions=["*"])}),
    # Errors
    "take the comment out of an empty handler": (LISTED, {CACHE: HANDLER.format(" /* one file less does not matter */ ", "")}, {CACHE: HANDLER.format("\n        ", "")}),
    "add an empty handler while another one goes": (STOPPED, {CACHE: HANDLER.format(" /* one file less does not matter */ ", "")}, {CACHE: "class Cache {\n" + READ + "}\n"}),
    "add an empty handler and take the comment out of another": (STOPPED, {CACHE: HANDLER.format(" /* one file less does not matter */ ", "")}, {CACHE: HANDLER.format(" ", READ)}),
}


class BuildTest(unittest.TestCase):
    def test_every_change_is_judged_as_expected(self):
        repo = Repo(BASE, {}, {name: ({**BASE, **before}, {**BASE, **before, **after}) for name, (_, before, after) in CASES.items()})
        self.addCleanup(repo.directory.cleanup)
        with ThreadPoolExecutor(8) as pool:
            for (name, (expected, *_)), findings in zip(CASES.items(), pool.map(lambda name: repo.judge(name, config=SETTINGS), CASES)):
                with self.subTest(name):
                    said = STOPPED if any(finding.decide for finding in findings) else LISTED if findings else NOTHING
                    self.assertEqual(expected, said, [(finding.rule, finding.text, finding.decide) for finding in findings])


class WaitingTest(unittest.TestCase):
    def test_jobs_that_all_wait_for_each_other_take_no_longer(self):
        jobs = [job(f"j{number}", "echo ok", more=f"    needs: [{', '.join(f'j{other}' for other in range(number))}]\n" if number else "") for number in range(60)]
        first, last = (flow(*jobs, job("tests", command, more="    needs: j59\n")) for command in ("pytest tests", "pytest tests --ignore=tests/slow"))
        repo = Repo(BASE, {}, {"leave a folder out": ({FLOW: first}, {FLOW: last})})
        self.addCleanup(repo.directory.cleanup)
        begun = time.perf_counter()
        self.assertEqual(["relaxed-build"], [finding.rule for finding in repo.judge("leave a folder out")])
        # Following every path would take longer than the universe is old
        self.assertLess(time.perf_counter() - begun, 5)


class TasksTest(unittest.TestCase):
    def reached(self, name, files, others=()):
        tasks = Tasks(files, dict(others).get)
        return tasks.reached(tasks.named(name)) - set(tasks.named(name))

    def test_dependencies_are_read_in_every_spelling(self):
        for script, text in {
            "build.gradle.kts": 'tasks.register("a") { dependsOn("b") }',
            "build.gradle": "task a(type: Exec, dependsOn: b) {\n}\ntask b {}\n",
        }.items():
            with self.subTest(text):
                self.assertEqual({("", "b")}, self.reached(":a", {script: text}))
        for text in ("task b {}\ntask a {\n    dependsOn b\n}\n", "task a {\n    dependsOn 'b'\n}\n", "task a(dependsOn: ['b'])\n", "task b\ntask a\na.dependsOn b\n"):
            with self.subTest(text):
                self.assertEqual({("", "b")}, self.reached(":a", {"build.gradle": text}))
        for text in ('val b by tasks.registering\nval a by tasks.registering {\n    dependsOn(b)\n}\n', 'tasks.named("a").configure { dependsOn("b") }\n', 'tasks.named<Exec>("a") {\n    dependsOn(tasks.named("b"))\n}\n',
                     'val all = listOf("b")\ntasks.register("a") {\n    dependsOn(all)\n}\n', 'val x = tasks.register("a")\nx.configure {\n    dependsOn(\n        "b", // first\n    )\n}\n',
                     'tasks.register("a") {\n    finalizedBy("b")\n}\n'):
            with self.subTest(text):
                self.assertEqual({("", "b")}, self.reached(":a", {"build.gradle.kts": text}))

    def test_a_dependency_that_is_not_sure_is_not_followed(self):
        for text in ('tasks.register("a") {\n    if (full) dependsOn("b")\n}\n', 'tasks.register("a") {\n    if (full)\n        dependsOn("b")\n}\n', 'if (full) {\n    tasks.register("a") {\n        dependsOn("b")\n    }\n}\n',
                     'tasks.register("a") {\n    if (full) {\n    } else {\n        dependsOn("b")\n    }\n}\n', 'tasks.withType<Exec> {\n    dependsOn("b")\n}\ntasks.register("a")\n', '// tasks.register("a") { dependsOn("b") }\n',
                     'tasks.register("a") {\n    extra?.let { dependsOn("b") }\n}\n'):
            with self.subTest(text):
                self.assertEqual(set(), self.reached(":a", {"build.gradle.kts": text}))

    def test_plugins_and_the_root_project_configure_modules(self):
        files = {"app/build.gradle.kts": 'plugins {\n    id("quality")\n}\n', "logic/quality.gradle.kts": 'tasks.named("check") {\n    dependsOn("verifySize")\n}\n',
                 "build.gradle.kts": 'subprojects {\n    tasks.named("check") {\n        dependsOn("verifyStyle")\n    }\n}\n', "libs/core/build.gradle.kts": ""}
        linked = {("app", name) for name in ("test", "lint", "allTests")}
        self.assertEqual({("app", "verifySize"), ("app", "verifyStyle")} | linked, self.reached(":app:check", files))
        self.assertEqual({("libs/core", "verifyStyle")} | {("libs/core", name) for _, name in linked}, self.reached(":core:check", files))

    def test_a_list_of_modules_is_read_or_said_to_be_unknown(self):
        loop = 'tasks.register("a") {{\n    {}.forEach {{ dependsOn("$it:lint") }}\n}}\n'
        for front, expected in {'listOf(":app", ":core")': {("app", "lint"), ("libs/core", "lint")}, 'file("modules.txt").readLines()': {("app", "lint")}, 'listOf(":app", ":core").filter { it != ":app" }': set(),
                                "(modules - excluded)": set(), "extra.modules()": {(UNKNOWN, "lint")}, "subprojects.map { it.path }": set()}.items():
            with self.subTest(front):
                self.assertEqual(expected, self.reached(":a", {"build.gradle.kts": loop.format(front), "app/build.gradle.kts": "", "libs/core/build.gradle.kts": ""}, {"modules.txt": ":app\n\n"}))

    def test_a_short_name_leaves_its_task_out(self):
        tasks = Tasks({"build.gradle.kts": 'tasks.register("a") {\n    dependsOn("lintDebug", "lintRelease", "lint")\n}\n'}, lambda path: None)
        for name, expected in {"lD": {"lintRelease", "lint"}, "lint": {"lintDebug", "lintRelease"}, "lintDebug": {"lintRelease", "lint"}, "test": {"lintDebug", "lintRelease", "lint"}}.items():
            with self.subTest(name):
                self.assertEqual(expected | {"a"}, {task for _, task in tasks.reached([("", "a")], [name])})

    def test_a_name_without_a_module_stands_for_every_module(self):
        tasks = Tasks({"build.gradle.kts": "", "app/build.gradle.kts": 'tasks.register("verifySize")\n'}, lambda path: None)
        self.assertEqual({(ALL, "verifySize"), ("app", "verifySize")}, set(tasks.named("verifySize")))


if __name__ == "__main__":
    unittest.main()
