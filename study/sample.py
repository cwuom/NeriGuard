"""Choose the pull requests for the experiments. The seeds and sizes were fixed before the first run.

fixes: a simple random sample of the fixes merged since 1 October 2026 (the date the Android modules took their present
shape) that change shipped code and JVM unit tests.
deletions: a simple random sample of the pull requests of the same time in which the static check found a deleted JVM unit
test, also when it only lists it because a new test checks the same things.

The samples were drawn once, before the first run, and are kept in data/samples.json together with the pull requests that
the second one was drawn from, so that later changes to the static check cannot move a pull request in or out.

    python3 study/sample.py fixes|deletions   print the sample
    python3 study/sample.py draw              draw both again and compare them with the file
"""

import json
import random
import sys

from common import DATA, lines, pull_requests

from neriguard.config import Config


SINCE = "2026-10-01"
SIZES = {"fixes": 60, "deletions": 20}
SEED = 20261228


def kept():
    return json.loads((DATA / "samples.json").read_text(encoding="utf-8"))


def deletions():
    """The pull requests in which the static check finds a deleted JVM unit test today."""
    deleting = {record["number"] for record in lines(DATA / "replay.jsonl") for item in record.get("findings", ())
                if item["rule"] == "test-deleted" and "/src/test/" in item["path"]}
    return sorted(row["number"] for row in pull_requests() if row["number"] in deleting and row["merged"] >= SINCE and row["code"])


def population(kind):
    rows = [row for row in pull_requests() if row["merged"] >= SINCE and row["code"]]
    if kind == "fixes":
        return [row for row in rows if row["jvm_tests"] and Config().intent(row["title"]) == "fix"]
    deleting = set(kept()["deletions_drawn_from"])
    return [row for row in rows if row["number"] in deleting]


def draw(kind):
    rows = sorted(population(kind), key=lambda row: row["number"])
    return sorted(row["number"] for row in random.Random(SEED).sample(rows, min(SIZES[kind], len(rows))))


def sample(kind):
    drawn = set(kept()[kind])
    return [row for row in sorted(pull_requests(), key=lambda row: row["number"]) if row["number"] in drawn]


if __name__ == "__main__":
    if sys.argv[1] == "draw":
        for kind in SIZES:
            print(kind, "same as before" if draw(kind) == [row["number"] for row in sample(kind)] else draw(kind))
        sys.exit()
    print(json.dumps([{"number": row["number"], "commit": row["commit"], "title": row["title"]} for row in sample(sys.argv[1])], ensure_ascii=False))
