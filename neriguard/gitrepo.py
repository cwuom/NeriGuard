"""Read two commits of a repository through git objects. Nothing of the compared commits is checked out or run."""

from contextlib import suppress
import re
import subprocess
from subprocess import Popen
import weakref

from . import rust


# Text that some rule reads; everything else is only known by its name
READ = re.compile(r'\.(?:kts?|java|swift|cpp|cc|cxx|c|h|hpp|m|mm|go|rs|py|[cm]?[jt]sx?|vue|svelte|rb|php|cs|scala|dart|xml|json|ya?ml|toml|gradle|properties|cfg|ini|sh|bash|mk|snap|ambr)$|'
                  r'(?:^|/)(?:Makefile|GNUmakefile|Justfile|justfile|\.coveragerc|\.eslintrc|\.eslintignore|\.nycrc|tox\.ini)$')
LARGEST = 5_000_000
# So many files are asked for at once; for fewer it is faster to ask a git process that stays
MANY = 20


class GitError(RuntimeError):
    pass


def run_git(root, *arguments, text=True, nothing=0, **options):
    """Return what git prints. nothing is the exit code that only says that there is no result; 1 for git grep."""
    done = subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, **options)
    if done.returncode not in (0, nothing):
        raise GitError(f"git {arguments[0]}: {done.stderr.decode('utf-8', 'replace').strip()[:400]}")
    return done.stdout.decode("utf-8", "replace") if text else done.stdout


def commit_of(root, name):
    """Return the full id of a commit; a name that starts with a dash is not taken for an option."""
    return run_git(root, "rev-parse", "--verify", "--end-of-options", f"{name}^{{commit}}").strip()


def merge_base(root, base, head):
    return run_git(root, "merge-base", commit_of(root, base), commit_of(root, head)).strip()


def answer(line):
    """Return (whether git found a file, its size or None) for a line of git cat-file --batch."""
    said = line.rsplit(b" ", 2)
    return said[-2:-1] == [b"blob"], int(said[-1]) if said[-1].isdigit() else None


def readable(data):
    # Some editors put a byte order mark in front, which no parser wants to see
    return data.decode("utf-8", "replace").removeprefix("\ufeff")


class Reader:
    """A git process that gives out one file after the other. The rules often ask for a single file, and starting git takes longer than reading it."""

    RUNNING = weakref.WeakSet()

    def __init__(self, root):
        self.root, self.process, self.finish = root, None, None

    def start(self):
        self.process = Popen(["git", "-C", str(self.root), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.finish = weakref.finalize(self, Reader.end, self.process)
        Reader.RUNNING.add(self)

    @staticmethod
    def end(process):
        # git ends by itself when nobody can ask any more
        with suppress(OSError):
            process.stdin.close()
        process.stdout.close()
        process.wait()

    @staticmethod
    def end_all():
        """End every git process; the next question starts a new one. On Windows nobody can delete a folder in which a process runs."""
        for reader in list(Reader.RUNNING):
            reader.finish()
            reader.process = None
        Reader.RUNNING.clear()

    def file(self, commit, path):
        if not self.process:
            self.start()
        try:
            self.process.stdin.write(f"{commit}:{path}\n".encode())
            self.process.stdin.flush()
        except OSError as problem:
            raise GitError(f"git cat-file: {problem}") from problem
        line = self.process.stdout.readline()
        if not line.endswith(b"\n"):
            raise GitError("git cat-file ended early")
        is_file, size = answer(line[:-1])
        if size is None:
            return None
        data = self.process.stdout.read(size + 1)
        if len(data) != size + 1:
            raise GitError("git cat-file ended early")
        return readable(data[:-1]) if is_file and size <= LARGEST else None


class Repository:
    """The changes between two commits, and the text of any file in either."""

    def __init__(self, root, base, head, more=lambda path: False, mixed=lambda path: False):
        """more tells which files to read besides the known kinds of text, and mixed which ones to give out as two, because their tests stand in them (see rust.py)."""
        self.root, self.base, self.head, self.more, self.mixed = root, commit_of(root, base), commit_of(root, head), more, mixed
        self.cache, self.trees, self.known, self.split, self.mentions, self.places, self.reader = {}, {}, {}, {}, {}, {}, None
        raw = self.git("diff", "--no-ext-diff", "--no-textconv", "--name-status", "-M", "-z", self.base, self.head).split("\0")
        # (path before, path after); one of them is None for an added or deleted file
        self.changes, index = [], 0
        while index < len(raw) and raw[index]:
            status = raw[index][0]
            if status in "RC":
                old, new = raw[index + 1], raw[index + 2]
                index += 3
            else:
                old = new = raw[index + 1]
                index += 2
            self.changes.append((None if status in "AC" else old, None if status == "D" else new))
        self.load([(commit, path) for change in self.changes for commit, path in zip((self.base, self.head), change) if path and self.readable(path)])
        # The changes of whole files; the rules mostly want the ones of the code and of the tests in them
        self.files = self.changes
        self.changes = [part for change in self.files for part in self.taken_apart(change)]

    def git(self, *arguments):
        return run_git(self.root, *arguments)

    def readable(self, path):
        return READ.search(path) is not None or self.more(path)

    def load(self, wanted):
        """Read many files with one git process."""
        wanted = [key for key in dict.fromkeys(wanted) if key not in self.cache]
        if not wanted:
            return
        # Requests are separated by lines: a file name with a line break would shift everything after it
        if any("\n" in path for _, path in wanted):
            raise GitError("a changed file has a line break in its name")
        if len(wanted) < MANY:
            self.reader = self.reader or Reader(self.root)
            self.cache.update((key, self.reader.file(*key)) for key in wanted)
            return
        output = run_git(self.root, "cat-file", "--batch", text=False, input="".join(f"{commit}:{path}\n" for commit, path in wanted).encode())
        position = 0
        for key in wanted:
            end = output.index(b"\n", position)
            is_file, size = answer(output[position:end])
            position = end + 1
            self.cache[key] = readable(output[position:position + size]) if is_file and size <= LARGEST else None
            position += size + 1 if size is not None else 0

    def read(self, commit, path):
        """Return the text of a file in a commit, or None when it is not there."""
        if path is None:
            return None
        file = rust.file_of(path)
        self.load([(commit, file)])
        text = self.cache[(commit, file)]
        return text if text is None or not self.mixed(file) else self.halves(commit, file)[path != file]

    def whole(self, commit, path):
        """Return the text of a file as it stands there, also when it is given out as two."""
        self.load([(commit, path)] if path else [])
        return self.cache[(commit, path)] if path else None

    def halves(self, commit, path):
        """Return (what ships, what only tests it) of a file that may hold both."""
        key = (commit, path)
        if key not in self.split:
            text = self.cache[key]
            self.split[key] = (rust.blank(text, " "), text) if self.for_tests(commit, path) else rust.split(text)
        return self.split[key]

    def for_tests(self, commit, path, depth=0):
        """Whether the file that declares a module only does so for the tests."""
        files, name = rust.parents(path)
        files = [one for one in files if one != path and one in self.names(commit)]
        self.load([(commit, one) for one in files])
        declared = [(one, rust.modules(self.cache[(commit, one)] or "").get(name)) for one in files]
        return any(said is not None and (any(map(rust.only_tests, said)) or depth < 5 and self.for_tests(commit, one, depth + 1)) for one, said in declared)

    def parts(self, commit, path):
        """Return [(name, lines)] of the code and of the tests in a file; a part that says nothing has no name."""
        if path is None or not self.mixed(path):
            return [(None, []), (path, [])]
        self.load([(commit, path)])
        if self.cache[(commit, path)] is None:
            return [(path, []), (None, [])]
        lines = [rust.written(half) for half in self.halves(commit, path)]
        return [(name if said else None, said) for name, said in zip((path, rust.tests_of(path)), lines)]

    def taken_apart(self, change):
        """Return the changes that a changed file stands for: one of the code, one of the tests in it, or both."""
        if not any(path and self.mixed(path) for path in change):
            return [change]
        sides = zip(self.parts(self.base, change[0]), self.parts(self.head, change[1]))
        return [(old, new) for (old, before), (new, after) in sides if old != new or before != after]

    def before(self, path):
        return self.read(self.base, path)

    def after(self, path):
        return self.read(self.head, path)

    def tree(self, commit):
        """Return the names of all files of a commit."""
        if commit not in self.trees:
            self.trees[commit] = [name for name in self.git("ls-tree", "-r", "--full-tree", "--name-only", "-z", commit).split("\0") if name]
        return self.trees[commit]

    def names(self, commit):
        """Return the same as a set."""
        if commit not in self.known:
            self.known[commit] = set(self.tree(commit))
        return self.known[commit]

    def matching(self, commit, wanted):
        """Return {path: text} of the files whose name passes the test wanted."""
        names = [name for name in self.tree(commit) if wanted(name)]
        self.load([(commit, name) for name in names])
        return {name: self.cache[(commit, name)] or "" for name in names}

    def sources_with_tests(self, commit):
        """Return the names under which this commit has tests inside of other files."""
        names = [name for name in self.tree(commit) if self.mixed(name)]
        self.load([(commit, name) for name in names])
        return [rust.tests_of(name) for name in names if self.cache[(commit, name)] and self.halves(commit, name)[1].strip()]

    def called(self, last):
        """Return the paths of the new commit whose last part is this."""
        if not self.places:
            for path in self.tree(self.head):
                self.places.setdefault(path.rpartition("/")[2], []).append(path)
        return self.places.get(last, [])

    def lines_with(self, *words):
        """Return [(path, line)] of the new commit that contain one of these words."""
        if len(words) > 1:
            return self.search(words)
        self.look_up(words)
        return self.mentions[words[0]]

    def look_up(self, words):
        """Find many words in one go. git reads the whole commit each time, so whoever has a list should not ask for one after the other."""
        words = sorted({word for word in words if word and word not in self.mentions})
        for some in (words[start:start + 200] for start in range(0, len(words), 200)):
            self.mentions.update((word, []) for word in some)
            names = {word for word in some if re.fullmatch(r'\w+', word, re.ASCII)}
            others = [(word, re.compile(rf'(?<!\w){re.escape(word)}(?!\w)', re.ASCII)) for word in some if word not in names]
            for path, line in self.search(some):
                for word in {*(names & set(re.findall(r'\w+', line, re.ASCII))), *(word for word, pattern in others if word in line and pattern.search(line))}:
                    self.mentions[word].append((path, line))

    def search(self, words):
        words = sorted(words)
        found = {}
        # Perl's expressions have a largest size, and without them a long list takes minutes
        for start in range(0, len(words), 200):
            found.update(((path, number), text) for path, number, text in self.lines(words[start:start + 200]))
        found = [(*place, text) for place, text in (sorted(found.items()) if len(words) > 200 else found.items())]
        mixed = {path for path, _, _ in found if self.mixed(path)}
        self.load([(self.head, path) for path in mixed])
        # A line that only the tests have is blank in the code
        shipped = {path: self.halves(self.head, path)[0].split("\n") for path in mixed if self.cache[(self.head, path)]}
        return [(rust.tests_of(path) if path in shipped and not shipped[path][number - 1].strip() else path, text) for path, number, text in found]

    def lines(self, words):
        """Return [(path, line number, line)] of the new commit for one search."""
        # One expression for all words: git goes through a file once per pattern
        expression = "|".join(re.sub(r'([][\\.^$*+?(){}|])', r'\\\1', word) for word in words)
        try:
            # A hundred times faster for a long list
            lines = run_git(self.root, "grep", "-nzP", "-I", "-e", f"(?<![A-Za-z0-9_])(?:{expression})(?![A-Za-z0-9_])", self.head, nothing=1)
        except GitError:
            # This git was built without Perl's expressions
            lines = run_git(self.root, "grep", "-nzE", "-I", "-e", f"(^|[^[:alnum:]_])({expression})($|[^[:alnum:]_])", self.head, nothing=1)
        found = []
        for line in lines.splitlines():
            name, _, rest = line.partition("\0")
            number, separator, text = rest.partition("\0")
            if separator:
                found.append((name.partition(":")[2], int(number), text))
        return found
