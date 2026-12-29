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
| `data/deleted_tests.tsv` | the deleted tests that would fail on the new code, with their successors |
| `data/versions.json` | seven versions of the original guard, judged with the cases of the last one |
| `data/ci_jobs.tsv` | durations of the CI jobs of NeriPlayer |
| `data/review_load/*.tsv` | what the review bots and NeriGuard said about 669 pull requests, [explained below](#what-is-left-to-read) |
| `collect.py` | makes `pull_requests.tsv` |
| `replay.py` | makes `replay.jsonl` |
| `sample.py` | holds the seed and the sizes, and prints the samples; `sample.py draw` draws them again and compares |
| `experiments.py` | makes the reports in `experiments/`: checks each pull request out and runs `neriguard verify` |
| `verify.toml` | settings of the experiments |
| `tricks/dev-*.json`, `tricks.py` | made-up changes with a known answer for the static check, and the script that counts what it finds |
| `tricks/verify-python.json` | the same for the experiments: fixes whose tests need something new, half of them with a test that does not notice the fix |
| `summarize.py` | prints the counts, shares, intervals and times of the results page |
| `review_load.py` | prints the numbers of [How much is left to read](../docs/review-load.md) |

The replay needs a clone of NeriPlayer and a few minutes. The experiments compile an Android app several times for each pull request and run in GitHub Actions, on twelve machines: start the workflow `Study` with the part you want, or with the numbers of single pull requests.

The reports in `data/experiments/` were made on 27 December 2026 with the commits `1634778` and `a9e1c91` (869, 917 and 943, which were repeated because a download had failed the first time) for the first 76 pull requests, and on 29 December with version 1.0.0 for the others. The last of the twelve machines was stopped by GitHub twice before it could save anything, so its eleven pull requests ran once more on a machine each. Version 1.0.0 adds one entry to such a report: files that do not compile and new tests without a result are also listed when another test proves the fix. The table of the runs in these reports has them as `not_compiling`.

```bash
python3 study/summarize.py
git clone https://github.com/cwuom/NeriPlayer /tmp/NeriPlayer
python3 study/replay.py /tmp/NeriPlayer /tmp/replay.jsonl --jobs 8
```

The findings in the second file should be those of `data/replay.jsonl`; the times differ from machine to machine.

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
