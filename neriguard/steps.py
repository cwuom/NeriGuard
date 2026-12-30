"""Take a workflow apart into its jobs, their steps and the lanes of a matrix, and tell which steps were there before a change."""

from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property
import re

from .workflows import checks_run


CONDITION = re.compile(r'^(\s*(?:- )?)if:\s*(.*)')
# run: > makes one command of the lines below it
FOLDED_RUN = re.compile(r'^(\s*(?:- )?)run:\s*>[+-]?\d?\s*$')
QUOTED_RUN = re.compile(r'^(\s*(?:- )?run:\s*)(["\'])(.*)\2\s*$')
KEY = re.compile(r'(\s*)([\w.-]+):(?:\s|$)')
STEP_NAME = re.compile(r'\s*(?:-\s+)?name:\s*+(\S(?:.*\S)?)\s*$')
# The first line of a step that says no more than that its commands follow
UNNAMED = re.compile(r'run:\s*[|>][+-]?\d?$')
# Commands that many steps begin with
COMMON_START = re.compile(r'\s*(?:(?:set|cd|export|echo|source|\.)\s|\w+=)')
# The runs of a matrix that are written out one by one
INCLUDED = re.compile(r'\s*include:\s*(?:#.*)?$')


def folded(text):
    """Return a workflow with every if: and folded command on one line, also when it goes on below; the other lines keep their place."""
    lines, start, column = text.splitlines(), None, 0
    for number, line in enumerate(lines):
        condition, run = CONDITION.match(line), FOLDED_RUN.match(line)
        if condition or run:
            start, column = number, len((condition or run)[1])
            lines[number] = condition[1] + "if: " + re.sub(r'^[>|][+-]?\s*$', "", condition[2]) if condition else run[1] + "run:"
        elif start is not None and line.strip():
            if len(line) - len(line.lstrip()) > column:
                lines[start] += " " + line.strip()
                lines[number] = ""
            else:
                start = None
    # A # inside of quotes that belong to YAML begins a comment for the shell
    return "\n".join(QUOTED_RUN.sub(r'\1\3', line) for line in lines)


def sections(text):
    """Return [(name, line numbers, whether it is a step)] for the steps and jobs of a workflow, each line in the innermost one.

    A step without a name is called by its first line, a job without one by its key.
    """
    lines, found, titled, job = text.splitlines(), [("", [], False)], False, ""
    # Most steps without a name begin with "run: |", so the first command tells them apart
    # Indentation of the key `steps:`, and of the dash in front of each step below it
    steps, dash = None, None
    for number, line in enumerate(lines):
        indent = len(line) - len(line.lstrip())
        if line.strip() and not line.lstrip().startswith("#"):
            key, item = KEY.match(line), line.lstrip().startswith("- ")
            if steps is not None and (indent < steps or indent == steps and not item):
                steps = dash = None
                if indent > 2:
                    # Whatever follows the steps belongs to the job again
                    found.append((job, [], False))
            if steps is not None and item and dash in (None, indent):
                dash, titled = indent, False
                found.append((" ".join(line.split()).removeprefix("- "), [], True))
            elif steps is None and key and key[2] == "steps":
                steps = indent
            elif steps is None and key and indent == 2 and not line[key.end():].strip():
                titled, job = False, key[2]
                found.append((job, [], False))
            named = STEP_NAME.match(line)
            if named and dash is None and item:
                # A list of named things outside of a workflow
                found.append((named[1], [], True))
            elif named and not titled and (dash is None or indent == dash + 2 * (not item)):
                # The name of the step itself, not one of its inputs
                found[-1], titled = (named[1], *found[-1][1:]), True
            elif UNNAMED.search(found[-1][0]) and not UNNAMED.search(line.rstrip()) and not COMMON_START.match(line):
                found[-1] = (f"{found[-1][0]} {line.strip()}", *found[-1][1:])
        found[-1][1].append(number)
    return found


@dataclass
class Part:
    """A step of a workflow, or everything else of a job."""
    name: str
    job: str
    step: bool
    # {line number: line with single spaces}
    lines: dict
    checks: set
    # The version before the change, whose lines are nothing new, and whether a problem in this part can weaken something that was there
    old: "Part | None" = None
    decide: bool = True
    # The same lines as they stand in the file: their indentation says which of them are one command
    source: dict = field(default_factory=dict)

    @property
    def raw(self):
        return "\n".join(self.source.values())

    @cached_property
    def known(self):
        return Counter(self.old.lines.values() if self.old else ())

    def like(self, other):
        """How much of two parts is the same, from 0 to 1."""
        ours, others = (Counter(filter(None, one.lines.values())) for one in (self, other))
        return 2 * (ours & others).total() / max(1, ours.total() + others.total())


def lanes(source):
    """Return [({line number: its key}, {key: value})] for every lane that a job lists below include:."""
    found, above, column, key = [], None, None, ""
    for number, line in source.items():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent, item = len(line) - len(line.lstrip()), line.lstrip().startswith("- ")
        if column is not None and (indent < column or indent == column and not item):
            column = None
        if column is None and above is not None and item and indent >= above:
            column = indent
        above = indent if INCLUDED.match(line) else None
        if column is not None:
            if indent == column:
                found.append(({}, {}))
            named = KEY.match(line.replace("- ", "  ", 1) if indent == column else line)
            if named and len(named[1]) == column + 2:
                key, line = named[2], line[line.index(":") + 1:]
            found[-1][0][number] = key
            found[-1][1][key] = f"{found[-1][1].get(key, '')} {line.strip()}".strip()
    return found


def parts_of(text, checks):
    """Return the steps of a workflow and, for each job, one part with whatever is not in a step."""
    lines, found, jobs = text.splitlines(), [], {}
    job = ""
    for name, numbers, step in sections(text):
        job = job if step else name
        source = {number: lines[number] for number in numbers}
        shown = {number: " ".join(line.split()) for number, line in source.items()}
        ran = checks_run("\n".join(source.values()), checks)
        if job not in jobs:
            jobs[job] = Part(job, job, False, {}, set())
            found.append(jobs[job])
        if step:
            found.append(Part(name, job, True, shown, ran, source=source))
        else:
            jobs[job].lines.update(shown)
            jobs[job].source.update(source)
        # What runs in its steps runs in the job
        jobs[job].checks |= ran
    return found


def compared(before, after, checks):
    """Return the parts of the old workflow and those of the new one, each with its old version.

    A step that is new as a whole cannot weaken an existing check, unless it took one over: from a step that is gone or was edited.
    """
    was, now = parts_of(before, checks), parts_of(after, checks)
    jobs = {part.name: part for part in now if not part.step}
    for name, part in jobs.items():
        part.old = next((other for other in was if not other.step and other.name == name), None)
    pairs = [(other.name == part.name, other.job == part.job, other.like(part), number, place) for number, other in enumerate(was) if other.step
             for place, part in enumerate(now) if part.step and (other.name == part.name or other.checks & part.checks or other.like(part) >= 0.5)]
    taken = set()
    for *_, number, place in sorted(pairs, key=lambda pair: (*(-one for one in pair[:3]), *pair[3:])):
        if number not in taken and now[place].old is None:
            taken.add(number)
            now[place].old = was[number]
    # A job with another name is the one that its steps come from
    named = {id(part.old) for part in jobs.values()}
    for part in jobs.values():
        origins = Counter(step.old.job for step in now if step.step and step.job == part.name and step.old) if part.old is None else ()
        part.old = part.old or next((other for name in sorted(origins, key=origins.get, reverse=True) for other in was
                                     if not other.step and other.name == name and id(other) not in named), None)
        named.add(id(part.old))
    kept = {id(part.old): part for part in now if part.old}
    left = set()
    for other in was:
        part = kept.get(id(other)) if other.step else None
        same = set(part.lines.values()) if part else set()
        left |= {check for line in other.lines.values() if line not in same for check in checks_run(line, checks)} if other.step else set()
    for part in now:
        part.decide = part.old is not None or bool(part.checks & left)
    return was, now
