"""Run the static check over changes that are already merged: how often would it have asked for a decision?"""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
import time

from .check import compare
from .gitrepo import commit_of, run_git


# People who are asked more often than this stop reading the question
OFTEN = 1 / 20


def one(job):
    root, commit, title, config = job
    started = time.monotonic()
    try:
        _, _, found = compare(root, f"{commit}^1", commit, title, config)
    except Exception as error:  # One change that cannot be read must not hide the others
        return {"commit": commit, "title": title, "error": f"{type(error).__name__}: {error}"[:300]}
    return {"commit": commit, "title": title, "seconds": round(time.monotonic() - started, 2),
            "findings": [{"rule": item.rule, "level": "decide" if item.decide else "look", "path": item.path, "line": item.line, "text": item.text} for item in found]}


def replay(root, head, last, config, jobs=2):
    """Return one record for each of the last commits on the first-parent line up to head; with squash merges that is one per pull request."""
    raw = run_git(root, "log", "--first-parent", "--min-parents=1", f"-{last}", "--format=%H%x00%s", commit_of(root, head))
    work = [(root, *line.split("\0", 1), config) for line in raw.splitlines()]
    with ProcessPoolExecutor(jobs) as pool:
        return list(pool.map(one, work, chunksize=4))


def deciding(record):
    return {item["rule"] for item in record["findings"] if item["level"] == "decide"}


def gentle_start(done):
    """Suggest settings for a project whose habits differ from what a rule expects, such as fixes that never came with a test."""
    changes = Counter(rule for record in done for rule in deciding(record))
    loud = sorted(rule for rule, count in changes.items() if count > OFTEN * len(done) and count > 1)
    if not loud:
        return []
    left = sum(bool(deciding(record) - set(loud)) for record in done)
    return [f"Rules that would have asked in more than one of {round(1 / OFTEN)} changes only teach people to click them away. Start with these listed and not blocking, "
            f"and take a line out again when its number has gone down:", "", "```toml", "[rules]", *(f'{rule} = "look"' for rule in loud), "```", "",
            f"With that, {left} of these changes would have needed a decision ({100 * left / len(done):.1f} %).", ""]


def summary(records):
    """Return the numbers of a replay as Markdown."""
    done = [record for record in records if "error" not in record]
    stopped = [record for record in done if deciding(record)]
    rules = Counter(item["rule"] for record in done for item in record["findings"] if item["level"] == "decide")
    changes = Counter(rule for record in done for rule in deciding(record))
    lines = [f"{len(done)} changes, {len(stopped)} need a decision ({100 * len(stopped) / max(1, len(done)):.1f} %).", ""]
    if len(done) < len(records):
        lines += [f"{len(records) - len(done)} changes could not be read.", ""]
    if rules:
        lines += ["| Rule | Changes | Findings |", "|---|---:|---:|", *(f"| {rule} | {changes[rule]} | {count} |" for rule, count in rules.most_common()), "", *gentle_start(done)]
    for record in stopped:
        lines.append(f"- {record['commit'][:10]} {record['title'][:100]}: {', '.join(sorted(deciding(record)))}")
    return "\n".join(lines)


def dump(records, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
