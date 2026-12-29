"""The filters of the test tasks in a Gradle script: which tests they leave out, and whether another task of a pull request runs just these."""

import re

from .config import CODE
from .gradle_tasks import BUILD_SCRIPT, CONDITIONAL, LITERAL, SCRIPT, start_of, script_of


FILTER = re.compile(r'\b(exclude|include)(Tags|Categories|Groups|TestsMatching|Packages|ClassNamePatterns)?\s*(?=[("\'])')
NEW_TASK = re.compile(r'\b(?:register|create)\s*(?:<[^()]*>)?\s*\(\s*["\']([\w-]+)["\']|\b(\w+)\s+by\s+(?:project\s*\.\s*)?tasks\s*\.\s*(?:registering|creating)\b|^task\s+["\']?([\w-]+)')
# A condition for the tests, and Android without tests for a variant
CONDITION = re.compile(r'\bonlyIf\s*(?=[({])|\benabled\s*=(?!=)\s*(?!true\b)(?!false\b)|\benable(?:Unit|Android)Test\s*=\s*false\b|'
                       # The task is there and has nothing to do
                       r'\btestClassesDirs\s*=\s*(?:project\s*\.\s*)?(?:files|objects\.fileCollection)\s*\(\s*\)|\bactions\s*\.\s*clear\s*\(|\bsetActions\s*\(\s*(?:emptyList|listOf|\[)|\bactions\s*=\s*(?:emptyList|\[\s*\])|\bupToDateWhen\s*\{\s*true\s*\}')
# Blocks that configure tests; jacocoTestReport leaves classes out of a report and no tests
TEST_BLOCK = re.compile(r'\bwithType\s*[<(]\s*Test\b|\b(?:named|getByName|existing|getting)\s*<\s*Test\s*>|\btasks\s*\.\s*\w*[tT]est\b|^test\b|["\'](?:test|\w+Test)["\']|\bunitTests\b|\buseJUnit\w*|\buseTestNG\b|^\w*[tT]est\s+by\b')


def last_part(name):
    return re.split(r'[.$]', name)[-1]


def filters(text):
    """Return [(whether it leaves out, kind, name, task that is declared with it or None, whether it only counts in some cases, line number)]."""
    script, found = script_of(text), []
    for match in FILTER.finditer(script.masked):
        headers = [header for header, _ in script.headers(match.start())]
        statement = script.code[start_of(script.masked, match.start()):match.start()]
        if not any(TEST_BLOCK.search(header) or (new := NEW_TASK.search(header)) and "Test" in header for header in headers) and not re.search(r'\bfilter\s*\.\s*$', statement):
            continue
        new = next((next(filter(None, one.groups())) for one in map(NEW_TASK.search, headers) if one), None)
        start, end = script.arguments(match.end())
        said = script.code[start:end]
        names = [one[0] or one[1] for one in LITERAL.findall(said)] or [one.removesuffix("::class").removesuffix(".class") for one in re.findall(r'(?<![\w.])[\w.]++(?:::class)?', said) if one.endswith(("::class", ".class"))]
        found += [(match[1] == "exclude", match[2] or "Files", name, new, any(map(CONDITIONAL.search, [*headers, statement])), script.line(match.start())) for name in names if name]
    return found


def conditions(text):
    """Return [(condition for all tests of a task that is not new, line number)]; the release build has the same tests as the debug build."""
    script, found = script_of(text), []
    for match in CONDITION.finditer(script.masked):
        headers = [header for header, _ in script.headers(match.start())]
        ours = "Test" in match[0] and not any("release" in header.lower() for header in headers) or any(map(TEST_BLOCK.search, headers)) and not any(map(NEW_TASK.search, headers))
        if ours:
            line = script.line(match.start())
            found.append((" ".join(script.code.split("\n")[line].split()), line))
    return found


def tagged(repository, config, name):
    """Say who has a tag or category: "old" tests, only "new" ones, or nobody ("")."""
    mark, answer = re.compile(rf'@(?:\w+\.)*(?:Tag|Category|Tags|Test|Slow)\b[^\n]*\b{re.escape(last_part(name))}\b|^\s*@{re.escape(last_part(name))}\b', re.IGNORECASE), ""
    changed = {new: old for old, new in repository.changes if new}
    for path in {path for path, line in repository.lines_with(last_part(name), last_part(name)[:1].upper() + last_part(name)[1:]) if config.is_test(path) and CODE.search(path) and mark.search(line)}:
        before = repository.before(changed[path]) if changed.get(path) else None if path in changed else ""
        if before is None:
            answer = answer or "new"
            continue
        lines = (repository.after(path) or "").splitlines()
        for number, line in enumerate(lines):
            if mark.search(line):
                name_of = next((found[1] for one in lines[number + 1:number + 6] if (found := re.search(r'\b(?:fun|void|class|def)\s+(`[^`]+`|\w+)', one))), "")
                if path not in changed or name_of and re.search(rf'(?<!\w){re.escape(name_of)}(?!\w)', before):
                    return "old"
                answer = "new"
    return answer


def filtered(repository, config, path, before, after, elsewhere):
    """Return [(line, problem, decide)] for the tests that a script newly leaves out of the tasks that were there before."""
    known, declared = {one[:3] for one in filters(before or "")}, script_of(before or "").names
    others = {name: filters(text) for name, text in repository.matching(repository.head, lambda name: SCRIPT.search(name) is not None).items()}
    found, lines = [], after.split("\n")
    for leaves, kind, name, task, sometimes, line in filters(after):
        # A task that came with this change takes nothing away; a file filter that names tests is found with the others
        if (leaves, kind, name) in known or task and task not in declared or kind in ("Files", "TestsMatching") and leaves and "Test" in name:
            continue
        # The other side of it: a task that runs just what this one leaves out
        apart = [(where, one[3]) for where, its in others.items() for one in its if one[0] != leaves and one[1:3] == (kind, name) and one[3]]
        answers = [elsewhere.taken_over(":".join(["", *filter(None, where.rpartition("/")[0].split("/")), other])) for where, other in apart if BUILD_SCRIPT.search(where)]
        if any(sure for _, sure in answers):
            continue
        having = tagged(repository, config, name) if leaves and kind in ("Tags", "Categories", "Groups") else "old"
        found.append((line + 1, f"{'leaves tests out' if leaves else 'runs only some tests'}: {lines[line].strip()[:160]}", having == "old" and not sometimes and not any(taken for taken, _ in answers) and not (apart and not elsewhere.commands)))
    old = {said for said, _ in conditions(before or "")}
    return found + [(line + 1, f"leaves tests out{' in some cases' if re.search(r'onlyIf|enabled', said) else ''}: {said[:160]}", True) for said, line in conditions(after) if said not in old]
