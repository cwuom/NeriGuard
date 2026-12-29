"""Find shipped code that only works with what the tests bring along: their files, their settings, their doubles, their clock or the size of their lists."""

from collections import Counter
import re

from . import jvm
from .edits import CONSTANT, branch
from .filters import RUNS_TESTS
from .findings import Finding
from .gradle_tasks import BUILD_SCRIPT, SCRIPT, script_of
from .steps import parts_of


# Whoever asks this way gets a file that has to come with the program
ASKS_FOR_FILE = re.compile(r'\bgetResource(?:AsStream|s)?\s*\(|\bClassPathResource\s*\(|\bassets\b[!?\s]*\.\s*open\w*\s*\(|\bforResource\s*:|\bget_data\s*\(|\bresources\s*\.\s*(?:files|open_text|open_binary|read_text|read_binary)\s*\(|__file__|'
                           r'\b__dirname\b|\bimport\.meta\.(?:url|dirname)\b')
FILE_NAME = re.compile(r'(?:classpath:)?/?((?:[\w.@+-]++/)*+[\w@+-][\w.@+-]*\.[A-Za-z]\w{0,9})')
IN_BUNDLE = re.compile(r'\bforResource\s*:\s*"([^"\n]+)"\s*,\s*(?:withExtension|ofType)\s*:\s*"(\w+)"')
WRITES = re.compile(r'\b\w*(?:[wW]rite|[sS]ave|[eE]xport|[cC]reate|[oO]utput|[rR]ename|[dD]elete)\w*\s*\(')
READS = re.compile(r'\b(?:open|fopen|[rR]ead\w*|[lL]oad\w*|File|Files|Path|Paths|FileInputStream|FileReader|contentsOf\w*|ifstream)\b')
COMPILED_IN = re.compile(r'\binclude(?:_str|_bytes)?\s*!|\bimport\b|\brequire\s*\(|\bfrom\b')
OF_TESTS = re.compile(r'(?:^|/)(?:testdata|test-data|fixtures|__mocks__|__fixtures__)/|(?:^|/)src/(?:debug|\w+Debug)/')

KEY = r'(?:"([^"\n]+)"|\'([^\'\n]+)\'|([A-Za-z_]\w*))'
ASKS_FOR_SETTING = re.compile(rf'\b(?:System\s*\.\s*(?:getProperty|getenv)|Boolean\s*\.\s*getBoolean|Integer\s*\.\s*getInteger|Long\s*\.\s*getLong|os\s*\.\s*(?:getenv|environ\s*\.\s*get|Getenv|LookupEnv)|env\s*::\s*var(?:_os)?)\s*\(\s*{KEY}\s*'
                              rf'|(?:\bos\s*\.\s*environ|\bprocess\s*\.\s*env|\.\s*environment|\bgetenv\s*\(\s*\))\s*\[\s*{KEY}\s*\]|\bprocess\s*\.\s*env\s*\.\s*([A-Za-z_]\w*)')
# Everybody knows these, so nobody has to say where they are set
WELL_KNOWN = re.compile(r'(?:java|os|user|file|line|path|http|https|sun|jdk|kotlinx?|javax|android|awt|swing|skiko|compose|jna|org)\.[\w.]+|(?:PATH|HOME|USER|SHELL|LANG|LC_\w+|TZ|TERM|CI|TMPDIR|TEMP|TMP|PWD|EDITOR|DISPLAY|WAYLAND_DISPLAY|APPDATA|LOCALAPPDATA|USERPROFILE|PROGRAMFILES|JAVA_HOME|ANDROID_\w+|XDG_\w+|'
                        r'NO_COLOR|NODE_ENV|DEBUG|\w*_PROXY|\w*_proxy|GITHUB_\w+|PYTHON\w+|GO\w+|CARGO_\w+|RUST_\w+)')
FAILS_WITHOUT = re.compile(r'!!|\b(?:error|fail|panic|fatalError|exit|require\w*|checkNotNull|expect|unwrap|raise|throw|Fatal\w*|assert\w*)\b|\)\s*\?')
NOTHING = re.compile(r'(?:""|\'\'|null|None|nil|undefined|false|False|0|"false"|\'false\'|"0"|\'0\'|String\(\)|empty\w*\(\)|return\b.*|continue\b.*)[)\s;,]*')
SETS_FOR_TESTS = re.compile(r'[tT]est')
TEST_SETTINGS = re.compile(r'(?:^|/)(?:pytest\.ini|tox\.ini|conftest\.py|\.env\.test\w*|(?:jest|vitest|playwright|karma|cypress)[\w.-]*\.\w+|junit-platform\.properties)$')
ANDROID = re.compile(r'\bcom\.android\.(?:application|library)\b|\bplugins\.android\b|^[ \t]*+android\s*\{', re.MULTILINE)

ASKS_FOR_TYPE = re.compile(r'\b(?:simpleName|qualifiedName|canonicalName|typeName|getSimpleName|getCanonicalName|getTypeName|javaClass|getClass|objectName|__name__|__qualname__|__class__|type_name(?:_of_val)?|TypeOf|NSStringFromClass)\b|::class\b|\bconstructor\s*\.\s*name\b|\btype\s*\(\s*of\s*:|\bruntimeType\b')
PART_OF_TEXT = re.compile(r'\b(?:startsWith|endsWith|contains|startswith|endswith|includes|hasPrefix|hasSuffix|HasPrefix|HasSuffix|Contains|starts_with|ends_with|matches|indexOf|test|search|in)\b')
DOUBLE = re.compile(r'(?i:mock|stub|dummy)|[fF]ake(?![a-z])|\bSpy|Spy\b')
DECLARES = r'\b(?:class|object|interface|struct|enum|actor|record|protocol|type|const|val|var|let)\s+{}\b'
# Tests hand these in where the program has a file, a socket or a clock that runs
IN_MEMORY = r'(?:bytes\.Buffer|strings\.Builder|httptest\.\w+|ByteArrayOutputStream|ByteArrayInputStream|StringWriter|StringReader|CharArrayWriter|(?:io\.)?(?:StringIO|BytesIO)|PassThrough|\w*Test(?:Dispatcher|Scope|Clock|Scheduler))'
IS_IN_MEMORY = re.compile(rf'\.\(\s*\*?({IN_MEMORY})\s*\)|\b(?:is|instanceof|as\?|case)\s+\*?({IN_MEMORY})\b|\bisinstance\s*\([^()\n]*?\b({IN_MEMORY})\b')
ROOM = re.compile(r'\bGrow\b|\bensureCapacity\b|\breserve\w*\b|\btoByteArray\b|\bLen\b')
STANDS_STILL = re.compile(r'\bClock\s*\.\s*fixed\s*\(')
COMPARES = re.compile(r'\bequals\b|[=!]=|\binstanceof\b')
TEMPORARY = re.compile(r'\bgettempdir\s*\(|\bos\s*\.\s*(?:TempDir|tmpdir)\s*\(|\btemp_dir\s*\(|\bNSTemporaryDirectory\b|\.temporaryDirectory\b|["\'](?:java\.io\.tmpdir|/tmp/?|/var/folders/?)["\']')
IN_TEMPORARY = ("tmp_path", "tmpdir", "TemporaryDirectory", "TemporaryFolder", "mkdtemp", "mkdtempSync", "TempDir", "createTempDir", "createTempFile", "createTempDirectory", "temporaryDirectory", "NSTemporaryDirectory", "tempdir")
ASKS = re.compile(r'\b(?:if|elif|when|guard|unless)\b|&&|\|\||\?')
LIES_IN = re.compile(r'\bin\b|\b(?:startsWith|startswith|HasPrefix|hasPrefix|contains|starts_with|relative_to|is_relative_to|parents?)\b|==')
CLEANS_UP = re.compile(r'delete|unlink|remove|clean|rmtree|raise|throw|warn|error|\blog|refuse|reject', re.IGNORECASE)
SAYS_WHY = re.compile(r'\.\s*(?:message|localizedMessage|localizedDescription)\b|\bgetMessage\s*\(\s*\)|\bstr\s*\(\s*\w+\s*\)|\.\s*Error\s*\(\s*\)|\.\s*to_string\s*\(\s*\)|\.\s*args\b|\bwhat\s*\(\s*\)')
FAILS = re.compile(r'\b(?:throws?|raise[sd]?|thenThrow|doThrow|throwError|side_effect|reject\w*|mockReject\w*|panic)\b|\b\w*(?:Exception|Error|Failure)\b|\berrors\s*\.\s*New\b|\bErrorf\b|\bErr\b')
# What systems, libraries and servers really say: often there is nothing but the text to tell these apart
REAL_FAILURE = re.compile(r'cancel|time[d ]*-?out|clos|reset|refus|resolv|broken|pipe|space|lock|busy|stream|\beof\b|end of|reach|denied|permission|not found|no such|exist|certific|handshake|ssl|tls|abort|connect|network|socket|fetch|too many|quota|rate|limit|'
                          r'unauthor|forbidden|expired|invalid|unexpected|interrupt|\d{3}|(?-i:^E[A-Z]{3,}|^[A-Z_]{6,}$)|corrupt|parse|syntax|memory|null|undefined|unsupported|failed to|could not|cannot|can\'t|unable', re.IGNORECASE)

NOW = re.compile(r'\bSystem\s*(?:\.|::)\s*(?:currentTimeMillis|nanoTime)\b|\b(?:Clock\s*\.\s*System|Instant|LocalDate|LocalDateTime|LocalTime|ZonedDateTime|OffsetDateTime|SystemTime|Utc|Date|DateTime|datetime|date|time)\s*(?:\.|::)\s*(?:now|Now|time|utcnow|today)\b\s*\(|\bDate\s*\(\s*\)|\bDate\s*\.\s*now\b')
FIXED_TIME = re.compile(r'(?<![\w.])1_?\d(?:_?\d){8}(?:(?:_?\d){3})?[lL]?(?![\w.])|["\'](?:19|20)\d\d-\d\d-\d\d|(?:\bof|\bdatetime|\bdate|\bDate|\bDate\.UTC|\bLocalDate|\bLocalDateTime|\btime\.Date)\s*\(\s*(?:19|20)\d\d\s*,')

SIZE = re.compile(r'(?<![\w.])([\w.]++)(?<=\.size|ength|count|Count)\s*(?:\(\s*\)\s*)?([!=]==?|[<>]=?)\s*(\d{1,2})(?![\w.])|\blen\s*\(\s*([\w.]+)\s*\)\s*([!=]=|[<>]=?)\s*(\d{1,2})(?![\w.])')
SORTS = re.compile(r'\b(?:to)?[sS]ort\w*|\bdistinct\w*|\bdedup\w*|\b[uU]niq\w*')
CHOOSES = r'\b{}\s*\??\.\s*(filter\w*|partition|sum\w*|sort\w*|max\w*|min\w*|average|reduce|removeAll|removeIf|retainAll)\b'
FEW = 10


def staged(repository, config, changed, tested):
    """Return the findings; changed holds what a change does to each shipped file, tested the text of the changed tests."""
    found = []
    for edit in changed:
        found += [*borrowed_files(repository, config, edit), *borrowed_settings(repository, config, edit, tested), *doubles(repository, config, edit, tested), *stand_ins(repository, config, edit),
                  *stubbed_failures(repository, config, edit), *stopped_clock(edit, changed), *only_so_many(edit)]
    return [Finding("fitted-code", path, place + 1, text, decide) for path, place, text, decide in dict.fromkeys(found)]


def borrowed_files(repository, config, edit):
    """The program asks for a file that only the tests have."""
    asks = ASKS_FOR_FILE.search(edit.masked) is not None
    for place in sorted(edit.added):
        line = edit.lines[place]
        names = [(f"{match[1]}.{match[2]}", True) for match in IN_BUNDLE.finditer(line)] if edit.new.endswith(".swift") else []
        for text, start, _ in edit.texts(place):
            match = FILE_NAME.fullmatch(text)
            if match and not WRITES.search(edit.shown[place]):
                names.append((match[1], asks or text.startswith("classpath:")))
        for name, comes_along in names:
            there = [path for path in repository.tree(repository.head) if path.endswith(name) and f"/{path}".endswith(f"/{name.removeprefix('./').removeprefix('../')}")]
            named = OF_TESTS.search(name) or config.is_test(name)
            if not there or not all(config.is_test(path) or OF_TESTS.search(path) for path in there) or not (comes_along or named and READS.search(edit.shown[place])) or COMPILED_IN.search(edit.shown[place]):
                continue
            last = name.rsplit("/", 1)[-1]
            if any(path.rsplit("/", 1)[-1] == last and path not in there and not config.is_test(path) for path in repository.tree(repository.head)):
                continue
            # A build script that names the file or its folder may still bring it along
            folder = re.search(r'(?:^|/)(src/\w+/\w+)/', there[0])
            if not any(not config.is_test(path) and path != edit.new for path, _ in repository.lines_with(last, *([folder[1]] if folder else []))):
                yield edit.new, place, f"it needs {last}, which only the tests have: {there[0]}", True


def set_where(repository, config, name, path, lines):
    """Say who sets a setting in a file: "tests" (a test does), "run" (whatever starts the tests) or "" (anybody else); with the values that it gets."""
    text = repository.after(path) or ""
    values = {value.strip("\"'") for line in lines for value in re.findall(rf'{re.escape(name)}["\']?\s*[,=:]\s*("[^"\n]*"|\'[^\'\n]*\'|[\w.-]+)', line)}
    if config.is_test(path):
        return "tests", values
    if TEST_SETTINGS.search(path):
        return "run", values
    if SCRIPT.search(path):
        script = script_of(text)
        spots = [match.start() for match in re.finditer(rf'(?<![\w.]){re.escape(name)}(?![\w.])', script.code)]
        around = [" ".join([script.code[script.code.rfind("\n", 0, spot) + 1:spot], *(header for header, _ in script.headers(spot))]) for spot in spots]
        return ("run" if around and all(SETS_FOR_TESTS.search(one) for one in around) else ""), values
    if path.endswith((".yml", ".yaml")):
        steps = [part for part in parts_of(text, ()) if any(name in line for line in part.lines.values())]
        return ("run" if steps and all(part.step and RUNS_TESTS.search(part.raw) for part in steps) else ""), values
    return ("run" if all(RUNS_TESTS.search(line) or re.match(r'\s*"test[\w:-]*"\s*:', line) for line in lines) else ""), values


def without(line, end):
    """Say what the program gets when nobody set a setting: "nothing", "something" else, or "" when it stops there."""
    rest = line[end:]
    second = re.match(r',\s*([^)]*)\)', rest)
    other = re.search(r'(?:\?:|\?\?|\|\|)\s*(.+)|\bor\s+(.+)', rest)
    given = second[1] if second else (other[1] or other[2]) if other else "null"
    if FAILS_WITHOUT.search(line[:end].split("=")[-1]) or FAILS_WITHOUT.search(rest) or not second and not other and re.search(r'\bos\s*\.\s*environ\s*\[', line[:end]):
        return ""
    return "nothing" if NOTHING.fullmatch(given.strip()) else "something"


def on_android(repository, path):
    """Whether a file belongs to an Android module, where nobody can set a property or a variable from outside."""
    folder = path
    while folder and not re.search(r'/src/(?:jvm|desktop)\w*/', path):
        folder = folder.rpartition("/")[0]
        script = next((name for name in repository.names(repository.head) if BUILD_SCRIPT.search(name) and name.rpartition("/")[0] == folder), None)
        if script:
            return ANDROID.search(repository.after(script) or "") is not None
    return False


def borrowed_settings(repository, config, edit, tested):
    """The program asks for a setting that only the tests get."""
    for place in sorted(edit.added):
        for match in ASKS_FOR_SETTING.finditer(edit.lines[place]):
            if not edit.shown[place][match.start()].strip("_ "):
                continue
            literal = match[1] or match[2] or match[4] or match[5] or match[7]
            name = literal or edit.value_of(match[3] or match[6] or "").strip("\"'")
            if not re.fullmatch(r'[\w.-]{4,}', name) or WELL_KNOWN.fullmatch(name):
                continue
            where, missing = {}, without(edit.lines[place] + (edit.lines[place + 1] if edit.lines[place + 1:] and re.match(r'\s*(?:\?:|\?\?|\|\|)', edit.lines[place + 1]) else ""), match.end())
            for path, line in repository.lines_with(name):
                if not (config.is_product(path) and (ASKS_FOR_SETTING.search(line) or re.search(CONSTANT.format(r'\w+') + rf'["\']{re.escape(name)}["\']', line))):
                    where.setdefault(path, []).append(line)
            setters = [set_where(repository, config, name, path, lines) for path, lines in where.items()]
            if not setters or not missing or any(not who for who, _ in setters):
                continue
            whole = any(who == "run" for who, _ in setters)
            asked = any(re.search(rf'(["\']){re.escape(value)}\1', tested) for _, values in setters for value in values if len(value) > 1 and value.lower() not in ("true", "false", "yes", "on"))
            decide = missing == "nothing" and (on_android(repository, edit.new) or whole and asked)
            if whole or decide:
                yield edit.new, place, f"only {'the run of the tests' if whole else 'the tests'} set{'s' * whole} {name}" + (", so the program never gets it" if missing == "nothing" else ", so the program works with another value"), decide


def doubles(repository, config, edit, tested):
    """The program recognizes the stand-in that a test brings along."""
    asking = [place for place in edit.added if ASKS_FOR_TYPE.search(edit.shown[place])]
    for place in sorted(edit.added) if asking else ():
        here = place in asking
        for text, _, _ in edit.texts(place):
            name = re.split(r'[.$]', text)[-1]
            if here and DOUBLE.search(text):
                yield edit.new, place, f"it asks whether something is a stand-in of the tests: {text[:60]}", True
            elif re.fullmatch(r'[A-Z]\w{3,}', name):
                mentions = repository.lines_with(name)
                if any(config.is_test(path) and re.search(DECLARES.format(name), line) for path, line in mentions) and not any(config.is_product(path) and re.search(DECLARES.format(name), line) for path, line in mentions):
                    yield edit.new, place, f"it asks for {name}, a class that only the tests have", True
                elif here and PART_OF_TEXT.search(edit.shown[place]):
                    whole = next((one for one in re.findall(r'\b(?:class|object|struct)\s+(\w+)', tested) if name in one), None)
                    if whole and not any(config.is_product(path) for path, _ in repository.lines_with(whole)):
                        yield edit.new, place, f"it asks for {name}, as in {whole}, a class that only the tests have", True


def tests_with(repository, config, edit, words):
    """Whether a test that knows this file has one of these words."""
    names = re.findall(r'\b(?:class|object|struct|interface|fun|func|fn|def|function)\s+(?:\([^()\n]*\)\s*)?(\w{4,})', edit.masked)
    known = re.compile(rf'\b(?:{"|".join(map(re.escape, names))})\b') if names else None
    return known is not None and any(known.search(repository.after(path) or "") for path in {path for path, _ in repository.lines_with(*words) if config.is_test(path)})


def stand_ins(repository, config, edit):
    """The program treats what a test hands in for a file, a folder or a clock in its own way."""
    kept = {match[1] for place in edit.added if TEMPORARY.search(edit.lines[place]) for match in [re.search(r'\b(\w+)\s*(?::[^=\n]{1,60}+)?:?=(?!=)', edit.shown[place])] if match}
    for place in sorted(edit.added):
        shown, line, ahead = edit.shown[place], edit.lines[place], "\n".join(edit.shown[place:place + 4])
        for match in IS_IN_MEMORY.finditer(shown):
            name = match[1] or match[2] or match[3]
            if not ROOM.search(ahead) and tests_with(repository, config, edit, [name]):
                yield edit.new, place, f"it treats {name} in its own way, which the tests hand in for a real one", True
        if STANDS_STILL.search(shown) and COMPARES.search(shown):
            yield edit.new, place, "it asks whether the clock stands still, as in a test", True
        if ASKS.search(shown) and LIES_IN.search(shown) and (TEMPORARY.search(line) and shown.strip() or kept & set(re.findall(r'\w+', shown))) and not CLEANS_UP.search(ahead) and tests_with(repository, config, edit, IN_TEMPORARY):
            yield edit.new, place, f"it does something else in a temporary folder, where the tests work: {line.strip()[:120]}", True


def stubbed_failures(repository, config, edit):
    """The program tells an error by the text that a stub of the tests puts into it."""
    if not any(SAYS_WHY.search(edit.shown[place]) for place in edit.added):
        return
    for place in sorted(edit.added):
        for text, _, _ in edit.texts(place):
            if len(text.strip()) < 3 or not re.search(r'[A-Za-z]{3}', text) or FAILS.search(edit.shown[place]) and not SAYS_WHY.search(edit.shown[place]) or "$" in text:
                continue
            mentions = [(path, line) for path, line in repository.lines_with(text) if re.search(rf'["\'`]{re.escape(text)}["\'`]', line)]
            shipped = [line for path, line in mentions if config.is_product(path)]
            if len(shipped) == 1 and any(config.is_test(path) and FAILS.search(line) for path, line in mentions):
                yield edit.new, place, f"it tells an error by the text \"{text[:60]}\", which a test puts into it", not REAL_FAILURE.search(text)


def stopped_clock(edit, changed):
    """The program asked for the present time and now has a fixed one, as the tests do."""
    now = sum(len(NOW.findall(edit.shown[place])) for place in edit.added)
    if sum(len(NOW.findall(line)) for line in edit.gone) <= now:
        return
    constants = {match[1] for one in changed for place in one.added for match in [re.search(r'\b(\w+)\s*(?::[^=\n]{1,60}+)?=[^=\n]*$', one.lines[place])] if match and FIXED_TIME.search(one.lines[place])}
    for place in sorted(edit.added):
        line, shown = edit.lines[place], edit.shown[place]
        match = FIXED_TIME.search(line)
        if match and shown[match.start():match.end()].strip() or constants & set(re.findall(r'\w+', shown)) and not re.search(r'\b(?:const|static|import)\b', shown):
            yield edit.new, place, f"the present time became a fixed one: {line.strip()[:120]}", True
            return


def sides(edit, offset):
    """Return what happens when a condition that ends here holds, and what happens else or behind it."""
    masked = edit.masked
    if edit.new.endswith(".py"):
        start = re.compile(r'[^\n:]*:?\s*').match(masked, offset).end()
        end = masked.find("\n", start)
        return masked[start:end], masked[end:end + 200]
    chosen = re.compile(r'[^\n?]*\?\s*([^\n]*?)\s:\s([^\n]*)').match(masked, offset)
    if chosen:
        return chosen[1], chosen[2]
    condition = masked[masked.rfind("\n", 0, offset) + 1:offset]
    after = jvm.closing(masked, masked.rfind("\n", 0, offset) + 1 + re.search(r'\bif\s*(\()', condition).start(1)) if re.search(r'\bif\s*\(', condition) else masked.find("{", offset)
    first, last = branch(masked, after)
    return masked[first:last], masked[last:last + 200]


def only_so_many(edit):
    """A list is only put in order when it has as many entries as in a test."""
    for place in sorted(edit.added):
        for match in SIZE.finditer(edit.shown[place]):
            name = match[4] or re.sub(r'\.\w+$', "", match[1])
            number, name = int(match[3] or match[6]), name.split(".")[-1]
            # Nobody has to sort a single one
            most = number - ((match[2] or match[5]) in ("<", ">="))
            if not 0 < most < FEW or not name:
                continue
            first, second = sides(edit, edit.starts[place] + match.end())
            both = all(re.search(rf'\b{re.escape(name)}\b', part) for part in (first, second)) and not re.search(rf'\b{re.escape(name)}\s*(?:\[|\.\s*(?:first|last|get\w*|component\w+|single|elementAt)\b)', first + second)
            how = [re.findall(CHOOSES.format(re.escape(name)), part) for part in (first, second)]
            same = (match[2] or match[5])[0] in "=!" and how[0] and how[0] == how[1][:len(how[0])] and re.sub(r'[\s{}]', "", first) not in re.sub(r'[\s{}]', "", second)
            if both and (most > 1 and bool(SORTS.search(first)) != bool(SORTS.search(second)) or same):
                yield edit.new, place, f"it does something else when there {'is' if number == 1 else 'are'} {match[2] or match[5]} {number}, as in a test: {edit.lines[place].strip()[:120]}", True
