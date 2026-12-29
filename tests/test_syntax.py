import ast
import io
from pathlib import Path
import re
import tokenize
import unittest


OLDEST = 3, 11
ROOT = Path(__file__).resolve().parent.parent
# Before 3.12 an f-string was one text like any other: it ended at the first quote of its own kind
PLAIN = re.compile(r'''(?i:[rbuf]*)(?:"""(?:[^\\]|\\[\s\S])*?"""|\'\'\'(?:[^\\]|\\[\s\S])*?\'\'\'|"(?:[^"\\\n]|\\[\s\S])*"|'(?:[^'\\\n]|\\[\s\S])*')''')


def too_new(text):
    """Return the lines with an f-string that only Python 3.12 and later can read; ast.parse says nothing about these."""
    if not hasattr(tokenize, "FSTRING_START"):
        return []
    lines, found, open_ones = text.splitlines(keepends=True), set(), []
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.FSTRING_START:
            open_ones.append(token.start)
        elif token.type == tokenize.FSTRING_END:
            (first, left), (last, right) = open_ones.pop(), token.end
            said = "".join(lines[first - 1:last])
            said = said[left:len(said) - len(lines[last - 1]) + right]
            ended = PLAIN.match(said)
            if not ended or ended.end() < len(said):
                found.add(first)
        elif open_ones and token.type != tokenize.FSTRING_MIDDLE and (token.type == tokenize.COMMENT or "\\" in token.string):
            found.add(token.start[0])
    return sorted(found)


class SyntaxTest(unittest.TestCase):
    def test_the_oldest_supported_python_can_read_every_file(self):
        self.assertIn(f'requires-python = ">={".".join(map(str, OLDEST))}"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        for path in sorted(ROOT.rglob("*.py")):
            with self.subTest(path.relative_to(ROOT).as_posix()):
                text = path.read_text(encoding="utf-8")
                ast.parse(text, feature_version=OLDEST)
                self.assertEqual([], too_new(text))

    @unittest.skipUnless(hasattr(tokenize, "FSTRING_START"), "an older Python refuses such a file itself")
    def test_an_f_string_that_needs_a_newer_python_is_found(self):
        for text in ('f"{"a"}"', 'f"{1 if a else f"{b}"}"', "f'{a['b']}'", 'f"{a:{"x"}}"', 'f"{"\\n".join(a)}"', "f'{\"\\n\".join(a)}'", 'f"{a\n}"', 'f"""{a  # why\n}"""', 'f"""{b"""a"""}"""'):
            with self.subTest(text):
                self.assertEqual([1], too_new(text + "\n"))
        for text in ('f"{1 if a else \'b\'} \\"{c}\\" \\n"', 'f"""{a["b"]} \\n {\nc}"""', 'rf"\\w{a}"', 'f"{a:>{width}}" f\'{b["c"]}\'', 'f"{{{a!r}}}"'):
            with self.subTest(text):
                self.assertEqual([], too_new(text + "\n"))


if __name__ == "__main__":
    unittest.main()
