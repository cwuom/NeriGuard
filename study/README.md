# The study

Scripts and data behind [the results](../docs/results.md). The subject is [NeriPlayer](https://github.com/cwuom/NeriPlayer), an open-source music player.

| File | Content |
|---|---|
| `data/pull_requests.tsv` | the merged pull requests, one line each, with the commit on the default branch |
| `data/replay.jsonl` | result of the static check for each of them |
| `data/labels.tsv` | review of the findings that need a decision |
| `data/experiments/*.json` | report of `neriguard verify` for each sampled pull request |
| `data/versions.json` | seven versions of the original guard, judged with the cases of the last one |
| `data/ci_jobs.tsv` | durations of the CI jobs of NeriPlayer |
| `collect.py` | makes `pull_requests.tsv` |
| `replay.py` | makes `replay.jsonl` |
| `sample.py` | draws the samples; seeds and sizes are fixed in the file |
| `verify.toml` | settings of the experiments |
| `summarize.py` | prints every number that the results page uses |

The replay needs a clone of NeriPlayer and a few minutes. The experiments compile an Android app several times for each pull request and run in GitHub Actions: start the workflow `Study` with the part you want.

```bash
git clone https://github.com/cwuom/NeriPlayer /tmp/NeriPlayer
python3 study/replay.py /tmp/NeriPlayer study/data/replay.jsonl --jobs 8
python3 study/summarize.py
```
