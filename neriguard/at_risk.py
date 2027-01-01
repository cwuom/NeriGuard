"""List new code that deletes data or writes over a file in place while no test of the change looks at it.

Most lost data comes from such a line that is right in the normal case: the copy was not finished, the list was empty because it could not be read,
the file belonged to another program, or the process ended in the middle of the write. Nothing in the text tells these lines from harmless ones,
so they are only listed: they are the few places of a change that a person should read.
"""

from collections import Counter
import re

from . import rust
from .edits import masked_source
from .findings import Finding
from .language import suffix

# A file is asked for by a call as well; Request.Builder().url(link).delete() deletes none
FILE = r'(?:\b(?:\w*(?:[fF]ile|[dD]ir|[dD]irectory|[pP]ath)|resolve|resolveSibling)\([^()]*(?:\([^()]*\)[^()]*)*\)|\w)'
GONE = {
    ".kt": rf'\.deleteRecursively\(|\bdeleteDocument\(|{FILE}(?:\?|!!)?\.delete\(\)|[rR]esolver\.delete\(|\.deleteIfExists\(|\bFiles\.delete\(',
    ".swift": r'\.(?:removeItem|trashItem)\(',
    ".rs": r'\bremove_(?:file|dir|dir_all)\(',
    ".py": r'\bshutil\.rmtree\(|\bos\.(?:remove|unlink|rmdir|removedirs)\(|\.unlink\(',
    ".js": r'\b(?:rm|rmSync|rmdir|rmdirSync|unlink|unlinkSync)\(',
    ".go": r'\bos\.Remove(?:All)?\(',
}
# These empty the old file first and then write, so whoever stops in between has neither
OVER = {
    ".kt": r'\.writeText\(|\.writeBytes\(|\bFiles\.write(?:String)?\(',
    ".swift": r'\.write\((?=to(?:File)?:(?!.*\batomic(?!ally:\s*false\b)))',
    ".rs": r'\bfs::write\(',
    ".py": r'\.write_(?:text|bytes)\(',
    ".js": r'\bwriteFile(?:Sync)?\(',
    ".go": r'\bos\.WriteFile\(',
}
# In small letters only where a text begins: a message may well say what it could not delete from
ROWS = r'''\b(?:DELETE\s+FROM|DROP\s+TABLE|TRUNCATE\s+TABLE)\b|(?:(?<=["'`])|(?m:^))[ \t]*(?:delete\s+from|drop\s+table|truncate\s+table)\b'''
ALIKE = {".java": ".kt", **dict.fromkeys((".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".vue", ".svelte"), ".js")}
CALLS = {kind: re.compile(rf'(?P<rows>{ROWS})|{GONE[kind]}|{OVER[kind]}') for kind in GONE}
CALLS.update({kind: CALLS[like] for kind, like in ALIKE.items()})
COMMENT = ("//", "*", "/*", "#", "--")


def places(path, text):
    """Return [(number, line)] of the code that deletes or overwrites; words in comments and texts do not count, SQL only stands in texts."""
    # A renamed file may have had an ending that nothing here reads
    pattern = CALLS.get(suffix(path))
    if not pattern or not text or not pattern.search(text):
        return []
    masked = masked_source(path, text)
    found = {}
    for match in pattern.finditer(text):
        line = text[text.rfind("\n", 0, match.start()) + 1:].split("\n", 1)[0].strip()
        if not line.startswith(COMMENT) if match["rows"] else masked[match.start():match.end()] == match[0]:
            found[text.count("\n", 0, match.start()) + 1] = line
    return list(found.items())


def at_risk(repository, config):
    changed = [(old, new) for old, new in repository.changes if suffix(new or old or "") in CALLS and config.is_product(new or old)]
    # A line that only moved is not new
    before = Counter(line for old, _ in changed if old for _, line in places(old, repository.before(old)))
    found = []
    for _, new in changed:
        for number, line in places(new, repository.after(new)) if new else ():
            if before[line]:
                before[line] -= 1
            else:
                found.append((new, number, line))
    if not found:
        return []
    tests = [new for _, new in repository.changes if new and config.is_test(new)]
    said = set(re.findall(r'\w+', " ".join(repository.after(path) or "" for path in tests)))
    return [Finding("data-at-risk", path, number, line[:160], False) for path, number, line in found if not covered(path, tests, said)]


def covered(path, tests, said):
    """Whether a test of this change names the file or stands in it."""
    return rust.tests_of(path) in tests or path.rpartition("/")[2].rpartition(".")[0] in said
