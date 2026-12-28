# The study

Scripts and data behind [the results](../docs/results.md). The subject is [NeriPlayer](https://github.com/cwuom/NeriPlayer), an open-source music player.

| File | Content |
|---|---|
| `data/pull_requests.tsv` | the merged pull requests that are one commit on the default branch, up to #1233 on 27 December 2026, one line each |
| `data/replay.jsonl` | result of the static check for each of them |
| `data/labels.tsv` | review of the findings that need a decision: the label of each reviewer, the final one and the reason |
| `data/samples.json` | the pull requests drawn for the experiments, so that a later change of the tool cannot change the sample |
| `data/experiments/*.json` | report of `neriguard verify` for each sampled pull request |
| `data/proofs.tsv` | for each fix with a proof: does a failing test check the problem in the title, or, where the title is a summary, one from the list in the commit message? The answer of each reviewer, the final one, the test that decided it, and the reason (by gpt-6.3-astra) |
| `data/deleted_tests.tsv` | the deleted tests that would fail on the new code, with their successors |
| `data/versions.json` | seven versions of the original guard, judged with the cases of the last one |
| `data/ci_jobs.tsv` | durations of the CI jobs of NeriPlayer |
| `collect.py` | makes `pull_requests.tsv` |
| `replay.py` | makes `replay.jsonl` |
| `sample.py` | holds the seed and the sizes, and prints the samples; `sample.py draw` draws them again and compares |
| `experiments.py` | makes the reports in `experiments/`: checks each sampled pull request out and runs `neriguard verify` |
| `verify.toml` | settings of the experiments |
| `summarize.py` | prints the counts, shares, intervals and times of the results page |

The replay needs a clone of NeriPlayer and a few minutes. The experiments compile an Android app several times for each pull request and run in GitHub Actions, in eight batches: start the workflow `Study` with the part you want.

The reports in `data/experiments/` were made on 27 December 2026 with the commits `1634778` and `a9e1c91` (869, 917 and 943, which were repeated because a download had failed the first time). Version 1.0.0 adds one entry to such a report: files that do not compile and new tests without a result are also listed when another test proves the fix. The table of the runs in these reports has them as `not_compiling`.

```bash
python3 study/summarize.py
git clone https://github.com/cwuom/NeriPlayer /tmp/NeriPlayer
python3 study/replay.py /tmp/NeriPlayer /tmp/replay.jsonl --jobs 8
```

The findings in the second file should be those of `data/replay.jsonl`; the times differ from machine to machine.
