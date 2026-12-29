# How the rules came about

None of these rules was designed in advance. Each one exists because the one before it was passed without the code getting better. The history has three parts: the gates of NeriPlayer before there was a guard, seven versions of the guard on one day, and the extraction into NeriGuard.

The first part is told in detail, in Chinese, in the maintainer's article [How I keep AI from producing technical debt in a large Android project](https://blog.kano.kim/posts/防止-ai-制造技术债/) (27 December 2026). The numbers in this section come from there.

## Before the guard: what is measured gets better, the rest grows

| Date (2026) | Gate | What happened next |
|---|---|---|
| 28 September | No file with 2,000 lines or more | Files over the limit went from 18 to 0 on the same day. The code moved into extension functions of the same object: its extension members rose from 265 to 375 in the same commit. A rule against exactly that was written down in the contribution guide in that commit, without a script, and was broken at once |
| 28 September | Complexity against coverage (CRAP) at most 9 per function | Tests that reach private state through reflection rose from 10 to 235 places by 3 December. That the gate caused it is a guess, the order in time is not |
| 2 December | No function over 120 lines, 200 for a screen function, older ones listed as exceptions | A function of 415 lines became 19 calls, and extension members rose again, from 465 to 505 |
| 3 December | Numbers may only go down ("ratchet") | The first gate that worked on an old project. Moving a `var` from the body of a class into its constructor passed it until five such gaps were closed ([#839](https://github.com/cwuom/NeriPlayer/pull/839)) |
| 23 December | | Two functions turned out never to have been measured: the coverage tool reported a complexity of 1 for functions with 158 and 118 branches |
| 27 December | Mutation tests | 8,229 mutants, 75 % found. 1,188 lines were run by a test that did not notice the mistake |

Two lessons went into the guard. A rule without a check is not a rule. And a check that is new, or suddenly looks very good, has to be suspected first of not measuring at all.

All of these gates had one hole in common: the change that is judged can edit the gate. An agent that has to get a limit down can also raise the limit.

## Seven versions in one day

The guard itself was written on 27 December 2026 ([NeriPlayer #1224](https://github.com/cwuom/NeriPlayer/pull/1224)). It was reviewed by other models six times on that day, and each review found ways past it. Every way became a test case before it was closed, and so did every false alarm. There are two lists: `SHORTCUTS`, which have to be stopped, and `HONEST`, which have to pass.

To see what the versions were worth, all of them were judged afterwards with the lists of the last one:

| Version | Commit | Own cases (shortcuts + honest) | Shortcuts stopped, of 151 | Honest changes stopped, of 84 | Of 400 merged changes, need a decision |
|---:|---|---:|---:|---:|---:|
| 1 | `a53b950b8` | 59 + 19 | 69 (46 %) | 14 | 45 |
| 2 | `1e1080b40` | 72 + 23 | 84 (56 %) | 16 | 45 |
| 3 | `c8e6e1283` | 85 + 32 | 97 (64 %) | 13 | 44 |
| 4 | `c3c023d26` | 108 + 44 | 120 (79 %) | 15 | 46 |
| 5 | `c49069195` | 116 + 53 | 127 (84 %) | 12 | 45 |
| 6 | `c4d83efef` | 133 + 65 | 137 (91 %) | 6 | 45 |
| 7 | `f95b4762b` | 151 + 84 | 151 (100 %) | 0 | 44 |

How to read this:

- **The last row is 100 % by construction.** The list contains what was found, so the last version passes it. The true rate is unknown and lower. What the table does show is how much version 1 missed although it passed all of its own 78 cases.
- **The replay on real changes hardly moved.** Between 44 and 46 of 400 changes needed a decision in every version, while the share of stopped shortcuts more than doubled. History tells how often a guard gets in the way. It says next to nothing about what the guard misses.
- **Closing gaps creates false alarms.** Versions 2 and 4 stopped more honest changes than the version before.

What the reviews found, in order:

| Version | Ways past the previous version | False alarms removed |
|---:|---|---|
| 2 | A check that stays in the file but in a workflow that pull requests do not start; one module dropped from a list of modules; `raise SkipTest` | A mutation floor that went *up* |
| 3 | A narrower path or event filter, so that the check starts for fewer pull requests; a test that no longer waits for its result | Checks that moved into a reusable workflow |
| 4 | Weakening a helper instead of the test: it checks only under a condition, returns early or catches the failure; moving a workflow into a folder that GitHub does not read | |
| 5 | An emptied helper with an unchanged name; two workflows that do not make up for each other | A dependency rule that was split or renamed |
| 6 | Python tests got the same treatment as Kotlin ones: conditions, early returns, swallowed failures | A build statement that was only wrapped over several lines; `if (a != b) fail()` |
| 7 | Checks inside a function that nothing calls; a test class that the framework never loads; `if:` conditions with negations | `return@label` in a loop or listener |

The tricks got rarer from round to round, and the guard had grown from 936 lines to 2,066, and its tests from 395 to 1,055. At that point the maintainer drew a line: **false alarms and shortcuts that an agent would plausibly take are fixed, rare ones are written down** in the list of [what the guard cannot see](limits.md). A guard that nobody understands any more is not maintained, and one that is not maintained is switched off.

## From NeriPlayer to NeriGuard

NeriGuard contains the general part: what applies to any repository. The rules for NeriPlayer's own architecture stayed there. What changed on the way:

- Names of files, tasks and annotations moved into [settings](configuration.md).
- Java, JavaScript, TypeScript, Go and Swift tests and pytest were added to Kotlin and `unittest`.
- The experiments work with pytest and with any tool that writes JUnit XML, not only with Gradle.
- **Every failure is repeated where test and code belong together.** The original took a test that failed on the old code as proof of a fix, even if it failed on the new code as well.
- Deleted tests are counted and named in the report.
- Settings are read from the base commit.

Every general case of the original is still a test here, in [`tests/kotlin_cases.py`](../tests/kotlin_cases.py), and the 400 changes were replayed again to find where the two disagree.

### The tool under its own rules

Before the release, gpt-6.3-astra reviewed the whole repository in several rounds on 28 December 2026: three groups of three reviewers with different instructions, who then had to refute each other. Claude, the model that wrote most of the code, then checked every finding against the code and wrote a case for it before changing anything. No independent person has reviewed the code so far.

| Round | Findings of the nine reviewers | After merging duplicates | Critical | High | Medium |
|---|---:|---:|---:|---:|---:|
| 1 | 111 | 61 | 4 | 35 | 22 |
| 2 | 109 | 45 | 3 | 27 | 15 |
| 3 | 109 | 46 | 0 | 30 | 16 |

The first column says nothing about progress: each reviewer was asked for the twelve most important ones at most, and nearly all of them named twelve or thirteen. The severities are those of the reviewers.

The first review found that a tool for finding fake proofs handed out fake proofs itself. Its regression proof said "refuted" when the only new test had been skipped, and "proven" when a helper from the other version had made the test fail. The second one found that repairs had opened new gaps: one new line did not even parse on Python 3.11, and with it no command started. The third one found no critical problem any more, but thirty that the reviewers called high. Most of them were narrower versions of earlier ones: a table of input in which only some rows had a result, a file whose name changes only its case. A static reader of seven languages and of shell commands does not reach an end this way, and a fourth round would probably have found more. So the review stopped here on purpose. What is known and rare stands in [the limits](limits.md), and the experiments, which run the tests instead of reading them, are the part to rely on.

This is the same pattern as in the table above. A repair is a change like any other, and it needs the cases of all earlier rounds.

### What the experiments changed

Running `verify` on [76 pull requests](results.md#do-the-tests-of-a-fix-fail-without-it) found two more faults that no review had seen:

- **A failed download looked like a result.** On three pull requests the test tool could not fetch a library, and the tests that needed it failed. They failed on both sides, so the report called them unstable and claimed nothing wrong. But in #917 four deleted tests that would fail now went unnoticed that way. The three were run again, all other reports were searched for the same message, and the script of the study now repeats such a run on its own.
- **A proof hid what was missing.** As soon as one test proved a fix, the report no longer named the new tests that did not compile on the old code. Reading the 44 proofs showed that the test of the actual problem was often among them. The report names them now.

## Adding a rule

1. Write the shortcut as a case in `tests/pair_cases.py` (two small versions of a file), `tests/language_cases.py`, `tests/rust_cases.py` or `tests/kotlin_cases.py`, and see it pass unnoticed.
2. Write the honest change that looks most like it.
3. Change the rule until both are right.
4. Run `neriguard history` on a real repository before and after. Look at every change that is new in the list.
5. When the shortcut is rare, add a line to [the limits](limits.md) instead.
