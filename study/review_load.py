"""Print every number of docs/review-load.md from the tables in study/data/review_load."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import random

from common import DATA
from summarize import interval, kappa, share


SEED = 20261229
NEAR = 10
REVIEWED = ("head", "earlier")
CHECKS = ("test_weaker", "test_empty", "test_broken", "test_missing", "gate_loose")
NAMES = {
    "functional": "other functional defects",
    "data": "lost or inconsistent data",
    "concurrency": "concurrency and lifecycle",
    "security": "security and privacy",
    "performance": "performance and resources",
    "test_empty": "a test does not prove what it says",
    "gate_loose": "CI, a gate or a checking script misses something",
    "ci_other": "other problems of build, CI and scripts",
    "test_broken": "a test that breaks on its own",
    "docs": "documentation and texts",
    "test_missing": "asks for a test",
    "readability": "readability",
    "test_weaker": "an existing test or a failure is let through",
    "other": "other",
}
# The guard of NeriPlayer that NeriGuard was made from; comments about it are not about everyday changes
OWN = (1224, 1225, 1226, 1227)
TEXT = ("item", "bot_item", "bot_items", "related_comments", "control_distances", "follow_up_to", "fix_commit", "intro_commit", "claude_intro_commit", "gpt_intro_commit")


def table(folder, name):
    with open(folder / name, encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    return [{key: int(value) if key not in TEXT and value.isdigit() else value for key, value in row.items()} for row in rows]


def agreement(pairs):
    rows = [{"claude": left, "gpt": right} for left, right in pairs]
    return f"{share(sum(left == right for left, right in pairs), len(pairs))} kappa {kappa(rows):.2f}"


def reviewed(row, states=REVIEWED):
    return row["coderabbit"] in states or row["codex"] in states


def near(row, distance=NEAR):
    """Was the code around a comment changed again before the merge?"""
    return row["file_removed"] == 1 or (row["touched_by_pr"] == 1 and row["nearest_change"] != "" and row["nearest_change"] <= distance)


def controls(rows, distance=NEAR):
    """The same question for random changed lines of the same file, more than 25 lines away from the comment."""
    values = [(row["touched_by_pr"] == 1, value) for row in rows if row["control_distances"] for value in row["control_distances"].split(",")]
    return share(sum(touched and value != "x" and int(value) <= distance for touched, value in values), len(values))


def answered(row):
    return row["reply"] == "fixed" or row["addressed_mark"] == 1


def coverage(changes):
    print("\n# What the bots reviewed\n\nmerged changes:", len(changes))
    for bot in ("coderabbit", "codex"):
        print(f"{bot}: a review finished before the merge", share(sum(row[bot] in REVIEWED for row in changes), len(changes)),
              "of the final content", share(sum(row[bot] == "head" for row in changes), len(changes)))
    print("at least one of them:", share(sum(map(reviewed, changes)), len(changes)))
    print("both:", share(sum(row["coderabbit"] in REVIEWED and row["codex"] in REVIEWED for row in changes), len(changes)))
    print("the final content by at least one:", share(sum(reviewed(row, ("head",)) for row in changes), len(changes)))
    print("Copilot:", sum(row["copilot"] for row in changes))
    unseen = [row for row in changes if not reviewed(row)]
    print("no finished review before the merge:", len(unseen), "changes with", sum(row["lines"] for row in unseen), "lines")
    print("\n| Month | Changes | CodeRabbit | Codex | Either | Either, final content |\n|---|---:|---:|---:|---:|---:|")
    for month in sorted({row["merged"][:7] for row in changes}):
        part = [row for row in changes if row["merged"][:7] == month]
        print(f"| {month} | {len(part)} | {sum(row['coderabbit'] in REVIEWED for row in part)} | {sum(row['codex'] in REVIEWED for row in part)} | "
              f"{sum(map(reviewed, part))} | {sum(reviewed(row, ('head',)) for row in part)} |")
    print()
    for bot in ("coderabbit", "codex"):
        print(f"{bot}, why not:", dict(Counter(row[f"{bot}_why"] for row in changes if row[bot] not in REVIEWED).most_common()))
    large = [row for row in changes if row["files"] > 300]
    print("changes of more than 300 files:", len(large), "CodeRabbit finished", sum(row["coderabbit"] in REVIEWED for row in large), "Codex", sum(row["codex"] in REVIEWED for row in large),
          "their lines", share(sum(row["lines"] for row in large), sum(row["lines"] for row in changes)))


def remarks(comments, extra):
    merged = [row for row in comments if row["merged_pr"]]
    inline = {row["number"] for row in merged}
    print("\n# What the bots said\n\ninline comments:", len(comments), dict(Counter(row["bot"] for row in comments)), "on merged changes", len(merged), "in", len(inline), "changes")
    for kind, name in (("line", "with a file and line"), ("architecture", "without a place")):
        part = [row for row in extra if row["kind"] == kind]
        print(f"in the text of a CodeRabbit review, {name}:", len(part), "in", len({row["number"] for row in part}), "changes")
    print("together:", len(extra), "by month", dict(sorted(Counter(row["created"][:7] for row in extra).items())), "by severity", dict(Counter(row["severity"] or "none" for row in extra).most_common()))
    print("merged changes with a remark:", len(inline | {row["number"] for row in extra}), "only in the text of a review:", len({row["number"] for row in extra} - inline))
    print("\n| About | Inline | In a review text | Together |\n|---|---:|---:|---:|")
    for key, name in NAMES.items():
        left, right = (sum(row["category"] == key for row in rows) for rows in (comments, extra))
        print(f"| {name} | {left} ({100 * left / len(comments):.1f} %) | {right} ({100 * right / len(extra):.1f} %) | {left + right} |")
    print()
    for name, rows in (("inline", comments), ("review texts", extra), ("together", comments + extra)):
        checks = [row for row in rows if row["category"] in CHECKS]
        print(f"about tests or gates, {name}:", share(len(checks), len(rows)), "in", len({row["number"] for row in checks}), "changes,", sum(row["number"] in OWN for row in checks), "of them about the predecessor of NeriGuard")
    for key in ("test_weaker", "test_empty"):
        print(f"{NAMES[key]}: in", len({row["number"] for row in comments + extra if row["category"] == key}), "changes")
    print("\nboth models agree, inline:", agreement([(row["cat_claude"], row["cat_gpt"]) for row in comments]))
    print("  keywords and Claude", agreement([(row["cat_script"], row["cat_claude"]) for row in comments]), "keywords and GPT", agreement([(row["cat_script"], row["cat_gpt"]) for row in comments]))
    print("  only tests and gates against the rest", agreement([(row["cat_claude"] in CHECKS, row["cat_gpt"] in CHECKS) for row in comments]))
    drawn = [row for row in extra if row["random_sample"]]
    print("review texts: all read by GPT,", sum(row["cat_claude"] != "" for row in extra), "by Claude; both agree on the random", len(drawn), agreement([(row["cat_claude"], row["cat_gpt"]) for row in drawn]))
    print("  only tests and gates against the rest", agreement([(row["cat_claude"] in CHECKS, row["cat_gpt"] in CHECKS) for row in drawn]))


def effect(comments, extra, changes):
    merged = [row for row in comments if row["merged_pr"]]
    before = [row for row in merged if row["before_merge"]]
    print("\n# What followed from it\n\ninline comments before the merge:", share(len(before), len(merged)), "after it:", len(merged) - len(before))
    for name, test in (
        ("a reply says that it is fixed", lambda row: row["reply"] == "fixed"),
        ("CodeRabbit marked it as addressed", lambda row: row["addressed_mark"] == 1),
        ("one of these two", answered),
        ("a reply declines", lambda row: row["reply"] == "declined"),
        ("a reply says that the problem is older", lambda row: row["reply"] == "preexisting"),
        ("the thread is resolved now", lambda row: row["thread_resolved"] == 1),
        ("on the last commit, nothing changed after it", lambda row: row["no_later_commit"] == 1),
    ):
        print(f"{name}:", share(sum(map(test, before)), len(before)))
    print("replies:", sum(row["replies"] for row in comments), "signed by Claude Code:", sum(row["replies_signed_by_ai"] for row in comments))
    print("resolved by:", dict(Counter(row["resolved_by"] for row in before if row["thread_resolved"] == 1)))
    for distance in (3, NEAR, 25):
        print(f"changed again within {distance} lines:", share(sum(near(row, distance) for row in before), len(before)), "random lines of the same file:", controls(before, distance))
    print("changes with a later commit that mentions a review:", sum(row["commit_mentions_review"] for row in changes),
          "that say they follow up on a remark elsewhere:", {row["number"]: row["follow_up_to"] for row in changes if row["follow_up_to"]})
    lined = [row for row in extra if row["kind"] == "line"]
    print("in review texts, with a line:", len(lined), "changed again within 10 lines:", share(sum(map(near, lined)), len(lined)), "random lines:", controls(lined),
          "on the last commit:", share(sum(row["no_later_commit"] == 1 for row in lined), len(lined)))


def overlap(changes, comments, extra, guard, weakened, experiments, content):
    spoken = [row for row in comments if row["merged_pr"]] + extra
    bots, files = {row["number"] for row in spoken}, {(row["number"], row["path"]) for row in spoken if row["path"]}
    print("\n# Overlap with NeriGuard\n")
    for version in ("1.0.0", "dev"):
        mine = [row for row in guard if row["version"] == version]
        found, places = {row["number"] for row in mine}, {(row["number"], row["path"]) for row in mine}
        print(f"NeriGuard {version}: both {len(found & bots)}, only bots {len(bots - found)}, only NeriGuard {len(found - bots)}, neither {len(changes) - len(bots | found)}, findings {len(mine)}, "
              f"both by chance {len(found) * len(bots) / len(changes):.0f}")
        print(f"  files: bots {len(files)}, NeriGuard {len(places)}, the same {len(files & places)}")
    print("read side by side:", {relation: [row["number"] for row in content if row["relation"] == relation] for relation in ("same", "related", "bot_only")})
    print("confirmed findings of NeriGuard:", len(weakened), "in", len({row["number"] for row in weakened}), "changes, a bot said the same:", dict(Counter(row["bot_same"] for row in weakened)),
          "reviewed by a bot before the merge:", sum(map(reviewed, weakened)))
    unproven = [row for row in experiments if row["experiment"] != "proven"]
    print("fixes with an experiment:", len(experiments), "not proven:", len(unproven), dict(Counter(row["experiment"] for row in unproven)), "a bot said that the tests do not prove it:",
          dict(Counter(row["bot_said_tests_do_not_prove"] for row in unproven)), "reviewed before the merge:", sum(map(reviewed, unproven)), "remarks:", sum(row["comments"] + row["body_items"] for row in unproven))
    kinds = [(row["neriguard_kind_claude"], row["neriguard_kind_gpt"]) for row in comments + extra]
    print("remarks of a kind that NeriGuard reports, according to at least one model:", share(sum("yes" in pair for pair in kinds), len(kinds)))


# What still needs a person: the column for inline comments, the one for review texts, and whether findings without a place count
SCOPES = {
    "all": ("inline_open", "body", True),
    "lines": ("inline_open", "body", False),
    "inline": ("inline_open", None, False),
    "strict": ("inline_strict", "body_strict", False),
    "wide": ("inline_wide", "body", True),
}
CAREFUL = ("files", "all", "unseen")


def reading(files, way, rule, version="1_0"):
    """A function that says for one change: is it opened, how many items are there, how many lines are read, and in which files (None: all)."""
    extent, scope, fallback = rule
    inline, body, unplaced = SCOPES[scope]
    columns = [column for column in (inline, body, f"neriguard_{version}" if way == "C" else None) if column]

    def one(row):
        parts = files[row["number"]]
        open_items = row["architecture_before_merge"] if unplaced else 0
        items = sum(part[column] for part in parts for column in columns) + open_items
        whole = (fallback == "unseen" and not reviewed(row)) or (fallback == "stale" and not reviewed(row, ("head",)))
        if not whole and not items:
            return False, 0, 0, set()
        if whole or extent == "whole" or open_items:
            return True, items, row["lines"], None
        chosen = {part["path"]: part["lines"] for part in parts if any(part[column] for column in columns)}
        return True, items, sum(chosen.values()), set(chosen)
    return one


def middle(values, digits=0):
    """The 2.5 % and 97.5 % points of the resampled values."""
    values = sorted(values)
    low, high = (values[round(point * (len(values) - 1))] for point in (0.025, 0.975))
    return f"[{100 * low:.{digits}f}, {100 * high:.{digits}f}] %"


def load(name, changes, files, rounds, rule, versions=("1_0", "dev")):
    chooser = random.Random(SEED)
    draws = [chooser.choices(range(len(changes)), k=len(changes)) for _ in range(rounds)]
    full = [row["lines"] for row in changes]
    print(f"\n{name}\n  A: {len(changes)} changes, {sum(full)} lines")
    totals = [sum(full[place] for place in draw) for draw in draws]
    kept = {}
    for way, version in [("B", "1_0")] + [("C", version) for version in versions]:
        rows = [reading(files, way, rule, version)(row) for row in changes]
        opened, lines = [row[0] for row in rows], [row[2] for row in rows]
        fewer = [1 - sum(opened[place] for place in draw) / len(draw) for draw in draws]
        less = [1 - sum(lines[place] for place in draw) / total for draw, total in zip(draws, totals)]
        kept[way, version] = fewer, sum(opened), sum(lines)
        print(f"  {way}{' (dev)' if version == 'dev' else ''}: opens {sum(opened)}, {100 * (1 - sum(opened) / len(changes)):.0f} % fewer {middle(fewer)}, {sum(row[1] for row in rows)} items, "
              f"{sum(lines)} lines, {100 * (1 - sum(lines) / sum(full)):.0f} % fewer {middle(less)}")
    (alone, first, read), (both, second, more) = kept["B", "1_0"], kept["C", "1_0"]
    print(f"  C opens {second - first} more than B, {100 * (second - first) / len(changes):.1f} % of all {middle([one - two for one, two in zip(alone, both)], 1)}, and reads {more - read} lines more")


def workload(changes, files, rounds):
    print("\n# What is left to read")
    skipped = [row for row in changes if not reading(files, "B", CAREFUL)(row)[0]]
    print("\nchanges that B does not open:", len(skipped), "without any remark:", sum(not row["comments"] for row in skipped), "with resolved threads only:", sum(row["comments"] > 0 for row in skipped))
    load("careful: open threads, every remark in a review text; the whole change for a finding without a place or without a finished review", changes, files, rounds, CAREFUL)
    load("careful, without the findings that name no place", changes, files, rounds, ("files", "lines", "unseen"))
    load("only inline comments, no review texts", changes, files, rounds, ("files", "inline", "unseen"))
    load("careful, and the whole change when no bot saw the final content", changes, files, rounds, ("files", "all", "stale"))
    load("careful, every opened change is read as a whole", changes, files, rounds, ("whole", "all", "unseen"))
    load("careful, but nothing is read without a finding", changes, files, rounds, ("files", "all", ""))
    load("careful, and a resolved thread counts as open without a reply, a mark or a change nearby", changes, files, rounds, ("files", "wide", "unseen"), ("1_0",))
    load("a reply, a mark or a change nearby counts as handled, without the findings that name no place", changes, files, rounds, ("files", "strict", "unseen"), ("1_0",))
    load("careful, December only", [row for row in changes if row["merged"] >= "2026-12"], files, rounds, CAREFUL)
    load("careful, before December", [row for row in changes if row["merged"] < "2026-12"], files, rounds, CAREFUL)
    load("careful, without changes of more than 10,000 lines", [row for row in changes if row["lines"] <= 10000], files, rounds, CAREFUL)
    large = [row["lines"] for row in changes if row["lines"] > 10000]
    print("\nchanges of more than 10,000 lines:", len(large), "their lines", share(sum(large), sum(row["lines"] for row in changes)), "median of all changes:", sorted(row["lines"] for row in changes)[len(changes) // 2])
    for version in ("1_0", "dev"):
        print("NeriGuard", version.replace("_", "."), "alone:", sum(row[f"neriguard_{version}"] > 0 for row in changes), "changes,", sum(row[f"neriguard_{version}"] for row in changes), "findings, most in one change:",
              max((row[f"neriguard_{version}"], row["number"]) for row in changes))


def defect(kind):
    return kind in ("regressed", "born")


def origin(row, model):
    return row[f"{model}_intro_pr"] or row[f"{model}_intro_commit"][:9]


def attribution(changes, regressions):
    rows = {row["number"]: row for row in changes}
    print("\n# Defects that a later change fixed\n")
    population = [row["number"] for row in changes if row["in_fix_population"]]
    print("fixes:", len(population), "sample:", len(regressions), "drawn again, the same:", sorted(random.Random(SEED).sample(population, len(regressions))) == [row["fix"] for row in regressions])
    print("both models agree on the kind:", agreement([(row["claude_kind"], row["gpt_kind"]) for row in regressions]))
    print("  on whether a change brought the defect in:", agreement([(defect(row["claude_kind"]), defect(row["gpt_kind"])) for row in regressions]))
    both = [row for row in regressions if defect(row["claude_kind"]) and defect(row["gpt_kind"])]
    print("  on which one:", share(sum(origin(row, "claude") == origin(row, "gpt") for row in both), len(both)), "decided by reading the code again:", sum(row["decided"] == "second_look" for row in regressions))
    found = [row for row in regressions if defect(row["kind"])]
    known = [row for row in found if row["intro_pr"] in rows]
    inside = Counter(row["intro_pr"] for row in known)
    print("in the end:", dict(Counter(row["kind"] for row in regressions).most_common()), "from one of these changes:", len(known), "from older code or a direct push:", len(found) - len(known))
    print("they come from", len(inside), "changes, most from", inside.most_common(5), "reviewed by a bot before the merge:", sum(reviewed(rows[row["intro_pr"]]) for row in known))
    named = [row for row in known if row["bot_same"] == "yes"]
    print("a bot had named it:", dict(Counter(row["bot_same"] for row in known)), share(len(named), len(known)), interval(len(named), len(known)), "all before the merge:", all(row["bot_item_before_merge"] for row in named),
          {row["fix"]: (row["intro_pr"], row["bot_item"]) for row in named})
    print("NeriGuard had named it:", dict(Counter(row["neriguard_same"] for row in known)), interval(sum(row["neriguard_same"] == "yes" for row in known), len(known)).replace("-0", "0"))
    print("both models agree on yes, related or no:", agreement([(row["claude_bot_same"], row["gpt_bot_same"]) for row in known]),
          "on yes or not:", agreement([(row["claude_bot_same"] == "yes", row["gpt_bot_same"] == "yes") for row in known]))
    return known


def cost(changes, files, weakened, known, rounds):
    print("\n# What is missed\n")
    rows = {row["number"]: row for row in changes}
    rules = {"careful": CAREFUL, "only inline comments": ("files", "inline", "unseen"), "nothing without a finding": ("files", "all", "")}
    ways = {f"{way}, {name}": reading(files, way, rule) for name, rule in rules.items() for way in ("B", "C")}

    def seen(one, number, paths):
        opened, _, _, chosen = one(rows[number])
        return opened, opened and (chosen is None or bool(chosen & set(paths)))

    for name, one in ways.items():
        state = [seen(one, row["number"], [row["path"]]) for row in weakened]
        print(f"{name}: of the {len(weakened)} confirmed findings, change opened {sum(opened for opened, _ in state)}, file read {sum(read for _, read in state)}")
    for name, one in ways.items():
        state = [seen(one, row["intro_pr"], (row["claude_path"], row["gpt_path"])) for row in known]
        closed, unread = sum(not opened for opened, _ in state), sum(not read for _, read in state)
        print(f"{name}: change with the defect not opened {share(closed, len(known))} {interval(closed, len(known))}, file with the defect not read {share(unread, len(known))} {interval(unread, len(known))}")
    print("\nDefects of the same change are found or missed together, so these intervals draw changes. Beside it: opening as many changes, the largest first, without any tool.")
    inside = Counter(row["intro_pr"] for row in known)
    origins = sorted(inside)
    draws = [random.Random(SEED + step).choices(origins, k=len(origins)) for step in range(rounds)]
    largest = [row["number"] for row in sorted(changes, key=lambda row: (-row["lines"], row["number"]))]
    for name, one in ways.items():
        opened = {row["number"] for row in changes if one(row)[0]}
        by_size = set(largest[:len(opened)])
        missed = [sum(inside[number] for number in draw if number not in opened) / sum(inside[number] for number in draw) for draw in draws]
        gap = [sum(inside[number] * ((number not in by_size) - (number not in opened)) for number in draw) / sum(inside[number] for number in draw) for draw in draws]
        print(f"{name}: opens {len(opened)}, misses {sum(inside[number] for number in origins if number not in opened)} of {len(known)} {middle(missed)} from {sum(number not in opened for number in origins)} of {len(origins)} changes; "
              f"by size {sum(inside[number] for number in origins if number not in by_size)} from {sum(number not in by_size for number in origins)}, difference {middle(gap)}; "
              f"at random about {len(known) * (1 - len(opened) / len(changes)):.0f}")


def additions(comments, extra, changes, guard, labels):
    print("\n# What each side adds\n")
    spoken = [row for row in comments if row["merged_pr"]] + extra
    print("remarks on merged changes:", len(spoken), "about something else than tests, gates, CI and build:", share(sum(row["category"] not in CHECKS + ("ci_other",) for row in spoken), len(spoken)))
    rows = {row["number"]: row for row in changes}
    quiet = [number for number in {row["number"] for row in guard if row["version"] == "1.0.0"} if not any(rows[number][name] for name in ("comments", "body_items", "architecture_items"))]
    print("changes with a finding of NeriGuard 1.0.0 and no remark of a bot:", len(quiet), "reviewed by a bot before the merge:", sum(reviewed(rows[number]) for number in quiet))
    print("findings of NeriGuard 1.0.0:", dict(Counter(row["rule"] for row in guard if row["version"] == "1.0.0").most_common()))
    real = sum(row["label"] == "weakened" for row in labels)
    print("findings that were read:", len(labels), dict(Counter(row["label"] for row in labels)), "confirmed:", share(real, len(labels)), interval(real, len(labels)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA / "review_load", help="folder with the tables")
    parser.add_argument("--rounds", type=int, default=2000, help="how often the changes are drawn again for the intervals")
    given = parser.parse_args()
    changes, comments, extra = (table(given.data, name) for name in ("review_bots.tsv", "review_comments.tsv", "review_body_items.tsv"))
    guard, weakened = table(given.data, "neriguard_findings.tsv"), table(given.data, "weakened.tsv")
    files = defaultdict(list)
    for part in table(given.data, "review_files.tsv"):
        files[part["number"]].append(part)
    coverage(changes)
    remarks(comments, extra)
    effect(comments, extra, changes)
    overlap(changes, comments, extra, guard, weakened, table(given.data, "fix_experiments.tsv"), table(given.data, "content_overlap.tsv"))
    workload(changes, files, given.rounds)
    known = attribution(changes, table(given.data, "regressions.tsv"))
    cost(changes, files, weakened, known, given.rounds)
    additions(comments, extra, changes, guard, table(given.data, "neriguard_labels.tsv"))
