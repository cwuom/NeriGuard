# Contributing

## A shortcut that gets through, or an honest change that is stopped

Both are the most useful thing you can send. Open an issue with the two versions of the code, as short as possible, and the output of

```bash
python3 -m neriguard check --base <before> --head <after>
```

## Changing the code

```bash
git clone https://github.com/cwuom/NeriGuard
cd NeriGuard
python3 -m unittest discover -s tests -t .
```

Python 3.11 or newer, no packages. pytest is only needed for one of the tests, which is skipped without it.

- **Cases first.** A new rule starts with a shortcut that is not stopped yet and an honest change that looks as similar as possible. The easiest place for both is `tests/pair_cases.py`: a name, the rule that has to stop it or `None`, and the files before and after. See [adding a rule](docs/rule-evolution.md#adding-a-rule).
- **No dependencies.** The tool has to run in any CI job before anything is installed.
- **`check` never runs or checks out anything of the compared commits.** It is used with `pull_request_target`.
- **`verify` puts the files of the checkout back in every case** (old reports of the build tool are not among them) and does not start when that could cost somebody unsaved work.
- **Say what was not measured.** Numbers in the docs come from the scripts in `study/`; whoever changes a rule in a way that moves them runs the scripts again.
- Rare shortcuts go into [the limits](docs/limits.md) instead of the code.

Use of AI tools is welcome. Please say which ones, and check their claims: a pull request runs through NeriGuard as well.

By contributing you agree that your work is published under the GPL-3.0-only for code and CC BY 4.0 for documents.
