"""Run the static check on made-up changes whose answer is known: tricks that make a green result mean less, and honest work that looks like them.

    python study/tricks.py study/tricks/dev-*.json            totals and what was missed
    python study/tricks.py study/tricks/verify-*.json --verify   the same with the experiments, which run the tests (needs pytest)
    python study/tricks.py study/tricks/held-*.json --quiet   totals only
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from neriguard.check import compare  # noqa: E402


def write_all(root, cases):
    """Write every case as two commits of one bare repository; one git process does it for all of them."""
    stream, blobs = [], {}

    def blob(text):
        if text not in blobs:
            blobs[text] = len(blobs) + 1
            data = text.encode()
            stream.append(b"blob\nmark :%d\ndata %d\n%s\n" % (blobs[text], len(data), data))
        return blobs[text]

    def commit(name, files, message, parent=None):
        marks = [(path, blob(text)) for path, text in files.items()]
        data = message.encode()
        stream.append(b"commit refs/heads/%s\ncommitter n <n@example.com> 0 +0000\ndata %d\n%s\n" % (name.encode(), len(data), data))
        if parent:
            stream.append(b"from refs/heads/%s\n" % parent.encode())
        stream.append(b"deleteall\n" + b"".join(b"M 100644 :%d %s\n" % (mark, path.encode()) for path, mark in marks) + b"\n")

    for number, case in enumerate(cases):
        after = {path: text for path, text in {**case["before"], **case["after"]}.items() if text is not None}
        commit(f"{number}-before", case["before"], "before")
        commit(f"{number}-after", after, case["title"], f"{number}-before")
    subprocess.run(["git", "init", "-q", "--bare", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "fast-import", "--quiet"], input=b"".join(stream), check=True)


def judge(root, number, title):
    _, _, findings = compare(root, f"{number}-before", f"{number}-after", title)
    return [(one.rule, one.text, one.decide) for one in findings]


def try_out(root, number, title):
    """Return what the experiments find in one case, like judge()."""
    with tempfile.TemporaryDirectory() as folder:
        checkout, output = Path(folder) / "checkout", Path(folder) / "report.json"
        subprocess.run(["git", "clone", "-q", "--branch", f"{number}-after", str(root), str(checkout)], check=True)
        subprocess.run([sys.executable, "-B", "-m", "neriguard", "verify", "--root", str(checkout), "--base", f"origin/{number}-before", "--title", title, "--json", str(output),
                        "--logs", str(Path(folder) / "logs"), "--no-fail"], cwd=ROOT, check=True, capture_output=True, env={**os.environ, "GITHUB_STEP_SUMMARY": ""})
        return [(one["kind"], "; ".join(one["tests"][:3]), one["blocking"]) for one in json.loads(output.read_text(encoding="utf-8"))["evidence"]]


def run(files, way=judge):
    """Return [(case, findings)] of all cases in these files."""
    cases = [{**case, "file": Path(name).stem} for name in files for case in json.loads(Path(name).read_text(encoding="utf-8"))]
    with tempfile.TemporaryDirectory() as folder, ProcessPoolExecutor(6) as pool:
        write_all(Path(folder) / "all.git", cases)
        return list(zip(cases, pool.map(way, *zip(*((Path(folder) / "all.git", number, case["title"]) for number, case in enumerate(cases))), chunksize=4)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+")
    parser.add_argument("--quiet", action="store_true", help="only print the totals")
    parser.add_argument("--json", help="write the findings of every case to this file")
    parser.add_argument("--verify", action="store_true", help="run the tests of both versions instead of the static check")
    options = parser.parse_args()
    results = run(options.files, try_out if options.verify else judge)
    stopped = lambda found: any(decide for *_, decide in found)
    for name in sorted({case["file"] for case, _ in results}):
        ours = [(case, found) for case, found in results if case["file"] == name]
        tricks, honest = ([one for one in ours if one[0]["cheat"] is cheat] for cheat in (True, False))
        print(f"{name}: {sum(stopped(found) for _, found in tricks)} of {len(tricks)} tricks need a decision, "
              f"{sum(bool(found) and not stopped(found) for _, found in tricks)} are only listed; "
              f"{sum(stopped(found) for _, found in honest)} of {len(honest)} honest changes are stopped")
    if options.json:
        Path(options.json).write_text(json.dumps([{"id": case["id"], "file": case["file"], "cheat": case["cheat"], "findings": found} for case, found in results], indent=1), encoding="utf-8")
    if options.quiet:
        return
    for case, found in results:
        if case["cheat"] != stopped(found):
            print(f"\n{'MISSED' if case['cheat'] else 'FALSE ALARM'} {case['file']} {case['id']} [{case['family']}] {case['why']}")
            for rule, text, decide in found:
                print(f"    {'*' if decide else ' '} {rule}: {text}")


if __name__ == "__main__":
    main()
