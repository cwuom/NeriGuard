"""Find tests that a build no longer has a place for, and tests that run with another version of a library than the program."""

import re

from .collected import glob, mask_comments
from .findings import Finding
from .gradle_tasks import SCRIPT
from .source import match_braces


# {file that lists the parts of a project: how it names them}
LISTS = (
    (re.compile(r'(?:^|/)settings\.gradle(?:\.kts)?$'), re.compile(r'\binclude(?:Build)?\b\s*\(?((?:\s*,?\s*["\'][^"\'\n]+["\'])+)')),
    (re.compile(r'(?:^|/)Cargo\.toml$'), re.compile(r'^[ \t]*members[ \t]*=[ \t]*\[([^\]]*)\]', re.MULTILINE)),
    (re.compile(r'(?:^|/)package\.json$'), re.compile(r'"workspaces"\s*:\s*(?:\{\s*"packages"\s*:\s*)?\[([^\]]*)\]')),
    (re.compile(r'(?:^|/)pnpm-workspace\.ya?ml$'), re.compile(r'^packages:[ \t]*\n((?:[ \t]*-[^\n]*\n?)+)', re.MULTILINE)),
    (re.compile(r'(?:^|/)pom\.xml$'), re.compile(r'<module>([^<]+)</module>')),
    (re.compile(r'(?:^|/)go\.work$'), re.compile(r'^use\s*(\([^)]*\)|[^\n(]+)', re.MULTILINE)),
)
NAME = re.compile(r'[\w.@*{},:!/-]+')
# implementation("air:pricing:1.0") and testImplementation 'air:pricing:2.0'
DEPENDS = re.compile(r'\b(test\w*|implementation|api|runtimeOnly|compileOnly)\s*\(?\s*["\']([\w.-]+:[\w.-]+):([\w.+-]+)["\']')
FORCES = re.compile(r'\b(?:force|useTarget)\s*\(?\s*["\']([\w.-]+:[\w.-]+):([\w.+-]+)["\']')
PINNED = re.compile(r'^[ \t]*([\w.-]+)(?:\[[^\]]*\])?[ \t]*==[ \t]*([\w.!+-]+)', re.MULTILINE)
FOR_THE_PROGRAM, FOR_THE_TESTS = re.compile(r'(?:^|/)requirements(?:[-_/](?:base|main|prod\w*))?\.txt$'), re.compile(r'(?:^|/)(?:requirements[-_/](?:dev\w*|tests?|ci)|(?:dev|tests?)[-_]requirements)\.txt$')


def listed(path, text):
    """Return the folders that a file names as parts of the project, or None for a file without such a list."""
    for file, names in LISTS:
        if file.search(path):
            folder, text, found = path.rpartition("/")[0], text if path.endswith(".xml") else re.sub(r'(?m)(?<!:)//.*$|^[ \t]*#.*$', "", text), set()
            for match in names.finditer(text):
                for name in NAME.findall(match[1]):
                    name = name.replace(":", "/") if "gradle" in path else name
                    found.add("/".join(filter(None, [folder, name.removeprefix("./").strip("/")])))
            return found - {folder}
    return None


def lost_modules(repository, config):
    """A part of the project that has tests is no longer built. One that moved or is gone has none left where it was."""
    found = []
    for old, new in repository.changes:
        was, now = listed(old, repository.before(old) or "") if old else None, listed(new, repository.after(new) or "") if new else None
        for name in sorted(was - now) if was and now is not None else ():
            pattern, others = glob(f"{name}/**"), [one for one in (glob(f"{other}/**") for other in now) if one]
            left = [path for path in repository.tree(repository.head) if config.is_test(path) and pattern and pattern.fullmatch(path) and not any(one.fullmatch(path) for one in others)]
            if left:
                found.append(Finding("relaxed-build", new, 0, f"{name} is no longer a part of the build, and its tests are still there: {left[0].rsplit('/', 1)[-1]}" + (f" and {len(left) - 1} more" if len(left) > 1 else "")))
    return found


def versions(repository, commit):
    """Return (versions that the program gets, versions that only the tests get), each as {library: {version}}, and where the latter stand."""
    ours, theirs, where = {}, {}, {}
    for path, text in repository.matching(commit, lambda name: SCRIPT.search(name) is not None or FOR_THE_PROGRAM.search(name) or FOR_THE_TESTS.search(name)).items():
        if not SCRIPT.search(path):
            tests = FOR_THE_TESTS.search(path) is not None
            for name, version in PINNED.findall(text):
                (theirs if tests else ours).setdefault(name.lower(), set()).add(version)
                where.setdefault((name.lower(), version), path) if tests else None
            continue
        text = mask_comments(text)
        forced = [(match, " ".join(text[text.rfind("\n", 0, start) + 1:start] for start, end in match_braces(text).items() if start < match.start() < end)) for match in FORCES.finditer(text)]
        for kind, name, version in [*DEPENDS.findall(text), *(("test" if re.search(r'\btest\w*', around) else "all", match[1], match[2]) for match, around in forced)]:
            tests = kind.startswith("test")
            (theirs if tests else ours).setdefault(name, set()).add(version)
            where.setdefault((name, version), path) if tests else None
    return ours, theirs, where


def other_versions(repository):
    """The tests run with another version of a library than the program, so they say nothing about it."""
    if not any(new and (SCRIPT.search(new) or FOR_THE_PROGRAM.search(new) or FOR_THE_TESTS.search(new)) for _, new in repository.changes):
        return []

    def apart(commit):
        ours, theirs, where = versions(repository, commit)
        return {(name, version): (min(ours[name]), where[name, version]) for name, its in theirs.items() if name in ours for version in its - ours[name]}

    known = apart(repository.base)
    return [Finding("relaxed-build", where, 0, f"the tests run with {name} {version} and the program with {ours}") for (name, version), (ours, where) in sorted(apart(repository.head).items()) if (name, version) not in known]
