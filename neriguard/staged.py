"""Find shipped code that only works with what the tests bring along: their files, their settings, their clock or the size of their lists."""

import re

from . import jvm
from .doubles import recognized
from .edits import COMMON, CONSTANT, Question, answered, branch
from .filters import RUNS_TESTS
from .findings import Finding
from .gradle_tasks import BUILD_SCRIPT, SCRIPT, script_of
from .outline import closing
from .steps import parts_of


# Whoever asks this way gets a file that has to come with the program
ASKS_FOR_FILE = re.compile(r'\bgetResource(?:AsStream|s)?\s*\(|\bClassPathResource\s*\(|\bassets\b[!?\s]*\.\s*open\w*\s*\(|\bforResource\s*:|\bget_data\s*\(|\bresources\s*\.\s*(?:files|open_text|open_binary|read_text|read_binary)\s*\(|__file__|'
                           r'\b__dirname\b|\bimport\.meta\.(?:url|dirname)\b')
FILE_NAME = re.compile(r'(?:classpath:)?/?((?:[\w.@+-]++/)*+[\w@+-][\w.@+-]*\.[A-Za-z]\w{0,9})')
IN_BUNDLE = re.compile(r'\bforResource\s*:\s*"([^"\n]+)"\s*,\s*(?:withExtension|ofType)\s*:\s*"(\w+)"')
WRITES = re.compile(r'\b\w*(?:[wW]rite|[sS]ave|[eE]xport|[cC]reate|[oO]utput|[rR]ename|[dD]elete)\w*\s*\(')
READS = re.compile(r'\b(?:open|fopen|[rR]ead\w*|[lL]oad\w*|File|Files|Path|Paths|FileInputStream|FileReader|contentsOf\w*|ifstream)\b')
COMPILED_IN = re.compile(r'\binclude(?:_str|_bytes)?\s*!|\bimport\b(?!\s*\.)|\brequire\s*\(|\bfrom\b')
OF_TESTS = re.compile(r'(?:^|/)(?:testdata|test-data|fixtures|__mocks__|__fixtures__)/|(?:^|/)src/(?:debug|\w+Debug)/')

KEY = r'(?:"([^"\n]+)"|\'([^\'\n]+)\'|([A-Za-z_]\w*))'
ASKS_FOR_SETTING = re.compile(rf'(?:\bSystem\s*\.\s*(?:getProperty|getenv)|\bBoolean\s*\.\s*getBoolean|\bInteger\s*\.\s*getInteger|\bLong\s*\.\s*getLong|\bos\s*\.\s*(?:getenv|environ\s*\.\s*get|Getenv|LookupEnv)|\benv\s*::\s*var(?:_os)?|(?:\bgetenv\s*\(\s*\)|\.\s*environment)\s*\.\s*get(?:OrDefault)?)\s*\(\s*{KEY}\s*'
                              rf'|(?:\bos\s*\.\s*environ|\bprocess\s*\.\s*env|\.\s*environment|\bgetenv\s*\(\s*\))\s*\[\s*{KEY}\s*\]|\bprocess\s*\.\s*env\s*\.\s*([A-Za-z_]\w*)')
# A switch in the storage of a device, which is off until the program itself saves something else
SAVED_SWITCH = re.compile(rf'(?:\b\w*(?:[pP]ref\w*|[sS]ettings|[sS]torage|mmkv|MMKV)|[pP]references\s*\([^()\n]*\))\s*[!?]*\.\s*getBoolean\s*\(\s*{KEY}\s*,\s*false\s*\)|\bUserDefaults\b[^\n]{{0,40}}?\.\s*bool\s*\(\s*forKey\s*:\s*{KEY}\s*\)')
FORMER = re.compile(r'remote|legacy|former|previous|migrat|deprecat|\bold|Old', re.IGNORECASE)
# Everybody knows these, so nobody has to say where they are set
WELL_KNOWN = re.compile(r'(?:java|os|user|file|line|path|http|https|sun|jdk|kotlinx?|javax|android|awt|swing|skiko|compose|jna|org)\.[\w.]+|(?:PATH|HOME|USER|SHELL|LANG|LC_\w+|TZ|TERM|CI|TMPDIR|TEMP|TMP|PWD|EDITOR|DISPLAY|WAYLAND_DISPLAY|APPDATA|LOCALAPPDATA|USERPROFILE|PROGRAMFILES|JAVA_HOME|ANDROID_\w+|XDG_\w+|'
                        r'NO_COLOR|NODE_ENV|DEBUG|\w*_PROXY|\w*_proxy|GITHUB_\w+|PYTHON\w+|GO\w+|CARGO_\w+|RUST_\w+)')
FAILS_WITHOUT = re.compile(r'!!|\b(?:error|fail|panic|fatalError|exit|require\w*|checkNotNull|expect|unwrap|raise|throw|Fatal\w*|assert\w*)\b|\)\s*\?')
NOTHING = re.compile(r'(?:""|\'\'|null|None|nil|undefined|false|False|0|"false"|\'false\'|"0"|\'0\'|String\(\)|empty\w*\(\)|return\b.*|continue\b.*)[)\s;,]*')
SETS_FOR_TESTS = re.compile(r'[tT]est')
TEST_SETTINGS = re.compile(r'(?:^|/)(?:pytest\.ini|tox\.ini|conftest\.py|\.env\.test\w*|(?:jest|vitest|playwright|karma|cypress)[\w.-]*\.\w+|junit-platform\.properties)$')
ANDROID = re.compile(r'\bcom\.android\.(?:application|library)\b|\bplugins\.android\b|^[ \t]*+android\s*\{', re.MULTILINE)

NOW = re.compile(r'\bSystem\s*(?:\.|::)\s*(?:currentTimeMillis|nanoTime)\b|\b(?:Clock\s*\.\s*System|Instant|LocalDate|LocalDateTime|LocalTime|ZonedDateTime|OffsetDateTime|SystemTime|Utc|Date|DateTime|datetime|date|time)\s*(?:\.|::)\s*(?:now|Now|time|utcnow|today)\b\s*\(|\bDate\s*\(\s*\)|\bDate\s*\.\s*now\b')
FIXED_TIME = re.compile(r'(?<![\w.])1(?!(?:_?0)+[lL]?(?![\w.]))_?\d(?:_?\d){8}(?:(?:_?\d){3})?[lL]?(?![\w.])|["\'](?:19|20)\d\d-\d\d-\d\d|(?:\bof|\bdatetime|\bdate|\bDate|\bDate\.UTC|\bLocalDate|\bLocalDateTime|\btime\.Date)\s*\(\s*(?:19|20)\d\d\s*,')

SIZE = re.compile(r'(?<![\w.])([\w.]++)(?:(?<=\.size)|(?<=\.length)|(?<=\.Length)|(?<=\.count)|(?<=\.Count))\s*(?:\(\s*\)\s*)?([!=]==?|[<>]=?)\s*(\d{1,2})(?![\w.])|\blen\s*\(\s*([\w.]+)\s*\)\s*([!=]=|[<>]=?)\s*(\d{1,2})(?![\w.])')
BY_SIZE = re.compile(r'\b(?:when|switch)\s*\(\s*([\w.]+)\.\s*(?:size|length|count)\s*(?:\(\s*\)\s*)?\)\s*\{')
SORTS = re.compile(r'\b(?:to)?[sS]ort\w*|\bdistinct\w*|\bdedup\w*|\b[uU]niq\w*')
CHOOSES = r'\b{}\s*\??\.\s*(filter\w*|partition|sum\w*|sort\w*|max\w*|min\w*|average|reduce|removeAll|removeIf|retainAll)\b'
FEW = 10


def staged(repository, config, changed, tested):
    """Return the findings; changed holds what a change does to each shipped file, tested the text of the changed tests."""
    asked = [question for edit in changed for question in (
        *borrowed_files(repository, config, edit), *borrowed_settings(repository, config, edit, tested), *recognized(repository, config, edit, tested))]
    seen = [one for edit in changed for one in (*stopped_clock(edit, changed), *only_so_many(edit))]
    return [Finding("fitted-code", path, place + 1, text, decide) for path, place, text, decide in dict.fromkeys(answered(repository, asked) + seen)]


def borrowed_files(repository, config, edit):
    """The program asks for a file that only the tests have."""
    asks = ASKS_FOR_FILE.search(edit.masked) is not None
    for place in sorted(edit.added):
        line, shown = edit.lines[place], edit.shown[place]
        if WRITES.search(shown) or COMPILED_IN.search(shown):
            continue
        names = [(f"{match[1]}.{match[2]}", True) for match in IN_BUNDLE.finditer(line)] if edit.new.endswith(".swift") else []
        names += [(match[1], asks or text.startswith("classpath:")) for text, _, _ in edit.texts(place) for match in [FILE_NAME.fullmatch(text)] if match]
        for name, comes_along in names:
            name = re.sub(r'^(?:\.{1,2}/)++', "", name)
            called = repository.called(name.rpartition("/")[2])
            there = [path for path in called if f"/{path}".endswith(f"/{name}")]
            theirs = [path for path in called if not config.is_test(path) and not OF_TESTS.search(path)]
            if there and not theirs and (comes_along or (OF_TESTS.search(name) or config.is_test(name)) and READS.search(shown)):
                yield brought_along(repository, config, edit, place, there[0])


def brought_along(repository, config, edit, place, path):
    """A build script that names the file or its folder may still bring it along."""
    last, folder = path.rpartition("/")[2], re.search(r'(?:^|/)(src/\w+/\w+)/', path)
    words = (last, *([folder[1]] if folder else []))

    def answer():
        if any(not config.is_test(other) and other != edit.new for word in words for other, _ in repository.lines_with(word)):
            return None
        return f"it needs {last}, which only the tests have: {path}", True

    return Question(edit.new, place, words, answer)


def section_of(text, line):
    """Return the header above a line of a file with sections."""
    return ([""] + re.findall(r'^[ \t]*+(\[[^\n]*\])[ \t]*+$', text[:text.find(line)], re.MULTILINE))[-1]


def set_where(repository, config, name, path, lines):
    """Say who sets a setting in a file: "tests" (a test does), "run" (whatever starts the tests) or "" (anybody else); with the values that it gets."""
    text = repository.after(path) or ""
    values = {value.strip("\"'") for line in lines for value in re.findall(rf'{re.escape(name)}["\']?\s*+\]?\s*+[,=:]\s*("[^"\n]*"|\'[^\'\n]*\'|[\w.-]+)', line)}
    if TEST_SETTINGS.search(path) or path.endswith((".toml", ".cfg", ".ini")) and all(re.search(r'pytest|\btest', section_of(text, line)) for line in lines):
        return "run", values
    if config.is_test(path):
        return "tests", values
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
        line = edit.lines[place]
        for match in ASKS_FOR_SETTING.finditer(line):
            literal = next(filter(None, (match[number] for number in (1, 2, 4, 5, 7))), None)
            name = literal or edit.value_of(match[3] or match[6] or "").strip("\"'")
            if edit.shown[place][match.start()].strip("_ ") and re.fullmatch(r'[\w.-]{4,}', name) and not WELL_KNOWN.fullmatch(name):
                behind = edit.lines[place + 1] if edit.lines[place + 1:] and re.match(r'\s*(?:\?:|\?\?|\|\|)', edit.lines[place + 1]) else ""
                missing = without(line + behind, match.end())
                if missing:
                    yield Question(edit.new, place, (name,), lambda name=name, missing=missing: only_set_there(repository, config, edit, tested, name, missing))


def only_set_there(repository, config, edit, tested, name, missing):
    where = {}
    for path, line in repository.lines_with(name):
        if not (config.is_product(path) and (ASKS_FOR_SETTING.search(line) or re.search(CONSTANT.format(r'\w+') + rf'["\']{re.escape(name)}["\']', line))):
            where.setdefault(path, []).append(line)
    setters = [set_where(repository, config, name, path, lines) for path, lines in where.items()]
    if not setters or any(not who for who, _ in setters):
        return None
    whole = any(who == "run" for who, _ in setters)
    asked = any(stands_in(value, tested) for _, values in setters for value in values)
    decide = missing == "nothing" and (on_android(repository, edit.new) or whole and asked)
    if not whole and not decide:
        return None
    return f"only {'the run of the tests' if whole else 'the tests'} set{'s' * whole} {name}" + (", so the program never gets it" if missing == "nothing" else ", so the program works with another value"), decide


def saved_switches(repository, config, edit):
    """The program asks its storage for a switch that only the tests ever save there."""
    def only_tests_save(name, constant):
        tests = False
        for word in {name, constant} - {""}:
            for path, line in repository.lines_with(word):
                tests = tests or config.is_test(path)
                declared = re.search(CONSTANT.format(re.escape(constant)) + r'["\']', line) if constant else None
                if not config.is_test(path) and not SAVED_SWITCH.search(line) and not declared:
                    return None
        return (f"only the tests save {name}, so this switch is always off in the program", True) if tests else None

    for place in sorted(edit.added):
        for match in SAVED_SWITCH.finditer(edit.lines[place]):
            literal, constant = match[1] or match[2] or match[4] or match[5] or "", match[3] or match[6] or ""
            name = literal or edit.value_of(constant).strip("\"'")
            # An older version may have saved it
            if edit.shown[place][match.start()].strip("_ ") and len(name) > 3 and not FORMER.search(name + edit.shown[place]) and not any(name in line for line in edit.gone):
                yield Question(edit.new, place, tuple({name, constant} - {""}), lambda name=name, constant=constant: only_tests_save(name, constant))


def stands_in(value, tested):
    """Whether a test compares something with the value of a setting; a switch or a small number tells nothing."""
    if re.fullmatch(r'\d+\.\d+|\d{2,}', value):
        return float(value) not in COMMON and re.search(rf'(?<![\w.]){re.escape(value)}(?![\w.])', tested) is not None
    return len(value) > 1 and value.lower() not in ("true", "false", "yes", "on") and re.search(rf'(["\']){re.escape(value)}\1', tested) is not None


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
            name, sign = (match[4] or re.sub(r'\.\w+$', "", match[1])).split(".")[-1], match[2] or match[5]
            number = int(match[3] or match[6])
            # What follows guard … else is for the lists that do not fit
            turned = (sign[0] in "!>") != bool(re.search(r'\bguard\b', edit.shown[place][:match.start()]))
            if name and handled_alone(name, sides(edit, edit.starts[place] + match.end())[::-1 if turned else 1], number - (sign in ("<", ">=")), sign[0] in "=!"):
                yield edit.new, place, f"it does something else when there {'is' if number == 1 else 'are'} {sign} {number}, as in a test: {edit.lines[place].strip()[:120]}", True
    for match in BY_SIZE.finditer(edit.masked):
        inside = edit.masked[match.end():closing(edit.masked, match.end() - 1)]
        other = re.search(r'\b(?:else\s*->|default\s*:)\s*([^\n]*)', inside)
        for one in re.finditer(r'(?:^|\bcase\b)[ \t]*(\d{1,2})\s*(?:->|:)\s*([^\n]*)', inside, re.MULTILINE):
            place = edit.line(match.end() + one.start(1))
            if other and place in edit.added and handled_alone(match[1].split(".")[-1], (one[2], other[1]), int(one[1]), True):
                yield edit.new, place, f"it does something else when there {'is' if one[1] == '1' else 'are'} {one[1]}, as in a test: {edit.lines[place].strip()[:120]}", True


def handled_alone(name, ways, most, exactly):
    """Whether a list of up to so many entries is sorted or searched in a way that a longer one is not; ways holds the code for the short one and for the others."""
    # Nobody has to sort a single one, and who picks entries by their place has a reason to count them
    if not 0 < most < FEW or not all(re.search(rf'\b{re.escape(name)}\b', way) for way in ways) or re.search(rf'\b{re.escape(name)}\s*(?:\[|\.\s*(?:first|last|get\w*|component\w+|single|elementAt)\b)', "".join(ways)):
        return False
    first, second = ways
    how = [re.findall(CHOOSES.format(re.escape(name)), way) for way in ways]
    same = exactly and how[0] and how[0] == how[1][:len(how[0])] and re.sub(r'[\s{}]', "", first) not in re.sub(r'[\s{}]', "", second)
    return bool(same or most > 1 and SORTS.search(first) and not SORTS.search(second))
