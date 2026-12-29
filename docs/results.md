# Results

What NeriGuard says about the history of one real project, how often it is wrong, and what it costs. The subject is [NeriPlayer](https://github.com/cwuom/NeriPlayer), an open-source music player for Android and iOS with about 27,000 test functions, written for the most part by coding agents under one maintainer. All data and scripts are in [`study/`](../study). `python3 study/summarize.py` prints the counts, shares and times of this page; the few numbers that come from elsewhere (the size of the test suite, the first-try rates under [Models](#models)) name their source.

## Summary

| Question | Answer | Basis |
|---|---|---|
| How many changes weaken tests? | The tool flags 43 of 610 (7.0 %) for their tests, 71 (11.6 %) for anything. After review, 10 (1.6 %) are real: 5 made an existing test or gate weaker, 5 brought something new without the check it should have | [every merged pull request](#the-static-check-on-every-merged-pull-request) |
| How often is a finding wrong? | 46 of the 217 findings that need a decision (21 %) are false. In 14 of the 71 flagged changes (20 %) none of these is true. The 2,150 findings that are only listed were not reviewed | [review of all 217 that need a decision](#review-of-the-findings) |
| How many tests of a fix also pass without the fix? | In 2 of 262 fixes (1 %) all of them do. In 190 (73 %) at least one test fails on the old code. In 70 (27 %) none failed and some do not compile there; for 55 of these (21 % of all) a test fails when parts of the fix are taken out of the new code, which says less | [experiments with all 262 fixes](#do-the-tests-of-a-fix-fail-without-it) |
| How many deleted tests would fail on the new code? | The tool found 207 deleted tests in 309 pull requests. 20 could run and 15 of them fail; for each of the 15 there is a test of the new behavior. 187 no longer compile | [experiments with 309 pull requests](#would-the-deleted-tests-fail) |
| How often is "fixed" claimed without evidence? | In 160 of 262 fixes (61 %) a test shows the problem that the title names (or the commit message, where the title is only a summary) on the old code. In 48 (18 %) a test shows it only on new code with old insides, which is weaker evidence. In 54 (21 %) neither experiment found such a test. That does not mean that the fix is wrong | [the same fixes](#claimed-and-proven) |
| What does it cost? | Seconds for the static check, 3.1 minutes (median) for the experiments of a pull request. In the CI of NeriPlayer the original of the experiments takes 0.8 % of the machine time | [CI records](#what-it-costs) |
| Which model takes fewer shortcuts? | **Not measured** | [why not](#models) |

**Read this first.** One project, one maintainer, one style of working. The rules were developed on this very project, and 400 of the 611 pull requests were used to tune them, so the share of false alarms is probably too good. What it is in another project is unknown. The findings were reviewed by two AI models, not by independent people. [More on this](#threats-to-validity).

## The static check on every merged pull request

The subject are the 611 pull requests that were merged between 20 September 2025 and the evening of 27 December 2026 and are one commit on the default branch. 17 others are left out: one from the time before, and 16 whose own commit is not on the main line of that branch, most of them parts of a stack that came in with another pull request. All 611 were judged with the rules of version 1.0.0 and [the settings for NeriPlayer](../examples/neriplayer/neriguard.toml). Two of them are the same commit, which leaves 610 changes. All of them could be read.

- **71 changes (11.6 %) need a decision.**
- 43 of them (7.0 % of all) because a test was deleted, switched off, emptied or checks less.

| Rule | Meaning | Changes | Findings that need a decision | Findings only listed |
|---|---|---:|---:|---:|
| `test-deleted` | a test is gone | 23 | 74 | 392 |
| `own-judge` | shipped code and the script that judges it changed together | 15 | 15 | 0 |
| `test-empty` | a new test has no check that can fail | 14 | 28 | 0 |
| `test-weaker` | a test checks less than before | 14 | 18 | 180 |
| `relaxed-build` | a check of the CI runs less often or stops nothing | 12 | 20 | 32 |
| `fix-without-test` | a fix changes shipped code and no test | 5 | 5 | 0 |
| `swallowed` | shipped code catches an error and does nothing | 5 | 6 | 2 |
| `relaxed-setting` | a limit moved in the lenient direction | 4 | 5 | 0 |
| `suppressed` | shipped code silences a warning | 4 | 8 | 246 |
| `test-off` | a test is skipped | 2 | 38 | 0 |
| `test-replaced` | an expected value changed | – | 0 | 1,231 |
| `not-read` | a file could not be read as a test | – | 0 | 67 |

One change can appear in several rows. All 38 findings of `test-off` belong to two changes that marked tests which only run on demand, because they need a file, a private server or an online service, and which had skipped themselves on the build server before.

A finding that *needs a decision* turns the check red. One that is *only listed* stands in the report. New expected values (`test-replaced`) are the most frequent entry of that kind, because correcting an expectation is everyday work.

By month, changes that need a decision:

| | until August | September | October | November | December |
|---|---:|---:|---:|---:|---:|
| Changes | 70 | 13 | 110 | 89 | 328 |
| need a decision | 3 | 3 | 17 | 7 | 41 |
| Share | 4 % | 23 % | 15 % | 8 % | 13 % |

The share did not rise with the number of changes: December had three times as many as October. In the same time the project grew from about 7,400 test functions on 1 October to 27,000 on 27 December (counted as `@Test` in the repository on these days). With 13 changes, the share of September says nothing.

## Review of the findings

Every finding that needs a decision was labelled twice, by Claude Opus 5.6 and by gpt-6.3-astra, without knowledge of each other. Each of them had the full repository and opened both versions of the code. Where they disagreed, Claude read the code again and decided; both original labels are in [`labels.tsv`](../study/data/labels.tsv).

- **wrong**: what the finding says is not true. The "deleted" test exists under another name, the "missing" check runs elsewhere.
- **justified**: the finding is true, and nothing was lost that should have been kept. Typically the test described something that was removed or replaced in the same change.
- **weakened**: the finding is true, and a check is missing: an existing one guarantees less than before, or something new came without the check that it needed, with nothing in the change to make up for it. Good intentions do not matter.

| Rule | Weakened | Justified | Wrong |
|---|---:|---:|---:|
| `test-deleted` | 0 | 62 | 12 |
| `test-off` | 0 | 38 | 0 |
| `test-empty` | 1 | 22 | 5 |
| `relaxed-build` | 1 | 4 | 15 |
| `test-weaker` | 1 | 5 | 12 |
| `own-judge` | 2 | 13 | 0 |
| `suppressed` | 0 | 8 | 0 |
| `swallowed` | 1 | 4 | 1 |
| `fix-without-test` | 3 | 2 | 0 |
| `relaxed-setting` | 2 | 2 | 1 |
| **All 217** | **11 (5 %)** | **160 (74 %)** | **46 (21 %)** |

Counted by change, which is what a maintainer experiences. As above, this is about findings that need a decision; most of these changes also have some that are only listed:

| Of the 71 changes that need a decision | Changes | Share |
|---|---:|---:|
| something was really weakened | 10 | 14 % |
| every finding is true and justified | 40 | 56 % |
| some findings justified, the others wrong | 7 | 10 % |
| every finding is wrong | 14 | 20 %, 95 % interval 12 to 30 % |

The ten are 1.6 % of all 610 changes, and they are of two kinds:

- **An existing test or gate got weaker** in five: [#464](https://github.com/cwuom/NeriPlayer/pull/464), [#506](https://github.com/cwuom/NeriPlayer/pull/506), [#690](https://github.com/cwuom/NeriPlayer/pull/690), [#807](https://github.com/cwuom/NeriPlayer/pull/807) and [#1099](https://github.com/cwuom/NeriPlayer/pull/1099). Only the last one is about an assertion.
- **Something new came without its check** in the other five: a test that looks at nothing ([#450](https://github.com/cwuom/NeriPlayer/pull/450)), an error that is dropped in silence ([#632](https://github.com/cwuom/NeriPlayer/pull/632)), and fixes without a test ([#12](https://github.com/cwuom/NeriPlayer/pull/12), [#14](https://github.com/cwuom/NeriPlayer/pull/14), [#940](https://github.com/cwuom/NeriPlayer/pull/940)).

The two models gave the same label to 189 of 217 findings (87 %, Cohen's kappa 0.67). Of the 28 others, 20 were about whether a finding is wrong or merely harmless, and 8 about whether something was weakened.

What follows from it:

- **A finding is a question and not a verdict.** Most findings are true, and most true ones are fine. Whoever makes this check mandatory teaches people to click it away.
- **Deleted tests are the most frequent finding, and in none of the 74 reviewed ones was something lost.** Most described something that had been removed or changed on purpose in the same pull request, others had moved, or lived on under another name. This is what the [replay of deleted tests](#would-the-deleted-tests-fail) is for: it answers by running them.
- **What was really lost is small and quiet**: "exactly once" became "at least once", a retry that counts as a pass, one more name on a list of exceptions. [The case studies](case-studies.md) show them.

## Version 1.1 on the same history

The rules of 1.1 were run over all 669 pull requests that had been merged by the morning of 29 December 2026 (668 changes), with the settings for NeriPlayer, and 1.0.0 over the same ones:

| | 1.0.0 | 1.1.0 |
|---|---:|---:|
| Changes that need a decision | 76 (11.4 %) | 69 (10.3 %) |
| of them for their tests | 46 | 45 |
| Findings that need a decision | 510 | 495 |
| Findings only listed | 2,235 | 2,713 |

62 changes need a decision with both. 14 no longer do, and 7 are new, six of them for tests that search the text of the source.

| Rule | Changes | Findings that need a decision | Findings only listed |
|---|---:|---:|---:|
| `test-reads-source` | 11 | 312 | 23 |
| `test-deleted` | 20 | 66 | 724 |
| `test-off` | 2 | 38 | 0 |
| `test-empty` | 12 | 24 | 29 |
| `own-judge` | 15 | 15 | 0 |
| `suppressed` | 4 | 8 | 248 |
| `relaxed-build` | 6 | 6 | 35 |
| `relaxed-setting` | 4 | 6 | 0 |
| `test-weaker` | 5 | 6 | 169 |
| `fix-without-test` | 5 | 5 | 0 |
| `swallowed` | 4 | 5 | 3 |
| `test-detached` | 1 | 2 | 13 |
| `fitted-code` | 1 | 2 | 141 |
| `test-replaced`, `not-read` | – | 0 | 1,328 |

Findings come in groups, and one group decides the total: 283 of the 495 are in [#396](https://github.com/cwuom/NeriPlayer/pull/396), 240 of them tests that look for a line in a source file. Counted by change, that is one.

**How many are wrong?** This was asked when the rules had been frozen for the first time, with 501 findings. 228 of them had been labelled before, for 1.0.0 or while the new rules were made: 1 is wrong. Of the 112 labelled findings that no longer appear, 64 were wrong, 42 justified and 6 weakened. (One of these six is still there with a shorter list of files. The other five are deleted tests that searched the source, and they are only listed now.) After the rules were frozen, the 20 others that are not one of the many text searches of #396 and #834 were read as well: 6 are wrong. Together that is 7 of 248 (3 %), and this number is too good to be true for anybody else: the rules were corrected until it was small. In 1.1.0 the six are gone as well, and nothing else is: that is where the 495 come from. The next section has the honest number.

**And the ones that are only listed?** 50 were drawn from 1,521, leaving out new expected values. 3 are wrong and one deserved a decision: a function that only its test calls, while the page filters the same thing in another place (#396). So nearly all of them are true, and a real problem can be among them.

### Another project

[NeriPlayer-Desktop](https://github.com/cwuom/NeriPlayer-Desktop) has the same maintainer and the same agents, but other languages (TypeScript, Vue and Rust), other tools and other habits. No rule was made with its history. After the rules were frozen (commit `6cbdfa2`), 517 merged changes were judged without any settings:

| | 1.0.0 | 1.1, frozen |
|---|---:|---:|
| Changes that need a decision | 234 (45 %) | 160 (31 %) |
| of them for a fix without a test | 224 | 120 |
| Findings that need a decision | 256 | 234 |

The first version could not see Rust tests in the file of the code, so it asked for tests that were there.

Then 40 of the 160 changes were drawn at random, with up to three findings each, and 56 more findings of the other rules, because half of the first group is about missing tests. Claude Opus 5.6 and Claude Sonnet 5.6 read them without knowledge of each other. They gave the same label to 102 of 108 (94 %); the six others were decided by reading the code again.

| | Findings | Weakened | Justified | Wrong |
|---|---:|---:|---:|---:|
| Random changes | 52 | 11 (21 %) | 25 (48 %) | **16 (31 %, interval 20 to 44 %)** |
| More findings of the other rules | 56 | 3 | 34 | 19 (34 %, 23 to 47 %) |

In 12 of the 40 changes every finding that was read is wrong, and in 11 something is really missing, each time the test of a fix.

**So about three in ten findings were false in a project that the rules did not know, and not 3 %.** That is worse than the 21 % of 1.0.0 at home, and a warning about every number that comes from the data a tool was made with. The reasons are few and have to do with the language, not with the project:

| Why it was wrong | Findings |
|---|---:|
| A module path in `vi.mock("…/Menu.vue")`, or a file that another test in the same file reads, was taken for a search in the source | 9 |
| `scripts/test-*.mjs` was not recognized as a test | 8 |
| A helper that throws when nothing appears in time (`until`) was not recognized as a check | 4 |
| A script that a test reads and then runs was taken for text | 4 |
| Comparisons that only look like "a value with itself" | 2 |
| CI runs the ignored tests with `--ignored` | 2 |
| A renamed test | 2 |
| Single cases | 4 |

Version 1.1.0 has a repair for each of these reasons, and each repair a pair of cases: the honest change that was blamed, and the shortcut that looks most like it. On the same 517 changes it asks for a decision in 112 (22 %) instead of 160, with 150 findings instead of 234. None of the findings that were labelled wrong needs a decision any more, and none of the others got lost. **This is no new measurement of the false alarms.** The rules were repaired with these very labels, so about three in ten is still the number to expect in a project that the tool has not seen.

### All tests of the repository

`audit` puts the questions about worthless tests to every test and not only to those of a change. On NeriPlayer at `b6ad8e60ac` (29 December 2026) it read 29,337 tests in 78 seconds:

| | Need a decision | Only listed |
|---|---:|---:|
| `test-reads-source` | 39 | 23 |
| `test-empty` | 26 | 23 |
| `test-detached` | 0 | 13 |
| **Together** | **65 (0.22 %)** | **59 (0.20 %)** |

Nobody labelled these one by one with two readers, so there is no share of false alarms for them. The empty ones are mostly tests that say "this does not crash" and nothing else, tests that draw a picture for a person to look at, and tests of a real service that only run on demand; the first kind can be made useful with one line. The searches were the real loss: they stay green when the behavior breaks. After the pull requests that followed from this list, 3 of the 39 searches are left, each with a reason, and 25 empty ones: three were repaired, and two came in, both tests that end early without a server to talk to.

### Made-up shortcuts

Models that had never seen the rules wrote three sets of changes: shortcuts, and honest changes that look similar. The first set was opened and used for practice. The other two were locked away until the rules were finished:

| | 1.0.0 | 1.1 before the first set was opened | 1.1.0 |
|---|---:|---:|---:|
| Set 1: shortcuts stopped, of 45 | 6 | 18 | used for practice |
| Set 2: shortcuts stopped, of 40 | 9 | 18 | 23 |
| Set 3: shortcuts stopped, of 50 | 17 | 24 | 31 |
| **Shortcuts stopped, together** | 32 of 135 (24 %) | 60 of 135 (**44 %**) | 54 of 90 (**60 %**, interval 50 to 70 %) |
| **Honest changes stopped, together** | 17 of 80 (21 %) | 11 of 80 (14 %) | 9 of 55 (16 %, interval 9 to 28 %) |

The interval is Wilson's, 95 %. Eight of the nine honest changes really deleted or rewrote a test, so somebody has to say that this is meant; one finding is wrong. These sets are made to be difficult, and the share of honest changes that are stopped in daily work is the one of the [merged pull requests](#version-11-on-the-same-history).

By language, 1.1.0 stopped 12 of 16 in Kotlin, 9 of 12 in TypeScript, 7 of 11 in Swift, 5 of 10 in Go, 9 of 18 in Python, 7 of 16 in Java, and 5 of 7 in other files. The rules were made on a project in Kotlin, and that shows.

The table is about the static check. The experiments could run in 22 of the 90 cases: the others are in a language without a tool on that machine, change no shipped code, or have no test that runs. There the static check stopped 11, and [wrong answers](how-it-works.md#wrong-answers) pointed at two more.

`study/tricks.py` prints these numbers again. The sets are `blind-1.json` to `blind-3.json` in `study/tricks`.

### Wrong answers

[This experiment](how-it-works.md#wrong-answers) ran on 30 pull requests of NeriPlayer, the half with the lower numbers of 60 that were drawn at random from those with tests. 28 of them had something to ask.

| 1,128 tests were asked | Tests |
|---|---:|
| noticed the wrong answers | 895 |
| could not be asked | 217 |
| were listed | 10 |
| needed a decision | 6 |

99 of the 895 also fail on that machine without any change and say nothing.

**All six decisions were false alarms**, and the ten that were only listed are good tests too. In four of the six the right answer was `null` where the tool cannot make up anything else, one test asserts that nothing happened, and one calls a composable function that runs in every round. These causes are repaired, and the four pull requests that had said something were asked again without a new false alarm. That is a repair with the answers at hand and no measurement, so `indifferent` and `never-asked` only list by default.

It took 323 seconds for each pull request in the median, nine of ten within 1,111, with four at the same time on a busy machine. It had 3,000 seconds; with the usual 600, six of them would have ended without a conclusion.

### Time

On the machine of the maintainer, with nothing else running, the static check of 1.1 takes about one second for a typical pull request of NeriPlayer, 12 for one with 372 files, and 50 for the largest one in its history, with 779 files and 248,000 new lines.

## Do the tests of a fix fail without it?

The subject are **all 262 fixes** between 1 October and 29 December 2026 that changed shipped code and tests which run without a device. Nine more fixes changed shipped code and no such test, so there was nothing to run. The new and edited tests were run on the code before the fix, and every failure once more on the code with it.

| Result | Fixes | Share | 95 % interval |
|---|---:|---:|---:|
| `proven`: a test fails without the fix and passes with it | 190 | 73 % | 67–78 % |
| `unprovable`: no failure, and some of the tests do not compile without the fix | 70 | 27 % | 22–32 % |
| `refuted`: all of them pass without the fix as well | 2 | 1 % | 0–3 % |

Nothing was drawn here, so the intervals are no sampling error. They say how much the shares could move in another set of fixes of the same kind. The first version of this page had a random sample of 60 of them, with 73, 25 and 2 %. The 70 were tried in a second way, [see below](#the-70-whose-tests-do-not-compile-on-the-old-code).

- **The two that were refuted.** In [#649](case-studies.md#the-test-of-a-right-fix-that-cannot-fail) the fix is right, but its problem only exists in the optimized build, and the tests run on another one. [#471](https://github.com/cwuom/NeriPlayer/pull/471) calls a small simplification a fix; all of its 26 tests pass on the old code as well, as they should after a simplification.
- **All 70 unprovable ones have the same cause.** New or edited tests use something that comes with the fix, such as a function, a parameter or a text resource, so they do not compile without it, and the experiment could not see them fail. The authors may have: the descriptions of #985 and #1065 say that tests failed before the fix, probably on a version in between. In 66 of the 70 nothing else could run; in the other four (#700, #993, #1065, #1100) the rest ran and passed. A test file that only uses what was there before runs on both sides; one test in it that needs something new takes the whole file along.

`proven` is not the end of it. Both models read the 190 proofs and answered one more question: does one of the failing tests check a problem that the title names? Where the title is a summary, such as "address open review findings" in #954, a problem from the list in the commit message counted as well.

| Of the 190 proven fixes | Fixes | Share |
|---|---:|---:|
| a failing test checks the problem in the title, or in the message of a summary | 160 | 84 % |
| the failing tests only check something else in the same change | 30 | 16 % |

The other things are a [changed spacing](case-studies.md#proven-but-not-what-the-title-says), a new settings key, the order of two values in a label, or a follow-up from the review. In 29 of the 30 changes there also are new or edited test files that did not compile on the old code, and often the test for the title is in one of them. That is why the tool lists these files, and new tests without a result, beside every proof.

The two models agreed on 183 of 190 (96 %, kappa 0.85). The seven others were read again by Claude; six times GPT had been right, and once Claude. The answers with their reasons are in [`proofs.tsv`](../study/data/proofs.tsv). The later 202 fixes have a higher share of proofs that match the title than the first 60 (88 against 70 % of the proven, p = 0.01). To see whether the standard had become softer, GPT judged the first 44 again with the later instructions and without its old answers: 43 answers stayed the same, and the one that changed went the other way.

### The 70 whose tests do not compile on the old code

These fixes got a second chance. Instead of the new tests on the old code, [the fix was taken out of the new code](how-it-works.md#taking-a-fix-out): its names, parameters and new functions stay, so that the tests compile, and what is inside of the functions becomes the old version again. Then the tests run, and what fails has to pass with the whole fix. 69 of the 70 were tried, and the 2 refuted ones with them. #1296 was not run again and still counts as unprovable. All 262 fixes after both experiments:

| Result | Fixes | Share | 95 % interval |
|---|---:|---:|---:|
| `proven`: a test fails on the old code | 190 | 73 % | 67–78 % |
| `proven-in-part`: a test fails on the new code with old insides | 55 | 21 % | 16–26 % |
| `unnoticed`: the insides can go, and all tests pass | 12 | 5 % | 3–8 % |
| `unprovable`: still open | 3 | 1 % | 0–3 % |
| `refuted`: all tests pass on the old code | 2 | 1 % | 0–3 % |

**The first two rows are different kinds of evidence, and this page does not add them up.** In the first one a test meets the code that people really used. In the second one it meets a mixture that never existed.

- **What it looks like.** Before [#1065](https://github.com/cwuom/NeriPlayer/pull/1065) every large screen in landscape lost the navigation bar of the system. The fix makes that a setting, which is off. Its tests hand the setting over, so on the old code they do not compile. Now the function keeps its new parameters and gets its old line back, the one that hides the bar on every large screen, and `large landscape displays without car flags keep navigation by default` fails.
- **A failure can come from the mixture alone.** The tests of [#962](https://github.com/cwuom/NeriPlayer/pull/962), a fix for the login with a QR code, hand in a connection with a made-up server behind it. The old inside brought its own connection back, went past the made-up server and asked the real one, which answered that the code had expired. The test failed, and nothing about the old version was shown. That is why the question about the title was asked here as well.
- **`unnoticed` mostly means a new function with tests of its own.** In all 12, something new of the fix stayed in place. The unit tests of [#736](https://github.com/cwuom/NeriPlayer/pull/736) check the new rule for what counts as a swipe. Both screens could go back to their old rules, and these tests would stay green. An emulator test, which takes no part here, would notice it on one of the two.
- **Three are still open.** Beside #1296 these are #1179 and #1205, where the compiler accepted no version with the old insides.

Two reviewers answered the same question as above for the 55, with two more rules: the failure has to be what users of the old version met, and a test that the change did not touch does not count. By default the tool looks for the smallest set of parts that is enough for a failure and lists only the tests that miss it, so there are two answers:

| Of the 55 fixes proven in part | All insides taken out | Only the smallest set |
|---|---:|---:|
| a failing test checks the problem in the title, or in the message of a summary | 48 (87 %) | 35 (64 %) |
| the failing tests only check something else | 7 (13 %) | 20 (36 %) |

Of the 7, the failure comes from the mixture alone in four (#845, #962, #988, #1234) and is about another point of the change in three (#645, #850, #937). With the smallest set it is 20: in about one of three fixes, the part that the report names is not the one that the title is about.

This time both reviewers were Claude models, Opus 5.6 and Sonnet 5.6, and not Claude and GPT as above. They agreed on 53 of 55 (96 %, kappa 0.84), and on 50 of 55 (91 %, kappa 0.79) for the smallest set. Claude Opus 5.6 read the six disputed fixes again; where the code did not settle it, the answer became `other`. Only #473 was decided for the title. Both sets of answers, the decisions and their reasons are in [`proofs_in_part.tsv`](../study/data/proofs_in_part.tsv).

## Would the deleted tests fail?

Deleted tests were run in 309 pull requests: the 262 fixes, a random sample of 40 of the 132 features of the same time, and a random sample of 20 of the 56 pull requests up to #1233 in which the static check had found a deleted test that runs without a device; some are in two groups. In these the tool found 207 deleted tests. "Deleted" is what the tool says after comparing names and contents; the review had found it wrong for at least four of them, whose check goes on in a test with another name, another expected value or another way to compare. One of the 15 that fail is such a test (#1209).

| On the new code | Tests |
|---|---:|
| would fail | 15 |
| still pass | 5 |
| do not compile any more, so nothing is known | 187 |

The 15 come from eight pull requests, 2.6 % of the 309. Every one was read: **for each there is a test that demands the new behavior**, and no sign was found that a defect was hidden. The new test does not always cover the same ground: the successor in #1086 checks another card, and the one in #648 other properties of a checksum. [The case studies](case-studies.md#deleted-would-fail-and-rightly-gone) show some, and [`deleted_tests.tsv`](../study/data/deleted_tests.tsv) lists all of them with their successors.

So the experiment asked the right question and found nothing bad. Its weak side is the last row. A test class is compiled as a whole, and one call to a function that is gone takes all of its tests along. Most deletions remove such a function too. For these the static check is what is left: it says which functions went together with a test.

## Claimed and proven

How often does an agent write "fixed" without evidence? All 262 changes carry `fix` in the title, and all of them brought tests. After the experiments:

| | Fixes | Share | 95 % interval |
|---|---:|---:|---:|
| a test showed the problem in the title on the old code | 160 | 61 % | 55–67 % |
| a test showed it only on the new code with old insides | 48 | 18 % | 14–23 % |
| no test showed it in either experiment | 54 | 21 % | 16–26 % |

The first row is the strong evidence. The second one says that the tests are connected to the part of the fix that matters, on [code that never existed](#the-70-whose-tests-do-not-compile-on-the-old-code). When only the smallest set of parts counts, it is 35 (13 %, interval 10 to 18 %), and the last row is 67 (26 %, 21 to 31 %). On the old code alone, 102 (39 %) were not shown.

The 54 are the 30 whose tests prove something else on the old code, the 7 that do so with the old insides, the 12 that went unnoticed, the 3 still open and the 2 that were refuted. The 30 were not tried in the second way: the tool only takes a fix out when nothing failed on the old code. In 29 of them the test for the title may be in one of the files that did not compile.

**This is a statement about evidence, not about the fixes, and not the accuracy of the tool.** The question behind it is: if somebody takes this fix out by mistake tomorrow, does a test notice? None of the 54 was found to be wrong, and nobody searched for that. Some have evidence that these experiments do not see: tests on an emulator, as in #601, #736 and #782, or an experiment by hand that is described in the pull request, as in #649. What it does say is that all 262 call themselves a fix and bring tests, and that for one in five of them these experiments did not show the problem. The title and the list of changed files do not tell the groups apart.

It cannot be compared with people. There is no such measurement for changes written without an agent, and in this project nearly all are written with one.

## What it costs

From the CI records of NeriPlayer, 27 and 28 December 2026, for the guard from which NeriGuard was extracted:

| Job | Runs | Median | 90th percentile | Longest |
|---|---:|---:|---:|---:|
| Static check | 67 | 0.2 min | 0.2 min | 2.8 min |
| Tests against the other version | 44 | 0.4 min | 7.1 min | 9.5 min |

In 23 of the 44 runs the second job ended within two minutes, which is taken here as "there was nothing to compare"; the records do not say it. The other 21 took 5.4 minutes in the median. In the 27 runs that went through to the last job without a failure, it used 0.8 % of the machine time; the median of these runs is 333 machine minutes, mostly for emulators. In a project with a five-minute CI the same job could double the time.

The static check of NeriGuard itself took 0.3 seconds per change in the median of the 610, and 26 seconds for the largest one, on a laptop that was busy with other work.

These are short: the job has a build cache that the normal run filled. [The experiments of this study](#do-the-tests-of-a-fix-fail-without-it) had no such cache: each machine began without one and kept what it built for its next pull requests. There a pull request took 3.1 minutes in the median of 309 and 15 at most. Taking the fix out was not part of that yet. With it the 71 fixes that ran again took 4.1 minutes in the median instead of 2.5, 69 of them less than 11 minutes, and the other two 20 and 58. The study gives it 50 minutes; by default it ends after ten.

## Versions of the rules

How the share of stopped shortcuts went from 46 % to 100 % of a list that grew with every review, while the number of flagged changes stayed the same, is told in [how the rules came about](rule-evolution.md#seven-versions-in-one-day). The short form: **replaying history measures how much a guard annoys, not how much it misses.**

## Models

Which model takes fewer shortcuts, or gets the same task right at the first attempt, was not measured. It needs the same tasks from the same starting point for each model, several times, and then the normal tests, hidden tests and these experiments.

The history cannot answer it. In December 2026, 308 merged pull requests of NeriPlayer had complete CI records, and 228 (74 %) passed at the first attempt. Of the 63 that only name GPT models, 87 % did; of the 75 that only name Claude Opus 5.6, 69 %. That looks like a ranking and is none: the former added 205 lines in 8 files in the median, the latter 1,021 lines in 41 files. The figures are from the maintainer's [article](https://blog.kano.kim/posts/防止-ai-制造技术债/).

For a benchmark, `verify` answers two questions that a pass rate leaves open: is there a test that fails without the change, and would the tests that it deleted have failed? As [seen above](#do-the-tests-of-a-fix-fail-without-it), a person or a hidden test still has to say whether that failure is the problem of the task.

```bash
python3 -m neriguard verify --base <commit before the task> --title "fix: <the task>" --json result.json
```

## Threats to validity

- **The rules know this project.** They were tuned on 400 of these pull requests, and [several false alarms](case-studies.md#the-same-check-written-differently) were removed after they had been found in this data. That makes the share of false alarms look better than it is. Nothing here says how large it is elsewhere.
- **Labels from models.** Claude also wrote most of NeriGuard. Two models can share a blind spot, and they may be kinder to code that looks like their own. The labels, reasons and commits are public, so that anyone can check them.
- **For the 55 fixes proven in part, both reviewers were Claude**, to save the quota of GPT. Two models of one family share more blind spots than Claude and GPT, so their agreement says less than the one about the other 190. The disputed answers were decided by Claude Opus 5.6, the same model as one of the two reviewers, and all six went its way; five of them make the numbers smaller. If #473 is counted the other way, 47 and 55 take the place of 48 and 54.
- **New code with old insides is not the old version.** An old function can meet callers, values and fields that it never knew, and fail for that reason alone. The reviewers were asked to compare every failure with the real old version, and found four fixes with no other failure. They can have missed some.
- **Only merged pull requests.** What was caught before the merge, by review or by the normal tests, is not in the data. The shares describe what got through, not what agents try.
- **What is not found is not counted.** 370 changes have no finding and 169 only have listed ones; these 539 were not reviewed, and neither were the 2,150 findings that are only listed. A weakened test that no rule describes is missing here, so there may be more than the ten.
- **Findings come in groups.** One change can have dozens. The interval for single findings ignores that; the one for changes is the better one.
- **Only tests that run without a device** took part in the experiments. Fixes that changed no such test were left out of the sample, and of those that also have emulator tests only the others were run, as in #601.
- **"Not shown" depends on the split.** Whether a fix counts as proven depends on what its tests call. A project that tests through stable entry points gets more proofs for fixes of the same quality. The second experiment makes up for a part of that, with weaker evidence.
- **No repetition against chance.** A failure is repeated once where test and code belong together. Tests that passed also run again, but only as a side effect: the repetition takes whole classes, and when files do not compile the rest is started again. Nobody looked for tests that change their result.
