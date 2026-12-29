"""What the reader of Rust makes of sources that are easy to misread."""

import unittest

from neriguard import rust
from neriguard.config import Config
from neriguard.rust_tests import cut_short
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

    def test_who_declares_a_file(self):
        self.assertEqual((["src/mod.rs", "src/lib.rs", "src/main.rs", "src.rs"], "price"), rust.parents("src/price.rs"))
        self.assertEqual((["src/store/mod.rs", "src/store/lib.rs", "src/store/main.rs", "src/store.rs"], "tests"), rust.parents("src/store/tests/mod.rs"))
        self.assertEqual((["mod.rs", "lib.rs", "main.rs"], "price"), rust.parents("price.rs"))
        self.assertEqual(([], "lib"), rust.parents("src/lib.rs"))
        self.assertEqual({"src/tests.rs", "src/tests/mod.rs", "src/store/tests.rs", "src/store/tests/mod.rs"}, set(rust.places_of_module("src/store.rs", "tests")))
        self.assertIn("store/tests.rs", rust.places_of_module("store.rs", "tests"))

    def test_the_declarations_of_a_source(self):
        source = """use a::{b, c};
pub mod inside { fn one() {} #[test] fn two() { let x = 1; } }
impl<T: Into<String>> fmt::Display for Price<T> { fn fmt(&self) {} }
impl Price<u8> { fn new() {} }
pub fn many<A, B>(a: A) -> Vec<B> where B: Clone { fn local() {} }
extern "C" { fn far(); }
trait Backend { fn save(&self); fn twice(&self) { self.save() } }
type Name = String;"""
        self.assertEqual([("one",), ("two",), ("Price",), ("Price",), ("many",), ("far",), ("Backend", "save", "twice"), ("Name",)], [names for names, *_ in rust.items(rust.mask(source))])
        self.assertEqual({"inside": "", "Backend": "interface", "save": "interface", "twice": "", "Name": "", "far": "", "many": "", "fmt": "", "new": "", "one": "", "two": ""}, rust.declared(source))

    def test_where_something_ends_that_only_tests_have(self):
        for source, ships in (
                ("struct A { #[cfg(test)] a: Map<u8, u8>, b: u8 }", "struct A { b: u8 }"),
                ("fn a() { #[cfg(test)] { note(); } go(); }", "fn a() { go(); }"),
                ("fn a() { #[cfg(test)] let x = if y { 1 } else { 2 }; go(); }", "fn a() { go(); }"),
                ("match a { #[cfg(test)] A => { one() }, B => two(), }", "match a { B => two(), }"),
                ("match a { #[cfg(test)] A => one(1, 2), B => two(), }", "match a { B => two(), }"),
                ("f(1, #[cfg(test)] 2); g();", "f(1, ); g();"),
                ("#[cfg(test)] pub fn a() -> [u8; 2] { [1, 2] } fn b() {}", "fn b() {}"),
                ("#[cfg(test)] use a::{b, c}; fn b() {}", "fn b() {}"),
                ("#[cfg(test)] #[derive(Debug)] struct A(u8, u8); struct B;", "struct B;"),
                ("#[bench] fn a(b: &mut Bencher) { b.iter(|| 1); } fn b() {}", "fn b() {}"),
                ("mod a { #![cfg(test)] fn b() {} } fn c() {}", "mod a { #![cfg(test)] fn b() {} } fn c() {}")):
            with self.subTest(source):
                self.assertEqual(ships, " ".join(rust.split(source)[0].split()))

    def test_how_much_a_check_says(self):
        for source, expected in {
                # (checks, those that always run, comparisons with one value, checks that many values pass)
                "assert_ne!(f(), 1);": (1, 1, 0, 1), "assert!(f() == 1);": (1, 1, 1, 0), "assert!(f() > 1);": (1, 1, 0, 1), "assert!(f() == 1 || g());": (1, 1, 0, 1), "assert!(f(1 == 2));": (1, 1, 0, 0),
                "assert!(x.is_none());": (1, 1, 1, 0), "assert!(x.is_ok());": (1, 1, 0, 1), "assert!(!x.is_empty());": (1, 1, 0, 1), "assert!(x.is_empty());": (1, 1, 1, 0),
                "assert!(start.elapsed() < limit);": (1, 1, 0, 0), "assert!((a - b).abs() < 0.1);": (1, 1, 1, 0),
                "assert_matches!(f(), Ok(3));": (1, 1, 1, 0), "assert_matches!(f(), Ok(_));": (1, 1, 0, 1), "assert!(matches!(f(), Err(E::A | E::B)));": (1, 1, 1, 0), "assert!(!matches!(f(), Ok(3)));": (1, 1, 0, 1),
                "assert_err!(f());": (1, 1, 0, 1), "assert_json_snapshot!(f());": (1, 1, 1, 0), "assert_something!(f());": (1, 1, 0, 0),
                "assert_same_eq(f(), 1);": (1, 1, 1, 0), "assert_done(f());": (1, 1, 0, 0), "server.assert();": (1, 1, 0, 0), "mock.expect_save().times(1);": (1, 1, 0, 0), "page.assert_text_eq(\"a\");": (1, 1, 1, 0),
                # Without anything else a test still fails when one of these does
                "f().unwrap();": (1, 1, 0, 1), "f().expect_err(\"no\");": (1, 1, 0, 1), "verify_total(f());": (1, 1, 0, 1), "let _ = verify_total(f());": (0, 0, 0, 0), "f().unwrap(); assert!(g());": (1, 1, 0, 0),
                "let Some(x) = f() else { panic!() };": (1, 1, 0, 1), "f().unwrap_or_else(|e| panic!(\"{e}\"));": (1, 1, 0, 1), "if f() { g() } else { panic!() }": (1, 1, 0, 0),
                "match f() { Ok(x) => assert_eq!(x, 1), Err(e) => panic!(\"{e}\") }": (2, 2, 1, 0), "match f() { A => { assert_eq!(x, 1); }, B => {} }": (1, 0, 1, 0), "match f() { A => g(1, 2), B => { assert!(h()) } }": (1, 0, 0, 0),
                "match f() { A => assert!(g()), B => assert!(h()) }": (2, 1, 0, 0), "if a { assert!(b) } else if c { assert!(d) } else { assert!(e) }": (3, 1, 0, 0), "if a { assert!(b) } else if c { assert!(d) }": (2, 0, 0, 0),
                "if a { assert!(b) } else { assert!(c) }": (2, 1, 0, 0), "if [1].len() == f(2) { assert!(b) }": (1, 0, 0, 0)}.items():
            with self.subTest(source):
                case, = cases("tests/a.rs", f"#[test]\nfn a() {{ {source} }}\n")
                self.assertEqual(expected, (case.checks, case.sure, case.exact, case.loose))

    def test_what_a_signature_says(self):
        for source, checks, exact in (("#[test] fn a() -> TestResult { f() }", 1, 0), ("#[test] fn a() -> Result<(), E> { f(); Ok(()) }", 0, 0), ("#[test] fn a() -> io::Result<()> { f() }", 1, 0),
                                      ("quickcheck! { fn a(x: u8) -> bool { f(x) } }", 1, 0), ("#[quickcheck] fn a(x: u8) -> bool { f(x) }", 1, 0),
                                      ("#[test_case(1, 2 => 3)] fn a(x: u8, y: u8) -> u8 { f(x, y) }", 1, 1), ("#[test_case(1)] fn a(x: u8) { f(x); }", 0, 0),
                                      ("#[test] #[should_panic(expected = \"small\")] fn a() { f(); }", 1, 1), ("#[test] #[should_panic = \"small\"] fn a() { f(); }", 1, 1), ("#[test] #[should_panic] fn a() { f(); }", 1, 0)):
            with self.subTest(source):
                case, = cases("tests/a.rs", source)
                self.assertEqual((checks, exact), (case.checks, case.exact))

    def test_failures_that_nobody_hears_of(self):
        for source, caught in {
                "tokio::spawn(async move { assert!(f()); });": 1, "let _ = tokio::spawn(async move { assert!(f()); }).await;": 1, "let _task = tokio::spawn(looks(f()));": 1, "let _ = catch_unwind(|| assert!(f()));": 1,
                "catch_unwind(|| assert!(f())).ok();": 1, "tokio::spawn(async move { f(); });": 0, "let task = tokio::spawn(async move { assert!(f()); }); task.await.unwrap();": 0,
                "tokio::spawn(async move { assert!(f()); }).await?;": 0, "catch_unwind(|| assert!(f())).unwrap();": 0, "let _ = says(f());": 1, "says(f())?;": 0, "let _ = looks(f());": 0, "let _ = starts(f());": 0}.items():
            with self.subTest(source):
                case, = cases("tests/a.rs", f"#[test]\nfn a() -> R {{ {source} }}\nfn looks(x: bool) {{ assert!(x); }}\nfn says(x: bool) -> R {{ if !x {{ return Err(1); }} Ok(()) }}\nfn starts(x: bool) -> R {{ go(x) }}\n")
                self.assertEqual(caught, case.total("caught"))

    def test_comparisons_that_end_with_the_shorter_list(self):
        for source, count in (("for (a, b) in x.iter().zip(y) { assert_eq!(a, b); }", 1), ("assert!(x.iter().zip(y).all(|(a, b)| a == b));", 1), ("x.iter().zip(y).for_each(|(a, b)| assert_eq!(a, b));", 1),
                              ("for (a, b) in x.iter().zip(y) { assert_eq!(a, b); } assert_eq!(x.len(), y.len());", 0), ("for (a, b) in x.iter().zip(y) { go(a, b); } assert!(z);", 0), ("for (n, a) in (0..).zip(x) { assert_eq!(a, n); }", 0)):
            with self.subTest(source):
                self.assertEqual(count, cut_short(rust.mask(source)))

    def test_the_rows_of_a_test(self):
        for source, rows in (
                ("#[test] fn a() { for x in [1, 2, 3] { assert!(f(x)); } }", 3), ("#[test] fn a() { for x in vec![1, 2] { assert!(f(x)); } }", 2), ("#[test] fn a() { let all = [1, 2]; for x in &all { assert!(f(x)); } }", 2),
                ("const ALL: &[u8] = &[1, 2]; #[test] fn a() { for x in ALL { assert!(f(x)); } }", 2), ("#[test] fn a() { for x in [0; 16] { assert!(f(x)); } }", None), ("#[test] fn a() { for x in files() { assert!(f(x)); } }", None),
                ("#[test] fn a() { for x in [1, 2] { f(x); } assert!(g()); }", None), ("#[test] fn a() { for x in [1, 2] { assert!(f(x)); } for y in [3] { assert!(f(y)); } }", 3),
                ("#[rstest] fn a(#[values(1, 2)] x: u8, #[values(1, 2, 3)] y: u8) { assert!(f(x, y)); }", 6), ("#[rstest] fn a(#[files(\"data/*.txt\")] x: PathBuf) { assert!(f(x)); }", None),
                ("#[test_case(1 => 1)] #[test_case(2 => 2)] fn a(x: u8) -> u8 { f(x) }", 2)):
            with self.subTest(source):
                case, = cases("tests/a.rs", source)
                self.assertEqual(rows, case.rows)
        case, = cases("tests/a.rs", "#[test_case(1 => ignore 2)] #[test_case(2 => 2)] fn a(x: u8) -> u8 { f(x) }")
        self.assertEqual((2, 1), (case.rows, case.rows_off))

    def test_what_keeps_a_test_from_running(self):
        for source, off in (("mod m { #[test] #[ignore] fn a() {} }", "ignore"), ("#[cfg(feature = \"slow\")] mod m { mod n { #[test] fn a() {} } }", 'only runs with cfg(feature = "slow")'),
                            ("#![cfg(unix)] #[test] fn a() {}", "only runs with cfg(unix)"), ("mod m { #![cfg(unix)] } #[test] fn a() {}", ""), ("#[cfg_attr(windows, ignore)] #[test] fn a() {}", "only runs without cfg(windows)"),
                            ("#[cfg_attr(miri, ignore)] #[test] fn a() {}", ""), ("#[cfg_attr(test, ignore)] #[test] fn a() {}", "ignore"), ("#[cfg(test)] mod m { #[test] fn a() {} }", "")):
            with self.subTest(source):
                case, = cases("tests/a.rs", source)
                self.assertEqual(off, case.off)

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
