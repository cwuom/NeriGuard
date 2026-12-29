"""Tell where a test failed that looks at the source and runs the code as well: only a failure of the second kind says something about behavior."""

import re

from .worthless import GETS_SOURCE, READS, masked_like


# name = ..., with ... as name, for name in ...
BINDS = re.compile(r'\b(\w+)\s*(?::[^=\n]{1,300}+)?(?<![=!<>])=(?![=>])|\bas\s+(\w+)\s*:|\bfor\s*\(?\s*(?:va[lr]\s+|const\s+)?(\w+)\s+(?:in|of)\b')
GOES_ON = re.compile(r'\s*(?:\??\.|[)\]}]*\s*(?:\??\.)|&&|\|\||\?:)')


def statements(masked):
    """Return [(first line, last line)] of the statements in a piece of a test: brackets and chained calls may spread one over several lines."""
    found, depth, lines = [], 0, masked.split("\n")
    for number, line in enumerate(lines):
        if found and (depth > 0 or GOES_ON.match(line)):
            found[-1][1] = number
        else:
            found.append([number, number])
            depth = 0
        depth += sum(map(line.count, "([")) - sum(map(line.count, ")]"))
    return found


def of_the_source(judge, case, cases):
    """Return the names under which a test has the text of the source: values, and the helpers that read it."""
    parts = [*judge.used(case, cases), *judge.helpers(case, cases)]
    found = {name for part in parts if READS.search(part.masked) or GETS_SOURCE.search(part.masked) for name in part.names}
    pieces = [masked_like(case.path, case.body), *(part.masked for part in parts)]
    said = ["\n".join(piece.split("\n")[first:last + 1]) for piece in pieces for first, last in statements(piece)]
    while True:
        more = {name for one in said if touches(one, found) for match in BINDS.finditer(one) for name in match.groups() if name} - found
        if not more:
            return found
        found |= more


def touches(masked, names):
    return bool(READS.search(masked) or GETS_SOURCE.search(masked) or names & set(re.findall(r'\w+', masked)))


def fails_over_behavior(judge, case, cases, places):
    """Whether a test that reads the source failed at a place that has nothing to do with its text; places is [(name of a file, line)] of the failure."""
    if not judge.runs_code(case, cases):
        return False
    text = judge.about(case.path, cases)[0]
    start = text.find(case.body, sum(map(len, text.splitlines(keepends=True)[:case.line - 1])))
    lines = [line for file, line in places if file == case.path.rsplit("/", 1)[-1]]
    if start < 0 or not lines:
        return False
    # The test and what stands in front of it are looked at apart: the body of a script test is inside of the brackets of test()
    first, names = text.count("\n", 0, start) + 1, of_the_source(judge, case, cases)
    masked, body = masked_like(case.path, text), masked_like(case.path, case.body)
    at = []
    for line in lines:
        piece, number = (body, line - first) if first <= line <= first + body.count("\n") else (masked, line - 1)
        at += ["\n".join(piece.split("\n")[begin:end + 1]) for begin, end in statements(piece) if begin <= number <= end]
    return bool(at) and not any(touches(one, names) for one in at)
