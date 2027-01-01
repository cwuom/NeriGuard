"""The static check: compare two commits without running anything of them."""

from dataclasses import replace

from .concealment import concealed
from .config import NAME, Config, matches, parse
from .at_risk import at_risk
from .findings import LEVELED
from .fitted import fitted
from .gitrepo import Repository, run_git
from .ratchet import settings, together
from .rust import file_of
from .reflection import reflected_data
from .saved import saved_data
from .unreached import unreached
from .weakening import weakened


def saved(repository, config):
    return saved_data(repository, config) + reflected_data(repository, config)


PARTS = {"weakening": weakened, "ratchet": settings, "concealment": concealed, "fitted": fitted, "saved": saved, "at-risk": at_risk}


def settings_at(root, commit):
    """Return the settings as they stand in a commit; a project without neriguard.toml gets the defaults."""
    # Only a missing file means defaults; when git cannot read it, nobody knows the settings
    if not run_git(root, "ls-tree", "--full-tree", commit, "--", NAME):
        return Config()
    return parse(run_git(root, "show", f"{commit}:{NAME}"), f"{NAME} at {commit[:12]}", LEVELED)


def compare(root, base, head, title="", config=None, parts=tuple(PARTS)):
    """Return (repository, settings, findings) for the change from base to head.

    The settings come from the base: a change that edits them is judged by the old ones.
    """
    config = config or settings_at(root, base)
    watched = [entry.file for entry in (*config.limits, *config.lists)]
    repository = Repository(root, base, head, more=lambda path: any(matches(path, one) for one in watched), mixed=config.mixed)
    found = [finding for part in parts for finding in PARTS[part](repository, config)]
    if "ratchet" in parts:
        found += together(repository, config, title)
    if "fitted" in parts:
        found += unreached(repository, config, title)
    # A project may set the level of a rule as a whole; otherwise each finding has its own
    levels = [(finding, config.level(finding.rule, finding.decide)) for finding in found if not config.ignored(finding.path)]
    return repository, config, [replace(finding, path=file_of(finding.path), decide=level == "decide") for finding, level in levels if level != "off"]
