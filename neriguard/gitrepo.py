"""Read two commits of a repository through git objects. Nothing of the compared commits is checked out or run."""

import re
import subprocess


# Text that some rule reads; everything else is only known by its name
READ = re.compile(r'\.(?:kts?|java|swift|cpp|cc|cxx|c|h|hpp|m|mm|go|rs|py|[cm]?[jt]sx?|vue|svelte|rb|php|cs|scala|dart|xml|json|ya?ml|toml|gradle|properties|cfg|ini|sh|bash|mk|snap|ambr)$|'
                  r'(?:^|/)(?:Makefile|GNUmakefile|Justfile|justfile|\.coveragerc|\.eslintrc|\.eslintignore|\.nycrc|tox\.ini)$')
LARGEST = 5_000_000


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


class Repository:
    """The changes between two commits, and the text of any file in either."""

    def __init__(self, root, base, head, more=lambda path: False):
        """more tells which files to read besides the known kinds of text."""
        self.root, self.base, self.head, self.more = root, commit_of(root, base), commit_of(root, head), more
        self.cache, self.trees = {}, {}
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
        output = run_git(self.root, "cat-file", "--batch", text=False, input="".join(f"{commit}:{path}\n" for commit, path in wanted).encode())
        position = 0
        for key in wanted:
            end = output.index(b"\n", position)
            header = output[position:end].rsplit(b" ", 2)
            position = end + 1
            if header[-1] == b"missing" or header[-2:-1] != [b"blob"]:
                self.cache[key] = None
                if header[-1].isdigit():
                    position += int(header[-1]) + 1
                continue
            size = int(header[-1])
            # Some editors put a byte order mark in front, which no parser wants to see
            self.cache[key] = output[position:position + size].decode("utf-8", "replace").removeprefix("\ufeff") if size <= LARGEST else None
            position += size + 1

    def read(self, commit, path):
        """Return the text of a file in a commit, or None when it is not there."""
        if path is None:
            return None
        self.load([(commit, path)])
        return self.cache[(commit, path)]

    def before(self, path):
        return self.read(self.base, path)

    def after(self, path):
        return self.read(self.head, path)

    def tree(self, commit):
        """Return the names of all files of a commit."""
        if commit not in self.trees:
            self.trees[commit] = [name for name in self.git("ls-tree", "-r", "--full-tree", "--name-only", "-z", commit).split("\0") if name]
        return self.trees[commit]

    def matching(self, commit, wanted):
        """Return {path: text} of the files whose name passes the test wanted."""
        names = [name for name in self.tree(commit) if wanted(name)]
        self.load([(commit, name) for name in names])
        return {name: self.cache[(commit, name)] or "" for name in names}

    def lines_with(self, *words):
        """Return [(path, line)] of the new commit that contain one of these words."""
        # One expression for all words: git goes through a file once per pattern
        expression = r"(^|[^[:alnum:]_])(" + "|".join(re.sub(r'([][\\.^$*+?(){}|])', r'\\\1', word) for word in sorted(words)) + r")($|[^[:alnum:]_])"
        found = []
        for line in run_git(self.root, "grep", "-zE", "-I", "-e", expression, self.head, nothing=1).splitlines():
            name, separator, text = line.partition("\0")
            if separator:
                found.append((name.partition(":")[2], text))
        return found
