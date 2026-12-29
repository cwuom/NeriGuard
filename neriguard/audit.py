"""Look through every test of one commit for those that check nothing. Unlike the static check, this does not need a change."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import multiprocessing

from .case import SOMETIMES
from .check import settings_at
from .findings import Finding
from .gitrepo import Reader, Repository
from .rust import file_of
from .testsuite import SOURCES, cases
from .worthless import JVM, Judge


# {settings of a process: Judge}: a process looks at many files, and what the code declares is the same for all of them
JUDGES = {}


def judge_of(root, commit, config):
    key = (str(root), commit, config.digest)
    if key not in JUDGES:
        JUDGES[key] = Judge(Repository(root, commit, commit, mixed=config.mixed), commit, config)
    return JUDGES[key]


def look_at(job):
    """Return (number of tests, [Finding]) of some test files."""
    root, commit, config, paths = job
    judge = judge_of(root, commit, config)
    judge.repository.load([(commit, file_of(path)) for path in paths])
    count, found = 0, []
    for path in paths:
        tests = cases(path, judge.repository.read(commit, path) or "", config.switched_off, config.collected(path))
        count += len(tests)
        for case in tests:
            if case.off and (case.off in config.switched_off or not SOMETIMES.match(case.off)):
                continue
            # The same questions as for a new test
            case, problem = judge.empty(case, tests)
            problem = problem or judge.problem(case, tests)
            if problem:
                found.append(Finding(problem.rule, file_of(path), case.line, problem.text, problem.decide))
    return count, found


def audit(root, commit, config=None, jobs=4):
    """Return (number of tests, findings) for all test files of a commit."""
    config = config or settings_at(root, commit)
    repository = Repository(root, commit, commit, mixed=config.mixed)
    commit = repository.head
    paths = [path for path in sorted([*repository.tree(commit), *repository.sources_with_tests(commit)]) if path.endswith(SOURCES) and config.is_test(path) and not config.ignored(path)]
    size = max(1, min(40, len(paths) // jobs + 1))
    work = [(root, commit, config, paths[first:first + size]) for first in range(0, len(paths), size)]
    if jobs == 1 or len(work) < 2:
        done = [look_at(one) for one in work]
    else:
        # Processes that start as a copy of this one do not have to read the code again
        judge = judge_of(root, commit, config)
        if any(path.endswith(JVM) for path in paths):
            judge.prepare()
            judge.subjects.of("jvm")
        # But not with the same git: each would get the answers for the others
        Reader.end_all()
        ways = multiprocessing.get_all_start_methods()
        with ProcessPoolExecutor(jobs, multiprocessing.get_context("fork" if "fork" in ways else ways[0])) as pool:
            done = list(pool.map(look_at, work))
    levels = [(one, config.level(one.rule, one.decide)) for _, found in done for one in found]
    return sum(count for count, _ in done), [replace(one, decide=level == "decide") for one, level in levels if level != "off"]


def summary(count, findings):
    """Return one line with the numbers of an audit."""
    rules = Counter(one.rule for one in findings if one.decide)
    said = ", ".join(f"{number} {rule}" for rule, number in rules.most_common())
    return f"{count} tests, {sum(rules.values())} of them check nothing or something else{f' ({said})' if said else ''}, {sum(not one.decide for one in findings)} are worth a look."
