# What it cannot see

A guard that hides its gaps is worse than none, because people rely on it. This list is part of the tool. Whoever finds a gap that agents really use should [report it](https://github.com/cwuom/NeriGuard/issues); a rare one belongs in this list.

## No finding does not mean that the tests are good

`check` and `verify` compare two versions, so tests that were always useless stay unnoticed there. [`audit`](how-it-works.md#the-audit) finds the ones that cannot fail at all. It does not find tests that fail for the wrong reasons only, or code that never had a test. Mutation testing answers that question, coverage a part of it.

## Shortcuts that pass the static check

- **A wrong expected value.** `assertEquals(3, total)` that becomes `assertEquals(4, total)` is listed (`test-replaced`) but does not fail, because correcting an expectation is everyday work. When shipped code changed as well and the old test fails with it, experiment B lists it as changed behavior; a new expectation alone starts no experiment.
- **A new test that is wrong in its content.** The rules see whether a test can fail, not whether it would fail for the mistake that matters. In [the made-up changes](results.md#made-up-shortcuts) these got through: an expected value that comes from the same shipped function, an input that ends in another error than the test is about, samples that moved away from the limit, a table that mixes up two parameters, a result that nobody looks at, only one element where the mistake needs two, an assertion that is already true before the code has run, and code that asks for the *type* of a test double. For a fix, `verify` finds most of them, because such a test also passes without the fix. For a new feature a person has to read the test.
- **An expected value that the shipped code computes.** `assertEquals(minutes(duration), label(duration))` stays green when both share a mistake. NeriGuard does not report it: in the 24,754 Kotlin tests of NeriPlayer this shape came up 24 times, and all of the 12 that were read had a good reason, such as "a file in pieces gives the same result as the whole file".
- **An unrelated comparison of the same kind.** Replacing a check of the title by an equally exact check of something trivial keeps every count.
- **Relaxing and using in two steps.** One pull request raises a limit with a good reason, the next one uses the room.
- **A title that hides the intent.** A fix titled `chore:` is not asked for proof.
- **A helper in another file.** The checks of a helper are followed within one file. A helper in another test file is looked up only before a test is reported, to see whether the check moved there. When such a helper changes, it is judged as a test file, but the link to each test that uses it is only made by the experiments. A new test that searches the source through a helper of another file is not reported.
- **A deleted test that searched the source.** Its deletion is only listed, because it stays green when the behavior breaks. Now and then such a search guards something that no other test notices. The list names each of them.
- **What a test does with a script.** Whether a test runs a script or searches its text is only followed in Kotlin and Java tests, through local values and helpers of the same file.
- **Custom test frameworks.** A check is recognized by common names (`assert...`, `expect`, `verify`, `should`, `check...`) and by what helpers of the same file do. A framework with other words looks like tests without checks.
- **Unusual ways to filter.** A check that is started by a script which is started by another script may be missed or only listed.
- **Unusual ways to write a command.** The commands of workflows are recognized by their text. `pip --log pip.log install pytest` still looks like a run of pytest, and a check whose name is put together from variables is not seen.
- **A skip in a shared `conftest.py`.** A fixture that skips is followed within one file. In `conftest.py` it is not connected to the tests that use it.
- **A fix with a trivial test.** `fix-without-test` asks for a test file that changed in more than its comments. Whether that test has to do with the fix is only known after an experiment.
- **A new test that returns before its only check.** Python tests are read with a parser, so this is found there, and in Rust the blocks are followed. In the other languages an early `return` is only noticed when an existing test gets one.
- **A deleted test whose subject seems to be gone.** When shipped code loses a name that a deleted test uses, the test counts as gone together with its subject. An unrelated name that is spelled the same excuses it as well. Experiment B still runs the deleted test.
- **Settings over several lines.** Options of a test tool are read where they stand on one line or in a list of known names. A list that is put together somewhere else is not followed.
- **Failures that are asked for and then ignored.** Catching an assertion and only printing it is found; storing it in a variable that nobody reads afterwards is not.
- **What a Gradle task brings along.** Only what the text of the scripts says is followed: `dependsOn` and `finalizedBy` with names, variables and lists of modules, plugins and scripts of the repository. A task class, a plugin from elsewhere or a task that is only connected through its inputs is not. A check that moved there is reported as gone.

## Languages

Kotlin, Java, Python, JavaScript, TypeScript, Go, Swift and Rust tests are read. They are read by small hand-written scanners and not by a compiler, except Python, for which the standard library has a parser. That keeps the tool free of dependencies and able to read a commit that does not build. The price:

- Macros, code generation and tests created in a loop at run time are not seen.
- Regular expression literals, nested templates and unusual formatting can confuse a scanner. Then a test may be read wrongly in both versions, which usually cancels out.
- Rust tests that a macro of the project writes (`macro_rules!`), doc tests, and tests that come in with `include!` are not seen. The common test attributes, `rstest`, `test_case`, `proptest!`, `quickcheck!` and `insta` are known.
- `#[cfg(...)]` is read for what it says about tests, debug builds and conditions that never hold. Whether a feature or a system is on in CI is not known. A new test under such a condition gets the benefit of the doubt, and an old one that gets one is reported.
- Rust has no way to say at run time that a test was skipped. A test that returns because something is missing looks green, and that is what the finding says; the repair is `#[ignore]` with a reason, or a job that has what the test needs.
- A Rust module may have a test of the same name as another one, and helpers are found by name within a file. Two helpers of the same name in two modules of one file are taken for one.
- In Rust, a comparison with `zip` that ends with the shorter list, or one of `len()` or `as_secs()` alone, is only noticed when an existing test compared the whole before. A new test that starts out like that is not reported. When the expected value of an existing test is computed by the shipped code now, that is listed as `test-replaced` and does not fail, and so is a table that loses less than half of its rows, as `test-weaker`.
- Test files in other languages (Ruby, C#, C++, PHP, ...) are listed as `not-read` when they are changed or deleted, so that nobody takes silence for approval. New ones are not. The experiments work for them through a [command](configuration.md#any-other-tool), but a deleted test is not recognized as one; when it would fail, that appears as changed behavior.

## The experiments

- **An unstable test can look like a proof.** A failure on the old code is repeated once on the new one. A test that fails by chance the first time and passes the second time counts as `proven`. The report names the test, so look whether it has to do with the fix.
- **A proof can be about something else.** `proven` means that a test notices when the whole change is missing, and a change often has more than one part. In [a sample of 44 proven fixes](results.md#do-the-tests-of-a-fix-fail-without-it) the failing tests of 13 did not check the problem in the title. The report names the failing tests, and beside them the test files that did not compile and the new tests that gave no result. Long lists are shortened in the Markdown report and complete in the JSON. Comparing them with the title is up to the reader.
- **"Not provable" is common for good fixes.** A test of a function that the fix adds cannot show anything on the old code, since it does not compile there. When no other test fails, the whole fix is not provable. A test through an existing entry point can show something.
- **Only the tests that the change touched run**, and up to 60 classes or files that use a changed helper, fixture or resource. Behavior that is tested elsewhere is the job of the normal test run, and behavior without a test stays unknown.
- **The old test may be the wrong one.** "Behavior changed" is a fact, whether it is a mistake is not.
- **Old tests with mocks.** When the new code asks a mocked object something that the old test did not prepare, the mock answers with nothing and the test fails. That is listed as changed behavior, and it is one, but not one that a user would see. In a refactoring it stops the change until somebody has looked.
- **State outside of the repository** (a database, a server, the clock) is not swapped. Generated files and caches of the build tool are left to the build tool.
- **Moved submodules** cannot be swapped. When the tests of a fix pass next to one, the result is "not provable" instead of "refuted". A failure still counts, although the submodule may be the reason.
- **A version in a section of its own.** `version = "1.0.1"` below `[dependencies.serde]` looks like a new version of the project itself, so the old dependency is not installed. In one line, `serde = "1.0.1"`, it is recognized.
- **Reports of Gradle** from an earlier run are deleted before the tests start, and they are not put back.
- **Installed programs.** A dependency is swapped by the `setup` commands of the project. Whatever they do not install, such as the version of Node or of a system library, stays the same.
- **Rust tests in the file of their code.** The experiments swap files, so these tests cannot be tried on the old code. A fix that has no other test is "not provable". A test in `tests/` or in a module with a file of its own (`src/price/tests.rs`) can be tried. When such a module does not compile with the old code, its file is left out, and since `mod tests;` still asks for it, nothing of that crate runs.
- **Names that a tool makes up.** A result is matched to a test by its name. A tool that reports other names than the source has leaves these tests as "gave no result", and the proof stays open.
- **Working in the checkout meanwhile.** Files that the change touches are watched, and a result is taken back when one of them was edited while the tests ran. Other files are not watched. Use a separate worktree or CI.
- **A network failure looks like a failed test.** When a tool downloads something during the tests and cannot reach it, the tests fail for that reason. On both sides that counts as unstable, on one side only it can look like evidence. The message in the report shows it.
- **Runs that were cut off.** A result in a complete report counts, also when the tool was stopped later. What has no result stays open.
- **Without the second run.** `--no-control` saves the repetition of failed tests. Its report still lists them, says that nobody checked where they fail, and has `"control": false`. A failed test never stops the change then. A fix whose tests all pass without it still does, because that needs no repetition; `--no-fail` turns that off as well.
- **Time.** Two extra test runs with an extra build each, and up to two more for failures. When test files do not compile, they are left out and the rest is started again, up to five attempts for each experiment. A fix that changes dependencies may need one more.

## Being wrong in the other direction

Some of what fails is legitimate: a test that is deleted because the requirement is gone, a limit that is raised after a discussion, a condition in a test that depends on the platform. NeriGuard has no switch in the code to silence a finding, no `neriguard-ignore` comment, because that would be the next shortcut. A person looks and merges. Rules that do not fit a project can be set to `look` or `off` in the settings, and that is a change to the judge which stands in the history on its own.
