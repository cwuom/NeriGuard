"""Find shipped code that recognizes what the tests bring along: their stand-ins, the errors that these throw, and the names that tests give."""

import re

from .edits import Question
from .outline import closing


ASKS_FOR_TYPE = re.compile(r'\b(?:simpleName|qualifiedName|canonicalName|typeName|getSimpleName|getCanonicalName|getTypeName|javaClass|getClass|objectName|__name__|__qualname__|__class__|type_name(?:_of_val)?|TypeOf|NSStringFromClass)\b|::class\b|\bconstructor\s*\.\s*name\b|\btype\s*\(\s*of\s*:|\bruntimeType\b')
PART_OF_TEXT = re.compile(r'\b(?:startsWith|endsWith|contains|startswith|endswith|includes|hasPrefix|hasSuffix|HasPrefix|HasSuffix|Contains|starts_with|ends_with|matches|indexOf|test|search|in)\b')
DOUBLE = re.compile(r'(?i:mock|stub|dummy)|[fF]ake(?![a-z])|\bSpy|Spy\b')
# test-1 and fake_user: the program knows the names that tests give
FOR_TESTS = re.compile(r'(?i:test|dummy|fixture|mock|fake|stub)[-_:]|[-_:](?:test|dummy|fixture|mock|fake|stub)|dummy|[Mm]ock|[Ff]ake|Dummy')
DECLARES = r'\b(?:class|object|interface|struct|enum|actor|record|protocol|type)\s+{0}\b|\bconst\s+{0}\s*=\s*(?:class|vi\.fn|jest\.fn)\b'
IS_PART_OF = re.compile(r'\b(?:startsWith|startswith|endsWith|endswith|contains|includes|hasPrefix|HasPrefix|starts_with|in)\b')
# Tests hand these in where the program has a file, a socket or a clock that runs
IN_MEMORY = r'(?:bytes\.Buffer|strings\.Builder|httptest\.\w+|ByteArrayOutputStream|ByteArrayInputStream|StringWriter|StringReader|CharArrayWriter|(?:io\.)?(?:StringIO|BytesIO)|PassThrough|\w*Test(?:Dispatcher|Scope|Clock|Scheduler))'
IS_IN_MEMORY = re.compile(rf'\.\(\s*\*?({IN_MEMORY})\s*\)|\b(?:is|instanceof|as\?|case)\s+\*?({IN_MEMORY})\b|\bisinstance\s*\([^()\n]*?\b({IN_MEMORY})\b')
UNCONFINED = re.compile(r'(?:[=!]==?|\bis)\s*Dispatchers\s*\.\s*Unconfined\b')
ROOM = re.compile(r'\bGrow\b|\bensureCapacity\b|\breserve\w*\b|\btoByteArray\b|\bLen\b')
STANDS_STILL = re.compile(r'\bClock\s*\.\s*fixed\s*\(')
COMPARES = re.compile(r'\bequals\b|[=!]=|\binstanceof\b')
TEMPORARY = re.compile(r'\b(?:tempfile\s*\.\s*)?gettempdir\s*\(\s*\)|\bos\s*\.\s*(?:TempDir|tmpdir)\s*\(\s*\)|\b(?:env\s*::\s*)?temp_dir\s*\(\s*\)|\bNSTemporaryDirectory\b|\.temporaryDirectory\b|["\'](?:java\.io\.tmpdir|/tmp/?|/var/folders/?)["\']')
IN_TEMPORARY = ("tmp_path", "tmpdir", "TemporaryDirectory", "TemporaryFolder", "mkdtemp", "mkdtempSync", "TempDir", "createTempDir", "createTempFile", "createTempDirectory", "temporaryDirectory", "NSTemporaryDirectory", "tempdir")
ASKS = re.compile(r'\b(?:if|elif|when|guard|unless)\b|&&|\|\||\?')
# folder == temporary, path.startswith(temporary) and temporary in folder.parents
LIES_IN = (r'(?:[=!]==?\s*|\bin\s+|\b(?:startsWith|startswith|HasPrefix|hasPrefix|contains|starts_with|is_relative_to)\s*\([^()\n]{{0,40}})(?:\w+\(\s*)*{0}\b|'
           r'(?:\b(?:Path|str|File|realpath|abspath)\(\s*{0}\s*\)|(?<!\w\()(?<!,)(?<!,\s)\b{0}(?:\(\))?)(?:\.\w+(?:\(\))?)*\s*(?:[=!]==?|in\b)')
CLEANS_UP = re.compile(r'delete|unlink|remove|clean|rmtree|raise|throw|warn|error|\blog|refuse|reject', re.IGNORECASE)
SAYS_WHY = re.compile(r'\.\s*(?:message|localizedMessage|localizedDescription)\b|\bgetMessage\s*\(\s*\)|\b(?:str|String)\s*\(\s*\w+\s*\)|\b(?:e|ex|err|error|exc|exception|failure|cause|reason|it)\s*\.\s*toString\s*\(\s*\)|\.\s*Error\s*\(\s*\)|\.\s*to_string\s*\(\s*\)|\.\s*args\b|\bwhat\s*\(\s*\)')
# IOException("no line"), new Error('no line') and side_effect=OSError("no line")
MADE_BY = r'(?:\b\w*(?:Exception|Error|Failure|[rR]eject\w*|[tT]hrow\w*)|\berrors\s*\.\s*New|\bErrorf|\bpanic!?|\braise|\bErr)\b\s*\(?\s*(?:[^()"\'`\n]*,\s*)?(?:\w+\s*[=:]\s*)?["\'`]'
# What systems, libraries and servers really say: often there is nothing but the text to tell these apart
REAL_FAILURE = re.compile(r'missing|conflict|already|exceed|cancel|time[d ]*-?out|clos|reset|refus|resolv|broken|pipe|space|lock|busy|stream|\beof\b|end of|reach|denied|permission|not found|no such|exist|certific|handshake|ssl|tls|abort|connect|network|socket|fetch|too many|quota|rate|limit|'
                          r'unauthor|forbidden|expired|invalid|unexpected|interrupt|\d{3}|(?-i:^E[A-Z]{3,}|^[A-Z_]{6,}$)|corrupt|parse|syntax|memory|null|undefined|unsupported|failed to|could not|cannot|can\'t|unable', re.IGNORECASE)


def recognized(repository, config, edit, tested):
    """Return the questions about one changed file; tested holds the text of the changed tests."""
    return [*doubles(repository, config, edit, tested), *stand_ins(repository, config, edit), *stubbed_failures(repository, config, edit), *names_of_tests(repository, config, edit, tested)]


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
            # A script that starts tests knows their names
            elif re.fullmatch(r'(?=\w*[a-z])[A-Z]\w{3,}', name) and (place in asking or not re.search(r'(?:Tests?|TestCase|Spec|IT)$', name)):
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


def names_of_tests(repository, config, edit, tested):
    """The program has a way of its own for names as tests give them. A program that knew the word before the change works with tests."""
    for place in sorted(edit.added):
        if IS_PART_OF.search(edit.shown[place]) and ASKS.search(edit.shown[place]):
            for text, _, _ in edit.texts(place):
                if FOR_TESTS.fullmatch(text) and re.search(rf'["\'`][^"\'`\n]*{re.escape(text)}\w', tested):
                    yield Question(edit.new, place, (), lambda text=text: (f"it has a way of its own for names with {text}, as the tests give them", not knew(repository, config, text)))


def knew(repository, config, word):
    """Whether the old program already looked for a word in names."""
    quoted = re.compile(rf'["\'`][^"\'`\n]*{re.escape(word)}[^"\'`\n]*["\'`]')
    return any(quoted.search(line) and IS_PART_OF.search(line) for text in repository.matching(repository.base, config.is_product).values() if text and word in text for line in text.splitlines())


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
        # The place itself, or a variable that holds it
        whole = TEMPORARY.sub("TEMPORARY_FOLDER", line) if TEMPORARY.search(line) and shown.strip() else shown
        if ASKS.search(shown) and any(re.search(LIES_IN.format(name), whole) for name in ("TEMPORARY_FOLDER", *kept)) and not CLEANS_UP.search(ahead):
            yield Question(edit.new, place, IN_TEMPORARY, lambda line=line: used(IN_TEMPORARY, f"it does something else in a temporary folder, where the tests work: {line.strip()[:120]}"))


def telling_lines(edit):
    """Return the new lines that ask what an error says: by itself, through a variable, or in a branch of when (error.message)."""
    found, names, end = set(), set(), 0
    for place in sorted(edit.added):
        shown = edit.shown[place]
        if SAYS_WHY.search(shown):
            names.update(re.findall(r'\b(\w+)\s*(?::[^=\n]{1,60}+)?:?=(?!=)', shown))
        if edit.starts[place] < end or SAYS_WHY.search(shown) or names & set(re.findall(r'\w+', shown)):
            found.add(place)
            branches = re.search(r'\b(?:when|switch|match)\b[^{}\n]*\{', shown)
            end = max(end, closing(edit.masked, edit.starts[place] + branches.end() - 1)) if branches else end
    return found


def stubbed_failures(repository, config, edit):
    """The program tells an error by the text that a stub of the tests puts into it."""
    def put_in(text, part):
        mentions = repository.lines_with(text)
        # Whoever makes such an error, or writes the text somewhere else, has it in the program
        shipped = [line for path, line in mentions if config.is_product(path) and re.search(rf'["\'`][^"\'`\n]*{re.escape(text)}', line)]
        made = [match[1] + match[2] for path, line in mentions if config.is_test(path) for match in [re.search(rf'{MADE_BY}([^"\'`\n]*){re.escape(text)}([^"\'`\n]*)["\'`]', line)] if match]
        if len(shipped) != 1 or not made or not part and all(made):
            return None
        # A part of what a stub says may be a part of what a server says
        return f"it tells an error by the text \"{text[:60]}\", which a test puts into it", not all(made) and not REAL_FAILURE.search(text)

    for place in sorted(telling_lines(edit)):
        for text, _, _ in edit.texts(place):
            if re.search(r'[A-Za-z]{3}', text) and "$" not in text:
                yield Question(edit.new, place, (text.strip(),), lambda text=text.strip(), part=IS_PART_OF.search(edit.shown[place]): put_in(text, part))
