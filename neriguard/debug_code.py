"""Find logic that only the debug build has: tests run that one, and users get the other."""

import re

from . import jvm, rust
from .edits import block_end, branch
from .findings import Finding
from .gradle_tasks import BUILD_SCRIPT, script_of
from .outline import closing


DEBUG = re.compile(r'\bBuildConfig\.DEBUG\b|\bFLAG_DEBUGGABLE\b|\bkDebugMode\b|\b__DEV__\b|\bimport\.meta\.env\.DEV\b')
# The same question in words that programs also ask for the sake of warnings, so a test has to ask for the function
OTHER_BUILD = re.compile(r'\bimport\.meta\.env\.PROD\b|\bNODE_ENV\b["\'\]]*\s*[!=]==?\s*["\'](?:production|development)["\']|["\'](?:production|development)["\']\s*[!=]==?\s*process\.env\.NODE_ENV\b|'
                         r'\bBUILD_TYPE\s*[!=]=\s*"(?:debug|release)"|\bkReleaseMode\b|(?<!\w)__debug__\b|\bsys\.flags\.optimize\b|\b_isDebugAssertConfiguration\(\)')
DEBUG_BLOCK = re.compile(r'^[ \t]*#if[ \t]+(!?)[ \t]*(DEBUG|RELEASE|targetEnvironment\(simulator\))(?!\w)[^\n]*\n(.*?)^[ \t]*#(else|endif)\b[^\n]*(?:\n(.*?)^[ \t]*#endif\b)?', re.MULTILINE | re.DOTALL)
SPEAKS = re.compile(r'\b(?:\w*[lL]og\w*|Timber|print\w*|debugPrint|trace|assert\w*|NSLog|dump|StrictMode|strict\w*|console|WebView|LeakCanary|\w*[dD]ev[tT]ools?\w*|debuggable|inspect\w*|Preview\w*)\b')
# A feature that is on in one kind of build
FIELD = re.compile(r'\bbuildConfigField\s*\(?\s*"[bB]oolean"\s*,\s*"(\w+)"\s*,\s*"(true|false)"')
# Something is worked out, and not only named
LOGIC = re.compile(r'\w\s*!?\s*\([^)]|[-+*/]\s*\w|\bif\b|\bmatch\b')
ANSWERS = re.compile(r'\breturn\s+[^\s;}]')
NAMED = re.compile(r'\b(?:fun|func)\s+(?:<[^<>\n]*>\s*)?(?:[\w<>?]+\.)?(\w+)\s*\(|^[ \t]+(?:(?:public|protected|private|static|final)\s+)+[\w<>\[\],.?]+\s+(\w+)\s*\(|'
                   r'^[ \t]*+(?:export\s++)?(?:default\s++)?(?:async\s++)?(?:def|function)\s++(\w+)\s*\(|^[ \t]++(?:async\s++)?(?!if\b|for\b|while\b|switch\b|catch\b|return\b|super\b)(\w+)\([^\n]*\{[ \t]*$', re.MULTILINE)


def asked(edit, offset, tested):
    """Whether the changed tests name the function that an offset is in."""
    before = [next(filter(None, match.groups())) for match in NAMED.finditer(edit.masked, 0, offset)]
    return bool(before) and re.search(rf'\b{re.escape(before[-1])}\b', tested) is not None


def debug_files(repository, edit, tested):
    """The debug build has a file of its own, and only that one got the change."""
    folder = re.match(r'(.*/src/)(debug|\w+Debug)(/.*)', edit.new)
    kinds = [folder[2].replace("debug", "release").replace("Debug", "Release"), "release"] if folder else []
    other = next((path for path in (f"{folder[1]}{kind}{folder[3]}" for kind in kinds) if path in repository.names(repository.head)), None)
    if not other or any(other == new for _, new in repository.changes):
        return []
    names = {next(filter(None, match.groups())) for match in NAMED.finditer(edit.masked)}
    place = next((one for one in sorted(edit.added) if edit.shown[one].strip() and not SPEAKS.search(edit.shown[one])), None)
    if place is None or not names & set(re.findall(r'\w+', tested)):
        return []
    return [Finding("fitted-code", edit.new, place + 1, f"only the debug build, which the tests run, got this change: {other} is still the old one")]


def switched(repository, edit):
    """Return the fields of BuildConfig that the debug build has another value for than the others."""
    names, values = set(re.findall(r'\bBuildConfig\.(\w+)', edit.masked)) - {"DEBUG"}, {}
    for text in repository.matching(repository.head, BUILD_SCRIPT.search).values() if names else ():
        for match in FIELD.finditer(text):
            if match[1] in names:
                script = script_of(text)
                kind = any(re.search(r'[dD]ebug', header) for header, _ in script.headers(match.start()))
                values.setdefault(match[1], {}).setdefault(kind, set()).add(match[2])
    return {name for name, said in values.items() if said.get(True) and said.get(False) and not said[True] & said[False]}


def only_in_debug(repository, edit, tested):
    """Return the lines where something new depends on such a field, in a function that the tests ask for."""
    names = switched(repository, edit)
    found = [match for match in re.finditer(r'\bBuildConfig\.(\w+)', edit.masked) if match[1] in names]
    return [(edit.line(match.start()), match[1]) for match in found if edit.line(match.start()) in edit.added and not SPEAKS.search(edit.shown[edit.line(match.start())]) and asked(edit, match.start(), tested)]


def ways(edit, match):
    """Return what happens in this build and what in the other one (None without an else) when a line asks for it, else nothing."""
    masked, start = edit.masked, edit.masked.rfind("\n", 0, match.start()) + 1
    before = masked[start:match.start()]
    if re.search(r'\|\||\bor\b', before):
        return None
    chosen = re.compile(r'[^\n?;{}]*\?(?![.?:])\s*([^\n]*?)\s:\s([^\n]*)').match(masked, match.end()) if not edit.new.endswith((".kt", ".kts", ".py")) else None
    if chosen:
        return chosen[1], chosen[2]
    if edit.new.endswith(".py"):
        opening = re.match(r'([ \t]*)(?:el)?if\b', before)
        first, last = (edit.line(start) + 1, block_end(masked, len(opening[1]), start)) if opening else (0, 0)
        other = re.compile(r'[ \t]*else[ \t]*:').match(masked, last) if opening else None
        return (masked[edit.starts[first]:last], masked[other.end():block_end(masked, len(opening[1]), other.start())] if other else None) if opening else None
    opening = re.search(r'\bif\s*(\()', before)
    if opening:
        after = jvm.closing(masked, start + opening.start(1))
        if after <= match.start() or re.search(r'[\w)]\s*\([^()]*$', masked[start + opening.end():match.start()]):
            return None
    elif edit.new.endswith(".swift") and re.search(r'\bif\b[^{}]*$', before):
        after = masked.find("{", match.end())
    else:
        return None
    first, last = branch(masked, after)
    other = re.compile(r'\s*else\b\s*').match(masked, last)
    return masked[first:last], masked[slice(*branch(masked, other.end()))] if other else None


def debug_only(edit, tested):
    """The tests run the debug build: what only happens there is tested, and what the release build does instead is not."""
    found, path, text, masked, added = [], edit.new, edit.text, edit.masked, edit.added
    if path.endswith(".rs"):
        return debug_only_in_rust(path, text, masked, added)
    for match in DEBUG_BLOCK.finditer(text) if path.endswith(".swift") else ():
        ours, others = (re.sub(r'//.*', "", part or "").strip() for part in (match[3], match[5] if match[4] == "else" else ""))
        wanted = asked(edit, match.start(), tested)
        if ours and not others and ANSWERS.search(ours) and wanted:
            others = "what stands behind it"
        # A simulator has no camera, so many programs need an answer of its own there
        simulator = "simulator" in match[2]
        if ours and others and not SPEAKS.search(ours) and edit.line(match.start()) + ours.startswith("#") in added and (wanted or not simulator):
            found.append((match.start(), not simulator))
    for pattern in (DEBUG, OTHER_BUILD):
        for match in pattern.finditer(text):
            # In a comment or a text nothing is asked
            parts = ways(edit, match) if masked[match.start()] == text[match.start()] and edit.line(match.start()) in added else None
            if parts and differ(*parts) and (parts[1] is not None and pattern is DEBUG and path.endswith((".kt", ".kts", ".java")) or asked(edit, match.start(), tested) and works(*parts)):
                found.append((match.start(), True))
    return [Finding("fitted-code", path, text.count("\n", 0, offset) + 1, "the debug build, which the tests run, does something else than the release build", decide) for offset, decide in found]


def differ(ours, others):
    """Whether two kinds of build differ in more than what they log, a text or a name; others is None without an else."""
    if SPEAKS.search(ours) or others is None:
        return not SPEAKS.search(ours) and ANSWERS.search(ours) is not None
    if SPEAKS.search(others) or not others.strip(" {}\n"):
        return False
    texts = all(re.fullmatch(r'[\s{]*+(?:return\b\s*)?(["\'`])[_\s]*\1[\s});]*', part) for part in (ours, others))
    names = all(re.fullmatch(r'[\s{]*+[\w.]*+[\s})]*', part) for part in (ours, others))
    return not texts and not (names and re.search(r'\bR\s*\.', ours + others))


def works(*parts):
    return any(LOGIC.search(part) or ANSWERS.search(part) for part in parts if part is not None)


def debug_only_in_rust(path, text, masked, added):
    """cargo test runs the debug build as well."""
    found, kept = [], {}
    for match in re.finditer(r'\bif\s+!?\s*cfg\s*!\s*\(\s*(?:not\s*\(\s*)?debug_assertions[\s)]*(?=\{)', masked):
        first = closing(masked, match.end())
        other = re.compile(r'\s*else\s*(?=\{)').match(masked, first)
        parts = [masked[match.end():first], masked[other.end():closing(masked, other.end())]] if other else []
        found.append((match.start(), parts))
    for one in rust.attributes(masked, text):
        said = next((inside for inside in (rust.called(said, "cfg") for said in one.said) if inside and "debug_assertions" in inside), "")
        side = rust.holds(said, {"debug_assertions": True}) if said else None
        if side is not None:
            end = rust.extent(masked, one.end)
            what = masked[one.end:end]
            name = (re.match(r'(?:pub(?:\([^)]*\))?\s+)?(?:\w+\s+)*?(?:fn|const|static|let|type|mod|struct)\s+(\w+)', what) or [None, ""])[1]
            # A block without a name belongs to the one that ends right in front of it
            other = kept.get((name or len(masked[:one.start].rstrip()), not side))
            if other is not None:
                found.append((one.start, [what, other]))
            kept[(name or end, side)] = what
    return [Finding("fitted-code", path, text.count("\n", 0, offset) + 1, "the debug build, which the tests run, does something else than the release build") for offset, parts in found
            if len(parts) == 2 and all(part.strip(" {}()\n") for part in parts) and not any(SPEAKS.search(part) for part in parts)
            # Two values, two addresses or two imports are no logic
            and any(LOGIC.search(re.sub(r'\bfn\s+\w+\s*\([^)]*\)', "", part)) for part in parts) and text.count("\n", 0, offset) in added]
