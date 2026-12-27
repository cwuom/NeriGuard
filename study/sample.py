"""Choose the pull requests for the experiments. The seeds and sizes were fixed before the first run.

fixes: a simple random sample of the fixes merged since 1 October 2026 (the date the Android modules took their present
shape) that change shipped code and JVM unit tests.
deletions: a simple random sample of the pull requests of the same time in which the static check found a deleted test.

    python3 study/sample.py fixes|deletions
"""

import json
import random
import sys

from common import DATA, lines, pull_requests

from neriguard.config import Config


SINCE = "2026-10-01"
SIZES = {"fixes": 60, "deletions": 20}
SEED = 20261228


def population(kind):
    rows = [row for row in pull_requests() if row["merged"] >= SINCE and row["code"]]
    if kind == "fixes":
        return [row for row in rows if row["jvm_tests"] and Config().intent(row["title"]) == "fix"]
    deleting = {record["number"] for record in lines(DATA / "replay.jsonl") for item in record.get("findings", ())
                if item["rule"] == "test-deleted" and "/src/test/" in item["path"]}
    return [row for row in rows if row["number"] in deleting]


def sample(kind):
    rows = sorted(population(kind), key=lambda row: row["number"])
    return sorted(random.Random(SEED).sample(rows, min(SIZES[kind], len(rows))), key=lambda row: row["number"])


if __name__ == "__main__":
    print(json.dumps([{"number": row["number"], "commit": row["commit"], "title": row["title"]} for row in sample(sys.argv[1])], ensure_ascii=False))
