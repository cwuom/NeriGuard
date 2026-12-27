"""The static check: compare two commits without running anything of them."""

from dataclasses import replace

from .concealment import concealed
from .config import NAME, Config, matches, parse
from .findings import RULES
from .gitrepo import GitError, Repository, run_git
from .ratchet import settings, together
from .weakening import weakened


PARTS = {"weakening": weakened, "ratchet": settings, "concealment": concealed}


def settings_at(root, commit):
    """Return the settings as they stand in a commit; a project without neriguard.toml gets the defaults."""
    try:
        text = run_git(root, "show", f"{commit}:{NAME}")
    except GitError:
        return Config()
    return parse(text, f"{NAME} at {commit[:12]}", RULES)


def compare(root, base, head, title="", config=None, parts=tuple(PARTS)):
    """Return (repository, settings, findings) for the change from base to head.

    The settings come from the base: a change that edits them is judged by the old ones.
    """
    config = config or settings_at(root, base)
    watched = [entry.file for entry in (*config.limits, *config.lists)]
    repository = Repository(root, base, head, more=lambda path: any(matches(path, one) for one in watched))
    found = [finding for part in parts for finding in PARTS[part](repository, config)]
    if "ratchet" in parts:
        found += together(repository, config, title)
    # A project may set the level of a rule as a whole; otherwise each finding has its own
    levels = [(finding, config.level(finding.rule, finding.decide)) for finding in found if not config.ignored(finding.path)]
    return repository, config, [replace(finding, decide=level == "decide") for finding, level in levels if level != "off"]
