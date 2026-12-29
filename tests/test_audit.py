from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest

from neriguard import audit, cli

from .repo import Repo
from .worthless_cases import BASE, HEAD, KOTLIN_TEST, PY, kotlin, python


EMPTY = kotlin("assertEquals(3, 3)", name="nothing")
FILES = {**BASE, PY: python("assert total([1, 2]) == 3"), KOTLIN_TEST: EMPTY, "app/src/test/java/shop/OtherTest.kt": HEAD + "class OtherTest {\n    @Ignore\n    @Test\n    fun off() {\n        assertEquals(1, 1)\n    }\n}\n"}


class AuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(FILES, {})
        cls.addClassCleanup(cls.repo.directory.cleanup)

    def test_every_test_of_the_commit_is_looked_at(self):
        for jobs in (1, 2):
            with self.subTest(jobs):
                count, findings = audit.audit(self.repo.root, self.repo.base, jobs=jobs)
                self.assertEqual(3, count)
                self.assertEqual([("test-empty", KOTLIN_TEST, True)], [(one.rule, one.path, one.decide) for one in findings])

    def test_rust_tests_beside_the_code_are_looked_at_as_well(self):
        code = "pub fn price() -> u32 {\n    3\n}\n"
        beside = "\n#[cfg(test)]\nmod tests {\n    use super::*;\n\n    #[test]\n    fn costs() {\n        assert_eq!(price(), 3);\n    }\n\n    #[test]\n    fn nothing() {\n        assert_eq!(3, 3);\n    }\n}\n"
        repo = Repo({"Cargo.toml": "[package]\nname = \"shop\"\n", "src/lib.rs": "pub mod price;\n", "src/price.rs": code + beside, "tests/price.rs": "#[test]\nfn costs() {\n    assert_eq!(shop::price::price(), 3);\n}\n"}, {})
        self.addCleanup(repo.directory.cleanup)
        for jobs in (1, 2):
            with self.subTest(jobs):
                count, findings = audit.audit(repo.root, repo.base, jobs=jobs)
                self.assertEqual((3, [("test-empty", "src/price.rs", 15, True)]), (count, [(one.rule, one.path, one.line, one.decide) for one in findings]))

    def test_the_command_only_fails_when_asked_to(self):
        file = Path(self.repo.root) / "audit.json"
        for more, code in (([], 0), (["--fail"], 1)):
            with self.subTest(code), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(code, cli.main(["audit", "--root", str(self.repo.root), "--head", self.repo.base, "--jobs", "1", "--json", str(file), *more]))
            self.assertIn("3 tests, 1 of them check nothing", output.getvalue())
            self.assertEqual([KOTLIN_TEST], [one["path"] for one in json.loads(file.read_text(encoding="utf-8"))["findings"]])


if __name__ == "__main__":
    unittest.main()
