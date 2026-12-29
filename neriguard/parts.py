"""Take a change out of the new code part by part, for tests that do not even compile without it.

The declarations of the new version stay. What is inside of a function, or behind the = of a value, becomes the old one
again. A test that hands over a new parameter then compiles and meets the old behavior.
"""

import ast
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
import re

from .slots import UNNAMED, Source


SOURCES = (".kt", ".java", ".py")
# A line that only declares something and does nothing by itself
VISIBILITY = re.compile(r'\b(?:public|private|internal|protected)\s+')
DECLARES = re.compile(r'(?:@\w+\s+)*(?:(?:public|private|internal|protected|open|abstract|final|lateinit|const|suspend|static|volatile|expect)\s+)*(?:val|var|fun|typealias|interface)\b(?!.*\bby\b)')


@dataclass(eq=False)
class Part:
    """The inside of one declaration that is there in both versions and differs."""
    path: str
    source: Source
    now: object
    before: Source
    was: object

    @property
    def renamed(self):
        """Return {old name: new name} of the parameters that only got another name."""
        was, now, code = self.was.parameters, self.now.parameters, self.before.code[self.was.start:self.was.end]
        names = [{name for name, _, _ in both} for both in (was, now)]
        return {old: new for (old, kind, _), (new, other, _) in zip(was, now) if len(was) == len(now)
                # A name that the old inside has for something else would mean both
                and kind == other and old not in names[1] and new not in names[0] and old.isidentifier() and not uses(new, code)}

    @property
    def text(self):
        """The old inside, with the new names of parameters that only got another one."""
        text, code = self.before.inside(self.was), self.before.code[self.was.start:self.was.end]
        for old, new in self.renamed.items():
            for match in reversed(uses(old, code)):
                text, code = (one[:match.start()] + new + one[match.end():] for one in (text, code))
        return text

    def fits(self):
        """Whether the old inside is right for the new parameters of a Python function. No compiler would point to it: the tests would fail, and that would look like a proof."""
        start, text = self.was.start, self.before.text
        indent = text[text.rfind("\n", 0, start) + 1:start]
        before, after = (read_python(f"if 1:\n{indent if not indent.strip() else ' '}{one}") for one in (self.before.inside(self.was), self.text))
        if not before or not after or not read_python(self.source.text[:self.now.start] + self.text + self.source.text[self.now.end:]):
            return False
        renamed, names = self.renamed, [{name.lstrip("*") for name, _, _ in both} for both in (self.was.parameters, self.now.parameters)]
        used = [node for node in ast.walk(before) if isinstance(node, ast.Name)]
        for node in used:
            node.id = renamed.get(node.id, node.id)
        # Nothing else may have changed with a name: neither a text nor a function inside that has the same name for something of its own
        return ast.dump(before) == ast.dump(after) and not {node.id for node in used} & (names[0] - names[1])

    @property
    def words(self):
        return words_of(self.before, self.was.start, self.was.end)

    def lines(self):
        """Return [(first, last)] of the lines in the new version that differ; where lines are only gone, the one that follows."""
        def split(source, slot):
            return [(number, " ".join(line.split())) for number, line in enumerate(source.visible[slot.start:slot.end].split("\n"), source.line(slot.start)) if line.strip()]

        old, new = split(self.before, self.was), split(self.source, self.now)
        found = []
        for tag, _, _, first, last in SequenceMatcher(None, [line for _, line in old], [line for _, line in new], autojunk=False).get_opcodes():
            if tag != "equal":
                found.append((new[first][0], new[max(first, last - 1)][0]) if first < len(new) else (new[-1][0], new[-1][0]))
        return found

    def __str__(self):
        ranges = [str(first) if first == last else f"{first}-{last}" for first, last in self.lines()]
        return f"{self.path}:{','.join(ranges[:6])}{',...' if len(ranges) > 6 else ''} in {self.now.called}"


@dataclass(eq=False)
class Extra:
    """Something that only the old version declares, and that the inside of an old function may need."""
    path: str
    # "import", "member" or "file"
    kind: str
    scope: str
    name: str
    text: str
    words: frozenset = frozenset()


def uses(name, code):
    """Return the places that mean this name itself, and not a named argument of a call or a member of something else."""
    return [match for match in re.finditer(rf'([(,]\s*{re.escape(name)}\s*=(?!=))|(?<!\w)(?<![\w)\]?!]\.){re.escape(name)}\b', code) if not match[1]]


def declared(target, names):
    """Return (the full name that an import means, the rest of it that names something inside of that), or None when no changed file declares it."""
    rest = ""
    while target:
        # Where the folders of a Python module begin is not known
        if found := target if target in names else ":" in target and next((one for one in names if one.endswith(f".{target.lstrip('.')}")), None):
            return found, rest
        cut = max(target.rfind("."), target.rfind(":"))
        target, rest = target[:max(cut, 0)], target[cut:] + rest
    return None


def words_of(source, start, end):
    return frozenset(re.findall(r'\w+', source.visible[start:end]))


def fits(was, now):
    """Whether a call that was right for the old parameters is right for the new ones."""
    return [kind for _, kind, _ in was] == [kind for _, kind, _ in now[:len(was)]] and all(default or name.startswith("*") for name, _, default in now[len(was):])


def other_default(was, now):
    """Whether a parameter that was there before got another default."""
    defaults = {name: default for name, _, default in now}
    return any(name in defaults and defaults[name] != default for name, _, default in was)


def pair(old, new):
    """Return ([(old, new)], old ones that are gone, new ones). Of several declarations with one name, those with equal parameters belong together."""
    waiting, pairs, gone = defaultdict(list), [], []
    for slot in new:
        waiting[slot.key].append(slot)
    for equal in (True, False):
        for slot in list(old) if equal else gone[:]:
            other = next((one for one in waiting[slot.key] if not equal or one.parameters == slot.parameters), None)
            if other:
                waiting[slot.key].remove(other)
                pairs.append((slot, other))
                if not equal:
                    gone.remove(slot)
            elif equal:
                gone.append(slot)
    return pairs, gone, [slot for slots in waiting.values() for slot in slots]


def other_kind(old, new):
    """Return [(slots of the old version, of the new one)] of the properties that had a first value and have a getter now, or the other way round.

    Put into the declaration of the other kind, the old inside is something that neither version ever did: `val open get() = false`.
    """
    def by_name(slots):
        found = defaultdict(list)
        for slot in slots:
            if slot.whole:
                found[slot.scope, slot.name].append(slot)
        return found

    was, now = by_name(old), by_name(new)
    return [(was[name], now[name]) for name in was if name in now and sorted("get" in {slot.kind for slot in slots} for slots in (was[name], now[name])) == [False, True]
            and "val" in {slot.kind for slot in (*was[name], *now[name])}]


def as_a_whole(slots):
    """Return a slot for a property with all that belongs to it."""
    first, end = slots[0].whole
    return replace(slots[0], kind="property", first=first, head=first, start=first, end=end, parameters=())


class Mixture:
    """The new code with some of its insides taken back."""

    def __init__(self, files, read):
        """files holds the changed shipped files as (path before, path after); read(path, new) returns the text of one, or None."""
        self.parts, self.sources, self.gone, self.fresh, self.stays = [], {}, [], [], []
        # What did not compile, and is the new version again
        self.dropped, self.refused = [], set()
        self.origin = {}
        # Parts that only make sense together, see bind()
        self.bound = []
        deleted, pairs = [], []
        for old, new in files:
            before, after = read(old, False) if old else None, read(new, True) if new else None
            if not (new or old).endswith(SOURCES) or old and new and (before is None or after is None or "\ufffd" in before + after):
                self.stays.append(f"{new or old}: not taken back, since this kind of file is not read")
            elif old and new:
                pairs.append((Source(old, before), Source(new, after)))
            elif new:
                source = Source(new, after or "")
                self.fresh += [(new, slot, source) for slot in (*source.classes, *source.slots) if not slot.scope]
            else:
                deleted.append(Source(old, before or ""))
        for before, after in pairs:
            self.sources[after.path] = after
            self.compare(before, after)
        here = {slot.name for source in self.sources.values() for slot in (*source.classes, *source.slots) if not slot.scope} | {slot.name for _, slot, _ in self.fresh}
        self.keep_apart(pairs, *({source.full(slot.called) for source in sources for slot in (*source.classes, *source.slots)}
                                 for sources in ((*(before for before, _ in pairs), *deleted), (*self.sources.values(), *{id(source): source for _, _, source in self.fresh}.values()))))
        self.bind([before for before, _ in pairs] + deleted)
        # Something that moved to another file is still there
        self.gone = [one for one in self.gone if one.scope or one.name not in here]
        for source in deleted:
            for slot in (*source.classes, *source.slots):
                if not slot.scope and slot.name not in here:
                    self.gone.append(Extra(source.path, "file", "", slot.name, source.text, words_of(source, 0, len(source.text))))
        self.active = list(self.parts)

    def compare(self, before, after):
        """Find what differs in one file."""
        apart = other_kind(before.slots, after.slots)
        turned = [tuple(map(as_a_whole, both)) for both in apart]
        self.parts += [Part(after.path, after, now, before, was) for was, now in turned]
        pairs, gone, fresh = pair(*([slot for slot in slots if not any(slot in both[side] for both in apart)] for side, slots in enumerate((before.slots, after.slots))))
        for was, now in pairs:
            part = Part(after.path, after, now, before, was)
            # Another name of a parameter changes nothing
            if before.says(was.start, was.end) != after.says(now.start, now.end) and part.text.split() != after.inside(now).split():
                if after.path.endswith(".py") and not part.fits():
                    self.stays.append(f"{part}: does not fit into the new version")
                else:
                    self.parts.append(part)
            if other_default(was.parameters, now.parameters):
                self.stays.append(f"{after.path}:{after.line(now.first)}: another default in {now.called}")
            elif was.kind == "fun" and was.parameters != now.parameters and not fits(was.parameters, now.parameters):
                self.gone.append(self.member(before, was))
        classes, gone_classes, fresh_classes = pair(before.classes, after.classes)
        for was, now in classes:
            if other_default(was.parameters, now.parameters):
                self.stays.append(f"{after.path}:{after.line(now.first)}: another default in {now.called}")
        # What is inside of a class that is gone or new comes and goes with it
        lost, added = ({slot.called for slot in slots} for slots in (gone_classes, fresh_classes))
        self.gone += [self.member(before, slot) for slot in (*gone, *gone_classes) if slot.kind in ("fun", "val", "class") and not within(slot.scope, lost)]
        self.fresh += [(after.path, slot, after) for slot in (*fresh, *fresh_classes) if not within(slot.scope, added)]
        pairs += turned
        was, now = skeleton(before, pairs, classes, gone + gone_classes, 0), skeleton(after, pairs, classes, fresh + fresh_classes, 1)
        lines = [line for line in (was - now) + (now - was) if not DECLARES.match(line)]
        if lines:
            self.stays.append(f"{after.path}: other changes, for example {lines[0][:80]}")

    def keep_apart(self, pairs, old, new):
        """Leave out the parts that use a name which stands for something else in the new version. The old inside would call that, and neither version ever did.

        old and new are the full names of all that the changed files declare."""
        def same(one, other):
            # What only moved to another package is still the same
            one, other = declared(one, old), declared(other, new)
            return bool(one and other) and one[1] == other[1] and (one == other or one[0] not in new and re.split(r'[.:]', one[0])[-1] == re.split(r'[.:]', other[0])[-1])

        others = {}
        for before, after in pairs:
            was, now = before.bindings(), after.bindings()
            others[before.path] = {name for name in was.keys() & now.keys() if not all(any(same(one, other) for other in now[name]) for one in was[name] - now[name])}
        for part in self.parts[:]:
            used = [name for one in (part, *self.brought(part.words)[0]) for name in one.words & others.get(one.before.path if isinstance(one, Part) else one.path, set())]
            if used:
                self.parts.remove(part)
                self.stays.append(f"{part}: {min(used)} stands for something else in the new version, so it was not tried")

    def brought(self, words):
        """Return the old declarations that these words mention, also through each other, and all words of them."""
        chosen, waiting = [], [one for one in self.gone if one not in self.refused]
        while found := [one for one in waiting if one.name in words]:
            chosen += found
            waiting = [one for one in waiting if one not in found]
            words = words.union(*(one.words for one in found))
        return chosen, words

    def bind(self, sources):
        """Tie a property that comes back as a whole to the old functions that gave it a value. Without them it would keep its first value for ever."""
        for part in [one for one in self.parts if one.now.kind == "property"]:
            name = part.was.name
            gives = re.compile(rf'(?<![\w`]){name}`?\s*(?:[-+*/%]?=(?!=)|\+\+|--)|(?:\+\+|--)\s*(?:\w+\s*\.\s*)*{name}\b')
            hidden = re.search(r'\bprivate\b(?!\s+set\b)', part.before.visible[part.was.start:part.was.end].split(name)[0])
            with_it, lost = {part}, False
            for source in [part.before] if hidden else sources:
                for match in gives.finditer(source.visible):
                    slot = next((one for one in source.slots if one.start <= match.start() < one.end), None)
                    # Outside of a function it is this declaration, one of the same name, or an argument with a name
                    if slot is None or slot.whole and slot.name == name or re.search(r'[(,]\s*$', source.visible[:match.start()]):
                        continue
                    ours = next((one for one in self.parts if one.before is source and one.was == slot), None)
                    same = ours is None and any(source.says(slot.start, slot.end) == other.says(one.start, one.end) for other in self.sources.values() for one in other.slots if one.key == slot.key)
                    with_it |= {ours} if ours else set()
                    lost |= ours is None and not same
            if lost:
                self.parts.remove(part)
                self.stays.append(f"{part}: its value came from another kind of declaration before, and what else belonged to that is gone, so it was not tried")
            else:
                self.bound.append(with_it)

    def together(self, parts):
        """Return these parts in groups. Those of one group go or stay together."""
        found = []
        for part in parts:
            group = {part}.union(*(one for one in self.bound if part in one))
            near = [one for one in found if one & group]
            found = [one for one in found if one not in near] + [group.union(*near)]
        return [[part for part in parts if part in group] for group in found]

    @staticmethod
    def member(source, slot):
        start = source.text.rfind("\n", 0, slot.first) + 1
        indent = source.text[start:slot.first]
        return Extra(source.path, "member", slot.scope, slot.name, (indent if not indent.strip() else "") + source.text[slot.first:slot.end], words_of(source, slot.first, slot.end))

    def extras(self, parts):
        """Return the old declarations and imports that these parts mention, also through each other."""
        chosen, words = self.brought(frozenset().union(*(part.words for part in parts)))
        needed = defaultdict(set)
        before = {part.before.path: (part.before, part.source) for part in self.parts}
        for one in (*parts, *chosen):
            needed[one.before.path if isinstance(one, Part) else one.path] |= one.words
        imports = []
        for path, wanted in needed.items():
            old, new = before.get(path, (None, None))
            if old is None:
                continue
            here = {one.name for one in new.imports}
            for one in old.imports:
                text = old.text[one.first:one.end]
                if one.name not in here - {"*"} and text.strip() not in new.text and (one.name in wanted or one.name == "*" or UNNAMED.match(one.name)) and (path, text) not in self.refused:
                    imports.append(Extra(path, "import", "", one.name, text))
        # Several names of one deleted file, or of one import statement
        kept = {}
        for one in (*imports, *chosen):
            kept.setdefault((one.path, one.kind, one.text), one)
        return list(kept.values()), {old.path: new.path for old, new in before.values()}

    def texts(self, parts):
        """Return {path: text} of the files as they are without these parts."""
        (extras, renamed), self.origin = self.extras(parts), {}
        edits = defaultdict(list)
        for part in parts:
            edits[part.path].append((part.now.start, part.now.end, part.text, part))
        written = {}
        for one in extras:
            path = renamed.get(one.path, one.path)
            if one.kind == "file":
                written[one.path] = one.text
                self.origin[one.path] = [(1, one.text.count("\n") + 1, one)]
                continue
            source = self.sources.get(path)
            place = None if source is None else source.top if one.kind == "import" else source.end_of(one.scope)
            if place is not None:
                edits[path].append((place, place, f"\n{one.text}\n", one))
        for path, changes in edits.items():
            text, position, out, line, self.origin[path] = self.sources[path].text, 0, [], 1, []
            for start, end, new, owner in sorted(changes, key=lambda one: one[:2]):
                out += [text[position:start], new]
                line += text.count("\n", position, start)
                last = line + new.count("\n")
                self.origin[path].append((line, last, owner))
                line, position = last, end
            written[path] = "".join([*out, text[position:]])
        return written

    def drop(self, errors, line_of):
        """Bring the new version back where an error points to.

        errors holds (path, line, message), line_of(path, line) returns the text there. Return whether that changed anything.
        """
        blamed, elsewhere = [], []
        for path, line, message in errors:
            owners = [owner for first, last, owner in self.origin.get(path, ()) if first <= line <= last]
            blamed += owners
            elsewhere += [] if owners else [(path, line, message)]
        if not blamed:
            extras = [owner for places in self.origin.values() for _, _, owner in places if isinstance(owner, Extra)]
            for path, line, message in elsewhere:
                # The type of a function may follow from its inside, and an attribute of Python only exists there
                words, missing = set(re.findall(r'\w+', line_of(path, line))), set(re.findall(r"'(\w+)'", message))
                # Of an old and a new function with defaults, nobody knows which one a call means
                blamed += [one for one in extras if one.kind == "member" and one.name in words] or [part for part in self.active if part.now.name in words] or \
                    [part for part in self.active if missing & (words_of(part.source, part.now.start, part.now.end) - part.words)] or [part for part in self.active if part.path == path]
        blamed += [part for group in self.together(self.active) if any(part in blamed for part in group) for part in group]
        for one in dict.fromkeys(blamed):
            if isinstance(one, Part) and one in self.active:
                self.active.remove(one)
                self.dropped.append(one)
            elif isinstance(one, Extra):
                self.refused.add((one.path, one.text) if one.kind == "import" else one)
        return bool(blamed)

    def left(self, tests, used):
        """Say what of the change is still there, and could be what the tests are about.

        tests holds the words of the tests, used(names) returns those that shipped code uses.
        """
        called = [(path, slot, source) for path, slot, source in self.fresh if slot.name in tests or re.search(r'\boverride\b|@Override\b', source.visible[slot.first:slot.head])]
        names = used({slot.name for _, slot, _ in called}) if called else set()
        return [*self.stays, *(f"{path}:{source.line(slot.first)}: new, {slot.called}{'' if slot.name in names else ', which only tests use'}" for path, slot, source in called),
                *(f"{part}: does not compile when it is taken back" for part in self.dropped)]


def read_python(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def within(scope, names):
    """Whether a scope is one of these classes or inside of one."""
    return any(scope == name or scope.startswith(name + ".") for name in names)


def skeleton(source, pairs, classes, alone, side):
    """Count the lines of a file without its imports, without what is compared by itself, and without what is only in this version."""
    spans = [(both[side].head, both[side].end) for both in pairs] + [(slot.first, slot.end) for slot in alone] + [(one.first, one.end) for one in source.imports]
    # The parameters of a constructor
    spans += [(both[side].head, source.after_parameters(both[side])) for both in classes if both[side].parameters]
    out, position = [], 0
    for start, end in sorted(spans):
        if end > position:
            out.append(source.visible[position:max(position, start)])
            position = end
    lines = "".join([*out, source.visible[position:]]).split("\n")
    return Counter(line for line in (VISIBILITY.sub("", " ".join(line.split())) for line in lines) if re.search(r'\w', line) and not line.startswith("package "))
