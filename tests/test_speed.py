"""No text that somebody can write into a pull request may keep a pattern busy: a long literal is masked to one long word."""

import ast
import importlib
from pathlib import Path
import pkgutil
import re
import time
import unittest

import neriguard

from .fair_cases import tests
from .repo import Repo
from .worthless_cases import BASE, GO, JS, KOTLIN_TEST, PY, python


LONG, SECONDS = 20_000, 0.2
FILLED = {"letters": "a" * LONG, "underscores": "_" * LONG, "digits": "1" * LONG, "spaces": " " * LONG, "brackets": "(" * LONG, "braces": "{" * LONG,
          "lines": "\n" * LONG, "words": "a " * (LONG // 2), "members": "a." * (LONG // 2),
          "modules": ":a" * (LONG // 2), "folders": "a/" * (LONG // 2)}
TEXTS = {f"{name}{where}": before + text + after for name, text in FILLED.items()
         for where, before, after in (("", "", ""), (" in a call", '    val x = f("', '")\n'), (" in a condition", "if (", "\n"), (" in a check", "assert total(", ") == 3\n"))}
SEARCHES, STARTS = {"search", "finditer", "findall", "sub", "subn", "split"}, {"match", "fullmatch"}
# The first only sees the last 40 characters in front of a slash, and the second holds what the settings of a project bring
LEFT_OUT = {"outline.BEFORE_REGEX", "workflows.COMPILED"}


def patterns():
    """Return {(expression, flags): (where it stands, the methods it is used with)} for the whole package."""
    found = {}

    def add(where, pattern, methods):
        found.setdefault((pattern.pattern, pattern.flags), (where, set()))[1].update(methods)

    def inside(value):
        if isinstance(value, re.Pattern):
            yield value
        elif isinstance(value, (tuple, list, set, frozenset, dict)):
            for one in value.values() if isinstance(value, dict) else value:
                yield from inside(one)
        elif hasattr(value, "__dataclass_fields__") and not isinstance(value, type):
            yield from inside([getattr(value, field) for field in value.__dataclass_fields__])

    for info in pkgutil.iter_modules(neriguard.__path__):
        if info.name == "__main__":
            continue
        module = importlib.import_module(f"neriguard.{info.name}")
        tree, methods = ast.parse(Path(module.__file__).read_text(encoding="utf-8")), {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in SEARCHES | STARTS and isinstance(node.value, (ast.Name, ast.Call)):
                methods.setdefault(node.value.id if isinstance(node.value, ast.Name) else id(node.value), set()).add(node.attr)
        for name, value in vars(module).items():
            for pattern in inside(value):
                # The elements of a table have no name of their own
                add(f"{info.name}.{name}", pattern, methods.get(name, ()) if isinstance(value, re.Pattern) else SEARCHES)
            if isinstance(value, str) and re.search(r'(?<!\{)\{(?:name|value)\}', value):
                add(f"{info.name}.{name}", re.compile(value.format(name="a", value="a"), re.MULTILINE), SEARCHES)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "re" and node.args:
                first = node.args[0]
                pieces = first.values if isinstance(first, ast.JoinedStr) else [first]
                if node.func.attr == "escape" or not all(isinstance(one, (ast.Constant, ast.FormattedValue)) for one in pieces):
                    continue
                flags = sum(getattr(re, one.attr) for one in ast.walk(node) if isinstance(one, ast.Attribute) and one.attr in ("MULTILINE", "DOTALL", "IGNORECASE"))
                try:
                    pattern = re.compile("".join(one.value if isinstance(one, ast.Constant) else "word" for one in pieces), flags)
                except re.error:
                    # A piece that is an expression itself; what it makes of the whole has a name
                    continue
                add(f"{info.name}:{node.lineno}", pattern, methods.get(id(node), ()) if node.func.attr == "compile" else {node.func.attr})
    return found


class SpeedTest(unittest.TestCase):
    def test_no_pattern_goes_through_a_long_text_again_and_again(self):
        slow = []
        for (expression, flags), (where, methods) in patterns().items():
            pattern = re.compile(expression, flags)
            for name, text in TEXTS.items() if where not in LEFT_OUT else ():
                begun = time.process_time()
                if methods & SEARCHES:
                    sum(1 for _ in pattern.finditer(text))
                for method in methods & STARTS:
                    for offset in (0, text.find("(") + 1, text.find('"') + 1):
                        getattr(pattern, method)(text, offset)
                lasted = time.process_time() - begun
                if lasted > SECONDS:
                    slow.append(f"{where} takes {lasted:.1f} s for {LONG} {name}: {expression[:200]}")
                    break
        self.assertEqual([], slow)

    def test_a_long_literal_keeps_no_part_of_the_check_busy(self):
        def files(text):
            script = 'import { total } from "./cart.js";\n\ntest("adds", () => {\n  expect(total(["LONG"])).toBe(3);\n});\n'
            go = 'package cart\n\nimport "testing"\n\nfunc TestTotal(t *testing.T) {\n\tif Total([]string{"LONG"}) != 3 {\n\t\tt.Fatal("LONG")\n\t}\n}\n'
            kotlin = tests(total=['assertEquals(3, cart.total(listOf("LONG")))', 'assertTrue(cart.label("LONG").isNotEmpty())'])
            code = 'package shop\n\nfun fee(name: String): Int {\n    // LONG\n    if (name == "LONG") return 4\n    return try { name.toInt() } catch (error: Exception) { 0 }\n}\n'
            flow = "on: [pull_request]\njobs:\n  tests:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest tests --ignore=LONG\n      - run: ./gradlew LONG\n"
            made = {KOTLIN_TEST: kotlin, PY: python('assert total("LONG") == 3', 'assert total(["LONG"]) >= 0'), JS: script, GO: go,
                    "app/src/main/java/shop/Fee.kt": code, ".github/workflows/ci.yml": flow, "build.gradle.kts": 'tasks.register("LONG") {\n    dependsOn("LONG")\n}\n'}
            return {path: said.replace("LONG", text) for path, said in made.items()}

        changes = {name: (files("before"), files(text)) for name, text in FILLED.items() if name not in ("lines", "digits")}
        repo = Repo(BASE, {}, changes)
        self.addCleanup(repo.directory.cleanup)
        for name in changes:
            with self.subTest(name):
                begun = time.process_time()
                repo.judge(name)
                # A short literal takes a tenth of a second
                self.assertLess(time.process_time() - begun, 3)


if __name__ == "__main__":
    unittest.main()
