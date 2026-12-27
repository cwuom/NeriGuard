"""One entry to the test readers of all languages."""

import re

from . import jvm, outline, python_tests


JVM = (".kt", ".java")
SOURCES = (*JVM, ".py", *outline.LANGUAGES)
# Files with recorded results: a test compares with them
SNAPSHOT = re.compile(r'(?:^|/)__snapshots__/.+|\.(?:snap|ambr|approved\.\w+)$')


def cases(path, text, switched_off=(), collected=False):
    """Return the tests of a source. switched_off names annotations of a project that keep a test out of CI.

    collected says that the settings of a project name this file for its Python test runner, whatever the file is called.
    """
    ending = outline.suffix(path)
    if ending in JVM:
        return jvm.jvm_cases(path, text, switched_off)
    if ending == ".py":
        return python_tests.python_cases(path, text, collected)
    return outline.outline_cases(path, text) if ending in outline.LANGUAGES else []


def declared_names(path, text):
    """Return the names that a source declares, to see whether what a test was about is gone."""
    ending = outline.suffix(path)
    if ending in JVM:
        return jvm.declared_names(text, path)
    if ending == ".py":
        return python_tests.declared_names(text)
    return outline.declared_names(path, text) if ending in outline.LANGUAGES else set()


def shared_skips(path, text):
    """Count the conditions outside of single tests that can skip every test of a file; only known for Kotlin and Java."""
    return jvm.shared_skips(path, text) if outline.suffix(path) in JVM else 0


def runs_alone(path, text):
    return outline.runs_alone(path, text)
