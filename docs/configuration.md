# Settings

NeriGuard works without settings. A `neriguard.toml` in the root of the repository says what is special about a project. It is always read from the base commit, so new settings take effect with the next change.

Unknown keys and values are errors. A typo must not switch a rule off quietly.

A complete example is [`examples/neriplayer/neriguard.toml`](../examples/neriplayer/neriguard.toml).

## `[paths]`

```toml
[paths]
tests = ["src/test/**", "**/*Test.kt"]
product = ["src/main/**.kt"]
ignore = ["src/generated/**"]
build_code = ["build-logic/**"]
```

| Key | Without it |
|---|---|
| `tests` | the usual places: `src/test`, `tests/`, `__tests__/`, `*_test.go`, `test_*.py`, `*.test.ts`, `*Test.java`, snapshots, ... In Rust also what stands below `#[cfg(test)]` in any file, whatever is set here |
| `product` | every source file that is not a test, a tool, a build script or an example |
| `ignore` | nothing. Ignored files are neither tests nor shipped code |
| `build_code` | code that builds the project; it is neither. `verify` swaps everything below `src/main/` together with the shipped code, also when it is listed here |

`*` stays within one folder, `**/` stands for any number of folders, and `**` at the end for everything below. A list replaces the default, so it has to be complete.

## `[tests]`

```toml
[tests]
switched_off = ["ManualTest"]
```

Annotations of tests that never run in CI on purpose, for example because they need a phone. Tests with one of these are neither expected to run nor reported as switched off when they are added.

## `[rules]`

```toml
[rules]
suppressed = "off"
test-replaced = "decide"
```

| Level | Meaning |
|---|---|
| `decide` | fails the check |
| `look` | only listed |
| `off` | not reported |

Without a setting a rule decides for itself: a clear case fails, a doubtful one is listed. A level applies to all findings of the rule.

**In a project that is new to NeriGuard, start gently.** `neriguard history` shows which rules would have asked in more than one of twenty changes and prints the lines that turn them into `look`. In a project where fixes seldom come with a test, for example, `fix-without-test` alone would stop nearly every second change. The habit has to change first, and then the setting.

| Rule | What it reports |
|---|---|
| `test-deleted` | a test that is gone |
| `test-off` | a test that is skipped now, may skip itself now, is left out by `.only`, or is never started. A new Rust test with `#[ignore]` is only listed when a workflow runs it for every pull request, as `cargo test -- --ignored` does |
| `test-weaker` | fewer checks or rows, vaguer checks, larger tolerances, checks only under a condition, swallowed failures |
| `test-empty` | a new test that checks nothing, or something that always holds |
| `test-detached` | a new test that does not reach the shipped code: it asks a mock, a copy or a library |
| `test-reads-source` | a new test that searches the text of the source instead of running it |
| `test-replaced` | other expected results; only listed |
| `fix-without-test` | a fix that changes shipped code and no test. A script like `scripts/test-orders.mjs` counts as a test when it gets another check, unless `[paths] tests` names the tests of the project |
| `relaxed-setting` | a limit that moved in the looser direction |
| `relaxed-build` | a build or workflow that no longer fails, or a check that no longer runs |
| `own-judge` | a gate that was changed together with shipped code |
| `suppressed` | a new suppression; the dangerous ones fail |
| `swallowed` | an error that is caught and dropped |
| `test-detection` | shipped code that asks whether it runs in a test |
| `fitted-code` | shipped code that was made for the values, the build or the comparisons of the tests |
| `saved-data` | data that an older version saved and the new one can no longer read, see [`[saved]`](#saved) |
| `data-at-risk` | new code that deletes files or rows, or writes over a file in place, while no test of the change names that file; only listed |
| `not-read` | a changed test file in a language that is not read; only listed |
| `indifferent` | from `verify`: a new test that passes [whatever the code answers](how-it-works.md#wrong-answers); only listed |
| `never-asked` | from `verify`: a new test that names functions of the code and never runs them; only listed |

## `[suppressed]`

```toml
[suppressed]
dangerous = ["MyLintRule"]
```

Names of suppressions that need a decision, in addition to the built-in list of those that end in crashes, wrong results or leaked data (`NewApi`, `MissingPermission`, `@ts-nocheck`, `eslint-disable` without a rule, `unused_must_use`, ...).

## `[gates]`

```toml
[gates]
paths = ["tools/quality/*.py", ".github/workflows/quality.yml"]
```

Files that judge others. Changing one together with shipped code is reported as `own-judge`. `neriguard.toml` and the workflows that mention NeriGuard are always included, the latter from the change after the one that adds NeriGuard to them.

## `[checks]`

```toml
[checks]
names = ['\b(?:[a-z]+_)*(?:check|budget)\.py\b']
```

Regular expressions for commands that count as checks, in addition to the common ones (test runners, linters, type checkers, tasks named `verify...`, and NeriGuard itself). When a workflow no longer starts one, `relaxed-build` reports it. They are joined with the built-in ones, so a flag for the whole expression has to be written as a group: `(?i:my_check)`, not `(?i)my_check`.

## `[saved]`

```toml
[saved]
types = ["src/main/**/backup/*.kt", "ios/App/Library/*.swift", "src-tauri/crates/sync/src/**.rs"]
frozen = ["database/schemas/**/*.json"]
filled = ["ios/App/*Settings.swift"]
reflected = ["src/main/**/history/*.kt"]
```

Where the data of the users is described.

| Key | Meaning |
|---|---|
| `types` | files with types whose values are written to a file, a setting or another device. A change after which an older file can no longer be read is reported as `saved-data`. Kotlin types with `@Serializable`, Swift types that are `Codable` and Rust types with `Serialize` or `Deserialize` are read |
| `frozen` | files that describe a version that is already out, such as the exported schemas of Room or the SQL of a migration. New ones may come, an existing one may not change or disappear |
| `filled` | files of `types` whose data gets default values for everything that is missing before it is read. New fields are fine there; a renamed field or another type is still reported. Name only what really goes through such a step: in Swift, `var isOpen = false` in a `Codable` type does not help when the saved data lacks the field |
| `reflected` | Kotlin files whose classes Gson reads. They carry no annotation, so NeriGuard cannot find them by itself. Name the classes that `fromJson` and `TypeToken` ask for and those that stand in their fields |

Leave types that only describe the answers of a server out of `types`: they may change with the server. Without this table everything is only listed. `data-at-risk` needs no setting.

## `[title]`

```toml
[title]
fix = '^\s*(?:bugfix|hotfix|fix)\b'
refactor = '^\s*(?:refactor|cleanup)\b'
```

How to recognize [the intent](how-it-works.md#the-intent-comes-from-the-title) in a title. Upper and lower case do not matter.

## `[ratchet]`

Numbers and lists that may only move in one direction.

```toml
[[ratchet.limits]]
file = "quality/budget.json"
keys = ["limits.*"]
looser = "higher"

[[ratchet.limits]]
file = "Makefile"
pattern = 'MIN_COVERAGE\s*=\s*(\d+)'
looser = "lower"

[[ratchet.lists]]
file = "quality/budget.json"
key = "allowed"
looser = "longer"
```

| Key of a limit | Meaning |
|---|---|
| `file` | the file; `*` and `**` are allowed |
| `looser` | `higher` or `lower`: the direction that makes the limit weaker |
| `keys` | which numbers of a JSON or TOML file; dots separate levels, `*` stands for anything. All by default |
| `pattern` | a regular expression for every other file, for example YAML, with one group for the number, or two for a name and the number |
| `unlisted` | only for limits with `looser = "higher"`, what a missing entry means: `zero` (the default, a new entry is an exception) or `unlimited` (a new entry is a new limit). With `lower`, a new entry is always a new limit and a removed one is reported. A limit with a name of its own in `keys` (`tolerance`, or the whole table of `limits.*`) is reported in any case when it is removed, unless it only got another name that a script now asks for. So is a number that became `true`, `null` or a text |

A list has `file`, `key` (without one, every line of the file is an entry) and `looser` (`longer` or `shorter`).

An entry that moves to another file keeps its allowance. An entry that also stays where it was does not: the second one is a new exception.

## `[verify]`

How to run tests for the experiments. Without it, pytest is used when there are Python tests, and Gradle when there is a wrapper.

```toml
[verify]
setup = ["npm ci"]
parts = 600
wrong_answers = 600
```

`setup` runs again whenever the experiment changes a dependency file, and once more when the files of the change are back. The commands come from the base commit. Without `setup`, a change of dependencies is noted, and what depends on it is reported as not comparable.

`parts` is the time in seconds that [taking a fix out](how-it-works.md#taking-a-fix-out) may add, 600 by default. It only starts for a fix whose tests do not compile on the old code. No run goes on past the limit, except for the one that repeats a failure with the whole change, and none starts that would take longer than what is left, going by the one before. When it runs out, the report has what was found until then. `0` switches the experiment off.

`wrong_answers` is the same for the runs in which the code [gives wrong answers](how-it-works.md#wrong-answers) to new tests, also 600 by default, and `0` switches them off. They run for every change with new or edited tests in Kotlin, Java or Python, also when no shipped code changed. When the time runs out there is no conclusion, and nothing stops.

### Gradle

```toml
[[verify.runner]]
kind = "gradle"
task = "testDebugUnitTest"
project_root = "modules"
arguments = ["--offline"]
```

Each folder with a build script is a project. `project_root` is left out of the project path: with `modules`, the folder `modules/sync` is `:sync`. `task` is `test` by default, `results` the folder with the XML reports below each project.

### pytest

```toml
[[verify.runner]]
kind = "pytest"
root = "backend"
arguments = ["-p", "no:randomly"]
```

### Any other tool

Everything that writes a JUnit XML report works:

```toml
[[verify.runner]]
kind = "command"
name = "vitest"
root = "web"
tests = ["**/*.test.ts"]
command = ["npx", "vitest", "run", "--reporter=junit", "--outputFile={report}", "{files}"]
report = "build/report.xml"
```

For Rust, [nextest](https://nexte.st) writes such a report. Its place is set in `.config/nextest.toml`, and it lies below `target/nextest/` and the name of the profile:

```toml
# .config/nextest.toml
[profile.ci]
fail-fast = false

[profile.ci.junit]
path = "junit.xml"
```

```toml
# neriguard.toml
[[verify.runner]]
kind = "command"
name = "nextest"
tests = ["**/tests/**/*.rs", "**/tests.rs"]
command = ["cargo", "nextest", "run", "--workspace", "--profile", "ci"]
report = "target/nextest/ci/junit.xml"
```

Cargo selects tests by name and not by file, so the command has no `{files}` and all tests run. A filter such as `"-p", "shop"` or `"--lib"` keeps that short. Tests in the file of their code [cannot be tried on the old code](limits.md#the-experiments).

`tests` says which test files this tool runs, seen from `root`. Without it, a tool of the kind `command` runs all test files below its `root`.

`{files}` becomes the test files to run, `{directories}` their folders (for tools such as `go test` that work on packages), `{report}` the path of the report. `timeout` is in seconds and exists for all kinds.

The configured report is output: the tool overwrites it on every run, as it always does. NeriGuard only reads reports that a run has just written, and removes only those that were not there before. This is about tools of the kind `command`; old Gradle reports are deleted before a run.
