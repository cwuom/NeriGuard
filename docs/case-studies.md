# Case studies

Real changes from NeriPlayer, with links. The first part shows changes in which a check got weaker or was missing. The second shows false alarms, which are at least as instructive: they say what a text comparison cannot know. The third shows what the experiments found.

Nothing suggests that any of the changes below was made to deceive. They come from a maintainer who works with coding agents, and most of them say openly what they do. That is the point. Test weakening does not look like cheating; it looks like a reasonable step.

- [Changes that made the tests weaker](#changes-that-made-the-tests-weaker)
- [False alarms](#false-alarms)
- [What the experiments found](#what-the-experiments-found)

## Changes that made the tests weaker

### "Exactly once" became "at least once"

[#1099](https://github.com/cwuom/NeriPlayer/pull/1099) took the app from 2 languages to 15. A test counts how often the app asks Android for the current language, because each question goes to another process:

```diff
     LanguageManager.setLanguage(context, Language.CHINESE)
-    assertEquals(1, platformReads.get())
+    assertTrue(platformReads.get() > 0)
```

The new code asks a second time, to see whether the system has stored the choice, so the old line failed. The new line accepts 2, and it also accepts 200. `assertEquals(2, …)` would have said what is expected now and would still notice the third question.

NeriGuard reported: `setting a language always consults the platform no longer compares with an expected value, only checks that there is one` (`test-weaker`).

The rest of the change brought several new tests with exact comparisons. In a change of this size, one such line is easy to miss.

### A test that promises more than it checks

[#450](https://github.com/cwuom/NeriPlayer/pull/450) raised the coverage of the USB audio code:

```kotlin
@Test
fun `urgent audio thread setup is idempotent`() {
    val writer = UsbExclusivePcmWriter(FakePcmWritePort()) {}
    writer.ensureUrgentAudioThreadPriority()
    writer.ensureUrgentAudioThreadPriority()
}
```

"Idempotent" means that the second call changes nothing. The test calls twice and looks at nothing. It fails only if a call throws. The lines count as covered from now on, and the next person who reads the name believes that somebody checks it.

A test without an assertion is not always wrong. In 22 of the 28 findings of this kind the reviewers accepted the test as it is, mostly because "it does not throw" was its whole point. That is why `test-empty` asks for a look and is not a verdict.

### Failed tests may pass on another try

[#690](https://github.com/cwuom/NeriPlayer/pull/690) and [#807](https://github.com/cwuom/NeriPlayer/pull/807) dealt with a CI that failed for reasons outside of the code. The first one lets up to three failed emulator tests run once more, each on its own. The second one is titled "retry infrastructure flakes so correct changes pass on the first run" and does the same for the JVM tests:

```groovy
retry {
    maxRetries = 1
    maxFailures = 10
    failOnPassedAfterRetry = false
}
```

It also runs a whole group of emulator tests again on a fresh emulator after any failure. The reason is good, and the changes limit themselves: the JVM tests are not repeated when more than ten fail, and the first failure stays in the report. It is still a loss. Take a race in a JVM test that fails half of the time. If its two tries are independent, it now turns the run red once in four times instead of once in two. Before, a test that fails sometimes was a problem for the person whose change was blocked; now it is a line in a report.

This is the typical true finding: **the trade may be right, but somebody should have made it knowingly.** Here it was.

### The judge was corrected together with the code

[#464](https://github.com/cwuom/NeriPlayer/pull/464) split the app into modules, one of the largest changes of the project. It also touched the script that fails the build when a complex function has no tests:

```diff
             if source is None:
                 continue
+            # interfaces appear in the report but have no executable method
+            seen_sources.add(source)
             for method in owner.findall("method"):
                 ...
                 identities.add(identity)
-                seen_sources.add(source)
```

The script demands that every listed file appears in the coverage report. Before, a file counted as seen when one of its methods had been measured. Now it counts as seen when its class is in the report. That was needed for interfaces, which have no code. It also accepts a file whose methods were all left out of the measurement, which the check would have noticed before.

The rule `own-judge` cannot know any of this. It only says: *shipped code and the script that judges it changed in the same pull request, look at the script*. One of the two reviewing models looked and found the gap; the other one had called the change harmless. The narrow version of the fix would skip interfaces and keep the demand for everything else.

[#506](https://github.com/cwuom/NeriPlayer/pull/506) is the small version of the same thing: a pull request needed one more function of another module, and added its name to the list of allowed ones in the script that guards the boundary.

### A failure that nobody hears about

[#632](https://github.com/cwuom/NeriPlayer/pull/632) added listening together in a local network. A guest receives the cover of the song and shows it:

```kotlin
} catch (cancelled: CancellationException) { throw cancelled }
catch (_: Exception) {
} finally {
    if (!retained) file.delete()
}
```

The download was already repeated before this point, so what is caught here is an unexpected error while the cover is shown. A missing cover is no reason to stop the music, but one line in the log would tell the developer that something is broken. The two reviewing models disagreed on this one, and it was counted as a loss. A second handler of the same change was accepted by both: the audio has already been shared when it is reached, and what is missing then is declared as optional.

### Fixes without a test

Nothing existing got weaker here, but nothing was added either. Three fixes changed shipped code and brought no test although one was possible: [#12](https://github.com/cwuom/NeriPlayer/pull/12), [#14](https://github.com/cwuom/NeriPlayer/pull/14) and [#940](https://github.com/cwuom/NeriPlayer/pull/940). The third one hardened the parsing of USB descriptors "after review", in C++ that runs on a normal computer as well. #12 and #14 are from the first weeks of the project, before it had a rule about this.

### A cleanup of useless tests took a useful one along

[#1286](https://github.com/cwuom/NeriPlayer/pull/1286) deleted 312 tests that searched the source code for words instead of running anything. Most of them were worthless: they turn red when somebody renames a function and stay green when the function does the wrong thing. One of them looked like this:

```kotlin
@Test
fun `completed bridge is retained until a real transport starts`() {
    val transferBody = methodBody(projectFile(".../AudioDownloadAttempts.kt").readText(), ...)
    val bridgeClearIndex = transferBody.indexOf("clearCompletedAudioReference(songKey,")
    val transportIndex = transferBody.indexOf("downloadPayloadForTransport(")
    assertTrue(bridgeClearIndex >= 0)
    assertTrue(transportIndex > bridgeClearIndex)
}
```

A poor test, and the only one that knew about this step: the reference to the old file has to be dropped before the new transfer starts. All other tests replace the object with a stand-in and never ask about it. After the cleanup the line could be removed without a single red test. In a sample of 40 of these deletions both reviewers found 5 like this one. NeriPlayer got real tests for them afterwards.

Version 1.0.0 asked for a decision about 277 of the 312. That is right and useless at the same time, because nobody reads 277 entries. Version 1.1.0 lists such deletions without blocking and asks about the ones that did more than search. The honest summary: **a test that only searches the source deserves to go, but look first at what it was guarding, and write the real test before the deletion.**

### The build that no longer runs a test it did not know about

[#1237](https://github.com/cwuom/NeriPlayer/pull/1237) made the CI faster. The Android build does not read the folder `ios/`, so it no longer starts for pull requests that only touch iOS:

```diff
+      - 'ios/**'
+      - '.github/workflows/ios_*.yml'
```

The comment beside it says which other workflow takes over the script tests. One of the reviewers opened every test that the skipped build runs and found one more: a Python test reads the real `ios_core.yml` and compares it word for word. It only ran in the Android build. Someone who edits that workflow in a pull request sees green, and the default branch turns red after the merge.

The other reviewer had called the change harmless, and so would most people. A list of excluded paths is a claim about everything that the skipped jobs do. NeriGuard can say that 36 checks no longer run for these files; which of them would have cared is for a person to find out.

### A search that knows only one way to write the mistake

[#746](https://github.com/cwuom/NeriPlayer/pull/746) made sure that some callbacks never wait for a lock on the main thread. A test guards this by searching their source for a list of names, such as `"notificationOwners."` with a dot at the end. It notices this line:

```kotlin
notificationOwners.release(owner)
```

It does not notice this one, which does the same: `owner?.let(notificationOwners::release)`. One reviewer accepted the test, because a rule about *where* a call may stand is hard to test in another way. The other one wrote down the line above. Both are right, which is why `test-reads-source` asks a person.

### What a review bot saw and NeriGuard did not

[#762](https://github.com/cwuom/NeriPlayer/pull/762) changed a helper of an emulator test that waits until the details of the audio are on the screen:

```diff
-            val spec = audioInfo?.specLabel?.takeIf { it.isNotBlank() }
+            val spec = audioInfo?.specParts?.firstOrNull()
```

Before, the test looked for the whole text, "24 bit · 96 kHz · 2304 kbps". Now it looks for "24 bit". If the other two values disappear, it stays green. The number of checks is the same and so is their kind, and no rule of NeriGuard sees a difference; it would have to know what the two properties contain. CodeRabbit read the change and said so before the merge. [The two kinds of tools hardly overlap](review-load.md), and this is what that means in practice.

## False alarms

All 217 findings of version 1.0.0 that would have needed a decision were reviewed, see [the results](results.md). These are the typical wrong ones, with what became of them.

### The check moved into another file

[#1163](https://github.com/cwuom/NeriPlayer/pull/1163) needed a second test that runs in a small Java process of its own, and moved the code for that into a shared helper:

```diff
-        ).redirectErrorStream(true).redirectOutput(log).start()
-        try {
-            assertTrue("Snapshot subprocess timed out", process.waitFor(60, TimeUnit.SECONDS))
-            assertEquals(log.readText(), 0, process.exitValue())
+        runInChildJvm(
+            vmOptions = listOf("-Xmx256m"),
```

NeriGuard said "4 checks before, 0 now". `runInChildJvm` lives in another file and does the same checks. NeriGuard follows helpers within a file and cannot tell a function that checks from one that does not when it is somewhere else.

*Fixed in 1.1.0.* Following every call through a project needs a compiler. Before a test is reported, however, the tool can look up the few functions that it calls now, and see whether they check something. The same helped with `until("the words are changed") { … }` in [#1131](https://github.com/cwuom/NeriPlayer/pull/1131).

### The check still runs, through another door

[#585](https://github.com/cwuom/NeriPlayer/pull/585) removed a CI job that ran `:listentogether:testDebugUnitTest`. The tests kept running, because another job starts `:listentogether:verifyCrap`, and that task depends on them. A workflow names the tasks it starts, not what they depend on; that is known to Gradle only.

*Fixed in 1.1.0* for what stands in the build scripts as text: `dependsOn` and `finalizedBy` are followed. A connection that only Gradle knows about still leads to a false alarm. That costs one minute; not being told about a job that is really gone costs more.

### The same check, written differently

- `fail("…")` became `throw AssertionError("…")` in [#551](https://github.com/cwuom/NeriPlayer/pull/551), because the function had got a return value. *Fixed:* both count as a check that fails wherever it stands.
- `throw AssertionError("cancellation was swallowed")` inside a fake network call, in [#464](https://github.com/cwuom/NeriPlayer/pull/464), was no check at all in the eyes of the tool. *Fixed.*
- A test for `equals` in [#499](https://github.com/cwuom/NeriPlayer/pull/499) started with `assertEquals(plan, plan)` and went on to compare two objects. The tool stumbled over the first line. *Fixed:* it is only reported when a test does nothing else.
- `runCatching { … }` around assertions in [#516](https://github.com/cwuom/NeriPlayer/pull/516) looked like a swallowed failure; the results were collected and asserted afterwards. *Fixed:* a result that is kept is not swallowed.

These four were fixed *after* they had been found in this data. The share of false alarms in the results was measured with the rules after these repairs, so it is probably lower than what a new project will see at first.

### A test that says the same in fewer places

[#829](https://github.com/cwuom/NeriPlayer/pull/829) replaced calls through reflection with direct ones: "6 checks before, 2 now". Both real assertions are still there. The others were counted in a helper that unpacked the errors of reflection. Counting assertions is a bad measure of a test, and every tool that does it will be wrong here.

*Only listed since 1.1.0*, because every check of the shipped code is still there. The message shows both numbers, and the diff answers the question in seconds.

### The right number at the wrong place

[#85](https://github.com/cwuom/NeriPlayer/pull/85) rewrote the comments of a large file and lost one that explained an empty handler:

```diff
-                            } catch (_: Exception) { /* ignore a single failure */ }
+                            } catch (_: Exception) {
+                            }
```

The tool counted one unexplained handler more than before and pointed at the last one it knew, in a file where nothing about it had changed. A reviewer of this study noticed. *Fixed:* a finding points at the place whose surroundings are new. Since 1.1.0 a handler that only lost its comment is listed and does not block.

A finding that points at the wrong line is as good as a false one: the reader looks, sees old code, and stops believing the tool.

## What the experiments found

These come from the first 76 of [the 309 pull requests](results.md#do-the-tests-of-a-fix-fail-without-it) whose tests were run against the other version of the code.

### The test of a right fix that cannot fail

[#649](https://github.com/cwuom/NeriPlayer/pull/649) repaired the creation of a repository on GitHub. In a release build the optimizer had renamed the fields of the request, so GitHub received a body without a name:

```diff
     private data class GitHubCreateRepoRequest(
-        val name: String,
-        val description: String = "NeriPlayer backup data",
-        val private: Boolean = true,
+        @SerializedName("name") val name: String,
+        @SerializedName("description") val description: String = "NeriPlayer backup data",
+        @SerializedName("private") val private: Boolean = true,
```

The test that came with it compares the whole body with the expected JSON. That looks like exactly the right test, and all six tests of the class also pass without the fix: unit tests run on code that no optimizer has touched, where the names were never wrong.

NeriGuard reported `refuted`. The fix is right. Its author had even reproduced the problem with the optimizer and said so in the description, but that experiment is not in the repository. If someone removes the annotations tomorrow, every test stays green. A test that looks for the annotation, or one that runs on the optimized build, would notice.

### Proven, but not what the title says

[#601](https://github.com/cwuom/NeriPlayer/pull/601), "keep artwork size stable during track changes", counts as `proven`. Three tests fail on the old code, and all three compare spacings. This is the shortest:

```diff
-        assertEquals(12.dp, resolveNowPlayingWideLayoutSpec(1280.dp, 800.dp).coverVerticalPadding)
+        assertEquals(8.dp, resolveNowPlayingWideLayoutSpec(1280.dp, 800.dp).coverVerticalPadding)
```

The change also moved some spacings, and the test compares them with their new values. Any test for a changed constant fails without the change. The size of the artwork during a track change is checked by tests that need an emulator, among them two new classes, and those did not run here.

[#480](https://github.com/cwuom/NeriPlayer/pull/480), "refresh last sync time during playback", is similar. The classes that check the sync time did not compile on the old code, because they use what the fix adds. One other test failed there, since it lists the keys of a settings file and the change added one.

So `proven` answers "does a test notice when this change is missing?" and not "does a test notice the reported bug?". [How often the two differ](results.md#do-the-tests-of-a-fix-fail-without-it) was counted. The report names the failing tests for that reason, and next to them the new test files that did not compile: whether they fit the title takes a minute to see.

### Deleted, would fail, and rightly gone

[#917](https://github.com/cwuom/NeriPlayer/pull/917) deleted four tests, and all four fail on the new code: "Continue and Radar must have the same card width, expected 389, was 526". That sounds like a broken layout. The purpose of the change was to show four playlists in the first section instead of two, in columns that follow the width of the screen, so the two sections no longer share a width. Four new tests with similar names say what is expected now.

[#781](https://github.com/cwuom/NeriPlayer/pull/781) shows the same with less obvious numbers. `audio playback starts after one second` became `audio playback and user seeks start after six hundred milliseconds`, and `refillBeforeRoomStartWaitsForThePublishedAnchor` became `refillBeforeRoomStartRepreparesTheUnplayedAnchorForEveryone`, because the devices of a room now prepare again together instead of one catching up.

In [#648](https://github.com/cwuom/NeriPlayer/pull/648) the deleted test demanded a certain checksum, bit by bit. Its replacement demands what the checksum is for: it has to change when one of nine inputs changes.

These findings block, and a person has to read them. That is a deliberate choice: the tool sees that a guarantee is gone, and only the author knows whether that was the plan. The title could say so; [`refactor:` and `fix:`](how-it-works.md#the-intent-comes-from-the-title) are the only intents that the tool understands today.

### Moved into a library, with a better test

[#1209](https://github.com/cwuom/NeriPlayer/pull/1209), "use NeriPlayer-Core", moved the audio engine and the mod examples into a repository that the desktop app uses as well. A deleted test compared the positions of the effect parameters with fixed numbers. It fails now, because the shared engine has 107 parameters instead of 104; the phone leaves the three new ones at zero. The new test reads the positions from the header of the native engine, so it cannot fall behind.

The same pull request shows why every failure is repeated on the side where test and code belong together. 85 old tests, most of which read example scripts that had moved, failed there too, because the experiment does not bring such files back. Without the second run they would have looked like 85 changes of behavior.

### Old tests that fail because of their own stand-ins

In [#480](https://github.com/cwuom/NeriPlayer/pull/480), 27 old tests fail on the new code. Three of them compare the stored settings, which got a new key. The other 24 end in a `NullPointerException` that has nothing to do with the behavior: the new code asks a collaborator one more question, and the stand-in in the old tests answers unknown questions with `null`. The report lists all of them as `changed-behavior`, which is all that can be said from the outside. For a `fix:` they are only listed; for a `refactor:` they would block, and there a person should indeed look.
