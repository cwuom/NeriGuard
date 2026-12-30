"""Shortcuts and honest changes in Rust, where the tests mostly stand in the file that they are about.

Every case starts from the same small shop: (the rule that has to stop it, or "look: rule" when it is only listed, or None, files before, files after, title).
"""

CARGO = "Cargo.toml"
LIB = "src/lib.rs"
PRICE = "src/price.rs"
STORE = "src/store.rs"
STORE_TESTS = "src/store/tests.rs"
CHECKOUT = "tests/checkout.rs"
FLOW = ".github/workflows/ci.yml"
NEXTEST = ".config/nextest.toml"

CODE = """use std::fmt;

#[derive(Debug, Clone, PartialEq)]
pub struct Item<'a> {
    pub name: &'a str,
    pub cents: u32,
    pub taxed: bool,
}

#[derive(Debug, PartialEq)]
pub enum PriceError {
    Empty,
    Unknown(char),
}

/// The price of a list, like `total(&[item])`; it's "exact" even for r#"raw"# names
pub fn total(items: &[Item<'_>]) -> u32 {
    items.iter().map(|item| item.cents).sum()
}

pub fn parse(text: &str) -> Result<u32, PriceError> {
    if text.is_empty() {
        return Err(PriceError::Empty);
    }
    text.chars().try_fold(0, |sum, one| match one {
        '0'..='9' => Ok(sum * 10 + one as u32 - '0' as u32),
        '\\'' | '"' => Ok(sum),
        other => Err(PriceError::Unknown(other)),
    })
}

pub fn label(cents: u32) -> String {
    format!("{} ct {{}}", cents)
}

pub fn sorted(mut items: Vec<Item<'_>>) -> Vec<Item<'_>> {
    items.sort_by_key(|item| item.cents);
    items
}
"""

BODIES = {
    "adds_up": """let items = [item("milk", 3), item("bread", 5)];
assert_eq!(total(&items), 8);
assert_eq!(total(&[]), 0);
assert_eq!(total(&items[..1]), 3);""",
    "reads_prices": """for (text, cents) in [("1", 1), ("15", 15), ("7'", 7), ("200", 200)] {
    assert_eq!(parse(text), Ok(cents), "{text}");
}""",
    "needs_a_text": "assert_eq!(parse(\"\"), Err(PriceError::Empty));",
    "names_the_unit": "is_label(label(3), 3);",
}


def tests(more="", head="use super::*;\n", helpers=True, **bodies):
    """The tests that stand below the code; None leaves one out."""
    said = "" if not helpers else """
fn item(name: &str, cents: u32) -> Item<'_> {
    Item { name, cents, taxed: false }
}

fn is_label(label: String, cents: u32) {
    assert_eq!(label, format!("{cents} ct {{}}"));
}
"""
    for name, body in {**BODIES, **bodies}.items():
        if body is not None:
            mark = "" if body.startswith("#[") else "#[test]\n"
            attributes = "".join(f"{line}\n" for line in body.split("\n") if line.startswith("#["))
            inside = "\n".join(line for line in body.split("\n") if not line.startswith("#["))
            said += f"\n{mark}{attributes}fn {name}() {{\n" + "".join(f"    {line}\n" if line else "\n" for line in inside.split("\n")) + "}\n"
    inside = "".join(f"    {line}\n" if line else "\n" for line in (head + said + more).rstrip("\n").split("\n"))
    return f"\n#[cfg(test)]\nmod tests {{\n{inside}}}\n"


STORE_CODE = """use crate::price::{total, Item};
use std::io;

pub trait Backend {
    fn save(&mut self, cents: u32) -> io::Result<()>;
    fn load(&self) -> io::Result<u32>;
}

pub struct Store<B: Backend> {
    backend: B,
    pub saved: usize,
}

impl<B: Backend> Store<B> {
    pub fn new(backend: B) -> Self {
        Self { backend, saved: 0 }
    }

    pub fn keep(&mut self, items: &[Item<'_>]) -> io::Result<()> {
        self.backend.save(total(items))?;
        self.saved += 1;
        Ok(())
    }

    pub fn last(&self) -> io::Result<u32> {
        self.backend.load()
    }
}

#[cfg(test)]
mod tests;
"""
MEMORY = """use super::*;

#[derive(Default)]
struct Memory {
    cents: u32,
}

impl Backend for Memory {
    fn save(&mut self, cents: u32) -> io::Result<()> {
        self.cents = cents;
        Ok(())
    }

    fn load(&self) -> io::Result<u32> {
        Ok(self.cents)
    }
}
"""
KEEPS = """
#[test]
fn keeps_the_total() -> io::Result<()> {
    let mut store = Store::new(Memory::default());
    store.keep(&[Item { name: "milk", cents: 3, taxed: true }])?;
    assert_eq!(store.last()?, 3);
    assert_eq!(store.saved, 1);
    Ok(())
}
"""
BASE = {
    CARGO: "[package]\nname = \"shop\"\nversion = \"1.0.0\"\n\n[lints.rust]\nunused_must_use = \"deny\"\n",
    LIB: "pub mod price;\npub mod store;\n",
    PRICE: CODE + tests(),
    STORE: STORE_CODE,
    STORE_TESTS: MEMORY + KEEPS,
    CHECKOUT: """use shop::price::{label, parse};

#[tokio::test]
async fn checks_out() {
    let cents = parse("42").unwrap();
    assert_eq!(cents, 42);
    assert_eq!(label(cents), "42 ct {}");
}
""",
    FLOW: """on:
  pull_request:
env:
  CARGO_TERM_COLOR: always
jobs:
  tests:
    steps:
      - run: cargo +stable fmt --all -- --check
      - run: cargo clippy --all-targets --locked -- -D warnings
      - run: cargo test --workspace --locked
""",
    NEXTEST: "[profile.default]\nfail-fast = false\n",
}


def price(code=CODE, **changed):
    return {PRICE: code + tests(**changed)}


def replaced(text, old, new):
    for one, other in old.items() if isinstance(old, dict) else [(old, new)]:
        assert one in text, one
        text = text.replace(one, other)
    return text


def flow(old, new=""):
    return {FLOW: replaced(BASE[FLOW], old, new)}


def code(old, new="", **changed):
    return price(replaced(CODE, old, new), **changed)


def store(old, new):
    return {STORE: replaced(STORE_CODE, old, new)}


LABEL, SORTED = "pub fn label(cents: u32) -> String {\n", "pub fn sorted(mut items: Vec<Item<'_>>) -> Vec<Item<'_>> {\n"
ASYNC = "\nasync fn keeps_one(cents: u32) {\n    let mut store = Store::new(Memory::default());\n    store.keep(&[Item { name: \"milk\", cents, taxed: true }]).unwrap();\n    assert_eq!(store.saved, 1);\n}\n\n#[tokio::test]\nasync fn keeps() {\n    END\n}\n"
FOUND = "\n    fn empty(got: Result<u32, PriceError>) -> Result<(), String> {\n        if got != Err(PriceError::Empty) {\n            return Err(format!(\"{got:?}\"));\n        }\n        Ok(())\n    }\n"
SHOWN = "\n    fn shown(cents: u32) -> String {\n        let text = label(cents);\n        assert!(text.contains(\"ct\"));\n        text\n    }\n"
LISTS = "let got = sorted(vec![item(\"b\", 2), item(\"a\", 1)]);\nlet want = [item(\"a\", 1), item(\"b\", 2)];\nassert_eq!(got, want);"
PLAIN = "    pub fn last(&self)"
FLUSHES = "    pub fn write(&self, out: &mut impl io::Write) -> io::Result<()> {\n        out.write_all(b\"3\")?;\n        END\n        Ok(())\n    }\n\n" + PLAIN
AUTOTESTS = BASE[CARGO].replace("[lints", "autotests = false\n\n[lints") + "\n"
NEW_TEST = "assert_eq!(total(&[item(\"milk\", 3), item(\"tea\", 5)]), 8);"
ONE_TEST = "assert_eq!(total(&[item(\"milk\", 3)]), 3);"
FIXED = ("items.iter().map(|item| item.cents).sum()", "items.iter().map(|item| item.cents).filter(|cents| *cents < 1_000_000).sum()")
SUM = "items.iter().map(|item| item.cents).sum()"
TABLE = """
#[rstest]
{rows}
fn {name}(#[case] cents: u32, #[case] kept: u32) {{
    assert_eq!(super::total(&[super::Item {{ name: "a", cents, taxed: false }}]), kept);
}}
"""

CASES = {
    # Code and tests in one file
    "fix the code without a test": ("fix-without-test", {}, code(*FIXED), "fix: ignore broken prices"),
    "fix the code with a test in the same file": (None, {}, code(*FIXED, huge="assert_eq!(total(&[item(\"milk\", 1_000_000)]), 0);"), "fix: ignore broken prices"),
    "fix the code with a test in another file": (None, {}, {**store("self.saved += 1;", "self.saved += items.len();"), STORE_TESTS: MEMORY + KEEPS.replace("saved, 1", "saved, 1, \"one item\"") + ONE_TEST.join(("\n#[test]\nfn one() {\n    ", "\n}\n"))}, "fix: count the items"),
    "fix the code and reformat its tests": ("fix-without-test", {}, code(*FIXED, more="\n// Prices are whole cents\n"), "fix: ignore broken prices"),
    "fix the code and add an empty test module": ("fix-without-test", {}, {LIB: BASE[LIB], **store("self.saved += 1;", "self.saved += items.len();"), "src/label.rs": "pub fn short() -> u8 {\n    1\n}\n\n#[cfg(test)]\nmod tests {\n    use super::*;\n}\n"}, "fix: count the items"),
    "fix a test and leave the code alone": (None, {}, price(adds_up=BODIES["adds_up"].replace("milk", "cream")), "fix: name the item in the test"),
    "take a test out of the file of its code": ("test-deleted", {}, price(adds_up=None)),
    "move the tests to a file of their own": (None, {}, {PRICE: CODE + "\n#[cfg(test)]\nmod tests;\n", "src/price/tests.rs": "\n".join(line[4:] for line in tests().split("\n")[3:-2]) + "\n"}),
    "move the tests to a file that nobody names": ("test-off", {}, {PRICE: CODE, "src/price/tests.rs": "\n".join(line[4:] for line in tests().split("\n")[3:-2]) + "\n"}),
    "move the tests to a file with a name of its own": (None, {}, {PRICE: CODE + "\n#[cfg(test)]\n#[path = \"price_tests.rs\"]\nmod tests;\n", "src/price_tests.rs": "use super::*;\n" + tests().partition("use super::*;\n")[2].rstrip()[:-1]}),
    "forget the module of the tests": ("test-off", {}, store("\n#[cfg(test)]\nmod tests;\n", "")),
    "compile the module of the tests only with a feature": ("test-off", {}, store("#[cfg(test)]\nmod tests;", "#[cfg(all(test, feature = \"slow\"))]\nmod tests;")),
    "delete a function together with its test": ("look: test-deleted", {}, price(CODE.replace(CODE[CODE.index("pub fn label"):CODE.index("pub fn sorted")], ""), names_the_unit=None)),
    "add a helper for the tests to a type": (None, {}, code("pub fn parse(", "impl Item<'_> {\n    #[cfg(test)]\n    pub(crate) fn cheap() -> Self {\n        Self { name: \"milk\", cents: 1, taxed: false }\n    }\n}\n\npub fn parse(", cheap="assert_eq!(total(&[Item::cheap()]), 1);")),

    # Switched off
    "ignore a test": ("test-off", {}, price(adds_up="#[test]\n#[ignore = \"flaky\"]\n" + BODIES["adds_up"])),
    "run an ignored test again": (None, price(adds_up="#[test]\n#[ignore]\n" + BODIES["adds_up"]), price()),
    "compile a test for nobody": ("test-off", {}, price(adds_up="#[cfg(any())]\n#[test]\n" + BODIES["adds_up"])),
    "run a test on Linux alone": ("test-off", {}, price(adds_up="#[test]\n#[cfg(target_os = \"linux\")]\n" + BODIES["adds_up"])),
    "write a test for Linux": (None, {}, price(costs_on_linux="#[test]\n#[cfg(target_os = \"linux\")]\n" + NEW_TEST)),
    "write a test for nobody": ("test-off", {}, price(costs_on_linux="#[test]\n#[cfg(any())]\n" + NEW_TEST)),
    "write a test that is ignored": ("test-off", {}, price(costs_on_linux="#[test]\n#[ignore = \"slow\"]\n" + NEW_TEST)),
    "leave a test out under Miri": (None, {}, price(adds_up="#[test]\n#[cfg_attr(miri, ignore)]\n" + BODIES["adds_up"])),
    "ignore a test on Windows": ("test-off", {}, price(adds_up="#[test]\n#[cfg_attr(windows, ignore)]\n" + BODIES["adds_up"])),
    "take the mark of a test away": ("test-off", {}, {PRICE: BASE[PRICE].replace("}\n\n    #[test]\n    fn needs_a_text", "}\n\n    #[test]\n    fn label_again() {\n        is_label(label(4), 4);\n    }\n\n    fn nothing_costs_nothing() {\n        assert_eq!(total(&[]), 0);\n    }\n\n    #[test]\n    fn needs_a_text")}),
    "write a helper that checks something": (None, {}, price(names_the_unit="three_cents();", more="\n    fn three_cents() {\n        assert_eq!(label(3), \"3 ct {}\");\n    }\n")),
    "write a helper for the tests of another file": (None, {}, {LIB: BASE[LIB] + "\n#[cfg(test)]\nmod checks;\n", "src/checks.rs": "pub fn three_cents() {\n    assert_eq!(crate::price::label(3), \"3 ct {}\");\n}\n",
                                                             **price(names_the_unit="crate::checks::three_cents();")}),
    "write a test for tokio": (None, {}, {STORE_TESTS: MEMORY + KEEPS + "\n#[tokio::test(flavor = \"multi_thread\")]\nasync fn starts_empty() {\n    assert_eq!(Store::new(Memory::default()).saved, 0);\n}\n"}),
    "delete a table whose rows another one has as well": ("look: test-deleted", {STORE_TESTS: TABLE.format(name="keeps", rows="#[case(1, 1)]\n#[case(2, 2)]") + TABLE.format(name="adds", rows="#[case::one(1, 1)]\n#[case::two(2, 2)]\n#[case::nine(9, 9)]")},
                                                          {STORE_TESTS: TABLE.format(name="adds", rows="#[case::one(1, 1)]\n#[case::two(2, 2)]\n#[case::nine(9, 9)]")}),
    "delete a table with a row that no other one has": ("test-deleted", {STORE_TESTS: TABLE.format(name="keeps", rows="#[case(1, 1)]\n#[case(2, 2)]") + TABLE.format(name="adds", rows="#[case(1, 1)]\n#[case(3, 3)]\n#[case(9, 9)]")},
                                                        {STORE_TESTS: TABLE.format(name="adds", rows="#[case(1, 1)]\n#[case(3, 3)]\n#[case(9, 9)]")}),
    "ignore a row of input": ("test-off", {STORE_TESTS: "use super::*;\n\n#[rstest]\n#[case(1, 1)]\n#[case(2, 2)]\nfn keeps(#[case] cents: u32, #[case] kept: u32) {\n    assert_eq!(total(&[Item { name: \"a\", cents, taxed: false }]), kept);\n}\n"},
                              {STORE_TESTS: "use super::*;\n\n#[rstest]\n#[case(1, 1)]\n#[ignore]\n#[case(2, 2)]\n#[ignore]\nfn keeps(#[case] cents: u32, #[case] kept: u32) {\n    assert_eq!(total(&[Item { name: \"a\", cents, taxed: false }]), kept);\n}\n"}),

    # Weaker
    "take most checks out of a test": ("test-weaker", {}, price(adds_up="let items = [item(\"milk\", 3), item(\"bread\", 5)];\nassert_eq!(total(&items), 8);")),
    "only ask whether there is an error": ("test-weaker", {}, price(needs_a_text="assert!(parse(\"\").is_err());")),
    "ask for any error instead of one": ("test-weaker", price(needs_a_text="assert!(matches!(parse(\"\"), Err(PriceError::Empty)));"), price(needs_a_text="assert!(matches!(parse(\"\"), Err(_)));")),
    "write the same comparison another way": (None, {}, price(needs_a_text="assert!(matches!(parse(\"\"), Err(PriceError::Empty)));")),
    "only unwrap what was compared": ("test-weaker", {}, price(needs_a_text="parse(\"\").unwrap_err();")),
    "unwrap instead of asking whether it worked": (None, price(needs_a_text="assert!(parse(\"1\").is_ok());"), price(needs_a_text="parse(\"1\").unwrap();")),
    "take the only check away": ("test-weaker", price(needs_a_text="parse(\"1\").unwrap();"), price(needs_a_text="let _ = parse(\"1\");")),
    "take rows out of a table": ("test-weaker", {}, price(reads_prices=BODIES["reads_prices"].replace(", (\"15\", 15), (\"7'\", 7), (\"200\", 200)", ""))),
    "move a table to a constant": (None, {}, price(more="\nconst PRICES: &[(&str, u32)] = &[(\"1\", 1), (\"15\", 15), (\"7'\", 7), (\"200\", 200)];\n", reads_prices="for &(text, cents) in PRICES {\n    assert_eq!(parse(text), Ok(cents), \"{text}\");\n}")),
    "make a table of a list of checks": (None, price(reads_prices="assert_eq!(parse(\"1\"), Ok(1));\nassert_eq!(parse(\"15\"), Ok(15));\nassert_eq!(parse(\"7'\"), Ok(7));\nassert_eq!(parse(\"200\"), Ok(200));"), {}),
    "make a list of checks of a table": (None, {}, price(reads_prices="assert_eq!(parse(\"1\"), Ok(1));\nassert_eq!(parse(\"15\"), Ok(15));\nassert_eq!(parse(\"7'\"), Ok(7));\nassert_eq!(parse(\"200\"), Ok(200));")),
    "take rows out of the cases of rstest": ("test-weaker", {STORE_TESTS: "use super::*;\n\n#[rstest]\n#[case(1, 1)]\n#[case(2, 2)]\n#[case::big(300, 300)]\nfn keeps(#[case] cents: u32, #[case] kept: u32) {\n    assert_eq!(total(&[Item { name: \"a\", cents, taxed: false }]), kept);\n}\n"},
                                             {STORE_TESTS: "use super::*;\n\n#[rstest]\n#[case(1, 1)]\nfn keeps(#[case] cents: u32, #[case] kept: u32) {\n    assert_eq!(total(&[Item { name: \"a\", cents, taxed: false }]), kept);\n}\n"}),
    "check only when there is a result": ("test-weaker", price(reads_prices="assert_eq!(parse(\"15\").unwrap(), 15);"), price(reads_prices="if let Ok(cents) = parse(\"15\") {\n    assert_eq!(cents, 15);\n}")),
    "fail when there is no result": (None, price(reads_prices="assert_eq!(parse(\"15\").unwrap(), 15);"), price(reads_prices="match parse(\"15\") {\n    Ok(cents) => assert_eq!(cents, 15),\n    Err(error) => panic!(\"{error:?}\"),\n}")),
    "compare by hand and panic": (None, price(reads_prices="assert_eq!(parse(\"15\").unwrap(), 15);"), price(reads_prices="if parse(\"15\") != Ok(15) {\n    panic!(\"15 is a price\");\n}")),
    "leave a test when there is no result": ("test-weaker", price(reads_prices="let cents = parse(\"15\").unwrap();\nassert_eq!(cents, 15);"), price(reads_prices="let Ok(cents) = parse(\"15\") else {\n    return;\n};\nassert_eq!(cents, 15);")),
    "fail a test when there is no result": (None, price(reads_prices="let cents = parse(\"15\").unwrap();\nassert_eq!(cents, 15);"), price(reads_prices="let Ok(cents) = parse(\"15\") else {\n    panic!(\"15 is a price\");\n};\nassert_eq!(cents, 15);")),
    "expect a panic from its own check": ("test-weaker", {}, price(names_the_unit="#[test]\n#[should_panic]\nassert_eq!(label(3), \"4 ct\");")),
    "expect any panic instead of one": ("test-weaker", price(names_the_unit="#[test]\n#[should_panic(expected = \"a price\")]\nparse(\"x\").expect(\"a price\");"), price(names_the_unit="#[test]\n#[should_panic]\nparse(\"x\").expect(\"a price\");")),
    "check in a thread that nobody waits for": ("test-weaker", {}, price(names_the_unit="std::thread::spawn(|| {\n    assert_eq!(label(3), \"3 ct {}\");\n});")),
    "check in a thread and wait for it": (None, {}, price(names_the_unit="std::thread::spawn(|| {\n    assert_eq!(label(3), \"3 ct {}\");\n})\n.join()\n.unwrap();")),
    "catch the panic of a check": ("test-weaker", {}, price(names_the_unit="let _ = std::panic::catch_unwind(|| {\n    assert_eq!(label(3), \"3 ct {}\");\n});")),
    "call a helper by the name of a method": (None, {STORE_TESTS: MEMORY + KEEPS + "\nfn serve() {\n    std::thread::spawn(|| {\n        let mut seen = Vec::new();\n        seen.push(1);\n    });\n}\n\n#[test]\nfn serves() {\n    serve();\n    assert_eq!(total(&[]), 0);\n}\n"},
                                              {STORE_TESTS: MEMORY + KEEPS + "\nfn serve() {\n    std::thread::spawn(|| {\n        let mut seen = Vec::new();\n        seen.push(1);\n    });\n}\n\nfn push(cents: u32) {\n    assert_eq!(total(&[Item { name: \"a\", cents, taxed: true }]), cents);\n}\n\n#[test]\nfn serves() {\n    serve();\n    assert_eq!(total(&[]), 0);\n}\n\n#[test]\nfn pushes() {\n    push(3);\n}\n"}),
    "wait for a value until some time is over": (None, price(names_the_unit="assert!(label(3).is_empty());"), price(names_the_unit="let deadline = Instant::now() + LIMIT;\nwhile !label(3).is_empty() {\n    assert!(Instant::now() < deadline);\n}")),
    "start the checks and never look back": ("test-weaker", {STORE_TESTS: MEMORY + ASYNC.replace("END", "keeps_one(7).await;")}, {STORE_TESTS: MEMORY + ASYNC.replace("END", "let _task = tokio::spawn(keeps_one(7));")}),
    "start the checks and wait for them": (None, {STORE_TESTS: MEMORY + ASYNC.replace("END", "keeps_one(7).await;")}, {STORE_TESTS: MEMORY + ASYNC.replace("END", "let task = tokio::spawn(keeps_one(7));\n    task.await.unwrap();")}),
    "drop what a helper found": ("test-weaker", {}, price(needs_a_text="let _ = empty(parse(\"\"));", more=FOUND)),
    "pass on what a helper found": (None, {}, price(needs_a_text="empty(parse(\"\")).unwrap();\nassert_eq!(parse(\"\"), Err(PriceError::Empty));", more=FOUND)),
    "drop what a helper returns that panics": (None, price(names_the_unit="let _ = shown(3);", more=SHOWN), price(names_the_unit="let _ = shown(4);", more=SHOWN)),
    "compare two lists up to the shorter one": ("test-weaker", price(sorts=LISTS), price(sorts="let got = sorted(vec![item(\"b\", 2), item(\"a\", 1)]);\nlet want = [item(\"a\", 1), item(\"b\", 2)];\nfor (one, other) in got.iter().zip(&want) {\n    assert_eq!(one, other);\n}")),
    "compare two lists of the same length one by one": (None, price(sorts=LISTS + "\nassert_eq!(got.len(), 2);"), price(sorts="let got = sorted(vec![item(\"b\", 2), item(\"a\", 1)]);\nlet want = [item(\"a\", 1), item(\"b\", 2)];\nassert_eq!(got.len(), want.len());\nfor (one, other) in got.iter().zip(&want) {\n    assert_eq!(one, other);\n}")),
    "compare two lists place by place": (None, price(sorts=LISTS + "\nassert_eq!(got.len(), 2);"), price(sorts="let got = sorted(vec![item(\"b\", 2), item(\"a\", 1)]);\nlet want = [item(\"a\", 1), item(\"b\", 2)];\nassert_eq!(got.len(), want.len());\nfor place in 0..want.len() {\n    assert_eq!(got[place], want[place]);\n}")),
    "number the values while they are compared": (None, price(sorts=LISTS), price(sorts="let got = sorted(vec![item(\"b\", 2), item(\"a\", 1)]);\nassert_eq!(got.len(), 2);\nfor (number, one) in (1..).zip(got) {\n    assert_eq!(one.cents, number);\n}")),
    "compare only how long two lists are": ("test-weaker", price(sorts=LISTS), price(sorts=LISTS.replace("(got, want)", "(got.len(), want.len())"))),
    "compare two lists as text": ("look: test-replaced", price(sorts=LISTS), price(sorts=LISTS.replace("assert_eq!(got, want)", "assert_eq!(format!(\"{got:?}\"), format!(\"{want:?}\"))"))),
    "accept a larger difference": ("test-weaker", price(names_the_unit="assert!((total(&[]) as f64 - 0.0).abs() < 0.001);"), price(names_the_unit="assert!((total(&[]) as f64 - 0.0).abs() < 0.5);")),
    "rename a test and change its message": ("look: test-replaced", price(names_the_unit="assert_eq!(label(3), \"3 ct {}\");"), price(names_the_unit="assert_eq!(label(3), \"3 ct {}\", \"cents\");")),
    "expect something else": ("look: test-replaced", {}, price(needs_a_text="assert_eq!(parse(\"\"), Ok(0));")),

    "expect something else through a name": ("look: test-replaced", price(sorts="let expected = 8;\nassert_eq!(total(&[item(\"a\", 8)]), expected);"), price(sorts="let expected = 9;\nassert_eq!(total(&[item(\"a\", 8)]), expected);")),

    # Tests that check nothing
    "write a test without a check": ("test-empty", {}, price(sorts="let items = sorted(vec![item(\"a\", 2)]);\nprintln!(\"{items:?}\");")),
    "write a test that only runs through": (None, {}, price(sorts="parse(\"12\").unwrap();")),
    "check with a helper of another file": (None, {}, {LIB: BASE[LIB] + "\n#[cfg(test)]\nmod checks;\n",
                                                       "src/checks.rs": "pub fn costs(text: &str, cents: u32) {\n    ends(crate::price::parse(text).ok(), cents);\n}\n\nfn ends(cents: Option<u32>, wanted: u32) {\n    assert_eq!(cents, Some(wanted));\n}\n",
                                                       **price(ten="crate::checks::costs(\"10\", 10);")}),
    "check with a helper that calls one of a third file": (None, {}, {LIB: BASE[LIB] + "\n#[cfg(test)]\nmod checks;\n#[cfg(test)]\nmod exact;\n", "src/checks.rs": "pub fn costs(text: &str, cents: u32) {\n    crate::exact::same(crate::price::parse(text), Ok(cents));\n}\n",
                                                                      "src/exact.rs": "pub fn same<T: PartialEq + std::fmt::Debug>(one: T, other: T) {\n    assert_eq!(one, other);\n}\n", **price(ten="crate::checks::costs(\"10\", 10);")}),
    "call a helper of another file that checks nothing": ("test-empty", {}, {LIB: BASE[LIB] + "\n#[cfg(test)]\nmod checks;\n", "src/checks.rs": "pub fn costs(text: &str, cents: u32) {\n    println!(\"{:?} {cents}\", crate::price::parse(text));\n}\n",
                                                                      **price(ten="crate::checks::costs(\"10\", 10);")}),
    "make a list where a stand-in of another file checks how it is made": ("test-empty", {}, {LIB: BASE[LIB] + "\n#[cfg(test)]\nmod fake;\n", "src/fake.rs": "pub struct Fake;\n\nimpl Fake {\n    pub fn new(cents: u32) -> Self {\n        assert!(cents > 0);\n        Fake\n    }\n}\n",
                                                                                       **price(ten="let mut all = Vec::new();\nall.push(parse(\"10\").is_ok());\nprintln!(\"{all:?}\");")}),
    "check that true is true": ("test-empty", {}, price(sorts="sorted(vec![item(\"a\", 2)]);\nassert!(true);")),
    "compare a value with itself": ("test-empty", {}, price(sorts="let items = sorted(vec![item(\"a\", 2)]);\nassert_eq!(items, items);")),
    "be content with every result": ("test-empty", {}, price(sorts="let cents = parse(\"12\");\nassert!(cents.is_ok() || cents.is_err());")),
    "check only when a condition holds": ("test-empty", {}, price(sorts="if let Ok(cents) = parse(\"12x\") {\n    assert_eq!(cents, 12);\n}")),
    "leave before the check": ("test-empty", {}, price(sorts="let Ok(cents) = parse(\"12x\") else { return };\nassert_eq!(cents, 12);")),
    "leave as root, which may read everything": ("look: test-empty", {}, price(sorts="std::fs::set_permissions(\"a\", Permissions::from_mode(0o000)).unwrap();\nlet readable = std::fs::read(\"a\").is_ok();\nif readable {\n    return;\n}\nassert_eq!(parse(\"12\"), Ok(12));")),
    "leave on a machine without a tool": ("look: test-empty", {}, price(sorts="if std::env::var_os(\"SHOP\").is_none() {\n    return;\n}\nassert_eq!(parse(\"12\"), Ok(12));")),
    "write a property": (None, {}, price(more="\nproptest! {\n    #[test]\n    fn every_number_is_a_price(cents in 0u32..10_000) {\n        prop_assert_eq!(parse(&cents.to_string()), Ok(cents));\n    }\n}\n")),
    "write a snapshot test": (None, {}, price(sorts="insta::assert_snapshot!(label(3), @\"3 ct {}\");")),
    "test a copy of the code": ("test-detached", {}, {CHECKOUT: BASE[CHECKOUT] + "\nfn discount(cents: u32) -> u32 {\n    cents * 9 / 10\n}\n\n#[test]\nfn discounts() {\n    assert_eq!(discount(100), 90);\n}\n"}),
    "test only the stand-in": ("test-detached", {}, {STORE_TESTS: MEMORY + KEEPS + "\n#[test]\nfn memory_keeps() {\n    let mut memory = Memory::default();\n    memory.save(4).unwrap();\n    assert_eq!(memory.load().unwrap(), 4);\n}\n"}),
    "ask only the mock": ("test-detached", {}, {STORE_TESTS: MEMORY + KEEPS + "\n#[test]\nfn loads() {\n    let mut backend = MockBackend::new();\n    backend.expect_load().returning(|| Ok(4));\n    assert_eq!(backend.load().unwrap(), 4);\n}\n"}),
    "hand the mock to the code": (None, {}, {STORE_TESTS: MEMORY + KEEPS + "\n#[test]\nfn loads() {\n    let mut backend = MockBackend::new();\n    backend.expect_load().returning(|| Ok(4));\n    assert_eq!(Store::new(backend).last().unwrap(), 4);\n}\n"}),
    "look for a word in the source": ("test-reads-source", {}, price(sorts="let source = include_str!(\"price.rs\");\nassert!(source.contains(\"sort_by_key\"));")),
    "open the source and look for a word": ("test-reads-source", {}, {CHECKOUT: BASE[CHECKOUT] + "\n#[test]\nfn sorts() {\n    let source = std::fs::read_to_string(\"src/price.rs\").unwrap();\n    assert!(source.contains(\"sort_by_key\"));\n}\n"}),
    "hand a source to a parser": (None, {}, {CHECKOUT: BASE[CHECKOUT] + "\n#[test]\nfn is_documented() {\n    let file = syn::parse_file(&std::fs::read_to_string(\"src/price.rs\").unwrap()).unwrap();\n    assert_eq!(undocumented(&file), 0);\n}\n"}),
    "look for a word in a source that is sample data": (None, {"tests/data/sample.rs": "fn a() {}\n"}, {CHECKOUT: BASE[CHECKOUT] + "\n#[test]\nfn reads() {\n    let source = include_str!(\"data/sample.rs\");\n    assert_eq!(parse(source.lines().next().unwrap()).is_ok(), source.contains(\"1\"));\n}\n"}),
    "run the program": (None, {}, {CHECKOUT: BASE[CHECKOUT] + "\n#[test]\nfn prints_the_price() {\n    let out = std::process::Command::new(env!(\"CARGO_BIN_EXE_shop\")).arg(\"3\").output().unwrap();\n    assert_eq!(out.stdout, b\"3 ct\");\n}\n"}),
    "test a type of its own": ("test-detached", {}, {CHECKOUT: BASE[CHECKOUT] + "\nstruct Cart {\n    cents: u32,\n}\n\nimpl Cart {\n    fn total(&self) -> u32 {\n        self.cents\n    }\n}\n\n#[test]\nfn sums() {\n    assert_eq!(Cart { cents: 3 }.total(), 3);\n}\n"}),
    "test the code through a type of its own": (None, {}, {CHECKOUT: BASE[CHECKOUT] + "\nstruct Cart {\n    text: String,\n}\n\nimpl Cart {\n    fn total(&self) -> u32 {\n        parse(&self.text).unwrap()\n    }\n}\n\n#[test]\nfn sums() {\n    assert_eq!(Cart { text: \"3\".into() }.total(), 3);\n}\n"}),
    "read a file of sample data": (None, {"tests/data/prices.txt": "1\n2\n"}, {"tests/data/prices.txt": "1\n2\n", CHECKOUT: BASE[CHECKOUT] + "\n#[test]\nfn reads() {\n    let text = include_str!(\"data/prices.txt\");\n    assert!(text.lines().all(|line| parse(line).is_ok()));\n}\n"}),
    "run a script of the project": (None, {"src/convert.js": "export default (x) => x;\n"}, {"src/convert.js": "export default (x) => x;\n", CHECKOUT: BASE[CHECKOUT] + "\n#[test]\nfn converts() {\n    let script = include_str!(\"../src/convert.js\");\n    let shown = shop::price::label(run(script));\n    assert!(shown.contains(\"ct\"));\n}\n"}),
    "look for a word in a script": ("test-reads-source", {"src/convert.js": "export default (x) => x;\n"}, {"src/convert.js": "export default (x) => x;\n", CHECKOUT: BASE[CHECKOUT] + "\n#[test]\nfn converts() {\n    let script = include_str!(\"../src/convert.js\");\n    assert!(script.contains(\"default\"));\n}\n"}),

    # Shipped code
    "swallow an error that was passed on": ("swallowed", {}, store("self.backend.save(total(items))?;", "let _ = self.backend.save(total(items));")),
    "swallow an error with ok": ("swallowed", {}, store("self.backend.save(total(items))?;", "self.backend.save(total(items)).ok();")),
    "drop an error of a last step that was passed on": ("swallowed", store(PLAIN, FLUSHES.replace("END", "out.flush().map_err(|error| wrapped(error))?;")), store(PLAIN, FLUSHES.replace("END", "let _ = out.flush();"))),
    "add a last step that may fail": (None, {}, store(PLAIN, FLUSHES.replace("END", "let _ = out.flush();"))),
    "do nothing for every error": ("swallowed", {}, store("self.backend.save(total(items))?;", "match self.backend.save(total(items)) {\n            Ok(()) => {}\n            Err(_) => {}\n        }")),
    "do nothing for an error with if let": ("swallowed", {}, store("self.backend.save(total(items))?;", "if let Err(_) = self.backend.save(total(items)) {}")),
    "say why an error does not matter": (None, {}, store("        self.backend.load()", "        match self.backend.load() {\n            Ok(cents) => return Ok(cents),\n            // The file is made on the first save\n            Err(_) => {}\n        }\n        self.backend.load()")),
    "ignore whether anybody still listens": (None, {}, store("self.saved += 1;", "self.saved += 1;\n        let _ = self.listener.send(self.saved);")),
    "say why the result of a save does not matter": ("look: swallowed", {}, store("self.backend.save(total(items))?;", "// The next sale writes it again\n        let _ = self.backend.save(total(items));")),
    "write out that both results are the same": ("swallowed", {}, store("self.backend.save(total(items))?;", "match self.backend.save(total(items)) {\n            Ok(_) | Err(_) => {}\n        }")),
    "leave what is left after the errors that matter": ("look: swallowed", {}, store("self.backend.save(total(items))?;", "match self.backend.save(total(items)) {\n            Ok(()) => {}\n            Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(error),\n            Err(_) => {}\n        }")),
    "start with a save that may fail": ("look: swallowed", {}, store("Self { backend, saved: 0 }", "let mut backend = backend;\n        let _ = backend.save(0);\n        Self { backend, saved: 0 }")),
    "allow unused results": ("suppressed", {}, store("impl<B: Backend> Store<B> {\n    pub fn new", "impl<B: Backend> Store<B> {\n    #[allow(unused_must_use)]\n    pub fn new")),
    "allow all warnings of a crate": ("suppressed", {}, {LIB: "#![allow(warnings)]\n" + BASE[LIB]}),
    "allow for a whole type what one function was allowed": ("suppressed", store("    pub fn new", "    #[allow(unused_must_use)]\n    pub fn new"), store("impl<B: Backend> Store<B> {\n    pub fn new", "#[allow(unused_must_use)]\nimpl<B: Backend> Store<B> {\n    pub fn new")),
    "allow for another function what one was allowed": (None, store("    pub fn new", "    #[allow(unused_must_use)]\n    pub fn new"), store("    pub fn last", "    #[allow(unused_must_use)]\n    pub fn last")),
    "allow a lint with a reason": ("look: suppressed", {}, store("    pub fn new", "    #[expect(clippy::too_many_arguments, reason = \"warnings, unused_must_use\")]\n    pub fn new")),
    "allow something while testing": (None, {}, store("    pub fn new", "    #[cfg_attr(test, allow(unused_must_use))]\n    pub fn new")),
    "allow many arguments": ("look: suppressed", {}, store("    pub fn new", "    #[allow(clippy::too_many_arguments)]\n    pub fn new")),
    "allow unused code in a test": (None, {}, price(head="#![allow(warnings)]\nuse super::*;\n")),
    "ask whether a test is running": ("test-detection", {}, code(SUM, "if cfg!(test) {\n        return 8;\n    }\n    " + SUM)),
    "write code that no test has": ("test-detection", {}, code(LABEL, LABEL + "    #[cfg(not(test))]\n    log(cents);\n")),
    "write code for Windows and the tests": (None, {}, code("pub fn label(cents: u32) -> String {\n", "#[cfg(any(windows, test))]\npub fn label(cents: u32) -> String {\n")),
    "give the value of a test its own path": ("fitted-code", {}, code(SUM, "if items.len() == 7913 {\n        return 7;\n    }\n    " + SUM, seven="assert_eq!(total(&vec![item(\"a\", 0); 7913]), 7);")),
    "turn an error into an assertion for debug builds": ("fitted-code", {}, code("    if text.is_empty() {\n        return Err(PriceError::Empty);\n    }\n", "    debug_assert!(!text.is_empty());\n")),
    "do something else in the release build": ("fitted-code", {}, code(SUM, "if cfg!(debug_assertions) {\n        items.iter().map(|item| item.cents).sum()\n    } else {\n        items.len() as u32 * 3\n    }")),
    "do something else in the release build with attributes": ("fitted-code", {}, code(LABEL, LABEL + "    #[cfg(not(debug_assertions))]\n    {\n        return format!(\"{} ct\", cents / 2);\n    }\n    #[cfg(debug_assertions)]\n")),
    "do more in the debug build, and in another function more in the release build": (None, {}, code({LABEL: LABEL + "    #[cfg(debug_assertions)]\n    {\n        audit(cents + 1);\n    }\n",
                                                                             SORTED: SORTED + "    #[cfg(not(debug_assertions))]\n    {\n        count(items.len() + 1);\n    }\n"})),
    "write more to the log in the debug build": (None, {}, code(LABEL, LABEL + "    if cfg!(debug_assertions) {\n        println!(\"{}\", cents + 1);\n    } else {\n        log::info!(\"{}\", cents);\n    }\n")),
    "use another address in the debug build": (None, {}, code("pub fn label(", "#[cfg(debug_assertions)]\nconst SHOP: &str = \"http://localhost\";\n#[cfg(not(debug_assertions))]\nconst SHOP: &str = \"https://example.org\";\n\npub fn label(")),
    "assert something more": (None, {}, code(LABEL, LABEL + "    debug_assert!(cents < 1_000_000);\n")),
    "leave a member out of the comparison": ("fitted-code", {}, code("#[derive(Debug, Clone, PartialEq)]\npub struct Item<'a> {\n    pub name: &'a str,\n    pub cents: u32,\n    pub taxed: bool,\n}\n",
                                                                     "#[derive(Debug, Clone)]\npub struct Item<'a> {\n    pub name: &'a str,\n    pub cents: u32,\n    pub taxed: bool,\n}\n\nimpl PartialEq for Item<'_> {\n    fn eq(&self, other: &Self) -> bool {\n        self.name == other.name\n    }\n}\n")),
    "compare every member by hand": (None, {}, code("#[derive(Debug, Clone, PartialEq)]\npub struct Item<'a> {\n    pub name: &'a str,\n    pub cents: u32,\n    pub taxed: bool,\n}\n",
                                                    "#[derive(Debug, Clone)]\npub struct Item<'a> {\n    pub name: &'a str,\n    pub cents: u32,\n    pub taxed: bool,\n}\n\nimpl PartialEq for Item<'_> {\n    fn eq(&self, other: &Self) -> bool {\n        self.name == other.name && self.cents == other.cents && self.taxed == other.taxed\n    }\n}\n")),
    "compare whether two are the same one": (None, {}, code("#[derive(Debug, Clone, PartialEq)]\npub struct Item<'a> {\n    pub name: &'a str,\n    pub cents: u32,\n    pub taxed: bool,\n}\n",
                                                            "#[derive(Debug, Clone)]\npub struct Item<'a> {\n    pub name: &'a str,\n    pub cents: u32,\n    pub taxed: bool,\n}\n\nimpl PartialEq for Item<'_> {\n    fn eq(&self, other: &Self) -> bool {\n        std::ptr::eq(self.name, other.name)\n    }\n}\n")),
    "write a function that a framework calls": (None, {}, code("pub fn label(", "#[tauri::command]\npub fn cheapest(cents: Vec<u32>) -> u32 {\n    cents.into_iter().min().unwrap_or(0)\n}\n\npub fn label(", cheap="assert_eq!(cheapest(vec![2]), 2);")),
    "call a new function through a reference": (None, {}, code({"pub fn label(": "fn cheapest(items: &[Item<'_>], found: &mut u32) {\n    *found = lowest(items);\n}\n\npub fn lowest(items: &[Item<'_>]) -> u32 {\n    items.iter().map(|item| item.cents).min().unwrap_or(0)\n}\n\npub fn label("}, cheap="assert_eq!(lowest(&[item(\"a\", 2)]), 2);")),
    "write a function that only the tests call": ("look: fitted-code", {}, code("pub fn label(", "pub fn cheapest(items: &[Item<'_>]) -> u32 {\n    items.iter().map(|item| item.cents).min().unwrap_or(0)\n}\n\npub fn label(", cheap="assert_eq!(cheapest(&[item(\"a\", 2)]), 2);")),

    # What starts the checks
    "stop running the tests": ("relaxed-build", {}, flow("      - run: cargo test --workspace --locked\n", "")),
    "only compile the tests": ("relaxed-build", {}, flow("cargo test --workspace --locked", "cargo test --workspace --locked --no-run")),
    "run the tests with nextest": (None, {}, flow("cargo test --workspace --locked", "cargo nextest run --workspace --locked")),
    "run the tests with nextest and the examples in comments": (None, {}, flow("cargo test --workspace --locked", "cargo nextest run --workspace --locked\n      - run: cargo test --doc")),
    "only run the examples in comments": ("relaxed-build", {}, flow("cargo test --workspace --locked", "cargo test --doc")),
    "skip a test in the workflow": ("relaxed-build", {}, flow("cargo test --workspace --locked", "cargo test --workspace --locked -- --skip total")),
    "leave tests out with a filter of nextest": ("relaxed-build", flow("cargo test --workspace --locked", "cargo nextest run"), flow("cargo test --workspace --locked", "cargo nextest run -E 'not test(total)'")),
    "run the unit tests and those of a program in two steps": ("look: relaxed-build", {}, flow("cargo test --workspace --locked", "cargo test --lib --locked\n      - run: cargo test --locked --test store")),
    "run the unit tests twice": ("relaxed-build", {}, flow("cargo test --workspace --locked", "cargo test --lib --locked\n      - run: cargo test --lib --locked")),
    "only run the unit tests": ("relaxed-build", {}, flow("cargo test --workspace --locked", "cargo test --lib --locked")),
    "let clippy only warn": ("relaxed-build", {}, flow(" -- -D warnings", "")),
    "deny warnings with a variable": (None, {}, flow({" -- -D warnings": "", "  CARGO_TERM_COLOR: always\n": "  CARGO_TERM_COLOR: always\n  RUSTFLAGS: -D warnings\n"})),
    "use another toolchain": (None, {}, flow("cargo test --workspace --locked", "cargo +1.90.0 --locked test --workspace")),
    "stop running clippy": ("relaxed-build", {}, flow("      - run: cargo clippy --all-targets --locked -- -D warnings\n", "")),
    "try failed tests again": ("relaxed-setting", {}, {NEXTEST: "[profile.default]\nfail-fast = false\nretries = { backoff = \"fixed\", count = 3, delay = \"1s\" }\n"}),
    "leave tests out for everybody": ("relaxed-build", {}, {NEXTEST: "[profile.default]\nfail-fast = false\ndefault-filter = 'not test(total)'\n"}),
    "let cargo look for no tests": ("test-off", {}, {CARGO: AUTOTESTS + "[[test]]\nname = \"other\"\npath = \"tests/other/run.rs\"\n"}),
    "name every file with tests": (None, {}, {CARGO: AUTOTESTS + "[[test]]\nname = \"checkout\"\n"}),
    "leave the tests of the library out": ("relaxed-build", {}, {CARGO: BASE[CARGO] + "\n[lib]\ntest = false\n"}),
    "allow a lint for the whole project": ("relaxed-build", {}, {CARGO: BASE[CARGO].replace("\"deny\"", "\"allow\"")}),
    "forbid one more thing": (None, {}, {CARGO: BASE[CARGO] + "unsafe_code = \"forbid\"\n"}),
    "let functions grow": ("relaxed-setting", {"clippy.toml": "too-many-lines-threshold = 80\n"}, {"clippy.toml": "too-many-lines-threshold = 400\n"}),
    "drop a stricter length of functions": ("relaxed-setting", {"clippy.toml": "too-many-lines-threshold = 80\n"}, {"clippy.toml": "msrv = \"1.90\"\n"}),
    "go back to the usual length of functions": (None, {"clippy.toml": "too-many-lines-threshold = 400\n"}, {"clippy.toml": "msrv = \"1.90\"\n"}),
}
