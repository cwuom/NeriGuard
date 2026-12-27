# The study

Scripts and data behind [the results](../docs/results.md). The subject is [NeriPlayer](https://github.com/cwuom/NeriPlayer), an open-source music player.

| File | Content |
|---|---|
| `data/pull_requests.tsv` | the merged pull requests, one line each, with the commit on the default branch |
| `data/replay.jsonl` | result of the static check for each of them |
| `data/labels.tsv` | review of the findings that need a decision: the label of each reviewer, the final one and the reason |
| `data/samples.json` | the pull requests drawn for the experiments, so that a later change of the tool cannot change the sample |
| `data/experiments/*.json` | report of `neriguard verify` for each sampled pull request |
| `data/versions.json` | seven versions of the original guard, judged with the cases of the last one |
| `data/ci_jobs.tsv` | durations of the CI jobs of NeriPlayer |
| `collect.py` | makes `pull_requests.tsv` |
| `replay.py` | makes `replay.jsonl` |
| `sample.py` | holds the seed and the sizes, and prints the samples; `sample.py draw` draws them again and compares |
| `experiments.py` | makes the reports in `experiments/`: checks each sampled pull request out and runs `neriguard verify` |
| `verify.toml` | settings of the experiments |
| `summarize.py` | prints the counts, shares, intervals and times of the results page |

The replay needs a clone of NeriPlayer and a few minutes. The experiments compile an Android app several times for each pull request and run in GitHub Actions, in eight batches: start the workflow `Study` with the part you want.

```bash
git clone https://github.com/cwuom/NeriPlayer /tmp/NeriPlayer
python3 study/replay.py /tmp/NeriPlayer study/data/replay.jsonl --jobs 8
python3 study/summarize.py
```
