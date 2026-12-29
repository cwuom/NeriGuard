"""The evidence report: one JSON document per command, and Markdown made from any number of them."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets

from . import __version__
from .findings import RULES


SCHEMA = 1
VERDICTS = {
    "check": {True: "needs a decision", False: "no check was relaxed, switched off or hidden"},
    "audit": {True: "some tests check nothing", False: "no test was found that checks nothing"},
    "verify": {True: "stopped", False: "nothing speaks against the change"},
}


HEADINGS = {"check": "Static check", "audit": "All tests", "verify": "Tests against the other version"}


def plain(text):
    """One line without control characters: names and settings of a change may contain anything."""
    return " ".join(re.sub(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]+', " ", str(text)).split())[:400]


def code(text):
    # HTML, links and @names are only text inside a code span
    return "`" + plain(text).replace("`", "'") + "`"


def document(command, base, head, title, intent, config, seconds, **rest):
    return {
        "tool": "NeriGuard", "version": __version__, "schema": SCHEMA, "command": command, "base": base, "head": head, "title": plain(title), "intent": intent,
        "config": {"source": config.source, "sha256": config.digest}, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seconds": round(seconds, 1), **rest}


def from_findings(findings):
    return [{"rule": one.rule, "level": "decide" if one.decide else "look", "path": plain(one.path), "line": one.line, "text": plain(one.text)} for one in findings]


def stops(report):
    """Whether a report should fail the check."""
    return any(one["level"] == "decide" for one in report.get("findings", ())) or any(one["blocking"] for one in report.get("evidence", ()))


def grouped(names, classes=12, tests=4):
    """List tests below their class or file; one cause often fails a whole class, and that should stay readable."""
    groups = {}
    for name in names:
        test, _, text = plain(name).partition(": ")
        owner, _, method = test.rpartition(".")
        # A name with spaces is a sentence; no class name has one
        while " " in owner or "/" in owner:
            owner, _, first = owner.rpartition(".")
            method = f"{first}.{method}"
        groups.setdefault(owner.rsplit(".", 1)[-1], []).append(f"{method}: {text}" if text else method)
    lines = []
    for owner, found in list(groups.items())[:classes]:
        lines.append(f"- **{owner.replace('*', '') or 'Files'}** ({len(found)})")
        lines += [f"  - {code(entry[:220])}" for entry in found[:tests]]
        if len(found) > tests:
            lines.append(f"  - … and {len(found) - tests} more")
    if len(groups) > classes:
        lines.append(f"- … and {len(groups) - classes} more classes")
    return lines


def static_part(report):
    lines = []
    for level, heading in (("decide", "Needs a decision"), ("look", "Worth a look")):
        chosen = [one for one in report["findings"] if one["level"] == level]
        if chosen:
            lines += [f"## {heading}", ""]
        for rule in dict.fromkeys(one["rule"] for one in chosen):
            title, way_out = RULES.get(rule, (rule, ""))
            entries = [one for one in chosen if one["rule"] == rule]
            lines += [f"**{title}** ({len(entries)}). {way_out}", ""]
            for one in entries[:15]:
                place = one["path"] + (f":{one['line']}" if one["line"] else "")
                lines.append(f"- {code(place)} {code(one['text'])}")
            if len(entries) > 15:
                lines.append(f"- … and {len(entries) - 15} more")
            lines.append("")
    return lines or [f"{VERDICTS[report['command']][False].capitalize()}.", ""]


PROOF = {
    "proven": "a test fails without the fix and passes with it", "refuted": "the tests of this fix also pass without it",
    "proven-in-part": "a test fails when the fix is taken out of the functions that were there before; without its new declarations the tests do not compile",
    "unnoticed": "the fix can be taken out of the functions that were there before, and no test notices",
    "unprovable": "not provable with these tests", "unconfirmed": "a test fails without the fix; nobody checked that it passes with it", "no-test": "there is no test to try without the fix",
    "interrupted": "nobody knows, the tests broke off before they had said it",
    "text-only": "without the fix only tests fail that search the text of the source, and they run nothing of it"}


def number_of(count, name):
    return f"{count} {name}{'' if count == 1 else 's'}"


def wrong_part(asked):
    """Say in one paragraph what came out when the code gave wrong answers to the new tests."""
    if asked["problem"]:
        return f"**Wrong answers of the code:** no conclusion, because {plain(asked['problem'])}."
    said = [f"{number_of(len(asked['changed']), 'function')} {'was' if len(asked['changed']) == 1 else 'were'} made to give the new and edited tests wrong answers. {number_of(asked['noticed'], 'test')} failed then, as {'it' if asked['noticed'] == 1 else 'they'} should, and {asked['passed']} still passed."]
    if asked["not_tried"]:
        said.append(f"Nobody knows about {number_of(len(asked['not_tried']), 'more test')}, for example {code(asked['not_tried'][0])}.")
    return f"**Wrong answers of the code:** {' '.join(said)}"


def dynamic_part(report):
    lines = []
    if report.get("regression_proof") in PROOF:
        lines += [f"**Regression proof:** {PROOF[report['regression_proof']]}.", ""]
    for one in report["evidence"]:
        lines += [f"## {'❌ ' if one['blocking'] else ''}{one['title']}", "", one["explanation"], "", *grouped(one["tests"]), ""]
        for heading, entries in one.get("lines", {}).items():
            lines += [heading, "", *(f"- {code(entry)}" for entry in entries[:15]), *([f"- … and {len(entries) - 15} more"] if len(entries) > 15 else []), ""] if entries else []
    asked = report.get("wrong_answers")
    if asked:
        lines += [wrong_part(asked), ""]
    elif not report["evidence"]:
        lines += ["No runnable test and shipped code changed together, so there is nothing to compare.", ""]
    deleted = report.get("deleted_tests", {})
    if deleted.get("tests"):
        lines += [f"Deleted tests: {deleted['tests']}; replayed on the new code, {deleted['passed']} pass, {len(deleted['failed'])} fail, "
                  f"{deleted['unclear']} gave no clear result.", ""]
    if report.get("runs"):
        lines += ["| Experiment | Tool | Passed | Failed | Only fit the other version | Seconds |", "|---|---|---:|---:|---:|---:|"]
        lines += [f"| {one['experiment']} | {plain(one['tool'])} | {one['passed']} | {one['failed']} | {one['unusable'] + len(one['not_compiling'])} | {one['seconds']:.0f} |"
                  for one in report["runs"]]
        lines.append("")
    return lines


def markdown(reports):
    """Return one Markdown report for all of these JSON documents."""
    lines = []
    for report in reports:
        if report.get("schema") != SCHEMA or report.get("tool") != "NeriGuard":
            raise ValueError("this is not a report of this version of NeriGuard")
        if len(reports) > 1:
            lines += [f"# {HEADINGS[report['command']]}: {VERDICTS[report['command']][stops(report)]}", ""]
        lines += dynamic_part(report) if report["command"] == "verify" else static_part(report)
        did = "looked at" if report["command"] == "audit" else f"compared {code(report['base'][:12])} with"
        lines += [f"<sub>NeriGuard {plain(report['version'])} {did} {code(report['head'][:12])} in {report['seconds']:.0f} s, "
                  f"settings: {code(report['config']['source'])}.</sub>", ""]
    return "\n".join(lines)


def message(text):
    return plain(text).replace("%", "%25")


def property_of(text):
    return message(text).replace(":", "%3A").replace(",", "%2C")


def publish(report, text, output=None):
    """Print a report; on GitHub Actions also add it to the summary of the job and mark the lines."""
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            summary.write(text + "\n")
    if not os.environ.get("GITHUB_ACTIONS"):
        print(text)
        return
    # The report contains text of the pull request: keep Actions from taking a line of it for a command. Nobody can guess the token
    token = secrets.token_hex(16)
    print(f"::stop-commands::{token}\n{text}\n::{token}::")
    for one in [one for one in report.get("findings", ()) if one["level"] == "decide"][:20]:
        line = f",line={one['line']}" if one["line"] else ""
        print(f"::error file={property_of(one['path'])}{line},title={property_of(RULES[one['rule']][0])}::{message(one['text'])}")
    for one in [one for one in report.get("evidence", ()) if one["blocking"]][:20]:
        print(f"::error title={property_of(one['title'])}::{message('; '.join(one['tests'][:3]) or one['explanation'])}")
