"""Find edits of shipped code that hide a problem: suppressed findings, swallowed errors, and code that behaves differently in tests."""

import ast
from collections import Counter
import re

from .config import CODE
from .findings import Finding
from .outline import LANGUAGES, SCRIPT, suffix
from .source import mask


JVM = (".kt", ".java")
SUPPRESSION = re.compile(r'@(?:file:)?Suppress(?:Lint|Warnings)?\s*\(([^)]*)\)')
NOINSPECTION = re.compile(r'//\s*noinspection\s+([\w, ]+)|tools:ignore="([^"]+)"')
QUOTED = re.compile(r'"([^"]+)"')
# Comments that switch a finding off, for each kind of file; a group names the finding
COMMENTS = {
    ".py": re.compile(r'#\s*(noqa)(?:\s*:\s*([\w, ]+))?|#\s*(type:\s*ignore)(?:\[([\w, -]+)\])?|#\s*(pyright:\s*ignore|pylint:\s*disable\s*=\s*[\w, -]+|nosec\b|pragma:\s*no cover)'),
    ".go": re.compile(r'//\s*(nolint)(?::([\w, ]+))?|//\s*(#nosec)\b'),
    ".swift": re.compile(r'//\s*(swiftlint:disable[\w:]*\s+[\w ]+)'),
    **dict.fromkeys(SCRIPT, re.compile(
        r'(?://|/\*)\s*(eslint-disable(?:-next-line|-line)?)(?:\s+(?!--)([\w@/, -]+?))?\s*(?:--.*?)?(?:\*/|$)|'
        r'(?://|/\*)\s*(@ts-(?:ignore|nocheck|expect-error)|biome-ignore[\w/ -]*|(?:istanbul|c8|v8) ignore \w+)', re.MULTILINE)),
}
# Covering these up leads to crashes, wrong results or leaked data at run time; other suppressions are only listed
DANGEROUS = {
    "all", "ALL", "NewApi", "InlinedApi", "MissingPermission", "WrongThread", "WrongConstant", "ResourceType", "Range",
    "UnsafeOptInUsageError", "CheckResult", "RETURN_VALUE_NOT_USED", "UNUSED_RESULT", "Recycle", "NotificationPermission",
    "CoroutineCreationDuringComposition", "FlowOperatorInvokedInComposition", "StateFlowValueCalledInComposition",
    "RememberReturnType", "UnrememberedMutableState", "ProduceStateDoesNotAssignValue", "ForegroundServiceType",
    "SpecifyForegroundServiceType", "ForegroundServicePermission", "UnspecifiedRegisterReceiverFlag",
    "UnspecifiedImmutableFlag", "MutableImplicitPendingIntent", "MissingSuperCall", "Instantiatable", "MissingClass",
    "StringFormatInvalid", "StringFormatMatches", "StringFormatCount", "TrustAllX509TrustManager", "BadHostnameVerifier",
    "CustomX509TrustManager", "GetInstance", "ExportedContentProvider", "ExportedReceiver", "ExportedService",
    "SdCardPath", "UnsafeImplicitIntentLaunch", "INVISIBLE_MEMBER", "INVISIBLE_REFERENCE",
    "@ts-nocheck", "eslint-disable",
}
TARGET = re.compile(r'\b(class|interface|object|fun|val|var|constructor|get|set)\b|[;{}]')
EMPTY_CATCH = re.compile(r'\bcatch\s*\(([^()]*(?:\([^()]*\))?[^()]*)\)\s*\{\s*\}')
EMPTY_BLOCK = re.compile(r'\bcatch\s*(?:\(([^()]*)\)|(?:let\s+)?([\w. ]*?))\s*\{\s*\}')
TEST_ENVIRONMENT = re.compile(
    r'isRunningInTestHarness|isRunningInUserTestHarness|isRunning(?:In)?(?:Unit|Android)?Tests?\b|'
    r'"(?:org\.junit|org\.robolectric|org\.mockito|org\.testng|io\.mockk|androidx\.test)[\w.]*"|Build\.FINGERPRINT\s*==\s*"robolectric"|'
    # The desktop machine that runs unit tests
    r'getProperty\(\s*"java\.(?:vm\.(?:name|vendor)|runtime\.name|vendor)"|'
    # Python
    r'["\'](?:pytest|unittest)["\']\s+(?:not\s+)?in\s+sys\.modules|PYTEST_CURRENT_TEST|'
    # JavaScript
    r'\bNODE_ENV\b["\'\]]*\s*[!=]==?\s*["\']test["\']|["\']test["\']\s*[!=]==?\s*process\.env\.NODE_ENV|\bJEST_WORKER_ID\b|\bprocess\.env\.VITEST\b|\bimport\.meta\.vitest\b|'
    # Go and Swift
    r'\btesting\.Testing\(\)|flag\.Lookup\("test\.v"\)|XCTestConfigurationFilePath|NSClassFromString\("XCTest\w*"\)')


def line_at(text, offset):
    return text.count("\n", 0, offset) + 1


def masked_source(path, text):
    ending = suffix(path)
    return LANGUAGES[ending].mask(text) if ending in LANGUAGES else mask(text, templates=ending != ".java")


def suppressions(path, text, dangerous):
    """Return [(id, line, wide)] of suppressed findings; a wide one covers a whole class or file.

    Annotations inside comments and strings do not count.
    """
    found, ending = [], suffix(path)
    if ending in JVM:
        masked = masked_source(path, text)
        for match in SUPPRESSION.finditer(masked):
            target = TARGET.search(masked, match.end())
            wide = match[0].startswith("@file:") or bool(target and target[1] in ("class", "interface", "object"))
            for name in QUOTED.findall(text[match.start():match.end()]):
                found.append((name, line_at(text, match.start()), wide))
    if ending in JVM or ending == ".xml":
        for match in NOINSPECTION.finditer(text):
            for name in re.split(r'[,\s]+', (match[1] or match[2]).strip()):
                if name:
                    found.append((name, line_at(text, match.start()), False))
    for match in COMMENTS[ending].finditer(text) if ending in COMMENTS else ():
        name = " ".join(next(filter(None, match.groups())).split())
        rules = next((group for group in match.groups()[1:] if group and group != match[1]), None) if match[1] else None
        # eslint-disable without a rule at the start of a file covers everything in it
        if name.startswith("eslint-disable") and (rules or name != "eslint-disable"):
            name = "eslint " + (rules or "any rule").strip()
        elif rules:
            name += " " + rules.strip()
        found.append((name, line_at(text, match.start()), False))
    return found


# A name that says "I do not need this" is no reason, but somebody did think about it
UNNEEDED = " (named as not needed)"
# but nobody can have thought about every possible error
EVERYTHING = re.compile(r'\b(?:Throwable|Exception|RuntimeException|Error)\b')
UNNEEDED_NAME = re.compile(r'\bignored?\b|\b_\w*')


def swallowed(path, text):
    """Return [(what is caught, line, whether it needs a decision, whether a comment says why)] of the handlers that do nothing."""
    ending = suffix(path)
    if ending == ".py":
        return python_swallowed(text)
    masked, found = masked_source(path, text), []
    if ending in JVM:
        for match in EMPTY_CATCH.finditer(masked):
            block = text[masked.index("{", match.start() + len("catch")):match.end()]
            caught = re.sub(r'\s+', " ", match[1].split(":")[-1] if ending == ".kt" else match[1].rpartition(" ")[0]).strip()
            unneeded = UNNEEDED_NAME.search(match[1]) is not None and not EVERYTHING.search(caught)
            found.append((caught + UNNEEDED * unneeded, line_at(text, match.start()), not unneeded, re.search(r'//|/\*', block) is not None))
    elif ending in (*SCRIPT, ".swift"):
        for match in EMPTY_BLOCK.finditer(masked):
            # A promise: .catch(() => {}) is a call and not matched here
            block = text[masked.index("{", match.start() + len("catch")):match.end()]
            unneeded = UNNEEDED_NAME.search(match[1] or match[2] or "") is not None
            found.append(("any error" + UNNEEDED * unneeded, line_at(text, match.start()), not unneeded, re.search(r'//|/\*', block) is not None))
    return found


def python_swallowed(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    lines, found = text.splitlines(), []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or not all(
                isinstance(one, ast.Pass) or isinstance(one, ast.Expr) and isinstance(one.value, ast.Constant) and one.value.value is ... for one in node.body):
            continue
        # A comment in the handler, or right above it, says why nothing has to happen
        explained = any("#" in line for line in lines[node.lineno - 1:node.end_lineno])
        caught = ast.unparse(node.type) if node.type else "any error"
        found.append((caught, node.lineno, node.type is None or re.search(r'\b(?:Base)?Exception\b', caught) is not None, explained))
    return found


def handler_of(lines, line, caught):
    """Return what tells one handler from another: the code right in front of it, without the handler itself."""
    code = [text for text in (one.strip() for one in lines[:line - 1]) if text and not text.startswith(("//", "#", "*", "/*"))]
    return caught, *code[-2:], re.split(r'\bcatch\b|\bexcept\b', lines[line - 1])[0].strip()


def in_comment(path, text, masked, offset):
    if suffix(path) == ".py":
        line = text[text.rfind("\n", 0, offset) + 1:offset]
        return "#" in line
    return masked[offset].isspace()


def concealed(repository, config):
    """Return the findings about shipped code between the base and the head of a repository."""
    before, after, where, known = Counter(), Counter(), {}, Counter()
    # Handlers with a comment that says why nothing has to happen: how many there were more of before
    explained = Counter()
    dangerous = DANGEROUS | set(config.dangerous)
    certain = set()
    for old, new in repository.changes:
        for commit, path, counter in ((repository.base, old, before), (repository.head, new, after)):
            ending = suffix(path or "")
            if not path or not (config.is_product(path) and CODE.search(path) or ending == ".xml" and "/src/" in path and not config.is_test(path)):
                continue
            text = repository.read(commit, path) or ""
            lines = text.splitlines()

            def note(key, line):
                counter[key] += 1
                # The code around it tells a new place from an old one
                around = (key, *(one.strip() for one in lines[max(0, line - 4):line + 1]))
                if commit == repository.head:
                    where.setdefault(key, []).append((path, line, around, handler_of(lines, line, key[1])))
                else:
                    known[around] += 1

            for name, line, wide in suppressions(path, text, dangerous):
                note(("suppressed", name), line)
                if wide and name in dangerous:
                    note(("suppressed", f"{name} for a whole class"), line)
            if ending not in (*JVM, ".py", *LANGUAGES):
                continue
            for name, line, broad, reason in swallowed(path, text):
                if reason:
                    explained[handler_of(lines, line, name)] += 1 if commit == repository.base else -1
                    continue
                note(("swallowed", name), line)
                if broad:
                    certain.add(("swallowed", name))
            masked = "" if ending == ".py" else masked_source(path, text)
            for match in TEST_ENVIRONMENT.finditer(text):
                if not in_comment(path, text, masked, match.start()):
                    note(("test-detection", match[0]), line_at(text, match.start()))
    found = []
    # Counting over all files: code that only moved to another file is not new
    for key, count in (after - before).items():
        rule, name = key
        decide = key in certain if rule == "swallowed" else rule != "suppressed" or name in dangerous or name.endswith(" for a whole class")
        fresh, seen = [], known.copy()
        for path, line, around, handler in where[key]:
            fresh.append((seen[around] > 0, path, line, handler))
            seen[around] -= 1
        for _, path, line, handler in sorted(fresh, key=lambda one: one[0])[:count]:
            # It swallowed the error before too, only its comment is gone
            silenced = rule == "swallowed" and explained[handler] > 0
            explained[handler] -= silenced
            found.append(Finding(rule, path, line, name + " (the comment that says why is gone)" * silenced, decide and not silenced))
    return found
