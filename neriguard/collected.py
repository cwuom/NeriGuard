"""Compare which test files the tools of a project look for: a smaller folder, a narrower pattern or another engine leaves the rest out without a word."""

import re

from .findings import Finding
from .gradle_tasks import SCRIPT
from .outline import mask_script
from .workflows import INSTALLED, MENTIONS, ONLY_ASKS, PRINTED, TAKES_PLACES, commands, places_of, triggers


SCRIPT_FILE = r'\.[cm]?[jt]sx?'
# {tool: the test files that it finds by itself}
FINDS = {
    "pytest": re.compile(r'(?:^|/)(?:test_[^/]*|[^/]*_test)\.py$'),
    "jest": re.compile(rf'\.(?:test|spec){SCRIPT_FILE}$|(?:^|/)__tests__/.*{SCRIPT_FILE}$'),
    "vitest": re.compile(rf'\.(?:test|spec){SCRIPT_FILE}$'),
    "go test": re.compile(r'_test\.go$'),
    "maven": re.compile(r'(?:^|/)src/test/.*(?:/Test[^/]*|Tests?|TestCase)\.(?:java|kt)$'),
}
STARTS = re.compile(r'^\.github/(?:workflows/.*\.ya?ml|actions/.*\.ya?ml|scripts/.*\.sh)$|(?:^|/)(?:Makefile|[Jj]ustfile|package\.json|tox\.ini|noxfile\.py)$|^(?:ci|scripts?)/.*\.sh$')
SETTINGS = {
    "pytest": re.compile(r'(?:^|/)(?:pytest\.ini|pyproject\.toml|tox\.ini|setup\.cfg)$'),
    "jest": re.compile(r'(?:^|/)(?:jest(?:\.\w+)*\.config\.\w+|jest\.config\.\w+|package\.json)$'),
    "vitest": re.compile(r'(?:^|/)(?:vitest|vite)(?:\.\w+)*\.config\.\w+$|(?:^|/)(?:vitest|vite)\.config\.\w+$'),
    "maven": re.compile(r'(?:^|/)pom\.xml$'),
}
LISTS = {"jest": re.compile(r'\b(?:testMatch)["\']?\s*:\s*(?=\[)'), "vitest": re.compile(r'\b(?:include)["\']?\s*:\s*(?=\[)')}
QUOTED = re.compile(r'"([^"\n]*)"|\'([^\'\n]*)\'|`([^`\n]*)`')
TEST_TARGET = re.compile(r'\.testTarget\s*\(\s*name\s*:\s*"([^"]+)"(?:[^()]*?\bpath\s*:\s*"([^"]+)")?')
JUPITER, FOURTH = re.compile(r'\borg\.junit\.jupiter\.'), re.compile(r'\borg\.junit\.Test\b|\borg\.junit\.\*')


def glob(pattern):
    """Return the expression for a pattern as JavaScript and Maven write it: **/*.{test,spec}.ts or ?(*.)+(spec|test).[jt]s."""
    found, index, closers = "", 0, []
    pattern = re.sub(r'^(?:<rootDir>/|\./|/)', "", pattern)
    while index < len(pattern):
        one, ahead = pattern[index], pattern[index:index + 3]
        if ahead == "**/":
            found, index = found + r'(?:[^/]+/)*', index + 3
        elif ahead[:2] == "**":
            found, index = found + ".*", index + 2
        elif one in "?+@*!" and ahead[1:2] == "(":
            closers.append(")" + {"?": "?", "+": "+", "*": "*"}.get(one, ""))
            found, index = found + "(?:", index + 2
        elif one == "{" or one == "(":
            closers.append(")")
            found, index = found + "(?:", index + 1
        elif one in ")}" and closers:
            found, index = found + closers.pop(), index + 1
        elif one in ",|" and closers:
            found, index = found + "|", index + 1
        elif one == "[" and "]" in pattern[index:]:
            end = pattern.index("]", index)
            found, index = found + "[" + pattern[index + 1:end].replace("!", "^", 1).replace("\\", "") + "]", end + 1
        else:
            found, index = found + {"*": "[^/]*", "?": "[^/]"}.get(one, re.escape(one)), index + 1
    try:
        return re.compile(found + ")" * len(closers))
    except re.error:
        return None


def patterns(tool, text):
    """Return the patterns that a settings file sets, [] for none, or None when it does not say them in plain words."""
    if tool == "maven":
        listed = re.findall(r'<include>\s*([^<]+?)\s*</include>', "".join(re.findall(r'<artifactId>maven-(?:surefire|failsafe)-plugin</artifactId>.*?</plugin>', re.sub(r'<!--.*?-->', "", text, flags=re.DOTALL), re.DOTALL)))
        return [one if "/" in one else f"**/{one}" for one in listed]
    masked, found = mask_script(text), []
    for match in LISTS[tool].finditer(masked) if tool in LISTS else ():
        opening = masked.rfind("{", 0, match.start())
        # coverage: { include: [...] } is about something else
        if tool == "vitest" and not re.search(r'\btest["\']?\s*:\s*$', masked[max(0, opening - 40):opening]) and re.search(r'\w["\']?\s*:\s*$', masked[max(0, opening - 40):opening]):
            continue
        end = masked.find("]", match.end())
        inside = masked[match.end() + 1:end]
        if re.search(r'\w', re.sub(r'(["\'`])_*\1', "", inside)):
            return None
        found += [next(filter(None, one), "") for one in QUOTED.findall(text[match.end():end])]
    return found


def in_ini(text, key):
    """Return the words behind a key of an ini or toml file, or None without it."""
    match = re.search(rf'^[ \t]*{key}[ \t]*=[ \t]*((?:\[[^\]]*\])|[^\n]*(?:\n[ \t]+[^\n]+)*)', re.sub(r'^[ \t]*[#;].*$', "", text, flags=re.MULTILINE), re.MULTILINE)
    return [word for word in re.split(r'[\s,"\'\[\]]+', match[1]) if word] if match else None


def finds(tool, files, settings, named=False):
    """Return the files that a tool finds by its settings, or None when nobody can tell. named tells whether its command names folders."""
    if tool == "pytest":
        paths, names = (next((one for _, text in sorted(settings.items()) if (one := in_ini(text, key)) is not None), None) for key in ("testpaths", "python_files"))
        found = {path for path in files if FINDS[tool].search(path)} if not names else {path for path in files if path.endswith(".py") and any(glob(one).fullmatch(path.rsplit("/", 1)[-1]) for one in names if glob(one))}
        return {path for path in found if any(f"{path}/".startswith(f"{one.rstrip('/').removeprefix('./')}/") or "*" in one for one in paths)} if paths and not named else found
    listed = {path: patterns(tool, text) for path, text in settings.items()} if tool in SETTINGS else {}
    if None in listed.values():
        return None
    default = {path for path in files if FINDS[tool].search(path)}
    if not any(listed.values()):
        return default
    found = set()
    for path, wanted in listed.items():
        folder = path.rpartition("/")[0]
        inside = [one for one in files if one.startswith(folder and folder + "/")]
        found |= {one for one in inside for each in filter(None, map(glob, wanted)) if each.fullmatch(one[len(folder) + bool(folder):])}
    return found


def folders(tool, rest, tree):
    """Return the folders and files that a command names, or None when it runs everything or does not tell."""
    if re.search(r'\$|\{\{|\*', rest):
        return None
    if tool == "go test":
        named = [word for word in rest.split() if word.startswith(("./", "../")) or word == "."]
        return None if not named or "./..." in named else [word.removeprefix("./").removesuffix("...").rstrip("/") for word in named]
    named = places_of(rest, tree)
    # pytest looks at testpaths only when its command names nothing
    return [""] if tool == "pytest" and "." in rest.split() else None if named == ["."] else named


def runs(repository, commit, tree):
    """Return {tool: [folders of a command or None]} for everything that the files of a commit start."""
    files = repository.matching(commit, lambda name: STARTS.search(name) is not None)
    asked = {path for path, text in files.items() if path.startswith(".github/workflows/") and triggers(text)}
    found = {}
    for path, text in files.items():
        if path.startswith(".github/workflows/") and asked and path not in asked:
            continue
        for line in commands(text):
            if MENTIONS.match(line) and not path.endswith("package.json") or ONLY_ASKS.search(line):
                continue
            line = " ".join(re.sub(r'["\',()]', " ", INSTALLED.sub("", PRINTED.sub("", line))).split())
            for match in TAKES_PLACES.finditer(line):
                found.setdefault(match[1], []).append(folders(match[1], match[2], tree))
    return found


def below(path, places):
    return places is None or any(f"{path}/".startswith(f"{place}/") or not place or f"/{place}/" in f"/{path}" for place in places)


def reached(tool, files, settings, places):
    found = [(finds(tool, files, settings, one is not None), one) for one in places]
    return None if any(paths is None for paths, _ in found) else {path for paths, one in found for path in paths if below(path, one)}


def narrowed(repository, config):
    """Return the findings about test files that a tool found before the change, that are still there, and that it does not find now."""
    changed = [new for _, new in repository.changes if new]
    watched = [path for path in changed if STARTS.search(path) or any(one.search(path) for one in SETTINGS.values())]
    found = []
    if watched:
        names = repository.names(repository.head)
        both = names | {path[:index] for path in names for index in (one.start() for one in re.finditer("/", path))}
        files = sorted(path for path in names if any(one.search(path) for one in FINDS.values()))
        if not files:
            return []
        before, after = (runs(repository, commit, both) for commit in (repository.base, repository.head))
        for tool in FINDS:
            if tool in after and tool not in before or tool in before and tool not in after:
                continue
            settings = [repository.matching(commit, lambda name, one=SETTINGS[tool]: one.search(name) is not None) if tool in SETTINGS else {} for commit in (repository.base, repository.head)]
            if settings[0] == settings[1] and before.get(tool) == after.get(tool):
                continue
            was, now = (reached(tool, files, one, ran.get(tool, [None])) for one, ran in zip(settings, (before, after)))
            lost = sorted(was - now) if was is not None and now is not None else []
            if lost:
                where = next((path for path in watched if tool in SETTINGS and SETTINGS[tool].search(path) or tool.split()[0] in (repository.after(path) or "")), watched[0])
                found.append(Finding("relaxed-build", where, 0, f"{tool if tool != 'maven' else 'Maven'} no longer looks for {', '.join(path.rsplit('/', 1)[-1] for path in lost[:3])}" + (f" and {len(lost) - 3} more test files" if len(lost) > 3 else "")))
    return found + lost_targets(repository) + lost_engines(repository, config)


def lost_targets(repository):
    """A Swift package forgets a folder of tests that is still there."""
    found = []
    for old, new in repository.changes:
        if old and new and new.rsplit("/", 1)[-1] == "Package.swift":
            folder = new.rpartition("/")[0]
            was, now = ({match[1]: match[2] or f"Tests/{match[1]}" for match in TEST_TARGET.finditer(mask_comments(text or ""))} for text in (repository.before(old), repository.after(new)))
            found += [Finding("relaxed-build", new, 0, f"the test target {name} is gone and its tests are still there") for name, place in was.items() if place not in now.values()
                      and any(path.startswith(f"{folder}/{place}/".lstrip("/")) and path.endswith(".swift") for path in repository.names(repository.head))]
    return found


def mask_comments(text):
    return re.sub(r'//[^\n]*|/\*.*?\*/', " ", text, flags=re.DOTALL)


def lost_engines(repository, config):
    """The tests of JUnit 4 and 5 need different engines; without the right one Gradle runs nothing and reports nothing."""
    scripts = [(old, new) for old, new in repository.changes if old and new and (SCRIPT.search(new) or new.endswith("versions.toml"))]
    if not scripts:
        return []

    def engines(commit):
        text = "\n".join(mask_comments(one) for one in repository.matching(commit, lambda name: SCRIPT.search(name) is not None or name.endswith("versions.toml") or "/build-logic/" in f"/{name}" and name.endswith(".kt")).values())
        platform = "useJUnitPlatform" in text
        return {"JUnit 5": platform, "JUnit 4": not platform or "vintage" in text}

    was, now, found = engines(repository.base), engines(repository.head), []
    for name, of_kind in (("JUnit 5", JUPITER), ("JUnit 4", FOURTH)):
        if was[name] and not now[name]:
            left = sorted({path for path, line in repository.lines_with("org.junit.jupiter.api.Test", "org.junit.jupiter.api.*", "org.junit.Test", "org.junit.*") if config.is_test(path) and of_kind.search(line) and "/androidTest/" not in path})
            if left:
                found.append(Finding("relaxed-build", scripts[0][1], 0, f"no engine for {name} is left, so Gradle no longer runs {left[0].rsplit('/', 1)[-1]}" + (f" and {len(left) - 1} more" if len(left) > 1 else "")))
    return found
