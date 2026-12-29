"""Print the numbers of "Version 1.1 on the same history" in docs/results.md from the files in study/data/1.1.

| File | Content |
|---|---|
| neriplayer.jsonl, neriplayer-1.0.0.jsonl | what each version says about the 669 pull requests of NeriPlayer |
| desktop.jsonl, desktop-1.0.0.jsonl | the same for 517 changes of NeriPlayer-Desktop, without settings |
| desktop-frozen.jsonl | with the rules from before the labels were read |
| labels.tsv | findings that two reviewers read. A, B, C and D are the groups in the text |
"""

from collections import Counter, defaultdict
import csv

from common import DATA, lines
from summarize import TEST_RULES, interval, kappa, once, share


FOLDER = DATA / "1.1"
TESTS = {*TEST_RULES, "test-detached", "test-reads-source"}
NAMES = {"A": "NeriPlayer, new findings that need a decision", "B": "NeriPlayer-Desktop, random changes",
         "C": "NeriPlayer, findings that are only listed", "D": "NeriPlayer-Desktop, more of the other rules"}


def judged(name):
    records = once(lines(FOLDER / f"{name}.jsonl"))
    needed = [[one["rule"] for one in record["findings"] if one["level"] == "decide"] for record in records]
    print(f"\n# {name}\n\nneed a decision: {share(sum(map(bool, needed)), len(records))}, for their tests: {sum(bool(TESTS & set(one)) for one in needed)}")
    listed = Counter(one["rule"] for record in records for one in record["findings"] if one["level"] == "look")
    findings, changes = Counter(rule for one in needed for rule in one), Counter(rule for one in needed for rule in set(one))
    print(f"findings that need a decision: {findings.total()}, only listed: {listed.total()}\n\n| Rule | Changes | Findings | Only listed |\n|---|---:|---:|---:|")
    for rule in sorted(findings | listed, key=lambda rule: (-findings[rule], rule)):
        print(f"| `{rule}` | {changes[rule]} | {findings[rule]} | {listed[rule]} |")
    return {record["commit"] for record, one in zip(records, needed) if one}


def reviewed():
    with open(FOLDER / "labels.tsv", encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t", quoting=csv.QUOTE_NONE))
    for name, title in NAMES.items():
        mine = [row for row in rows if row["set"] == name]
        labels, changes = Counter(row["label"] for row in mine), defaultdict(set)
        for row in mine:
            changes[row["commit"]].add(row["label"])
        print(f"\n# {title}\n\n{len(mine)} findings in {len(changes)} changes: {dict(labels)}, wrong {share(labels['wrong'], len(mine))} {interval(labels['wrong'], len(mine))}")
        print(f"changes in which all of them are wrong: {sum(one == {'wrong'} for one in changes.values())}, in which something is missing: {sum('weakened' in one for one in changes.values())}")
        print(f"both reviewers agree: {share(sum(row['opus'] == row['sonnet'] for row in mine), len(mine))}, kappa {kappa(mine, 'opus', 'sonnet') if len(set(row['opus'] for row in mine)) > 1 else 1:.2f}")


if __name__ == "__main__":
    for project in ("neriplayer", "desktop"):
        before, now = judged(f"{project}-1.0.0"), judged(project)
        print(f"\nwith both versions: {len(before & now)}, only with the old one: {len(before - now)}, only with the new one: {len(now - before)}")
    judged("desktop-frozen")
    reviewed()
