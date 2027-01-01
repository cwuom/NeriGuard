# Changelog

## 1.2.0 (2027-01-01)

`saved-data` turns a check red only in a project that names its saved types in `[saved]`; without that table it only lists. Most figures in `docs/results.md` were measured with 1.1.0; [with the settings of the project](docs/results.md#with-the-settings-of-the-project) was measured with the rules of this version.

- `saved-data`: a change after which the program can no longer read what an older version saved: a new field without a default, a renamed or retyped field, a lost or renumbered enum value, an edited schema or migration. Kotlin (`@Serializable`), Swift (`Codable`) and Rust (serde). It needs `[saved]` in the settings; `filled` names the types whose missing fields get a default before they are read, and `reflected` names Kotlin classes that Gson reads, which uses their default values only when every field has one.
- `data-at-risk`: lists new code that deletes files or rows or writes over a file in place while no test of the change names the file.
- Tests that start themselves with a small runner of their own (`async function test(name, run) { ... }` in a script for node) are read like those of a library, also when the test is a function with a name.
- Fewer false alarms: a test that cuts a script out of a component, compiles it and runs it no longer counts as one that searches the source. Neither does a list or a style sheet of the project that a test checks count as "nothing of the project". A test that holds a file in another language or a file of declarations (`.d.ts`, `.pyi`) against the code is only listed.
- Fixed: a file that got another ending in the same change, such as `cases.txt` that became `cases.test.ts`, stopped the whole check with an error.

## 1.1.0 (2026-12-30)

New rules may turn a check red that was green before. Set them to `look` in `[rules]` to try them first.

- `check` finds new tests that cannot fail: comparisons of a value with itself or with constants of the test, conditions that always hold, checks in code that never runs, tests that skip themselves when the result is wrong (`test-empty`). It follows variables, helpers of the test and the declarations of the shipped code, with the same rules in all languages: an expected value that comes from the function under test, `zip` without a look at the sizes, a `catch` without a failure behind the call, "not null" for what cannot be null, "at most" for a number of calls, a check before the started coroutine had a turn, a value that the test wrote itself, a helper that swallows failures.
- `test-detached`: tests that only ask a mock, a copy of the logic or a library, and never the shipped code.
- `test-reads-source`: tests that search the text of the source instead of running it.
- `fitted-code`: shipped code with a path of its own for a value of the tests, another behavior in the debug build, an equality that leaves out members, or an error that became an assertion.
- `fitted-code` also finds code that works with the files, settings, stand-ins, errors and times of the tests only, tables and constants with the answers of a test, a value of a test in disguise, and changes after which the program does what it did before while a new parameter, function or type serves the tests.
- `test-detection` knows the call stack, the name of the program and the thread, `typeof jest`, `isinstance(x, Mock)`, `CI`, an Android version of 0 and devices without a model.
- `relaxed-build` also finds tests that pytest, Jest, Vitest, Go, Maven or a Gradle task no longer look for, lost JUnit engines and lost Swift test targets, modules that are no longer built although their tests are still there, and libraries that only the tests get in another version.
- `test-off` also covers tests that no tool starts, that every task leaves out by tag, or that skip themselves in CI.
- `test-weaker` also covers larger tolerances, lost order, partial comparisons and shorter expected texts.
- `audit`: the same questions about every test of a commit, not only about those that a change touched.
- Rust tests are read, in files of their own and beside the code: a file with `#[cfg(test)] mod tests` counts as shipped code and as a test, each for its part. All rules apply to them, `relaxed-build` and `relaxed-setting` know cargo, clippy and nextest, and `verify` finds the results of nextest.
- `verify` tells a run that broke off for a reason outside of the change (no network, a killed process, a full disk) from one that proves nothing, and ends with exit code 2. A refactoring stops when an old test fails and nobody could see whether it did before.
- A limit that became `true`, `null` or a text, and one that was removed as a whole, count as relaxed.
- `verify` no longer stops at a test that does not compile without the fix: it takes the fix out of the new code part by part and runs the test on that. New results are `proven-in-part` and `unnoticed`, and `refuted` also covers a new parameter that hides a test which proves nothing. `[verify] parts` sets the time for it.
- `relaxed-build` also finds steps that remove or rewrite tests before they run, check out another commit, end a script early or lose `set -e`, checks of GitLab, tox and nox that no longer count, and changed code that is taken out of the coverage.
- Gradle's `test`, `check` and `build` count for the checks of the variants that they bring along.
- `verify` runs new tests while the functions that they call give wrong answers, also for a change that only adds tests. New results are `indifferent`, `never-asked` and `indifferent-listed`. They are only listed, unless `[rules]` sets the first two to `decide`. `[verify] wrong_answers` sets the time for it, `0` switches it off. Kotlin, Java and Python.
- Taking a fix out handles a property whose first value became a getter, or the other way round, as a whole. It says when its time was up instead of calling that a version that does not compile, and it reads the compile errors of Maven, Ant and plain `javac` or `kotlinc` behind a command of the project. An old body that would use a name for something else than before is not tried.
- Fewer false alarms, see [the results](docs/results.md). The path of a module in `vi.mock` is no file that a test reads, and a test is only judged by the helpers and the setup that it uses. A script that a test loads and runs is not searched. `vi.waitFor`, helpers that throw when the time is up, and `resolves` are checks. A default function of an interface is shipped code, whoever implements the rest. A lookup such as `checkNotNull` may move to a default value or to another file. The order only counts as lost when the old test compared one, and a test with one or two more words in its name is still the same. A comparison with the largest or smallest number of a type only counts as one that always holds when the value has that type. A function of the project with the name of a library function (`contains`, `startsWith`, `matches`) is not taken for it, and "calls the old one of two functions" needs a decision only when the receiver is known. With a `command` runner, files that pytest would not find are only listed, since the command may have a runner of its own. A test of a tool in the test file is only listed when another test there checks the project with that tool. A program that already looked for names like `test_` or `mock` before the change works with tests, so one more place that does is only listed, and the name of a class such as `org.junit.Test` only counts as a question in Kotlin and Java. `npm test` and the command behind it are one check, and `continue-on-error: ${{ false }}` hides nothing.
- `fix-without-test` accepts a new check in a script like `scripts/test-orders.mjs`, and `test-off` only lists a new Rust test with `#[ignore]` that a workflow runs for every pull request.
- `study/tricks`: 385 made-up changes with a known answer, 240 shortcuts and 145 honest ones, to measure the rules on, and twelve fixes for `verify`. In the two sets that stayed closed until the rules were finished, 60 % of the shortcuts are stopped (1.0.0: 29 %), and 16 % of the honest changes (1.0.0: 25 %).

## 1.0.0 (2026-12-28)

First release, extracted from the quality gates of [NeriPlayer](https://github.com/cwuom/NeriPlayer).

- `check`: finds weakened, deleted and disabled tests, relaxed limits, checks that no longer run, and shipped code that hides a problem, by comparing two commits without running them. Reads Kotlin, Java, Python, JavaScript, TypeScript, Go and Swift tests.
- `verify`: runs new tests on old code and old tests on new code, replays deleted tests, and repeats failures where they belong. Works with Gradle, pytest and tools that write JUnit XML.
- `report` merges JSON reports into one page, `history` replays the static check over merged changes.
- GitHub Action.
