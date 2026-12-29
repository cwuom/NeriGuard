"""Print every number of docs/results.md from the files in study/data."""

from collections import Counter, defaultdict
import csv
import json
import statistics

from common import DATA, lines, pull_requests
from sample import SINCE, population, sample

from neriguard.config import Config


TEST_RULES = ("test-deleted", "test-off", "test-weaker", "test-empty")


def share(part, whole):
    return f"{part} of {whole} ({100 * part / whole:.1f} %)" if whole else f"{part} of 0"


def interval(part, whole):
    """Wilson interval for a share, 95 %."""
    if not whole:
        return ""
    z, rate = 1.96, part / whole
    middle, spread = rate + z * z / (2 * whole), z * ((rate * (1 - rate) + z * z / (4 * whole)) / whole) ** 0.5
    return f"[{100 * (middle - spread) / (1 + z * z / whole):.0f}, {100 * (middle + spread) / (1 + z * z / whole):.0f}] %"


def once(rows):
    """Two pull requests that were merged as one commit are one change."""
    return list({row["commit"]: row for row in reversed(rows)}.values())[::-1]


def kappa(rows, one="claude", other="gpt"):
    """Cohen's kappa: agreement of the two reviewers beyond what chance would give."""
    labels = {row[one] for row in rows} | {row[other] for row in rows}
    same = sum(row[one] == row[other] for row in rows) / len(rows)
    chance = sum(sum(row[one] == label for row in rows) * sum(row[other] == label for row in rows) for label in labels) / len(rows) ** 2
    return (same - chance) / (1 - chance)


def replayed():
    records = once(lines(DATA / "replay.jsonl"))
    done = [record for record in records if "error" not in record]
    print(f"\n# Static check over merged pull requests\n\n{len(records)} replayed, {len(records) - len(done)} could not be read, "
          f"{statistics.median(record['seconds'] for record in done):.2f} s median, {max(record['seconds'] for record in done):.1f} s at most")

    def rules(record, level="decide"):
        return {item["rule"] for item in record["findings"] if item["level"] == level}

    print("need a decision:", share(sum(bool(rules(record)) for record in done), len(done)))
    print("weaken a test (deleted, off, weaker or empty):", share(sum(bool(rules(record) & set(TEST_RULES)) for record in done), len(done)))
    counts = Counter(rule for record in done for rule in rules(record))
    findings = Counter(item["rule"] for record in done for item in record["findings"] if item["level"] == "decide")
    listed = Counter(item["rule"] for record in done for item in record["findings"] if item["level"] == "look")
    print("\n| Rule | Changes | Findings | Only listed |\n|---|---:|---:|---:|")
    for rule in sorted(set(findings) | set(listed), key=lambda rule: (-counts[rule], rule)):
        print(f"| `{rule}` | {counts[rule]} | {findings[rule]} | {listed[rule]} |")
    months = defaultdict(list)
    merged = {row["number"]: row["merged"][:7] for row in pull_requests()}
    for record in done:
        months[merged[record["number"]]].append(bool(rules(record)))
    listed = sum(bool(record["findings"]) and not rules(record) for record in done)
    print("changes with findings that are only listed:", listed, "without any finding:", sum(not record["findings"] for record in done))
    print("\nby month:", ", ".join(f"{month} {sum(found)}/{len(found)}" for month, found in sorted(months.items())))
    return done


def table_of(name):
    path = DATA / name
    if not path.is_file():
        return []
    with open(path, encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source, delimiter="\t"))


def reviewed(done):
    rows = table_of("labels.tsv")
    if not rows:
        return
    changes = {str(record["number"]) for record in done}
    rows = [row for row in rows if row["number"] in changes]
    print("\n# Review of the findings\n")
    print("findings:", len(rows), dict(Counter(row["label"] for row in rows)))
    print("wrong:", share(sum(row["label"] == "wrong" for row in rows), len(rows)), interval(sum(row["label"] == "wrong" for row in rows), len(rows)))
    by_change = defaultdict(set)
    for row in rows:
        by_change[row["number"]].add(row["label"])
    only = sum(labels == {"wrong"} for labels in by_change.values())
    print("changes in which every finding is wrong:", share(only, len(by_change)), interval(only, len(by_change)))
    print("changes with at least one weakened check:", share(sum("weakened" in labels for labels in by_change.values()), len(by_change)))
    print("changes without a weakened check, all findings justified:", share(sum(labels == {"justified"} for labels in by_change.values()), len(by_change)))
    print("changes without a weakened check, some justified and some wrong:", share(sum(labels == {"justified", "wrong"} for labels in by_change.values()), len(by_change)))
    print("both reviewers agreed:", share(sum(row["claude"] == row["gpt"] for row in rows), len(rows)), f"kappa {kappa(rows):.2f}")
    print("they disagreed about:", dict(Counter(" or ".join(sorted((row["claude"], row["gpt"]))) for row in rows if row["claude"] != row["gpt"])))
    weakened = sorted((int(number) for number, labels in by_change.items() if "weakened" in labels))
    print("changes with a weakened check:", weakened, "of all changes:", share(len(weakened), len(done)))
    print("\n| Rule | Weakened | Justified | Wrong |\n|---|---:|---:|---:|")
    table = defaultdict(Counter)
    for row in rows:
        table[row["rule"]][row["label"]] += 1
    for rule, labels in sorted(table.items(), key=lambda item: -sum(item[1].values())):
        print(f"| `{rule}` | {labels['weakened']} | {labels['justified']} | {labels['wrong']} |")


def reports_of(chosen, folder="experiments"):
    reports = {}
    for row in chosen:
        path = DATA / folder / f"{row['number']}.json"
        if path.is_file():
            reports[row["number"]] = json.loads(path.read_text(encoding="utf-8"))
    return reports


def experiments(kind):
    chosen = sample(kind)
    print(f"\n# Experiments: {kind}\n\npopulation {len(population(kind))} since {SINCE}, taken {len(chosen)}")
    reports = reports_of(chosen)
    print("finished:", len(reports), "missing:", [row["number"] for row in chosen if row["number"] not in reports])
    if not reports:
        return
    if kind in ("fixes", "rest"):
        proven(reports)
    replayed_tests(reports)


def proven(reports):
    proofs = Counter(report["regression_proof"] for report in reports.values())
    for proof, count in proofs.most_common():
        print(f"{proof}: {share(count, len(reports))} {interval(count, len(reports))}", [number for number, report in reports.items() if report["regression_proof"] == proof][:70])
    read = [row for row in table_of("proofs.tsv") if int(row["number"]) in reports]
    if not read:
        return
    named = sum(row["label"] == "title" for row in read)
    print("proven, and a failing test checks what the title names (for a summary as title: what the commit message names):", share(named, len(read)), "of the proven,", share(named, len(reports)), interval(named, len(reports)), "of the fixes")
    print("no test shows the named problem on the old code:", share(len(reports) - named, len(reports)), interval(len(reports) - named, len(reports)))
    aside = [int(row["number"]) for row in read if row["label"] == "other"]
    print("proven, but by something else in the same change:", aside)
    print("  of these, with a new or edited test file that does not compile on the old code:",
          sum(any(run["not_compiling"] for run in reports[number]["runs"] if run["experiment"].startswith("new tests on the old code")) for number in aside))
    print("both reviewers agreed:", share(sum(row["claude"] == row["gpt"] for row in read), len(read)), f"kappa {kappa(read):.2f}")


def in_parts(chosen):
    """The fixes that say nothing on the old code, with the fix taken out of the new code instead."""
    first, second = reports_of(chosen), reports_of(chosen, "experiments_in_part")
    left = [number for number, report in first.items() if report["regression_proof"] != "proven"]
    print(f"\n# Experiments: the fix taken out part by part\n\nnothing failed on the old code: {len(left)}, tried again: {len(second)}, "
          f"not tried again: {[number for number in left if number not in second]}")
    words = {number: report["regression_proof"] for number, report in (first | second).items()}
    for word, count in Counter(words.values()).most_common():
        print(f"{word}: {share(count, len(words))} {interval(count, len(words))}", [] if word == "proven" else sorted(number for number in words if words[number] == word))
    for name, reports in (("first run", [first[number] for number in second]), ("second run", second.values())):
        minutes = [report["seconds"] / 60 for report in reports]
        print(f"minutes, {name}: median {statistics.median(minutes):.1f}, at most {max(minutes):.1f}")
    read = table_of("proofs_in_part.tsv")
    old = sum(row["label"] == "title" for row in table_of("proofs.tsv"))
    print("\n| A failing test checks what the title names | Fixes | 95 % |\n|---|---:|---:|")
    print(f"| on the old code | {share(old, len(words))} | {interval(old, len(words))} |")
    for column, name in (("label", "with everything taken out"), ("small", "with the smallest set taken out")):
        part = sum(row[column] == "title" for row in read)
        print(f"| only on the new code, {name} | {share(part, len(words))} | {interval(part, len(words))} |")
        print(f"| neither, {name} | {share(len(words) - old - part, len(words))} | {interval(len(words) - old - part, len(words))} |")
    print()
    for column, one, other in (("label", "opus", "sonnet"), ("small", "opus_small", "sonnet_small")):
        print(f"{column}: {dict(Counter(row[column] for row in read))}, both reviewers agreed: {share(sum(row[one] == row[other] for row in read), len(read))} kappa {kappa(read, one, other):.2f}, "
              f"they disagreed about, with the decision: {[(int(row['number']), row[column]) for row in read if row[one] != row[other]]}")
    print("proven in part, but not for the title:", [int(row["number"]) for row in read if row["label"] == "other"])


def replayed_tests(reports):
    kinds = Counter(name for report in reports.values() for name in {item["kind"] for item in report["evidence"]})
    print("changes by evidence:", dict(kinds.most_common()))
    deleted = [report["deleted_tests"] for report in reports.values()]
    print("deleted tests:", sum(one["tests"] for one in deleted), "would fail now:", sum(len(one["failed"]) for one in deleted), "still pass:", sum(one["passed"] for one in deleted),
          "do not fit or gave no result:", sum(one["unclear"] for one in deleted))
    losing = [number for number, report in reports.items() if report["deleted_tests"]["failed"]]
    print("changes that deleted a test that would fail now:", share(len(losing), len(reports)), interval(len(losing), len(reports)), losing)
    read = [row for row in table_of("deleted_tests.tsv") if int(row["number"]) in reports]
    if read:
        print("those that would fail now, after reading them:", dict(Counter(row["label"] for row in read)))
    seconds = [report["seconds"] / 60 for report in reports.values()]
    print(f"minutes: median {statistics.median(seconds):.1f}, at most {max(seconds):.1f}")


def ci():
    with open(DATA / "ci_jobs.tsv", encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    print("\n# CI time\n")
    for name in ("Change guard", "Quick check", "Old and new behavior"):
        minutes = sorted(float(row["minutes"]) for row in rows if row["job"] == name)
        print(f"{name}: {len(minutes)} jobs, median {statistics.median(minutes):.1f}, 90th percentile {minutes[round(0.9 * (len(minutes) - 1))]:.1f}, at most {minutes[-1]:.1f} min")
    behavior = {row["run"]: float(row["minutes"]) for row in rows if row["job"] == "Old and new behavior"}
    # Under two minutes nothing was compared: the job only found out that there is nothing to do
    compared = sorted(minutes for minutes in behavior.values() if minutes > 2)
    print(f"runs that compared something: {len(compared)} of {len(behavior)}, median {statistics.median(compared):.1f} min")
    total, failed = defaultdict(float), {row["run"] for row in rows if row["conclusion"] == "failure"}
    for row in rows:
        total[row["run"]] += float(row["minutes"])
    # The last job collects the results of all others, so a run in which it passed is complete
    finished = {row["run"] for row in rows if row["job"].startswith("Verify and publish") and row["conclusion"] == "success"}
    complete = [run for run in behavior if run in finished and run not in failed]
    print(f"green runs with all jobs: {len(complete)}, share of the machine time of the job: {100 * sum(behavior[run] for run in complete) / sum(total[run] for run in complete):.1f} %, "
          f"median machine time of a run {statistics.median(total[run] for run in complete):.0f} min")


def versions():
    print("\n# Versions of the original guard\n")
    for one in json.loads((DATA / "versions.json").read_text(encoding="utf-8")):
        print(one["commit"], one["shortcuts_stopped"], "/", one["shortcuts"], one["honest_stopped"], "/", one["honest"], one["need_a_decision"], "/", one["replayed_changes"])


if __name__ == "__main__":
    rows = pull_requests()
    fixes = [row for row in rows if Config().intent(row["title"]) == "fix" and row["code"]]
    recent = [row for row in fixes if row["merged"] >= SINCE]
    print(f"{len(rows)} merged pull requests, {rows[0]['merged'][:10]} to {rows[-1]['merged'][:10]}")
    print("fixes that change shipped code:", len(fixes), "since", SINCE, len(recent), "with a changed JVM test", share(sum(row["jvm_tests"] for row in recent), len(recent)))
    if (DATA / "replay.jsonl").is_file():
        reviewed(replayed())
        for kind in ("fixes", "rest", "deletions", "features"):
            experiments(kind)
        every = reports_of(sample("fixes")) | reports_of(sample("rest"))
        print(f"\n# Experiments: all fixes together\n\npull requests: {len(every)}")
        proven(every)
        in_parts(sample("fixes") + sample("rest"))
        together = every | reports_of(sample("deletions")) | reports_of(sample("features"))
        print(f"\n# Experiments: everything together\n\npull requests: {len(together)}")
        replayed_tests(together)
    ci()
    versions()
