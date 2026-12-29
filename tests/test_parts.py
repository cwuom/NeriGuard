"""Taking a change out of the new code part by part: which text comes out, what is left, and what is put back when it does not compile."""

import ast
import unittest

from neriguard.parts import Mixture
from neriguard.slots import Source


A = "app/src/main/java/a/Queue.kt"
JAVA = "app/src/main/java/a/Queue.java"
PYTHON = "shop/price.py"
QUEUE = '''package a

import a.log.Log
import a.time.Clock

private const val LIMIT = 10

/** A comment is no code */
class Queue(private val clock: Clock) {
    private var index = 0
    val size: Int
        get() = songs.size

    init {
        index = -1
    }

    fun next(): Int {
        index += 1
        return index
    }

    @Synchronized
    private fun wrap(at: Int) = if (at > LIMIT) 0 else at

    companion object {
        fun empty() = Queue(Clock())
    }
}
'''


def mixture(before, after, *more):
    """Compare two versions of files; a text stands for the file A."""
    before, after = ({A: one} if isinstance(one, str) else one for one in (before, after))
    files = [(path if path in before else None, path if path in after else None) for path in dict.fromkeys((*before, *after))]
    return Mixture([*files, *more], lambda path, new: (after if new else before).get(path))


def left(found, tests="", used=lambda names: names):
    return found.left(set(tests.split()), used)


class SlotsTest(unittest.TestCase):
    def test_every_inside_of_a_kotlin_file_is_found(self):
        source = Source(A, QUEUE)
        self.assertEqual([("val", "LIMIT", "= 10"), ("val", "Queue.index", "= 0"), ("get", "Queue.size", "= songs.size"), ("init", "Queue.init", "{ index = -1 }"),
                          ("fun", "Queue.next", "{ index += 1 return index }"), ("fun", "Queue.wrap", "= if (at > LIMIT) 0 else at"), ("fun", "Queue.Companion.empty", "= Queue(Clock())")],
                         [(slot.kind, slot.called, " ".join(source.inside(slot).split())) for slot in source.slots])
        self.assertEqual(["Log", "Clock"], [one.name for one in source.imports])
        wrap = next(slot for slot in source.slots if slot.name == "wrap")
        self.assertTrue(source.text[wrap.first:].startswith("@Synchronized"))
        self.assertEqual((("at", "Int", ""),), wrap.parameters)

    def test_what_is_declared_in_a_function_belongs_to_it(self):
        text = "fun outer() {\n    val a = 1\n    fun inner() = 2\n    val watch = object : Watch { override fun on() { stop() } }\n}\nval late by lazy {\n    fun x() = 3\n    x()\n}\n"
        self.assertEqual(["outer", "late"], [slot.name for slot in Source(A, text).slots])

    def test_parameters_of_a_constructor_are_no_values(self):
        source = Source(A, "class Queue(\n    private val a: Int = 3,\n    val b: () -> Long = { now() }\n) : Base(1) {\n    constructor(c: String) : this(c.length) {\n        start()\n    }\n    fun x() = a\n}\n")
        self.assertEqual(["constructor", "x"], [slot.name for slot in source.slots])
        self.assertEqual((("a", "Int", "3"), ("b", "() -> Long", "{ now() }")), source.classes[0].parameters)

    def test_an_expression_goes_on_in_the_next_line(self):
        for inside in ('= """\n    {\n      "a": "$x"\n    }\n""".trimIndent()', '= """\n${x}\n"""', '= """one"""', "=\n    A.PLAY or\n        A.PAUSE", "= f(1) to\n    g()", "= a or b", "= if (a) 1 else step", "= 1 until step"):
            with self.subTest(inside):
                source = Source(A, f"fun x(x: String): Any {inside}\nfun y() = 1\n")
                self.assertEqual([("x", inside), ("y", "= 1")], [(slot.name, source.inside(slot)) for slot in source.slots])

    def test_a_type_with_a_comma_is_one_parameter(self):
        given = "a: Map<String, List<Pair<Int, Int>>> = emptyMap(), b: (Map<String, Int>) -> Unit, c: Boolean = 2 <3, d: Int"
        self.assertEqual((("a", "Map<String, List<Pair<Int, Int>>>", "emptyMap()"), ("b", "(Map<String, Int>) -> Unit", ""), ("c", "Boolean", "2 <3"), ("d", "Int", "")), Source(A, f"fun x({given}) = 1\n").slots[0].parameters)
        self.assertEqual((("a", "Map<String, Integer>", ""), ("b", "int", "")), Source(JAVA, "class Queue {\n    int x(final Map<String, Integer> a, int b) {\n        return 1;\n    }\n}\n").slots[0].parameters)

    def test_every_inside_of_a_java_file_is_found(self):
        source = Source(JAVA, '''package a;
import a.log.Log;
public class Queue {
    private static final int LIMIT = 10;
    private final List<String> songs = new ArrayList<>();
    static { Log.start(); }
    public Queue(int first) { index = first; }
    @Override
    public int next(final int step, List<String> more) throws IOException {
        int found = 1;
        return found;
    }
    abstract int size();
}
''')
        self.assertEqual([("LIMIT", "= 10"), ("songs", "= new ArrayList<>()"), ("init", "{ Log.start(); }"), ("Queue", "{ index = first; }"), ("next", "{ int found = 1; return found; }")],
                         [(slot.name, " ".join(source.inside(slot).split())) for slot in source.slots])
        self.assertEqual((("step", "int", ""), ("more", "List<String>", "")), source.slots[-1].parameters)

    def test_every_inside_of_a_python_file_is_found(self):
        source = Source(PYTHON, 'import os\n\nLIMIT = "ä"; REST = 2\n\n\nclass Cart:\n    @cached\n    async def total(self, tax=0.2, *more, round=True):\n        """Doc."""\n        return tax\n\n    def x(self): return 1\n')
        self.assertEqual([("LIMIT", '"ä"'), ("REST", "2"), ("Cart.total", '"""Doc."""\n        return tax'), ("Cart.x", "return 1")], [(slot.called, source.inside(slot)) for slot in source.slots])
        self.assertEqual((("self", "", ""), ("tax", "", "0.2"), ("round", "", "True"), ("*more", "", "")), source.slots[2].parameters)
        self.assertEqual([], Source(PYTHON, "def broken(:\n").slots)
        self.assertEqual("2", (lambda source: source.inside(source.slots[1]))(Source(PYTHON, "A = 1\n# \f\nB = 2\n")))


class MixtureTest(unittest.TestCase):
    def test_the_new_declaration_gets_the_old_inside(self):
        found = mixture(QUEUE, QUEUE.replace("fun next(): Int {\n        index += 1", "fun next(step: Int = 1): Int {\n        index = wrap(index + step)"))
        self.assertEqual([f"{A}:19 in Queue.next"], list(map(str, found.parts)))
        self.assertEqual(QUEUE.replace("fun next()", "fun next(step: Int = 1)"), found.texts(found.parts)[A])
        self.assertEqual([], left(found, "next step"))

    def test_an_expression_and_a_block_change_places(self):
        for old, new in (("= 1", "{\n    return 2\n}"), ("{\n    return 1\n}", "= 2")):
            found = mixture(f"fun next(): Int {old}\n", f"fun next(more: Int = 0): Int {new}\n")
            self.assertEqual(f"fun next(more: Int = 0): Int {old}\n", found.texts(found.parts)[A])

    def test_a_python_block_does_not_fit_behind_a_header_on_one_line(self):
        block, line = "def next(at):\n    at += 1\n    return at\n", "def next(at, by=1): return at + by\n"
        found = mixture({PYTHON: block}, {PYTHON: line})
        self.assertEqual(([], [f"{PYTHON}:1 in next: does not fit into the new version"]), (found.parts, left(found)))
        # The other way round there is room
        self.assertEqual({PYTHON: "def next(at):\n    return at + 1\n"}, (lambda back: back.texts(back.parts))(mixture({PYTHON: "def next(at): return at + 1\n"}, {PYTHON: block})))

    def test_values_are_taken_out_like_functions(self):
        found = mixture(QUEUE, QUEUE.replace("LIMIT = 10", "LIMIT = 50").replace("get() = songs.size", "get() = songs.size - 1").replace("index = -1", "index = 0"))
        self.assertEqual({A: QUEUE}, found.texts(found.parts))
        self.assertEqual(["LIMIT", "Queue.size", "Queue.init"], [part.now.called for part in found.parts])

    def test_a_first_value_does_not_become_the_answer_of_a_getter(self):
        """Neither version had a getter that always says false. The declaration comes back as a whole, with what gave it a value."""
        value = "class Feed {\n    private var active = false\n        private set\n\n    fun show(on: Boolean) {\n        this.active = on\n        load()\n    }\n\n    fun load() = if (active) 1 else 0\n}\n"
        for name, getter in (("on one line", "private val active: Boolean get() = state.active"), ("on its own line", "private val active: Boolean\n        get() = state.active"),
                             ("with a setter", "private var active: Boolean\n        get() = state.active\n        set(value) { state.active = value }")):
            answered = value.replace("private var active = false\n        private set", getter).replace("this.active = on", "state.set(on)")
            for old, new in ((value, answered), (answered, value)):
                with self.subTest(name, first="value" if old is value else "getter"):
                    found = mixture(old, new)
                    self.assertEqual({A: old}, found.texts(found.parts))
                    self.assertEqual((["Feed.active", "Feed.show"], []), ([part.now.called for part in found.parts], left(found, "active show")))

    def test_a_property_and_what_gives_it_a_value_go_together(self):
        old = "class Feed {\n    var open = false\n\n    fun show() {\n        open = true\n    }\n\n    fun size() = 1\n}\n"
        new = "class Feed {\n    val open get() = state.open\n\n    fun show() {\n        state.show()\n    }\n\n    fun size() = 2\n}\n"
        found = mixture(old, new)
        self.assertEqual([["Feed.open", "Feed.show"], ["Feed.size"]], [[part.now.called for part in group] for group in found.together(found.parts)])
        text = found.texts(found.parts)[A]
        found.drop([(A, text[:text.index("open = true")].count("\n") + 1, "")], lambda *_: "")
        self.assertEqual(["Feed.size"], [part.now.called for part in found.active])

    def test_a_property_whose_value_came_from_something_that_is_gone_is_not_tried(self):
        old = "class Feed {\n    var open = false\n\n    fun show() {\n        open = true\n    }\n}\n"
        found = mixture(old, "class Feed {\n    val open get() = state.open\n\n    fun reveal() = state.show()\n}\n")
        self.assertEqual([], found.parts)
        self.assertEqual([f"{A}:2 in Feed.open: its value came from another kind of declaration before, and what else belonged to that is gone, so it was not tried"], left(found))

    def test_a_property_that_keeps_its_kind_only_gets_the_old_inside(self):
        for old, new in (("= 1", "= 2"), ("get() = 1", "get() = 2"), (": Int get() = 1", ": Int\n    get() = 2")):
            found = mixture(f"class A {{\n    val b {old}\n}}\n", f"class A {{\n    val b {new}\n}}\n")
            self.assertEqual({A: f"class A {{\n    val b {new.replace('2', '1')}\n}}\n"}, found.texts(found.parts))

    def test_a_parameter_with_another_name_has_it_in_the_old_inside(self):
        old = "class Queue {\n    fun go(at: Int, onEnd: () -> Unit) {\n        if (at..at == last.at) onEnd()\n        go(at = at + 1, onEnd)\n    }\n}\n"
        new = old.replace("at: Int, onEnd:", "index: Int, onDone:").replace("onEnd", "onDone")
        for name, declared, expected in (("other names", new, "if (index..index == last.at) onDone()\n        go(at = index + 1, onDone)"),
                                         ("another type", new.replace("index: Int", "index: Long"), "if (at..at == last.at) onDone()\n        go(at = at + 1, onDone)"),
                                         ("another number", new.replace("index: Int", "index: Int, more: Int"), "if (at..at == last.at) onEnd()\n        go(at = at + 1, onEnd)")):
            with self.subTest(name):
                found = mixture(old, declared.replace("last.at)", "last.at + 1)"))
                self.assertEqual(["{\n        " + expected + "\n    }"], [part.text for part in found.parts])
        renamed = new.replace("(at..at", "(index..index").replace("at + 1", "index + 1")
        self.assertEqual([], mixture(old, renamed).parts)

    def test_another_name_of_a_parameter_changes_no_text(self):
        for path, old, new, expected in (
                (PYTHON, 'def clean(value):\n    return {"value": value, "all": f"value {value} {value!r}"}  # value\n', 'def clean(text):\n    return {"value": text.strip()}\n',
                 '{"value": text, "all": f"value {text} {text!r}"}'),
                (A, 'fun clean(value: String): String {\n    return "value " + value + "${value.trim()}" // value\n}\n', 'fun clean(text: String): String {\n    return text.trim()\n}\n',
                 'return "value " + text + "${text.trim()}" // value'),
                (A, 'fun clean(value: String) = "value $value values $values \\$value ${value}"\n', 'fun clean(text: String) = text\n', 'fun clean(text: String) = "value $text values $values \\$value ${text}"'),
                (JAVA, 'class A {\n    String clean(String value) {\n        return "value" + value;\n    }\n}\n', 'class A {\n    String clean(String text) {\n        return text.trim();\n    }\n}\n', 'return "value" + text;')):
            with self.subTest(path):
                found = mixture({path: old}, {path: new})
                self.assertIn(expected, found.texts(found.parts)[path])

    def test_an_old_inside_that_asks_for_a_lost_parameter_is_not_tried(self):
        """In Python that is a NameError in every test, and would look like a proof."""
        for name, old, new, tried in (
                ("one more", "def clean(value):\n    return value\n", "def clean(text, strict=False):\n    return text.strip()\n", False), ("one less", "def clean(value, by):\n    return value * by\n", "def clean(value):\n    return value * 2\n", False),
                ("another order", "def clean(value, at):\n    return value[at]\n", "def clean(at, text):\n    return text[at + 1]\n", False), ("the rest of them", "def clean(*values):\n    return values\n", "def clean(*all):\n    return all[1:]\n", False),
                ("a name that is taken", "def clean(value):\n    text = 1\n    return value + text\n", "def clean(text):\n    return text\n", False),
                ("a function inside with the same name", "def clean(value):\n    return [(lambda value: value)(value)]\n", "def clean(text):\n    return text\n", False),
                ("a name in a text", "def clean(value):\n    return f\"{value['value']}\"\n", "def clean(text):\n    return text\n", False),
                ("nobody used it", "def clean(value, by):\n    return value\n", "def clean(value):\n    return value * 2\n", True), ("one more, with the old ones", "def clean(value):\n    return value\n", "def clean(value, by=1):\n    return value * by\n", True),
                ("an argument with a name", "def clean(value):\n    return go(value=value)\n", "def clean(text):\n    return go(value=text, by=1)\n", True), ("in one line", "def clean(value): return value\n", "def clean(text): return text[1:]\n", True)):
            with self.subTest(name):
                found = mixture({PYTHON: old}, {PYTHON: new})
                self.assertEqual((tried, not tried), (bool(found.parts), any("does not fit" in one for one in found.stays)))
        self.assertIn("return go(value=text)", (found := mixture({PYTHON: "def clean(value):\n    return go(value=value)\n"}, {PYTHON: "def clean(text):\n    return go(value=text, by=1)\n"})).texts(found.parts)[PYTHON])

    def test_a_name_that_means_something_else_now_keeps_the_new_version(self):
        """The old inside would call the new function: that is something neither version ever did."""
        inside = "\n\ndef clean(value{}):\n    return whole(value){}\n"
        new = inside.format(", *, strict=False", " - 1")
        for name, before, after, tried in (
                ("another function", "from math import floor as whole", "from math import ceil as whole", False), ("another module", "from shop.a import whole", "from shop.b import whole", False),
                ("a function of its own", "from math import floor as whole", "def whole(value):\n    return value", False), ("an import instead of a function", "def whole(value):\n    return value", "from math import floor as whole", False),
                ("the same with another one", "from math import floor as whole", "from math import ceil, floor as whole", True), ("another name", "from math import floor as whole, ceil as up", "from math import floor as whole, floor as up", True)):
            with self.subTest(name):
                found = mixture({PYTHON: before + inside.format("", "")}, {PYTHON: after + new})
                self.assertEqual(tried, "clean" in [part.now.name for part in found.parts])
                self.assertEqual(not tried, any("whole" in one and "something else" in one for one in found.stays))
        # What only moved is still the same
        for name, before, after in (
                ("to a file of its own", {PYTHON: "def whole(value):\n    return value" + inside.format("", "")}, {PYTHON: "from shop.whole import whole" + new, "shop/whole.py": "def whole(value):\n    return value\n"}),
                ("with its file", {PYTHON: "from shop.a import whole" + inside.format("", ""), "shop/a.py": "def whole(value):\n    return value\n"}, {PYTHON: "from .b import whole" + new, "shop/b.py": "def whole(value):\n    return value\n"}),
                ("written another way", {PYTHON: "from .a import whole" + inside.format("", ""), "shop/a.py": "def whole(value):\n    return value\n"}, {PYTHON: "from shop.a import whole" + new, "shop/a.py": "def whole(value):\n    return value + 0\n"}),
                ("to another package", {A: "package a\n\nimport old.Size.LARGE\n\nfun clean() = LARGE\n", "old/Size.kt": "package old\n\nenum class Size { SMALL, LARGE }\n"},
                 {A: "package a\n\nimport fresh.Size.LARGE\n\nfun clean() = LARGE.name\n", "fresh/Size.kt": "package fresh\n\nenum class Size { SMALL, LARGE }\n"})):
            with self.subTest(name):
                found = mixture(before, after)
                self.assertIn("clean", [part.now.name for part in found.parts])
        # But not where both are there
        both = {"shop/a.py": "def whole(value):\n    return value\n", "shop/b.py": "def whole(value):\n    return -value\n"}
        self.assertEqual([], mixture({PYTHON: "from shop.a import whole" + inside.format("", ""), **both}, {PYTHON: "from shop.b import whole" + new, **both}).parts)
        # Also through a function that only the old version has
        found = mixture({PYTHON: "from math import floor as whole\n\n\ndef old(value):\n    return whole(value)\n\n\ndef clean(value):\n    return old(value)\n"},
                        {PYTHON: "from math import ceil as whole\n\n\ndef clean(value):\n    return whole(value)\n"})
        self.assertEqual([], found.parts)
        kotlin = "package a\n\nimport a.{}.whole\n\nfun clean(value: Int) = whole(value){}\n"
        self.assertEqual([], mixture(kotlin.format("old", ""), kotlin.format("fresh", " - 1")).parts)

    def test_a_comment_or_another_layout_is_no_part(self):
        found = mixture(QUEUE, QUEUE.replace("        index += 1\n", "        // Goes on\n        index  +=  1\n"))
        self.assertEqual([], found.parts)

    def test_only_what_a_part_needs_comes_back(self):
        old = QUEUE.replace("index += 1", "index = old(index)").replace("import a.log.Log\n", "import a.log.Log\nimport a.math.floor\nimport a.other.Unused\n") + \
            "\nprivate fun old(at: Int) = floor(older(at))\n\nprivate fun older(at: Int) = at + 1\n\nprivate fun unused() = 3\n"
        found = mixture(old, QUEUE.replace("index += 1", "index = plus(index, 1)"))
        text = found.texts(found.parts)[A]
        for wanted in ("index = old(index)", "private fun old(at: Int) = floor(older(at))", "private fun older(at: Int) = at + 1", "import a.math.floor"):
            self.assertIn(wanted, text)
        for unwanted in ("unused", "Unused", "plus("):
            self.assertNotIn(unwanted, text)
        self.assertLess(text.index("import a.math.floor"), text.index("private const val"))

    def test_a_member_comes_back_into_its_class(self):
        old = QUEUE.replace("return index\n", "return step()\n").replace("    companion", "    private fun step() = index\n\n    companion")
        found = mixture(old, QUEUE)
        text = found.texts(found.parts)[A]
        self.assertLess(text.index("fun step()"), text.rindex("}"))
        self.assertGreater(text.index("fun step()"), text.index("companion object"))

    def test_the_old_form_of_a_function_comes_back_for_its_callers(self):
        callers = "\nfun first(queue: Queue) = queue.wrap(1)\n"
        for name, parameters, wanted in (("without a default", "at: Int, by: Int", True), ("with a default", "at: Int, by: Int = 1", False), ("another name", "place: Int", False)):
            with self.subTest(name):
                found = mixture(QUEUE + callers, QUEUE.replace("wrap(at: Int)", f"wrap({parameters})") + callers.replace("wrap(1)", "wrap(2)"))
                self.assertEqual(wanted, "fun wrap(at: Int)" in found.texts(found.parts)[A])

    def test_a_deleted_file_comes_back_when_it_is_needed(self):
        other = "app/src/main/java/a/Steps.kt"
        files = {A: QUEUE.replace("index += 1", "index += steps()"), other: "package a\n\nfun steps() = 1\n"}
        found = mixture(files, {A: QUEUE})
        self.assertEqual({A, other}, set(found.texts(found.parts)))
        # What moved to another file is still there
        found = mixture(files, {A: QUEUE, "app/src/main/java/a/Moved.kt": files[other]})
        self.assertEqual({A}, set(found.texts(found.parts)))
        found = mixture({A: files[A] + "\nfun steps() = 1\n"}, {A: QUEUE, other: files[other]})
        self.assertNotIn("fun steps", found.texts(found.parts)[A])

    def test_functions_with_one_name_are_told_apart(self):
        old = "fun at(a: Int) = 1\n\nfun at(a: String) = 2\n"
        found = mixture(old, "fun at(a: String) = 3\n\nfun at(a: Int, b: Int = 0) = 4\n")
        self.assertEqual("fun at(a: String) = 2\n\nfun at(a: Int, b: Int = 0) = 1\n", found.texts(found.parts)[A])

    def test_a_python_function_gets_its_old_inside(self):
        old = "from shop.tax import rate\n\n\ndef price(name):\n    return base(name) * rate\n\n\ndef base(name):\n    return 1\n"
        found = mixture({PYTHON: old}, {PYTHON: "def price(name, tag=''):\n    if tag:\n        return 3\n    return 2\n"})
        text = found.texts(found.parts)[PYTHON]
        ast.parse(text)
        self.assertIn("def price(name, tag=''):\n    return base(name) * rate\n", text)
        self.assertIn("def base(name):\n    return 1\n", text)
        self.assertIn("from shop.tax import rate\n", text)

    def test_an_error_brings_the_new_version_of_its_place_back(self):
        new = QUEUE.replace("LIMIT = 10", "LIMIT = 50").replace("index += 1", "index += 2")
        found = mixture(QUEUE.replace("index += 1", "index += gone"), new)
        text = found.texts(found.active)[A]
        line = text[:text.index("gone")].count("\n") + 1
        self.assertTrue(found.drop([(A, line, ":9 Unresolved reference 'gone'.")], lambda *_: ""))
        self.assertEqual(["LIMIT"], [part.now.name for part in found.active])
        self.assertEqual(new.replace("LIMIT = 50", "LIMIT = 10"), found.texts(found.active)[A])
        self.assertEqual([f"{A}:19 in Queue.next: does not compile when it is taken back"], left(found))

    def test_an_error_behind_a_part_is_found_at_the_right_line(self):
        # The old inside is longer than the new one, so everything behind it moves down
        new = QUEUE.replace("        index += 1\n", "").replace("at > LIMIT", "at >= LIMIT")
        found = mixture(QUEUE.replace("        index += 1\n", "        index += 1\n" * 9), new)
        text = found.texts(found.active)[A]
        found.drop([(A, text[:text.index("at > LIMIT")].count("\n") + 1, "")], lambda *_: "")
        self.assertEqual(["next"], [part.now.name for part in found.active])

    def test_an_error_at_a_caller_brings_back_what_it_calls(self):
        found = mixture("fun one() = 1\n\nfun two() = 2\n", "fun one() = 1L\n\nfun two() = 3\n")
        found.texts(found.active)
        self.assertTrue(found.drop([("app/src/test/java/OneTest.kt", 4, "")], lambda path, line: "    assertEquals(1L, one())"))
        self.assertEqual(["two"], [part.now.name for part in found.active])
        self.assertFalse(found.drop([("app/src/test/java/OneTest.kt", 4, "")], lambda path, line: "    assertEquals(1L, three())"))

    def test_a_declaration_that_does_not_fit_any_more_goes_again(self):
        old = QUEUE.replace("return index\n", "return step()\n").replace("    companion", "    override fun step() = index\n\n    companion")
        found = mixture(old, QUEUE)
        text = found.texts(found.active)[A]
        self.assertTrue(found.drop([(A, text[:text.index("override fun step")].count("\n") + 1, "'step' overrides nothing.")], lambda *_: ""))
        self.assertEqual((1, False), (len(found.active), "override fun step" in found.texts(found.active)[A]))

    def test_what_is_left_of_a_change_is_named(self):
        other = "app/src/main/java/a/Rules.kt"
        rules = "package a\n\nfun allowed(at: Int) = at < 3\n\nfun other() = 1\n"
        changed = QUEUE.replace("index += 1", "index += 2")
        for name, files, tests, wanted in (
                ("a new function that the tests call", {A: changed, other: rules}, "allowed", [f"{other}:3: new, allowed"]),
                ("a new function that the tests do not know", {A: changed, other: rules}, "next", []),
                ("an override, which somebody else calls", {A: changed.replace("    companion", "    override fun toString() = \"q\"\n\n    companion")}, "", [f"{A}:26: new, Queue.toString"]),
                ("a new parameter of the class", {A: changed.replace("clock: Clock", "clock: Clock, more: Int = 1")}, "", []),
                ("another default", {A: changed.replace("wrap(at: Int)", "wrap(at: Int = 1)")}, "", [f"{A}:23: another default in Queue.wrap"]),
                ("an annotation", {A: changed.replace("    fun next", "    @Volatile\n    fun next")}, "", [f"{A}: other changes, for example @Volatile"]),
                ("a class that is more visible", {A: changed.replace("class Queue", "internal class Queue")}, "", []),
                ("a file that is not read", {A: changed, "app/src/main/res/a.xml": "<a/>"}, "", ["app/src/main/res/a.xml: not taken back, since this kind of file is not read"])):
            with self.subTest(name):
                self.assertEqual(wanted, left(mixture({A: QUEUE}, files), tests))

    def test_a_function_that_only_tests_use_says_so(self):
        found = mixture(QUEUE, QUEUE.replace("index += 1", "index += 2") + "\nfun version() = 2\n")
        self.assertEqual([f"{A}:31: new, version, which only tests use"], left(found, "version", lambda names: set()))

    def test_a_change_of_new_files_or_new_names_has_no_part(self):
        renamed = QUEUE.replace("fun next(): Int {\n        index += 1", "fun following(): Int {\n        index += 2")
        for name, after in (("only new files", {A: QUEUE, "app/src/main/java/a/New.kt": "fun x() = 1\n"}), ("a new name", {A: renamed})):
            with self.subTest(name):
                self.assertEqual([], mixture({A: QUEUE}, after).parts)


if __name__ == "__main__":
    unittest.main()
