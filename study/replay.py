"""Run the static check over every merged pull request, with today's settings for all of them.

    python3 study/replay.py /path/to/NeriPlayer out.jsonl [--shard 1/4] [--jobs 4]
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from common import HERE, pull_requests

from neriguard.config import parse
from neriguard.findings import RULES
from neriguard.history import one


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--shard", default="1/1")
    parser.add_argument("--jobs", type=int, default=2)
    arguments = parser.parse_args()
    part, parts = map(int, arguments.shard.split("/"))
    settings = HERE.parent / "examples/neriplayer/neriguard.toml"
    config = parse(settings.read_text(encoding="utf-8"), str(settings), RULES)
    chosen = pull_requests()[part - 1::parts]
    with ProcessPoolExecutor(arguments.jobs) as pool:
        records = list(pool.map(one, [(arguments.root, row["commit"], row["title"], config) for row in chosen], chunksize=2))
    with open(arguments.output, "w", encoding="utf-8") as target:
        for row, record in zip(chosen, records):
            print(json.dumps({"number": row["number"], **record}, ensure_ascii=False), file=target)
    print(len(records), "changes,", sum("error" in record for record in records), "could not be read,", round(sum(record.get("seconds", 0) for record in records)), "s of work")


if __name__ == "__main__":
    main()
