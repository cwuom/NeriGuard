"""What the code of a commit declares, and which of it a test file uses: a test that uses none of it checks something else."""

from collections import defaultdict
import io
import posixpath
import re
import zipfile
import zlib

from . import rust
from .config import CODE
from .gitrepo import GitError, run_git
from .outline import SCRIPT, suffix


JVM = (".kt", ".java")
PACKAGE = re.compile(r'^[\s\ufeff]*package\s+([\w.]+)')
MODIFIERS = r'(?:(?:public|private|internal|protected|open|final|abstract|sealed|data|enum|value|inline|annotation|suspend|override|operator|infix|const|lateinit|tailrec|static|expect|actual|external|inner|fun|record|strictfp)\s+)*'
ANNOTATIONS = r'(?:@[\w.:]+(?:\([^()\n]*\))?\s+)*'
JVM_TYPE = re.compile(rf'^\s*{ANNOTATIONS}(?P<before>{MODIFIERS})(?P<kind>class|interface|object|typealias|enum|record|@interface)\s+(?P<name>\w+)')
JVM_TOP = re.compile(rf'^{ANNOTATIONS}(?P<before>{MODIFIERS})(?P<kind>fun|val|var)\s+(?:<[^>]*>\s*)?(?:[\w<>?, *.]+\.)?(?P<name>\w+)')
# Only holds values: making one of these runs no logic
VALUE = re.compile(r'\b(?:data|enum|annotation|const|record|value)\b')
SWIFT = re.compile(r'^\s*(?:(?:public|open|internal|final|fileprivate|private|indirect|nonisolated|static|mutating|override|convenience|@\w+(?:\([^)]*\))?)\s+)*(?:class|struct|enum|actor|protocol|typealias|func)\s+(\w+)')
GO = re.compile(r'^(?:func\s+(?:\([^)]*\)\s*)?|type\s+|var\s+|const\s+)(\w+)|^\t(\w+)\s+(?:=|struct\b|interface\b)')
# What git looks for; the expressions above read the lines that it returns
WANTED = r'^.{0,3}[[:space:]]*package[[:space:]]|(class|interface|object|typealias|enum|record)[[:space:]]+[A-Za-z_]|^(fun|val|var)[[:space:]]|^[^[:space:]/*].*[[:space:]](fun|val|var)[[:space:]]'
WANTED_SWIFT = r'(class|struct|enum|actor|protocol|typealias|func)[[:space:]]+[A-Za-z_]'
WANTED_GO = r'^(func|type|var|const)[[:space:]]|^	[A-Za-z_]+[[:space:]]+(=|struct|interface)'
WRITTEN_OUT = re.compile(r'(?<![\w.])((?:[a-z_]\w*+\.)+[a-z_]\w*+)\.([A-Z]\w*+)')
IMPORT = re.compile(r'^[ \t]*import\s+(?:static\s+)?([\w.`]+?)(\.\*)?(?:\s+as\s+(\w+))?[ \t\r]*+;?[ \t\r]*+$', re.MULTILINE)
SCRIPT_IMPORT = re.compile(r'\bimport\s+(?:type\s+)?([^;"\']*?)\s*from\s*["\']([^"\']+)["\']|\bimport\s*["\']([^"\']+)["\']|'
                           r'(?:\b(?:const|let|var)\s+([^=;]+?)\s*=\s*(?:await\s+)?)?\b(?:require|import)\s*\(\s*["\']([^"\']+)["\']\s*\)')
GO_IMPORT = re.compile(r'^[ \t]*(?:import\s+)?(?:(\w+|\.)\s+)?"([^"\n]+)"[ \t\r]*$', re.MULTILINE)
PYTHON_IMPORT = re.compile(r'^[ \t]*(?:from\s+([.\w]+)\s+import\s+(\([^)]*\)|[^\n#]+)|import\s+([\w., \t]+))', re.MULTILINE)
RUST_IMPORT = re.compile(r'\buse\s+(?:crate|super|self)\s*::\s*([^;]+);')
# A Rust function that is called without a value or type in front of it, and one with a path
RUST_FREE = re.compile(r'(?<![\w.:])([a-z_]\w*)\s*(?:::\s*<[^()]{0,200}?>\s*)?\(')
RUST_PATH = re.compile(r'\b([a-z_]\w*)\s*::\s*([a-z_]\w*)')
# Everybody has functions with these names, so x.get() says nothing about whose x it is
RUST_PLAIN = set("""new default clone from into try_from try_into iter iter_mut into_iter next get get_mut insert remove push push_str pop len is_empty contains contains_key clear
    extend drain append split join trim parse as_str as_ref as_mut as_bytes as_slice as_deref as_path to_string to_owned to_vec to_str into_inner into_bytes map map_err and_then ok_or
    filter find any all count sum min max first last sort sort_by entry keys values lines chars bytes read write flush seek open create close lock try_lock send recv try_recv spawn sleep
    now elapsed load store swap take replace eq ne cmp partial_cmp hash fmt drop deref index add sub mul div rem neg not call poll wait wake notify abort exit path extension exists
    metadata display arg args env status output kill id name key value error source kind message url headers body text json method request response client server handle start stop run
    state data config result build finish set reset update init save with setup main test tests mock fake""".split())
EVERYTHING = "*"


# {(folder, what is asked for, endings): (commit, {path: answer})}: going through many changes, only the files that differ are read again
READ = {}


def through_files(repository, commit, asked, endings, search):
    """Return {path: what search found} for the files with these endings; search gets the names of files, or None for all of them."""
    key = (str(repository.root), asked, tuple(endings))
    known, found = READ.get(key, (None, {}))
    changed = [path for path in repository.git("diff", "--no-renames", "--name-only", "-z", known, commit).split("\0") if path.endswith(tuple(endings))] if known else []
    if known and len(changed) < 1000:
        found = {path: said for path, said in found.items() if path not in set(changed)} if changed else found
        if changed:
            found.update(search(changed))
    else:
        found = search(None)
    READ[key] = commit, found
    return found


def grep(repository, commit, expression, endings):
    """Return [(path, line)] of the lines in files with these endings that match an extended regular expression."""
    ask = ("grep", "--threads=4", "-z", "-I")

    def search(names):
        paths = [f":(top)*{ending}" for ending in endings] if names is None else [f":(top,literal){path}" for path in names]
        found = {}
        try:
            # Ten times faster than -E on a Mac
            lines = run_git(repository.root, *ask, "-P", "-e", expression, commit, "--", *paths, nothing=1)
        except GitError:
            # This git was built without Perl's expressions, or a line is too long for them
            lines = run_git(repository.root, *ask, "-E", "-e", expression, commit, "--", *paths, nothing=1)
        for line in lines.split("\n"):
            name, separator, text = line.partition("\0")
            if separator:
                found.setdefault(name.partition(":")[2], []).append(text)
        return found

    lines = through_files(repository, commit, expression, endings, search)
    return [(path, line) for path in sorted(lines) for line in lines[path]]


def classes_in(data, inside=False):
    """Return the names of the classes in a jar, or in the jars of an aar."""
    found = set()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if name.endswith(".class") and "$" not in name:
                    found.add(name.removesuffix(".class").replace("/", "."))
                elif name.endswith(".jar") and not inside:
                    found |= classes_in(archive.read(name), inside=True)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, OSError):
        # A pointer to a file that git does not keep, or something else with this name
        pass
    return found


class Subjects:
    """The names that the code of one commit declares outside of its tests."""

    def __init__(self, repository, commit, config):
        self.repository, self.commit, self.config, self.known, self.judged, self.archived = repository, commit, config, {}, {}, None
        # {package: {name: test files that declare it for others}}; every platform may have its own version
        self.homes = defaultdict(lambda: defaultdict(set))
        self.files = {path for path in repository.tree(commit) if CODE.search(path)}
        # Code of a submodule is not in the repository; its packages mostly begin like those of the project
        self.foreign = any(name == ".gitmodules" for name in repository.tree(commit))

    def code(self, path):
        if path not in self.judged:
            self.judged[path] = not self.config.is_test(path) and not self.config.ignored(path)
        return self.judged[path]

    def of(self, language):
        if language not in self.known:
            self.known[language] = {"jvm": self.jvm, "swift": self.swift, "go": self.go, "rust": self.rust}[language]()
        return self.known[language]

    def jvm(self):
        """Return {package: {name: "interface", "value" when it only holds values, or ""}}, for the code and for what belongs to the tests."""
        package, ours, theirs = {}, defaultdict(dict), defaultdict(dict)
        lines = grep(self.repository, self.commit, WANTED, JVM)
        for path, line in lines:
            match = PACKAGE.match(line)
            if match:
                package.setdefault(path, match[1])
        for path, line in lines:
            match = JVM_TYPE.match(line) or JVM_TOP.match(line)
            if match:
                names = (ours if self.code(path) else theirs)[package.get(path, "")]
                if names is not ours[package.get(path, "")] and "private" not in match["before"]:
                    self.homes[package.get(path, "")][match["name"]].add(path)
                kind = "interface" if match["kind"] == "interface" else "value" if VALUE.search(match["before"]) or match["kind"] in ("enum", "record", "typealias") else ""
                # An interface and a function of the same name: the function has something to test
                names[match["name"]] = kind if names.get(match["name"], kind) == kind else "value" if kind and names[match["name"]] else ""
        return ours, theirs

    def swift(self):
        """Return (names in the code, names in the tests)."""
        ours, theirs = set(), set()
        for path, line in grep(self.repository, self.commit, WANTED_SWIFT, [".swift"]):
            match = SWIFT.match(line)
            if match:
                (ours if self.code(path) else theirs).add(match[1])
        return ours, theirs

    def go(self):
        """Return ({folder: names that its files declare}, the same for its tests)."""
        ours, theirs = defaultdict(set), defaultdict(set)
        for path, line in grep(self.repository, self.commit, WANTED_GO, [".go"]):
            match = GO.match(line)
            if match:
                (ours if self.code(path) else theirs)[posixpath.dirname(path)].add(match[1] or match[2])
        return ours, theirs

    def rust(self):
        """Return ({name: "interface", or "" for what has code of its own}, {name: files whose tests declare it})."""
        def search(names):
            there = [path for path in self.files if path.endswith(".rs")] if names is None else [path for path in names if path in self.files]
            self.repository.load([(self.commit, path) for path in there])
            return {path: [rust.declared(self.repository.read(self.commit, half) or "") for half in dict.fromkeys((path, rust.tests_of(path) if self.code(path) else path))] for path in there}

        ours, theirs = {}, defaultdict(set)
        for path, halves in through_files(self.repository, self.commit, f"rust {self.config.digest}", [".rs"], search).items():
            if self.code(path):
                for name, kind in halves[0].items():
                    ours[name] = kind if ours.get(name, kind) == kind else ""
                path = rust.tests_of(path)
            for name in halves[-1]:
                theirs[name].add(path)
        return ours, theirs

    def visible(self, path, text):
        """Return {name that this test file can use: "interface", "value" or ""}; the name EVERYTHING says that nobody can tell."""
        ending = suffix(path)
        if ending in JVM:
            return self.visible_jvm(text)
        if ending == ".py":
            return self.visible_python(path, text)
        if ending in SCRIPT:
            return self.visible_script(path, text)
        if ending == ".go":
            return self.visible_go(path, text)
        if ending == ".rs":
            return self.visible_rust(text)
        return dict.fromkeys(self.of("swift")[0], "") if ending == ".swift" else {EVERYTHING: ""}

    def shared(self, path, text):
        """Return the names that this test file may take from other test files: helpers, fixtures and base classes."""
        ending = suffix(path)
        if ending in JVM:
            theirs = self.of("jvm")[1]
            package = next((match[1] for match in map(PACKAGE.match, text.splitlines()) if match), "")
            found = set(theirs.get(package, {}))
            for name, star, alias in IMPORT.findall(text):
                owner, _, last = name.replace("`", "").rpartition(".")
                if star:
                    found |= set(theirs.get(name, {}))
                elif last in theirs.get(owner, {}) or any(last in names for names in [theirs.get(owner.rpartition(".")[0], {})]):
                    found.add(alias or last)
            return found
        if ending == ".py":
            return {one.split(" as ")[-1].strip() for source, names, _ in PYTHON_IMPORT.findall(text) if source for one in re.split(r'[,\n]', names.strip("() \n"))
                    if False in (self.module(source.lstrip(".")), self.module(f"{source}.{one.split(' as ')[0].strip()}".lstrip(".")))}
        if ending == ".rs":
            return {name for name, homes in self.of("rust")[1].items() if homes - {path}} - set(rust.declared(text)) - self.unsaid(text)
        if ending in SCRIPT:
            return {name for names, source, bare, required, asked in SCRIPT_IMPORT.findall(text) if (source or required and asked or "").startswith(".") and not self.script_file(path, source or asked)
                    for name in re.findall(r'[\w$]+', names or required)}
        # Tests of the same Go package or the same Swift target see each other
        return set(self.of("go")[1].get(posixpath.dirname(path), ())) if ending == ".go" else set(self.of("swift")[1]) if ending == ".swift" else set()

    def bundled(self, text):
        """Return the names that a Kotlin or Java test imports from a library that the project keeps as a file, like app/libs/decoder.aar."""
        if self.archived is None:
            self.archived = set()
            for path in self.repository.tree(self.commit):
                if re.search(r'(?:^|/)libs/[^/]*\.[aj]ar$', path) and self.code(path):
                    self.archived |= classes_in(run_git(self.repository.root, "cat-file", "blob", f"{self.commit}:{path}", text=False))
        return {alias or name.rpartition(".")[2] for name, star, alias in IMPORT.findall(text) if name in self.archived and not star}

    def lenders(self, text):
        """Return {name: test files} for the declarations of other test files that a Kotlin or Java test can use."""
        self.of("jvm")
        package = next((match[1] for match in map(PACKAGE.match, text.splitlines()) if match), "")
        found = dict(self.homes.get(package, {}))
        for name, star, alias in IMPORT.findall(text):
            owner, _, last = name.replace("`", "").rpartition(".")
            outer, _, holder = owner.rpartition(".")
            home = self.homes.get(owner, {}).get(last) or self.homes.get(outer, {}).get(holder)
            if star:
                found.update(self.homes.get(name, {}))
            elif home and not alias:
                found[last] = home
        # Written out in the code, a name needs no import
        for owner, name in WRITTEN_OUT.findall(text):
            if home := self.homes.get(owner, {}).get(name):
                found[name] = home
        return found

    def visible_jvm(self, text):
        ours, _ = self.of("jvm")
        package = next((match[1] for match in map(PACKAGE.match, text.splitlines()) if match), "")
        found, roots = dict(ours.get(package, {})), {".".join(name.split(".")[:2]) for name in ours if "." in name}
        for name, star, alias in IMPORT.findall(text):
            parts = name.replace("`", "").split(".")
            if star and name in ours:
                found.update(ours[name])
                continue
            for length in range(len(parts) - 1 + bool(star), 0, -1):
                owner, first = ".".join(parts[:length]), parts[length] if length < len(parts) else None
                if first in ours.get(owner, {}):
                    if star:
                        found[EVERYTHING] = ""
                    # A member of an object may well be a function
                    found[alias or parts[-1]] = ours[owner][first] if length == len(parts) - 1 else ""
                    break
            else:
                if self.foreign and ".".join(parts[:2]) in roots and not any(parts[-1] in names for names in self.of("jvm")[1].values()):
                    found[alias or parts[-1]] = ""
        for owner, names in ours.items():
            if owner and owner in text:
                found.update((name, value) for name, value in names.items() if f"{owner}.{name}" in text)
        return found

    def module(self, name, folder=""):
        """Return whether a dotted Python name belongs to a file of the code, None when the repository has no such file."""
        inside = name.replace(".", "/")
        near = [path for path in self.files if path.endswith(".py") and (path.removesuffix("/__init__.py").removesuffix(".py") == inside
                or path.removesuffix("/__init__.py").removesuffix(".py").endswith("/" + inside))]
        return any(map(self.code, near)) if near else None

    def visible_python(self, path, text):
        found = {}
        for source, names, plain in PYTHON_IMPORT.findall(text):
            if source:
                bare = source.lstrip(".")
                bound = [one.split(" as ") for one in re.split(r'[,\n]', names.strip("() \n")) if one.strip() and not one.strip().startswith("#")]
                for one in bound:
                    if source.startswith(".") and not bare or self.module(bare) or self.module(f"{bare}.{one[0].strip()}"):
                        found[EVERYTHING if one[0].strip() == "*" else one[-1].strip()] = ""
            for one in plain.split(","):
                name, _, alias = one.strip().partition(" as ")
                if name and (self.module(name.strip()) or self.module(name.strip().split(".")[0])):
                    found[(alias or name.split(".")[0]).strip()] = ""
        return found

    def visible_script(self, path, text):
        found = {}
        for names, source, bare, required, asked in SCRIPT_IMPORT.findall(text):
            source, names = source or bare or asked, names or required
            if not self.script_file(path, source):
                if re.match(r'[@~#]/|#\w', source):
                    # An alias of the project that leads to a file nobody can name from here
                    found[EVERYTHING] = ""
                continue
            bound = re.findall(r'(?<![\w$])[\w$]++(?=\s*+(?:[,}]|$))', re.sub(r'\b(?:type|default)\b', " ", names)) if names else []
            found.update(dict.fromkeys(bound or [EVERYTHING], ""))
        return found

    def script_file(self, path, source):
        """Whether an import of a script leads to a file of the code. A name with an alias in front is searched by its end."""
        near = source.startswith(".")
        inside = posixpath.normpath(posixpath.join(posixpath.dirname(path), source)) if near else re.sub(r'^(?:[@~#]/?|src/)', "", source)
        inside = re.sub(r'\.(?:[cm]?[jt]sx?|vue|svelte)$', "", inside)
        for name in self.files:
            stem = re.sub(r'(?:/index)?\.\w+$', "", name)
            if (stem == inside if near else "/" in inside and stem.endswith("/" + inside) or source[:1] in "@~#" and stem.endswith("/" + inside)) and self.code(name):
                return True
        # Resources and data of the project
        return near and any(name.startswith(inside) and not self.config.is_test(name) for name in self.repository.tree(self.commit))

    def unsaid(self, text):
        """Return the everyday names of functions that a Rust source only asks of some value, and not of something that has to be the project's."""
        masked, ours = rust.mask(text), self.of("rust")[0]
        said = set(RUST_FREE.findall(masked)) | {name for owner, name in RUST_PATH.findall(masked) if owner in ("crate", "super", "self") or owner in ours and owner not in RUST_PLAIN}
        return RUST_PLAIN - said

    def visible_rust(self, text):
        ours, theirs = self.of("rust")
        found = dict(ours)
        for name in {*rust.declared(text), *self.unsaid(text)}:
            found.pop(name, None)
        for names in RUST_IMPORT.findall(rust.mask(text)):
            # The variants of an enum
            if re.search(r'\b[A-Z]\w*\s*::\s*(?:\*|\{[^{}]*\*)', names):
                found[EVERYTHING] = ""
            found.update((name, ours.get(name, "")) for name in re.findall(r'\b(\w++)\s*+(?=[,}]|$)', names) if name not in theirs and name not in ("self", "_"))
        return found

    def visible_go(self, path, text):
        folders = self.of("go")[0]
        found = dict.fromkeys(folders.get(posixpath.dirname(path), ()), "")
        for alias, name in GO_IMPORT.findall(text):
            if any(folder and (name == folder or name.endswith("/" + folder)) for folder in folders):
                found[alias if alias not in ("", "_") else name.rsplit("/", 1)[-1]] = ""
        return found
