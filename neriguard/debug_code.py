"""Find logic that only the debug build has: tests run that one, and users get the other."""

import re

from . import jvm, rust
from .edits import branch
from .findings import Finding
from .gradle_tasks import BUILD_SCRIPT, script_of
from .outline import closing


DEBUG = re.compile(r'\bBuildConfig\.DEBUG\b|\bFLAG_DEBUGGABLE\b|\bkDebugMode\b|\b__DEV__\b|\bimport\.meta\.env\.DEV\b')
DEBUG_BLOCK = re.compile(r'^[ \t]*#if[ \t]+(!?)[ \t]*DEBUG\b[^\n]*\n(.*?)^[ \t]*#(else|endif)\b[^\n]*(?:\n(.*?)^[ \t]*#endif\b)?', re.MULTILINE | re.DOTALL)
SPEAKS = re.compile(r'\b(?:\w*[lL]og\w*|Timber|print\w*|debugPrint|trace|assert\w*|NSLog|dump|StrictMode|strict\w*|console|WebView|LeakCanary|debuggable|inspect\w*|Preview\w*)\b')
# A feature that is on in one kind of build
FIELD = re.compile(r'\bbuildConfigField\s*\(?\s*"[bB]oolean"\s*,\s*"(\w+)"\s*,\s*"(true|false)"')
ANSWERS = re.compile(r'\breturn\s+[^\s;}]')
NAMED = re.compile(r'\b(?:fun|func)\s+(?:<[^<>\n]*>\s*)?(?:[\w<>?]+\.)?(\w+)\s*\(|^[ \t]+(?:(?:public|protected|private|static|final)\s+)+[\w<>\[\],.?]+\s+(\w+)\s*\(', re.MULTILINE)


def asked(edit, offset, tested):
    """Whether the changed tests name the function that an offset is in."""
    before = [match[1] or match[2] for match in NAMED.finditer(edit.masked, 0, offset)]
    return bool(before) and re.search(rf'\b{re.escape(before[-1])}\b', tested) is not None


def debug_files(repository, edit, tested):
    """The debug build has a file of its own, and only that one got the change."""
    folder = re.match(r'(.*/src/)(debug|\w+Debug)(/.*)', edit.new)
    kinds = [folder[2].replace("debug", "release").replace("Debug", "Release"), "release"] if folder else []
    other = next((path for path in (f"{folder[1]}{kind}{folder[3]}" for kind in kinds) if path in repository.names(repository.head)), None)
    if not other or any(other == new for _, new in repository.changes):
        return []
    names = {match[1] or match[2] for match in NAMED.finditer(edit.masked)}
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


def debug_only(edit, tested):
    """The tests run the debug build: what only happens there is tested, and what the release build does instead is not."""
    found, path, text, masked, added = [], edit.new, edit.text, edit.masked, edit.added
    if path.endswith(".rs"):
        return debug_only_in_rust(path, text, masked, added)
    if path.endswith(".swift"):
        for match in DEBUG_BLOCK.finditer(text):
            ours, others = (re.sub(r'//.*', "", part or "").strip() for part in (match[2], match[4] if match[3] == "else" else ""))
            if ours and not others and ANSWERS.search(ours) and asked(edit, match.start(), tested):
                others = "what stands behind it"
            if ours and others and not SPEAKS.search(ours) and text.count("\n", 0, match.start()) + ours.startswith("#") in added:
                found.append((match.start(), True))
    else:
        for match in DEBUG.finditer(masked):
            before = masked[masked.rfind("\n", 0, match.start()) + 1:match.start()]
            opening = re.search(r'\bif\s*\((?:[^()\n]*&&)?\s*!?\s*$', before)
            if not opening or text.count("\n", 0, match.start()) not in added:
                continue
            after = jvm.closing(masked, masked.rfind("\n", 0, match.start()) + 1 + before.index("(", opening.start()))
            first, last = branch(masked, after)
            other = re.compile(r'\s*else\b\s*').match(masked, last)
            if SPEAKS.search(masked[first:last]):
                continue
            if not other:
                if ANSWERS.search(masked[first:last]) and asked(edit, match.start(), tested):
                    found.append((match.start(), True))
                continue
            alternative = masked[slice(*branch(masked, other.end()))]
            # Two texts or two addresses are no logic
            named = [re.fullmatch(r'[\s{]*+[\w.]*+[\s})]*', part) for part in (masked[first:last], alternative)]
            if not SPEAKS.search(alternative) and alternative.strip(" {}\n") and not (all(named) and re.search(r'\bR\s*\.', alternative)):
                found.append((match.start(), True))
    return [Finding("fitted-code", path, text.count("\n", 0, offset) + 1, "the debug build, which the tests run, does something else than the release build", decide) for offset, decide in found]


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
            and any(re.search(r'\w\s*!?\s*\([^)]|[-+*/]\s*\w|\bif\b|\bmatch\b', re.sub(r'\bfn\s+\w+\s*\([^)]*\)', "", part)) for part in parts) and text.count("\n", 0, offset) in added]
