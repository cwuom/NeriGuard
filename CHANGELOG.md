# Changelog

## 1.1.0 (unreleased)

New rules may turn a check red that was green before. Set them to `look` in `[rules]` to try them first.

- `check` finds new tests that cannot fail: comparisons of a value with itself or with constants of the test, conditions that always hold, checks in code that never runs, tests that skip themselves when the result is wrong (`test-empty`).
- `test-detached`: tests that only ask a mock, a copy of the logic or a library, and never the shipped code.
- `test-reads-source`: tests that search the text of the source instead of running it.
- `fitted-code`: shipped code with a path of its own for a value of the tests, another behavior in the debug build, an equality that leaves out members, or an error that became an assertion.
- `test-off` also covers tests that no tool starts.
- `test-weaker` also covers larger tolerances, lost order, partial comparisons and shorter expected texts.
- `audit`: the same questions about every test of a commit, not only about those that a change touched.
- Rust tests are read, in files of their own and beside the code: a file with `#[cfg(test)] mod tests` counts as shipped code and as a test, each for its part. All rules apply to them, `relaxed-build` and `relaxed-setting` know cargo, clippy and nextest, and `verify` finds the results of nextest.
- Fewer false alarms, see [the results](docs/results.md).
- `study/tricks`: 170 made-up changes with a known answer, 105 shortcuts and 65 honest ones, to measure the rules on.

## 1.0.0 (2026-12-28)

First release, extracted from the quality gates of [NeriPlayer](https://github.com/cwuom/NeriPlayer).

- `check`: finds weakened, deleted and disabled tests, relaxed limits, checks that no longer run, and shipped code that hides a problem, by comparing two commits without running them. Reads Kotlin, Java, Python, JavaScript, TypeScript, Go and Swift tests.
- `verify`: runs new tests on old code and old tests on new code, replays deleted tests, and repeats failures where they belong. Works with Gradle, pytest and tools that write JUnit XML.
- `report` merges JSON reports into one page, `history` replays the static check over merged changes.
- GitHub Action.
