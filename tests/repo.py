"""A repository in a temporary folder with one base commit; every case is a commit on top of it."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from neriguard.check import compare


CLEAN = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


class Repo:
    def __init__(self, base, cases):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, env=CLEAN)
        # Write all commits in one go: adding and committing one by one takes ten times as long
        marks = {name: number for number, name in enumerate(["", *cases], 1)}
        stream = b"".join(self.entry(marks[name], files) for name, files in [("", base), *cases.items()])
        subprocess.run(["git", "-C", str(self.root), "fast-import", "--quiet", "--export-marks=marks"], input=stream, check=True, env=CLEAN)
        written = dict(line.split() for line in (self.root / "marks").read_text(encoding="utf-8").splitlines())
        self.commits = {name: written[f":{mark}"] for name, mark in marks.items()}
        self.base = self.commits[""]

    @staticmethod
    def entry(mark, files):
        lines = [f"commit refs/heads/case-{mark}\nmark :{mark}\ncommitter t <t@example.org> 0 +0000\ndata 0\n".encode()]
        if mark > 1:
            lines.append(b"from :1\n")
        for path, text in files.items():
            quoted = json.dumps(path)
            content = (text or "").encode()
            lines.append(f"D {quoted}\n".encode() if text is None
                         else f"M 100644 inline {quoted}\ndata {len(content)}\n".encode() + content + b"\n")
        return b"".join(lines)

    def judge(self, name, title="feat: something", config=None):
        return compare(self.root, self.base, self.commits[name], title, config)[2]
