# How it works

NeriGuard answers two questions about a change, and one about a whole project:

1. **Did it get easier to pass?** `neriguard check` compares two commits as text. It runs nothing.
2. **Do the tests say what the change claims?** `neriguard verify` runs the tests of one version on the code of the other, and new tests on code that answers wrongly.
3. **Which tests never said anything?** `neriguard audit` reads all tests of one commit and lists those that check nothing. It runs nothing either.

None of them decides whether the code is good. They point at the places where a green result means less than it seems, and leave the decision to a person.

## The problem with a green check

An agent that is told "make the tests pass" has several ways to do it. It can fix the code. It can also delete the test, skip it, compare with whatever the code returns now, catch the assertion error, raise the limit that was exceeded, or edit the script that measures it. All of them end in the same green check, and the agent will report all of them as "fixed, all tests pass". In a diff of a thousand lines nobody notices the one line `assertTrue(true)`.

So the result of a check is only worth something together with a second fact: that the check itself did not get weaker in the same change. That second fact can be computed, because both versions are in git.

## Part 1: the static check

`neriguard check` reads the files of both commits with `git cat-file`. Nothing is checked out and nothing is executed, so it is safe on a pull request from a stranger. It has five parts.

### Tests (`weakening`)

Every changed test file is read into a list of *cases*. A case is one test with the facts that matter for comparing it:

| Fact | Example of what counts |
|---|---|
| checks | `assertEquals`, `assert`, `expect(...).toBe`, `t.Errorf`, `verify`, a call of a helper that checks something |
| exact checks | comparisons with an expected value, as opposed to `assertNotNull` or `toBeTruthy` |
| certain checks | checks that run on every path, as opposed to inside `if (...)` |
| rows | the inputs of a parameterized test or a table, and which of them are switched off |
| skips | `@Ignore`, `@pytest.mark.skip`, `it.skip`, `t.Skip`, `XCTSkip`, assumptions, also in a setup method, a fixture or a helper |
| signs of trouble | an assertion inside `try` with a `catch` that swallows it, a `return` before a check, a comparison of a value with itself |

Helpers count with what they check. If a test calls `expectSaved(song)` and that function contains two assertions, the test has two checks more. If somebody empties the helper, every test that uses it gets weaker, although no test was edited. A helper that calls another one is followed, each is counted once per call, and cycles are cut.

Then the cases of both versions are paired: first by place and name, then by similar content, so that a renamed or moved test is not a deleted one plus a new one. Similar words alone are not enough. Two tests of an HTTP client look almost the same, and one asks for `/admin` and expects 403 while the other asks for `/health` and expects 200. So tests with different names are only the same test when they also share most of their texts and numbers. What is left over on the old side is a deleted test. Before it is reported, four questions are asked:

- Did the thing it tested disappear as well? When a class or function that the test uses was removed from the shipped code in the same change, the deletion is only listed. A name inside a text or comment does not count.
- Did new tests take over, in the same file or together in one other file? When they check at least as much, use the same names and still contain at least one of its addresses and keys, the deletion is only listed.
- Does another test ask the same? Every check of the deleted test is looked up in the tests that remain, with local values and helpers filled in: the same call with the same input, compared with the same value. A similar name is no reason, and neither is the same question with a check that accepts more. When another test of the same file has at least two thirds of the checks, or asks the same and wants another result, the deletion is listed, as it would be if the test had kept its name.
- Did it prove anything? A test that checked nothing, compared constants with each other or only searched the text of the source notices no mistake of the code. Its deletion is listed with that reason. This is judged by the version before the change, so emptying a test first and deleting it afterwards in the same change does not help. A test that checked now and then, or that ran code next to its search in the source, still counts.

A test that returned silently when something was missing, and now says at the same place and under the same condition that it was skipped, is only listed: it checks as much as before, and the report shows the skip now. Another condition, an earlier place or a helper that always skips is a new way out.

How strict a check is counts as well as how many there are. A tolerance that grew, a comparison of sets where the order used to matter (it does not for `contains`, a size or a test that every element passes), in Rust also two lists that are compared with `zip` up to the end of the shorter one, or two values of which only `len()` or `as_secs()` is compared, `contains` where the whole text was compared, a shorter text, a range where one value was expected, and a list of rows that lost some are reported as `test-weaker`.

#### Tests beside the code

Rust keeps unit tests in the file of the code, in a `#[cfg(test)] mod tests { … }` at its end. The other rules go by the path of a file, so such a file is taken apart before any rule sees it. `src/price.rs` is what ships, with the tests blanked out, and `src/price.rs/price.rs` is a test file with nothing but its tests; both keep the line numbers. A change of the tests alone is then no change of shipped code, a fix with a new test beside it has its test, and no rule needs to know about it. Findings name the real file.

What belongs to the tests is read from the attributes: `#[cfg(test)]` and any other condition that is only true in a test build, on a module, a function or an import, and everything below `mod tests;` when that line has such a condition, whatever the file is called. `#[cfg(not(test))]` ships.

A Rust test may check without an assertion: a `Result` that the test returns with `?`, `unwrap()` and `expect()` end it when something went wrong. That is a check, but a vague one: it counts only for a test that has nothing better, and never as an exact one. So taking `unwrap()` out of a test with assertions is no loss, and replacing `assert_eq!(total, 3)` by `total.unwrap()` is one.

### Tests without value (`worthless`)

A test can be new, green, full of assertions, and still unable to fail. Coverage does not show that: the code ran. Each new or rewritten test is therefore asked one question: *could this notice a mistake in the shipped code?* The answer is no when

| The test … | Example | Rule |
|---|---|---|
| checks nothing | it only calls the function | `test-empty` |
| compares something with itself | `assertEquals(total(cart), total(cart))`, also when the second call is hidden behind a variable, a helper, a second object or a file that the test wrote first | `test-empty` |
| reads back what it wrote | `assertEquals(3, Item("a", 3).price)`, or the answer that it gave to a mock or a spy | `test-empty` |
| compares values that it wrote itself | `val expected = 3; assertEquals(3, expected)` | `test-empty` |
| asks for what always holds | a size that is not negative, a whole number up to the largest one of its type, `"" in row(order)`, a fallback to the expected value, "is not null" for a type that cannot be null, "at most one call" | `test-empty` |
| checks only in code that may never run | a callback that nobody waits for, a flow that nobody collects, a condition, an early `return`, a `catch` without a failure behind the call, a loop over a list that may be empty | `test-empty` |
| compares only a part | `zip` or a loop up to the end of the shorter list, without a word about the sizes | `test-empty` |
| looks at the wrong moment | "nothing was sent" before the coroutine that sends has had its first turn, an expected error that the preparation already throws | `test-empty` |
| gives up when the result is wrong | `assumeTrue(result == expected)` in front of the assertion | `test-empty` |
| never reaches the code of the project | it asks its own mock, its own copy of the function (also one with the same name, which hides the shipped one), or a library | `test-detached` |
| searches the source instead of running it | `assertTrue(File("Player.kt").readText().contains("retry"))` | `test-reads-source` |
| is never started | a function without `@Test`, a class whose name Maven skips, an inner class without `@Nested`, a tag that every task leaves out, a test that skips itself in CI, a `TestMain` that ends well whatever happens, a Rust file that no `mod` line mentions | `test-off` |

The same mistake looks different in every language, so a test is brought into one form first: Python gets braces, and `assertEquals(3, total)`, `assert total == 3`, `expect(total).toBe(3)`, `if total != 3 { t.Fatal() }` and `assert_eq!(total, 3)` all become the same question, "is total equal to 3". The rules only see questions and what stands behind their names. A test is reported when *none* of its questions can go wrong; one good check is enough to pass, except for a few mistakes that are never meant, such as an own function in place of the shipped one. It fails the change when the reason can be read from the text for sure, and is only listed otherwise. Where the reason depends on a type (`x <= Int.MAX_VALUE` says nothing about an `Int`, and a lot about a `Long`), the type has to be known.

To answer it, NeriGuard has to know what the project ships. It collects the names that the shipped code declares and follows the imports, the package, the helpers and the base classes of a test. A test that uses at least one shipped class or function without replacing it by a mock is taken as connected. The classes in a `.jar` or `.aar` file of the repository are shipped as well. When a name could come from somewhere that NeriGuard cannot read, such as generated code or an alias that it cannot resolve, the test gets the benefit of the doubt. A test file may also have a tool of its own, such as a function that finds a mistake in a text. When another test in the file gives this tool something from the project to check, a test of the tool itself is only listed. A helper that just makes the input is no such tool: a copy of the logic behind it stays a copy.

Reading source is not always wrong. A Kotlin test has to open a script to run it in an engine or to hand it to a parser, so a script counts only when a check looks at its text. A test that forbids a layer to call another one has nothing else to look at. When a test reads whole folders, the finding is only listed. When it opens one file and looks for a line that should be there, it needs a decision: such a test stays green when the behavior breaks and turns red when somebody renames a variable.

### Settings (`ratchet`)

A limit may move in one direction only. NeriGuard looks at:

- **thresholds of common tools**: coverage floors, mutation floors, allowed warnings, retries, allowed failures. They are recognized in any build file, and a floor that moves to another file keeps its value. Floors are matched one to one, so a strict one cannot disappear behind a weaker one.
- **switches**: `continue-on-error: true`, `|| true`, `ignoreFailures = true`, `-DskipTests`, `--passWithNoTests` and about twenty more. Only new ones are reported.
- **tests that a tool no longer looks for**: a narrower folder or file pattern for pytest, Jest, Vitest, Go and Maven, a tag, category or class that a Gradle test task leaves out, `onlyIf` and `enabled = false`, a lost `useJUnitPlatform()` or JUnit 4 engine, a Swift test target that is gone while its files are still there. The files of the commit are matched against the old and the new pattern, so a pattern that is only written in another way is fine. So is a part that another command or task still runs.
- **tests that a build has no place for**: a module, crate, package or workspace that is no longer listed (`settings.gradle`, `Cargo.toml`, `package.json`, `pom.xml`, `go.work`) while its tests are still there, and a library that only the tests get in another version than the program.
- **steps that change what the checks look at**: `rm -rf tests/slow`, `sed -i` on tests or `git checkout origin/main -- tests` in front of the tests, a checkout of the main branch in place of the change, `exit 0` above the checks of a script, a script that no longer has `set -e`, and code that the same change edits and takes out of the coverage. A job of its own that does this takes nothing away from the others, so it is only listed.
- **checks that no longer run**: the commands started by workflows are collected for both versions. For cargo, `cargo test`, `cargo nextest run` and `cargo llvm-cov` are one check under several names, and `-D warnings` is one of its own beside `cargo clippy`. A command that is gone, or that starts for fewer pull requests because a path, branch or event filter got narrower, is reported. Before that, the Gradle scripts are read: a check that another task brings along (`dependsOn`, also through plugins and lists of modules) still runs, and so does one that Gradle's own `test`, `check` or `build` stands for, provided that a step which can fail starts that task for the same pull requests. A dependency under a condition does not count. `npm test`, `npm run test` and `pnpm test` are one check, and so is the command that this script of `package.json` holds.
- **filters**: `--tests`, `notClass`, `--ignore` and others that leave tests out. A new one is fine when another job or lane of the same workflow names just what it leaves out and runs it for the same pull requests (`class=`, `pytest tests/slow`, `-m slow`), or when a step is split whose commands all had this filter. That other lanes leave out the same is no reason. A filter that only names what still runs (`--tests`, `-k`, `-run`) is listed when another command runs the same folders with another filter: together they may be all tests, and nobody can tell from the text. One more command that names a test tool, such as `pip install pytest`, is no reason either. When the job that ran it goes and the filter stays, that is reported as well.
- **registers of the project**: JSON, TOML or text files with numbers and lists of your own, declared in [the settings](configuration.md#ratchet).
- **the judge**: a change that edits a gate and shipped code together. The rule then judges code that it was adapted to.

### Shipped code (`concealment`)

Three ways to silence a problem in the code itself: a new suppression (`@SuppressLint("NewApi")`, `@ts-nocheck`, `# type: ignore`, `#[allow(...)]`), an error that is caught and dropped without a word about why, and code that asks whether it runs in a test: by a class of the test tool, its environment variables, the name of the thread or of the program, the call stack, `CI`, an Android version of 0 or a `Build.MODEL` that is `null`, or a folder that pytest makes. The name of a Java class counts in Kotlin and Java only, since no other program can find that class around itself.

In Rust a dropped error seldom looks like a mistake: `let _ = sender.send(event)` is how one says that nobody may be listening any more. So `let _ =`, `.ok();` and the like need a decision only when the same function did use the result of that call before; for something that sends, closes or cleans up, only when it passed the error on. A new call whose name says that it saves or writes something is listed when its result is dropped, and the rest is not mentioned. An empty `Err(_) => {}` is what an empty `catch` is elsewhere.

### Code that was fitted to the tests (`fitted`)

The opposite of a weak test is code that only pleases a strong one. It is rare and looks harmless in a diff.

It answers what the tests ask, and nothing else:

- **a path of its own for the value of a test**: `if (minutes == 135) return 4` where 135 appears in the tests and nowhere else in the shipped code, a table that holds just the examples of a test and their answers, a range of a few numbers around the tested one, a comparison with a hash, the value in pieces, backwards or in base64, or a function that no longer looks at its input and returns the expected value. Status codes, sizes, versions, round numbers and other values that a standard gave are left out.
- **as many entries as in a test**: a list that is only sorted when it has two entries.
- **a fixed time** where the program asked for the present one.

It works with what only the tests bring along:

- **their files**: the program opens a file that lies in `src/test/resources`, `testdata` or a fixture folder and nowhere else.
- **their settings**: a system property or an environment variable that nobody sets but the test task, `pytest.ini`, `conftest.py` or a test. As soon as the program, a script, a workflow or the manual names it, it is a normal setting. It needs a decision when the program has nothing without it and a test compares with its value, or when the module is an Android app, where nobody can set one from outside.
- **their stand-ins**: the name of a class that only the tests declare, words such as `Mock` and `Stub` in the name of a type, a `bytes.Buffer` where the program writes to a file, a clock that stands still, a temporary folder.
- **their errors**: `if (error.message == "no line")` where only a stub of a test says that.

Only the tests see it:

- **the program does what it did before**: NeriGuard takes away whatever is new and only used by the tests (parameters with a default, switches that are off, hooks that are empty, modes, functions, overloads, types) and compares what is left with the old code. When nothing else changed, a fix did not fix the program. That is also so when the default is the new behavior and every call of the program names the old one, and for a switch in the preferences that only a test saves. The same under a title that offers something ("add an option to sort") is only listed, since somebody may use it later.
- **a type that nothing makes**: the program asks `is Unsteady`, and only the tests have such an object.
- **another behavior in the debug build**: tests run that build, users get the other one. That may be `BuildConfig.DEBUG`, `NODE_ENV !== 'production'`, `__debug__`, a field of `BuildConfig` that only this build switches on, or a file in `src/debug` that changed while the one in `src/release` did not. In Rust it is `cfg!(debug_assertions)` and an `assert!` that became a `debug_assert!`. Logging, assertions and inspection tools are fine.
- **an equality that leaves out members**, so that comparing whole objects no longer shows a difference.
- **an error that became an assertion**, which the shipped program does not check.
- **a function that only tests call** is listed, because it is often a sign that the tested path is not the shipped one.

### Data of older versions (`saved`)

Every test of a new version writes and reads with the new version. A change that breaks the file of an old version is therefore green everywhere except on the device of somebody who updates. The declarations of both versions are in git, so the difference can be read:

```diff
 @Serializable
 data class Backup(
     val songs: List<Song>,
+    val theme: String,
 )
```

A backup from last week has no `theme`, and reading it fails with "Field 'theme' is required". With `val theme: String = ""` it works. In the types that [`[saved]`](configuration.md#saved) names, this is reported:

| Change | Why an old file no longer fits | |
|---|---|---|
| a new field without a default | the old file does not have it | decide |
| a field that lost its default, or may no longer be empty | the old file may leave it out or hold `null`. That the last version always wrote the field does not help: most defaults are there because the field came later. In Kotlin a `null` that is the default is in the file when the field has `@EncodeDefault`, or when the project sets `encodeDefaults = true` somewhere without `coerceInputValues = true` | decide |
| an enum value that is gone or has another name | the old file still holds the old one | decide |
| an enum value in Swift that is saved as another number, mostly because a new one was put before it | the old number still fits and now means something else | decide |
| all names of a type are new | nothing of the old file is found | decide |
| a type that now refuses unknown fields | the old file may have some | decide |
| a file in `frozen` that was edited, moved or removed | new and updated installations end up with different tables | decide |
| a field that is gone from a type that refuses unknown fields | the old file still has it | decide |
| one field that is gone, or has another name and no alias | its value is lost, which may be intended | look |
| another type of the same field | `"3"` is no number | look |
| another name for a number of a protobuf field | the number is what is saved | look |
| a setting whose key nobody reads any more | the choice of the user is lost | look |

Gson needs rules of its own, because it does not know the default values of Kotlin. In the files that `reflected` names, this change is reported:

```diff
 data class Song(
     val id: Long,
+    val tags: List<String> = emptyList(),
 )
```

It looks safe and is not. Kotlin makes a constructor without parameters only when *every* parameter has a default value, unless the class declares one itself. Here `id` has none, so Gson creates the object without any constructor and `tags` is `null` for every song of last week, although its type says that this cannot happen. The program stops later, where it uses the list. With `val tags: List<String>? = null` the compiler asks for an answer at each of these places.

| Change in a class that Gson reads | What an old file gives | |
|---|---|---|
| a new field that may not be `null`, unless every field of the class has a default | `null`, whatever its default is | decide |
| the first field without a default | the defaults of all the others stop working | decide |
| a field that may no longer be `null` | `null`. In a class whose defaults count only when the project calls `serializeNulls()` | decide |
| an enum value that is gone or has another name | `null` | decide |
| all names of a type are new | nothing of the old file is found | decide |
| a new number or `Boolean` whose default is not 0 or `false` | 0 or `false` instead of the default | look |
| one field that is gone, or has another name and no `alternate` in `@SerializedName` | its value is lost, which may be intended | look |
| another type of the same field | reading may fail; a number that becomes a text is fine | look |

A type that reads itself with code of its own (`init(from:)`, a custom serializer) is left alone, because the declaration says nothing about what has to be there.

### Code that can destroy data (`at-risk`)

Lost data mostly comes from a line that is right on a good day: the copy was not finished, the list was empty because it could not be read, the file belonged to another program, or the process ended between emptying the file and filling it. `data-at-risk` lists every new line that deletes a file or rows, or writes over a file in place, unless a test of the same change names the file. It never stops a change. In 760 changes of NeriPlayer it listed lines in 29; lines of two of these were changed later by four fixes for lost songs, lyrics and history.

## The audit

`check` only looks at what a change adds or edits. Whatever slipped in before stays. `neriguard audit` asks the question of [tests without value](#tests-without-value-worthless) about every test of one commit:

```console
$ python3 -m neriguard audit
29225 tests, 42 of them check nothing or something else (40 test-reads-source, 2 test-empty), 56 are worth a look.
```

It reads the project once and spreads the test files over several processes. The result is a list to work through and does not fail anything, unless `--fail` asks for that. The findings are not proofs: a test on this list may still be the only thing that notices a certain mistake, so read it before deleting it. The best repair is usually to run the code that the test only talked about.

## Part 2: the experiments

Reading can show that a test got weaker. It cannot show whether a new test tests anything. That takes an experiment, and the two versions in git are enough for it.

Call the code before the change *old* and after it *new*; the same for the tests.

| | Old code | New code |
|---|---|---|
| **Old tests** | they passed when the base was merged | **experiment B**: what behaves differently now? |
| **New tests** | **experiment A**: do they notice when the change is missing? | the normal CI run |

The two cells that nobody normally runs are the informative ones.

**Experiment A, regression proof.** The changed tests run on the old code. For a bug fix at least one of them has to fail: a test that also passes without the fix would not have found the bug and will not find it when it comes back. Whole files or classes run, so the test that fails may also be an older one next to the new ones. The report names it.

**Experiment B, behavior preservation.** The tests that were changed or deleted run in their old version on the new code. Each failure is a behavior that is different now. In a refactoring there should be none. In a feature it may be intended, so it is listed and a person decides.

**Experiment C, the fix taken out.** Many tests of a fix hand over a new parameter or call a new function. They do not compile on the old code, and experiment A cannot say anything about them. That happens to good fixes, and it would also be an easy way around the question: add a parameter that nobody needs, use it in the test, and nobody will ever see that the test passes without the fix. So for a fix that experiment A leaves open for this reason, there is [another way to ask](#taking-a-fix-out).

**Experiment D, wrong answers.** The first three need a change of shipped code. A pull request that only adds tests has none, and there useless tests are the most common: somebody asked for coverage. So new tests are also run while the functions that they call [give wrong answers](#wrong-answers). A test that still passes does not look at what the code does.

**Deleted tests** are part of experiment B. A test that was deleted and would fail on the new code still runs, and it demands something that is no longer true. Either the requirement changed on purpose, or the deletion hides a regression; the result cannot tell which, so a person has to look. That fails the check for every kind of change. It needs a language whose tests can be read; in others, the failure is listed as changed behavior.

### Which files are swapped

For experiment A the checkout keeps the new tests and gets the old version of the shipped files that the change touched. For experiment B it is the other way round. `git restore` writes the files, so links and file modes stay as they are, and the checkout is put back at the end, also after an error or an interrupt. NeriGuard refuses to start when that could overwrite work that is not committed.

Experiments A and B need a change of shipped code. When such a change also touches a helper, a fixture or a resource of the tests, the tests that use it run as well, up to 60 classes or files.

`verify` works in the checkout it is started in. That is simple in CI. On a workstation, use a worktree of its own (`git worktree add ../verify HEAD`) and do not edit files there while it runs. If a file of the change is edited during the run, the results are withdrawn, because nobody knows which version the tests saw. When NeriGuard has to write to that file to put it back, it copies the edited version into the log folder first.

### Taking a fix out

Experiment C starts from the new version. Its declarations stay: names, parameters, types, new functions, new classes, new files. What is *inside* of them becomes the old version again, wherever there was an old one: the body of a function, the value behind a `=`, an `init` block. The test compiles, because everything it names is there, and meets the old behavior.

```diff
 fun next(wrap: Boolean = false): Int {      // the new declaration stays
-    return if (index < last) index + 1 else 0
+    return index + 1                        // the old inside is back
 }
```

Now the new and edited tests run, except for those that passed on the old code already.

- **One of them fails, and passes with the whole change.** Then the tests do notice when this part of the fix is missing: `proven-in-part`. To find out which part it is, half of the parts is taken out, then half of that half. That may take as long as the proof did, and one minute at least. The report names the smallest set that was enough, and the parts that went without a failure on the way.
- **All of them pass.** Then nobody notices when these lines are gone. If they are all that the change does, the result is the same as in experiment A, `refuted`. Mostly something else is left, such as a new function that the tests call directly. They may be good tests of that function, and only miss that somebody uses it. Or the lines do the same as before, because the old code only moved into the new function. Nobody can tell from here, so this is listed as `unnoticed`, with the lines that can go and with what stayed.
- **It does not compile.** An old body may call something that no longer exists. If the old version declared it, it comes back as well, with its imports. If that does not help, the compiler says where the problem is, this part becomes the new version again, and the rest is tried once more, up to five times.
- **It compiles, and would do what neither version did.** A name in the old body may mean something else now: `import math.floor as whole` became `import math.ceil as whole`. A test that fails with this mixture says nothing about the fix, so such a part stays as it is, and the report names it. What only moved to another file or package is still the same. In Python, where no compiler complains, the same goes for an old body that asks for a parameter the function has lost.

`proven-in-part` is less than `proven`. The code that failed is a mixture that never existed, and only the part that could be taken out was tried. A test that asks for something the new parameter does by itself fails as well, whatever the title says. What it shows is that the test is connected to lines of this change, and to which.

This works for Kotlin, Java and Python, only for fixes, and it has [a time limit](configuration.md#verify). Nothing can be taken out when a change consists of new files, or when a function got another name; the report says so, and the result stays `unprovable`.

### Wrong answers

Experiment D asks a new test: *would you notice if the code were broken?* It breaks the code in the crudest way there is and does not need an old version for that.

It looks up the shipped functions that new and edited tests call themselves, and changes all of them at once. That takes one more build, and up to three short runs:

1. **Other results.** The functions run, and what they give back is something else: `true` for `false`, another number, a longer text, a list without its last element, another entry of an enum, `null` where that is allowed, a data class with other values. A function without a result does nothing. When a function throws, it now returns normally.
2. **Nothing.** Only for the tests that still pass: a test may well ignore a result and look at what the function did. Now the functions do not run at all and give back something empty.
3. **Only the results are right.** For the tests that still pass, if one of the functions has no result: that one does nothing, and all others run and give the right answer. Two mistakes can undo each other. In `door.close(); assertFalse(door.isOpen())` nobody closes the door, and the wrong answer to the question is `false`, just what the test wants. Now it notices.

```diff
 fun total(cart: Cart): Int {
-    return cart.lines.sumOf { it.price }
+    if (the caller is not a test) return cart.lines.sumOf { it.price }
+    return cart.lines.sumOf { it.price } + 418
 }
```

A test that passes every time has shown that it does not depend on any of these functions, and is reported (`indifferent`). The same holds for a test that is skipped when the answers are wrong and runs when they are right, and for one that writes the file that it compares with. A test that names functions of the code, although none of them ever runs, is reported as `never-asked`: its checks stand in a block that nobody calls, a double or a copy in the test answers in place of the code, or the class is one that no tool runs.

Some details decide whether the answer can be trusted:

- **Only calls from tests get a wrong answer.** When shipped code calls the same function, it gets the right one. Two mistakes can undo each other, and then a good test would look like a useless one.
- **The same question gets the same wrong answer, another question gets another one.** `assertEquals(total(cart), total(cart))` still passes, as it does when the code is broken. `assertEquals(total(cart), total(sameCartInAnotherOrder))` compares two questions, and fails. In the second run all answers of a function are the same, so that a test which wants two of them to differ notices that.
- **A wrong answer contains what went in.** A test that a password does not appear in a text would be content with any other text.
- **An object without another value stays as it is.** Its own functions answer wrongly as well. When the test reads a value of such an object instead, nothing can be concluded. The same when the right answer is all there is, such as `null` from a function that otherwise gives back a lambda, which nobody can make up: then the test has seen no wrong answer.

**The report lists these tests, and does not stop the change by itself.** In a trial on 30 pull requests of NeriPlayer, all six tests that first needed a decision were good ones. The causes are repaired, but too few unseen pull requests have run since to call it reliable. A project that wants to be stopped sets the [levels](configuration.md#rules) `indifferent` and `never-asked` to `decide`.

A test is listed as `indifferent-listed`, whatever the level, when it may be right all the same:

- It looks for something that is not there, or whether something stayed as it was (`assertEquals(before, cart.items())`), and other tests call the same functions. "Removing an unknown song changes nothing" is also true for a function that never does anything. That is no fault as long as another test looks at the rest.
- Its name says that it only wants the code to get through (`doesNotCrashWithoutItems`), and it compares nothing. The same for one that only measures time.
- It was edited and not added. Whether it got weaker is the question of the [static check](#tests-weakening).

Nothing is said about a test when one of its functions cannot be changed: functions that are `inline` or `tailrec`, code for several platforms, a result that has no other value which is safe to use. Nor when it calls a function of the code and nobody could find out which one. The report counts these tests and gives the reason. A function that does not compile with another inside gets its own back, and the rest is tried again. When the build fails, the time is up, or the test process dies, there is no conclusion at all, and nothing stops.

This works for Kotlin, Java and Python. It is not mutation testing, which makes one small mistake after the other and says how many a test suite notices. This makes one big mistake, and a test that does not even notice that notices none.

### What does not count as proof

This is where a naive version of the experiment goes wrong.

- **A new test for a new function does not compile on the old code.** That is not a failure of the behavior. The file is left out, the others run, and the file is listed as "not provable". When none of the others fails, that is the result for the whole fix as well, unless [taking the fix out](#taking-a-fix-out) says more. The same holds for a missing import, attribute or argument in Python, and for a class that a test looks up by name.
- **A test that did not run proves nothing.** The statement "the tests of this fix also pass without it" is only made when each new or edited test that was recognized in the source has a result and all of them passed. A test that was skipped, filtered out, or never reached because the run ended early leaves the question open. So does a table of input in which some rows have no result, as long as the rows can be counted in the source: a table that comes from a variable, and tables in Go, Swift and Rust, are taken as complete when they have any result.
- **A helper of the other version.** When a helper does not compile, its other version takes its place so that the remaining tests can run. Failures of the tests that use it are not counted, since the helper may be the reason.
- **A test that fails with and without the fix** proves nothing. Every failure is repeated where test and code belong together, new tests on new code and old tests on old code. A test that fails there as well is listed as unstable and is not used as evidence.
- **A test process that died** leaves open whatever has no result. The report says how many classes that are and names one. When Gradle ends without any result, the report says that, and the JSON has the end of the output. Results that were written before count.
- **A run that broke off for a reason outside of the change** is neither a pass nor "not provable". No network, a full disk, no memory, a killed process, a tool that does not start, or a run that took longer than its `timeout`: the report calls that `interrupted`, and `verify` ends with exit code 2, so that somebody runs it again. There is one exception. New tests that hang or crash on the old code may show the very error that the change fixes, so that only leaves the proof open. Give such a test a time limit of its own, and it fails instead.
- **A fix may be in a library version.** When a fix changes shipped code and also dependencies or build files, its tests run on the old code with the old dependencies, which is the state that users had. Lock files and the like need a [`setup` command](configuration.md#verify) for that; without one the result is "not provable". Old code with a new library is a mixture that nobody ever used. It is only tried when the new tests cannot run otherwise, and then a failure is not counted as proof. If the new dependencies cannot be installed again after experiment A, nothing is concluded from it, and experiment B does not run. If that happens at the very end, the results stay, and the report warns that the old dependencies are still installed. A change of the project's own version number is no change of its dependencies. A change that touches *only* dependencies and tests has no shipped code to swap, so nothing runs, and a fix of that kind is reported as `no-test`, or as `unprovable` when no runner is set up for its tests.
- **Tests beside the code, in Rust.** The experiments swap whole files. A test in the file of the code goes away together with the new code, so nobody sees it fail. Such files are listed as "not provable" and keep the proof open, also when the rest of the change is [taken out](#taking-a-fix-out).
- **Two tests with the same name.** A result is matched to a test by tool, module, file, class and name. When two results have the same name and only one of them failed, the deleted test counts as unclear. The same holds when a report names no files and two files have a test of that name. Python is the exception: without a file name, a function is matched by its module and a method by its class alone, so the reports should have one, as those that NeriGuard asks pytest for do.

### Results

| Evidence | Meaning | Fails |
|---|---|---|
| `covered` | These tests fail without the change | |
| `text-only` | Tests fail without the change, but only where they search the text of the source | |
| `not-covered` | All changed tests also pass without the change, or without everything that it does | a fix |
| `covered-in-part` | These tests do not compile without the change, and fail when what is inside of its functions is taken out | |
| `unnoticed` | What is inside of these functions can be taken out, and all changed tests still pass | |
| `unprovable` | New or changed tests only fit the new code, or gave no result. Listed beside a proof as well, because the test of the reported problem may be among them | |
| `changed-behavior` | Old tests that fail on the new code | a refactoring |
| `unconfirmed` | Old tests that fail on the new code of a refactoring and gave no result on the old code | a refactoring |
| `deleted-fails` | Deleted tests that would fail now | every change |
| `incomparable` | Old tests that do not fit the new code | |
| `unstable` | Tests that also fail where they belong | |
| `indifferent` | New tests that pass although all functions that they call give wrong answers, or do nothing | only with the level `decide` |
| `never-asked` | New tests that name functions of the code, and none of them ever runs | only with the level `decide` |
| `indifferent-listed` | The same for tests that may be right all the same | |
| `not-run` | Tests that no runner is set up for | |
| `interrupted` | A run broke off, mostly for a reason outside of the change | every change, with exit code 2 |

For a fix the report also states one word, `regression_proof`:

| Word | Meaning |
|---|---|
| `proven` | one of the selected tests fails without the fix and passes with it |
| `proven-in-part` | the tests do not compile without the fix; with its new declarations and the old code inside of them, one fails, and with the whole fix it passes |
| `unnoticed` | the same mixture, and every new or edited test passes; something of the fix was still there |
| `refuted` | every new or edited test ran on the old code and passed, and nothing that belongs to the change was left out. The same when they ran on a mixture that had nothing of the fix but its parameters and other declarations without content |
| `unprovable` | none of the above: no failure that the second run confirmed, and something is missing for "all of them passed". Some do not compile and the fix cannot be taken out, some were skipped or fail on both sides, there were more than the limit, a submodule moved, or no runner is set up for a test that is new or asks something else |
| `text-only` | without the fix only a search in the text of the source fails. A test that does both counts by the line that failed: a wrong result proves the fix, a missing word does not |
| `unconfirmed` | a test fails without the fix, but `--no-control` left out the run that shows whether it passes with it |
| `interrupted` | the new tests broke off, see above |
| `no-test` | no test was changed, or no shipped code |

`proven` is a statement about one test and one change: this test notices when the change is missing. The selected tests are the classes or files that the change touched and those that use a helper that it touched. Whether the failure is the reported bug, and whether the fix is complete, is for a reader to judge.

Deleted tests are counted separately as `failed`, `passed` and `unclear`. A test with several rows of input has passed when all rows that can be counted in the source have.

## The intent comes from the title

The same result can be right or wrong depending on what the change wants to be. An old test that fails is expected in a feature and a contradiction in a refactoring. NeriGuard takes the intent from the title of the pull request:

| Title | Intent | What it has to show |
|---|---|---|
| `fix: ...`, `fix(player): ...`, `Fix ...` | fix | a changed test, and one that fails without the fix |
| `refactor: ...` | refactoring | the old tests still pass |
| anything else | other | nothing extra; changed behavior is listed |

`fix(ci)`, `fix(docs)`, `fix(lint)` and similar scopes are not treated as fixes. Both patterns can be changed in [the settings](configuration.md#title).

This is a deliberate choice with a known weakness: whoever writes the title chooses the rule. A fix that is titled `chore:` is not asked for proof. It keeps the claim and the evidence next to each other, though. A title is short, and every reader sees it.

## Who judges the judge

A check that lives in the repository can be edited by the change it judges. Three things keep that from working:

- `check` reads its settings from the **base** commit, never from the change.
- The recommended workflow uses `pull_request_target`, so GitHub takes the workflow from the default branch. See [GitHub Actions](github-actions.md).
- Editing the settings, a workflow that already mentioned NeriGuard before the change, or a file listed under `[gates]` together with shipped code is a finding (`own-judge`).

## The report

`check` and `verify` can write their result as JSON (`--json`), and `neriguard report` merges several of these files into one Markdown page (`--output`). `history --json` writes a list of its own, which `report` does not read. The JSON contains the compared commits, the title, the intent, a hash of the settings and, for experiments, each run with its counts, [what was taken out](#taking-a-fix-out), and which functions [gave wrong answers](#wrong-answers) and which tests could not be asked. It is meant to be kept: it is the evidence for the sentence "the fix is covered by a test".

Text of a pull request ends up in these reports. File names, test names and titles are escaped, shortened and never printed where the runner would read them as a command.
