"""Read from Gradle scripts which tasks a task brings along, as far as their text says it for sure."""

from dataclasses import dataclass
from functools import cached_property, lru_cache
import re

from .source import expression_end, mask, match_braces


SCRIPT = re.compile(r'\.gradle(?:\.kts)?$')
BUILD_SCRIPT = re.compile(r'(?:^|/)build\.gradle(?:\.kts)?$')
NO_MODULE = re.compile(r'(?:^|/)(?:build-logic|buildSrc)(?:/|$)')
CALLED = r'\b(?:register|create|named|getByName|maybeCreate)\s*(?:<[^()]*>)?\s*\(\s*["\']([\w-]+)["\']'
DECLARED = re.compile(CALLED)
NEW = re.compile(CALLED.replace("|named|getByName", ""))
DELEGATED = re.compile(r'\b(\w+)\s+by\s+(?:project\s*\.\s*)?tasks\s*\.\s*(?:registering|creating|existing|getting)\b')
GROOVY = re.compile(r'(?:^|\s)task\s+["\']?([\w-]+)["\']?')
VALUE = re.compile(r'\b(?:val|var|def)\s+(\w+)\s*(?::[^=\n]{1,300}+)?=\s*')
# test.dependsOn(x) and tasks.named("test").configure { dependsOn(x) }
RECEIVER = re.compile(rf'(?:{CALLED}[^()]*\)|\btasks\s*\[\s*["\']([\w-]+)["\']\s*\]|\b(\w++))(?:\s*\.\s*(?:get\s*\(\s*\)|configure))*\s*\.\s*$')
ACCESSOR = re.compile(r'(?:tasks\s*\.\s*)?(\w+)(?:\s*\.\s*configure)?')
LINK = re.compile(r'\b(?:dependsOn|finalizedBy)\b')
COMMAND = re.compile(r'\b(?:commandLine|args)\b')
# Tasks that a plugin brings, so that no script declares them
KNOWN = {"check", "test", "build", "assemble", "lint", "preBuild"}
# What the plugins link by themselves, and the tasks for single variants that one without a variant starts
LINKED = {"build": ("check", "assemble"), "check": ("test", "lint", "allTests"), "connectedCheck": ("connectedAndroidTest",)}
VARIANTS = {"test": re.compile(r'test[A-Z]\w*UnitTest'), "connectedAndroidTest": re.compile(r'connected[A-Z]\w*AndroidTest'), "lint": re.compile("lintDebug"),
            "assemble": re.compile(r'assemble(?!\w*AndroidTest)[A-Z]\w*'), "allTests": re.compile(r'(?:jvm|desktop|js|wasmJs|native|linuxX64|macosArm64|macosX64|iosX64|iosSimulatorArm64)Test')}
CONDITIONAL = re.compile(r'^\W*(?:if|when|for|while|try|switch)\b|\belse\s*$')
LOOP = re.compile(r'\.\s*(?:forEach|each|onEach)$')
EVERYWHERE = re.compile(r'(?:subprojects|allprojects)\b')
# Blocks around a dependency that run in any case and belong to no task
NEUTRAL = re.compile(r'(?:project\s*\.\s*|gradle\s*\.\s*)?(?:tasks|afterEvaluate|projectsEvaluated|configure|apply)')
LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'')
OPENING = re.compile(r'\s*[:=]?\s*([(\[]?)')
# The variable of a loop over modules in front of the name of a task
IN_EACH = re.compile(r':?\$\{?\w+(?:\.path)?\}?:([\w-]+)')
LISTED = re.compile(r'(?:(?:listOf|setOf|arrayOf|files)\s*\((.*)\)|\[(.*)\])', re.DOTALL)
HARMLESS_FILTER = re.compile(r'\.\s*(?:filter\s*\{\s*it\s*\.\s*(?:isNotBlank|isNotEmpty)\s*\(\s*\)\s*\}|(?:filterNot\s*\{\s*it\s*\.\s*(?:isBlank|isEmpty)\s*\(\s*\)\s*\})|(?:map|trim)\s*\{\s*it\s*\.\s*trim\s*\(\s*\)\s*\})')
CHOOSES = re.compile(r'\.\s*(?:filter\w*|minus|drop\w*|take\w*|first|last|single|map\w*|slice|partition|subtract)\b|\)\s*-\s|\w\s+-\s')
PLUGIN = re.compile(r'\bid\s*\(?\s*["\']([\w.-]+)["\']|\bplugin\s*[:=]\s*["\']([\w.-]+)["\']')
APPLIED = re.compile(r'\bfrom\s*[:=]?\s*\(?\s*["\'](?:\$\{?\w+(?:\.\w+)*\}?/)?((?:\.\./)*[\w./-]+\.gradle(?:\.kts)?)["\']')
# Every module, and modules that the text of the scripts does not tell
ALL, UNKNOWN = "*", "?"


@dataclass(frozen=True)
class Link:
    """What a task brings along in one place: names of tasks, or (name of a task, text that lists its modules)."""
    owner: str | None
    targets: tuple
    line: int
    everywhere: bool


def start_of(masked, position):
    """Return where the statement around a place starts."""
    depth, index = 0, position - 1
    while index >= 0:
        character = masked[index]
        if character in ")]}":
            depth += 1
        elif character in "([{":
            if not depth:
                break
            depth -= 1
        elif character == ";" and not depth:
            break
        elif character == "\n" and not depth:
            following = masked[index + 1:position + 1].lstrip()
            if not following.startswith((".", "?.", "{")) and not masked[:index].rstrip().endswith(("=", ",", "&&", "||", ".")):
                break
        index -= 1
    return index + 1


def abbreviated(name):
    """Return what Gradle understands by the short name of a task: lD is lintDebug."""
    return re.compile("".join(f"{re.escape(part)}[a-z0-9]*" for part in re.findall(r'[A-Z]?[^A-Z]*', name) if part))


def parts(code, masked):
    """Split a list at the commas that are not inside of brackets or texts."""
    found, depth, start = [], 0, 0
    for index, character in enumerate(masked):
        depth += (character in "([{") - (character in ")]}")
        if character == "," and not depth:
            found.append(code[start:index].strip())
            start = index + 1
    return [part for part in (*found, code[start:].strip()) if part]


class Script:
    """The tasks of one Gradle script and what they bring along."""

    def __init__(self, text):
        self.masked = mask(text)
        self.code = "".join(" " if shown == " " else character for character, shown in zip(text, self.masked))
        self.pairs = match_braces(self.masked)
        self.values = {match[1]: self.code[match.end():expression_end(self.masked, match.end()) + 1] for match in VALUE.finditer(self.masked)}
        self.aliases = {name: found[1] for name, value in self.values.items() if (found := DECLARED.match(re.sub(r'^\s*(?:project\s*\.\s*)?tasks\s*\.\s*', "", value)))}
        self.aliases |= {match[1]: match[1] for match in DELEGATED.finditer(self.masked)}
        self.names = {*(match[1] for match in NEW.finditer(self.code)), *(match[1] for match in DELEGATED.finditer(self.masked)),
                      *(match[1] for match in GROOVY.finditer(self.code))}
        self.links = [self.link(match) for match in LINK.finditer(self.masked)]
        self.tasks = self.names | {link.owner for link in self.links if link.owner}
        self.plugins = {match[1] or match[2] for match in PLUGIN.finditer(self.code)}
        self.applied = [re.sub(r'^(?:\.\./)+', "", match[1]) for match in APPLIED.finditer(self.code)]

    def line(self, position):
        return self.masked.count("\n", 0, position)

    def headers(self, position):
        """Return the text in front of every block around a place, from the inside out."""
        around = sorted((start for start, end in self.pairs.items() if start < position < end), reverse=True)
        return [(" ".join(self.code[start_of(self.masked, start):start].split()), start) for start in around]

    def task(self, word):
        return self.aliases.get(word) or (word if word in self.names or word in KNOWN else None)

    def owner(self, position):
        """Return (task, headers of the loops, whether it holds for all modules) for a call that configures a task, or None when that is not sure."""
        first = start_of(self.masked, position)
        front, loops, everywhere = self.code[first:position], [], False
        if CONDITIONAL.search(self.masked[:first].rpartition("{")[2].rstrip().rpartition("\n")[2]) or CONDITIONAL.search(front):
            return None
        receiver, owner = RECEIVER.search(front), None
        if receiver and (receiver[3] or "") not in ("it", "this"):
            owner = receiver[1] or receiver[2] or self.task(receiver[3])
            if owner is None:
                return None
        elif self.masked[first - 1:first] == "(":
            # task a(dependsOn: b)
            inline = GROOVY.search(self.code[start_of(self.masked, first - 1):first - 1])
            if not inline:
                return None
            owner = inline[1]
        elif receiver is None and front.strip():
            return None
        for header, _ in self.headers(position):
            if EVERYWHERE.fullmatch(header):
                everywhere = True
            elif LOOP.search(header):
                loops.append(header)
            elif owner is None and (found := self.called(header)):
                owner = found
            elif not NEUTRAL.fullmatch(header):
                return None
        return (owner, loops, everywhere) if owner else None

    def called(self, header):
        """Return the task whose block has this header."""
        if CONDITIONAL.search(header):
            return None
        found = DECLARED.search(header) or DELEGATED.search(header) or GROOVY.match(header)
        if found:
            return found[1]
        accessor = ACCESSOR.fullmatch(header)
        return self.task(accessor[1]) if accessor else None

    def arguments(self, end):
        """Return the text of the arguments behind a name, with or without brackets around them."""
        bracket = OPENING.match(self.masked, end)
        start, depth = bracket.end(), 0
        for index in range(start, len(self.masked)):
            character = self.masked[index]
            if not depth and (character in ")]}" or character == "\n" and not bracket[1]):
                return start, index
            depth += (character in "([{") - (character in ")]}")
        return start, len(self.masked)

    def link(self, match):
        start, end = self.arguments(match.end())
        owner = self.owner(match.start())
        targets = [target for part in parts(self.code[start:end], self.masked[start:end]) for target in self.targets(part, owner[1] if owner else [])]
        return Link(owner[0] if owner else None, tuple(targets), self.line(match.start()), owner is not None and owner[2])

    def targets(self, part, loops, depth=2):
        """Return the tasks that an argument of dependsOn names; what cannot be read stays as it is written."""
        literal = LITERAL.fullmatch(part)
        if literal:
            name = literal[1] or literal[2] or ""
            if "$" not in name:
                return [name]
            each = IN_EACH.fullmatch(name)
            return [(each[1], loops[0])] if loops and each else [f"= {part}"]
        found = re.fullmatch(rf'(?:project\s*\(\s*["\'](:[\w:-]*)["\']\s*\)\s*\.\s*)?tasks\s*\.\s*{CALLED.replace("register|create|", "")}\s*\)', part)
        if found:
            return [f"{found[1].rstrip(':')}:{found[2]}" if found[1] else found[2]]
        name = part.removeprefix("tasks.")
        if self.task(name):
            return [self.task(name)]
        listed = LISTED.fullmatch(part) or name in self.values and LISTED.fullmatch(self.values[name].strip())
        if listed and depth:
            inside = listed[1] or listed[2] or ""
            return [target for one in parts(inside, mask(inside)) for target in self.targets(one, loops, depth - 1)]
        return [f"= {' '.join(part.split())}"]

    @cached_property
    def commands(self):
        """Return {task: texts in its command}."""
        found = {}
        for match in COMMAND.finditer(self.masked):
            owner = self.owner(match.start())
            if owner:
                start, end = self.arguments(match.end())
                found.setdefault(owner[0], set()).update(one[0] or one[1] for one in LITERAL.findall(self.code[start:end]))
        return found


script_of = lru_cache(maxsize=2000)(Script)


class Tasks:
    """All Gradle scripts of a commit. A task is (folder of its module, name)."""

    def __init__(self, files, read, names=()):
        """files is {path: text} of the scripts; read returns the text of any other file or None; names holds tasks that no script has to declare."""
        self.scripts, self.read = {path: script_of(text) for path, text in files.items()}, read
        self.names = set(names) - {name for script in self.scripts.values() for name in script.names}
        self.folders = {path.rpartition("/")[0]: path for path in sorted(self.scripts) if BUILD_SCRIPT.search(path)}
        self.modules = [folder for folder in self.folders if folder and not NO_MODULE.search(folder)]
        self.used = {}

    def folder(self, module):
        """Return the folder of a module such as :a:b; settings may put it below another folder."""
        inside = module.strip(":").replace(":", "/")
        if inside in self.folders:
            return inside
        found = [folder for folder in self.folders if folder.endswith("/" + inside)] if inside else []
        return found[0] if len(found) == 1 else module

    def scripts_of(self, folder):
        """Return the scripts that configure a module: its own, with the plugins and scripts that they apply."""
        if folder not in self.used:
            found, waiting = [], [self.folders[folder]] if folder in self.folders else []
            while waiting:
                path = waiting.pop()
                if path in found:
                    continue
                found.append(path)
                script = self.scripts[path]
                waiting += [other for other in self.scripts for name in script.plugins if other.rsplit("/", 1)[-1] in (f"{name}.gradle.kts", f"{name}.gradle")]
                waiting += [other for other in self.scripts for name in script.applied if other == name or other.endswith("/" + name)]
            self.used[folder] = [self.scripts[path] for path in found]
        return self.used[folder]

    def declared(self, name):
        return [(folder, name) for folder in self.folders if any(name in script.names for script in self.scripts_of(folder))]

    def named(self, name):
        """Return the tasks that a name on the command line starts; without a module it starts that task in all of them."""
        module, _, task = name.rpartition(":")
        if name.startswith(":"):
            return [(self.folder(module) if module else "", task)]
        return [(ALL, name), *((folder, name) for folder in self.folders if any(name in script.tasks for script in self.scripts_of(folder)))]

    def listed(self, text, script, depth=2):
        """Return the modules that the text in front of a loop lists, or None when it leaves some out or does not tell."""
        text = HARMLESS_FILTER.sub("", text)
        if CHOOSES.search(mask(text)):
            return None
        found = set(self.modules) if EVERYWHERE.search(text) else set()
        for match in LITERAL.finditer(text):
            name = match[1] or match[2] or ""
            if name.startswith(":"):
                found.add(self.folder(name))
            elif "/" in name or "." in name:
                found |= {self.folder(line.strip()) for line in (self.read(name) or "").splitlines() if line.strip().startswith(":")}
        for word in re.findall(r'\w+', mask(text)) if depth else ():
            if word in script.values:
                more = self.listed(script.values[word], script, depth - 1)
                if more is None:
                    return None
                found |= more
        return found

    def brought(self, task):
        """Return the tasks that a task brings along itself."""
        folder, name = task
        found = {(folder, one) for one in LINKED.get(name, ())} | {(folder, one) for one in self.names if name in VARIANTS and VARIANTS[name].fullmatch(one)}
        for script in self.scripts_of(folder):
            found |= self.resolved(folder, name, script, False)
        for root in {"", *(path.rpartition("/")[0] for path in self.scripts if path.rsplit("/", 1)[-1].startswith("settings."))} - {folder}:
            for script in self.scripts_of(root):
                found |= self.resolved(folder, name, script, True)
        return found

    def resolved(self, folder, name, script, everywhere):
        return {one for link in script.links if link.owner == name and link.everywhere == everywhere for one in self.meant(folder, link, script)}

    def meant(self, folder, link, script):
        """Return the tasks that a link of a script means in one module."""
        found = set()
        for target in link.targets:
            if isinstance(target, tuple):
                modules = self.listed(target[1], script)
                if modules is not None:
                    found |= {(module, target[0]) for module in modules or {UNKNOWN}}
            elif target.startswith("= "):
                found.add((folder, target))
            elif target.startswith(":"):
                found |= set(self.named(target))
            else:
                found.add((folder, target))
        return found

    def reached(self, tasks, without=()):
        """Return these tasks and everything that they bring along; without holds names that the command leaves out."""
        apart = {one for name in without for one in self.named(name)}
        # -x lD leaves out lintDebug
        short = [abbreviated(name.rpartition(":")[2]) for name in without if name.rpartition(":")[2] not in KNOWN]
        found, waiting = set(), list(tasks)
        while waiting:
            task = waiting.pop()
            if task in found or task in apart or (ALL, task[1]) in apart or any(one.fullmatch(task[1]) for one in short):
                continue
            if task[0] == ALL and any(name == task[1] for _, name in apart):
                # All modules but one are no longer all of them
                waiting += [(folder, task[1]) for folder in self.folders]
                continue
            found.add(task)
            waiting += self.brought(task)
        return found

    def programs(self, name):
        """Return the texts in the commands of a task, among them the script that it runs."""
        return {text for folder, task in self.named(name) if folder != ALL for script in self.scripts_of(folder) for text in script.commands.get(task, ())}
