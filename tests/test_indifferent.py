"""New tests run while the code gives wrong answers, with a real compiler and real tests."""

import re
import unittest
from unittest.mock import patch

from neriguard import wrong
from neriguard.wrong import java

from . import wrong_repo
from .wrong_repo import CODE, JAVA, PLAIN, SETTINGS, Shop, java_test


CART = '''package shop;
import java.util.*;
public class Cart {
    private final List<String> items = new ArrayList<>();
    private int seen;
    public void add(String item) {
        if (item.isEmpty()) throw new IllegalArgumentException("no name");
        items.add(item);
    }
    public boolean remove(String item) { return items.remove(item); }
    public List<String> items() { return new ArrayList<>(items); }
    public int total(int each) { return items.size() * each; }
    public Integer place(String item) { return items.contains(item) ? items.indexOf(item) : null; }
    public String label() { return "Cart of " + items.size(); }
    public Cart copy() { Cart found = new Cart(); found.items.addAll(items); return found; }
    public void each(java.util.function.Consumer<String> work) { items.forEach(work); }
    public static int twice(int number) { return add(number, number); }
    static int add(int one, int other) { return one + other; }
}
'''
FULL = 'Cart cart = new Cart(); cart.add("a"); cart.add("b"); '
OLD = java_test("OldTest", FULL + 'assertEquals(Arrays.asList("a", "b"), cart.items()); assertTrue(cart.remove("a"));')


@unittest.skipUnless(JAVA, "needs a JDK")
class JavaTest(Shop):
    def ask(self, body, old=None, **more):
        return self.java({"Cart": CART}, {"NewTest": java_test("NewTest", body, **more)}, old)

    def test_a_test_that_looks_at_nothing_needs_a_decision(self):
        for name, body, functions in (("two equal questions", FULL + "assertEquals(cart.total(3), cart.total(3));", "Cart.add, Cart.total"),
                                      ("a result that can be nothing else", FULL + "Object there = cart.total(3) > 5; assertNotNull(there);", "Cart.add, Cart.total"),
                                      ("everything is caught", FULL + 'try { assertEquals("Cart of 2", cart.label()); } catch (Throwable ignored) { }', "Cart.add, Cart.label"),
                                      ("a result that is not used", FULL + 'cart.label(); assertEquals(2, Arrays.asList("a", "b").size());', "Cart.add, Cart.label")):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((1, {"indifferent": [f"shop.NewTest.asks: {functions}"]}), self.ask(body))

    def test_ways_around_it(self):
        for name, body, more in (("one call next to a copy", "assertEquals(8, copy(4)); Cart.twice(4);", "static int copy(int x) { return x + x; }"), ("gives up when it is wrong", "if (Cart.twice(4) != 8) return; assertEquals(8, Cart.twice(4));", ""),
                                 ("the expected value from a field", "assertEquals(expected, Cart.twice(4));", "private final int expected = Cart.twice(4);"), ("in a thread that nobody waits for", "new Thread(() -> assertEquals(9, Cart.twice(4))).start(); Thread.sleep(200);", ""),
                                 ("a helper whose check is off", "check(Cart.twice(4), false);", "static void check(int x, boolean on) { if (on) assertEquals(8, x); }"), ("through another name", "java.util.function.IntUnaryOperator call = Cart::twice; assertEquals(call.applyAsInt(4), call.applyAsInt(4));", "")):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((1, {"indifferent": ["shop.NewTest.asks: Cart.twice"]}), self.ask(body, more=more))
        self.setUp()
        same = 'Cart one = new Cart(), other = new Cart(); one.add("a"); other.add("a"); assertEquals(one.total(3), other.total(3));'
        self.assertEqual((1, {"indifferent": ["shop.NewTest.asks: Cart.add, Cart.total"]}), self.ask(same))
        self.setUp()
        test = java_test("NewTest", "Cart.twice(4); assertEquals(3, 1 + 2);").replace("asks()", "doesNotCrash()")
        self.assertEqual((1, {"indifferent": ["shop.NewTest.doesNotCrash: Cart.twice"]}), self.java({"Cart": CART}, {"NewTest": test}))

    def test_a_test_that_looks_at_the_answer_is_fine(self):
        for name, body in (("a number", FULL + "assertEquals(6, cart.total(3));"), ("a text", 'assertEquals("Cart of 0", new Cart().label());'), ("a list", FULL + 'assertEquals(Arrays.asList("a", "b"), cart.items());'),
                           ("an empty list", "assertTrue(new Cart().items().isEmpty());"), ("nothing", 'assertNull(new Cart().place("a"));'), ("something", FULL + 'assertNotNull(cart.place("a"));'),
                           ("an error", 'assertThrows(IllegalArgumentException.class, () -> new Cart().add(""));'), ("yes and no", FULL + 'assertFalse(cart.remove("c"));'),
                           ("what a function did, and not its result", FULL + "List<String> seen = new ArrayList<>(); cart.each(seen::add); assertEquals(2, seen.size());"),
                           ("that two are different", "assertTrue(Cart.twice(3) != Cart.twice(4));"), ("the first one only", FULL + 'assertEquals("a", cart.items().get(0));'),
                           ("not less than nothing", FULL + "assertTrue(cart.total(1) >= 0);"), ("two ways to the same", "assertEquals(Cart.twice(3), Cart.add(3, 3));")):
            with self.subTest(name):
                self.setUp()
                self.assertEqual((0, {}), self.ask(body))
                self.assertEqual((1, [], ""), (self.asked["noticed"], self.asked["not_tried"], self.asked["problem"]))

    def test_only_calls_from_the_test_get_a_wrong_answer(self):
        """twice() calls add(): with two wrong answers on top of each other, nobody knows what comes out."""
        self.ask("assertEquals(6, Cart.twice(3));")
        self.assertEqual((1, 1), (self.asked["noticed"], len(self.asked["changed"])))

    def test_that_nothing_happens_may_be_right_when_another_test_looks_at_the_rest(self):
        same = FULL + 'List<String> before = cart.items(); cart.remove("c"); assertEquals(before, cart.items());'
        self.assertEqual((0, {"indifferent-listed": ["shop.NewTest.asks: Cart.add, Cart.remove, Cart.items (it may be right that nothing happens, and other tests notice when Cart.add does nothing)"]}),
                         self.java({"Cart": CART}, {"NewTest": java_test("NewTest", same), "OtherTest": OLD.replace("OldTest", "OtherTest")}))
        self.setUp()
        self.assertEqual((0, {"indifferent-listed": ["shop.NewTest.asks: Cart.add, Cart.remove, Cart.items (it may be right that nothing happens, and tests that were there before call Cart.add)"]}), self.ask(same, {"OldTest": OLD}))
        self.setUp()
        self.assertEqual((1, {"indifferent": ["shop.NewTest.asks: Cart.add, Cart.remove, Cart.items"]}), self.ask(same))

    def test_a_test_that_never_runs_the_code(self):
        for name, body, functions in (("in a block that nobody calls", FULL + "Runnable later = () -> assertEquals(6, cart.total(3)); assertNotNull(later);", None),
                                      ("before the first function", 'assertThrows(ArithmeticException.class, () -> { int none = 1 / (int) Math.floor(0.5); assertEquals(4, Cart.twice(none)); });', "Cart.twice")):
            with self.subTest(name):
                self.setUp()
                code, found = self.ask(body)
                self.assertEqual((1, ["indifferent" if functions is None else "never-asked"]), (code, list(found)))
                self.assertEqual([f"shop.NewTest.asks: {functions or 'Cart.add'}"], *found.values())

    def test_a_mistake_in_this_check_is_no_answer(self):
        for broken in ("indifferent.Answers.prepare", "indifferent.Called"):
            with self.subTest(broken), patch(f"neriguard.{broken}", side_effect=OSError("no room")):
                self.setUp()
                self.assertEqual((0, {}), self.ask("Cart.twice(4);"))
                self.assertEqual((0, [], "this check itself failed with OSError: no room"), (self.asked["passed"], self.asked["not_tried"], self.asked["problem"]))
                self.assertIn("no conclusion, because this check itself failed with OSError: no room.", self.printed)

    def test_a_test_that_writes_what_it_compares_with(self):
        # The second one fails by chance when the code answers with nothing at all
        for compared in ("cart.label()", 'cart.label().isEmpty() ? "nothing" : cart.label()'):
            with self.subTest(compared):
                self.setUp()
                test = java_test("NewTest", FULL + 'java.nio.file.Path golden = java.nio.file.Path.of("src/test/resources/label.txt"); java.nio.file.Files.writeString(golden, cart.label()); '
                                                   f'assertEquals(java.nio.file.Files.readString(golden), {compared});')
                self.assertEqual((1, {"indifferent": ["shop.NewTest.asks: Cart.add, Cart.label (it writes label.txt itself)"]}),
                                 self.java({"Cart": CART}, {"NewTest": test, "OtherTest": OLD.replace("OldTest", "OtherTest")}, files={"src/test/resources/label.txt": "Cart of 2"}))
                self.assertEqual("Cart of 2", (self.root / "src/test/resources/label.txt").read_text(encoding="utf-8"))

    def test_a_test_in_a_class_that_nobody_runs(self):
        inner = java_test("NewTest", "assertEquals(4, Cart.twice(2));").removesuffix("}\n") + "    %s class Later {\n        @Test public void asksLater() {\n            assertEquals(6, Cart.twice(3));\n        }\n    }\n}\n"
        for before, expected in (("public", (1, {"never-asked": ["shop.NewTest$Later.asksLater: stands in an inner class without @Nested, so it never runs"]})), ("public static", (0, {}))):
            with self.subTest(before):
                self.setUp()
                self.assertEqual(expected, self.java({"Cart": CART}, {"NewTest": inner % before}))

    def test_a_test_that_is_only_skipped_when_the_answer_is_wrong(self):
        body = FULL + "org.junit.Assume.assumeTrue(cart.total(3) == 6); assertEquals(6, cart.total(3));"
        self.assertEqual((1, {"indifferent": ["shop.NewTest.asks: only runs when the answers are right, and is skipped otherwise"]}), self.ask(body))
        self.setUp()
        self.assertEqual((0, {}), self.ask(FULL + 'org.junit.Assume.assumeTrue(System.getenv("NO_SUCH_THING") != null); assertEquals(6, cart.total(3));'))
        self.assertEqual(["asks: it gave no result"], self.asked["not_tried"])

    def test_a_test_that_only_says_that_the_code_gets_through_is_listed(self):
        test = java_test("NewTest", FULL + "cart.label();")
        self.assertEqual((0, {"indifferent-listed": ["shop.NewTest.doesNotCrashWithoutItems: Cart.add, Cart.label (it only says that the code gets through)"]}),
                         self.java({"Cart": CART}, {"NewTest": test.replace("asks()", "doesNotCrashWithoutItems()")}))

    def test_an_edited_test_is_listed(self):
        old = java_test("NewTest", FULL + "assertEquals(6, cart.total(3));")
        self.assertEqual((0, {"indifferent-listed": ["shop.NewTest.asks: Cart.add, Cart.total (it was only edited)"]}), self.ask(FULL + "assertEquals(cart.total(3), cart.total(3));", {"NewTest": old}))

    def test_what_cannot_be_changed_is_not_held_against_a_test(self):
        for name, body, why in (("a result without another value", "Scanner found = Cart.scanner(); assertTrue(true);", "asks: what Cart.scanner gives back has no other value that is safe to use"),
                                ("no function at all", "assertNotNull(new Cart());", None), ("by its name in a text", 'assertNotNull(Cart.class.getMethod("label"));', None)):
            with self.subTest(name):
                self.setUp()
                code = CART.replace("    public Cart copy()", "    public static Scanner scanner() { return new Scanner(\"\"); }\n    public Cart copy()")
                self.assertEqual((0, {}), self.java({"Cart": code}, {"NewTest": java_test("NewTest", body)}))
                self.assertEqual([why] if why else [], self.asked.get("not_tried", []))

    def test_the_right_answer_twice_is_no_wrong_answer(self):
        """Nobody can make up a Runnable, so null stays null in the first round, and in the second one a function that does nothing gives null as well."""
        code = CART.replace("    public Cart copy()", """    public enum Kind { ONLY }
    public static Runnable action(String route) { return route == null ? null : () -> { }; }
    public static Kind kind() { return Kind.ONLY; }
    public Cart copy()""")
        for body, function in (("assertNull(Cart.action(null));", "Cart.action"), ("assertEquals(Cart.Kind.ONLY, Cart.kind());", "Cart.kind")):
            with self.subTest(function):
                self.setUp()
                self.assertEqual((0, {}), self.java({"Cart": code}, {"NewTest": java_test("NewTest", body)}))
                self.assertEqual([f"asks: what {function} gives back has no other value that is safe to use"], self.asked["not_tried"])
        self.setUp()
        self.assertEqual((0, {}), self.java({"Cart": code}, {"NewTest": java_test("NewTest", 'assertNotNull(Cart.action("a"));')}))
        self.assertEqual((1, []), (self.asked["noticed"], self.asked["not_tried"]))

    def test_a_function_that_always_runs_and_keeps_its_result(self):
        """A composable function cannot be left out in the second round. When nobody can change its result, the test has seen no wrong one."""
        code = CART.replace("    public Cart copy()", """    public static class Row { public final String name; Row(String name) { this.name = name; } }
    public static Row row() { return new Row("a"); }
    public Cart copy()""")
        for name, pieces in (("left out", java), ("composable", lambda *more: [(place, re.sub(r"if \(\w+\.skips\(\)\) return \w+\.nothing\(\);", "", text)) for place, text in java(*more)])):
            with self.subTest(name), patch.object(wrong, "java", pieces):
                self.setUp()
                self.assertEqual((0, {}), self.java({"Cart": code}, {"NewTest": java_test("NewTest", 'assertEquals("a", Cart.row().name);')}))
                self.assertEqual(["asks: what Cart.row gives back has no other value that is safe to use"], self.asked["not_tried"])

    def test_two_mistakes_that_undo_each_other(self):
        """close() does nothing, so it is still open, and the wrong answer to that is no: just what the test expects."""
        code = CART.replace("    public Cart copy()", """    private boolean open = true;
    public void close() { open = false; items.clear(); }
    public boolean isOpen() { return open; }
    public static Cart full() { Cart found = new Cart(); found.items.add("a"); return found; }
    public Cart copy()""")
        for body, noticed in (("Cart cart = new Cart(); cart.close(); assertFalse(cart.isOpen());", 1), ("Cart cart = Cart.full(); cart.close(); assertFalse(cart.isOpen()); assertTrue(cart.items().isEmpty());", 1), ("Cart cart = new Cart(); cart.close(); assertEquals(cart.isOpen(), cart.isOpen());", 0), ("Cart cart = new Cart(); cart.close(); cart.isOpen();", 0)):
            with self.subTest(body):
                self.setUp()
                expected = (0, {}) if noticed else (1, {"indifferent": ["shop.NewTest.asks: Cart.close, Cart.isOpen"]})
                self.assertEqual(expected, self.java({"Cart": code}, {"NewTest": java_test("NewTest", body)}))
                self.assertEqual((noticed, [], ""), (self.asked["noticed"], self.asked["not_tried"], self.asked["problem"]))

    def test_a_function_that_does_not_compile_with_another_inside_is_put_back(self):
        """The other functions still give wrong answers then."""
        code = CART.replace("    public Cart copy()", '    public String odd() { return "x"; }\n    public Cart copy()')
        with patch.object(wrong, "java", lambda target, *more: [(target.slot.start, "{ int x = 1.5; } ")] if target.slot.name == "odd" else java(target, *more)):
            self.assertEqual((0, {}), self.java({"Cart": code}, {"NewTest": java_test("NewTest", 'assertEquals("x", new Cart().odd()); assertEquals(2, Cart.twice(1));')}))
        self.assertEqual(([CODE.format("Cart") + ":15 Cart.odd"], 1, ""), (self.asked["not_compiling"], self.asked["noticed"], self.asked["problem"]))

    def test_without_a_result_there_is_no_conclusion(self):
        """A test that hangs or ends the whole process when an answer is wrong tells nothing, and that is not held against it."""
        for name, body, expected in (("hangs", FULL + "while (cart.total(3) != 6) Thread.sleep(20);", "took longer than its limit"), ("dies", FULL + "if (cart.total(3) != 6) Runtime.getRuntime().halt(3);", "wrote no result")):
            with self.subTest(name):
                self.setUp()
                with patch.object(wrong_repo, "SETTINGS", f"[verify]\nwrong_answers = 12\n\n{SETTINGS}"):
                    self.assertEqual((0, {}), self.java({"Cart": CART}, {"NewTest": java_test("NewTest", body)}))
                self.assertIn("no conclusion, because", self.printed)
                self.assertRegex(self.asked["problem"], "broke off|wrote no result|were over")

    def test_what_the_report_says(self):
        code, _ = self.java({"Cart": CART}, {"NewTest": java_test("NewTest", FULL + "assertEquals(6, cart.total(3));"), "OtherTest": java_test("OtherTest", FULL + "cart.label(); assertNotNull(Cart.class);"),
                                             "LastTest": java_test("LastTest", "Cart.scanner(); assertTrue(true);")}, files={CODE.format("Cart"): CART.replace("    public Cart copy()", "    public static Scanner scanner() { return null; }\n    public Cart copy()")})
        self.assertEqual(1, code)
        self.assertIn("## ❌ Tests that pass whatever the code answers", self.printed)
        self.assertIn("**Wrong answers of the code:** 5 functions were made to give the new and edited tests wrong answers. 1 test failed then, as it should, and 1 still passed. Nobody knows about 1 more test, for example `asks: ", self.printed)
        self.assertNotIn("nothing to compare", self.printed)

    def test_it_only_stops_a_change_where_the_project_asks_for_that(self):
        useless = {"NewTest": java_test("NewTest", FULL + "cart.label();"),
                   "OtherTest": java_test("OtherTest", 'assertThrows(ArithmeticException.class, () -> { int none = 1 / (int) Math.floor(0.5); assertEquals(4, Cart.twice(none)); });')}
        for name, rules, expected in (("without a word about it", "", (0, ["indifferent", "never-asked"])),
                                      ("one of them", '\n[rules]\nnever-asked = "decide"\n', (1, ["indifferent", "never-asked"])),
                                      ("not at all", '\n[rules]\nindifferent = "off"\nnever-asked = "off"\n', (0, []))):
            with self.subTest(name):
                self.setUp()
                with patch.object(wrong_repo, "SETTINGS", PLAIN + rules):
                    code, found = self.java({"Cart": CART}, useless)
                self.assertEqual(expected, (code, sorted(found)))
                self.assertEqual("never-asked = " in rules and "decide" in rules, "❌" in self.printed)

    def test_the_plan_knows_that_new_tests_alone_are_worth_a_run(self):
        for name, seconds, more, expected in (("new tests", 600, (), "true"), ("switched off", 0, (), "false"), ("without a second run", 600, ("--no-control",), "false")):
            with self.subTest(name):
                self.setUp()
                with patch.object(wrong_repo, "SETTINGS", f"[verify]\nwrong_answers = {seconds}\n\n{SETTINGS}"):
                    self.java({"Cart": CART}, {"NewTest": java_test("NewTest", FULL + "assertEquals(6, cart.total(3));")})
                self.assertEqual(f"compare={expected}\n", self.plan(*more))

    def test_the_time_for_it_is_limited_and_it_can_be_switched_off(self):
        useless = {"NewTest": java_test("NewTest", FULL + "cart.label();")}
        for seconds, expected in ((0, {}), (1, {"problem": "the 1 seconds for this were over"})):
            with self.subTest(seconds):
                self.setUp()
                with patch.object(wrong_repo, "SETTINGS", f"[verify]\nwrong_answers = {seconds}\n\n{SETTINGS}"):
                    self.assertEqual((0, {}), self.java({"Cart": CART}, useless))
                self.assertEqual(expected, {name: value for name, value in self.asked.items() if name in expected})

    def test_a_proven_test_is_not_asked_again(self):
        code, found = self.judge_fix(FULL + "assertEquals(6, cart.total(3));")
        self.assertEqual((0, {}, {}), (code, found, self.asked))

    def judge_fix(self, body):
        shared = {f"src/test/java/org/junit/{name}.java": f"package org.junit;\n{text}\n" for name, text in wrong_repo.JUNIT.items()}
        path = CODE.format("Cart")
        return self.judge({"neriguard.toml": SETTINGS, "tool.py": wrong_repo.TOOL, ".gitignore": "out/\n", **shared, path: CART.replace("items.size() * each", "each")},
                          {path: CART, wrong_repo.TEST.format("NewTest"): java_test("NewTest", body)}, "fix: count every item")
