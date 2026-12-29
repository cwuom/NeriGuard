"""Find the checks that a test without any of its own runs in other files: in helpers that it imports, in the class that it extends, or in what pytest hands to it."""

import ast
import posixpath
import re

from . import jvm, outline, python_tests, rust
from .outline import SCRIPT, suffix
from .subjects import GO_IMPORT, JVM, PYTHON_IMPORT, SCRIPT_IMPORT


CHECK_PYTHON = re.compile(r'\bassert\b|\.\s*assert\w*\s*(?=\()|\b(?:raises|warns|fail)\s*(?=\()')
CALLED = re.compile(r'(?<!fun )(?<!def )(?<!func )(?<!function )\b([A-Za-z_]\w*)\s*(?=[({])')
# image_regression.check(...) with an argument that no file of the project fills in
SOUNDS_LIKE_A_CHECK = re.compile(r'\b(\w+)\s*(?:\.\s*\w*(?:check|verify|match|compare|expect|ensure)\w*\s*)?\(', re.IGNORECASE)


def checks_of(path, masked):
    """Return the offsets of the checks in a piece of a test file."""
    ending = suffix(path)
    if ending == ".py":
        return [match.start() for match in CHECK_PYTHON.finditer(masked)]
    if ending in JVM:
        return [match.start() for match in jvm.CHECK.finditer(masked)]
    return [offset for offset, _ in outline.LANGUAGES[ending].checks(masked, 0, len(masked))]


def of_a_fixture(node):
    """Return what a fixture lends to a test, which is not what it checks before the test begins."""
    given = [one for one in ast.walk(node) if one is not node and isinstance(one, (*python_tests.FUNCTION, ast.Lambda, ast.ClassDef))]
    after = next((node.body[number + 1:] for number, one in enumerate(node.body) if any(isinstance(part, (ast.Yield, ast.YieldFrom)) for part in ast.walk(one))), [])
    return "\n".join(ast.unparse(one) for one in (*given, *after))


def functions(path, text):
    """Return [(name, its source, what of its body a caller runs)] for all functions in a file, also those inside classes; a fixture is not called, so it has no source."""
    if path.endswith(".py"):
        try:
            nodes = [node for node in ast.walk(ast.parse(text)) if isinstance(node, python_tests.FUNCTION)]
            return [(node.name, "", python_tests.mask_python(of_a_fixture(node))) if python_tests.is_fixture(node)
                    else (node.name, ast.unparse(node), python_tests.mask_python("\n".join(map(ast.unparse, node.body)))) for node in nodes]
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return []
    language = outline.LANGUAGES[suffix(path)]
    masked = language.mask(text)
    return [(one.name, text[one.start:one.end], masked[one.body:one.end]) for one in language.functions(text, masked) if not one.test]


def calls_in_rust(masked, known):
    """Return the functions that a piece of a Rust source calls, if the project knows the name; x.push() does not call push()."""
    return {name for name in outline.LANGUAGES[".rs"].call.findall(masked) if name.lstrip(".") in known}


def lenders(subjects, path, text, asked):
    """Return the other files whose functions this one can call in a test."""
    ending = suffix(path)
    folder = posixpath.dirname(path)
    if ending == ".rs":
        # Two files may have a helper of the same name, and the nearest one is meant
        homes = {home for name in asked for home in subjects.of("rust")[1].get(name.lstrip("."), ())} - {path}
        return sorted(homes, key=lambda home: (-len(posixpath.commonprefix([home, path])), home))[:4]
    if ending == ".py":
        named = {word for match in PYTHON_IMPORT.finditer(text) for word in re.findall(r'\w+', match[0])}

        def near(name):
            stem, home = posixpath.basename(name).removesuffix(".py"), posixpath.dirname(name)
            return stem == "conftest" and (not home or f"{folder}/".startswith(f"{home}/")) or (posixpath.basename(home) if stem == "__init__" else stem) in named
    elif ending in SCRIPT:
        named = {posixpath.basename(one).split(".")[0] for match in SCRIPT_IMPORT.finditer(text) for one in (match[2], match[3], match[5]) if one}

        def near(name):
            stem = posixpath.basename(name).split(".")[0]
            return (posixpath.basename(posixpath.dirname(name)) if stem == "index" else stem) in named
    elif ending == ".go":
        named = {name.rsplit("/", 1)[-1] for _, name in GO_IMPORT.findall(text)}

        def near(name):
            return posixpath.dirname(name) == folder or posixpath.basename(posixpath.dirname(name)) in named
    else:
        def near(name):
            return True
    family = SCRIPT if ending in SCRIPT else (ending,)
    # Shipped code has assertions of its own, which are no checks of a test; a Go function that gets a *testing.T has no other purpose
    return [name for name in sorted(subjects.files) if name != path and name.endswith(tuple(family)) and near(name) and (ending == ".go" or not subjects.code(name))]


def lent(judge, case, cases):
    """Return ([(file, name, source, masked body)] of the functions in other files that a test runs, whether something that sounds like a check comes from outside of the project)."""
    if suffix(case.path) in JVM:
        return [], False
    text, visible, shared, chunks = judge.about(case.path, cases)
    parts = judge.used(case, cases)
    pieces = [python_tests.mask_python(case.body) if case.path.endswith(".py") else outline.LANGUAGES[suffix(case.path)].mask(case.body), *(part.masked for part in parts)]
    handed = set(case.asks)
    if case.path.endswith(".py"):
        handed |= {name for part in parts for name in python_tests.handed_to(part.text)}
    asked = ({name for piece in pieces for name in CALLED.findall(piece)} | handed) - {name for one in chunks for name in one.names} - set(visible)
    if case.path.endswith(".rs"):
        asked = {name for piece in pieces for name in calls_in_rust(piece, shared)}
    found, waiting, done = [], [(case.path, text, asked)], set()
    while waiting:
        path, text, asked = waiting.pop()
        for name in [*lenders(judge.subjects, path, text, asked), *([path] if path != case.path else [])]:
            theirs = judge.repository.read(judge.commit, name) or ""
            for function, source, masked in functions(name, theirs):
                handed.discard(function)
                if function in asked and (name, function) not in done:
                    done.add((name, function))
                    found.append((name, function.lstrip("."), source, masked))
                    waiting.append((name, theirs, calls_in_rust(masked, judge.subjects.shared(name, theirs) | set(rust.declared(theirs))) if name.endswith(".rs") else set(CALLED.findall(masked))))
    return found, any(match[1] in handed for piece in pieces for match in SOUNDS_LIKE_A_CHECK.finditer(piece))
