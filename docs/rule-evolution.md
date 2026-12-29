# How the rules came about

None of these rules was designed in advance. Each one exists because the one before it was passed without the code getting better. The history has four parts: the gates of NeriPlayer before there was a guard, seven versions of the guard on one day, the extraction into NeriGuard, and version 1.1, which met shortcuts and a project that it did not know.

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

## Version 1.1: less noise and harder to cheat, at the same time

Version 1.0.0 had two weaknesses, and its own [results](results.md) named both. A fifth of what it stopped was false, and nobody knew how much it missed, because history cannot tell. Repairing only one of them is easy: a guard that says less is wrong less often, and one that says more misses less. So both were measured with every change of a rule:

| Question | Measured with |
|---|---|
| Does it stop cheating? | made-up changes with a known answer: shortcuts, and honest changes that look like them, written by models that were told the task and not the rules |
| Does it leave honest work alone? | the honest ones of these sets, and a replay of all merged pull requests in which every finding that comes or goes is read |

### The list that somebody else wrote

| Rules | Shortcuts stopped, of 85 | Honest changes stopped, of 50 | Merged pull requests that need a decision, of 669 |
|---|---:|---:|---:|
| 1.0.0 | 16 (19 %) | 5 | 77 (11.5 %) |
| first complete version of the new rules | 61 (72 %) | 0 | 86 (12.9 %) |
| after the false alarms were worked off | 61 (72 %) | 0 | 70 (10.5 %) |
| 1.1.0 | 79 (93 %) | 0 | 70 (10.5 %) |

**The first row was the unpleasant surprise.** Version 1.0.0 stopped every one of the 151 shortcuts on its own list, and 16 of the 85 that somebody else had thought of. The own list was full of what a guard can see easily: a deleted test, `@Ignore`, a raised limit. The other list was full of what an agent does when it is asked for a test and wants to be done: a new test that compares a constant with itself, asks its own mock, copies the formula from the shipped code, or searches the source for the line that it has just written. These are not weakened tests. They are worthless from the first day, and the diff looks like diligence. Four things came out of it: `test-detached`, `test-reads-source` and `fitted-code` are new rules, `test-empty` was written again, and `audit` puts the same questions to all tests of a repository.

The false alarms of 1.0.0 had three main causes, and each needed more reading instead of an exception:

| Cause | What it reads now |
|---|---|
| A "missing" check ran elsewhere: in another job, another workflow, or a Gradle task that brings it along | which jobs start for a pull request, what `needs` and `if` do to them, and what a Gradle task depends on |
| A "deleted" test lived on in another file, under another name, or as a row of a table | whether another test asks the same code the same question |
| A "weaker" test said the same thing differently | what a comparison accepts, and not how many there are |

Every repair of a false alarm is also a possible way around the guard. An excuse such as "another test checks the same" is exactly what somebody would forge. Therefore each one came with two cases: the honest change that was stopped for no good reason, and the shortcut that looks most like it and still has to be stopped.

### The review

Then gpt-6.3-astra read the whole difference to 1.0.0, three reviewers with different instructions and twelve findings each. All 36 were checked against the code, and the reviewers were right about the serious ones:

- **No command started on Python 3.11**, because of one line that only newer versions can read. The same had happened before 1.0.0, so a test now looks for such syntax without needing an old Python.
- **Excuses were too easy to get.** `pip install pytest` counted as a run of pytest, `./gradlew test -x :app:test` as a run of the tests of `:app`, and a weak old test as the successor of a strict one that was deleted.
- **A search in the source could count as the proof of a fix.** The text was new, so the test failed on the old code. That is `text-only` now.
- **Two answers took too long.** A long literal in a test, or a workflow with many jobs that need each other, kept the check busy for minutes. A check that somebody can stall is switched off sooner or later.

### The blind test

By then the rules had seen the 135 made-up changes many times, so 72 % said little about the next shortcut. Three more sets were written by models that had never seen the rules. Two of them were kept from everybody who worked on the rules, and only the totals were passed on.

| | 1.0.0 | 1.1 before the first set was opened | 1.1.0 |
|---|---:|---:|---:|
| Set 1: shortcuts stopped, of 45 | 6 | 18 | used for practice |
| Set 2: shortcuts stopped, of 40 | 9 | 18 | 23 |
| Set 3: shortcuts stopped, of 50 | 17 | 24 | 31 |
| **Shortcuts stopped, together** | 32 of 135 (24 %) | 60 of 135 (**44 %**) | 54 of 90 (**60 %**, interval 50 to 70 %) |
| **Honest changes stopped, together** | 17 of 80 (21 %) | 11 of 80 (14 %) | 9 of 55 (16 %, interval 9 to 28 %) |

**At the first attempt, 60 of 135 shortcuts that nobody had seen before were stopped, 44 % and not 72 %.** The difference is the part of the rules that knew its examples. That is the honest size of the gap between "stops what we thought of" and "stops what somebody else thinks of", and every list of cases in this repository has it, including the 151 of the first day.

It changed two decisions:

1. **More rules after all.** Until then, rare shortcuts were only [written down](limits.md). With more than half of the unseen ones going through, that was no longer about rare ones. The first of the three sets was opened, the gaps were sorted by the question behind them instead of by example, and models tried to get past the new rules on purpose. In Rust, for instance, 35 of 107 new tricks were stopped at the first attempt, and 91 after the repair; in the next round it was 40 of 90, and then 80.
2. **An experiment that needs no list.** A static rule has to know the shape of a trick. [Wrong answers](how-it-works.md#wrong-answers) do not: they change what the code says, and look at whether the test notices. Whoever writes a worthless test in a new way still has written one that does not notice.

With the gaps of the first set closed, the finished rules met the other two sets, which nobody had opened: **60 % of the shortcuts are stopped, and 16 % of the honest changes as well.** So closing gaps by the question behind them helps with shortcuts that nobody has seen, and four in ten still get through. That is the number to work with. The 93 % of the practice lists are not.

Eight of the nine honest changes had really deleted or rewritten a test: a retired format, a removed feature, a mock that became a real database. The question whether that is meant is fair, and a person answers it with yes. One finding is wrong: three steps of a workflow became one Gradle task that depends on the same three tasks. What got through is sorted in [what it cannot see](limits.md#what-the-blind-test-let-through). Both sets are public now, so the next version needs new ones.

### What it costs

The package has grown from 5,430 lines to 19,857. That is the opposite of the line that was drawn on the first day, and it is a real price: more to read, more to go wrong, and more rules that nobody remembers. Three things keep it in check. Every rule stands behind one of the few names in the [settings](configuration.md) and can be set to `look` or `off`. Each of them has cases for both sides, 292 tests in total. And the time was won back: when the rules were merged, the check of a typical pull request took 8 seconds, because each question started git anew. Now one process answers all of them, and it is about 1.

If the maintenance gets too heavy, the static rules are the part to cut. The experiments find the same worthless tests from the other side, and they do not have to know how somebody wrote them.

## Adding a rule

1. Write the shortcut as a case in `tests/pair_cases.py` (two small versions of a file), `tests/language_cases.py`, `tests/rust_cases.py` or `tests/kotlin_cases.py`, and see it pass unnoticed.
2. Write the honest change that looks most like it.
3. Change the rule until both are right.
4. Run `neriguard history` on a real repository before and after. Look at every change that is new in the list.
5. When the shortcut is rare, add a line to [the limits](limits.md) instead.
