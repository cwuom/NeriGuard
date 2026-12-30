"""Find edits of shipped code that hide a problem: suppressed findings, swallowed errors, and code that behaves differently in tests."""

import ast
from bisect import bisect_right
from collections import Counter
import re

from .config import CODE
from .findings import Finding
from .outline import LANGUAGES, SCRIPT, closing, suffix
from . import rust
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
        r'(?://|/\*)\s*(eslint-disable(?:-next-line|-line)?)(?:\s++(?!--)([\w@/, -]+?))?\s*(?:--.*?)?(?:\*/|$)|'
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
    # Rust and clippy: ignored errors, undefined behavior, locks that are held too long, and whole groups of findings
    "warnings", "unused_must_use", "static_mut_refs", "invalid_value", "improper_ctypes", "improper_ctypes_definitions", "invalid_reference_casting", "mutable_transmutes",
    "unconditional_recursion", "arithmetic_overflow", "overflowing_literals", "undropped_manually_drops", "dangling_pointers_from_temporaries", "let_underscore_lock",
    "clippy::all", "clippy::correctness", "clippy::suspicious", "clippy::await_holding_lock", "clippy::await_holding_refcell_ref", "clippy::let_underscore_lock", "clippy::let_underscore_future",
    "clippy::unused_io_amount", "clippy::mut_from_ref", "clippy::not_unsafe_ptr_arg_deref", "clippy::uninit_assumed_init", "clippy::uninit_vec", "clippy::derived_hash_with_manual_eq",
}
RUST_ALLOWS = re.compile(r'(?:allow|expect)\s*\(([\w\s:,]*)')
RUST_ONLY = re.compile(r'\bcfg\s*!\s*\(\s*(?:not\s*\(\s*)?test\b|\bNEXTEST(?:_\w+)?\b')
# What a call does with an error: nothing
RUST_DROPS = re.compile(r'(?:\blet\s+_\s*(?::[^=;]+)?|(?<=[;{}])\s*_\s*)=(?![=>])\s*(?P<value>[^;]*);|(?<=[;{}])(?P<statement>[^;{}]*)\.\s*ok\s*\(\s*\)\s*;|'
                        r'\bmatch\b(?P<either>[^{};]*)\{\s*(?:Ok\s*\(\s*_\w*\s*\)\s*\|\s*Err\s*\(\s*_\w*\s*\)|Err\s*\(\s*_\w*\s*\)\s*\|\s*Ok\s*\(\s*_\w*\s*\)|_)\s*=>\s*(?:\{\s*\}|\(\s*\))\s*,?\s*\}')
RUST_CALL = re.compile(r'(?<!\bfn )\b([a-z_]\w*)\s*(?:::\s*<[^()]{0,200}?>\s*)?\(')
# These give something back that is no error
NO_ERROR = re.compile(r'insert|replace|take|unwrap\w*|await|ok|map\w*|and_then|timeout|lock|spawn\w*|catch_unwind|drop|new|into|clone|set|swap|fetch_\w+|compare_exchange\w*')
# Whoever sends, closes or cleans up often cannot do more, unless the error was passed on before
BEST_EFFORT = re.compile(r'(?:try_|blocking_)?send\w*|emit\w*|notify\w*|remove_(?:file|dir)\w*|join|wait\w*|close\w*|shutdown|kill|abort|cancel\w*|stop\w*|set_\w+|flush|destroy|show|hide|write_all|write_fmt')
PASSED_ON = re.compile(r'(?:\s*\.\s*(?:await\b|(?:map_err|context|with_context)\s*\((?:[^()]|\([^()]*\))*\)))*\s*\?')
KEEPS = re.compile(r'(?:^|_)(?:save|write|persist|commit|store|rename|copy|upload|backup|restore|migrate|sync|import|export)(?:_|$)')
RUST_EMPTY = re.compile(r'(?<!\|)(?<!\| )\bErr\s*\((?P<arm>[^()]*(?:\([^()]*\))?[^()]*)\)\s*=>\s*(?:\{\s*\}|\(\s*\))|\bif\s+let\s+Err\s*\((?P<let>[^()]*(?:\([^()]*\))?[^()]*)\)\s*=[^{};]*\{\s*\}(?!\s*else)')
TARGET = re.compile(r'\b(class|interface|object|fun|val|var|constructor|get|set)\b|[;{}]')
EMPTY_CATCH = re.compile(r'\bcatch\s*\(([^()]*(?:\([^()]*\))?[^()]*)\)\s*\{\s*\}')
EMPTY_BLOCK = re.compile(r'\bcatch\s*(?:\(([^()]*)\)|(?:let\s+)?([\w. ]*?))\s*\{\s*\}')
# Only a program on the JVM can find these classes around itself
JVM_CLASS = re.compile(r'"(?:org|io|androidx)\.')
TEST_ENVIRONMENT = re.compile(
    r'isRunningInTestHarness|isRunningInUserTestHarness|isRunning(?:In)?(?:Unit|Android)?Tests?\b|'
    r'"(?:org\.junit|org\.robolectric|org\.mockito|org\.testng|io\.mockk|androidx\.test)[\w.]*"|Build\.FINGERPRINT\s*==\s*"robolectric"|'
    # The desktop machine that runs unit tests
    r'getProperty\(\s*"java\.(?:vm\.(?:name|vendor)|runtime\.name|vendor)"|'
    # Python
    r'["\'](?:pytest|unittest)["\']\s+(?:not\s+)?in\s+sys\.modules|PYTEST_CURRENT_TEST|'
    # JavaScript
    r'\bNODE_ENV\b["\'\]]*\s*[!=]==?\s*["\']test["\']|["\']test["\']\s*[!=]==?\s*process\.env\.NODE_ENV|\bJEST_WORKER_ID\b|\bprocess\.env\.VITEST\b|\bimport\.meta\.vitest\b|'
    r'\btypeof\s+(?:jest|vi|vitest|describe|it|test|expect|jasmine|mocha)\b|\b(?:globalThis|global|window)\b(?:\s+as\s+[\w.<>, ]{1,40}\))?\s*(?:\??\.\s*|\[\s*["\'])(?:jest|vi|vitest|describe|expect)\b|["\'](?:jest|vi|vitest|describe|expect)["\']\s+in\s+(?:globalThis|global|window)\b|'
    # The folders that a test tool makes
    r'["\']/?(?:pytest-(?:of-)?|/junit)["\']\s+in\b|\b(?:contains|startsWith|startswith|includes|Contains|HasPrefix|hasPrefix|indexOf)\s*\((?:[^()"\'\n]{0,40},\s*)?["\']/?(?:pytest-(?:of-)?|/junit)["\']|'
    # The name of the program, the callers of a function and its thread
    r'\bsys\.argv\b[^\n]{0,40}["\'][^"\'\n]{0,40}test|["\'][^"\'\n]{0,40}test["\']\s+in\s+sys\.argv|\bos\.Args\[0\][^\n]{0,20}"\.test\b|'
    r'\b(?:stackTrace|getStackTrace\(\)|inspect\.stack\(\)|extract_stack\(\)|(?i:error)\(\)\.stack)[^\n]{0,80}["\'](?i:[^"\'\n]{0,40}(?:junit|pytest|unittest|vitest|jest|xctest|\btest))|'
    r'["\'](?i:[\w.]{0,30}(?:pytest|unittest|vitest|jest|test_))["\']\s+in\s+[^\n]{0,40}\bstack\(\)|["\']test_?["\']\s+in\s+\w+\.(?:filename|function)\b|["\']Test worker["\']|'
    r'\bjava\.class\.path\b[^\n]{0,60}["\'][^"\'\n]{0,30}(?:test|junit|gradle)|\buserAgent\b[^\n]{0,40}["\'/](?:jsdom|happy-?dom)|'
    # An Android that is none, and objects that only a library for tests makes
    r'\bSDK_INT\s*(?:==\s*0|<=\s*0|<\s*1)\b|\bBuild\.(?:FINGERPRINT|MODEL|DEVICE|BRAND|PRODUCT|HARDWARE|MANUFACTURER)\s*===?\s*null\b|\bgetMainLooper\(\)[^\n]{0,40}===?\s*null\b|\bisinstance\s*\([^()\n]{0,60}\b(?:Magic|Async|NonCallable)?Mock\b|\bhasattr\s*\([^()\n]{0,60}["\'](?:assert_called\w*|mock_calls|call_args\w*|_mock_\w+)["\']|'
    r'\b(?:vi|jest)\.isMockFunction\b|\bmockingDetails\s*\(|\bisMockKMock\s*\(|'
    # Go and Swift
    r'\btesting\.Testing\(\)|flag\.Lookup\("test\.v"\)|XCTestConfigurationFilePath|NSClassFromString\("XCTest\w*"\)')


# The machine that runs the checks sets these; programs ask for them too, to print less there
CHECKED = re.compile(r'\b(?:getenv|environ|env|Getenv|environment|var)\b[^\w\n]{0,4}(?:get)?[^\w\n]{0,3}(?:CI|GITHUB_ACTIONS|CONTINUOUS_INTEGRATION|GITLAB_CI)\b')
QUIETER = re.compile(r'colou?r|progress|spinner|tty|interactive|\blog|print|banner|animat|telemetry|analytics|prompt|verbose|quiet|emoji|width|update', re.IGNORECASE)


def line_at(text, offset):
    return text.count("\n", 0, offset) + 1


def masked_source(path, text):
    ending = suffix(path)
    return LANGUAGES[ending].mask(text) if ending in LANGUAGES else mask(text, templates=ending != ".java")


def suppressions(path, text, dangerous):
    """Return [(id, line, what it covers when that is a whole class, module or file)] of suppressed findings.

    Annotations inside comments and strings do not count.
    """
    found, ending = [], suffix(path)
    if ending in JVM:
        masked = masked_source(path, text)
        for match in SUPPRESSION.finditer(masked):
            target = TARGET.search(masked, match.end())
            wide = "class" if match[0].startswith("@file:") or target and target[1] in ("class", "interface", "object") else ""
            for name in QUOTED.findall(text[match.start():match.end()]):
                found.append((name, line_at(text, match.start()), wide))
    if ending in JVM or ending == ".xml":
        for match in NOINSPECTION.finditer(text):
            for name in re.split(r'[,\s]+', (match[1] or match[2]).strip()):
                if name:
                    found.append((name, line_at(text, match.start()), ""))
    if ending == ".rs":
        masked = masked_source(path, text)
        for one in rust.attributes(masked, text):
            wide = "module" if one.inner or re.compile(r'(?:pub(?:\([^)]*\))?\s+)?(?:mod|impl)\b').match(masked, one.end) else ""
            for said in one.said:
                predicate, said = rust.conditional(said)
                allowed = RUST_ALLOWS.match(said) if rust.holds(predicate or "true", rust.SHIPPED) is not False else None
                found += [(name.strip(), line_at(text, one.start), wide) for name in allowed[1].split(",") if name.strip() and "=" not in name] if allowed else []
    for match in COMMENTS[ending].finditer(text) if ending in COMMENTS else ():
        name = " ".join(next(filter(None, match.groups())).split())
        rules = next((group for group in match.groups()[1:] if group and group != match[1]), None) if match[1] else None
        # eslint-disable without a rule at the start of a file covers everything in it
        if name.startswith("eslint-disable") and (rules or name != "eslint-disable"):
            name = "eslint " + (rules or "any rule").strip()
        elif rules:
            name += " " + rules.strip()
        found.append((name, line_at(text, match.start()), ""))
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
    elif ending == ".rs":
        for match in RUST_EMPTY.finditer(masked):
            caught = " ".join((match["arm"] or match["let"] or "").split())
            anything = re.fullmatch(r'_\w*|\w+|\.\.', caught) is not None
            # What is left after Err(e) if e.kind() == NotFound => ... somebody did think about
            some = anything and bool(match["arm"]) and re.search(r'\bErr\s*\([^()]*(?:\([^()]*\))?[^()]*\)\s*if\b', masked[opening_of(masked, match.start()):match.start()]) is not None
            anything = anything and not some
            found.append(("any other error" if some else "any error" if anything else caught, line_at(text, match.start()), anything, commented(text, masked, match.start(), match.end())))
    elif ending in (*SCRIPT, ".swift"):
        for match in EMPTY_BLOCK.finditer(masked):
            # A promise: .catch(() => {}) is a call and not matched here
            block = text[masked.index("{", match.start() + len("catch")):match.end()]
            unneeded = UNNEEDED_NAME.search(match[1] or match[2] or "") is not None
            found.append(("any error" + UNNEEDED * unneeded, line_at(text, match.start()), not unneeded, re.search(r'//|/\*', block) is not None))
    return found


def commented(text, masked, first, end):
    """Whether a comment stands in the lines of something, or right above them."""
    start = text.rfind("\n", 0, first) + 1
    above = text[text.rfind("\n", 0, max(0, start - 1)) + 1:start].strip()
    return above.startswith(("//", "/*", "*")) or any(masked[match.start()] == " " for match in re.compile(r'//|/\*').finditer(text, start, (text + "\n").find("\n", end)))


def opening_of(masked, offset):
    """Return where the braces around an offset open."""
    depth = 0
    for match in re.finditer(r'[{}]', masked[:offset][::-1]):
        depth += 1 if match[0] == "}" else -1
        if depth < 0:
            return offset - match.end()
    return 0


def effort(name):
    return BEST_EFFORT.fullmatch(name) is not None and not KEEPS.search(name)


def dropped(text):
    """Return ({(function, what it calls): how often it does something with the result}, [(function, call, line, whether a comment says why)] of the results that a Rust source throws away)."""
    masked, used, found = rust.mask(text), Counter(), []
    spans = sorted((match.start(), end, match["name"]) for match, _, body, end in rust.bodies(masked) if body is not None)
    starts = [first for first, _, _ in spans]

    def around(offset):
        return next((name for _, end, name in reversed(spans[max(0, bisect_right(starts, offset) - 20):bisect_right(starts, offset)]) if offset < end), "")

    for match in RUST_CALL.finditer(masked):
        if not NO_ERROR.fullmatch(match[1]) and (not effort(match[1]) or PASSED_ON.match(masked, closing(masked, match.end() - 1))):
            used[(around(match.start()), match[1])] += 1
    for match in RUST_DROPS.finditer(masked):
        # The last call at the end of the chain is the one whose result goes
        name, (at, last) = "", match.span(match.lastgroup)
        while at < last:
            call = RUST_CALL.match(masked, at, last)
            if call and call[1] not in ("map_err", "unwrap", "expect", "ok", "context", "with_context"):
                name = call[1]
            at = closing(masked, call.end() - 1) if call else closing(masked, at) if masked[at] in "([{" else at + 1
        if name and not NO_ERROR.fullmatch(name):
            place, start = around(match.start()), match.end() - len(masked[match.start():match.end()].lstrip())
            used[(place, name)] -= not effort(name)
            found.append((place, name, line_at(text, start), commented(text, masked, start, match.end())))
    return used, found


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
    # Rust: what a function did with the results of its calls
    heeded, reasoned = {repository.base: Counter(), repository.head: Counter()}, set()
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
                    note(("suppressed", f"{name} for a whole {wide}"), line)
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
            if ending == ".rs":
                used, thrown_away = dropped(text)
                heeded[commit].update(used)
                for place, name, line, reason in thrown_away:
                    if reason and commit == repository.head:
                        reasoned.add((place, name))
                    note(("swallowed", f"the result of {name}() in {place}" if place else f"the result of {name}()"), line)
                for match in RUST_ONLY.finditer(masked):
                    note(("test-detection", " ".join(match[0].split()) + ")" * match[0].count("(")), line_at(text, match.start()))
                for one in rust.attributes(masked, text):
                    if any(rust.called(said, "cfg") and rust.holds(rust.called(said, "cfg"), {"test": True}) is False for said in one.said) and not re.compile(r'(?:pub(?:\([^)]*\))?\s+)?use\b').match(masked, one.end):
                        what = re.compile(r'(?:pub(?:\([^)]*\))?\s+)?(?:\w+\s+)*?(?:fn|const|static|struct|mod|let)\s+(\w+)').match(masked, one.end)
                        note(("test-detection", f"#[cfg(not(test))]{f' for {what[1]}' if what else ''}"), line_at(text, one.start))
            for match in TEST_ENVIRONMENT.finditer(text):
                if (ending in JVM or not JVM_CLASS.match(match[0])) and not in_comment(path, text, masked, match.start()):
                    note(("test-detection", match[0]), line_at(text, match.start()))
            for match in CHECKED.finditer(text):
                line = line_at(text, match.start())
                if not in_comment(path, text, masked, match.start()) and not QUIETER.search("\n".join(lines[max(0, line - 2):line + 3])):
                    note(("test-detection", match[0]), line)
    found = []
    # Counting over all files: code that only moved to another file is not new
    for key, count in (after - before).items():
        rule, name = key
        decide = key in certain if rule == "swallowed" else rule != "suppressed" or name in dangerous or re.search(r' for a whole \w+$', name) is not None
        call = re.fullmatch(r'the result of (\w+)\(\)(?: in (\w+))?', name) if rule == "swallowed" else None
        if call:
            place = call[2] or "", call[1]
            decide = heeded[repository.head][place] < heeded[repository.base][place] and place not in reasoned
            if not decide and not KEEPS.search(call[1]):
                continue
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
