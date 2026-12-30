# The study

Scripts and data behind [the results](../docs/results.md) and [the estimate of what is left to read](../docs/review-load.md). The subject is [NeriPlayer](https://github.com/cwuom/NeriPlayer), an open-source music player.

| File | Content |
|---|---|
| `data/pull_requests.tsv` | the merged pull requests that are one commit on the default branch, up to the morning of 29 December 2026, one line each |
| `data/replay.jsonl` | result of the static check for each of them |
| `data/labels.tsv` | review of the findings that need a decision: the label of each reviewer, the final one and the reason |
| `data/samples.json` | the pull requests of the experiments, so that a later change of the tool cannot change them: `fixes` and `deletions` are the first samples (60 and 20), `features` a sample of 40, `tests` a sample of 60 with any title that touch unit tests, and the other 202 fixes follow from the list of pull requests |
| `data/experiments/*.json` | report of `neriguard verify` for each of these pull requests |
| `data/proofs.tsv` | for each fix with a proof: does a failing test check the problem in the title, or, where the title is a summary, one from the list in the commit message? The answer of each reviewer, the final one, the test that decided it, and the reason (by gpt-6.3-astra) |
| `data/experiments_in_part/*.json` | reports of a second run for the fixes in which nothing failed on the old code, [with the fix taken out part by part](#the-second-run) |
| `data/proofs_in_part.tsv` | the same question for each fix that this run proved in part, once for all insides taken out (`label`) and once for the smallest set (`small`): the answers of both reviewers, the final one, the test, the reason, and for the six disputed fixes the reason of the decision |
| `data/proofs_in_part/*.tsv` | the answers of the two reviewers as they handed them in |
| `data/deleted_tests.tsv` | the deleted tests that would fail on the new code, with their successors |
| `data/versions.json` | seven versions of the original guard, judged with the cases of the last one |
| `data/ci_jobs.tsv` | durations of the CI jobs of NeriPlayer |
| `data/1.1/neriplayer.jsonl`, `data/1.1/neriplayer-1.0.0.jsonl` | what version 1.1 and version 1.0.0 say about the same pull requests, [explained below](#version-11) |
| `data/1.1/desktop.jsonl`, `desktop-frozen.jsonl`, `desktop-1.0.0.jsonl` | the same for 517 changes of NeriPlayer-Desktop: version 1.1, its rules from before anybody had read the findings, and version 1.0.0 |
| `data/1.1/labels.tsv` | 178 findings of version 1.1 that two reviewers read |
| `data/1.1/wrong-answers.jsonl` | what new tests say to wrong answers of the code, in 30 pull requests of NeriPlayer, [explained below](#new-tests-and-wrong-answers) |
| `data/review_load/*.tsv` | what the review bots and NeriGuard said about 669 pull requests, [explained below](#what-is-left-to-read) |
| `collect.py` | makes `pull_requests.tsv` |
| `replay.py` | makes `replay.jsonl` |
| `sample.py` | holds the seed and the sizes, and prints the samples; `sample.py draw` draws them again and compares |
| `experiments.py` | makes the reports in `experiments/`: checks each pull request out and runs `neriguard verify` |
| `verify.toml` | settings of the experiments |
| `tricks/dev-*.json`, `tricks.py` | made-up changes with a known answer for the static check, and the script that counts what it finds |
| `tricks/blind-*.json` | the same, written by somebody who does not know the rules: `blind-1` was used for practice afterwards, `blind-2` and `blind-3` were measured once with the finished rules |
| `tricks/verify-python.json` | the same for the experiments: fixes whose tests need something new, half of them with a test that does not notice the fix |
| `summarize.py` | prints the counts, shares, intervals and times of the results page |
| `second_version.py` | prints the numbers of version 1.1 on the results page |
| `review_load.py` | prints the numbers of [How much is left to read](../docs/review-load.md) |

The replay needs a clone of NeriPlayer and a few minutes. The experiments compile an Android app several times for each pull request and run in GitHub Actions, on twelve machines: start the workflow `Study` with the part you want, or with the numbers of single pull requests.

The reports in `data/experiments/` were made on 27 December 2026 with the commits `1634778` and `a9e1c91` (869, 917 and 943, which were repeated because a download had failed the first time) for the first 76 pull requests, and on 29 December with version 1.0.0 for the others. The last of the twelve machines was stopped by GitHub twice before it could save anything, so its eleven pull requests ran once more on a machine each. Version 1.0.0 adds one entry to such a report: files that do not compile and new tests without a result are also listed when another test proves the fix. The table of the runs in these reports has them as `not_compiling`.

```bash
python3 study/summarize.py
git clone https://github.com/cwuom/NeriPlayer /tmp/NeriPlayer
python3 study/replay.py /tmp/NeriPlayer /tmp/replay.jsonl --jobs 8
```

The findings in the second file should be those of `data/replay.jsonl`; the times differ from machine to machine.

## The second run

72 of the 262 fixes were not proven in the first run: 70 with tests that do not compile on the old code, and 2 whose tests pass there. On 29 December 2026 the workflow ran again for 71 of them (run 52453961730), with the commit `830c817`, which can take a fix out of the new code. The reports still say version 1.0.0, because the number had not been raised yet. #1296 was not among them and keeps its result, `unprovable`. The first reports stay where they are; `summarize.py` prints both runs.

The 55 fixes that came out as `proven-in-part` were read by Claude Opus 5.6 and Claude Sonnet 5.6, who did not see each other's answers. The first time it had been Claude and GPT. Both got the same instructions, 263 failing tests with their source, and the parts that were out. The question was the one of `proofs.tsv`, with two more rules: the failure has to be what the old version did as well, and a test that the change did not touch does not count. Claude Opus 5.6 decided the six disputed fixes after reading the code again, for `other` where the code did not settle it.

Commit `830c817` lists every test that fails with all parts out. Later versions list those that fail with the smallest set, which is what `small` is about.

## Version 1.1

```bash
python3 study/second_version.py
```

The replays say what each version finds in the same history, with the rules only and without running a test. NeriPlayer-Desktop is a second project of the same author, in TypeScript, Vue and Rust. No rule was tuned on it before its findings were read, and it was checked without a settings file.

The findings in `labels.tsv` were read by Claude Opus 5.6 and Claude Sonnet 5.6, who did not see each other's answers. Both got the same instructions and the whole change. Claude Opus 5.6 decided the eight disputed ones after reading the code again. The column `set` names the group:

| Set | What is in it |
|---|---|
| A | NeriPlayer: findings that need a decision and that version 1.0.0 did not have |
| B | NeriPlayer-Desktop: 40 changes that need a decision, drawn at random, with up to three findings of each |
| C | NeriPlayer: findings that are only listed |
| D | NeriPlayer-Desktop: more findings of the rules that came up rarely in B |

The reasons are written by the models. What B and D got wrong led to repairs, so `desktop.jsonl` is no longer a blind result. `desktop-frozen.jsonl` is.

### New tests and wrong answers

`wrong-answers.jsonl` has one line for each of the first 30 pull requests of the sample `tests`. On 29 December 2026 they ran on a Windows PC with real Gradle builds of the app. Four of them ran at the same time, next to other work, so the times are too long. Nothing but this experiment ran, and it asked every new and edited test, also those that the old code would have proven already. It had 3,000 seconds instead of the usual 600.

| Field | What it says |
|---|---|
| `number`, `commit` | the pull request |
| `rules` | the commit of NeriGuard that ran |
| `tests`, `asked`, `functions` | new and edited tests, those that call a function which can be found, and the functions that gave wrong answers |
| `failing_already` | asked tests that fail on this PC without any change. They also count as `noticed`, although they say nothing. `null` when that run was killed |
| `noticed`, `not_tried`, `decide`, `listed` | what became of the asked tests |
| `problem` | why there is no conclusion at all, if so |
| `seconds`, `seconds_without` | the time for the experiment, and for the same tests as they are, which includes building the app |
| `judged` | each test that needed a decision, read by Claude Opus 5.6: whether the finding is right, and why |
| `again` | the same numbers from a second run, with repaired rules |

The first runs asked for a decision about six tests, and all six tests were good. That led to repairs, so #493, #587, #589 and #640 are not blind results, and they ran a second time. The repairs only turn a finding into a milder answer, so the others did not run again. The rest of the sample is not in the file: the last 30 had been used to develop the rules. Eight of them (#861, #872, #882, #936, #941, #948, #959 and #1265) also ran with the rules of `2a518fc`, without a finding.

## What is left to read

```bash
python3 study/review_load.py
```

This needs nothing but the tables and takes a few seconds. `--rounds` sets how often the changes are drawn again for the intervals (2,000), `--data` reads the tables from another folder. The seed of the sample and of the intervals is in the script, and each run draws the sample again and compares.

| Table in `data/review_load/` | One line for each |
|---|---|
| `review_bots.tsv` | pull request: how far each bot got, why not further, how many remarks |
| `review_comments.tsv` | inline comment: place, category by keywords and by both models, reply, thread, distance to the next later change, the same for random lines of the file |
| `review_body_items.tsv` | remark in the text of a CodeRabbit review: the number of the review, a dot, and a running number |
| `review_files.tsv` | file with a remark or finding: changed lines and how many of each kind |
| `neriguard_findings.tsv` | finding that asks for a decision, by version 1.0.0 and by the rules in development on 29 December 2026 (`dev`) |
| `neriguard_labels.tsv` | reviewed finding of 1.0.0, a copy from `data/labels.tsv` that later versions do not change |
| `weakened.tsv`, `fix_experiments.tsv`, `content_overlap.tsv` | confirmed finding, fix with an experiment, pull request read side by side, each with the remarks that belong to it |
| `regressions.tsv` | drawn fix: the change that brought the defect in according to each model, the decision, and whether a tool had named it |

In a category, `test_weaker` is an existing test or failure that is let through, `test_empty` a test that proves nothing, and `gate_loose` a gate that misses something. For the state of a review, `head` means the final content, `earlier` an earlier version, and `after_merge` too late. An empty model column means that the model did not read the item.

The comments were read from GitHub on 29 December 2026. Their texts belong to others and are not here, only the numbers that lead to them, so the categories cannot be made again from this folder alone. The answers of GPT-6.3-astra come from a second run, because those of the first were lost with a temporary folder.
