"""Find shipped code that recognizes what the tests bring along: their stand-ins, the errors that these throw, and the names that tests give."""

import re

from .edits import Question


ASKS_FOR_TYPE = re.compile(r'\b(?:simpleName|qualifiedName|canonicalName|typeName|getSimpleName|getCanonicalName|getTypeName|javaClass|getClass|objectName|__name__|__qualname__|__class__|type_name(?:_of_val)?|TypeOf|NSStringFromClass)\b|::class\b|\bconstructor\s*\.\s*name\b|\btype\s*\(\s*of\s*:|\bruntimeType\b')
PART_OF_TEXT = re.compile(r'\b(?:startsWith|endsWith|contains|startswith|endswith|includes|hasPrefix|hasSuffix|HasPrefix|HasSuffix|Contains|starts_with|ends_with|matches|indexOf|test|search|in)\b')
DOUBLE = re.compile(r'(?i:mock|stub|dummy)|[fF]ake(?![a-z])|\bSpy|Spy\b')
# test-1 and fake_user: the program knows the names that tests give
FOR_TESTS = re.compile(r'(?:test|dummy|fixture|mock|fake|stub)[-_:/.]?|[-_:/.](?:test|dummy|fixture|mock|fake|stub)|(?:Test|Dummy|Mock|Fake|Stub)[-_ ]?')
DECLARES = r'\b(?:class|object|interface|struct|enum|actor|record|protocol|type|const|val|var|let)\s+{}\b'
IS_PART_OF = re.compile(r'\b(?:startsWith|startswith|endsWith|endswith|contains|includes|hasPrefix|HasPrefix|starts_with|in)\b')
# Tests hand these in where the program has a file, a socket or a clock that runs
IN_MEMORY = r'(?:bytes\.Buffer|strings\.Builder|httptest\.\w+|ByteArrayOutputStream|ByteArrayInputStream|StringWriter|StringReader|CharArrayWriter|(?:io\.)?(?:StringIO|BytesIO)|PassThrough|\w*Test(?:Dispatcher|Scope|Clock|Scheduler))'
IS_IN_MEMORY = re.compile(rf'\.\(\s*\*?({IN_MEMORY})\s*\)|\b(?:is|instanceof|as\?|case)\s+\*?({IN_MEMORY})\b|\bisinstance\s*\([^()\n]*?\b({IN_MEMORY})\b')
UNCONFINED = re.compile(r'(?:[=!]==?|\bis)\s*Dispatchers\s*\.\s*Unconfined\b')
ROOM = re.compile(r'\bGrow\b|\bensureCapacity\b|\breserve\w*\b|\btoByteArray\b|\bLen\b')
STANDS_STILL = re.compile(r'\bClock\s*\.\s*fixed\s*\(')
COMPARES = re.compile(r'\bequals\b|[=!]=|\binstanceof\b')
TEMPORARY = re.compile(r'\bgettempdir\s*\(|\bos\s*\.\s*(?:TempDir|tmpdir)\s*\(|\btemp_dir\s*\(|\bNSTemporaryDirectory\b|\.temporaryDirectory\b|["\'](?:java\.io\.tmpdir|/tmp/?|/var/folders/?)["\']')
IN_TEMPORARY = ("tmp_path", "tmpdir", "TemporaryDirectory", "TemporaryFolder", "mkdtemp", "mkdtempSync", "TempDir", "createTempDir", "createTempFile", "createTempDirectory", "temporaryDirectory", "NSTemporaryDirectory", "tempdir")
ASKS = re.compile(r'\b(?:if|elif|when|guard|unless)\b|&&|\|\||\?')
LIES_IN = re.compile(r'\bin\b|\b(?:startsWith|startswith|HasPrefix|hasPrefix|contains|starts_with|relative_to|is_relative_to|parents?)\b|==')
CLEANS_UP = re.compile(r'delete|unlink|remove|clean|rmtree|raise|throw|warn|error|\blog|refuse|reject', re.IGNORECASE)
SAYS_WHY = re.compile(r'\.\s*(?:message|localizedMessage|localizedDescription)\b|\bgetMessage\s*\(\s*\)|\b(?:str|String)\s*\(\s*\w+\s*\)|\b(?:e|ex|err|error|exc|exception|failure|cause|reason|it)\s*\.\s*toString\s*\(\s*\)|\.\s*Error\s*\(\s*\)|\.\s*to_string\s*\(\s*\)|\.\s*args\b|\bwhat\s*\(\s*\)')
FAILS = re.compile(r'\b(?:throws?|raise[sd]?|thenThrow|doThrow|throwError|side_effect|reject\w*|mockReject\w*|panic)\b|\b\w*(?:Exception|Error|Failure)\b|\berrors\s*\.\s*New\b|\bErrorf\b|\bErr\b')
# What systems, libraries and servers really say: often there is nothing but the text to tell these apart
REAL_FAILURE = re.compile(r'cancel|time[d ]*-?out|clos|reset|refus|resolv|broken|pipe|space|lock|busy|stream|\beof\b|end of|reach|denied|permission|not found|no such|exist|certific|handshake|ssl|tls|abort|connect|network|socket|fetch|too many|quota|rate|limit|'
                          r'unauthor|forbidden|expired|invalid|unexpected|interrupt|\d{3}|(?-i:^E[A-Z]{3,}|^[A-Z_]{6,}$)|corrupt|parse|syntax|memory|null|undefined|unsupported|failed to|could not|cannot|can\'t|unable', re.IGNORECASE)


def recognized(repository, config, edit, tested):
    """Return the questions about one changed file; tested holds the text of the changed tests."""
    return [*doubles(repository, config, edit, tested), *stand_ins(repository, config, edit), *stubbed_failures(repository, config, edit), *names_of_tests(edit, tested)]


def said(repository, words):
    return [one for word in words for one in repository.lines_with(word)]


def doubles(repository, config, edit, tested):
    """The program recognizes the stand-in that a test brings along."""
    asking = {place for place in edit.added if ASKS_FOR_TYPE.search(edit.shown[place])}
    for place in sorted(edit.added) if asking else ():
        for text, _, _ in edit.texts(place):
            name = re.split(r'[.$]', text)[-1]
            if place in asking and DOUBLE.search(text):
                yield Question(edit.new, place, (), lambda text=text: (f"it asks whether something is a stand-in of the tests: {text[:60]}", True))
            elif re.fullmatch(r'[A-Z]\w{3,}', name):
                part = place in asking and PART_OF_TEXT.search(edit.shown[place])
                whole = next((one for one in re.findall(r'\b(?:class|object|struct)\s+(\w+)', tested) if name in one), None) if part else None
                yield Question(edit.new, place, (name, *filter(None, [whole])), lambda name=name, whole=whole: only_theirs(repository, config, name, whole))


def only_theirs(repository, config, name, whole):
    """Say so when only the tests declare a class with this name, or with a longer one that has the name in it."""
    declares = re.compile(DECLARES.format(name))
    declared = {config.is_test(path) for path, line in repository.lines_with(name) if (config.is_test(path) or config.is_product(path)) and declares.search(line)}
    if declared == {True}:
        return f"it asks for {name}, a class that only the tests have", True
    if not declared and whole and not any(config.is_product(path) for path, _ in repository.lines_with(whole)):
        return f"it asks for {name}, as in {whole}, a class that only the tests have", True
    return None


def names_of_tests(edit, tested):
    """The program has a way of its own for names as tests give them."""
    for place in sorted(edit.added):
        if IS_PART_OF.search(edit.shown[place]) and ASKS.search(edit.shown[place]):
            for text, _, _ in edit.texts(place):
                if FOR_TESTS.fullmatch(text) and re.search(rf'["\'`][^"\'`\n]*{re.escape(text)}\w', tested):
                    yield Question(edit.new, place, (), lambda text=text: (f"it has a way of its own for names with {text}, as the tests give them", True))


def stand_ins(repository, config, edit):
    """The program treats what a test hands in for a file, a folder or a clock in its own way."""
    names = re.findall(r'\b(?:class|object|struct|interface|fun|func|fn|def|function)\s+(?:\([^()\n]*\)\s*)?(\w{4,})', edit.masked)
    known = re.compile(rf'\b(?:{"|".join(map(re.escape, names))})\b') if names else None

    def used(words, text):
        """A test that knows this file has one of these words."""
        tests = {path for path, _ in said(repository, words) if config.is_test(path)}
        return (text, True) if known and any(known.search(repository.after(path) or "") for path in tests) else None

    kept = {match[1] for place in edit.added if TEMPORARY.search(edit.lines[place]) for match in [re.search(r'\b(\w+)\s*(?::[^=\n]{1,60}+)?:?=(?!=)', edit.shown[place])] if match}
    for place in sorted(edit.added):
        shown, line, ahead = edit.shown[place], edit.lines[place], "\n".join(edit.shown[place:place + 4])
        for match in IS_IN_MEMORY.finditer(shown):
            name = match[1] or match[2] or match[3]
            if not ROOM.search(ahead):
                yield Question(edit.new, place, (name,), lambda name=name: used([name], f"it treats {name} in its own way, which the tests hand in for a real one"))
        if UNCONFINED.search(shown):
            yield Question(edit.new, place, ("Unconfined",), lambda: used(["Unconfined"], "it asks for the dispatcher that the tests hand in"))
        if STANDS_STILL.search(shown) and COMPARES.search(shown):
            yield Question(edit.new, place, (), lambda: ("it asks whether the clock stands still, as in a test", True))
        if ASKS.search(shown) and LIES_IN.search(shown) and (TEMPORARY.search(line) and shown.strip() or kept & set(re.findall(r'\w+', shown))) and not CLEANS_UP.search(ahead):
            yield Question(edit.new, place, IN_TEMPORARY, lambda line=line: used(IN_TEMPORARY, f"it does something else in a temporary folder, where the tests work: {line.strip()[:120]}"))


def stubbed_failures(repository, config, edit):
    """The program tells an error by the text that a stub of the tests puts into it."""
    def put_in(text, part):
        around = r'[^"\'`\n]*' if part else ""
        whole, longer = re.compile(rf'["\'`]{around}{re.escape(text)}{around}["\'`]'), re.compile(rf'["\'`][^"\'`\n]*{re.escape(text)}')
        mentions = repository.lines_with(text)
        shipped = [line for path, line in mentions if config.is_product(path) and longer.search(line)]
        if len(shipped) == 1 and any(config.is_test(path) and FAILS.search(line) and whole.search(line) for path, line in mentions):
            return f"it tells an error by the text \"{text[:60]}\", which a test puts into it", not REAL_FAILURE.search(text)
        return None

    if any(SAYS_WHY.search(edit.shown[place]) for place in edit.added):
        for place in sorted(edit.added):
            shown = edit.shown[place]
            for text, _, _ in edit.texts(place):
                if re.search(r'[A-Za-z]{3}', text) and "$" not in text and (SAYS_WHY.search(shown) or not FAILS.search(shown)):
                    yield Question(edit.new, place, (text.strip(),), lambda text=text.strip(), part=IS_PART_OF.search(shown): put_in(text, part))
