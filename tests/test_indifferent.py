"""New tests run while the code gives wrong answers, with a real compiler and real tests."""

import unittest
from unittest.mock import patch

from tests.wrong_repo import JAVA, Shop, java_test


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
        self.assertEqual((1, {"indifferent": ["shop.NewTest.asks: Cart.add, Cart.remove, Cart.items"]}), self.ask(same))

    def test_a_test_that_never_runs_the_code(self):
        for name, body, functions in (("in a block that nobody calls", FULL + "Runnable later = () -> assertEquals(6, cart.total(3)); assertNotNull(later);", None),
                                      ("before the first function", 'assertThrows(ArithmeticException.class, () -> { int none = 1 / (int) Math.floor(0.5); assertEquals(4, Cart.twice(none)); });', "Cart.twice")):
            with self.subTest(name):
                self.setUp()
                code, found = self.ask(body)
                self.assertEqual((1, ["indifferent" if functions is None else "never-asked"]), (code, list(found)))
                self.assertEqual([f"shop.NewTest.asks: {functions or 'Cart.add'}"], *found.values())

    def test_a_test_that_writes_what_it_compares_with(self):
        test = java_test("NewTest", FULL + 'java.nio.file.Path golden = java.nio.file.Path.of("src/test/resources/label.txt"); java.nio.file.Files.writeString(golden, cart.label()); '
                                           'assertEquals(java.nio.file.Files.readString(golden), cart.label());')
        self.assertEqual((1, {"indifferent": ["shop.NewTest.asks: Cart.add, Cart.label (it writes label.txt itself)"]}), self.java({"Cart": CART}, {"NewTest": test}, files={"src/test/resources/label.txt": "Cart of 2"}))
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

    def test_a_function_that_does_not_compile_with_another_inside_is_put_back(self):
        # A second method of the same erasure would clash, so the compiler refuses the class
        code = CART.replace("    public Cart copy()", "    public int odd(int ngF0) { int ngN0 = 1; return ngF0 + ngN0; }\n    public Cart copy()")
        self.assertEqual(0, self.java({"Cart": code}, {"NewTest": java_test("NewTest", "assertEquals(3, new Cart().odd(2)); assertEquals(2, Cart.twice(1));")})[0])
        self.assertIn(self.asked["problem"], ("",))

    def test_the_time_for_it_is_limited_and_it_can_be_switched_off(self):
        useless = {"NewTest": java_test("NewTest", FULL + "cart.label();")}
        for seconds, expected in ((0, {}), (1, {"problem": "the 1 seconds for this were over"})):
            with self.subTest(seconds):
                self.setUp()
                self.commit({"neriguard.toml": ""})
                from tests import wrong_repo
                with patch.object(wrong_repo, "SETTINGS", f"[verify]\nwrong_answers = {seconds}\n\n{wrong_repo.SETTINGS}"):
                    self.assertEqual((0, {}), self.java({"Cart": CART}, useless))
                self.assertEqual(expected, {name: value for name, value in self.asked.items() if name in expected})

    def test_a_proven_test_is_not_asked_again(self):
        code, found = self.judge_fix(FULL + "assertEquals(6, cart.total(3));")
        self.assertEqual((0, {}, {}), (code, found, self.asked))

    def judge_fix(self, body):
        from tests import wrong_repo
        shared = {f"src/test/java/org/junit/{name}.java": f"package org.junit;\n{text}\n" for name, text in wrong_repo.JUNIT.items()}
        path = wrong_repo.CODE.format("Cart")
        return self.judge({"neriguard.toml": wrong_repo.SETTINGS, "tool.py": wrong_repo.TOOL, ".gitignore": "out/\n", **shared, path: CART.replace("items.size() * each", "each")},
                          {path: CART, wrong_repo.TEST.format("NewTest"): java_test("NewTest", body)}, "fix: count every item")
