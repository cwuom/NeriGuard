"""A repository in a temporary folder with one base commit; every case is a commit on top of it."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from neriguard.check import compare
from neriguard.gitrepo import Reader


CLEAN = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


class Folder(tempfile.TemporaryDirectory):
    """A temporary folder. Windows does not delete one in which git still runs."""

    def cleanup(self):
        Reader.end_all()
        super().cleanup()


class Repo:
    def __init__(self, base, cases, pairs=None):
        """pairs holds {name: (files before, files after)} for cases that start from files of their own."""
        self.directory = Folder()
        self.root = Path(self.directory.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, env=CLEAN)
        # Write all commits in one go: adding and committing one by one takes ten times as long
        changes = [("", base, None), *((name, files, "") for name, files in cases.items())]
        for name, (before, after) in (pairs or {}).items():
            changes += [(f"{name}, before", before, ""), (name, {**dict.fromkeys(before), **after}, f"{name}, before")]
        marks = {name: number for number, (name, _, _) in enumerate(changes, 1)}
        self.parents = {name: parent for name, _, parent in changes}
        stream = b"".join(self.entry(marks[name], files, marks.get(parent)) for name, files, parent in changes)
        # One case has a name that git refuses on Windows; nothing is ever written to disk here
        subprocess.run(["git", "-C", str(self.root), "-c", "core.protectNTFS=false", "fast-import", "--quiet", "--export-marks=marks"], input=stream, check=True, env=CLEAN)
        written = dict(line.split() for line in (self.root / "marks").read_text(encoding="utf-8").splitlines())
        self.commits = {name: written[f":{mark}"] for name, mark in marks.items()}
        self.base = self.commits[""]

    @staticmethod
    def entry(mark, files, parent):
        lines = [f"commit refs/heads/case-{mark}\nmark :{mark}\ncommitter t <t@example.org> 0 +0000\ndata 0\n".encode()]
        if parent:
            lines.append(f"from :{parent}\n".encode())
        for path, text in files.items():
            quoted = json.dumps(path)
            content = text if isinstance(text, bytes) else (text or "").encode()
            lines.append(f"D {quoted}\n".encode() if text is None
                         else f"M 100644 inline {quoted}\ndata {len(content)}\n".encode() + content + b"\n")
        return b"".join(lines)

    def judge(self, name, title="feat: something", config=None):
        return compare(self.root, self.commits[self.parents[name]], self.commits[name], title, config)[2]
