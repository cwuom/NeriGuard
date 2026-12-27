"""What the scripts of the study share."""

import csv
import json
from pathlib import Path
import sys


HERE = Path(__file__).parent
DATA = HERE / "data"
sys.path.insert(0, str(HERE.parent))


def pull_requests():
    with open(DATA / "pull_requests.tsv", encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t", quoting=csv.QUOTE_MINIMAL))
    return [{**row, "number": int(row["number"]), "code": row["code"] == "1", "jvm_tests": row["jvm_tests"] == "1"} for row in rows]


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []
