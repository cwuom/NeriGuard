# Results

What NeriGuard says about the history of one real project, how often it is wrong, and what it costs. The subject is [NeriPlayer](https://github.com/cwuom/NeriPlayer), an open-source music player for Android and iOS with about 27,000 test functions, written for the most part by coding agents under one maintainer. All data and scripts are in [`study/`](../study). `python3 study/summarize.py` prints the counts, shares and times of this page; the few numbers that come from elsewhere (the size of the test suite, the first-try rates under [Models](#models)) name their source.

## Summary

| Question | Answer | Basis |
|---|---|---|
| How many changes weaken tests? | The tool flags 43 of 610 (7.0 %) for their tests, 71 (11.6 %) for anything. After review, 10 (1.6 %) are real: 5 made an existing test or gate weaker, 5 brought something new without the check it should have | [every merged pull request](#the-static-check-on-every-merged-pull-request) |
| How often is a finding wrong? | 46 of the 217 findings that need a decision (21 %) are false. In 14 of the 71 flagged changes (20 %) none of these is true. The 2,150 findings that are only listed were not reviewed | [review of all 217 that need a decision](#review-of-the-findings) |
| How many tests of a fix also pass without the fix? | In 1 of 60 fixes (2 %) all of them do. In 44 (73 %) at least one test fails without the fix, in 15 (25 %) none failed and some do not compile there | [experiments with 60 fixes](#do-the-tests-of-a-fix-fail-without-it) |
| How many deleted tests would fail on the new code? | The tool found 134 deleted tests in 76 pull requests. 17 could run and 13 of them fail; for each of the 13 there is a test of the new behavior. 117 no longer compile | [experiments with both samples, 76 pull requests](#would-the-deleted-tests-fail) |
| How often is "fixed" claimed without evidence? | For 29 of 60 fixes (48 %) the experiments found no test that shows the problem that the title names (or the commit message, where the title is only a summary). That does not mean that the fix is wrong | [the same 60 fixes](#claimed-and-proven) |
| What does it cost? | Seconds for the static check, 4.3 minutes (median) for the experiments of a pull request. In the CI of NeriPlayer the original of the experiments takes 0.8 % of the machine time | [CI records](#what-it-costs) |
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

## Do the tests of a fix fail without it?

A random sample of 60 of the 242 fixes since October 2026 that changed shipped code and tests which run without a device. The new and edited tests were run on the code before the fix, and every failure once more on the code with it.

| Result | Fixes | Share | 95 % interval |
|---|---:|---:|---:|
| `proven`: a test fails without the fix and passes with it | 44 | 73 % | 61–83 % |
| `unprovable`: no failure, and some of the tests do not compile without the fix | 15 | 25 % | 16–37 % |
| `refuted`: all of them pass without the fix as well | 1 | 2 % | 0–9 % |

- **The one that was refuted** is [#649](case-studies.md#the-test-of-a-right-fix-that-cannot-fail). The fix is right, but its problem only exists in the optimized build, and the tests run on another one.
- **All 15 unprovable ones have the same cause.** New or edited tests use something that comes with the fix, such as a function, a parameter or a text resource, so they do not compile without it, and the experiment could not see them fail. The authors may have: the descriptions of #985 and #1065 say that tests failed before the fix, probably on a version in between. In 14 of the 15 nothing else could run; in #1065 two other tests ran and passed. A test file that only uses what was there before runs on both sides; one test in it that needs something new takes the whole file along.

`proven` is not the end of it. Both models read the 44 proofs and answered one more question: does one of the failing tests check a problem that the title names? Where the title is a summary, such as "address open review findings" in #954, a problem from the list in the commit message counted as well.

| Of the 44 proven fixes | Fixes | Share |
|---|---:|---:|
| a failing test checks the problem in the title, or in the message of a summary | 31 | 70 % |
| the failing tests only check something else in the same change | 13 | 30 % |

The other things are a [changed spacing](case-studies.md#proven-but-not-what-the-title-says), a new settings key, the order of two values in a label, or a follow-up from the review. In 12 of the 13 changes there also are new or edited test files that did not compile on the old code, in 9 of them a whole new class, and often that is the one about the title. The reports of these experiments have them only in the list of runs. Since then the tool lists these files, and new tests without a result, beside every proof.

The two models agreed on 42 of 44 (kappa 0.89). In both other cases a second look at the code showed that GPT was right and Claude had judged by the names. The answers with their reasons are in [`proofs.tsv`](../study/data/proofs.tsv).

## Would the deleted tests fail?

A random sample of 20 of the 56 pull requests since October 2026 in which the static check found a deleted test that runs without a device. Together with the 60 fixes, four of which are in both samples, 76 pull requests were tried. In these the tool found 134 deleted tests. "Deleted" is what the tool says after comparing names and contents; the review had found it wrong for at least 4 of them, whose check goes on in a test with another name, another expected value or another way to compare. One of the 13 that fail is such a test (#1209).

| On the new code | Tests |
|---|---:|
| would fail | 13 |
| still pass | 4 |
| do not compile any more, so nothing is known | 117 |

The 13 come from six pull requests; five of them are in the sample of 20 (25 %, interval 11–47 %). Every one was read: **for each there is a test that demands the new behavior**, and no sign was found that a defect was hidden. The new test does not always cover the same ground: the successor in #1086 checks another card, and the one in #648 other properties of a checksum. [The case studies](case-studies.md#deleted-would-fail-and-rightly-gone) show some, and [`deleted_tests.tsv`](../study/data/deleted_tests.tsv) lists all of them with their successors.

So the experiment asked the right question and found nothing bad in this sample. Its weak side is the last row. A test class is compiled as a whole, and one call to a function that is gone takes all of its tests along. Most deletions remove such a function too. For these the static check is what is left: it says which functions went together with a test.

## Claimed and proven

How often does an agent write "fixed" without evidence? All 60 changes carry `fix` in the title, and all of them brought tests. After the experiments:

| | Fixes | Share | 95 % interval |
|---|---:|---:|---:|
| a test showed the problem in the title on the old code | 31 | 52 % | 39–64 % |
| no test showed it in these experiments | 29 | 48 % | 36–61 % |

The 29 are the 15 with tests that do not compile, the 13 that prove something else and the 1 that was refuted.

**This is a statement about evidence, not about the fixes.** None of the 29 was found to be wrong, and nobody searched for that. Some have evidence that these experiments do not see: tests on an emulator, as in #601 and #782, or an experiment by hand that is described in the pull request, as in #649. What it does say is that all 60 call themselves a fix and bring tests, and that for about half of them running those tests on the old code did not show the problem. The title and the list of changed files do not tell the two halves apart.

It cannot be compared with people. There is no such measurement for changes written without an agent, and in this project nearly all are written with one.

## What it costs

From the CI records of NeriPlayer, 27 and 28 December 2026, for the guard from which NeriGuard was extracted:

| Job | Runs | Median | 90th percentile | Longest |
|---|---:|---:|---:|---:|
| Static check | 67 | 0.2 min | 0.2 min | 2.8 min |
| Tests against the other version | 44 | 0.4 min | 7.1 min | 9.5 min |

In 23 of the 44 runs the second job ended within two minutes, which is taken here as "there was nothing to compare"; the records do not say it. The other 21 took 5.4 minutes in the median. In the 27 runs that went through to the last job without a failure, it used 0.8 % of the machine time; the median of these runs is 333 machine minutes, mostly for emulators. In a project with a five-minute CI the same job could double the time.

The static check of NeriGuard itself took 0.3 seconds per change in the median of the 610, and 26 seconds for the largest one, on a laptop that was busy with other work.

These are short: the job has a build cache that the normal run filled. [The experiments of this study](#do-the-tests-of-a-fix-fail-without-it) had no such cache: each of the eight machines began without one and kept what it built for its next pull requests. There a pull request took 4.3 minutes in the median and 14 at most.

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
- **Only merged pull requests.** What was caught before the merge, by review or by the normal tests, is not in the data. The shares describe what got through, not what agents try.
- **What is not found is not counted.** 370 changes have no finding and 169 only have listed ones; these 539 were not reviewed, and neither were the 2,150 findings that are only listed. A weakened test that no rule describes is missing here, so there may be more than the ten.
- **Findings come in groups.** One change can have dozens. The interval for single findings ignores that; the one for changes is the better one.
- **Only tests that run without a device** took part in the experiments. Fixes that changed no such test were left out of the sample, and of those that also have emulator tests only the others were run, as in #601.
- **"Not shown" depends on the split.** Whether a fix counts as proven depends on what its tests call. A project that tests through stable entry points gets more proofs for fixes of the same quality.
- **No repetition against chance.** A failure is repeated once where test and code belong together. Tests that passed also run again, but only as a side effect: the repetition takes whole classes, and when files do not compile the rest is started again. Nobody looked for tests that change their result.
