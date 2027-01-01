"""Find tests that stay green when the code is broken: they never run the code of the project, only ask their own mock,
read the source as text, compare a value with itself, or keep their checks where nothing runs them."""

import ast
import builtins
from collections import defaultdict
from dataclasses import dataclass, replace
import re
import textwrap

from . import jvm, outline, python_tests, rust, testsuite
from .hollow import hollow
from .lent import checks_of, lent
from .problem import LISTENS, NOTICED, REPEATED, RUNS_NOW, Problem
from .rust_tests import CHECK as RUST_CHECK, LEAVE
from .source import expression_end, match_braces
from .subjects import EVERYTHING, IMPORT, Subjects


NAME = re.compile(r'[A-Za-z_$][\w$]*')
TEXT = re.compile(r'"""([\s\S]*?)"""|"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`([^`]*)`')
# A test that starts the program or asks a running one needs no name of it
OUTSIDE = re.compile(
    r'\bcy\.\w|\bpage\.\w|\bbrowser\.\w|\bXCUIApplication\b|\bUiDevice\b|\bApplicationProvider\b|\bInstrumentationRegistry\b|\bActivityScenario\b|\bcomposeRule\b|\bR\.\w|\bBuildConfig\b|\bGradleRunner\b|'
    r'\bsubprocess\.|\brunpy\.|\bimportlib\.|\bspec_from_file_location\b|\bexec\.Command|\bProcessBuilder\b|\bRuntime\.getRuntime\(\)\.exec|\bchild_process\b|\bexecFile\w*\(|\bspawn\w*\(|\bfetch\(|\bsupertest\b|\bhttptest\.|'
    r'\bClass\.forName\b|\bgetDeclared(?:Constructor|Method|Field)s?\b|\bnewInstance\s*\(|\bjavaClass\b|\bServiceLoader\b|\bgetResource\w*\(|\bresources\.\w|\bBundle\.\w|\bSystem\.load\w*\(|\bexternal\s+fun\b')
OUTSIDE_RUST = re.compile(r'\bCommand\s*::|\bcargo_bin\w*|\bCARGO_BIN_EXE\w*|\bTestCases\s*::|\breqwest\b|\bextern\s+"|\blibloading\b')
READS = re.compile(r'\bread_to_string\b|\binclude_(?:str|bytes)\s*!|\bfs\s*::\s*read\w*|\.(?:readText|readLines|readString|useLines|bufferedReader|read_text|readAllLines|readAllBytes|readBytes)\b|\bFiles\.(?:read|lines)\w*|\breadFileSync\b|\breadFile\b|\bopen\s*\(|\bos\.ReadFile\b|\bioutil\.ReadFile\b|'
                   r'\bString\s*\(\s*contentsOf\w*|\bgetsource\b|\?raw\b')
GETS_SOURCE = re.compile(r'\b(?:getsource(?:lines)?|findsource)\s*\([^()]*\)')
# Looking through many files checks a rule for all of them, such as "nobody calls this directly"
MANY = re.compile(r'\bwalk\w*\s*\(|\bwalk(?:TopDown|BottomUp)\b|\brglob\b|\bglob\w*\s*\(|\blistFiles\b|\biterdir\b|\breaddir\w*\b|\bos\.walk\b|\bWalkDir\b|\benumerator\s*\(|\bgetmembers\b|\b(?:iter_modules|walk_packages|__subclasses__)\b')
SOURCE_FOLDER = re.compile(r'\bsrc/main\b|"(?:src|main|java|kotlin|Sources)"|"\.?(?:kt|java|swift)"')
OF_PROJECT = re.compile(r'\bsrc/|\bres/|\bassets/|\.(?:xml|json|toml|ya?ml|gradle(?:\.kts)?|properties|md)\b|\buser\.dir\b|__file__|\b__dirname\b|\bimport\.meta\b')
SOURCE_FILE = re.compile(r'(?<![\w$./{}-])[\w$./{}-]*\.(?:kt|java|swift|py|go|[cm]?[jt]sx?|vue|svelte|cpp|cc|c|h|m|mm|rs)$')
# Looking for a word in what was read; a program that is read to be run is no text
SEARCHES = re.compile(r'\b(?:contains|indexOf|substringAfter\w*|substringBefore\w*|substring|matches|containsMatchIn|Regex|toRegex|find|findAll|lines|includes|match|search|toMatch|toContain|assertIn|Contains|count|startsWith|starts_with|split)\b|\bin\s+\w+|\bre\.\w+')
MOCK = re.compile(r'\b(?:mockk|coMockk|mock|Mockito\.mock|mock\s*<[^>()]*>)\s*(?:<[^>()]*>)?\s*\(|\b(?:Magic|Async|NonCallable)?Mock\s*\(|\bcreate_autospec\s*\(|\b(?:jest|vi|sinon)\.(?:fn|mocked|stub|mock|spyOn)\s*(?:<[^>()]*>)?\s*\(')
MOCKED = re.compile(r'\b(?:(?:va[lr]|const|let|final|private|lateinit|internal)\s+)*(?P<name>\w+)\s*(?::[^=\n()]{1,300}+)?=\s*(?=(?:(?:\w+\.)*(?:mockk|coMockk|mock|Mock|MagicMock|AsyncMock|create_autospec)|(?:jest|vi|sinon)\.(?:fn|stub))\s*[<(])')
MARKED_MOCK = re.compile(r'@(?:field:)?(?:Relaxed)?Mock(?:K|Bean)?(?:\([^)]*\))?\s+(?:(?:private|lateinit|var|val|internal|public|protected|final)\s+)*(?:(\w+)\s*:|[\w<>?,. ]+?\s+(\w+)\s*;)')
# Whoever gets the mocks without being handed them
INJECTED = re.compile(r'\bInject\w*|\b(?:init|open)Mocks\b|\bMockKAnnotations\b|\bmockk(?:Object|Static|Constructor)\b|\bmockStatic\b|\bpatch\b|\b(?:jest|vi)\.(?:mock|spyOn)\b|\bloadKoinModules\b|\bdeclareMock\b|\bmonkeypatch\b')
MOCK_LIBRARY = re.compile(r'\bmockk\b|\bmockito\b|\bunittest\.mock\b|\bfrom mock\b|\bimport mock\b|\b(?:jest|vi|sinon)\.|\bMock[A-Z]\w*\b')
# A mock that runs the real methods
REAL_CODE = re.compile(r'(\bmock)\s*\((?=[^()]*\bCALLS_REAL_METHODS\b|[^()]*\)\s*\{[^{}]*\bcallRealMethod\b)')
STUB_BLOCK = re.compile(r'\b(?:every|coEvery|justRun|coJustRun|(?:co)?[vV]erify(?:All|Order|Sequence|NoInteractions|NoMoreInteractions|ZeroInteractions|Count|Blocking)?\b|stub)\s*(?:\([^()]*\))?\s*(?=\{)')
STUB_CALL = re.compile(r'(?:\b(?:whenever|given|[vV]erify(?:All|Order|Sequence|NoInteractions|NoMoreInteractions|ZeroInteractions|Count|Blocking)?\b|willReturn|doReturn|doThrow|doAnswer|doNothing|lenient)|`when`|\bwhen)\s*(?=\()')
VERIFIED = re.compile(r'\b(?:co)?[vV]erify(?:All|Order|Sequence|NoInteractions|NoMoreInteractions|ZeroInteractions|Count|Blocking)?\b\s*(?:\([^()]*\))?\s*(?=\{)|\bverify\s*(?=\()')
CLASS_LITERAL = re.compile(r'\b[A-Z][\w.]*(?:::class(?:\.java)?|\.class|\.self)\b')
TYPE_AFTER_COLON = re.compile(r':\s*(?:suspend\s+)?[A-Z][\w.]*(?:<[^=\n(){}]*>)?\??(?=\s*(?:[=,){\n;]|by\b))')
CHECKED = re.compile(r'(?<![\w.])(?:(?:Assert(?:ions)?|Truth|assertions|assert|require)\.)?(?P<name>(?:XCTA|a)ssert\w*|expect|#expect|Equal|True|False|strictEqual|deepEqual|deepStrictEqual|equal)\s*(?:<[^>()]*>)?\s*\(')
MATCHER = re.compile(r'\s*\.\s*(?:isEqualTo|isSameAs|isSameInstanceAs|toBe|toEqual|toStrictEqual|isTrue|isFalse|toBeTruthy|toBeFalsy)\s*(?=\()')
CONSTANT = re.compile(r'\s*(?:-?\d[\w.]*|true|false|True|False|null|None|nil|undefined|"_*"|\'_*\'|"""_*""")\s*')
EQUALS = re.compile(r'(?:assert)?(?:That)?(?:Equals?|Same|ContentEquals|ArrayEquals|Is|CountEqual|ListEqual|DictEqual|IterableEquals|strictEqual|deepEqual|deepStrictEqual|equal)$|XCTAssertEqual$')
ASSIGNED = r'(?:\b(?:va[lr]|const|let|var|final\s+[\w<>\[\],]+|[A-Z][\w<>\[\],]*|int|long|boolean|double)\s+|^[ \t]*|[;{{]\s*){name}\s*(?::[^=\n]{{1,300}}+)?(?::=|=)(?!=)\s*([^\n;]+)'
FALLBACK = r'(?:\?:|\?\?|\|\||\bor\b)\s*{value}\s*\)?\s*$|\.(?:getOrElse|orElse|getOrDefault|orElseGet|ifNull|unwrap_or(?:_else)?)\s*(?:\([^{{}}]*?[(,]?\s*{value}\s*\)|\{{\s*(?:\w+\s*->)?\s*{value}\s*\}}|\(\s*{value}\s*\))\s*$'
WHOLE_RANGE = re.compile(r'(?<![\w.])(?P<name>\w[\w.()]{0,200}+)\s*>=?\s*(?P<low>-?\d+(?:\.\d+)?)\s*(?:\|\||\bor\b)\s*(?P=name)\s*<=?\s*(?P<high>-?\d+(?:\.\d+)?)|(?<![\w.])(?P<other>\w[\w.()]{0,200}+)\s*<=?\s*(?P<top>-?\d+(?:\.\d+)?)\s*(?:\|\||\bor\b)\s*(?P=other)\s*>=?\s*(?P<bottom>-?\d+(?:\.\d+)?)')
NEW_OBJECT = re.compile(r'\s*(?:hash\s*\(\s*)?(?:new\s+)?(?:\w+\.)*[A-Z]\w*(?:<[^<>()]*>)?\s*(?P<given>\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))\s*(?:\.\s*(?:hashCode|toString)\s*\(\s*\)|\.\s*hashValue|\))?\s*')
# Every result is one of the two
EITHER = re.compile(r'\s*+(?P<asked>\S(?:.*?\S)?)\s*\.\s*is_(?:ok|some)\s*\(\s*\)\s*\|\|\s*(?P=asked)\s*\.\s*is_(?:err|none)\s*\(\s*\)\s*', re.DOTALL)
NEVER_CALLED = r'(?:clearMocks\s*\(\s*(\w+)[^)]*\)|\b(\w++)\s*\.\s*(?:mock(?:Clear|Reset)|reset_mock)\s*\(\s*\)|(?<![\w.])(?:clearInvocations|reset)\s*\(\s*(\w+)\s*\))\s*;?\s*\n\s*(?:expect\s*\(\s*(?:\2)\s*\)\s*\.\s*not\b|(?:co)?[vV]erify\s*\(\s*exactly\s*=\s*0|verify\s*\(\s*(?:\3)\s*,\s*never|(?:\2)\s*\.\s*assert_not_called|verifyNo\w*|confirmVerified)'
NEVER_CALLED = re.compile(NEVER_CALLED)
ANOTHER_THREAD = re.compile(r'\b(?:backgroundScope|GlobalScope)\s*\.\s*(?:launch|async)\s*(?:\([^()]*\))?\s*(?=\{)|(?<![\w.])thread\s*(?:\([^()]*\))?\s*(?=\{)|(?<![\w.])Thread\s*(?=[({])')
# For root every file can be written, so a test that takes rights away has nothing to see there
RIGHTS = re.compile(r'\bset_permissions\s*\(')
MACHINE = re.compile(r'\benv\s*::\s*var\w*|\boption_env\s*!|\bcfg\s*!|\bgeteuid\b|\b(?:\w+_)?(?:available|installed|supported)\b|\bSDK_INT\b|\bBuild\.|\bgetenv\b|\bgetArguments\b|\benviron\w*|\b\w*[eE]nvironment\b|\bprocess\.(?:env|platform)\b|\bsys\.platform\b|#available|\bos\.name\b|\bisAvailable\b|\bhasSystemFeature\b')
LOOP = re.compile(r'\b(?:for|while|repeat)\b|\.\s*forEach')
LAZY_STEP = re.compile(r'\.\s*(peek|onEach|map|filter)\s*(?=[({])')
ENDS_CHAIN = re.compile(r'\.\s*(?:collect\w*|toList|toSet|toMap|to[A-Z]\w*|first\w*|last\w*|single\w*|count|launchIn|forEach\w*|reduce|fold|joinToString|sum\w*|any\w*|all\w*|none\w*|find\w*|iterator|get|test|min\w*|max\w*|awaitAll)\b')
# What pytest and its common plugins hand to a test, and none of it is the code
OF_PYTEST = {"tmp_path", "tmp_path_factory", "tmpdir", "tmpdir_factory", "monkeypatch", "capsys", "capsysbinary", "capfd", "capfdbinary", "caplog", "request", "recwarn", "pytestconfig",
             "record_property", "record_xml_attribute", "record_testsuite_property", "cache", "doctest_namespace", "subtests", "mocker", "benchmark", "self", "cls"}
PATCHES = re.compile(r'@(?:\w+\.)*patch(?:\.\w+)?\s*\(')
FILLED = re.compile(r'@(?:\w+\.)*given\b')
FIXTURE = re.compile(r'@(?:\w+\.)*fixture\b')
FLOW = re.compile(r'\bimport\s+kotlinx\.coroutines\.flow\.(?:onEach|map|filter|\*)|\basSequence\s*\(')


@dataclass(frozen=True)
class Chunk:
    """A declaration of a test file outside of its tests."""
    names: tuple
    text: str
    masked: str
    # Runs before every test, or cannot be told apart from what does
    always: bool = False
    words: frozenset = frozenset()
    # The test class whose setup it is; the tests of other classes run without it
    owner: str = ""


def chunk(names, text, masked, always=False, owner=""):
    return Chunk(tuple(names), text, masked, always, frozenset(NAME.findall(masked)), owner)


def own_head(path, head):
    """Return the annotations of a Kotlin or Java test without the declarations in front of them, which the first test of a class has in its head."""
    if not path.endswith(JVM):
        return head
    lines, depth, first = head.split("\n"), 0, 0
    for number in range(len(lines) - 1, -1, -1):
        line = lines[number].strip()
        depth += sum(map(line.count, ")]}")) - sum(map(line.count, "([{"))
        if depth <= 0 and line and not line.startswith(("@", "//", "*", "/*")) and not re.search(r'\bfun\b|\bvoid\b', line) and any(one.strip().startswith("@") for one in lines[number + 1:]):
            first = number + 1
            break
    return "\n".join(lines[first:])


def arguments(masked, text, opening):
    """Return ([(masked, text) of each argument], end) of the brackets that open at an offset."""
    depth, first, found = 0, opening + 1, []
    for match in re.compile(r'[(){}\[\],]').finditer(masked, opening):
        if match[0] in "({[":
            depth += 1
        elif match[0] in ")}]":
            depth -= 1
            if not depth:
                found.append((masked[first:match.start()], text[first:match.start()]))
                return [one for one in found if one[1].strip()], match.end()
        elif match[0] == "," and depth == 1:
            found.append((masked[first:match.start()], text[first:match.start()]))
            first = match.end()
    return found, len(masked)


def cut(masked, text, first, end):
    return masked[:first] + re.sub(r'[^\n]', " ", masked[first:end]) + masked[end:], text[:first] + re.sub(r'[^\n]', " ", text[first:end]) + text[end:]


def without_mocks(masked, text):
    """Blank whatever only sets up or asks a mock, and return (masked, text, names of the mocks)."""
    names = {match["name"] for match in MOCKED.finditer(masked)} | {one or other for one, other in MARKED_MOCK.findall(masked)}
    for pattern in (MOCKED, MARKED_MOCK):
        for match in list(pattern.finditer(masked)):
            masked, text = cut(masked, text, *match.span())
    for pattern in (MOCK, STUB_BLOCK, STUB_CALL):
        at = 0
        while match := pattern.search(masked, at):
            opening = match.end() - 1 if pattern is MOCK else match.end()
            masked, text = cut(masked, text, match.start(), jvm.closing(masked, opening))
            at = match.end()
    for pattern in (CLASS_LITERAL, TYPE_AFTER_COLON):
        masked = pattern.sub(lambda match: re.sub(r'[^\n]', " ", match[0]), masked)
    return masked, text, names


LOCAL = re.compile(r'\b(?:va[lr]|for\s*\()\s*(\w+)|\b(\w+)\s*:(?!:)|\{\s*(\w+)(?:\s*,\s*(\w+))?\s*->')


def outer_names(masked):
    """Return the names that a piece of Kotlin or Java takes from outside: no local values, no properties of something and no names of arguments."""
    local = {name for match in LOCAL.finditer(masked) for name in match.groups()}
    return {match[0] for match in NAME.finditer(masked) if (after := masked[match.end():match.end() + 3].lstrip())[:1] in ("(", "{")
            or match[0] not in local and masked[match.start() - 1:match.start()] != "." and not re.match(r'=(?!=)', after)}


def asked_for(chunks):
    """Return declarations that only count when somebody calls or names them, as the ones that they name themselves do."""
    return [replace(one, always=False, words=outer_names(one.masked)) for one in chunks]


def closure(words, chunks, scope=""):
    """Return the declarations of a test file that a test with these words, in a class of this name, uses, also through others."""
    used, taken, waiting = set(words), [], list(chunks)
    while True:
        now = [one for one in waiting if one.always and (one.owner in ("", scope) or one.owner in used) or used & set(one.names)]
        if not now:
            return taken
        waiting = [one for one in waiting if one not in now]
        taken += now
        for one in now:
            used |= one.words


EXTENSION = re.compile(r'\bfun\s+(?:<[^>]*>\s*)?(\w+)(?:<[^>]*>)?\.(\w+)\s*\(')
# A name that many types have anyway
PLAIN = {"toString", "equals", "hashCode", "invoke", "close", "copy", "get", "set", "plus", "minus"}
SPY = re.compile(r'\b(?:va[lr]\s+)?(\w+)\s*(?::[^=\n()]{1,300}+)?=\s*(?:spyk?\s*(?:<[^>]*>)?\s*\(|Mockito\s*\.\s*spy\s*\()|@Spy\w*\s+(?:lateinit\s+)?(?:private\s+)?(?:va[lr]\s+|\w+\s+)(\w+)')


PROPERTY = re.compile(r'^[ \t]*(?:@[\w:.]+(?:\([^)\n]*\))?[ \t]+)*(?:(?:private|internal|public|protected|lateinit|override|const|final|static)[ \t]+)*(?:va[lr]|[A-Z][\w<>,.?]*)[ \t]+(\w+)\b', re.MULTILINE)


def jvm_chunks(path, text):
    masked = jvm.readable(path, text)
    pairs = match_braces(masked)
    functions = sorted(jvm.functions(masked, pairs))
    if not functions:
        return []
    shown = masked_like(path, text)
    ends = sorted(end for *_, end in functions)
    found, covered = [], bytearray(len(masked) + 1)
    headers = {start: jvm.header_of(masked, ends, start) for start, *_ in functions}
    tests = [start for start, header in headers.items() if jvm.TEST.search(header)]
    for start, name, body, end in functions:
        if covered[start]:
            continue
        covered[start:end] = b"\1" * (end - start)
        last = end + (masked[end:end + 1] == "}")
        if start not in tests:
            found.append(chunk((name,), text[start:last], shown[start:last], bool(re.search(r'@Before\w*|@Rule|@get:Rule|@Parameter', headers[start]))))
    for body, end, name in jvm.classes(masked, pairs):
        first = masked.rfind("\n", 0, body) + 1
        if any(body < start < end for start in tests):
            # The head of a test class names the class that it extends and its rules
            found.append(chunk((name,), re.sub(rf'\b{re.escape(name)}\b', " ", text[first:body], count=1), re.sub(rf'\b{re.escape(name)}\b', " ", shown[first:body], count=1), True))
        elif not covered[body]:
            found.append(chunk((name,), text[first:end + 1], shown[first:end + 1]))
            covered[first:end] = b"\1" * (end - first)
    for match in PROPERTY.finditer(masked):
        if covered[match.start(1)]:
            continue
        end = masked.find("\n", match.end())
        end = end if end >= 0 else len(masked)
        # A value over several lines ends where its brackets do, or where no line goes on with it
        for _ in range(400):
            piece = masked[match.start():end]
            if end < len(masked) and (sum(map(piece.count, "({[")) > sum(map(piece.count, ")}]")) or re.match(r'\s*(?:\??\.|by\b|=)', masked[end:end + 80]) or re.search(r'(?:=|\bby|[+,&|?:])\s*$', piece[-8:])):
                after = masked.find("\n", end + 1)
                end = after if after >= 0 else len(masked)
            else:
                break
        above = masked[max(0, masked.rfind("\n", 0, max(0, match.start() - 1))):match.start()]
        found.append(chunk((match[1],), text[match.start():end], shown[match.start():end], "@" in above and "Rule" in above))
    return found


def chunks_of(path, text, cases):
    """Return the declarations of a test file outside of its tests, without its imports."""
    ending = outline.suffix(path)
    if ending in JVM:
        return jvm_chunks(path, text)
    if ending == ".py":
        return [chunk(names, body, python_tests.mask_python(body), always, owner) for names, body, always, owner in python_tests.declarations(text)]
    if ending == ".rs":
        masked, tests = rust.mask(text), {case.name for case in cases}
        return [chunk(names, text[first:end], masked[first:end]) for names, first, end in rust.items(masked) if not tests & set(names)]
    lines, inside = text.splitlines(), set()
    for case in cases:
        inside.update(range(case.line, case.line + case.body.count("\n") + 1 + case.head.count("\n")))
    rest = "\n".join("" if number in inside else line for number, line in enumerate(lines, 1))
    for pattern in (r'^\s*import\b[^;]*?(?:from\s*)?["\'][^"\']+["\'];?', r'^\s*(?:const|let|var)\s+[^=;]+=\s*require\([^)]*\);?', r'^import\s*\([^)]*\)', r'^\s*(?:@testable\s+)?import\s+\w+\s*$', r'^package\s+\w+'):
        rest = re.sub(pattern, " ", rest, flags=re.MULTILINE)
    return script_chunks(rest, masked_like(path, rest)) if ending in outline.SCRIPT else [chunk((), rest, masked_like(path, rest), True)]


SCRIPT_KEEPS = re.compile(r'\b(?:const|let|var)\s+(?:([\w$]+)|(\{[^{}]*\}|\[[^\[\]]*\]))|\b(?:function\b\s*\*?|class)\s*([\w$]+)')


def script_chunks(text, masked):
    """Tell what a script declares, on its own or in a describe block, from what it does before every test."""
    pairs, groups, found = match_braces(masked), [(one.end(), jvm.closing(masked, one.end())) for one in outline.SCRIPT_TEST.finditer(masked)], []
    rest = text, masked
    for match in SCRIPT_KEEPS.finditer(masked):
        start = match.start()
        if rest[1][start] == " " or len([1 for first, end in pairs.items() if first < start < end]) != len([1 for first, end in groups if first < start < end]):
            # A local value of a function
            continue
        if match[3]:
            opening = masked.find("(", start) if match[0].startswith("function") else start
            opening = masked.find("{", jvm.closing(masked, opening) if opening > start else start)
            end = jvm.closing(masked, opening) if opening >= 0 else len(masked)
        else:
            end = expression_end(masked, start) + 1
        found.append(chunk(NAME.findall(match[1] or match[2] or match[3]), text[start:end], masked[start:end]))
        rest = cut(rest[1], rest[0], start, end)[::-1]
    return [*found, chunk((), *rest, True)]


JVM = (".kt", ".java")
NOTHING_OF_OURS = "uses nothing that the project ships"
VALUE = re.compile(r'^[ \t]*(?:(?:val|var|let|const|final)\s+)?(\w+)(?:\s*:[^=\n]+)?\s*=(?!=)([^\n]+)', re.MULTILINE)


def masked_like(path, text):
    ending = outline.suffix(path)
    if ending in JVM:
        return jvm.mask(text, templates=ending == ".kt", keep_template_code=ending == ".kt")
    if ending == ".py":
        return python_tests.mask_python(text)
    # A renamed file may have had an ending that nothing here reads
    return outline.LANGUAGES[ending].mask(text) if ending in outline.LANGUAGES else text


# A project that the test wrote itself is no source of this one
TEMPORARY = re.compile(r'\btempfile\b|\bTemporaryDirectory\b|\bTemporaryFolder\b|\btmp_?[pP]ath\w*|\b@?TempDir\b|\bmkdtemp\w*|\bcreateTemp\w*|\bt\.TempDir\b')


# write("Cart.kt", ...) and File(folder, "Cart.kt").writeText(...)
WRITES = re.compile(r'[wW]rite\w*\s*\([^()"\n]*"([^"\n]+)"|"([^"\n]+)"\)\s*\.\s*write(?:Text|Bytes|_text|_bytes)\b')
# A test that loads or starts a file runs it, and says so with its name as well
STARTS_FILE = re.compile(r'\bspec_from_file_location\b|\bexec_module\b|\bimport_module\b|\brunpy\b|\bsubprocess\b|\bsys\.executable\b')
RUST_READ = re.compile(r'\binclude_(?:str|bytes)\s*!|\bread_to_string\b|\bfs\s*::\s*read\b')
RUST_KEPT = re.compile(r'\b(?:let\s+(?:mut\s+)?|const\s+|static\s+)(\w+)\s*(?::[^=;]+)?=\s*([^;]*);')
RUST_SEARCH = r'(?:\s*\.\s*(?:unwrap|expect|as_str|as_ref|to_string|clone|replace|to_lowercase|trim)\s*\([^()]*\)|\s*\?)*\s*\.\s*(?:contains|find|rfind|matches|lines|split\w*|starts_with|ends_with|match_indices|chars)\b'
READ_AT_ONCE = re.compile(r'["\'`][^\n]{0,80}?(?:\.\s*(?:read_text|readText|readLines|read_bytes)\b)')


# The path of a module is no file that somebody reads, unless ?raw asks for its text
MODULE = re.compile(r'\b(?:(?:do|un|doUn|set)?[mM]ock|(?:import|require)(?:Actual|Mock)?)\s*(?:<[^<>\n]{0,200}>\s*)?\(\s*(?:"[^"\n?]*"|\'[^\'\n?]*\')')
RUNS_TEXT = re.compile(r'(?:\bnew\s+(?:\w+\s*\.\s*)?(?:Function|Script)|(?<![\w.])(?:eval|import)|\brunIn\w*Context|\bcompileFunction)\s*(?=\()')


def only_run(masked):
    """Whether a script gives all that it reads to something that runs it, and looks at the text nowhere else."""
    runs, rest = [(one.end(), jvm.closing(masked, one.end())) for one in RUNS_TEXT.finditer(masked)], masked
    if not runs or not READS.search(masked) or ".toString" in masked:
        return False
    given = " ".join(masked[first:end] for first, end in runs)
    for first, end in runs:
        rest = cut(rest, rest, first, end)[0]
    for match in list(re.finditer(r'\b(?:const|let|var)\s+(\w+)[^=\n;]*=', rest)):
        end = expression_end(rest, match.end())
        if READS.search(rest, match.end(), end) and re.search(rf'\b{match[1]}\b', given):
            rest = re.sub(rf'\b{match[1]}\b(?=\s*(?:[:=]))', " ", cut(rest, rest, match.end(), end + 1)[0], count=1)
            if re.search(rf'\b{match[1]}\b', rest):
                return False
    return not READS.search(rest)


HELD = re.compile(r'(?<![\w.$])(?:(?:const|let|var)\s+)?([\w$]+|\{[^{}]*\}|\[[^\[\]]*\])(?:\s*:[^=\n;]{1,200})?\s*(?<![=!<>])=(?![=>])')


# page.open() opens no file
OPENS = re.compile(r'\breadFile(?:Sync)?\b|(?<![\w$.])open\s*\(|\?raw\b')
# These only say what there is, without a line that runs
DECLARES = (".d.ts", ".pyi")
# What a script cannot load
NATIVE = (".rs", ".kt", ".java", ".swift", ".go", ".py", ".c", ".cc", ".cpp", ".h", ".m", ".mm")


def compiled(body, parts):
    """Whether a script runs the source that it reads, maybe after parsing and translating it, and the test only looks at what the running code does.

    The text, and whatever is made of it, is followed through the values and functions of the file up to new Function(...). What comes out of that is no text any more."""
    whole = "\n".join((body, *(part.masked for part in parts)))
    if not RUNS_TEXT.search(whole) or not OPENS.search(whole) or re.search(r'\.\s*toString\s*\(\s*\)', whole):
        return False
    functions = [(set(part.names), part.masked) for part in parts if not part.always and re.match(r'\s*(?:(?:async\s+)?function\b|(?:const|let|var)\b[^=\n]*=\s*(?:async\s*)?(?:\([^()]*\)|[\w$]+)\s*=>)', part.masked)]
    made = [(set(NAME.findall(one[1])), whole[one.end():expression_end(whole, one.end()) + 1]) for one in HELD.finditer(whole)] + functions
    # What a function calls source may be something else than the source outside of it
    made = [(names, said, mentioned(said) - (bound(said) if (names, said) in functions else set())) for names, said in made]
    runners = set()
    while more := {name for names, said in functions if RUNS_TEXT.search(said) or runners & mentioned(said) for name in names} - runners:
        runners |= more

    def runs(said):
        return RUNS_TEXT.search(said) is not None or bool(runners & mentioned(said))

    texts = set()
    while more := {name for names, said, words in made if not runs(said) and (OPENS.search(said) or texts & words) for name in names} - texts:
        texts |= more
    if not any(runs(said) and (OPENS.search(said) or texts & mentioned(said)) for said in (*(said for _, said, _ in made), *(part.masked for part in parts), body)):
        return False

    def beside(said):
        """Return a text without what it hands to something that runs it."""
        for one in (*RUNS_TEXT.finditer(said), *(re.finditer(rf'(?<![\w$.])(?:{"|".join(map(re.escape, sorted(runners)))})\s*(?=\()', said) if runners else ())):
            said = cut(said, said, one.end(), jvm.closing(said, one.end()))[0]
        return said

    # A helper may search the text before it runs it
    asked, seen = mentioned(body), set()
    while more := [(names, said) for names, said in functions if names & asked and not names & seen]:
        for names, said in more:
            seen |= names
            asked |= mentioned(said)
            given = {name for one in RUNS_TEXT.finditer(said) for name in mentioned(said[one.end():jvm.closing(said, one.end())])} & bound(said)
            rest = beside(said)
            for one in outline.SCRIPT_CHECK.finditer(rest):
                check = rest[one.start():expression_end(rest, one.end()) + 1]
                if SEARCHES.search(check) and OPENS.search(check) or any(searched(name, check) for name in (texts | given) & mentioned(check)):
                    return False
    body = beside(body)
    return not OPENS.search(body) and not texts & mentioned(body)


def searched(name, check):
    """Whether a check looks for something in the text of that name, and does not only name it in its message."""
    name = rf'(?<![\w$.]){re.escape(name)}(?![\w$])'
    return re.search(rf'{name}(?:\s*\.\s*\w+\s*\([^()]*\))*\s*\.\s*(?:includes|indexOf|lastIndexOf|match|matchAll|search|startsWith|endsWith|split)\b|'
                     rf'\b(?:match|doesNotMatch|test)\s*\(\s*{name}|\bexpect\s*\(\s*{name}[^;]*\b(?:toContain|toMatch)\b', check) is not None


def mentioned(masked):
    """Return the names of a text that stand for a value; in { source: text } and entry.source that is only text."""
    return {one[0] for one in NAME.finditer(masked) if (masked[max(0, one.start() - 1):one.start()] != "." or masked[max(0, one.start() - 3):one.start()] == "...")
            and not (KEY.match(masked, one.end()) and OPENED.search(masked, max(0, one.start() - 200), one.start()))}


def bound(masked):
    """Return the names of the parameters and values that a function has for itself."""
    return {name for one in HELD.finditer(masked) if re.match(r'(?:const|let|var)\b', one[0]) for name in NAME.findall(one[1])} | {
        name for one in re.finditer(r'\(([^()]*)\)\s*(?:=>|\{)|\b(?:const|let|var)\s+([^=;()]*?)\s+(?:of|in)\b', masked) for name in NAME.findall(one[1] or one[2] or "")}


KEY = re.compile(r'\s*:')
OPENED = re.compile(r'[{,]\s*$')


def only_others(text):
    """Whether a script says in every call that reads which file it wants, and none of them is a source file."""
    said = [text[match.end():jvm.closing(text, match.end())] for match in re.finditer(r'\breadFile(?:Sync)?\s*(?=\()', text)]
    named = [re.findall(r'["\'`]([^"\'`\n]*\.\w+)["\'`]', one) for one in said]
    return not READS.search(re.sub(r'\breadFile(?:Sync)?\b', "", text)) and bool(named) and all(one and not any(map(SOURCE_FILE.search, one)) for one in named)


def without_unasked(parts, asked):
    """Leave out the files that a setup reads into a value, when neither the test, whose words are asked, nor anybody else looks at that value."""
    found = []
    for part in parts:
        text, masked = part.text, part.masked
        for match in re.finditer(r'\b(\w+)\s*=(?![=>])', masked) if part.always and READS.search(masked) else ():
            end = expression_end(masked, match.end()) + 1
            words = asked.union(*(one.words for one in parts if one is not part and match[1] not in one.names), NAME.findall(masked[:match.start()]), NAME.findall(masked[end:]))
            if READS.search(masked, match.end(), end) and match[1] not in words:
                masked, text = cut(masked, text, match.start(), end)
        found.append(replace(part, text=text, masked=masked))
    return found


def reads_source(text, code, masked=""):
    """Return the source file of the project that a test opens as text, or "", and whether it looks through many files.

    With the masked text it only looks for a file whose name is written down."""
    if not READS.search(text) or not SEARCHES.search(text):
        return "", False
    text = MODULE.sub(" ", text)
    if not masked and MANY.search(text) and SOURCE_FOLDER.search(text) and not TEMPORARY.search(text):
        return "source files", True
    elsewhere = TEMPORARY.search(masked or text) or STARTS_FILE.search(masked or text)
    written = [one or other for one, other in WRITES.findall(text)] if TEMPORARY.search(text) else []
    for match in TEXT.finditer(text):
        if elsewhere and not READ_AT_ONCE.match(text, match.end() - 1):
            continue
        said = next((one for one in match.groups() if one is not None), "").split("?")[0].strip()
        if SOURCE_FILE.search(said) and " " not in said and said.rsplit("/", 1)[-1] in code and not any(one.endswith(said) for one in written):
            return said, MANY.search(text) is not None
    return "", False


def searched_in_rust(text, code):
    """Return the source file of the project in which a Rust test looks for words, or "", and False.

    A test cannot run a .rs file that it opens; one in another language may well be started, so there the text itself has to be searched."""
    masked = rust.mask(text)
    kept = {match[1]: match.start(2) for match in RUST_KEPT.finditer(masked)}
    for match in rust.TOKEN.finditer(text):
        said = text[match.end():text.find('"', match.end())] if match[0].endswith('"') and masked[match.end() - 1:match.end()] == '"' else ""
        name = said.rsplit("/", 1)[-1]
        if not SOURCE_FILE.fullmatch(said) or name not in code:
            continue
        # The statement around the name of the file opens it
        first = max(masked.rfind(one, 0, match.start()) for one in ";{}") + 1
        end = masked.find(";", match.end())
        statement = masked[first:end if end >= 0 else len(masked)]
        if not RUST_READ.search(statement) or not SEARCHES.search(masked):
            continue
        names = [name for name, start in kept.items() if first <= start <= match.start()]
        if name.endswith(".rs") or re.search(RUST_SEARCH, statement) or any(re.search(rf'\b{one}{RUST_SEARCH}', masked) for one in names):
            return said, False
    return "", False


BARE_CALL = re.compile(r'(?<![\w.@$])([A-Za-z_]\w*)\s*(?:<[^<>()]*>)?\s*[({]')
# What Kotlin, Java and Python have without an import
BUILT_IN = re.compile(r'\w*(?:Exception|Error|Of|OfNotNull|Array)|empty\w+|build\w+|require\w*|check\w*|String\w*|List|Set|Map|Thread|Object|Regex|Pair|Triple|Any|Unit|Int|Long|Math|System|run|runCatching|with|repeat|error|print\w*|lazy|'
                      r'sequence|generateSequence|synchronized|if|else|for|while|when|switch|try|catch|finally|do|return|throw|super|this|assert|is|in|not|and|or|class|object|interface|init|get|set|constructor|companion|lambda|' + "|".join(dir(builtins)))
FUNCTION = re.compile(r'\s*(?:\w+\s+)*fun\b')
TYPE = re.compile(r'[^\n(]*\b(?:class|interface|object)\s')
# { error("must not run") } and { _, _ -> throw IllegalStateException() }
ALARM = re.compile(r'\{\s*(?:[\w\s,:?]*->\s*)?(?:error\s*\(|throw\b)[^{}]*\}')
PUBLIC_FUNCTION = re.compile(r'^(?!.*\bprivate\b).*\bfun\s+(\w+)\s*\(')
class Judge:
    """Looks at single tests with the code of one commit in mind."""

    def __init__(self, repository, commit, config):
        self.subjects = Subjects(repository, commit, config)
        self.repository, self.commit, self.config = repository, commit, config
        self.code = {path.rsplit("/", 1)[-1] for path in self.subjects.files if self.subjects.code(path)}
        # {name of a function: files with a member of this name that is not private}, collected when it is first needed
        self.seen, self.functions = {}, None

    def about(self, path, cases):
        if path not in self.seen:
            text = self.repository.read(self.commit, path) or ""
            chunks = chunks_of(path, text, [case for case in cases if case.path == path])
            shared = self.subjects.shared(path, text) - {name for one in chunks for name in one.names}
            self.seen[path] = text, self.subjects.visible(path, text), shared, chunks
        return self.seen[path]

    def checkers(self, path, cases):
        """Return the names of the helpers in a test file that check something, themselves or through others."""
        *_, chunks = self.about(path, cases)
        found = {name for one in chunks for name in one.names if checks_something(path, one.masked)}
        while more := {name for one in chunks for name in one.names if one.words & found} - found:
            found |= more
        return found

    def used(self, case, cases):
        """Return the declarations of its file that a test uses."""
        *_, chunks = self.about(case.path, cases)
        return closure(NAME.findall(masked_like(case.path, own_head(case.path, case.head))) + NAME.findall(masked_like(case.path, case.body)), chunks, case.scope.rpartition(".")[2])

    def whole(self, case, cases):
        """Return (text, masked text) of a test together with whatever it uses of its file."""
        parts = self.used(case, cases)
        return "\n".join((case.body, *(part.text for part in parts))), "\n".join((masked_like(case.path, case.body), *(part.masked for part in parts)))

    def borrowed(self, case, cases, named=False):
        """Return the functions and values of other test files that a Kotlin or Java test uses, also through each other or from the class that it extends.

        With named, only what the test calls or names counts, without equal words and without what runs before every test."""
        if not case.path.endswith(JVM):
            return []
        text, _, _, chunks = self.about(case.path, cases)
        names = outer_names if named else NAME.findall
        chunks = asked_for(chunks) if named else chunks
        used = set(names(masked_like(case.path, case.body)))
        used |= {word for one in closure(used, chunks) for word in one.words}
        used -= {name for one in chunks for name in one.names}
        # {file: (its text, what it declares, the words that somebody looks up in it)}
        files, taken, waiting = {}, [], [(self.subjects.lenders(text), used)]
        while waiting:
            lenders, wanted = waiting.pop()
            for path in sorted({home for name in wanted & set(lenders) for home in lenders[name] if home.endswith(JVM) and home != case.path}):
                if path not in files:
                    said = self.repository.read(self.commit, path) or ""
                    files[path] = self.subjects.lenders(said), jvm_chunks(path, said), set(re.findall(r'\bprivate\s+(?:\w+\s+)*fun\s+(?:<[^>]*>\s*)?(?:[\w.<>?]+\.)?(\w+)', said))
                further, declared, hidden = files[path]
                # Members of its classes are called without their file
                asked = wanted - hidden
                while more := [one for one in declared if one not in taken and asked & set(one.names)]:
                    taken += more
                    # A class lends what it extends; its functions are taken by their own names
                    words = {word for one in more for word in (NAME.findall(one.masked.partition("{")[0]) if TYPE.match(one.masked) else names(one.masked))}
                    asked |= words
                    waiting.append((further, words))
        # What is named like a check or an assumption counts as one by its name
        return [one for one in taken if not TYPE.match(one.masked) and not any(kind.match(f"{one.names[0]}(") for kind in (jvm.CHECK, jvm.ASSUME))]

    def helpers(self, case, cases):
        """Return the functions of other test files that a test uses, whatever its language."""
        return self.borrowed(case, cases) if case.path.endswith(JVM) else [chunk((name,), source, masked) for _, name, source, masked in lent(self, case, cases)[0]]

    def handed(self, case, parts):
        """Return ([declarations of conftest.py files that hand something to a Python test], what these files can use of the code, whether something comes from a place that nobody can see)."""
        folders = case.path.split("/")[:-1]
        files = [path for length in range(len(folders), -1, -1) if (path := "/".join((*folders[:length], "conftest.py"))) in self.subjects.files]
        own = {name for one in self.about(case.path, [])[3] for name in one.names}
        waiting = list(case.asks) + [name for part in parts if FIXTURE.search(part.masked) for name in python_tests.handed_to(part.text)]
        done, taken, visible, unseen = own | OF_PYTEST, [], {}, set()
        while waiting:
            name = waiting.pop()
            if name in done:
                continue
            done.add(name)
            for path in files:
                _, theirs, shared, chunks = self.about(path, [])
                fixture = next((one for one in chunks if name in one.names and FIXTURE.search(one.masked)), None)
                if fixture:
                    # It needs other declarations of its file and other fixtures
                    more = [fixture, *closure(fixture.words, [replace(one, always=False) for one in chunks if one is not fixture])]
                    taken += more
                    visible.update(theirs)
                    waiting += [word for one in more if FIXTURE.search(one.masked) for word in python_tests.handed_to(one.text)]
                    if shared & set().union(*(one.words for one in more)) or name in python_tests.handed_to(fixture.text):
                        unseen.add(name)
                    break
            else:
                unseen.add(name)
        # Decorators fill in arguments as well
        return taken, visible, bool(unseen) and not FILLED.search(case.head) and len(unseen) > len(PATCHES.findall(case.head))

    def functions_of(self, case, cases):
        """Return {name: text} of a test, under the name "", and of the helpers that it uses, also from other test files."""
        found = {"": case.body}
        for one in (*self.used(case, cases), *self.borrowed(case, cases)):
            for name in one.names:
                found[name] = f"{found[name]}\n{one.text}" if name in found else one.text
        return found

    def everywhere(self, case, cases):
        """Return the masked text of a test together with whatever it uses of its file and of other test files."""
        return "\n".join((self.whole(case, cases)[1], *(part.masked for part in self.borrowed(case, cases))))

    def with_borrowed(self, case, cases):
        """Return a test that is counted together with the helpers that it uses from other test files."""
        ending = outline.suffix(case.path)
        if ending == ".java":
            return case
        more = [one.text for one in self.borrowed(case, cases) if FUNCTION.match(one.masked)] if ending == ".kt" else [source for _, _, source, _ in lent(self, case, cases)[0] if source]
        if not more:
            return case
        text = "\n".join((self.about(case.path, cases)[0], *more))
        return next((replace(other, off=case.off) for other in testsuite.cases(case.path, text, collected=True) if (other.line, other.name) == (case.line, case.name)), case)

    def empty(self, case, cases):
        """Return (a test, counted together with helpers of other files when it has no check of its own, the problem of one that nothing can make fail)."""
        if not case.checked:
            case = self.with_borrowed(case, cases)
        text = ""
        if not case.checked:
            others, outside = lent(self, case, cases)
            if any(checks_of(path, masked) for path, _, _, masked in others):
                return replace(case, checked=True), None
            alarmed = self.alarmed(case, cases)
            return case, Problem("test-empty", f"{case.name}{' only fails when a callback runs that should not' if alarmed else ' leaves the check to something from outside of the project' if outside else ''}", not alarmed and not outside)
        if case.total("always_true") >= max(1, case.checks):
            text = "compares a value with itself"
        elif case.hushed:
            text = "catches its own failures"
        elif case.rows == 0 or case.rows and case.rows_off >= case.rows:
            text = f"has no row of input{' that is switched on' if case.rows else ''}, so it never runs"
        return case, Problem("test-empty", f"{case.name} {text}") if text else None

    def only_text(self, case, cases):
        """Return the problem of a test that searches one source file, also when a helper finds and opens it, which may stand in another test file."""
        if MANY.search(case.body):
            return None
        *_, chunks = self.about(case.path, cases)
        # A rule or a field that this test does not name has nothing to do with the file that it reads
        masked = masked_like(case.path, case.body)
        used = closure(NAME.findall(masked), [replace(one, always=False) for one in chunks])
        lent = self.helpers(case, cases)
        source, _ = self.searched(case, "\n".join((case.body, *(one.text for one in used + lent))), used + lent, "\n".join((masked, *(one.masked for one in used))))
        return Problem("test-reads-source", f"{case.name} searches the text of {source.rsplit('/', 1)[-1]}") if source else None

    def runs_code(self, case, cases):
        """Whether a test names something of the code, itself or in a helper: next to its search in the source it may check a result as well."""
        text, visible, _, chunks = self.about(case.path, cases)
        masked = masked_like(case.path, case.body)
        parts = closure(outer_names(masked), asked_for(chunks)) + self.borrowed(case, cases, named=True)
        # Helpers that open the source are no part of the code, and neither is what they open it with
        others = {"File", "Files", "Path", "Paths", *(name for part in parts for name in part.names)} | {alias or name.rpartition(".")[2] for name, _, alias in IMPORT.findall(text) if re.match(r'(?:javax?|kotlinx?)\.', name)}
        said = GETS_SOURCE.sub(" ", "\n".join((masked, *(part.masked for part in parts))))
        return EVERYTHING in visible or bool((set(visible) - others) & set(NAME.findall(said)))

    def knows(self, case, cases):
        """Whether the file says where everything comes from that a test calls. A call that nobody can place may well run the code."""
        if outline.suffix(case.path) not in (*JVM, ".py"):
            return False
        text, visible, shared, chunks = self.about(case.path, cases)
        placed = set(visible) | shared | {name for one in chunks for name in one.names}
        placed |= {name for line in re.findall(r'^[ \t]*(?:import|from)\b[^\n]*', text, re.MULTILINE) for name in NAME.findall(line)}
        placed |= set(re.findall(r'\b(?:fun|def|class|va[lr])\s+(\w+)', text))
        # Pytest hands over fixtures that may stand in another file
        given = re.search(rf'\bdef\s+{re.escape(case.name)}\s*\(([^)]*)\)', text) if case.path.endswith(".py") else None
        handed = [one.split(":")[0].split("=")[0].strip() for one in given[1].split(",")] if given else []
        return all(name in placed or BUILT_IN.fullmatch(name) for name in BARE_CALL.findall(self.whole(case, cases)[1])) and all(
            name in placed or name in ("", "self", "*", "tmp_path", "monkeypatch", "capsys", "caplog", "request") for name in handed)

    def alarmed(self, case, cases):
        """Whether a Kotlin test without a check hands callbacks to the code that fail as soon as they run."""
        masked = masked_like(case.path, case.body)
        if not case.path.endswith(".kt") or re.search(r'\b(?:runCatching|catch)\b', masked):
            return False
        _, visible, shared, _ = self.about(case.path, cases)
        return any(jvm.label_of(masked, match.start()) in visible.keys() | shared for match in ALARM.finditer(masked))

    def searched(self, case, text, parts, masked=""):
        """Return the source file whose text a test looks at, or "", and whether it looks through many files."""
        if case.path.endswith(".rs"):
            return searched_in_rust(text, self.code)
        if case.path.endswith(".py") and re.search(r'\b(?:getsource|findsource)', text):
            visible, asked = self.about(case.path, [])[1], python_tests.source_asked(case.head, case.body, [part.text for part in parts])
            named = sorted(one for one in asked if one in visible or "." in one and self.subjects.module(one))
            if named:
                return named[0], MANY.search(text) is not None
        text = outline.without_comments(text) if case.path.endswith(outline.SCRIPT) else text
        source, many = reads_source(text, self.code, masked)
        if source and case.path.endswith(outline.SCRIPT) and (
                only_others(text) or only_run("\n".join((masked_like(case.path, case.body), *(part.masked for part in parts)))) or compiled(masked_like(case.path, case.body), parts)):
            return "", False
        if not case.path.endswith(JVM) or not source or many and "." not in source:
            return source, many
        from .texts import SCRIPT, looks_at_text, parameters_of
        if SCRIPT.search(source) and not looks_at_text([masked_like(case.path, case.body), *(part.masked for part in parts)], {part.names[0]: parameters_of(part.masked) for part in parts if part.names}):
            # It is run, or it is only a name. Another file may still be searched
            return reads_source(text, {name for name in self.code if not SCRIPT.search(name)}, masked)
        return source, many

    def names_source(self, text):
        """Whether a text names a source file of the project."""
        return any(SOURCE_FILE.search(said) and said.rsplit("/", 1)[-1] in self.code for match in TEXT.finditer(text) for said in match.groups() if said)

    def names_file(self, text):
        """Whether a text names a file of the repository with its folder, such as a list of names or a style sheet that goes out with the program."""
        return any(said and "/" in said and said in self.repository.tree(self.commit) and not self.config.tests_something(said) for match in TEXT.finditer(text) for said in match.groups())

    def problem(self, case, cases):
        """Return what makes a test worthless, or None."""
        text, visible, shared, chunks = self.about(case.path, cases)
        case = replace(case, head=own_head(case.path, case.head))
        head, body = masked_like(case.path, case.head), masked_like(case.path, case.body)
        if body.count("{") > body.count("}"):
            # A body is kept without the brace that ends it
            case, body = replace(case, body=case.body + "}"), body + "}"
        parts = self.used(case, cases)
        unseen = False
        if case.path.endswith(".py") and (case.asks or any(FIXTURE.search(part.masked) for part in parts)):
            lent, theirs, unseen = self.handed(case, parts)
            parts, visible = parts + lent, {**theirs, **visible}
        whole, masked = ("\n".join((one, other, *more)) for one, other, more in ((case.head, case.body, [part.text for part in parts]), (head, body, [part.masked for part in parts])))
        asked = without_unasked(parts, set(NAME.findall(body)))
        source, many = self.searched(case, "\n".join((case.head, case.body, *(part.text for part in asked))), asked)
        if source:
            # A test in TypeScript cannot run the other half in Rust, and nobody can run a file of declarations, but it can hold the names of both against each other
            both = (case.path.endswith(outline.SCRIPT) and source.endswith(NATIVE) or source.endswith(DECLARES)) and bool(set(visible) & set(NAME.findall(masked)))
            return Problem("test-reads-source", f"{case.name} searches the text of {source.rsplit('/', 1)[-1]}{' and other files' if many and '.' in source else ''}", not many and not both)
        shadow = self.shadowed(chunks, NAME.findall(body)) if case.path.endswith(".kt") else ""
        if shadow:
            return Problem("test-detached", f"{case.name} calls {shadow}() of the test file instead of the shipped function with this name")
        machines = {name for one in parts for name in one.names if MACHINE.search(one.masked)}
        vain = in_vain(case, body) or never_runs(case, body, text, masked, {name for one in chunks for name in one.names} | shared, machines)
        if vain:
            return vain if isinstance(vain, Problem) else Problem("test-empty", f"{case.name} {vain}")
        found = not unseen and self.detached(case, whole, masked, body, visible, shared, MOCK_LIBRARY.search(text) is not None)
        if found and not (found.text.endswith(NOTHING_OF_OURS) and checks_ours(self, case, cases, parts)):
            return found
        # Another test checks the project with the same helper, so this one is about a tool of the tests
        return hollow(self, case, cases) or found and replace(found, decide=False) or careless(case, body, masked, visible)

    def shadowed(self, chunks, used):
        """Return the name of an extension in the test file that takes the place of a shipped function."""
        for one in chunks:
            match = EXTENSION.search(one.masked)
            if match and match[2] in used and match[2] in one.names and match[2] not in PLAIN and not re.search(
                    rf'(?<![\w.]){match[2]}\s*\(|\bthis\s*\.\s*{match[2]}\s*\(|\bgetDeclared', one.masked[match.end():]) and self.member(match[1], match[2]):
                return match[2]
        return ""

    def prepare(self):
        """Collect which functions the code has, once for all tests."""
        if self.functions is None:
            self.functions = defaultdict(set)
            for path, line in self.repository.lines_with("fun"):
                match = PUBLIC_FUNCTION.search(line)
                if match and self.subjects.code(path):
                    self.functions[match[1]].add(path)

    def member(self, owner, name, filled=False):
        """Whether a shipped type has a function with this name that a test can call; filled asks for one with a body."""
        self.prepare()
        for path in sorted(self.functions.get(name, ())):
            text = self.repository.read(self.commit, path) or ""
            start = re.search(rf'^.*\b(?:class|object|interface)\s+{owner}\b', text, re.MULTILINE)
            # The next line without an indentation ends the type
            inside = jvm.mask(re.split(r'\n\}', text[start.start():])[0]) if start else ""
            if any(not filled or re.match(r'[^\n={]*[={]', inside[jvm.closing(inside, one.end() - 1):]) for one in re.finditer(rf'\bfun\s+{name}\s*\(', inside)):
                return True
        return False

    def lends(self, owner, masked):
        """Whether a test asks its own version of an interface for something that the interface itself fills in."""
        self.prepare()
        written = " ".join(masked[one.end():jvm.closing(masked, one.end() - 1)] for one in re.finditer(rf'\b{owner}\b[^{{}}]{{0,200}}\{{', masked))
        asked = set(re.findall(r'\.\s*(\w+)\s*\(', masked)) - set(re.findall(r'\bfun\s+(\w+)', written))
        return any(name in self.functions and self.member(owner, name, True) for name in asked)

    def detached(self, case, whole, masked, body, visible, shared, mocking):
        """Return a problem for a test that checks something else than the code of the project."""
        ours = case.path.endswith(".rs")
        if EVERYTHING in visible or (OUTSIDE_RUST if ours else OUTSIDE).search(whole) or not case.checked:
            return None
        if REAL_CODE.search(masked) or case.path.endswith(".py") and "__file__" in masked:
            return None
        plain, _, mocks = (masked, whole, set()) if not mocking else without_rust_mocks(masked, whole) if ours else without_mocks(masked, whole)
        used = set(NAME.findall(plain))
        reached = used & set(visible)
        if used & shared or READS.search(whole) and (OF_PROJECT.search(whole) or self.names_file(whole) or only_run(masked) and self.names_source(whole)) or any(self.lends(name, masked) for name in set(NAME.findall(masked)) if visible.get(name) == "interface"):
            # A helper of another test file may do anything, and resources and settings are checked where they are
            return None
        if not reached:
            asked = sorted(set(NAME.findall(masked)) & set(visible))
            if mocks and asked:
                return Problem("test-detached", f"{case.name} only asks its own mock of {', '.join(asked[:3])}")
            if case.path.endswith(JVM) and used & self.subjects.bundled(self.about(case.path, [])[0]):
                return None
            return Problem("test-detached", f"{case.name} {NOTHING_OF_OURS}" + (f", only its own stand-in for {asked[0]}" if asked else ""))
        own = {name for name in set(NAME.findall(masked)) if visible.get(name) == "interface"}
        if own and all(visible[name] for name in reached) and re.search(rf'(?::|\bimplements\b|,)\s*(?:{"|".join(sorted(own))})\b(?:<[^>]*>)?\s*(?:\{{|,|by\b)', masked) or own == reached:
            return Problem("test-detached", f"{case.name} only checks its own version of {sorted(own)[0]}")
        if mocks and all(visible[name] for name in reached) and only_mocks(mocks, case, body):
            return Problem("test-detached", f"{case.name} only asks its own mock")
        if mocks and not INJECTED.search(whole):
            verified = [set(NAME.findall(body[match.end():jvm.closing(body, match.end())])) & mocks for match in VERIFIED.finditer(body)]
            # A stub may hand it over as well
            given = masked
            for pattern in (MOCKED, MARKED_MOCK):
                given = pattern.sub(lambda match: " " * len(match[0]), given)
            for match in list(VERIFIED.finditer(given)):
                given = given[:match.start()] + " " * (jvm.closing(given, match.end()) - match.start()) + given[jvm.closing(given, match.end()):]
            if verified and len(verified) >= case.asserts and all(verified) and not set().union(*verified) & set(NAME.findall(given)):
                return Problem("test-detached", f"{case.name} asks {sorted(set().union(*verified))[0]}, which it never hands to the code")
        return None


def checks_ours(judge, case, cases, parts):
    """Whether a test asks a helper of its file to which another test there gives something from the code or the files of the project.

    A helper that only makes the input does not count: a copy of the logic behind it is still a copy."""
    asked = set(NAME.findall(masked_like(case.path, case.body)))
    helpers = [name for part in parts for name in part.names if name in asked and re.search(rf'\b(?:def|fun|func|function|fn)\s+{name}\b', part.masked)]
    visible = set(judge.about(case.path, cases)[1]) if helpers else ()
    for other in cases if helpers else ():
        if other.path != case.path or other.name == case.name:
            continue
        body = masked_like(case.path, other.body)
        given = [body[one.end():jvm.closing(body, one.end())] for name in helpers for one in re.finditer(rf'(?<![\w.]){name}\s*(?=\()', body)]
        values = {one[1]: one[2] for one in VALUE.finditer(body)}
        for text in given:
            for _ in range(3):
                text += "".join(f" {values[name]}" for name in sorted(set(NAME.findall(text)) & set(values)))
            if set(NAME.findall(text)) & visible or READS.search(text) and OF_PROJECT.search(judge.whole(other, cases)[0]):
                return True
    return False


def careless(case, body, masked, visible):
    """Return a problem that is worth a look: the test can fail, but not for every mistake that it seems to be about."""
    empty = nothing_there(case, body)
    if empty:
        return Problem("test-empty", f"{case.name} checks nothing when {empty} is empty", False)
    for match in SPY.finditer(masked):
        name = match[1] or match[2]
        made = re.match(r'[^\n]*?\b([A-Z]\w*)', masked[match.end():] if match[1] else match[0])
        if made and visible.get(made[1]) == "" and re.search(rf'\b(?:every|coEvery)\s*\{{\s*{name}\s*\.\s*\w+\s*\(|\b(?:doReturn|doAnswer|doNothing|doThrow)\s*\([^\n]*\)\s*\.\s*`?when`?\s*\(\s*{name}\s*\)', masked):
            return Problem("test-detached", f"{case.name} replaces a part of {name}, the object that it checks", False)
    return None


RUST_MOCK = re.compile(r'\blet\s+(?:mut\s+)?(\w+)\s*(?::[^=;]+)?=\s*(?:\w+\s*::\s*)*Mock\w+\s*::\s*\w+\s*\(')


def without_rust_mocks(masked, text):
    """Blank what a test asks the mocks that mockall makes for it, and return (masked, text, names of the mocks)."""
    names = set(RUST_MOCK.findall(masked))
    plain = re.sub(rf'\b(?:{"|".join(sorted(names))})\s*\.\s*\w+', lambda match: re.sub(r'[^\n]', " ", match[0]), masked) if names else masked
    return re.sub(r'\bMock[A-Z]\w*', lambda match: " " * len(match[0]), plain), text, names


def nothing_there(case, masked):
    """Return the name of a computed list when all checks of a test look at its elements, and nothing says that it has any."""
    checks = [match.start() if hasattr(match, "start") else match[0] for match in outline_checks(case, masked)]
    if case.path.endswith(".py"):
        lists = asked_of_all(case)
    elif not checks or len(checks) < case.asserts:
        return ""
    else:
        lists = [about_all(masked, offset) for offset in checks]
    if not lists or not all(lists) or len(set(lists)) > 1:
        return ""
    name = lists[0]
    said = re.search(ASSIGNED.format(name=re.escape(name)), masked, re.MULTILINE)
    if not said or not re.search(r'\w\s*[({]', said[1]) or re.match(r'\s*(?:listOf|setOf|arrayOf|mapOf|sequenceOf|List\s*\(|\[|\()', said[1]) and not re.search(r'\bfilter|\bif\b|\bfor\b', said[1]):
        return ""
    return "" if re.search(rf'\b{name}\s*\.\s*(?:size|count|length|len|isNotEmpty|isEmpty|is_empty|first|last|single)\b|\blen\s*\(\s*{name}|\b{name}\s*\[', masked) else name


def asked_of_all(case):
    """Return the names of the lists of which a Python test asks something for every element, when it asks nothing else."""
    try:
        tree = ast.parse(textwrap.dedent(case.body))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            asked = node.test.operand if isinstance(node.test, ast.UnaryOp) else node.test
            wanted = "any" if asked is not node.test else "all"
            if not (isinstance(asked, ast.Call) and python_tests.name_of(asked.func) == wanted and asked.args and isinstance(asked.args[0], (ast.GeneratorExp, ast.ListComp))):
                return []
            found.append(next((part.id for part in ast.walk(asked.args[0].generators[0].iter) if isinstance(part, ast.Name)), None))
    return found if len(found) >= case.asserts else []


def about_all(masked, offset):
    """Return the name of the list that a check goes through, in a loop around it or by asking for all of its elements."""
    match = re.compile(r'\w+\s*[({]\s*(\w+)\s*\.\s*(?:all|none|allMatch|noneMatch|every|allSatisfy)\s*[({]').match(masked, offset)
    if match:
        return match[1]
    loop = None
    for match in re.finditer(r'\bfor\s*\(\s*(?:const\s+|let\s+|va[lr]\s+|\w+\s+)?\(?[\w, ]+\)?(?:\s(?:in|of)\s+|\s*:\s*)(\w+)\s*\)\s*\{|\b(\w+)\s*\.\s*forEach\w*\s*[({]|\bfor\s+\w+\s+in\s+(\w+)\s*\{', masked[:offset]):
        if jvm.closing(masked, match.end() - 1) > offset:
            loop = next(filter(None, match.groups()))
    return loop


def only_mocks(mocks, case, masked):
    """Whether every check of a test looks at what a mock answered."""
    def from_mock(expression, depth=0):
        first = NAME.search(expression)
        if not first:
            return False
        if first[0] in mocks:
            return True
        said = re.search(ASSIGNED.format(name=re.escape(first[0])), masked, re.MULTILINE) if depth < 3 else None
        return bool(said) and from_mock(said[1], depth + 1)

    asked = [arguments(masked, case.body, match.end() - 1)[0] for match in CHECKED.finditer(masked)]
    return bool(asked) and len(asked) >= case.asserts and all(any(from_mock(one) for one, _ in values) for values in asked)


def compared(case, masked):
    """Return [(offset, name of the check, [(masked, text)] of the values that it compares)] for the checks that are written in a test."""
    body, found = case.body, []
    if case.path.endswith(".rs"):
        return rust_compared(body, masked)
    if outline.suffix(case.path) == ".go":
        for match in re.finditer(r'\bif\s++(?:[^;{}\n]*;\s*+)?([^;{}\n]*?[^;{}\s])\s*!=\s*+([^;{}\n]*?[^;{}\s])\s*\{', masked):
            found.append((match.start(), "if", [(match[one], body[match.start(one):match.end(one)]) for one in (1, 2)]))
    for match in CHECKED.finditer(masked):
        values, end = arguments(masked, body, match.end() - 1)
        name, matcher = match["name"], MATCHER.match(masked, end)
        if name in ("Equal", "True", "False"):
            values = values[1:]
        if matcher:
            other = arguments(masked, body, matcher.end())[0][:1]
            values = values[:1] + (other or [("true",) * 2 if re.search(r'True|Truthy', matcher[0]) else ("false",) * 2])
        elif re.fullmatch(r'(?:XCTA|a)ssert(?:True|False)?|True|False|#?expect', name):
            # The message may stand on either side, also as the name of a text
            values = [one for one in values if not one[0].strip().startswith(('"', "'"))]
            values = values[1:2] if len(values) == 2 and NAME.fullmatch(values[0][0].strip()) and re.search(r'[.(=<>!]', values[1][0]) and name != "#expect" else values[:1]
            pair = re.fullmatch(r'\s*+(.*?\S)\s*(?<![<>=!])(?:===?|\bis\b)(?!=)\s*+(\S(?:.*\S)?)\s*', values[0][0], re.DOTALL) if values else None
            if pair and not re.search(r'&&|\|\|', values[0][0]):
                values = [(pair[one], values[0][1][pair.start(one):pair.end(one)]) for one in (1, 2)]
            elif values and CONSTANT.fullmatch(values[0][0]):
                values = [*values, ("true",) * 2]
        elif not EQUALS.match(name):
            values = []
        else:
            unquoted = [one for one in values if not one[0].strip().startswith(('"', "'"))]
            if len(values) > 2 and len(unquoted) > 2 and not re.fullmatch(r'\s*(?:\w+\s*[:=]\s*)?[\d.]+(?:e-?\d+)?[fFdD]?\s*', values[2][0]):
                # Nobody can tell the message from the values
                values = []
            elif len(values) > 2 and values[0] not in unquoted:
                # A message and two values, unless the third one is the message
                values = values[1:3] if len(unquoted) >= 2 or values[2] in unquoted and values[1] not in unquoted else values[:2]
            values = values[:2]
        found.append((match.start(), name, values))
    return found


def rust_compared(body, masked):
    """Do the same for the macros of Rust; any other check has no values that somebody could compare."""
    found = []
    for match in RUST_CHECK.finditer(masked):
        name, values = match["macro"], []
        if name:
            values = arguments(masked, body, match.end())[0]
            if name.endswith("_eq"):
                values = values[:2]
            else:
                values = values[:1] if name == "assert" else []
                pair = re.fullmatch(r'\s*+([^&|]*?[^&|\s])\s*==\s*+([^&|]*?[^&|\s])\s*', values[0][0]) if values else None
                values = [(pair[one], values[0][1][pair.start(one):pair.end(one)]) for one in (1, 2)] if pair else values
        if not match["weak"] and not match["question"] and not match["maybe"]:
            found.append((match.start(), name or "", values))
    return found


def python_compared(case):
    """Do the same for Python, from its syntax tree: [(offset, name, values)] with the text of each value, and the source of local values."""
    try:
        tree = ast.parse(textwrap.dedent(case.body))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    found = []
    for node in ast.walk(tree):
        values, name = [], ""
        if isinstance(node, ast.Assert):
            name, asked = "assert", node.test
        elif isinstance(node, ast.Call) and python_tests.name_of(node.func) in ("assertTrue", "assertFalse") and node.args:
            name, asked = python_tests.name_of(node.func), node.args[0]
        elif isinstance(node, ast.Call) and EQUALS.match(python_tests.name_of(node.func)) and len(node.args) > 1:
            name, asked, values = python_tests.name_of(node.func), None, [ast.unparse(one) for one in node.args[:2]]
        else:
            continue
        if isinstance(asked, ast.Compare) and len(asked.ops) == 1 and isinstance(asked.ops[0], (ast.Eq, ast.Is)):
            name = "assertIs" if isinstance(asked.ops[0], ast.Is) else name
            values = [ast.unparse(asked.left), ast.unparse(asked.comparators[0])]
        elif asked is not None:
            values = [ast.unparse(asked)]
        found.append((node.lineno, name, [(python_tests.mask_python(one), one) for one in values]))
    return found


def in_vain(case, masked):
    """Return why every check of a test holds whatever the code does, or ""."""
    if NEVER_CALLED.search(masked) and case.asserts <= 1:
        return "forgets the calls of its mock right before it says that there were none"
    checks = python_compared(case) if case.path.endswith(".py") else compared(case, masked)
    written = len(outline_checks(case, masked))
    if not checks or len(checks) < max(written, case.asserts):
        return ""
    reasons = [void(values, masked, case, re.search(r'Same|Identical|toBe$|Is$', name) is not None) for _, name, values in checks]
    return reasons[0] if all(reasons) else ""


def checks_something(path, masked):
    ending = outline.suffix(path)
    if ending in JVM:
        return any(not match[0].startswith(("require", "check")) for match in jvm.CHECK.finditer(masked))
    return ending != ".py" and any(kind != "weak" for _, kind in outline.LANGUAGES[ending].checks(masked, 0, len(masked)))


def outline_checks(case, masked):
    ending = outline.suffix(case.path)
    if ending in JVM:
        return [match for match in jvm.CHECK.finditer(masked) if not match[0].startswith(("require", "check"))]
    found = [] if ending == ".py" else outline.LANGUAGES[ending].checks(masked, 0, len(masked))
    return [check for check in found if check[1] != "weak"] or found


def void(values, masked, case, same_object):
    """Return why a check of these values cannot fail, or ""."""
    body = case.body
    if len(values) == 1:
        shown, said = values[0]
        match = WHOLE_RANGE.search(shown)
        if match and float(match["low"] or match["bottom"]) <= float(match["high"] or match["top"]) and "&&" not in shown and " and " not in shown:
            return "asks for a range that holds every number"
        if EITHER.fullmatch(shown):
            return "is content with every result"
        return "checks a constant" if CONSTANT.fullmatch(shown) and case.path.endswith(".py") else ""
    if len(values) != 2:
        return ""
    plain = [" ".join(said.split()) for _, said in values]
    if plain[0] == plain[1] and not CONSTANT.fullmatch(values[0][0]):
        if "(" not in values[0][0]:
            return "compares a value with itself"
        # Two new objects are only equal when their class says so
        return "" if REPEATED.search(case.name) or same_object or NEW_OBJECT.fullmatch(values[0][0]) else "compares the result of a call with the same call"
    resolved = []
    for shown, said in values:
        name = shown.strip()
        # A local value that is written once stands for what was written
        spots = list(re.finditer(ASSIGNED.format(name=re.escape(name)), masked, re.MULTILINE)) if NAME.fullmatch(name) else []
        said = " ".join(said.split())
        written = len(re.findall(rf'(?:\+\+|--)\s*{re.escape(name)}\b|\b{re.escape(name)}\s*(?:\+\+|--|[-+*/%|&^:]?=(?!=))', masked)) if spots else 0
        resolved.append((name, said, None) if len(spots) != 1 or written > 1 else (spots[0][1].strip(), " ".join(body[spots[0].start(1):spots[0].end(1)].split()), spots[0]))
    if all(CONSTANT.fullmatch(shown) for shown, _, _ in resolved) and not (plain[0] == "true" or plain[1] == "true") or all(CONSTANT.fullmatch(shown) for shown, _ in values):
        return "compares constants that it wrote itself"
    for (_, said, _), other in ((resolved[0], 1), (resolved[1], 0)):
        for value in {plain[other], resolved[other][1]}:
            if re.search(FALLBACK.format(value=re.escape(value)), said):
                return "falls back to the value that it expects"
    if resolved[0][1] == resolved[1][1] and "(" in resolved[0][0] and not REPEATED.search(case.name) and not same_object:
        # What happens between the two calls may be the point
        spots = [spot for *_, spot in resolved if spot]
        between = masked[max(spot.end() for spot in spots):] if spots else ""
        between = between[:CHECKED.search(between).start()] if CHECKED.search(between) else between.split("assert ")[0]
        if all(not line.strip() or re.match(r'\s*(?:va[lr]|const|let|final|var|\w+\s*=(?!=)|#|//)', line) for line in between.splitlines()):
            return "compares the result of a call with the same call"
    wrote = re.search(r'\b(\w+)\s*\.\s*(?:writeText|write_text)\s*\(\s*(\w+)\s*\)', masked)
    if wrote and any(re.match(rf'{wrote[1]}\s*\.\s*(?:readText|read_text)\b', one) for one in (resolved[0][0], resolved[1][0], *plain)) and wrote[2] in (*plain, resolved[0][1], resolved[1][1]):
        return "writes the file that it compares with"
    return ""


def never_runs(case, masked, text, whole, helpers, machines=frozenset()):
    """Return why the checks of a test may never run without anybody noticing, or ""."""
    checks = [match.start() if hasattr(match, "start") else match[0] for match in outline_checks(case, masked)]
    if case.asserts and not case.sure and not case.throws and not (case.path.endswith(".go")):
        # Whoever starts the test may choose the part that runs, and in a loop the condition may hold for some of the values
        return Problem("test-empty", f"{case.name} checks something only when a condition holds", not MACHINE.search(whole) and not LOOP.search(whole), True)
    if not checks:
        return ""
    assumed = [value for match in jvm.ASSUME.finditer(masked) for value, _ in arguments(masked, case.body, match.end() - 1)[0]]
    asked = [" ".join(shown.split()) for _, _, values in compared(case, masked) for shown, _ in values]
    assumed = [(re.fullmatch(r'(\w+)\s*(?:==|>|<|>=|<=)\s*[\w.]+', value.strip()) or [None, value.strip()])[1] for value in assumed]
    if case.path.endswith(JVM) and any(NAME.fullmatch(value) and value in asked and not CONSTANT.fullmatch(value) for value in assumed):
        return "skips itself when the result that it checks is wrong"
    left = first_leaving(masked, machines) if not case.path.endswith(".rs") else next(((match.start(), asks_machine(masked, match.start(), machines) or RIGHTS.search(masked, 0, match.start()) is not None) for match in LEAVE.finditer(masked)), (-1, False))
    if case.signs.get("leaves") and all(offset > left[0] >= 0 for offset in checks):
        return Problem("test-empty", f"{case.name} {'does nothing on some machines and passes there' + '; an assumption would show that it was skipped' * (not case.path.endswith('.rs')) if left[1] else 'may end before it checks anything'}", not left[1], True)
    held = [holding(masked, offset, helpers) for offset in checks]
    if all(held) and not NOTICED.search(masked) and case.asserts <= len(checks):
        name = held[0]
        return Problem("test-empty", f"{case.name} only checks something in {name}, and nothing fails when that never runs", sometimes=True)
    lazy = lazy_steps(masked, text)
    if lazy and all(any(first < offset < last for first, last in lazy) for offset in checks):
        return "only checks something in a chain that nobody runs"
    return ""


def first_leaving(masked, machines=frozenset()):
    """Return (where a test first leaves without a word, whether it asks the machine before that)."""
    for match in re.finditer(r'\breturn(?:@(\w+)|(?![\w@]))(?![ \t]*[\w("\[])', masked):
        # return@forEach goes on with the next one
        if not match[1] or re.match(rf'\s*=\s*(?:\w+\s*\.\s*)*{match[1]}\b', masked):
            return match.start(), asks_machine(masked, match.start(), machines)
    return -1, False


def asks_machine(masked, offset, machines):
    """Whether the lines right in front of an offset depend on the machine or on how the tests were started, also through helpers that ask it."""
    known = set(machines)
    for _ in range(3):
        known |= {match[1] for match in re.finditer(r'\b(\w+)\s*(?::[^=\n]{1,300}+)?=(?!=)([^\n]*)', masked[:offset]) if MACHINE.search(match[2]) or known & set(NAME.findall(match[2]))}
    lines = masked[:offset].rsplit("\n", 3)[-3:]
    return MACHINE.search("\n".join(lines[-2:])) is not None or bool(known & set(NAME.findall("\n".join(lines))))


def holding(masked, offset, helpers):
    """Return the callback around an offset whose code runs later or on another thread, or ""."""
    for match in ANOTHER_THREAD.finditer(masked):
        if match.end() < offset < jvm.closing(masked, match.end()):
            return "code that runs on its own"
    depth, at = 0, offset
    while at > 0:
        at -= 1
        character = masked[at]
        if character in ")}]":
            depth += 1
        elif character in "({[":
            if depth:
                depth -= 1
                continue
            before = masked[:at].rstrip()
            if character == "{":
                name = jvm.label_of(masked, at) if not re.search(r'(?:=>|\)|\belse|\btry|\bfinally|\bdo)$', before) or re.search(r'\w\s*\([^(){}]*\)$', before) and "=>" not in before[-3:] else ""
            else:
                name = (re.search(r'(?<![\w$])([\w$]++)\s*+(?:<[^<>()]*+>)?$', before) or [None, ""])[1]
            # Around the whole test stands whatever runs it, and a helper of the tests runs what it is given
            if re.match(r'\s*=\s*[\w.]+\s*(?:\([^()]*\))?\s*$', masked[:at]) or name in helpers:
                continue
            if name and LISTENS.match(name) and not RUNS_NOW.match(name):
                return f"a callback of {name}"
    return ""


def lazy_steps(masked, text):
    """Return the spans of code in a stream or flow that no call at its end makes run."""
    found = []
    for match in LAZY_STEP.finditer(masked):
        if match[1] != "peek" and not FLOW.search(text) or match[1] in ("map", "filter") and "asSequence" in text and not re.search(r'coroutines\.flow', text):
            continue
        end = jvm.closing(masked, match.end())
        rest = re.match(r'(?:\s*\.\s*\w+\s*(?:<[^>()]*>)?\s*(?:\([^()]*(?:\([^()]*\)[^()]*)*\))?\s*(?:\{[^{}]*\})?)*', masked[end:])[0]
        start = masked.rfind("\n", 0, match.start())
        while start > 0 and re.match(r'\s*\.', masked[start:match.start()]):
            start = masked.rfind("\n", 0, start)
        # A chain that somebody keeps may run later
        if not ENDS_CHAIN.search(rest) and not re.search(r'=|\breturn\b|\w\s*\(\s*$', masked[max(0, start):match.start()].split(".")[0]):
            found.append((match.end(), end))
    return found
