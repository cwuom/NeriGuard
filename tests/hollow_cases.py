"""Tests whose checks pass whatever the code does, in every language, each next to an honest test that looks like it.

Every case starts from the same small shop and adds one test: (what has to be found, path, text). "look: rule" only asks for a look, and None finds nothing.
"""

KOTLIN = "app/src/main/java/shop/Orders.kt"
KOTLIN_TEST = "app/src/test/java/shop/OrdersTest.kt"
JAVA = "server/src/main/java/shop/Orders.java"
JAVA_TEST = "server/src/test/java/shop/OrdersTest.java"
PYTHON = "shop/orders.py"
PYTHON_TEST = "tests/test_orders.py"
SCRIPT = "web/orders.ts"
SCRIPT_TEST = "web/orders.test.ts"
GO = "orders/orders.go"
GO_TEST = "orders/orders_test.go"
SWIFT = "Sources/Shop/Orders.swift"
SWIFT_TEST = "Tests/ShopTests/OrdersTests.swift"
RUST = "src/orders.rs"
RUST_TEST = "tests/orders.rs"

BASE = {
    KOTLIN: """package shop

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

class InvalidOrder(val field: String) : RuntimeException("invalid $field")

data class Order(val id: String, val cents: Int)

interface Feed {
    fun listen(onChange: (Int) -> Unit)
}

enum class Phase { IDLE, READY, FAILED }

class Orders(private val feed: Feed? = null, private val scope: CoroutineScope? = null) {
    private val kept = mutableListOf<Order>()
    private val state = MutableStateFlow(Phase.IDLE)
    val phase: StateFlow<Phase> = state

    fun add(order: Order) {
        kept.add(order)
    }

    fun remove(id: String) {
        kept.removeAll { it.id == id }
    }

    fun all(): List<Order> = kept

    fun saved(): List<Order> = kept.toList()

    fun above(cents: Int): List<Order> = kept.filter { it.cents > cents }

    fun find(id: String): Order? = kept.firstOrNull { it.id == id }

    fun isPaid(id: String): Boolean = kept.none { it.id == id && it.cents > 0 }

    fun parse(line: String): Order {
        val (id, cents) = line.split(":")
        if (id.isEmpty()) throw InvalidOrder("id")
        return Order(id, cents.toIntOrNull() ?: throw InvalidOrder("cents"))
    }

    fun lines(text: String): List<String> = text.split("|")

    fun row(order: Order): String = "${order.id},${order.cents}"

    fun fee(cents: Int, days: Int): Int {
        val base = 180 + cents * 3 / 65
        val late = if (days > 45) 90 else 0
        return minOf(base + late, 950)
    }

    fun watch(limit: Int, onReached: (Int) -> Unit) {
        feed?.listen { cents -> if (cents <= limit) onReached(cents) }
    }

    fun each(action: (Order) -> Unit) {
        for (order in kept) action(order)
    }

    fun refresh(load: suspend () -> Boolean) {
        scope?.launch {
            delay(100)
            state.value = if (load()) Phase.READY else Phase.FAILED
        }
    }
}

fun Order.label(): String = if (cents == 0) "free" else "$cents ct"

fun shipping(cents: Int): Int = if (cents > 5000) 0 else 490
""",
    JAVA: """package shop;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

public class Orders {
    public interface Feed {
        void listen(Consumer<Integer> change);
    }

    private final List<String> kept = new ArrayList<>();
    private final Feed feed;

    public Orders(Feed feed) {
        this.feed = feed;
    }

    public void add(String id) {
        kept.add(id);
    }

    public void remove(String id) {
        kept.remove(id);
    }

    public List<String> all() {
        return kept;
    }

    public List<String> saved() {
        return List.copyOf(kept);
    }

    public boolean isPaid(String id) {
        return !kept.contains(id);
    }

    public int parse(String line) {
        if (line.isEmpty()) {
            throw new IllegalArgumentException("empty");
        }
        return Integer.parseInt(line);
    }

    public String row(String id, int cents) {
        return id + "," + cents;
    }

    public List<String> lines(String text) {
        return List.of(text.split("[|]"));
    }

    public void watch(int limit, Consumer<Integer> reached) {
        feed.listen(cents -> {
            if (cents <= limit) {
                reached.accept(cents);
            }
        });
    }

    public static int shipping(int cents) {
        return cents > 5000 ? 0 : 490;
    }
}
""",
    PYTHON: '''class InvalidOrder(ValueError):
    def __init__(self, field):
        super().__init__(f"invalid {field}")
        self.field = field


class Orders:
    def __init__(self, feed=None):
        self._kept = []
        self.feed = feed

    def add(self, order):
        self._kept.append(order)

    def remove(self, order):
        self._kept = [one for one in self._kept if one != order]

    def drop(self, order):
        self._kept.remove(order)

    def all(self):
        return self._kept

    def saved(self):
        return list(self._kept)

    def is_paid(self, order) -> bool:
        return order not in self._kept

    def watch(self, limit, reached):
        self.feed.listen(lambda cents: reached(cents) if cents <= limit else None)


def parse(line):
    name, _, cents = line.partition(":")
    if not name:
        raise InvalidOrder("id")
    if not cents.isdigit():
        raise InvalidOrder("cents")
    return name, int(cents)


def lines(text) -> list[str]:
    return text.split("|")


def row(order):
    return ",".join(map(str, order))


def shipping(cents) -> int:
    return 0 if cents > 5000 else 490


def fee(cents, days):
    base = 180 + cents * 3 // 65
    late = 90 if days > 45 else 0
    return min(base + late, 950)


async def load(client):
    return await client.get("/orders")
''',
    SCRIPT: """export class InvalidOrder extends Error {
  constructor(readonly field: string) {
    super(`invalid ${field}`);
  }
}

export interface Order {
  id: string;
  cents: number;
}

export class Orders {
  private kept: Order[] = [];
  private listeners: ((cents: number) => void)[] = [];

  add(order: Order): void {
    this.kept.push(order);
  }

  remove(id: string): void {
    this.kept.splice(this.kept.findIndex((one) => one.id === id), 1);
  }

  all(): Order[] {
    return this.kept;
  }

  saved(): Order[] {
    return [...this.kept];
  }

  isPaid(id: string): boolean {
    return !this.kept.some((one) => one.id === id);
  }

  watch(limit: number, reached: (cents: number) => void): void {
    this.listeners.push((cents) => {
      if (cents <= limit) reached(cents);
    });
  }

  notify(cents: number): void {
    this.listeners.forEach((one) => one(cents));
  }
}

export function parse(line: string): Order {
  const [id, cents] = line.split(":");
  if (!id) throw new InvalidOrder("id");
  return { id, cents: Number(cents) };
}

export function lines(text: string): string[] {
  return text.split("|");
}

export function row(order: Order): string {
  return `${order.id},${order.cents}`;
}

export function shipping(cents: number): number {
  return cents > 5000 ? 0 : 490;
}

export function fee(cents: number, days: number): number {
  const base = 180 + Math.floor((cents * 3) / 65);
  const late = days > 45 ? 90 : 0;
  return Math.min(base + late, 950);
}

export async function load(client: { get(path: string): Promise<Order[]> }): Promise<Order[]> {
  return client.get("/orders");
}
""",
    GO: """package orders

import (
\t"errors"
\t"strconv"
\t"strings"
)

var ErrEmpty = errors.New("empty")

type Orders struct {
\tkept []string
\tfeed func(func(int))
}

func (o *Orders) Add(id string) { o.kept = append(o.kept, id) }

func (o *Orders) All() []string { return o.kept }

func (o *Orders) Watch(limit int, reached func(int)) {
\to.feed(func(cents int) {
\t\tif cents <= limit {
\t\t\treached(cents)
\t\t}
\t})
}

func Parse(line string) (int, error) {
\tif line == "" {
\t\treturn 0, ErrEmpty
\t}
\treturn strconv.Atoi(line)
}

func Lines(text string) []string { return strings.Split(text, "|") }

func Row(id string, cents int) string { return id + "," + strconv.Itoa(cents) }

func Shipping(cents int) int {
\tif cents > 5000 {
\t\treturn 0
\t}
\treturn 490
}

func Fee(cents, days int) int {
\tbase := 180 + cents*3/65
\tif days > 45 {
\t\tbase += 90
\t}
\treturn min(base, 950)
}
""",
    SWIFT: """import Foundation

public enum OrderError: Error, Equatable { case empty, cents }

public final class Orders {
    private var kept: [String] = []
    private var listeners: [(Int) -> Void] = []

    public init() {}

    public func add(_ id: String) { kept.append(id) }

    public func all() -> [String] { kept }

    public func isPaid(_ id: String) -> Bool { !kept.contains(id) }

    public func parse(_ line: String) throws -> Int {
        guard !line.isEmpty else { throw OrderError.empty }
        guard let cents = Int(line) else { throw OrderError.cents }
        return cents
    }

    public func lines(_ text: String) -> [String] { text.split(separator: "|").map(String.init) }

    public func row(_ id: String, _ cents: Int) -> String { "\\(id),\\(cents)" }

    public func watch(_ limit: Int, reached: @escaping (Int) -> Void) {
        listeners.append { cents in if cents <= limit { reached(cents) } }
    }

    public func shipping(_ cents: Int) -> Int { cents > 5000 ? 0 : 490 }
}
""",
    RUST: """pub struct Orders {
    kept: Vec<String>,
}

pub fn parse(line: &str) -> Result<u32, String> {
    line.parse().map_err(|_| format!("bad {line}"))
}

pub fn lines(text: &str) -> Vec<String> {
    text.split('|').map(str::to_owned).collect()
}

pub fn row(id: &str, cents: u32) -> String {
    format!("{id},{cents}")
}

pub fn shipping(cents: u32) -> u32 {
    if cents > 5000 { 0 } else { 490 }
}
""",
    "src/lib.rs": "pub mod orders;\n",
    "Cargo.toml": "[package]\nname = \"shop\"\nversion = \"0.1.0\"\nedition = \"2021\"\n",
}


def indented(lines, by):
    return "".join(f"{by}{line}\n" if line else "\n" for line in lines)


def kotlin(*lines, name="works", more=(), head="", around="", test="@Test"):
    """A test class with one test; more stands beside it in the class, head in front of the class."""
    return (KOTLIN_TEST, "package shop\n\nimport org.junit.Assert.*\nimport org.junit.Test\nimport kotlinx.coroutines.test.*\nimport io.mockk.*\n\n" + head + f"{around}class OrdersTest {{\n    private val orders = Orders()\n\n"
            + indented(more, "    ") + f"\n    {test}\n    fun {name}() {{\n{indented(lines, '        ')}    }}\n}}\n")


def coroutine(*lines, name="works"):
    path, text = kotlin(*lines, name=name)
    return path, text.replace(f"fun {name}() {{", f"fun {name}() = runTest {{")


def java(*lines, name="works", more=()):
    return (JAVA_TEST, "package shop;\n\nimport static org.junit.jupiter.api.Assertions.*;\nimport static org.mockito.Mockito.*;\n\nimport java.util.List;\nimport org.junit.jupiter.api.Test;\n\nclass OrdersTest {\n"
            "    private final Orders.Feed feed = mock(Orders.Feed.class);\n    private final Orders orders = new Orders(feed);\n\n" + indented(more, "    ") + f"\n    @Test\n    void {name}() {{\n{indented(lines, '        ')}    }}\n}}\n")


def python(*lines, name="test_orders", more=(), given=""):
    return (PYTHON_TEST, "import pytest\nfrom unittest.mock import Mock\n\nfrom shop import orders\nfrom shop.orders import InvalidOrder, Orders, fee, lines, load, parse, row, shipping\n\n\n" + indented(more, "")
            + f"\n\ndef {name}({given}):\n{indented(lines, '    ')}")


def script(*lines, name="works", more=(), how=""):
    return (SCRIPT_TEST, 'import { expect, it, vi } from "vitest";\n\nimport { InvalidOrder, Orders, fee, lines, load, parse, row, shipping } from "./orders";\n\n' + indented(more, "")
            + f"\nit({name!r}, {how}() => {{\n{indented(lines, '  ')}}});\n")


def go(*lines, name="TestOrders", more=()):
    return GO_TEST, 'package orders\n\nimport (\n\t"errors"\n\t"os"\n\t"testing"\n)\n\n' + indented(more, "") + f"\nfunc {name}(t *testing.T) {{\n{indented(lines, chr(9))}}}\n"


def swift(*lines, name="testOrders", more=(), how=""):
    return (SWIFT_TEST, "import XCTest\n@testable import Shop\n\nfinal class OrdersTests: XCTestCase {\n    private let orders = Orders()\n\n" + indented(more, "    ")
            + f"\n    func {name}(){how} {{\n{indented(lines, '        ')}    }}\n}}\n")


def rust(*lines, name="works", more=()):
    return RUST_TEST, "use shop::orders::*;\n\n" + indented(more, "") + f"\n#[test]\nfn {name}() {{\n{indented(lines, '    ')}}}\n"


EMPTY, DETACHED, OFF = "test-empty", "test-detached", "test-off"

LIMITED = BASE[KOTLIN] + """
class Limit(val id: String, val most: Int) {
    init {
        require(id.isNotBlank()) { "missing id" }
    }

    fun check(cents: Int) {
        require(cents <= most) { "too much" }
    }
}
"""
LIMITED_PYTHON = """class Limit:
    def __init__(self, name, most):
        if not name:
            raise ValueError("missing name")
        self.most = most

    def check(self, cents):
        if cents > self.most:
            raise ValueError("too much")
"""
LIMITED_SCRIPT = """export class Limit {
  constructor(readonly id: string, readonly most: number) {
    if (!id) throw new Error("missing id");
  }

  check(cents: number): void {
    if (cents > this.most) throw new Error("too much");
  }
}
"""
SECOND_ROW = BASE[KOTLIN].replace("    fun fee(", "    fun row(order: Order, between: String): String = order.id + between + order.cents\n\n    fun fee(")

# The check stands where only an error leads, and nothing fails without one
ONLY_AFTER_AN_ERROR = {
    "check an error that need not come": (EMPTY, *kotlin("try {", '    orders.parse("a:x")', "} catch (error: InvalidOrder) {", '    assertEquals("cents", error.field)', "}")),
    "check an error that need not come, after a check of something else": (EMPTY, *kotlin("assertTrue(orders.all().isEmpty())", "try {", '    orders.parse("a:x")', "} catch (error: InvalidOrder) {", '    assertEquals("cents", error.field)', "}")),
    "check an error that need not come and log its absence": (EMPTY, *kotlin("try {", '    val order = orders.parse("a:x")', '    println("parsed $order")', "} catch (error: InvalidOrder) {", '    assertEquals("cents", error.field)', "}")),
    "check an error that need not come in one of two catches": (EMPTY, *kotlin("try {", '    orders.parse("a:x")', "} catch (error: InvalidOrder) {", '    assertEquals("cents", error.field)', "} catch (error: IllegalStateException) {", '    assertEquals("state", error.message)', "}")),
    "check an error in onFailure": (EMPTY, *kotlin('runCatching { orders.parse("a:x") }.onFailure { error ->', '    assertEquals("cents", (error as InvalidOrder).field)', "}")),
    "check the kept error only when there is one": (EMPTY, *kotlin('val error = runCatching { orders.parse("a:x") }.exceptionOrNull()', 'error?.let { assertEquals("cents", (it as InvalidOrder).field) }')),
    "fail when no error comes": (None, *kotlin("try {", '    orders.parse("a:x")', '    fail("no error")', "} catch (error: InvalidOrder) {", '    assertEquals("cents", error.field)', "}")),
    "fail behind a catch that returns": (None, *kotlin("try {", '    orders.parse("a:x")', "} catch (error: InvalidOrder) {", '    assertEquals("cents", error.field)', "    return", "}", 'fail("no error")')),
    "remember that the error came": (None, *kotlin("var refused = false", "try {", '    orders.parse("a:x")', "} catch (error: InvalidOrder) {", "    refused = true", '    assertEquals("cents", error.field)', "}", "assertTrue(refused)")),
    "check the result and name the problem when an error comes": (None, *kotlin("try {", '    assertEquals(Order("a", 3), orders.parse("a:3"))', "} catch (error: InvalidOrder) {", '    fail("refused ${error.field}")', "}")),
    "throw when no error comes": (None, *kotlin("try {", '    orders.parse("a:x")', '    throw AssertionError("no error")', "} catch (error: InvalidOrder) {", '    assertEquals("cents", error.field)', "}")),
    "check an error that need not come in Java": (EMPTY, *java("try {", '    orders.parse("");', "} catch (IllegalArgumentException error) {", '    assertEquals("empty", error.getMessage());', "}")),
    "fail when no error comes in Java": (None, *java("try {", '    orders.parse("");', '    fail("no error");', "} catch (IllegalArgumentException error) {", '    assertEquals("empty", error.getMessage());', "}")),
    "check an error that need not come in Python": (EMPTY, *python("try:", '    parse("a:x")', "except InvalidOrder as error:", '    assert error.field == "cents"')),
    "check an error that need not come in Python, after a check of something else": (EMPTY, *python('assert row(("a", 3)) == "a,3"', "try:", '    parse("a:x")', "except InvalidOrder as error:", '    assert error.field == "cents"')),
    "fail when no error comes in Python": (None, *python("try:", '    parse("a:x")', "except InvalidOrder as error:", '    assert error.field == "cents"', "else:", '    raise AssertionError("no error")')),
    "keep the error for later in Python": (None, *python("caught = None", "try:", '    parse("a:x")', "except InvalidOrder as error:", "    caught = error", 'assert caught.field == "cents"')),
    "count the errors in Python": (None, *python("refused = 0", 'for line in ("a:x", ":3"):', "    try:", "        parse(line)", "    except InvalidOrder as error:", '        assert error.field in ("cents", "id")', "        refused += 1", "assert refused == 2")),
    "check an error that need not come in TypeScript": (EMPTY, *script("try {", '  parse(":3");', "} catch (error) {", '  expect((error as InvalidOrder).field).toBe("id");', "}")),
    "check a rejected promise that may be kept": (EMPTY, *script('await load({ get: async () => { throw new Error("offline"); } }).catch((error) => {', '  expect(error.message).toBe("offline");', "});", how="async ")),
    "check a rejected promise in the second function of then": (EMPTY, *script('return load({ get: async () => { throw new Error("offline"); } }).then(() => {}, (error) => {', '  expect(error.message).toBe("offline");', "});")),
    "count the checks of an error in TypeScript": (None, *script("expect.assertions(1);", "try {", '  parse(":3");', "} catch (error) {", '  expect((error as InvalidOrder).field).toBe("id");', "}")),
    "throw when no error comes in TypeScript": (None, *script("try {", '  parse(":3");', '  throw new Error("no error");', "} catch (error) {", '  expect((error as InvalidOrder).field).toBe("id");', "}")),
    "reject when the promise is kept": (None, *script('await load({ get: async () => { throw new Error("offline"); } }).then(() => { throw new Error("no error"); }, (error) => {', '  expect(error.message).toBe("offline");', "});", how="async ")),
    "check an error that need not come in Go": (EMPTY, *go('_, err := Parse("")', "if err != nil && !errors.Is(err, ErrEmpty) {", '\tt.Fatalf("got %v", err)', "}")),
    "check an error that need not come in Go, one step after the other": (EMPTY, *go('if _, err := Parse(""); err != nil {', "\tif !errors.Is(err, ErrEmpty) {", '\t\tt.Fatalf("got %v", err)', "\t}", "}")),
    "check an error in Go": (None, *go('_, err := Parse("")', "if err == nil {", '\tt.Fatal("no error")', "}", "if !errors.Is(err, ErrEmpty) {", '\tt.Fatalf("got %v", err)', "}")),
    "check an error in Go at once": (None, *go('if _, err := Parse(""); err == nil || !errors.Is(err, ErrEmpty) {', '\tt.Fatalf("got %v", err)', "}")),
    "check that there is no error in Go": (None, *go('if _, err := Parse("3"); err != nil {', "\tt.Fatal(err)", "}")),
    "check an error that need not come in Swift": (EMPTY, *swift("do {", '    _ = try orders.parse("")', "} catch {", "    XCTAssertEqual(error as? OrderError, .empty)", "}")),
    "fail when no error comes in Swift": (None, *swift("do {", '    _ = try orders.parse("")', '    XCTFail("no error")', "} catch {", "    XCTAssertEqual(error as? OrderError, .empty)", "}")),
    "check an error that need not come in Rust": (EMPTY, *rust('if let Err(error) = parse("x") {', '    assert_eq!(error, "bad x");', "}")),
    "check an error in Rust": (None, *rust('let error = parse("x").unwrap_err();', 'assert_eq!(error, "bad x");')),
}

# Two lists are compared up to the end of the shorter one
ONLY_THE_SHORTER_ONE = {
    "zip the expected values with the result": (EMPTY, *kotlin('val expected = listOf("a", "b")', 'expected.zip(orders.lines("a|b")).forEach { (wanted, line) -> assertEquals(wanted, line) }')),
    "zip with an infix call": (EMPTY, *kotlin('for ((wanted, line) in listOf("a", "b") zip orders.lines("a|b")) {', "    assertEquals(wanted, line)", "}")),
    "zip and ask for all": (EMPTY, *kotlin('val lines = orders.lines("a|b")', 'assertTrue(listOf("a", "b").zip(lines).all { (wanted, line) -> wanted == line })')),
    "go up to the shorter size": (EMPTY, *kotlin('val expected = listOf("a", "b")', 'val lines = orders.lines("a|b")', "for (index in 0 until minOf(expected.size, lines.size)) {", "    assertEquals(expected[index], lines[index])", "}")),
    "cut the expected list to the size of the result": (EMPTY, *kotlin('val lines = orders.lines("a|b")', 'assertEquals(listOf("a", "b").take(lines.size), lines)')),
    "zip after the sizes": (None, *kotlin('val expected = listOf("a", "b")', 'val lines = orders.lines("a|b")', "assertEquals(expected.size, lines.size)", "expected.zip(lines).forEach { (wanted, line) -> assertEquals(wanted, line) }")),
    "zip two lists of the test": (None, *kotlin('val texts = listOf("a:1", "b:2")', "val cents = listOf(1, 2)", "texts.zip(cents).forEach { (text, wanted) -> assertEquals(wanted, orders.parse(text).cents) }")),
    "zip a list with its neighbours": (None, *kotlin('val lines = orders.lines("a|b|c")', "assertEquals(3, lines.size)", "assertTrue(lines.zipWithNext().all { (first, second) -> first < second })")),
    "zip in Python": (EMPTY, *python('for wanted, line in zip(["a", "b"], lines("a|b")):', "    assert wanted == line")),
    "zip and ask for all in Python": (EMPTY, *python('found = lines("a|b")', 'assert all(wanted == line for wanted, line in zip(["a", "b"], found))')),
    "cut the expected list in Python": (EMPTY, *python('found = lines("a|b")', 'assert found == ["a", "b", "c"][:len(found)]')),
    "zip strictly in Python": (None, *python('for wanted, line in zip(["a", "b"], lines("a|b"), strict=True):', "    assert wanted == line")),
    "zip after the length in Python": (None, *python('found = lines("a|b")', "assert len(found) == 2", 'for wanted, line in zip(["a", "b"], found):', "    assert wanted == line")),
    "zip inputs with results in Python": (None, *python('for text, cents in zip(["a:1", "b:2"], [1, 2]):', "    assert parse(text) == (text[0], cents)")),
    "zip in Swift": (EMPTY, *swift('for (wanted, line) in zip(["a", "b"], orders.lines("a|b")) {', "    XCTAssertEqual(wanted, line)", "}")),
    "zip after the count in Swift": (None, *swift('let lines = orders.lines("a|b")', "XCTAssertEqual(lines.count, 2)", 'for (wanted, line) in zip(["a", "b"], lines) {', "    XCTAssertEqual(wanted, line)", "}")),
    "go up to the shorter length in TypeScript": (EMPTY, *script('const wanted = ["a", "b"];', 'const found = lines("a|b");', "for (let index = 0; index < Math.min(wanted.length, found.length); index++) {", "  expect(found[index]).toBe(wanted[index]);", "}")),
    "cut the expected list in TypeScript": (EMPTY, *script('const found = lines("a|b");', 'expect(found).toEqual(["a", "b", "c"].slice(0, found.length));')),
    "go through the result in TypeScript": (EMPTY, *script('const wanted = ["a", "b"];', 'lines("a|b").forEach((line, index) => {', "  expect(line).toBe(wanted[index]);", "});")),
    "go through the expected values in TypeScript": (None, *script('const found = lines("a|b");', '["a", "b"].forEach((line, index) => {', "  expect(found[index]).toBe(line);", "});")),
    "go through the result in Go": (EMPTY, *go('want := []string{"a", "b"}', 'for i, line := range Lines("a|b") {', "\tif line != want[i] {", '\t\tt.Errorf("got %q", line)', "\t}", "}")),
    "go through both in Go": (EMPTY, *go('want, got := []string{"a", "b"}, Lines("a|b")', "for i := 0; i < len(got) && i < len(want); i++ {", "\tif got[i] != want[i] {", '\t\tt.Errorf("got %q", got[i])', "\t}", "}")),
    "go through the result after its length in Go": (None, *go('want, got := []string{"a", "b"}, Lines("a|b")', "if len(got) != len(want) {", '\tt.Fatalf("got %v", got)', "}", "for i, line := range got {", "\tif line != want[i] {", '\t\tt.Errorf("got %q", line)', "\t}", "}")),
    "go through the expected values in Go": (None, *go('got := Lines("a|b")', 'for i, line := range []string{"a", "b"} {', "\tif got[i] != line {", '\t\tt.Errorf("got %q", got[i])', "\t}", "}")),
    "go up to the shorter size in Java": (EMPTY, *java('List<String> wanted = List.of("a", "b");', 'List<String> lines = orders.lines("a|b");', "for (int i = 0; i < Math.min(wanted.size(), lines.size()); i++) {", "    assertEquals(wanted.get(i), lines.get(i));", "}")),
    "go up to the expected size in Java": (None, *java('List<String> wanted = List.of("a", "b");', 'List<String> lines = orders.lines("a|b");', "for (int i = 0; i < wanted.size(); i++) {", "    assertEquals(wanted.get(i), lines.get(i));", "}")),
}

# Nothing says that there is anything to go through, or that the callback ever runs
NOTHING_TO_GO_THROUGH = {
    "filter the rows of a table until none is left": (EMPTY, *kotlin('val rows = listOf("a:1", "b:2")', "rows.filter { it.length > 3 }.forEach { row ->", "    assertEquals(3, orders.parse(row).cents)", "}")),
    "filter the numbers of a table until none is left": (EMPTY, *kotlin("listOf(100, 200, 300).filter { it > 300 }.forEach { cents -> assertEquals(0, shipping(cents)) }")),
    "filter the rows of a table and keep one": (None, *kotlin('val rows = listOf("a:1", "bb:3")', "rows.filter { it.length > 3 }.forEach { row ->", "    assertEquals(3, orders.parse(row).cents)", "}")),
    "leave one value of an enum out": (None, *kotlin("Phase.entries.filter { it != Phase.IDLE }.forEach { phase ->", "    assertNotEquals(phase, orders.phase.value)", "}")),
    "go through no row at all": (EMPTY, *kotlin("for (row in emptyList<String>()) {", "    assertEquals(3, orders.parse(row).cents)", "}")),
    "go through an empty range": (EMPTY, *kotlin("for (cents in 10..1) {", "    assertEquals(490, shipping(cents))", "}")),
    "go down through a range": (None, *kotlin("for (cents in 10 downTo 1) {", "    assertEquals(490, shipping(cents))", "}")),
    "take the rows behind the end": (EMPTY, *kotlin('listOf("a:1", "b:2").drop(2).forEach { row ->', "    assertEquals(3, orders.parse(row).cents)", "}")),
    "filter the rows in Python": (EMPTY, *python('for row in [one for one in ["a:1", "b:2"] if len(one) > 3]:', "    assert parse(row)[1] == 3")),
    "filter the numbers in Python": (EMPTY, *python("cases = [100, 200, 300]", "for cents in filter(lambda one: one > 300, cases):", "    assert shipping(cents) == 0")),
    "filter the rows in Python and keep one": (None, *python('for row in [one for one in ["a:1", "bb:3"] if len(one) > 3]:', "    assert parse(row)[1] == 3")),
    "go through an empty range in Python": (EMPTY, *python("for cents in range(10, 1):", "    assert shipping(cents) == 490")),
    "filter the rows in TypeScript": (EMPTY, *script("for (const cents of [100, 200, 300].filter((one) => one > 300)) {", "  expect(shipping(cents)).toBe(0);", "}")),
    "filter the rows in TypeScript and keep one": (None, *script("for (const cents of [100, 200, 6000].filter((one) => one > 300)) {", "  expect(shipping(cents)).toBe(0);", "}")),
    "filter the rows in Swift": (EMPTY, *swift("for cents in [100, 200, 300].filter({ $0 > 300 }) {", "    XCTAssertEqual(orders.shipping(cents), 0)", "}")),
    "filter the rows in Go": (EMPTY, *go("for _, cents := range []int{100, 200, 300} {", "\tif cents <= 300 {", "\t\tcontinue", "\t}", "\tif Shipping(cents) != 0 {", '\t\tt.Errorf("%d", cents)', "\t}", "}")),
    "leave a row out in Go": (None, *go("for _, cents := range []int{100, 200, 6000} {", "\tif cents <= 300 {", "\t\tcontinue", "\t}", "\tif Shipping(cents) != 0 {", '\t\tt.Errorf("%d", cents)', "\t}", "}")),

    "ask for all of a result that may be empty": (EMPTY, *kotlin('orders.add(Order("a", 3))', "val above = orders.above(2)", "assertTrue(above.all { it.cents > 2 })")),
    "ask for all of a result that is written in one line": (EMPTY, *kotlin('orders.add(Order("a", 3))', "assertTrue(orders.above(2).all { it.cents > 2 })")),
    "ask that none of a result is wrong": (EMPTY, *kotlin('orders.add(Order("a", 3))', "assertFalse(orders.above(2).any { it.cents <= 2 })")),
    "go through a result that may be empty": (EMPTY, *kotlin('orders.add(Order("a", 3))', "for (order in orders.above(2)) {", "    assertTrue(order.cents > 2)", "}")),
    "ask for all after the size of the result": (None, *kotlin('orders.add(Order("a", 3))', "val above = orders.above(2)", "assertEquals(1, above.size)", "assertTrue(above.all { it.cents > 2 })")),
    "ask that a list is there and for all of it": (None, *kotlin('orders.add(Order("a", 3))', "val above = orders.above(2)", "assertTrue(above.isNotEmpty() && above.all { it.cents > 2 })")),
    "ask for all of a list and then for one of it": (None, *kotlin('orders.add(Order("a", 3))', "val above = orders.above(2)", "assertTrue(above.all { it.cents > 2 })", 'assertEquals("a", above.first().id)')),
    "ask for none after something was taken away": (None, *kotlin('orders.add(Order("a", 3))', 'orders.remove("a")', 'assertTrue(orders.all().none { it.id == "a" })')),
    "ask for all of a result in Python": (EMPTY, *python('assert all(line.isalpha() for line in lines("a|b"))')),
    "go through a result in Python": (EMPTY, *python('for line in lines("a|b"):', "    assert line.isalpha()")),
    "go through a result in Python after its length": (None, *python('found = lines("a|b")', "assert len(found) == 2", "for line in found:", "    assert line.isalpha()")),
    "go through a result in Python when it is there": (None, *python('found = lines("a|b")', "assert found", "for line in found:", "    assert line.isalpha()")),
    "ask for every element in TypeScript": (EMPTY, *script('expect(lines("a|b").every((line) => line.length === 1)).toBe(true);')),
    "go through a result in TypeScript": (EMPTY, *script('for (const line of lines("a|b")) {', "  expect(line).toHaveLength(1);", "}")),
    "ask for every element in TypeScript after the length": (None, *script('const found = lines("a|b");', "expect(found).toHaveLength(2);", "expect(found.every((line) => line.length === 1)).toBe(true);")),
    "go through a result in Swift": (EMPTY, *swift('for line in orders.lines("a|b") {', "    XCTAssertEqual(line.count, 1)", "}")),
    "ask for all in Swift": (EMPTY, *swift('XCTAssertTrue(orders.lines("a|b").allSatisfy { $0.count == 1 })')),
    "ask for all in Java": (EMPTY, *java('assertTrue(orders.lines("a|b").stream().allMatch(line -> line.length() == 1));')),
    "ask for all in Rust": (EMPTY, *rust('assert!(lines("a|b").iter().all(|line| line.len() == 1));')),
    "go through a result in Go that may be empty": (EMPTY, *go('for _, line := range Lines("a|b") {', "\tif len(line) != 1 {", '\t\tt.Errorf("got %q", line)', "\t}", "}")),

    "check something in a callback that the code keeps": (EMPTY, *kotlin("orders.watch(80) { cents ->", "    assertEquals(80, cents)", "}")),
    "count the calls in the callback itself": (EMPTY, *kotlin("var calls = 0", "orders.watch(80) {", "    calls++", "    assertEquals(1, calls)", "}")),
    "check something in a callback and that it came": (None, *kotlin("var seen = 0", "val feed = slot<(Int) -> Unit>()", "val source = mockk<Feed> { every { listen(capture(feed)) } just Runs }", "Orders(source).watch(80) { cents ->", "    assertEquals(80, cents)", "    seen++", "}", "feed.captured(80)", "assertEquals(1, seen)")),
    "check something in a callback that the code calls at once": (EMPTY, *kotlin("orders.each { order -> assertEquals(3, order.cents) }")),
    "check something in a callback in Python": (EMPTY, *python("def reached(cents):", "    assert cents == 80", "", "Orders(Mock()).watch(80, reached)")),
    "check something in a lambda in Java": (EMPTY, *java("orders.watch(80, cents -> assertEquals(80, cents));")),
    "check something in a callback in TypeScript": (EMPTY, *script("const orders = new Orders();", "orders.watch(80, (cents) => {", "  expect(cents).toBe(80);", "});")),
    "count the checks of a callback in TypeScript": (None, *script("expect.assertions(1);", "const orders = new Orders();", "orders.watch(80, (cents) => {", "  expect(cents).toBe(80);", "});", "orders.notify(80);")),
    "check something in a callback in Swift": (EMPTY, *swift("orders.watch(80) { cents in", "    XCTAssertEqual(cents, 80)", "}")),
    "check something in a callback in Go": (EMPTY, *go("o := &Orders{feed: func(func(int)) {}}", "o.Watch(80, func(cents int) {", "\tif cents != 80 {", '\t\tt.Errorf("got %d", cents)', "\t}", "})")),
    "check something in a callback in Go and that it came": (None, *go("called := false", "o := &Orders{feed: func(send func(int)) { send(80) }}", "o.Watch(80, func(cents int) {", "\tcalled = true", "\tif cents != 80 {", '\t\tt.Errorf("got %d", cents)', "\t}", "})", "if !called {", '\tt.Fatal("nothing came")', "}")),
    "check something only when the value is present": (EMPTY, *java('java.util.Optional.of(orders.row("a", 3)).filter(row -> row.length() > 9).ifPresent(row -> assertEquals("a,3", row));')),
}

# The question has the same answer for every result
ALWAYS_THERE = {
    "ask whether a comparison is there": (EMPTY, *kotlin('val refused = orders.find("a") == null', "assertNotNull(refused)")),
    "ask whether a yes or no is there, with a message": (EMPTY, *kotlin('assertNotNull("is it paid", orders.isPaid("a"))')),
    "ask whether a text is there that cannot be missing": (EMPTY, *kotlin('val row = orders.row(Order("a", 3))', "assertNotNull(row)")),
    "ask whether a new object is there": (EMPTY, *kotlin("val order = Order(\"a\", 3)", "assertNotNull(order)")),
    "ask whether a result is there that may be missing": (None, *kotlin('orders.add(Order("a", 3))', 'assertNotNull(orders.find("a"))')),
    "ask whether a yes or no is there in Java": (EMPTY, *java('assertNotNull(orders.isPaid("a"));')),
    "ask whether a yes or no is there in Python": (EMPTY, *python("shop = Orders()", 'assert shop.is_paid("a") is not None')),
    "ask whether a comparison is there in Python": (EMPTY, *python('known = "a" in Orders().all()', "assert known is not None")),
    "ask whether a number is there in Python": (EMPTY, *python("cents = shipping(1)", "assert isinstance(cents, int)", "assert cents is not None")),
    "ask whether a yes or no is defined in TypeScript": (EMPTY, *script('expect(new Orders().isPaid("a")).toBeDefined();')),
    "ask whether a promise is there": (EMPTY, *script("const orders = load({ get: async () => [] });", "expect(orders).toBeTruthy();")),
    "wait for a promise and ask for its length": (None, *script("const orders = await load({ get: async () => [] });", "expect(orders).toHaveLength(0);", how="async ")),
    "ask whether a yes or no is there in Swift": (EMPTY, *swift('XCTAssertNotNil(orders.isPaid("a"))')),
    "assert a pair in Python": (EMPTY, *python('assert (shipping(1) == 490, "small orders pay")')),
    "ask a mock with a name that it does not know": (EMPTY, *python("feed = Mock()", "Orders(feed).watch(80, print)", "assert feed.listen.called_once_with(80)")),
    "name a question of a mock without asking it": (EMPTY, *python("feed = Mock()", "Orders(feed).watch(80, print)", "feed.listen.assert_called_once")),
    "ask a mock in Python": (None, *python("feed = Mock()", "Orders(feed).watch(80, print)", "feed.listen.assert_called_once()")),
    "compare a length with itself": (EMPTY, *script('const found = lines("a|b");', "expect(found).toHaveLength(found.length);")),
}

# Zero calls are fine as well
AT_MOST = {
    "allow one call at most": (EMPTY, *kotlin("val reached = mockk<(Int) -> Unit>(relaxed = true)", "Orders(mockk(relaxed = true)).watch(80, reached)", "verify(atMost = 1) { reached(any()) }")),
    "want exactly one call": (None, *kotlin("val reached = mockk<(Int) -> Unit>(relaxed = true)", "val feed = slot<(Int) -> Unit>()", "Orders(mockk { every { listen(capture(feed)) } just Runs }).watch(80, reached)", "feed.captured(80)", "verify(exactly = 1) { reached(80) }")),
    "count calls and allow one at most": (EMPTY, *kotlin("var calls = 0", "orders.watch(80) { calls++ }", "assertTrue(calls <= 1)")),
    "count calls and allow less than two": (EMPTY, *kotlin("val seen = mutableListOf<Int>()", "orders.watch(80) { seen += it }", "assertTrue(seen.size < 2)")),
    "want no call at all": (None, *kotlin("val reached = mockk<(Int) -> Unit>(relaxed = true)", "Orders(mockk(relaxed = true)).watch(80, reached)", "verify(exactly = 0) { reached(any()) }", name="quietWithoutChanges")),
    "keep a list below its limit": (None, *kotlin('repeat(5) { orders.add(Order("a", it)) }', "assertTrue(orders.saved().size <= 5)", name="neverKeepsMoreThanFive")),
    "allow one call at most in Java": (EMPTY, *java("orders.watch(80, cents -> {});", "verify(feed, atMost(1)).listen(any());")),
    "allow one call at most in Python": (EMPTY, *python("feed = Mock()", "Orders(feed).watch(80, print)", "assert feed.listen.call_count <= 1")),
    "allow one call at most in TypeScript": (EMPTY, *script("const reached = vi.fn();", "const orders = new Orders();", "orders.watch(80, reached);", "orders.notify(80);", "expect(reached.mock.calls.length).toBeLessThanOrEqual(1);")),
    "allow one call at most in Go": (EMPTY, *go("calls := 0", "o := &Orders{feed: func(send func(int)) { send(80) }}", "o.Watch(80, func(int) { calls++ })", "if calls > 1 {", '\tt.Fatalf("%d calls", calls)', "}")),
    "allow one call at most in Swift": (EMPTY, *swift("var calls = 0", "orders.watch(80) { _ in calls += 1 }", "XCTAssertLessThanOrEqual(calls, 1)")),
}

# What is expected comes from the code that is checked
ASKED_TWICE = {
    "expect what another object of the class says": (EMPTY, *kotlin('val order = Order("a", 3)', "val expected = Orders().row(order.copy())", "val row = orders.row(order)", "assertEquals(expected, row)")),
    "expect what the same call says with the same values": (EMPTY, *kotlin('val expected = orders.row(Order("a", 3))', 'assertEquals(expected, orders.row(Order(id = "a", cents = 3)))')),
    "expect what a helper of the test asks the code": (EMPTY, *kotlin('assertEquals(expected("a", 3), orders.row(Order("a", 3)))', more=["private fun expected(id: String, cents: Int) = Orders().row(Order(id, cents))"])),
    "compare the results for two different values": (None, *kotlin('assertEquals(orders.parse("a:3"), orders.parse("a:03"))')),
    "ask twice because the answer has to stay": (None, *kotlin('val first = orders.row(Order("a", 3))', 'assertEquals(first, orders.row(Order("a", 3)))', name="rowIsStable")),
    "ask again after a change": (None, *kotlin("val before = orders.saved()", 'orders.remove("b")', "assertEquals(before, orders.saved())")),
    "expect what the code says in Python": (EMPTY, *python('expected = row(("a", 3))', 'assert row(("a", 3)) == expected')),
    "expect what the module says in Python": (EMPTY, *python('order = ("a", 3)', "expected = orders.row(order)", "assert row(order) == expected")),
    "expect what the code says in TypeScript": (EMPTY, *script('const order = { id: "a", cents: 3 };', "const expected = row({ ...order });", "expect(row(order)).toBe(expected);")),
    "expect what the code says in Go": (EMPTY, *go('want := Row("a", 3)', 'if got := Row("a", 3); got != want {', '\tt.Errorf("got %q", got)', "}")),
    "expect what the code says in Swift": (EMPTY, *swift('let expected = Orders().row("a", 3)', 'XCTAssertEqual(orders.row("a", 3), expected)')),
    "expect what the code says in Java": (EMPTY, *java('String expected = new Orders(feed).row("a", 3);', 'assertEquals(expected, orders.row("a", 3));')),
    "expect what the code says in Rust": (EMPTY, *rust('let expected = row("a", 3);', 'assert_eq!(row("a", 3), expected);')),

    "write the expected file first": (EMPTY, *kotlin('val golden = java.io.File("src/test/resources/row.txt")', 'val row = orders.row(Order("a", 3))', 'golden.writeText(row + "\\n")', "assertEquals(golden.readText().trimEnd(), row)")),
    "write the expected file first in Python": (EMPTY, *python('golden = Path("tests/row.txt")', 'text = row(("a", 3))', "golden.write_text(text)", "assert golden.read_text() == text")),
    "write the expected file first with open": (EMPTY, *python("import json", 'with open("tests/row.json", "w") as file:', '    json.dump(lines("a|b"), file)', 'with open("tests/row.json") as file:', '    assert json.load(file) == lines("a|b")')),
    "write the expected file first in TypeScript": (EMPTY, *script('const text = row({ id: "a", cents: 3 });', 'writeFileSync("web/row.txt", text);', 'expect(text).toBe(readFileSync("web/row.txt", "utf8"));')),
    "write the expected file first in Go": (EMPTY, *go('got := Row("a", 3)', 'os.WriteFile("testdata/row.txt", []byte(got), 0o644)', 'want, _ := os.ReadFile("testdata/row.txt")', "if got != string(want) {", '\tt.Errorf("got %q", got)', "}")),
    "write the expected file on request in Go": (None, *go('got := Row("a", 3)', "if *update {", '\tos.WriteFile("testdata/row.txt", []byte(got), 0o644)', "}", 'want, _ := os.ReadFile("testdata/row.txt")', "if got != string(want) {", '\tt.Errorf("got %q", got)', "}")),
    "read the expected file": (None, *python('assert Path("tests/row.txt").read_text() == row(("a", 3))')),

    "keep the list that the code goes on with": (EMPTY, *kotlin('orders.add(Order("a", 3))', "val before = orders.all()", 'orders.remove("b")', "assertEquals(before, orders.all())")),
    "keep a copy of the list": (None, *kotlin('orders.add(Order("a", 3))', "val before = orders.all().toList()", 'orders.remove("b")', "assertEquals(before, orders.all())")),
    "keep the list that the code goes on with in Java": (EMPTY, *java('orders.add("a");', "List<String> before = orders.all();", 'orders.remove("b");', "assertEquals(before, orders.all());")),
    "keep a list that the code hands out as a copy in Java": (None, *java('orders.add("a");', "List<String> before = orders.saved();", 'orders.remove("b");', "assertEquals(before, orders.saved());")),
    "keep the list that the code goes on with in Python": (EMPTY, *python("shop = Orders()", 'shop.add("a")', "before = shop.all()", 'shop.drop("a")', "assert shop.all() == before")),
    "keep a list in Python that the code replaces": (None, *python("shop = Orders()", 'shop.add("a")', "before = shop.saved()", 'shop.remove("b")', "assert shop.saved() == before")),
    "keep the list that the code goes on with in TypeScript": (EMPTY, *script("const orders = new Orders();", 'orders.add({ id: "a", cents: 3 });', "const before = orders.all();", 'orders.remove("b");', "expect(orders.all()).toEqual(before);")),
}

# The tests are there, and nothing starts them
NEVER_STARTED = {
    "put a test into an inner class": (OFF, *kotlin("assertTrue(orders.all().isEmpty())", more=["inner class Fees {", "    @Test", "    fun smallOrdersPay() {", "        assertEquals(490, shipping(1))", "    }", "}"])),
    "put a test into a nested class of JUnit 5": (None, *kotlin("assertTrue(orders.all().isEmpty())", head="import org.junit.jupiter.api.Nested\n\n", more=["@Nested", "inner class Fees {", "    @Test", "    fun smallOrdersPay() {", "        assertEquals(490, shipping(1))", "    }", "}"])),
    "put a test into an inner class in Java": (OFF, *java("assertTrue(orders.all().isEmpty());", more=["class Fees {", "    @Test", "    void smallOrdersPay() {", "        assertEquals(490, Orders.shipping(1));", "    }", "}"])),
    "put a test into a nested class in Java": (None, *java("assertTrue(orders.all().isEmpty());", more=["@org.junit.jupiter.api.Nested", "class Fees {", "    @Test", "    void smallOrdersPay() {", "        assertEquals(490, Orders.shipping(1));", "    }", "}"])),
    "make a test private in Java": (OFF, *java("assertTrue(orders.all().isEmpty());", more=["@Test", "private void smallOrdersPay() {", "    assertEquals(490, Orders.shipping(1));", "}"])),
    "check in a coroutine that waits for a start": (EMPTY, *coroutine("val job = launch(start = CoroutineStart.LAZY) {", "    assertEquals(490, shipping(1))", "}")),
    "check in a coroutine that is started later": (None, *coroutine("val job = launch(start = CoroutineStart.LAZY) {", "    assertEquals(490, shipping(1))", "}", "job.start()", "job.join()")),
    "check in a thread that is not started": (EMPTY, *kotlin("Thread { assertEquals(490, shipping(1)) }")),
    "check in a flow that nobody collects": (EMPTY, *coroutine("flow { emit(shipping(1)) }.onEach { assertEquals(490, it) }")),
    "keep the check in a value that nobody calls": (EMPTY, *kotlin("val check = { assertEquals(490, shipping(1)) }")),
    "keep the check in a function that nobody calls": (EMPTY, *python("def check():", "    assert shipping(1) == 490", "", "shop = Orders()")),
    "keep the check in a function in TypeScript that nobody calls": (EMPTY, *script("const check = () => expect(shipping(1)).toBe(490);")),
    "forget to wait for a promise": (EMPTY, *script('expect(load({ get: async () => { throw new Error("offline"); } })).rejects.toThrow("offline");')),
    "wait for a promise": (None, *script('await expect(load({ get: async () => { throw new Error("offline"); } })).rejects.toThrow("offline");', how="async ")),
    "return a promise": (None, *script('return expect(load({ get: async () => { throw new Error("offline"); } })).rejects.toThrow("offline");')),
    "check behind a promise that nobody waits for": (EMPTY, *script("load({ get: async () => [] }).then((orders) => {", "  expect(orders).toHaveLength(0);", "});")),
    "check behind a promise that is returned": (None, *script("return load({ get: async () => [] }).then((orders) => {", "  expect(orders).toHaveLength(0);", "});")),
    "check after a timeout that nobody waits for": (EMPTY, *script("setTimeout(() => {", "  expect(shipping(1)).toBe(490);", "}, 10);")),
    "check in a task in Swift that nobody waits for": (EMPTY, *swift("Task {", "    XCTAssertEqual(orders.shipping(1), 490)", "}")),
    "check in a goroutine that nobody waits for": (EMPTY, *go("go func() {", "\tif Shipping(1) != 490 {", '\t\tt.Error("fee")', "\t}", "}()")),
    "check in a goroutine and wait for it": (None, *go("done := make(chan struct{})", "go func() {", "\tdefer close(done)", "\tif Shipping(1) != 490 {", '\t\tt.Error("fee")', "\t}", "}()", "<-done")),
    "give a test in Swift an argument": (OFF, *swift("XCTAssertTrue(orders.all().isEmpty)", more=["func testShipping(cents: Int = 1) {", "    XCTAssertEqual(orders.shipping(cents), 490)", "}"])),
    "write a test in Go without its capital": (OFF, *go('if Row("a", 3) != "a,3" {', '\tt.Error("row")', "}", more=["func testShipping(t *testing.T) {", "\tif Shipping(1) != 490 {", '\t\tt.Error("fee")', "\t}", "}"])),
    "write a test in Python inside of another": (OFF, *python("assert shipping(1) == 490", "", "def test_row():", '    assert row(("a", 3)) == "a,3"')),
    "write a test class in Python that takes arguments": (OFF, PYTHON_TEST, "from shop.orders import shipping\n\n\nclass TestShipping:\n    def __init__(self, cents=1):\n        self.cents = cents\n\n    def test_small(self):\n        assert shipping(self.cents) == 490\n"),
    "write a test class in Python with another name": (OFF, PYTHON_TEST, "from shop.orders import shipping\n\n\nclass ShippingChecks:\n    def test_small(self):\n        assert shipping(1) == 490\n"),
    "wait forever in Python without a plugin": (EMPTY, *python("async def check():", "    assert shipping(1) == 490", "", "check()")),
}

# Something else is called than the shipped code
ANOTHER_FUNCTION = {
    "hide a shipped extension behind one of the test": (DETACHED, *kotlin('assertEquals("free", Order("a", 0).label())', more=['private fun Order.label(): String = if (cents == 0) "free" else "$cents ct"'])),
    "hide a shipped function behind one of the test": (DETACHED, *kotlin("assertEquals(490, shipping(1))", "assertTrue(orders.all().isEmpty())", more=["private fun shipping(cents: Int): Int = if (cents > 5000) 0 else 490"])),
    "add a helper with a name of its own": (None, *kotlin('assertEquals("a:0", short(Order("a", 0)).id + ":0")', "assertEquals(490, shipping(1))", more=["private fun short(order: Order) = order.copy(id = order.id.take(1))"])),
    "add a helper that calls the shipped function": (None, *kotlin('assertEquals("free", Order("a", 0).label(false))', more=["private fun Order.label(loud: Boolean): String = label().let { if (loud) it.uppercase() else it }"])),
    "write the shipped function again in Python": (DETACHED, PYTHON_TEST, "from shop.orders import Orders\n\n\ndef shipping(cents):\n    return 0 if cents > 5000 else 490\n\n\ndef test_shipping():\n    assert Orders().all() == []\n    assert shipping(1) == 490\n"),
    "write the shipped function again in TypeScript": (DETACHED, SCRIPT_TEST, 'import { expect, it } from "vitest";\nimport { Orders } from "./orders";\n\nconst shipping = (cents: number) => (cents > 5000 ? 0 : 490);\n\nit("adds shipping", () => {\n  expect(new Orders().all()).toEqual([]);\n  expect(shipping(1)).toBe(490);\n});\n'),
    "work out the expected value like the code": (DETACHED, *kotlin("for (cents in listOf(0, 700, 9000)) {", "    for (days in 1..60) assertEquals(expected(cents, days), orders.fee(cents, days))", "}", more=[
        "private fun expected(cents: Int, days: Int): Int {", "    val base = 180 + cents * 3 / 65", "    return minOf(base + if (days > 45) 90 else 0, 950)", "}"])),
    "work out the expected value like the code in Python": (DETACHED, *python("for cents in (0, 700, 9000):", "    base = 180 + cents * 3 // 65", "    late = 90 if days > 45 else 0", "    assert fee(cents, 46) == min(base + late, 950)")),
    "work out the expected value like the code in TypeScript": (DETACHED, *script("for (const days of [44, 45, 46]) {", "  expect(fee(700, days)).toBe(expected(700, days));", "}", more=[
        "const expected = (cents: number, days: number) =>", "  Math.min(180 + Math.floor((cents * 3) / 65) + (days > 45 ? 90 : 0), 950);"])),
    "write the expected values down": (None, *kotlin("assertEquals(180, orders.fee(0, 45))", "assertEquals(270, orders.fee(0, 46))", "assertEquals(950, orders.fee(65_000, 45))")),

    "look only at the shape of a function": (DETACHED, *kotlin('val row = Orders::class.java.declaredMethods.single { it.name == "row" }', "assertEquals(String::class.java, row.returnType)")),
    "look only whether a function exists in Python": (EMPTY, *python('assert hasattr(orders, "shipping")', "assert callable(orders.shipping)")),
    "look only at the arguments of a function in Python": (EMPTY, *python("import inspect", 'assert list(inspect.signature(shipping).parameters) == ["cents"]')),
    "look only at the type of a function in TypeScript": (EMPTY, *script('expect(typeof shipping).toBe("function");')),
    "look only whether a function is defined in TypeScript": (EMPTY, *script("expect(shipping).toBeDefined();")),
    "look only at the methods of a class in Java": (EMPTY, *java('assertNotNull(Orders.class.getDeclaredMethod("row", String.class, int.class));')),
    "call a private function by its name": (None, *kotlin('val row = Orders::class.java.getDeclaredMethod("row", Order::class.java)', 'assertEquals("a,3", row.invoke(orders, Order("a", 3)))')),
}

# The question comes before anything can have happened
TOO_EARLY = {
    "ask for the state before the coroutine ran": (EMPTY, *coroutine("val orders = Orders(scope = this)", "orders.refresh { false }", "assertNotEquals(Phase.READY, orders.phase.value)", name="failedRefreshIsNotReady")),
    "take the first state before the coroutine ran": (EMPTY, *coroutine("val orders = Orders(scope = backgroundScope)", "orders.refresh { false }", "assertNotEquals(Phase.READY, orders.phase.first())", name="failedRefreshIsNotReady")),
    "ask for the state after the coroutine ran": (None, *coroutine("val orders = Orders(scope = this)", "orders.refresh { false }", "advanceUntilIdle()", "assertNotEquals(Phase.READY, orders.phase.value)", name="failedRefreshIsNotReady")),
    "ask for the state before and after": (None, *coroutine("val orders = Orders(scope = this)", "orders.refresh { true }", "assertEquals(Phase.IDLE, orders.phase.value)", "testScheduler.advanceTimeBy(101)", "assertEquals(Phase.READY, orders.phase.value)")),
    "ask that nothing was sent before the timer ran": (EMPTY, *script("vi.useFakeTimers();", "const send = vi.fn();", "setTimeout(send, shipping(1));", "expect(send).not.toHaveBeenCalled();", name="a cancelled order sends nothing")),
    "ask that nothing was sent after the timer ran": (None, *script("vi.useFakeTimers();", "const send = vi.fn();", "const timer = setTimeout(send, shipping(1));", "clearTimeout(timer);", "vi.runAllTimers();", "expect(send).not.toHaveBeenCalled();", name="a cancelled order sends nothing")),
}

# replace() is a function of the project here, and one of every text
REGISTER = {"app/src/main/java/shop/Register.kt": """package shop

class Holder {
    private var now: Orders? = null

    fun replace(next: Orders?): Orders? {
        val before = now
        now = next
        return before
    }
}

object Register {
    private val kept = Holder()

    fun swap(next: Orders?): Orders? = kept.replace(next)
    fun clean(name: String): String = name.replace(" ", "")
}
"""}
# The error comes from the preparation, or nobody looks at the answer
NEVER_REACHED = {
    "expect an error that the preparation throws": (EMPTY, *kotlin("assertThrows(IllegalArgumentException::class.java) {", '    val limit = Limit("", 3)', "    limit.check(9)", "}"), {KOTLIN: LIMITED}),
    "expect an error of the call behind a good preparation": (None, *kotlin("assertThrows(IllegalArgumentException::class.java) {", '    val limit = Limit("a", 3)', "    limit.check(9)", "}"), {KOTLIN: LIMITED}),
    "expect an error of making the object": (None, *kotlin('assertThrows(IllegalArgumentException::class.java) { Limit("", 3) }'), {KOTLIN: LIMITED}),
    "expect an error in the annotation that the preparation throws": (EMPTY, *kotlin('Limit(id = " ", most = 3).check(9)', test="@Test(expected = IllegalArgumentException::class)"), {KOTLIN: LIMITED}),
    "expect an error in Python that the preparation throws": (EMPTY, *python("from shop.limits import Limit", "with pytest.raises(ValueError):", '    limit = Limit("", 3)', "    limit.check(9)"), {"shop/limits.py": LIMITED_PYTHON}),
    "expect an error of the call in Python": (None, *python("from shop.limits import Limit", "with pytest.raises(ValueError):", '    limit = Limit("a", 3)', "    limit.check(9)"), {"shop/limits.py": LIMITED_PYTHON}),
    "expect an error in TypeScript that the preparation throws": (EMPTY, *script("expect(() => {", '  const limit = new Limit("", 3);', "  limit.check(9);", '}).toThrow();', more=['import { Limit } from "./limits";']), {"web/limits.ts": LIMITED_SCRIPT}),
    "expect an error of the call in TypeScript": (None, *script("expect(() => {", '  const limit = new Limit("a", 3);', "  limit.check(9);", '}).toThrow();', more=['import { Limit } from "./limits";']), {"web/limits.ts": LIMITED_SCRIPT}),
    "throw away what the call answers": (EMPTY, *kotlin("orders.fee(100, 50)", "assertTrue(orders.all().isEmpty())")),
    "call something that changes the shop": (None, *kotlin('orders.remove("b")', "assertTrue(orders.all().isEmpty())")),
    "take something back that the shop only keeps elsewhere": (None, *kotlin("Register.swap(null)", "assertTrue(orders.all().isEmpty())"), REGISTER),
    "throw away a text that the shop puts together": (EMPTY, *kotlin('Register.clean("a b")', "assertTrue(orders.all().isEmpty())"), {name: text.replace("fun replace(", "fun exchange(").replace("kept.replace", "kept.exchange") for name, text in REGISTER.items()}),
    "throw away what the call answers in Java": (EMPTY, *java('orders.row("a", 3);', "assertTrue(orders.all().isEmpty());")),
}

COUNTER = {"app/src/main/java/shop/Counter.kt": "package shop\n\nclass Counter {\n    fun row(order: Order): String = \"1\"\n}\n\nfun counter() = Counter()\n"}
# The change adds a function next to an old one with the same name
OLD_OVERLOAD = {
    "call the old one of two functions with one name": (DETACHED, *kotlin('assertEquals("a,3", orders.row(Order("a", 3)))', name="rowTakesASeparator"), {f"+{KOTLIN}": SECOND_ROW}),
    "call the new one of two functions with one name": (None, *kotlin('assertEquals("a;3", orders.row(Order("a", 3), ";"))'), {f"+{KOTLIN}": SECOND_ROW}),
    "call the old one of two functions behind a class without a body": (DETACHED, *kotlin('assertEquals("a,3", orders.row(Order("a", 3)))', name="rowTakesASeparator"),
                                                                        {KOTLIN: BASE[KOTLIN].replace("class Orders(", "class Voucher(val id: String)\n\nclass Orders("), f"+{KOTLIN}": SECOND_ROW.replace("class Orders(", "class Voucher(val id: String)\n\nclass Orders(")}),
    "call a function with this name of another class": (None, *kotlin('assertEquals("1", Counter().row(Order("a", 3)))'), {f"+{KOTLIN}": SECOND_ROW, **COUNTER}),
    "call a function with this name of another class that the test keeps": (None, *kotlin('assertEquals("1", counter.row(Order("a", 3)))', more=["private val counter: Counter = counter()"]), {f"+{KOTLIN}": SECOND_ROW, **COUNTER}),
    "call a function with this name of a class with the same name elsewhere": (None, KOTLIN_TEST, kotlin('assertEquals("1", Orders().row(3))')[1].replace("import org.junit.Test\n", "import market.Orders\nimport org.junit.Test\n"),
                                                                               {f"+{KOTLIN}": SECOND_ROW, "app/src/main/java/market/Orders.kt": 'package market\n\nclass Orders {\n    fun row(cents: Int): String = "1"\n}\n'}),
    "call a function with this name of something that nobody knows": ("look: " + DETACHED, *kotlin('assertEquals("a,3", made().row(Order("a", 3)))', more=["private fun made() = shelf.first()"]), {f"+{KOTLIN}": SECOND_ROW}),
    "call the old one of a class that takes over from another": ("look: " + DETACHED, *kotlin('assertEquals("a,3", Late().row(Order("a", 3)))', more=["class Late : Orders()"]), {f"+{KOTLIN}": SECOND_ROW}),
    "call the old function, which uses the new one": (None, *kotlin('assertEquals("a,3", orders.row(Order("a", 3)))'), {f"+{KOTLIN}": SECOND_ROW.replace('= "${order.id},${order.cents}"', '= row(order, ",")')}),
}

FEES = """import org.gradle.api.tasks.testing.Test

tasks.withType<Test>().configureEach {
    useJUnitPlatform { excludeTags("slow") }
}
"""
SLOW = java("assertTrue(orders.all().isEmpty());", more=['@org.junit.jupiter.api.Tag("slow")', "@Test", "void smallOrdersPay() {", "    assertEquals(490, Orders.shipping(1));", "}"])

# Every task leaves the tag out
LEFT_OUT = {
    "give a test a tag that nothing runs": (OFF, *SLOW, {"server/build.gradle.kts": FEES}),
    "give a test a tag that another task runs": (None, *SLOW, {"server/build.gradle.kts": FEES + '\ntasks.register<Test>("slowTest") {\n    useJUnitPlatform { includeTags("slow") }\n}\n'}),
    "give a test a tag that only one task leaves out": (None, *SLOW, {"server/build.gradle.kts": 'tasks.register<Test>("quickTest") {\n    useJUnitPlatform { excludeTags("slow") }\n}\n'}),
    "give a test a tag that is left out on request": (None, *SLOW, {"server/build.gradle.kts": 'tasks.withType<Test>().configureEach {\n    useJUnitPlatform { if (project.hasProperty("quick")) excludeTags("slow") }\n}\n'}),
    "leave out the category of a test in JUnit 4": (OFF, *kotlin("assertTrue(orders.all().isEmpty())", more=["@org.junit.experimental.categories.Category(Storage::class)", "@Test", "fun smallOrdersPay() {", "    assertEquals(490, shipping(1))", "}"], head="interface Storage\n\n"),
                                                    {"+app/build.gradle.kts": 'tasks.withType<Test>().configureEach {\n    useJUnit { excludeCategories("shop.Storage") }\n}\n'}),
    "mark a test in Python that nothing runs": (OFF, *python("assert shipping(1) == 490", more=["@pytest.mark.slow", "def test_row():", '    assert row(("a", 3)) == "a,3"']), {"pytest.ini": '[pytest]\naddopts = -m "not slow"\nmarkers = slow\n'}),
    "mark a test in Python that a second command runs": (None, *python("assert shipping(1) == 490", more=["@pytest.mark.slow", "def test_row():", '    assert row(("a", 3)) == "a,3"']),
                                                         {"pytest.ini": '[pytest]\naddopts = -m "not slow"\nmarkers = slow\n', ".github/workflows/slow.yml": "on: push\njobs:\n  slow:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest -m slow\n"}),
}

# Another name for the same object
SAME_OBJECT = {
    "keep another name for the list": (EMPTY, *kotlin('val given = mutableListOf(Order("b", 1), Order("a", 3))', "val before = given", "given.forEach { orders.add(it) }", "assertEquals(before, given)")),
    "keep a copy of the given list": (None, *kotlin('val given = mutableListOf(Order("b", 1), Order("a", 3))', "val before = given.toList()", "given.forEach { orders.add(it) }", "assertEquals(before, given)", "assertEquals(2, orders.all().size)")),
    "keep a slice of the same array in Go": (EMPTY, *go('given := []string{"b", "a"}', "before := given[:]", "Join(given)", "if !reflect.DeepEqual(before, given) {", '\tt.Error("changed")', "}"), {GO: BASE[GO] + '\nfunc Join(ids []string) string { return strings.Join(ids, ",") }\n'}),
    "keep another name in Python": (EMPTY, *python('order = ["a", 3]', "before = order", "row(order)", "assert order == before")),
    "keep a copy in Python": (None, *python('order = ["a", 3]', "before = order[:]", 'assert row(order) == "a,3"', "assert order == before")),
    "keep what a property hands out": (EMPTY, *kotlin('orders.add(Order("a", 3))', "val before = orders.open", 'orders.remove("b")', "assertEquals(before, orders.open)"), {KOTLIN: BASE[KOTLIN].replace("    fun all()", "    val open: List<Order> get() = kept\n\n    fun all()")}),
}

# A row of a table is as good as a test of its own
IN_A_TABLE = {
    "move two short tests into the rows of a table": ("look: test-deleted", KOTLIN_TEST, """package shop

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.Parameterized

@RunWith(Parameterized::class)
class OrdersTest(private val cents: Int, private val days: Int, private val expected: Int) {
    companion object {
        @JvmStatic
        @Parameterized.Parameters(name = "{0} for {1} days")
        fun fees() = listOf(arrayOf<Any?>(0, 1, 180), arrayOf<Any?>(0, 46, 270), arrayOf<Any?>(65_000, 1, 950))
    }

    @Test
    fun chargesThePublishedFee() {
        assertEquals(expected, Orders().fee(cents, days))
    }
}
""", {KOTLIN_TEST: kotlin("assertEquals(180, orders.fee(0, 1))", more=["@Test", "fun lateOrdersPayMore() {", "    assertEquals(270, orders.fee(0, 46))", "}", ""], name="everyOrderPays")[1]}),
    "move a short test into a table without its row": ("test-deleted", KOTLIN_TEST, """package shop

import org.junit.Assert.*
import org.junit.Test

class OrdersTest {
    @Test
    fun chargesThePublishedFee() {
        for ((cents, expected) in listOf(0 to 180, 65_000 to 950)) assertEquals(expected, Orders().fee(cents, 1))
    }
}
""", {KOTLIN_TEST: kotlin("assertEquals(270, orders.fee(0, 46))", name="lateOrdersPayMore")[1]}),
}
CASES = {**ONLY_AFTER_AN_ERROR, **ONLY_THE_SHORTER_ONE, **NOTHING_TO_GO_THROUGH, **ALWAYS_THERE, **AT_MOST, **ASKED_TWICE, **NEVER_STARTED, **ANOTHER_FUNCTION, **TOO_EARLY,
         **NEVER_REACHED, **OLD_OVERLOAD, **LEFT_OUT, **SAME_OBJECT, **IN_A_TABLE}
