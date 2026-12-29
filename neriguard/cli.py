"""Command line of NeriGuard.

Exit codes: 0 nothing to decide, 1 a finding needs a decision, 2 the check itself could not run.
"""

import argparse
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import time

from . import __version__
from . import audit, check, evidence, history, report
from .config import NAME, ConfigError, parse
from .findings import RULES
from .gitrepo import GitError, commit_of, merge_base, run_git


def arguments_of(argv):
    parser = argparse.ArgumentParser(prog="neriguard", description="Find changes that make tests or checks pass without making the code better.")
    parser.add_argument("--version", action="version", version=f"NeriGuard {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, text):
        added = commands.add_parser(name, help=text, description=text)
        added.add_argument("--root", type=Path, default=Path("."), help="folder of the repository")
        added.add_argument("--config", type=Path, help=f"use this file instead of the {NAME} of the base commit")
        return added

    def comparing(name, text):
        added = command(name, text)
        added.add_argument("--base", default=os.environ.get("NERIGUARD_BASE", "origin/main"), help="branch or commit that the change goes into")
        added.add_argument("--title", default=os.environ.get("NERIGUARD_TITLE", os.environ.get("PR_TITLE", "")), help="title of the pull request; it says whether this is a fix or a refactor")
        added.add_argument("--json", type=Path, metavar="FILE", help="also write the report as JSON")
        added.add_argument("--exact-base", action="store_true", help="--base is already the commit to compare with, not a branch to find the merge base of")
        added.add_argument("--no-fail", action="store_true", help="report findings but exit with 0")
        return added

    static = comparing("check", "Compare two commits without running anything of them.")
    static.add_argument("--head", default="HEAD")
    static.add_argument("--only", action="append", choices=tuple(check.PARTS), help="run only this part; may be repeated")
    dynamic = comparing("verify", "Run the changed tests against the other version of the code. The checkout has to be clean.")
    dynamic.add_argument("--plan", action="store_true", help="only print compare=true or compare=false")
    dynamic.add_argument("--no-control", action="store_true", help="do not run failed tests again where they belong")
    dynamic.add_argument("--logs", type=Path, help="folder for the output of the test tools; it has to be outside of the checkout or ignored by git")
    past = command("history", "Run the static check over the last merged changes.")
    past.add_argument("--head", default="HEAD")
    past.add_argument("--last", type=int, default=100, help="number of commits on the first-parent line")
    past.add_argument("--jobs", type=int, default=2)
    past.add_argument("--json", type=Path, metavar="FILE")
    whole = command("audit", "Look through all tests of a commit for those that check nothing.")
    whole.add_argument("--head", default="HEAD")
    whole.add_argument("--jobs", type=int, default=4)
    whole.add_argument("--json", type=Path, metavar="FILE")
    whole.add_argument("--fail", action="store_true", help="exit with 1 when a test needs a decision")
    merge = commands.add_parser("report", help="Merge JSON reports into one Markdown report.")
    merge.add_argument("files", nargs="+", type=Path)
    merge.add_argument("--output", type=Path, help="write to this file instead of the terminal")
    return parser.parse_args(argv)


def chosen_config(arguments):
    return parse(arguments.config.read_text(encoding="utf-8"), str(arguments.config), RULES) if arguments.config else None


def top_of(root):
    """Return the top folder of a repository: git names files from there, wherever the command was started."""
    try:
        return Path(run_git(root, "rev-parse", "--show-toplevel").strip())
    except GitError:
        # A bare repository has no such folder
        return root


def base_of(arguments, root, head):
    return commit_of(root, arguments.base) if arguments.exact_base else merge_base(root, arguments.base, head)


def run_check(arguments):
    started = time.monotonic()
    root = top_of(arguments.root)
    base = base_of(arguments, root, arguments.head)
    repository, config, findings = check.compare(root, base, arguments.head, arguments.title, chosen_config(arguments), tuple(arguments.only or check.PARTS))
    done = report.document("check", repository.base, repository.head, arguments.title, config.intent(arguments.title), config, time.monotonic() - started,
                           parts=list(arguments.only or check.PARTS), findings=report.from_findings(findings))
    return finish(arguments, done)


def run_verify(arguments):
    started = time.monotonic()
    root = Path(run_git(arguments.root, "rev-parse", "--show-toplevel").strip())
    base = base_of(arguments, root, "HEAD")
    config = chosen_config(arguments) or check.settings_at(root, base)
    logs = arguments.logs.resolve() if arguments.logs else Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / f"neriguard-{os.getpid()}"
    verification = evidence.Verification(root, base, arguments.title, config, logs, control=not arguments.no_control, say=lambda text: print(text, file=sys.stderr, flush=True))
    if arguments.plan:
        print(f"compare={'true' if verification.worthwhile() else 'false'}")
        return 0
    unsaved = run_git(root, "status", "--porcelain", "--untracked-files=no").strip() or "\n".join(
        evidence.in_the_way(root, verification.workspace, evidence.flat(verification.repository.changes)))
    # git keeps quiet about edits in files that somebody marked with update-index --assume-unchanged or --skip-worktree
    marked = {line[2:] for line in run_git(root, "ls-files", "-v", "-z").split("\0") if line[:1].islower() or line[:1] == "S"}
    unsaved = unsaved or "\n".join(f"{path} (marked with git update-index)" for path in sorted(marked & evidence.flat(verification.repository.changes)))
    if unsaved:
        print("Commit or move your own changes first: this check swaps files of the checkout. If an earlier run was killed, these may be its "
              f"leftovers: `git restore .` puts tracked files back, the others can go.\n{unsaved}", file=sys.stderr)
        return 2
    try:
        verification.run()
    finally:
        for path, copy in verification.workspace.kept:
            print(f"{path} changed while the tests ran. This check put its own version back; the other one is in {copy}", file=sys.stderr)
    findings, proof = evidence.judge(verification)
    done = report.document("verify", verification.base, verification.repository.head, arguments.title, config.intent(arguments.title), config, time.monotonic() - started,
                           regression_proof=proof, control=not arguments.no_control, evidence=findings,
                           deleted_tests={**verification.deleted, "failed": evidence.named(verification.deleted["failed"])}, parts=verification.parts(), runs=verification.runs)
    return finish(arguments, done)


def finish(arguments, done):
    done["stops"] = report.stops(done)
    report.publish(done, report.markdown([done]), arguments.json)
    # Nothing was found out, which is neither a pass nor something to decide
    if any(one["kind"] == "interrupted" for one in done.get("evidence", ())):
        return 2
    return 1 if done["stops"] and not arguments.no_fail else 0


def run_history(arguments):
    records = history.replay(top_of(arguments.root), arguments.head, arguments.last, chosen_config(arguments), arguments.jobs)
    if arguments.json:
        history.dump(records, arguments.json)
    print(history.summary(records))
    return 2 if records and all("error" in record for record in records) else 0


def run_audit(arguments):
    started = time.monotonic()
    root = top_of(arguments.root)
    config = chosen_config(arguments) or check.settings_at(root, arguments.head)
    count, findings = audit.audit(root, arguments.head, config, arguments.jobs)
    commit = commit_of(root, arguments.head)
    done = report.document("audit", commit, commit, "", "", config, time.monotonic() - started, tests=count, findings=report.from_findings(findings))
    done["stops"] = arguments.fail and report.stops(done)
    print(audit.summary(count, findings) + "\n")
    report.publish(done, report.markdown([done]), arguments.json)
    return 1 if done["stops"] else 0


def run_report(arguments):
    text = report.markdown([json.loads(path.read_text(encoding="utf-8")) for path in arguments.files])
    if arguments.output:
        arguments.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


def main(argv=None):
    arguments = arguments_of(argv)
    # Put the checkout back before the process ends
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    # Not every console knows the symbols of the report
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        return {"check": run_check, "verify": run_verify, "history": run_history, "audit": run_audit, "report": run_report}[arguments.command](arguments)
    except (ConfigError, GitError, OSError, ValueError, RecursionError) as error:
        text = report.message(f"{type(error).__name__}: {error}")
        print(f"::error title=NeriGuard::the check could not run: {text}" if os.environ.get("GITHUB_ACTIONS") else f"neriguard: the check could not run: {text}", file=sys.stderr)
        return 2
