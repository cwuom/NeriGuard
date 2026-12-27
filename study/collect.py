"""List the merged pull requests of NeriPlayer that are one commit on the first-parent line of its default branch.

    gh pr list --repo cwuom/NeriPlayer --state merged --limit 5000 --json number,title,mergedAt,mergeCommit > prs.json
    python3 study/collect.py prs.json /path/to/NeriPlayer origin/master
"""

import csv
import json
from pathlib import Path
import re
import subprocess
import sys


HERE = Path(__file__).parent
# What the experiment needs: shipped Android code, and JVM unit tests that are still there after the change
CODE = re.compile(r'^(?:app|modules/.+)/src/main/.*\.(?:kt|java|xml)$')
TESTS = re.compile(r'^(?:app|modules/.+)/src/test/.*Test\.kt$')


def git(root, *arguments):
    return subprocess.run(["git", "-C", root, *arguments], check=True, capture_output=True, encoding="utf-8").stdout


def main(listing, root, head):
    order, files = [], {}
    for line in git(root, "-c", "core.quotepath=off", "log", "--first-parent", "-m", "--name-status", "--format=@%H", head).splitlines():
        if line.startswith("@"):
            order.append(line[1:])
            files[line[1:]] = []
        elif line:
            files[order[-1]].append(line.split("\t"))
    rows = []
    for item in json.loads(Path(listing).read_text(encoding="utf-8")):
        commit = (item["mergeCommit"] or {}).get("oid")
        if commit in files:
            changed = files[commit]
            rows.append((item["mergedAt"], item["number"], commit, int(any(CODE.match(one[-1]) for one in changed)),
                         int(any(TESTS.match(one[-1]) and not one[0].startswith("D") for one in changed)), " ".join(item["title"].split())))
    rows.sort()
    with open(HERE / "data/pull_requests.tsv", "w", encoding="utf-8", newline="") as target:
        table = csv.writer(target, delimiter="\t", lineterminator="\n")
        table.writerow(("merged", "number", "commit", "code", "jvm_tests", "title"))
        table.writerows(rows)
    print(len(rows), "pull requests up to", git(root, "rev-parse", head).strip())


if __name__ == "__main__":
    main(*sys.argv[1:])
