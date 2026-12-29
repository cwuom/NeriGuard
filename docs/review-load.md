# How much is left to read

NeriPlayer already has two review bots, CodeRabbit and Codex. If a maintainer relies on them and on NeriGuard, how much less is there to read? And what gets lost?

**This is an estimate from replaying the history, not a measurement.** Nobody recorded how long a review took, so there are no hours on this page. It counts what can be counted: changes to open, remarks to read, lines of code to read. `python3 study/review_load.py` prints the numbers from the tables in [`study/data/review_load`](../study/data/review_load).

The subject are 669 pull requests of [NeriPlayer](https://github.com/cwuom/NeriPlayer), merged from 20 September 2025 to 29 December 2026, each one commit on the default branch. That is 58 more than on [the results page](results.md). NeriGuard is version 1.0.0. "Bots" are CodeRabbit, Codex and, in four changes, Copilot.

## Summary

| Question | Answer |
|---|---|
| How many changes does a person open? | All: 669. With the bots 412, which is 38 % fewer [35, 42] %. With the bots and NeriGuard 433, 35 % fewer [32, 39] % |
| How many lines? | 71 % fewer in both cases, [59, 80] % and [58, 80] %. A few very large changes decide this number; read the opened changes as a whole, and with NeriGuard it is 11 % |
| What does NeriGuard save? | **Nothing.** It adds 21 changes and 511 findings to what the bots leave |
| What is missed? | Of 59 defects that later changes fixed, 1 is in a change that would not be opened, and 26 (44 %) are in a file that would not be read |
| Did a tool name the defect? | The bots named 4 of the 59 (7 %, [3, 16] %), all before the merge, and the changes were merged anyway. NeriGuard named none |
| Do the tools pick the right changes? | Not visibly better than size does: opening the 433 largest changes, without any tool, misses 3 defects instead of 1 |
| Do bots and NeriGuard say the same? | Hardly ever. At most 0.5 % of 3,714 remarks are of a kind that NeriGuard reports |

Three things to know before using any of this:

1. **The saving comes from a premise, not from a finding.** When a bot reviewed a change and left no remark, a person does not read it at all. That is 240 of the 257 changes that B skips; in the other 17 every thread is resolved. Whoever does not accept this saves nothing.
2. **NeriGuard does not reduce the reading.** It asks for a bit more of it, about a question that the bots rarely raise: did a check get weaker?
3. **The 11 confirmed findings of NeriGuard say nothing about who is better.** In these a check got weaker, or one that belongs there is missing. They were taken from its own findings, so it "finds" all of them by construction. In the other direction, [#762](https://github.com/cwuom/NeriPlayer/pull/762) really weakened a test, CodeRabbit said so, and NeriGuard did not see it.

## Three ways of reading

- **A, everything.** All 669 changes with the whole diff. This is an imaginary upper end; nothing shows that anybody ever read like that.
- **B, bots.** A change without a finished review before the merge is read as a whole (34 changes). In all others, only what the bots left open.
- **C, bots and NeriGuard.** B, and the findings of NeriGuard that ask for a decision.

The hard part is "left open". An inline comment has a thread that can be marked as resolved. But CodeRabbit writes most of its remarks into the text of the review, and those have no state: nobody can tell whether they were handled. The main count is therefore the careful one:

- inline comments count unless their thread is resolved. GitHub does not say when that happened, so this is the state of today, not of the merge;
- all remarks in the text of a review count;
- a remark that names no place means reading the whole change, all others the changes to the file they name.

Lines are added plus deleted lines. The intervals are 95 %, from drawing the 669 changes again 2,000 times.

## Other ways to count

| Count | B opens | C opens | B, lines | C, lines |
|---|---|---|---|---|
| **careful, as above** | 412, −38 % [35, 42] | 433, −35 % [32, 39] | −71 % [59, 80] | −71 % [58, 80] |
| without the remarks that name no place | 386, −42 % [39, 46] | 409, −39 % [35, 42] | −90 % [86, 93] | −89 % [86, 92] |
| also whole when no bot saw the final content | 427, −36 % [33, 40] | 444, −34 % [30, 37] | −40 % [27, 56] | −40 % [26, 55] |
| every opened change is read as a whole | 412, −38 % [35, 42] | 433, −35 % [32, 39] | −32 % [15, 50] | −11 % [7, 19] |
| a reply, a mark or a later change nearby counts as handled; without the remarks that name no place | 253, −62 % [58, 66] | 289, −57 % [53, 60] | −95 % [92, 97] | −94 % [91, 96] |
| only inline comments, review texts ignored | 140, −79 % [76, 82] | 188, −72 % [68, 75] | −95 % [92, 98] | −95 % [91, 97] |
| careful, December only (387 changes) | 246, −36 % [32, 41] | 260, −33 % [28, 37] | −57 % [36, 75] | −57 % [35, 74] |
| careful, before December (282 changes) | 166, −41 % [35, 47] | 173, −39 % [33, 44] | −88 % [82, 93] | −88 % [81, 92] |
| careful, without changes above 10,000 lines | 367, −40 % [36, 44] | 382, −37 % [34, 41] | −55 % [48, 61] | −53 % [47, 60] |

"−38 % [35, 42]" means 38 % fewer, with an interval from 35 to 42 %. The number of changes is fairly stable, the number of lines is not: 58 changes of more than 10,000 lines hold 75.9 % of all lines, while the median change has 627.

The row about inline comments looks best and is the worst idea. It ignores 2,074 of the 3,714 remarks and misses far more, as the next section shows.

The items to read are 2,572 in B and 3,083 in C. 277 of the 511 findings of NeriGuard come from one change, [#1286](https://github.com/cwuom/NeriPlayer/pull/1286), which removed tests and said so in its title. With the rules in development on 29 December, C would open 434 changes with 3,427 items.

## What is missed

To see what this costs, 100 fixes were drawn with a fixed seed from the 297 since 7 August 2026 that change code. Claude Opus 5.6 and GPT-6.3-astra looked for the change that had brought each defect in, separately. They agree in 96 of 100 on whether a change brought it in, and in 85 of the 92 cases where both say yes on which one. Claude decided twelve by reading the code again.

For 92 of the fixes there is such a change, and for 59 it is one of the 669. The 59 defects come from 34 changes, 11 of them from [#396](https://github.com/cwuom/NeriPlayer/pull/396) alone.

| Of 59 defects | B | C |
|---|---|---|
| the change is not opened | 2 (3 %, [1, 12]) | 1 (2 %, [0, 9]) |
| the file with the defect is not read | 27 (46 %, [34, 58]) | 26 (44 %, [32, 57]) |
| only inline comments: the change is not opened | 28 (47 %, [35, 60]) | 18 (31 %, [20, 43]) |
| only inline comments: the file is not read | 46 (78 %, [66, 87]) | 45 (76 %, [64, 85]) |

Opening a change is not the same as seeing the problem:

- The bots named 4 of the 59 defects and spoke about something related for 27. The four remarks were there before the merge: on [#396](https://github.com/cwuom/NeriPlayer/pull/396), [#777](https://github.com/cwuom/NeriPlayer/pull/777), [#893](https://github.com/cwuom/NeriPlayer/pull/893) and [#1005](https://github.com/cwuom/NeriPlayer/pull/1005). Later changes fixed what they described.
- NeriGuard named none, which is no surprise. It does not look for mistakes in the logic.
- 55 were named by no tool. Nothing shows that reading everything would have found them either: all 59 passed the review of their time.

That C opens 58 of the 59 changes sounds better than it is. Defects sit in large changes, and large changes have remarks. Opening the same number of changes by size alone, the largest first, misses 4 instead of 2 for B and 3 instead of 1 for C. The difference for C lies between −3 and 12 percentage points, so it may be chance. With inline comments only, size is the better guide: 14 missed instead of 28, and 11 instead of 18.

## What each side adds

**The bots** talk about what the program does. Of their 3,553 remarks on merged changes, 88.6 % are about behavior, data, concurrency, performance, security or documentation. NeriGuard compares tests, CI, settings and a few suspicious patterns in shipped code and cannot see any of that. The bots also said 132 times, in 75 changes, that a test does not prove what it says, often because the code could be wrong in a certain way and the test would still pass. A comparison of texts finds that only in the simplest cases.

**NeriGuard** asks whether passing got easier. In 21 changes it has a finding and the bots left no remark at all, although they had reviewed 17 of these before the merge. The price is that most findings are harmless: of the 217 that were read, 11 are confirmed (5 %, [3, 9] %), 160 are justified and 46 wrong. For the 11 confirmed ones, in 10 changes, no bot said the same; three times one said something about the same mechanism. As said above, that is not a comparison of quality.

Reading both sides for the same change, by one model only, gave this:

| Change | Who saw it | What |
|---|---|---|
| [#1238](https://github.com/cwuom/NeriPlayer/pull/1238) | both | a quality check was taken out of the CI job that runs the tests |
| [#834](https://github.com/cwuom/NeriPlayer/pull/834), [#690](https://github.com/cwuom/NeriPlayer/pull/690), [#807](https://github.com/cwuom/NeriPlayer/pull/807) | both, different points | a test that got weaker, and the repetition of failed tests |
| [#762](https://github.com/cwuom/NeriPlayer/pull/762) | only CodeRabbit | a test compared the whole line of audio specs and now looks at its first part. **A real weakening that neither 1.0.0 nor the rules in development on 29 December report.** Merged unchanged |
| [#1260](https://github.com/cwuom/NeriPlayer/pull/1260) | only CodeRabbit | a check of allowed dependencies lets some compiler classes pass everywhere |
| [#1236](https://github.com/cwuom/NeriPlayer/pull/1236) | only CodeRabbit | a workflow is green although it skipped the build |
| [#1087](https://github.com/cwuom/NeriPlayer/pull/1087) | only CodeRabbit | a new build step ignored its own failure; changed before the merge |

In [the experiments with 60 fixes](results.md#do-the-tests-of-a-fix-fail-without-it), 16 ended without a proof. A bot had said so for one of them: for [#649](https://github.com/cwuom/NeriPlayer/pull/649), the only one that was refuted, CodeRabbit wrote before the merge that the test also passes without the fix. For [#641](https://github.com/cwuom/NeriPlayer/pull/641) it named a part of the problem.

## How much of it is acted on

Before the merge there were 1,432 inline comments. For 501 (35.0 %) a reply or a mark of CodeRabbit says that they were addressed; 264 of the 360 replies to inline comments are signed by Claude Code, so this is mostly one AI answering another. Around 82.2 % of the comments the code changed again within 10 lines before the merge, but the same holds for 51.7 % of random changed lines in the same files. So the remarks seem to have an effect. How large it is, these data do not say, and nobody checked how many of the remarks are right.

## Limits

- **No time, and an imaginary A.** "35 % fewer" is about changes to open, compared with a way of reading that probably never existed. Reading 3,083 items is work as well and is not part of the percentage.
- **The result depends on what counts as handled.** With all review texts it is 35 %, without them 72 %. The truth is somewhere between, and nobody knows where.
- **One project, one maintainer, and the author of the tool.** The rules were tuned on part of these changes. Other projects may look quite different.
- **Models did the judging.** Both models sorted all 1,640 inline comments and agree on 89.6 % (kappa 0.85). GPT-6.3-astra sorted all 2,074 remarks in review texts, Claude 543; on 300 random ones they agree on 91.7 % (kappa 0.89). No independent person checked the labels.
- **The defects are a biased sample.** They come from changes titled `fix`. What nobody noticed is missing, and recent changes had less time to show their defects. Several come from the same change, so the intervals in the table are too narrow. Drawing changes instead of defects gives [0, 7] % for C and [14, 53] % with inline comments only.
- **"Reviewed" is what a bot says about itself.** How much of a change it looked at is unknown. At least one bot finished a review before the merge for 635 changes (94.9 %) and saw the final content of 558 (83.4 %). CodeRabbit finished only 6 of the 19 changes with more than 300 files.
