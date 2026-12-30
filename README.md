# NeriGuard

[![CI](https://github.com/cwuom/NeriGuard/actions/workflows/ci.yml/badge.svg)](https://github.com/cwuom/NeriGuard/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![No dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue)](LICENSE)

NeriGuard is a software quality assurance framework designed to preserve the integrity of automated testing in AI-assisted software development.

It combines static detection of test weakening, bidirectional cross-version test execution, deleted-test replay, and intent-aware regression verification.

The framework was developed through practical experience maintaining NeriPlayer, an actively maintained open-source music player, under highly parallel AI-assisted development workflows.

## The problem

A coding agent that is told "make the tests pass" can fix the code. It can also delete the test, skip it, expect whatever the code returns now, catch the assertion error, raise the limit that was exceeded, or edit the script that measures it. Each of these ends in the same green check and the same message: "fixed, all tests pass".

Both versions of the code are in git, so the difference can be computed. NeriGuard asks two questions about every change:

1. **Did it get easier to pass?** `neriguard check` compares two commits as text and runs nothing.
2. **Do the tests say what the change claims?** `neriguard verify` runs the tests of one version on the code of the other, and new tests on code that answers wrongly.

It does not decide whether the code is good. It shows where a green result means less than it seems, and leaves the decision to a person.

## What it does

| Capability | What it finds | Command |
|---|---|---|
| **Test weakening detection** | tests that were deleted, skipped, emptied, or check less than before, also through a helper or a table of input | `check` |
| **Worthless tests** | new tests that cannot fail, only ask their own mock, or search the source instead of running it | `check`, `audit` for all tests of a project |
| **Quality ratchet** | coverage floors, warning limits and your own budgets that moved in the lenient direction, checks that CI no longer starts, `\|\| true` | `check` |
| **Concealment** | shipped code that silences a warning, swallows an error, asks whether it runs in a test, or has a path of its own for a value of the tests | `check` |
| **Regression proof** | fixes whose tests also pass without the fix | `verify` |
| **Wrong answers** | new tests that still pass when every function they call gives a wrong result or does nothing, also when a change only adds tests | `verify` |
| **Behavior preservation** | refactorings after which the old tests fail | `verify` |
| **Deleted-test replay** | deleted tests that would fail on the new code | `verify` |
| **Evidence report** | one Markdown page from the JSON that `check` and `verify` write, with every run, count and commit | `report` |
| **GitHub Actions integration** | a check that a pull request cannot edit | [action](docs/github-actions.md) |

The static check reads Kotlin, Java, Python, JavaScript, TypeScript, Go, Swift and Rust tests, in Rust also those that stand beside the code. The experiments work with Gradle, pytest and every tool that writes JUnit XML.

## An example

A cart takes its discount off every single price instead of off the total. The fix comes with a test, and all tests are green:

```diff
 def total(prices, discount):
-    return sum(price - discount for price in prices)
+    return sum(prices) - discount
```

```python
def test_discount():
    assert total([10], 2) == 8
```

```console
$ python3 -m neriguard verify --base main --title "fix(cart): count discounts once"
**Regression proof:** the tests of this fix also pass without it.

## ❌ The changed tests also pass without the change

They do not show that anything was fixed. Write a test that fails on the old code, at the place where users meet the problem.

- **test_price** (2)
  - `test_total`
  - `test_discount`
```

A cart with one item has the same total in both versions. The test would not have found the bug and will not find it when it comes back, and neither the diff nor the normal test run says so. With `total([10, 5], 2) == 13` the answer changes:

```console
**Regression proof:** a test fails without the fix and passes with it.

- **test_price** (1)
  - `test_discount: assert 11 == 13`
```

## Quick start

Python 3.11 or newer, no packages:

```bash
git clone https://github.com/cwuom/NeriGuard
export PYTHONPATH="$PWD/NeriGuard"
cd your-project
python3 -m neriguard check --base origin/main --title "fix: the title of the change"
```

The exit code is 0 when nothing needs a decision, 1 when something does, and 2 when the check could not run or its tests broke off for a reason outside of the change, for example without a network.

To see what it would have said about your last 100 merged changes, before you add it to anything:

```bash
python3 -m neriguard history --last 100
```

When a rule would have asked all the time, because the project has other habits, the answer ends with the settings to start with.

To see which of your tests have never checked anything:

```bash
python3 -m neriguard audit
```

For a repository on GitHub, copy the two files in [`examples/workflows`](examples/workflows) and read [GitHub Actions](docs/github-actions.md) first: the static check uses an event that has to be allowed.

`verify` swaps files of the checkout while it runs and puts them back. Run it in CI or in a worktree of its own.

## What was measured

On [NeriPlayer](https://github.com/cwuom/NeriPlayer), where coding agents write most of the code, and on its [desktop version](https://github.com/cwuom/NeriPlayer-Desktop):

| Question | Answer |
|---|---|
| How many of 610 merged changes weaken tests? | With version 1.0.0, 43 (7.0 %) are flagged for their tests, 71 (11.6 %) for anything. After review 10 (1.6 %) are real |
| How often is the static check wrong? | With version 1.0.0, 21 % of the 217 findings that ask for a decision; in 14 of the 71 flagged changes all of these are wrong |
| And in a project that the rules were not tuned on? | About three in ten: 16 of 52 findings in 40 random changes of the desktop version, which is TypeScript, Vue and Rust. It asked about 160 of 517 changes there, without any settings. The causes are repaired, which brings it to 112 changes, but nobody has measured the repaired rules on a third project |
| Which shortcuts does it stop? | Of 90 made-up shortcuts that nobody who worked on the rules had seen, it stops 54 (60 %; version 1.0.0: 26). Of 55 honest changes that look similar it stops 9 (16 %; 1.0.0: 14), eight of them because a test really went away |
| Do the tests of a fix fail without it? | 262 fixes: yes for 190 (73 %); 2 have only tests that pass without it. For 70 nothing failed and some tests do not compile on the old code; in 55 of these a test fails when parts of the fix are taken out of the new code |
| And do they show the problem that the title names? | For 160 of the 262 (61 %), according to two AI models that read the proofs; where the title is only a summary, the commit message counted. For 48 more (18 %) a test shows it only on new code with old insides, which is weaker evidence. For 54 (21 %) no test did |
| Would the deleted tests fail now? | Of 207 that the tool found deleted, 15 would, and for each of the 15 there is a test of the new behavior. 187 no longer compile, so nothing is known about them |
| What does it cost? | Seconds for `check`; for `verify` 3.1 minutes in the median of 309 pull requests of a large Android project |

Both projects have the same maintainer, and the rules were tuned on part of the first. The findings were reviewed by AI models and not by independent people, and AI models made up the shortcuts. Start with `history` on your own repository, and let the check only report for a while before it may stop anything. [All results, with intervals and what may be wrong with them](docs/results.md)

## Documentation

In the order in which it is worth reading:

| | Document | Answers |
|---:|---|---|
| 1 | [Results](docs/results.md) | How often do changes weaken tests? How often is the tool wrong? What does it cost? |
| 2 | [Case studies](docs/case-studies.md) | What do real findings look like, and real false alarms? |
| 3 | [How it works](docs/how-it-works.md) | What is compared, what counts as proof, and what does not? |
| 4 | [What it cannot see](docs/limits.md) | Which shortcuts still get through? |
| 5 | [How the rules came about](docs/rule-evolution.md) | Which gates were tried before, how were they bypassed, and what changed? |
| 6 | [GitHub Actions](docs/github-actions.md) | How do I set it up so that a pull request cannot edit its judge? |
| 7 | [Settings](docs/configuration.md) | How do I tell it about my project? |
| 8 | [How much is left to read](docs/review-load.md) | With review bots and NeriGuard, what does a person still have to read, and what is missed? |

[`study/`](study) has the data and the scripts behind every number. [`tests/`](tests) has the shortcuts and honest changes that define the rules.

## Related work

Mutation testing measures how much a test suite notices; NeriGuard looks at whether a *change* made it notice less, and whether a new test notices when the change is missing. The two complement each other.

Work on coding agents that game their tests mostly builds benchmarks: [EvilGenie](https://arxiv.org/abs/2511.21654), [the Reward Hacking Benchmark](https://arxiv.org/abs/2605.02964), [SpecBench](https://arxiv.org/abs/2605.21384), [RewardHackingAgents](https://arxiv.org/abs/2603.11337), and [BenchJack](https://arxiv.org/abs/2605.12673), which audits the benchmarks themselves. They ask how often a model takes a shortcut in a prepared task. NeriGuard sits at the other end, in the pull requests of a project, where nobody knows in advance which change took one.

## Citation

The metadata is in [`CITATION.cff`](CITATION.cff); GitHub shows it under *Cite this repository*.

```bibtex
@software{neriguard,
  author  = {cwuom},
  title   = {{NeriGuard: Automated Test Integrity Verification for AI-Assisted Software Development}},
  year    = {2026},
  version = {1.1.0},
  url     = {https://github.com/cwuom/NeriGuard}
}
```

The article [How I keep AI from producing technical debt in a large Android project](https://blog.kano.kim/posts/防止-ai-制造技术债/) (in Chinese) describes the gates that came before.

## Use of AI

Code and documents were written with AI models (Claude Opus 5.6, reviewed by GPT-6.3-astra) under the direction of the maintainer. The labels of the study were assigned by the same models and not by independent people; [the results](docs/results.md) say so wherever it matters.

## License

Code: [GPL-3.0-only](LICENSE). Documents and data in `docs/` and `study/data/`: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
