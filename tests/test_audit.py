from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from neriguard import audit, cli
from neriguard.gitrepo import Reader

from .repo import Repo
from .review_cases import CONFTEST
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

    def test_a_migration_that_room_validates_is_checked(self):
        call = 'helper.runMigrationsAndValidate("shop.db", 2, true, MIGRATION_1_2)'
        for said, expected in ((call, []), (call.replace("AndValidate", ""), ["test-empty"])):
            with self.subTest(said):
                repo = Repo({**BASE, "app/src/main/java/shop/Migrations.kt": "package shop\n\nval MIGRATION_1_2 = object : Migration(1, 2) {}\n", KOTLIN_TEST: HEAD + f"class CartTest {{\n    @Test\n    fun migrates() {{\n        {said}\n    }}\n}}\n"}, {})
                self.addCleanup(repo.directory.cleanup)
                self.assertEqual(expected, [one.rule for one in audit.audit(repo.root, repo.base, jobs=1)[1]])

    def test_rust_tests_beside_the_code_are_looked_at_as_well(self):
        code = "pub fn price() -> u32 {\n    3\n}\n"
        beside = "\n#[cfg(test)]\nmod tests {\n    use super::*;\n\n    #[test]\n    fn costs() {\n        assert_eq!(price(), 3);\n    }\n\n    #[test]\n    fn nothing() {\n        assert_eq!(3, 3);\n    }\n}\n"
        repo = Repo({"Cargo.toml": "[package]\nname = \"shop\"\n", "src/lib.rs": "pub mod price;\n", "src/price.rs": code + beside, "tests/price.rs": "#[test]\nfn costs() {\n    assert_eq!(shop::price::price(), 3);\n}\n"}, {})
        self.addCleanup(repo.directory.cleanup)
        for jobs in (1, 2):
            with self.subTest(jobs):
                count, findings = audit.audit(repo.root, repo.base, jobs=jobs)
                self.assertEqual((3, [("test-empty", "src/price.rs", 15, True)]), (count, [(one.rule, one.path, one.line, one.decide) for one in findings]))

    def test_every_process_has_its_own_git(self):
        """The code is read before the processes start. With one git for all of them each would get the answers for the others."""
        files = {**FILES, "src/lib.rs": "// fun total(): Int\npub fn total() -> u32 {\n    3\n}\n", "neriguard.toml": "[rules]\n", **{f"tests/test_{number}.py": python(f"assert total([1, {number}]) == {number + 1}") for number in range(30)}}
        repo = Repo(files, {})
        self.addCleanup(repo.directory.cleanup)
        shared = []
        with patch.object(audit, "ProcessPoolExecutor", lambda *arguments: shared.append([one for one in Reader.RUNNING if one.process]) or ProcessPoolExecutor(*arguments)):
            count, findings = audit.audit(repo.root, repo.base, jobs=4)
        self.assertEqual([[]], shared)
        self.assertEqual((33, [("test-empty", KOTLIN_TEST)]), (count, [(one.rule, one.path) for one in findings]))

    def test_the_command_only_fails_when_asked_to(self):
        file = Path(self.repo.root) / "audit.json"
        for more, code in (([], 0), (["--fail"], 1)):
            with self.subTest(code), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(code, cli.main(["audit", "--root", str(self.repo.root), "--head", self.repo.base, "--jobs", "1", "--json", str(file), *more]))
            self.assertIn("3 tests, 1 of them check nothing", output.getvalue())
            self.assertEqual([KOTLIN_TEST], [one["path"] for one in json.loads(file.read_text(encoding="utf-8"))["findings"]])

    def test_it_asks_the_same_as_the_check_of_a_new_test(self):
        tests = "import pytest\nimport unittest\n\nfrom shop.cart import total\n\n\n" + "\n\n".join((
            "def test_nothing():\n    pass\n",
            "def test_call():\n    total([1, 2])\n",
            "def test_swallowed():\n    try:\n        assert total([1, 2]) == 4\n    except AssertionError:\n        pass\n",
            '@pytest.mark.parametrize("items", [])\ndef test_no_row(items):\n    assert total(items) == 3\n',
            "@pytest.mark.skip\ndef test_off():\n    pass\n",
            "def test_raises():\n    with pytest.raises(TypeError):\n        total(None)\n",
            "def test_total():\n    assert total([1, 2]) == 3\n"))
        repo = Repo({**BASE, PY: "", KOTLIN_TEST: "", CONFTEST: ""}, {"add": {PY: tests}})
        self.addCleanup(repo.directory.cleanup)
        count, findings = audit.audit(repo.root, repo.commits["add"], jobs=1)
        self.assertEqual(7, count)
        said = [(one.rule, one.text, one.decide) for one in findings]
        self.assertEqual(["test_nothing", "test_call", "test_swallowed catches its own failures", "test_no_row has no row of input, so it never runs"], [text for _, text, _ in said])
        self.assertEqual(said, [(one.rule, one.text, one.decide) for one in repo.judge("add") if one.rule != "test-off"])


if __name__ == "__main__":
    unittest.main()
