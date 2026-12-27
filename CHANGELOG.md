# Changelog

## 1.0.0 (2026-12-28)

First release, extracted from the quality gates of [NeriPlayer](https://github.com/cwuom/NeriPlayer).

- `check`: finds weakened, deleted and disabled tests, relaxed limits, checks that no longer run, and shipped code that hides a problem, by comparing two commits without running them. Reads Kotlin, Java, Python, JavaScript, TypeScript, Go and Swift tests.
- `verify`: runs new tests on old code and old tests on new code, replays deleted tests, and repeats failures where they belong. Works with Gradle, pytest and tools that write JUnit XML.
- `report` merges JSON reports into one page, `history` replays the static check over merged changes.
- GitHub Action.
