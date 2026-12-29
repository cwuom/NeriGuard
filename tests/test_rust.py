"""What the reader of Rust makes of sources that are easy to misread."""

import unittest

from neriguard import rust
from neriguard.config import Config
from neriguard.testsuite import cases


SOURCE = r'''#![allow(dead_code)]
/* a /* nested " */ comment 'x */
pub struct Price<'a> { name: &'a str, #[cfg(test)] calls: HashMap<String, Vec<u8>>, cents: u32 }
#[cfg(any(windows, test))]
pub(crate) fn both() {}
#[cfg(not(test))]
fn real() -> u8 { b'"' }
#[cfg(test)]
fn real() -> u8 { 1 }
impl<'a> Price<'a> {
    pub fn text(&self) -> String { format!("{} {{", r#"a "quoted" }"#) }
    #[cfg(test)]
    pub(super) fn calls(&self) -> usize { self.calls.len() }
    fn other(&self) -> char { match self.cents { 1 => '{', #[cfg(test)] 2 => { 'b' } 3 => '\'', _ => '\u{1F600}' } }
}
#[cfg(test)] mod helpers;
#[cfg(all(test, unix))]
#[path = "price_tests.rs"]
mod tests;
mod shipped;
static NAME: &'static str = "multi
line { \" string";
#[tokio::test]
async fn outside() { assert!(true) }
#[cfg(test)]
mod inline {
    #[test] fn one() { assert_eq!(real(), 1); }
}
fn after() {}
'''
ONLY_TESTS = ("calls: HashMap", "{ 1 }", "self.calls.len()", "2 =>", "mod helpers", "price_tests.rs", "mod tests", "async fn outside", "fn one")
SHIPS = ("nested", "cents: u32", "fn both", "b'\"'", "a \"quoted\" }", "3 => '\\''", "mod shipped", "\" string", "fn after")

TESTS = r'''
#[test]
fn many() { assert_eq!(price(1), 2); assert!(x.is_some()); assert!(v.len() > 3, "x > {}", 3); assert!((a - b).abs() < 0.1); assert!(matches!(r, Err(_))); assert!(matches!(r, Err(E::X))); }
#[test]
fn unwraps() { let x = f().unwrap(); }
#[test]
fn nothing() { f(); }
#[test]
fn result() -> Result<(), Box<dyn Error>> { let x = f()?; Ok(()) }
#[tokio::test(flavor = "multi_thread")]
#[ignore = "slow"]
async fn off() { assert!(done()); }
#[cfg(target_os = "macos")]
#[test]
fn mac() { assert!(f()); }
#[cfg(any())]
#[test]
fn never() { assert!(f()); }
#[cfg(not(any(miri, doctest)))]
#[test]
fn always() { assert!(f()); }
#[rstest]
#[case(1, 2)]
#[case::two(2, 3)]
#[ignore]
#[case(3, 4)]
fn rows(#[case] a: u32, #[case] b: u32, #[values(1, 2, 3)] c: u32) { assert_eq!(a + 1, b); }
#[test_case(1 => 2)]
#[test_case(2 => 3 ; "two")]
fn returns(x: u32) -> u32 { x + 1 }
#[test]
#[should_panic(expected = "too small")]
fn panics() { price(-1); }
#[test]
#[should_panic]
fn own_check() { assert_eq!(price(1), 3); }
#[test]
fn by_hand() { if price(1) != 2 { panic!("no"); } }
#[test]
fn perhaps() { if let Some(x) = f() { assert_eq!(x, 1); } }
#[test]
fn leaves() { let Some(x) = f() else { return; }; assert_eq!(x, 1); }
#[test]
fn table() { for (a, b) in [(1, 2), (2, 3), (3, 4)] { assert_eq!(price(a), b); } for c in CASES.iter() { looks(c) } }
const CASES: &[(u32, &str)] = &[(1, "a"), (2, "b")];
fn looks(c: &(u32, &str)) { assert_eq!(name(c.0), c.1); }
#[test]
fn unheard() { std::thread::spawn(move || { assert_eq!(1, f()); }); }
#[test]
fn heard() { std::thread::spawn(move || { assert_eq!(1, f()); }).join().unwrap(); }
proptest! { #[test] fn property(a in 0..10u32) { prop_assume!(a > 1); prop_assert_eq!(f(a), a); } }
mod inner { mod deep { #[test] fn scoped() { let Some(x) = f() else { panic!("none") }; looks(x); } } }
'''


class RustTest(unittest.TestCase):
    def test_a_source_falls_into_what_ships_and_what_tests_it(self):
        ships, tests = rust.split(SOURCE)
        for text in ONLY_TESTS:
            with self.subTest(text):
                self.assertEqual((False, True), (text in ships, text in tests))
        for text in SHIPS:
            with self.subTest(text):
                self.assertEqual((True, False), (text in ships, text in tests))
        # Every character stands in one of them, where it stood before
        self.assertEqual(SOURCE, "".join(one if one != " " else other for one, other in zip(ships, tests, strict=True)))

    def test_a_file_that_is_a_test_as_a_whole_ships_nothing(self):
        ships, tests = rust.split("#![cfg(test)]\nfn help() {}\n")
        self.assertEqual(("", "#![cfg(test)]\nfn help() {}\n"), (ships.strip(), tests))
        self.assertEqual(("fn a() {}\n", ""), rust.split("fn a() {}\n"))

    def test_the_mask_keeps_code_and_every_place(self):
        masked = rust.mask(SOURCE)
        self.assertEqual([len(line) for line in SOURCE.split("\n")], [len(line) for line in masked.split("\n")])
        self.assertIn("Price<'a> { name: &'a str", masked)
        for text in ("nested", "quoted", "1F600", "string"):
            with self.subTest(text):
                self.assertNotIn(text, masked)
        # A text or comment without an end hides the rest, and nothing breaks
        self.assertEqual("a   ", rust.mask("a /*"))
        self.assertEqual('a "_', rust.mask('a "b'))

    def test_modules_and_names(self):
        self.assertEqual({"helpers", "price_tests", "shipped"}, set(rust.modules(SOURCE)))
        ships, tests = map(rust.declared, rust.split(SOURCE))
        self.assertEqual({"Price", "both", "real", "text", "other", "NAME", "after", "shipped"}, set(ships))
        self.assertEqual({"real", "calls", "helpers", "tests", "outside", "inline", "one"}, set(tests))

    def test_a_predicate_holds_for_the_program_that_ships_or_not(self):
        for predicate, expected in (("test", False), ("any()", False), ("all()", True), ("not(test)", True), ('all(test, feature = "x")', False), ('any(test, feature = "x")', None),
                                    ("not(any(test, windows))", None), ("not(all(test, windows))", True), ('feature = "test"', None), ("loom", False)):
            with self.subTest(predicate):
                self.assertIs(expected, rust.holds(predicate, rust.SHIPPED))

    def test_a_file_has_a_name_for_its_code_and_one_for_its_tests(self):
        config, name = Config(), rust.tests_of("src/price.rs")
        self.assertEqual("src/price.rs", rust.file_of(name))
        self.assertEqual("src/a.rs/b.rs", rust.file_of("src/a.rs/b.rs"))
        self.assertEqual([True, False, False, True], [config.is_product("src/price.rs"), config.is_product(name), config.is_test("src/price.rs"), config.is_test(name)])
        for path, product, test in (("src/store/tests.rs", False, True), ("tests/shop.rs", False, True), ("src/price_test.rs", False, True), ("src/contest.rs", True, False),
                                    ("benches/speed.rs", False, False), ("crates/shop/examples/use.rs", False, False), ("src/examples/mod.rs", True, False), ("build.rs", False, False)):
            with self.subTest(path):
                self.assertEqual((product, test), (config.is_product(path), config.is_test(path)))

    def test_every_kind_of_test_is_read(self):
        read = {case.name: case for case in cases("tests/a.rs", TESTS)}
        for name, checks, exact, loose in (("many", 6, 3, 3), ("unwraps", 1, 0, 1), ("nothing", 0, 0, 0), ("result", 1, 0, 1), ("returns", 1, 1, 0), ("panics", 1, 1, 0), ("by_hand", 1, 0, 0),
                                           ("table", 2, 2, 0), ("property", 1, 1, 0), ("scoped", 1, 1, 0)):
            with self.subTest(name):
                self.assertEqual((checks, checks, exact, loose), (read[name].checks, read[name].sure, read[name].exact, read[name].loose))
        off = {name: case.off for name, case in read.items() if case.off}
        self.assertEqual({"off": "ignore", "mac": 'only runs with cfg(target_os = "macos")', "never": "never runs with cfg(any())"}, off)
        self.assertEqual([(9, 1), (2, 0), (5, 0)], [(read[name].rows, read[name].rows_off) for name in ("rows", "returns", "table")])
        self.assertEqual([("perhaps", 0), ("leaves", 1)], [(name, read[name].sure) for name in ("perhaps", "leaves")])
        self.assertEqual({"leaves"}, {name for name, case in read.items() if case.total("leaves")})
        self.assertEqual({"own_check", "unheard"}, {name for name, case in read.items() if case.total("caught")})
        self.assertEqual("inner.deep", read["scoped"].scope)


if __name__ == "__main__":
    unittest.main()
