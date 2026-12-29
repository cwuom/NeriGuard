"""Find out whether pull requests still run a check that a change took out of one place: through another Gradle task, in another step, or in a script."""

from functools import cache, cached_property
import re

from .gradle_tasks import ALL, SCRIPT, UNKNOWN, Tasks
from .steps import CONDITION, folded, parts_of
from .workflows import GRADLE_COMMAND, MENTIONS, ONLY_ASKS, PRINTED, USES, branch_names, checks_run, commands, excludes_pull_requests, holds, narrowed, reach, triggers, uncommented, unwrapped


GITHUB = re.compile(r'^\.github/(?:workflows/[^/]*|actions/.*)\.ya?ml$')
# Whatever may start a Gradle task
STARTS = re.compile(r'^\.github/.*\.(?:ya?ml|sh|py)$|\.(?:sh|gradle|gradle\.kts)$|(?:^|/)(?:Makefile|[Jj]ustfile|package\.json)$')
TASK_NAME = re.compile(r'(?:(?::[\w-]+)+:|:)?[\w-]+')
# Words behind these options belong to them
TAKES_VALUE = {"-I", "--init-script", "-c", "-b", "-g", "--console", "--warning-mode", "--max-workers", "--priority", "--log", "--settings-file", "--build-file"}
ONLY_SOME_DEVICE_TESTS = re.compile(r'testInstrumentationRunnerArguments\.(?!numShards|shardIndex)')
# A step with one of these may end well although a command in it failed, or never get to it
UNSTEADY = re.compile(r'^\s*(?:-\s+)?continue-on-error:\s*+(?!["\']?(?i:false)\b|\$\{\{\s*false\s*\}\})|\bset\s+\+e\b|^\s*(?:-\s+)?(?:run:\s*)?(?:if|case|for|while|until)\s|\bexit\s+0\b')
# needs: [a, b], or a list below it
NEEDS = re.compile(r'^[ \t]*needs:((?:[ \t]*\S.*)|(?:\s*-[ \t]+\S+)+)', re.MULTILINE)
OTHER_FOLDER = re.compile(r'^[ \t]*(?:-\s+)?working-directory:\s*+(?!["\']?\.?/?["\']?\s*$)|(?:^|[\s;&(])cd\s+\S', re.MULTILINE)
PIPED = re.compile(r'(?<!\|)\|(?!\|)')
FAILS_IN_A_PIPE = re.compile(r'\bpipefail\b|\bPIPESTATUS\b|^[ \t]*shell:\s*["\']?bash\b', re.MULTILINE)
PROGRAM = re.compile(r'(?<![\w./-])[\w./-]+\.(?:py|sh|bash|[cm]?[jt]s|rb|pl|kts)(?![\w.])')


def plain_parts(text):
    return parts_of("\n".join(map(uncommented, folded(unwrapped(text)).split("\n"))), ())


def conditions_of(part):
    return [match[2] for match in map(CONDITION.match, part.lines.values()) if match]


def commands_that_fail(text, workflow, usual, anywhere=False):
    """Yield (command, whether it runs for every pull request) for the commands whose failure fails a pull request.

    A condition that nobody can answer from here only counts when it is one of the usual ones, which were there before the change.
    With anywhere, commands in another folder count too.
    """
    parts = plain_parts(text)

    def steady(part):
        """Return True, False, or None when it depends on a usual condition."""
        if any(UNSTEADY.search(line) for line in part.lines.values()):
            return False
        open_ones = [one for one in conditions_of(part) if not holds(one, workflow)]
        return None if open_ones and usual.issuperset(open_ones) else not open_ones

    alone = {part.job: steady(part) for part in parts if not part.step}
    needed = {part.job: NEEDS.findall(part.raw) and set(re.findall(r'[\w-]+', NEEDS.search(part.raw)[1])) & alone.keys() for part in parts if not part.step}

    @cache
    def started(job):
        """Return the answers for a job and all the jobs that it waits for: it is skipped together with them."""
        found, waiting = {job}, [job]
        while waiting:
            more = set(needed[waiting.pop()] or ()) - found
            found |= more
            waiting += more
        return {alone[one] for one in found}

    def moved(part):
        # Commands in another folder belong to another project
        return not anywhere and OTHER_FOLDER.search(part.raw)

    elsewhere = {part.job for part in parts if not part.step and moved(part)}
    for part in parts:
        answers = {*started(part.job), steady(part) if part.step else True}
        for line in commands(part.raw) if False not in answers and not elsewhere & {"", part.job} and not moved(part) else ():
            # What stands behind || only runs, or only counts, in some cases
            if not MENTIONS.match(line) and "||" not in line and not ONLY_ASKS.search(line) and (not PIPED.search(line) or FAILS_IN_A_PIPE.search(part.raw)):
                for command in re.split(r'&&|;', PRINTED.sub("", line)):
                    yield command, None not in answers


class Elsewhere:
    """What the head of a change still runs; build holds the [(old path, new path)] of its build files."""

    def __init__(self, repository, build=(), anywhere=False):
        self.repository, self.build, self.anywhere = repository, build, anywhere

    def tasks(self, commit):
        """Return the Gradle tasks of a commit; reading them takes a while, and most changes never need them."""
        if commit not in self.known:
            scripts, starters = (self.repository.matching(one, lambda name: wanted.search(name) is not None) for one, wanted in ((commit, SCRIPT), (self.repository.base, STARTS)))
            names = {word for text in (*scripts.values(), *starters.values()) for word in re.findall(r'\b[a-z]\w+(?:Test|Debug|Release)\b', text)}
            self.known[commit] = Tasks(scripts, lambda path: self.repository.read(commit, path), names)
        return self.known[commit]

    @cached_property
    def known(self):
        return {}

    @cached_property
    def commands(self):
        """Return [(command, filters of its pull requests, whether it runs for all of these)] of everything that a pull request has to pass."""
        workflows, found = self.workflows(self.repository.head), []
        for path, text in sorted(workflows.items()):
            started = triggers(text) if path.startswith(".github/workflows/") else []
            waiting, seen = [(path, True)] if started else [], set()
            while waiting:
                one = path, sure = waiting.pop()
                seen.add(one)
                for command, always in commands_that_fail(workflows[path], text, self.usual, self.anywhere):
                    found.append((command, started, always and sure))
                    for name in USES.findall(command):
                        waiting += [(file, always and sure) for file in (name, f"{name.rstrip('/')}/action.yml", f"{name.rstrip('/')}/action.yaml")
                                    if file in workflows and (file, always and sure) not in seen]
        return found

    def workflows(self, commit):
        return self.repository.matching(commit, lambda name: GITHUB.search(name) is not None)

    @cached_property
    def usual(self):
        """Return the conditions that were there before the change and may hold for pull requests."""
        return {one for text in self.workflows(self.repository.base).values() for part in plain_parts(text) for one in conditions_of(part) if not excludes_pull_requests(one, text)}

    def checks_beside(self, path, checks):
        """Return the checks that other workflows ran before the change."""
        return set().union(*(checks_run(text, checks) for other, text in self.workflows(self.repository.base).items() if other != path))

    @cached_property
    def gradle(self):
        """Return [(tasks that a command runs, filters of its pull requests, whether it runs for all of these)]."""
        tasks, found = self.tasks(self.repository.head), []
        for command, started, always in self.commands:
            for words in GRADLE_COMMAND.findall(command):
                names, without = command_line(words)
                reached = tasks.reached([one for name in names for one in tasks.named(name)], without)
                if ONLY_SOME_DEVICE_TESTS.search(words):
                    reached = {one for one in reached if "AndroidTest" not in one[1]}
                found.append((reached, started, always))
        return found

    def taken_over(self, name):
        """Return (filters of the pull requests that run a Gradle task, whether that is sure), whichever task brings it along."""
        if not TASK_NAME.fullmatch(name):
            return [], False
        tasks, task = self.tasks(self.repository.head), name.rpartition(":")[2]
        # Without a module the name stands for the task of every module that has one
        wanted = set(tasks.named(name) if name.startswith(":") else tasks.declared(name) or ((module, task) for module in tasks.modules))
        sure, unsure = [], []
        for reached, started, always in self.gradle:
            found = (ALL, task) in reached or wanted and wanted <= reached
            if found and always:
                sure += started
            elif found or (UNKNOWN, task) in reached:
                unsure += started
        return sure or unsure, bool(sure)

    def left_out_here(self, name, path):
        """Say about a task that a command of a workflow leaves out whether pull requests run it "for sure", "maybe" or not at all ("")."""
        taken, sure = self.taken_over(name)
        ours = triggers(self.repository.after(path) or "") if path.startswith(".github/workflows/") else []
        if taken and not self.fewer(ours or [{}], taken):
            return "for sure" if sure else "maybe"
        return "maybe" if self.in_a_script(name) else ""

    def fewer(self, ours, others):
        tree, branches = self.repository.tree(self.repository.head), branch_names([*ours, *others])
        return narrowed(ours, others, lambda trigger: reach(trigger, tree, branches))

    def in_a_script(self, name):
        """Whether pull requests run the program of a task by itself, or a script that names it and did so before this change."""
        tree = set(self.repository.tree(self.repository.head))
        programs = {text for text in self.tasks(self.repository.head).programs(name) if text in tree}
        scripts = {word.removeprefix("./") for command, *_ in self.commands for word in command.split()} & tree if programs else set()

        def names(commit, script):
            text = "\n".join(map(uncommented, (self.repository.read(commit, script) or "").split("\n")))
            return any(program in text for program in programs)

        return any(script in programs or all(names(commit, script) for commit in (self.repository.base, self.repository.head)) for script in scripts if PROGRAM.fullmatch(script))

    def still_brought(self, path, lines):
        """Whether the tasks that a statement of an old Gradle script names are still brought along by the task that it belongs to; lines are those of the statement."""
        before, after = self.tasks(self.repository.base), self.tasks(self.repository.head)
        script = before.scripts.get(path)
        links = [link for link in script.links if link.line in lines] if script else []
        folders = [folder for folder in before.folders if script in before.scripts_of(folder)] if script else []
        return bool(links and folders) and all(
            link.owner and not link.everywhere and before.meant(folder, link, script) <= after.reached([(folder, link.owner)])
            for link in links for folder in folders)

    def is_new_program(self, statement):
        """Whether a statement runs a program that came with this change, while no program that a build file ran before is gone."""
        before, after = (set(self.repository.tree(commit)) for commit in (self.repository.base, self.repository.head))
        programs = {name for name in PROGRAM.findall(statement) if name in after}
        was, now = (set(PROGRAM.findall("\n".join(self.repository.read(commit, path) or "" for path in side if path)))
                    for commit, side in zip((self.repository.base, self.repository.head), zip(*self.build)))
        return bool(programs) and not programs & before and not (was & before) - now


def command_line(words):
    """Return (tasks that a Gradle command starts as a whole, tasks that it leaves out)."""
    started, without, words = [], [], [word.strip("\"'") for word in words.split()]
    while words:
        word = words.pop(0)
        if word in ("-x", "--exclude-task") and words:
            without.append(words.pop(0))
        elif word.startswith("--exclude-task="):
            without.append(word.partition("=")[2])
        elif word in ("-m", "--dry-run", "-p", "--project-dir"):
            return [], []
        elif word.startswith("--tests"):
            # Only some tests of the task in front of it
            del started[-1:]
            if word == "--tests" and words:
                words.pop(0)
        elif word in TAKES_VALUE and words:
            words.pop(0)
        elif TASK_NAME.fullmatch(word) and not word.startswith("-"):
            started.append(word)
    return started, without
