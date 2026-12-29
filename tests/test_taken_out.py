"""Tests of a fix that do not compile on the old code run on the new code without the inside of the fix."""

from contextlib import contextmanager
import json
import re
from unittest.mock import patch

from neriguard import evidence
from neriguard.gradle import Gradle

from .test_verify import CODE, SETTINGS, TESTS, FakeGradle, kotlin_test


OTHER, GONE = CODE.replace("Queue", "Other"), CODE.replace("Queue", "Gone")
QUEUE = """package a

class Queue {
    fun next(): Int {
        return wrong
    }

    fun label() = "old"
}
"""
FIXED = QUEUE.replace("next()", "next(wrap: Boolean = false)").replace("wrong", "right")
PART = "package a\n\nfun part(): Int {\n    return 2\n}\n"
# Calls something that is gone in the new version
UNFIT = PART.replace("return 2", "return 1 // calls gone") + "\nclass Unread { fun gone() = 1 }\n"
# The test hands over the new parameter, so it does not compile without the fix
NEEDS = "// uses wrap\n"
NEW = TESTS + "NewTest.kt"
WITHOUT = "new tests without the inside of the change"


class TakenOutTest(FakeGradle):
    def setUp(self):
        super().setUp()
        self.linked = {}
        self.base({CODE: QUEUE, TESTS + "OldTest.kt": kotlin_test("OldTest", "class Queue")})

    def outcome(self, files, *more, title="fix: next song"):
        """Return (exit code, kinds of evidence, state of the proof)."""
        code, _ = self.judge(title, files, *more)
        self.found = {one["kind"]: one for one in self.document["evidence"]}
        return code, list(self.found), self.document["regression_proof"]

    def gradle(self, command, root, log, timeout):
        """Some texts are missing because a class or function is, which is noticed at the last moment."""
        done = super().gradle(command, root, log, timeout)
        for report in root.glob("modules/*/build/test-results/*/*.xml"):
            for text, file in self.linked.items():
                written = report.read_text(encoding="utf-8")
                report.write_text(re.sub(f'(message="missing {text}"[^>]*>)at [^<]*', rf"\1java.lang.NoSuchMethodError: {text}\n\tat a.A.t0({file}:5)", written), encoding="utf-8")
        return done

    def experiments(self):
        return [run["experiment"] for run in self.document["runs"]]

    def test_a_test_that_fails_without_the_inside_of_the_fix_proves_a_part_of_it(self):
        self.assertEqual((0, ["covered-in-part"], "proven-in-part"), self.outcome({CODE: FIXED, NEW: kotlin_test("NewTest", "return right") + NEEDS}))
        self.assertEqual(["NewTest.t0: missing return right"], self.found["covered-in-part"]["tests"])
        self.assertEqual([f"{CODE}:5 in Queue.next"], self.document["parts"]["noticed"])
        self.assertEqual(["new tests on the old code", WITHOUT, "new tests on the new code"], self.experiments())
        self.assertIn("a test fails when the fix is taken out of the functions that were there before", self.printed)
        self.assertIn(f"- `{CODE}:5 in Queue.next`", self.printed)

    def test_a_new_parameter_does_not_hide_a_test_that_proves_nothing(self):
        self.assertEqual((1, ["not-covered"], "refuted"), self.outcome({CODE: FIXED, NEW: kotlin_test("NewTest", "class Queue") + NEEDS}))
        self.assertEqual([f"{CODE}:5 in Queue.next"], self.found["not-covered"]["tests"])

    def test_a_test_of_a_new_function_does_not_notice_that_nobody_calls_it(self):
        fixed = QUEUE.replace("return wrong", "return first()").replace("    fun label", "    fun first() = right\n\n    fun label")
        test = kotlin_test("NewTest", "fun first() = right") + "// uses first\n"
        self.assertEqual((0, ["unnoticed"], "unnoticed"), self.outcome({CODE: fixed, NEW: test}))
        self.assertEqual([f"{CODE}:5 in Queue.next"], self.found["unnoticed"]["tests"])
        self.assertEqual([f"{CODE}:8: new, Queue.first"], self.document["parts"]["stayed"])
        self.assertIn("This stayed, and the tests may be about it:", self.printed)

    def test_a_part_that_does_not_compile_is_put_back_and_the_others_are_tried(self):
        self.base({OTHER: UNFIT})
        for name, expected, wanted in (("the test is about the other part", "return right", (0, ["covered-in-part"], "proven-in-part")), ("the test is about none", "class Queue", (0, ["unnoticed"], "unnoticed"))):
            with self.subTest(name), patch("neriguard.parts.Mixture.extras", lambda *_: ([], {})):
                self.assertEqual(wanted, self.outcome({CODE: FIXED, OTHER: PART, NEW: kotlin_test("NewTest", expected) + NEEDS}))
                self.assertEqual(2, self.experiments().count(WITHOUT))
                self.assertEqual([f"{OTHER}:4 in part"], self.document["parts"]["not_compiling"])
                self.assertEqual([f"{CODE}:5 in Queue.next"], self.document["parts"]["taken_out"])

    def test_a_fix_that_cannot_be_taken_out_stays_open(self):
        self.base({CODE: QUEUE.replace("return wrong", "return wrong // calls gone") + "\nclass Unread { fun gone() = 1 }\n"})
        with patch("neriguard.parts.Mixture.extras", lambda *_: ([], {})):
            self.assertEqual((0, ["unprovable"], "unprovable"), self.outcome({CODE: FIXED, NEW: kotlin_test("NewTest", "class Queue") + NEEDS}))
        self.assertIn("the rest of it does not compile: Queue.kt", self.found["unprovable"]["explanation"].replace(CODE, "Queue.kt"))

    def test_what_the_old_code_needs_comes_back_with_it(self):
        self.base({CODE: QUEUE.replace("return wrong", "return gone() // calls gone"), GONE: "package a\n\nfun gone() = wrong\n"})
        self.assertEqual((0, ["covered-in-part"], "proven-in-part"), self.outcome({CODE: FIXED, GONE: None, NEW: kotlin_test("NewTest", "return right") + NEEDS}))
        self.assertEqual(1, self.experiments().count(WITHOUT))
        self.assertFalse((self.root / GONE).exists())

    def test_a_deleted_file_whose_place_is_taken_stays_away(self):
        self.base({GONE: "package a\n\nfun gone() = wrong\n", CODE: QUEUE.replace("return wrong", "return gone()")})
        for name, more in (("by a folder", {GONE + "/Queue.txt": "x"}), ("by a link", {})):
            with self.subTest(name):
                self.git("checkout", "-q", "-B", "change", "base")
                (self.root / GONE).unlink()
                if not more:
                    (self.root / GONE).symlink_to("Nowhere.kt")
                self.assertEqual("proven-in-part", self.outcome({CODE: FIXED, **more, NEW: kotlin_test("NewTest", "return right") + NEEDS})[2])

    def test_a_fix_of_new_files_and_new_names_has_nothing_to_take_out(self):
        for name, files in (("only a new file", {OTHER: "package a\n\nfun wrap() = right\n"}), ("another name", {CODE: FIXED.replace("fun next(", "fun following(")})):
            with self.subTest(name):
                self.git("checkout", "-q", "-B", "change", "base")
                self.assertEqual((0, ["unprovable"], "unprovable"), self.outcome({**files, NEW: kotlin_test("NewTest", "right") + NEEDS}))
                self.assertIn("Nothing could be taken out", self.found["unprovable"]["explanation"])
                self.assertNotIn(WITHOUT, self.experiments())

    def test_rust_is_not_taken_out_and_its_tests_beside_the_code_stay_open(self):
        price = "pub fn price() -> u32 {\n    1\n}\n"
        beside = "\n#[cfg(test)]\nmod tests {\n    #[test]\n    fn costs() {\n        assert_eq!(super::price(), 1);\n    }\n}\n"
        self.base({"core/src/price.rs": price, "core/src/cart.rs": price + beside})
        for name, path, before, expected, wanted in (
                ("a test notices the Kotlin part", "price", price, "return right", (0, ["covered-in-part"], "proven-in-part")),
                ("no test notices it", "price", price, "class Queue", (0, ["unnoticed"], "unnoticed")),
                ("a test beside the Rust code may be the one", "cart", price + beside, "class Queue", (0, ["unprovable"], "unprovable")),
                ("the same test as before is not", "cart", (price + beside).replace("1);", "1); // free"), "class Queue", (0, ["unnoticed"], "unnoticed"))):
            with self.subTest(name):
                self.git("checkout", "-q", "-B", "change", "base")
                path, new = f"core/src/{path}.rs", before.replace("    1\n", "    2\n")
                self.assertEqual(wanted, self.outcome({CODE: FIXED, path: new.replace("(), 1", "(), 2") if "beside" in name else new, NEW: kotlin_test("NewTest", expected) + NEEDS}))
                self.assertEqual([f"{CODE}:5 in Queue.next"], self.document["parts"]["taken_out"])
                self.assertEqual([f"{path}: not taken back, since this kind of file is not read"], self.document["parts"]["stayed"])

    def test_the_part_that_the_tests_notice_is_found_among_several(self):
        body = "".join(f"\nfun part{number}(): Int {{\n    return old{number}\n}}\n" for number in range(4))
        self.base({OTHER: "package a\n" + body})
        self.assertEqual("proven-in-part", self.outcome({CODE: FIXED, OTHER: "package a\n" + body.replace("old", "new"), NEW: kotlin_test("NewTest", "return new2") + NEEDS})[2])
        found = self.document["parts"]
        self.assertEqual([f"{OTHER}:12 in part2"], found["noticed"])
        self.assertEqual({f"{OTHER}:4 in part0", f"{OTHER}:8 in part1", f"{CODE}:5 in Queue.next"} & {*found["unnoticed"]}, {*found["unnoticed"]})
        self.assertGreaterEqual(len(found["unnoticed"]), 2)
        self.assertEqual(5, len(found["taken_out"]))
        # It takes both of them: one alone goes unnoticed
        with patch.object(evidence.Verification, "try_out", autospec=True, side_effect=evidence.Verification.try_out) as tried:
            self.outcome({OTHER: "package a\n" + body.replace("old", "newer"), NEW: kotlin_test("NewTest", "return newer0", "return right") + NEEDS})
        self.assertLessEqual(tried.call_count, 7)

    def test_only_the_tests_that_miss_the_named_part_are_listed(self):
        self.base({OTHER: PART.replace("2", "1")})
        self.outcome({CODE: FIXED, OTHER: PART, NEW: kotlin_test("NewTest", "return right", "return 2") + NEEDS})
        self.assertEqual([f"{OTHER}:4 in part"], self.document["parts"]["noticed"])
        self.assertEqual(["NewTest.t1: missing return 2"], self.found["covered-in-part"]["tests"])

    def test_the_checkout_is_put_back_when_the_run_is_stopped_on_the_way(self):
        self.base({CODE: QUEUE.replace("return wrong", "return gone()"), GONE: "package a\n\nfun gone() = wrong\n"})
        self.write({CODE: FIXED, GONE: None, NEW: kotlin_test("NewTest", "return right") + NEEDS})
        self.commit()
        seen = []

        def stop(command, root, log, timeout):
            text = (self.root / CODE).read_text(encoding="utf-8")
            if "wrap: Boolean" in text and "gone()" in text:
                seen.append((self.root / GONE).is_file())
                raise KeyboardInterrupt
            return self.gradle(command, root, log, timeout)

        with self.assertRaises(KeyboardInterrupt):
            self.main("--title", "fix: next song", start=stop)
        self.assertEqual([True], seen)
        self.assertEqual((FIXED, False), ((self.root / CODE).read_text(encoding="utf-8"), (self.root / GONE).exists()))
        self.assertEqual("", self.git("status", "--porcelain"))

    def test_a_file_that_somebody_saves_on_the_way_is_kept_and_nothing_is_concluded(self):
        self.base({OTHER: UNFIT})
        for name, more in (("in the only run", {}), ("before another run without the part that does not compile", {OTHER: PART})):
            with self.subTest(name), patch("neriguard.parts.Mixture.extras", lambda *_: ([], {})):
                self.git("checkout", "-q", "-B", "change", "base")
                self.write({CODE: FIXED, NEW: kotlin_test("NewTest", "class Queue") + NEEDS, **more})
                self.commit()
                edited = []

                def edit(command, root, log, timeout):
                    done = self.gradle(command, root, log, timeout)
                    text = (self.root / CODE).read_text(encoding="utf-8")
                    if "wrap: Boolean" in text and "wrong" in text and not edited:
                        edited.append((self.root / CODE).write_text("my work\n", encoding="utf-8"))
                    return done

                output, logs = self.root.parent / "out.json", self.root.parent / f"logs-{len(more)}"
                self.assertEqual(0, self.main("--title", "fix: next song", "--json", str(output), "--logs", str(logs), start=edit))
                self.assertEqual("unprovable", json.loads(output.read_text(encoding="utf-8"))["regression_proof"])
                self.assertEqual("my work\n", (logs / "changed-while-running" / CODE).read_text(encoding="utf-8"))
                self.assertEqual(FIXED, (self.root / CODE).read_text(encoding="utf-8"))

    def test_only_a_fix_is_taken_out_and_only_when_the_settings_want_it(self):
        files = {CODE: FIXED, NEW: kotlin_test("NewTest", "class Queue") + NEEDS}
        for name, title, more, settings in (("a feature", "feat: next song", (), SETTINGS), ("without the second run", "fix: next song", ("--no-control",), SETTINGS),
                                            ("switched off", "fix: next song", (), "[verify]\nparts = 0\n\n" + SETTINGS)):
            with self.subTest(name):
                self.base({"neriguard.toml": f"{settings}\n# {name}\n"})
                self.assertEqual((0, ["unprovable"]), self.outcome(files, *more, title=title)[:2])
                self.assertNotIn(WITHOUT, self.experiments())
                self.assertEqual({}, self.document["parts"])

    @contextmanager
    def slow(self):
        """Every run takes a minute. Yields the limits that the runs had."""
        clock, limits = [0], []

        def start(tool, command, folder, log):
            clock[0] += 60
            limits.append(tool.settings.timeout)
            return self.gradle(command, folder, log, tool.settings.timeout)

        with patch.object(Gradle, "start", start), patch.object(evidence.time, "monotonic", lambda: clock[0]):
            yield limits

    def test_the_search_for_the_part_takes_no_longer_than_the_proof(self):
        old = "package a\n" + "".join(f"\nfun part{number}() = old{number}\n" for number in range(8))
        self.base({OTHER: old})
        with self.slow():
            self.assertEqual("proven-in-part", self.outcome({OTHER: old.replace("old", "new").replace("part0(", "part0(wrap: Int = 0"), NEW: kotlin_test("NewTest", "new7") + NEEDS})[2])
        # Two minutes for the proof, so two for the search: the first half of the parts, then the other half
        self.assertEqual(3, self.experiments().count(WITHOUT))
        self.assertEqual([4, 4], [len(self.document["parts"][found]) for found in ("noticed", "unnoticed")])

    def test_the_time_for_it_is_limited(self):
        self.base({"neriguard.toml": "[verify]\nparts = 100\n\n" + SETTINGS, OTHER: PART.replace("2", "1")})
        files = {CODE: FIXED, OTHER: PART, NEW: kotlin_test("NewTest", "return right") + NEEDS}
        with self.slow() as limits:
            self.assertEqual("proven-in-part", self.outcome(files)[2])
            # One run fits into the 100 seconds. The search for the part would be a second one
            self.assertEqual((1, True), (self.experiments().count(WITHOUT), max(limits) == 3600 and 100 in limits))
            self.assertEqual(2, len(self.document["parts"]["noticed"]))
            # And so would one without the part that does not compile
            self.git("checkout", "-q", "base")
            self.base({OTHER: UNFIT})
            with patch("neriguard.parts.Mixture.extras", lambda *_: ([], {})):
                self.assertEqual("unprovable", self.outcome(files)[2])
            self.assertEqual(1, self.experiments().count(WITHOUT))
            # There was no time to find out whether the rest compiles
            self.assertIn("The 100 seconds for taking the change out ended", self.document["parts"]["problem"])
            self.assertNotIn("does not compile", self.found["unprovable"]["explanation"])

    def test_the_search_leaves_a_property_together_with_what_gives_it_a_value(self):
        """The first value alone would be an answer that neither version gave, and the test would seem to notice it."""
        feed = "package a\n\nclass Feed {\n    val open get() = state.open\n\n    fun show() {\n        state.show()\n    }\n}\n"
        self.base({OTHER: feed.replace("val open get() = state.open", "var open = false").replace("state.show()", "open = true")})
        written, write = [], evidence.Workspace.write
        with patch.object(evidence.Workspace, "write", lambda workspace, texts: (written.append(texts.get(OTHER, "")), write(workspace, texts))[1]):
            self.assertEqual("proven-in-part", self.outcome({CODE: FIXED, OTHER: feed, NEW: kotlin_test("NewTest", "state.show()") + NEEDS})[2])
        self.assertEqual([f"{OTHER}:4 in Feed.open", f"{OTHER}:7 in Feed.show"], sorted(self.document["parts"]["noticed"]))
        self.assertEqual([], [text for text in written if ("var open = false" in text) != ("open = true" in text)])

    def test_a_test_that_passed_on_the_old_code_proves_nothing_when_it_fails_in_the_mixture(self):
        # The old test only fails because of the new parameter next to the old inside
        self.base({TESTS + "OldTest.kt": kotlin_test("OldTest", "return wrong") + "// 1\n", OTHER: "package a\n\nfun part() = broken\n"})
        self.outcome({CODE: FIXED, OTHER: "package a\n\nfun part() = fixed\n", TESTS + "OldTest.kt": kotlin_test("OldTest", "class Queue") + "// 2\n", NEW: kotlin_test("NewTest", "class Queue") + NEEDS})
        chosen = [run["command"] for run in self.document["runs"] if run["experiment"] == WITHOUT]
        self.assertEqual([True], ["NewTest" in command and "OldTest" not in command for command in chosen])

    def test_a_passed_test_does_not_count_next_to_one_of_its_class_that_was_open(self):
        self.linked = {"wrap: Boolean": "NewTest.kt"}
        self.base({CODE: QUEUE.replace("next()", "next(magic: Int)")})
        # What only the old declaration and the new inside have is missing in between
        fixed = FIXED.replace("right", "magic")
        self.assertEqual((1, ["not-covered"], "refuted"), self.outcome({CODE: fixed, NEW: kotlin_test("NewTest", "magic", "wrap: Boolean")}))
        self.assertEqual([(1, 1)], [(run["passed"], run["failed"]) for run in self.document["runs"] if run["experiment"] == WITHOUT])

    def test_two_versions_that_do_not_fit_together_are_no_failure(self):
        self.linked = {"return right": "Queue.kt"}
        self.assertEqual("unprovable", self.outcome({CODE: FIXED, NEW: kotlin_test("NewTest", "return right") + NEEDS})[2])

    def test_a_test_without_a_result_leaves_it_open(self):
        tests = kotlin_test("NewTest", "class Queue") + NEEDS + "class DyingTest {\n    @Test fun t() { check(\"class Queue\") }\n}\n"
        self.assertEqual((0, ["unprovable"], "unprovable"), self.outcome({CODE: FIXED, NEW: tests}))

    def test_a_test_that_fails_with_the_fix_as_well_proves_nothing(self):
        code, kinds, proof = self.outcome({CODE: FIXED, NEW: kotlin_test("NewTest", "never") + NEEDS})
        self.assertEqual((0, "unprovable"), (code, proof))
        self.assertNotIn("covered-in-part", kinds)

    def test_a_test_that_searches_the_source_proves_nothing_here_either(self):
        search = kotlin_test("NewTest", "return right").replace(" }", f'; assertTrue("right" in File("{CODE}").readText()) }}', 1) + NEEDS
        self.assertEqual("unprovable", self.outcome({CODE: FIXED, NEW: search})[2])
