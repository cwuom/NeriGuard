# GitHub Actions

Two workflows, because the two parts have opposite needs. The static check must not be editable by the pull request and never runs its code. The experiments have to run its code and must therefore have nothing worth stealing.

## The static check

Copy [`examples/workflows/neriguard.yml`](../examples/workflows/neriguard.yml):

```yaml
name: NeriGuard

on:
  pull_request_target:
    types: [opened, synchronize, reopened, edited, ready_for_review]

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      # Without a ref this is the default branch, not the pull request
      - uses: actions/checkout@v5
        with:
          persist-credentials: false
      - uses: cwuom/NeriGuard@v1
```

`edited` is in the list because the title decides what the change has to show. Whoever corrects a title gets a new result.

### `pull_request_target` has to be allowed first

Since 2 December 2026 GitHub blocks `pull_request_target` in public repositories unless a policy allows it ([announcement](https://github.blog/changelog/2026-11-02-pull_request_target-blocked-by-default-december-2)). Create one under *Settings → Actions → Policies* that allows the event for this workflow file only. Without it the run ends before it starts.

The event is blocked for a good reason: workflows that use it run with the rights of the repository, and many of them check out and run the code of the pull request. **Never add a `ref` of the pull request to the checkout of this workflow, and never run anything from it.** NeriGuard fetches the commits of the pull request and reads them with `git cat-file`.

If you prefer not to use the event at all, `on: pull_request` works as well. The settings still come from the base commit, but the workflow file itself comes from the pull request, so a change could remove the step. For a repository where only trusted people and their agents open pull requests this is often enough, because the removal is visible in the diff.

### Should it block a merge?

A finding means that a person should look. Of the 668 merged changes of NeriPlayer, 69 (10.3 %) had one that asks for a decision, and most of those were legitimate, see [the results](results.md). A required check that is often wrong is bypassed without looking. NeriPlayer does not require it. A red result costs one look, and the fix is either to change the code or to merge anyway.

In a project that the rules have not seen, expect more. In [the first one that it was tried on](results.md#another-project), three in ten findings were wrong. So start in three steps:

1. `python3 -m neriguard history --last 100` on your machine shows what it would have said. When a rule asks all the time, the answer ends with settings for it.
2. `fail: false` in the workflow for some weeks: it reports and stays green. Read what it says and set rules that do not fit to `look` or `off`.
3. Remove `fail: false` when you agree with most of what it asks.

## The experiments

Copy [`examples/workflows/neriguard-verify.yml`](../examples/workflows/neriguard-verify.yml) and set your tests up as in your normal CI job before the last step:

```yaml
on:
  pull_request:
    types: [opened, synchronize, reopened, edited]

permissions:
  contents: read

jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
        with:
          ref: ${{ github.event.pull_request.head.sha }}
          fetch-depth: 0
          persist-credentials: false
      # ... install what your tests need ...
      - uses: cwuom/NeriGuard@v1
        with:
          command: verify
          json: ${{ runner.temp }}/verify.json
```

This one uses `pull_request`: pull requests from forks get a read-only token and no secrets. `edited` is there for the same reason as above. Without it, a title that turns from `feat:` into `fix:` keeps the result of a feature.

A change without tests is recognized in a second, and so is one whose new tests call nothing that could [give a wrong answer](how-it-works.md#wrong-answers). To skip an expensive setup as well, ask first. In doubt, for example when a test helper was deleted, the answer is `compare=true`:

```yaml
      - id: plan
        shell: bash
        env:
          BASE: ${{ github.event.pull_request.base.sha }}
          PYTHONPATH: ${{ runner.temp }}/NeriGuard
        run: |
          git clone -q --depth 1 --branch v1 https://github.com/cwuom/NeriGuard "$PYTHONPATH"
          python3 -m neriguard verify --base "$BASE" --plan | tee -a "$GITHUB_OUTPUT"
      - if: steps.plan.outputs.compare == 'true'
        # ... the expensive setup, and the same condition on the step that verifies
```

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `command` | `check` | `check` or `verify` |
| `title` | title of the pull request | says whether the change is a fix or a refactoring |
| `base` | base of the pull request | the merge base is computed from it. When `verify` runs on the merge commit that GitHub makes by default, it compares with the first parent instead, unless this input is set |
| `head` | head of the pull request | only for `check`; `verify` takes what is checked out |
| `config` | `neriguard.toml` of the base commit | a file of the checkout to use instead |
| `fail` | `true` | `false` reports findings and stays green |
| `json` | `neriguard-report.json` | where to write the report |
| `python` | `python3` | Python 3.11 or newer |

The output `json` is the path of the report. The report is also shown on the summary page of the run, and each finding that needs a decision is an annotation on its file.

## Pinning

`@v1` follows the fixes of version 1. For a gate it is reasonable to pin a commit instead (`cwuom/NeriGuard@<commit>`), because whoever can move the tag can change the judge.

## Other CI systems

There is nothing GitHub-specific in the tool itself:

```bash
git fetch origin main
python3 -m neriguard check --base origin/main --title "$TITLE" --json report.json
```

The exit code is 0 when nothing needs a decision, 1 when something does and 2 when the check could not run. Treat 2 as a failure: a guard that did not run has not found anything.
