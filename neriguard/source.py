"""Read source text without a compiler: blank comments and strings, find functions and their bodies.

Extracted from the quality gates of NeriPlayer (tools_pub/quality/function_length.py).
"""

import re


CODE_TOKEN = re.compile(r'//|/\*|"""|"|\'|`|[{}]')
STRING_TOKEN = re.compile(r'\\|"|\$\{|\n')
RAW_STRING_TOKEN = re.compile(r'"""|\$\{')
BLOCK_COMMENT_TOKEN = re.compile(r'/\*|\*/')
FUN = re.compile(r'\bfun\b')
SCOPE = re.compile(r'(?<!::)\b(class|interface|object)\b')
IDENTIFIER = re.compile(r'\s*(`[^`\n]*`|[A-Za-z_]\w*)')
LINE_CONTINUES = re.compile(r'(?:[-+*/%=,.(\[&|?:!]|->|\b(?:as|is|in|else))\s*$')
NEXT_LINE_CONTINUES = re.compile(
    r'(?:\.|\?\.|\?:|&&|\|\||[-+*/%:]|=(?!=)|->|(?:else|catch|finally|as|is|in|!is|!in)\b)'
)
# a or, at the end of a line, but not a or b, where the last word is a value
INFIX = "or|and|xor|shl|shr|ushr|to|until|downTo|step"
INFIX_CONTINUES = re.compile(rf'(?:\b(?!(?:{INFIX}|else|in|is|as|return|throw)\s)\w+|[)\]}}"])\s+(?:{INFIX})\s*$')
HEADER_CONTINUES = re.compile(r'(?:[{:,]|=(?!=)|where\b)')
CONDITION = re.compile(r'\bif\s*\(')
RECEIVER_DOT = re.compile(r'\s*\.')
NON_SPACE = re.compile(r'\S')


def dollars_before(text, offset):
    """Count the `$` characters directly before offset."""
    count = 0
    while count < offset and text[offset - count - 1] == "$":
        count += 1
    return count


def mask(text, keep_template_code=False, templates=True):
    """Blank comments and string contents so braces and keywords only come from code; keep newlines.

    By default code inside string templates is blanked too; keep_template_code leaves it visible while
    the template delimiters, string contents and comments stay blanked. templates=False treats ${...}
    as plain string text, as in Java.
    """
    out, stack, index, size = [], [["code", 0]], 0, len(text)

    def emit(segment, hidden):
        out.append(re.sub(r'[^\n]', "_", segment) if hidden else segment)

    while index < size:
        frame, nested = stack[-1], len(stack) > 1
        hide = nested and not keep_template_code
        if frame[0] == "code":
            match = CODE_TOKEN.search(text, index)
            if match is None:
                emit(text[index:], hide)
                break
            emit(text[index:match.start()], hide)
            token, index = match[0], match.end()
            if token == "//":
                end = text.find("\n", index)
                end = size if end < 0 else end
                out.append(" " * (end - match.start()))
                index = end
            elif token == "/*":
                level = 1
                while level:
                    inner = BLOCK_COMMENT_TOKEN.search(text, index)
                    if inner is None:
                        index = size
                        break
                    level += 1 if inner[0] == "/*" else -1
                    index = inner.end()
                out.append(re.sub(r'[^\n]', " ", text[match.start():index]))
            elif token in ('"""', '"'):
                emit(token, hide)
                # A multi-dollar string such as $$"..." needs this many $ in a row before it interpolates
                stack.append(["raw" if len(token) == 3 else "string", max(1, dollars_before(text, match.start()))])
            elif token == "'":
                cursor = index + 2 if text[index:index + 1] == "\\" else index + 1
                end = text.find("'", cursor)
                if end < 0 or "\n" in text[index:end]:
                    emit(token, hide)
                else:
                    emit("'", hide)
                    emit(text[index:end], True)
                    emit("'", hide)
                    index = end + 1
            elif token == "`":
                end = text.find("`", index)
                if end < 0 or "\n" in text[index:end]:
                    emit(token, hide)
                else:
                    emit("`" + re.sub(r'[(){}\[\]<>]', "_", text[index:end]) + "`", hide)
                    index = end + 1
            elif token == "{":
                frame[1] += 1
                emit(token, hide)
            elif nested and frame[1] == 0:
                stack.pop()
                # Blank the delimiters with spaces here: underscores would join the neighbouring identifier and break \b
                out.append(" " if keep_template_code else "_")
            else:
                frame[1] -= 1
                emit(token, hide)
        else:
            pattern = STRING_TOKEN if frame[0] == "string" else RAW_STRING_TOKEN
            match = pattern.search(text, index)
            if match is None:
                emit(text[index:], True)
                break
            emit(text[index:match.start()], True)
            token, index = match[0], match.end()
            if token == "\\":
                emit(text[match.start():index + 1], True)
                index += 1
            elif token == "${":
                if templates and dollars_before(text, match.start()) + 1 >= frame[1]:
                    out.append("  " if keep_template_code else "__")
                    stack.append(["code", 0])
                else:
                    emit(token, True)
            elif token == "\n":
                # A plain string never spans lines; go back to code so that broken source does not swallow the rest
                stack.pop()
                out.append(token)
            else:
                if frame[0] == "raw":
                    while text[index:index + 1] == '"':
                        index += 1
                stack.pop()
                emit(text[match.start():index], len(stack) > 1 and not keep_template_code)
    return "".join(out)


def next_significant(masked, index):
    match = NON_SPACE.search(masked, index)
    return masked[match.start():match.start() + 8] if match else ""


def find_body(masked, start, expression):
    """Return (kind, index) for the body that follows a declaration header."""
    depth, index, size = 0, start, len(masked)
    while index < size:
        character = masked[index]
        if character in "([":
            depth += 1
        elif character in ")]":
            if depth == 0:
                return None, index
            depth -= 1
        elif depth == 0:
            if character == "{":
                return "block", index
            if character in ";}":
                return None, index
            if (expression and character == "=" and masked[index + 1:index + 2] != "="
                    and masked[index - 1:index] not in ("=", "!", "<")):
                return "expression", index
            if character == "\n":
                line_start = masked.rfind("\n", 0, index) + 1
                current = masked[line_start:index].rstrip()
                if not (current.endswith((",", ":", "(", "->")) or not current.strip()
                        or HEADER_CONTINUES.match(next_significant(masked, index))):
                    return None, index
        index += 1
    return None, size


def expression_end(masked, start):
    depth, index, size, last = 0, start, len(masked), None
    while index < size:
        character = masked[index]
        if character in "([{":
            depth += 1
        elif character in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and character == ";":
            break
        elif character == '"' and masked.startswith('"""', index):
            # A text over several lines
            index = last = max(masked.find('"""', index + 3), index) + 2
        elif depth == 0 and character == "\n" and last is not None:
            line_start = masked.rfind("\n", 0, index) + 1
            current = masked[line_start:index]
            if current.strip() and not LINE_CONTINUES.search(current) and not INFIX_CONTINUES.search(current) and not ends_with_condition(
                    current) and not NEXT_LINE_CONTINUES.match(next_significant(masked, index)):
                break
        if not character.isspace():
            last = index
        index += 1
    return start if last is None else last


def ends_with_condition(line):
    """A branch may follow on the next line: the expression goes on when the condition of any `if` closes at the end of the line."""
    stripped = line.rstrip()
    return any(
        skip_balanced(stripped, condition.end() - 1, "(", ")") == len(stripped)
        for condition in CONDITION.finditer(stripped)
    )


def skip_balanced(masked, index, opening, closing):
    depth = 0
    while index < len(masked):
        character = masked[index]
        if character == opening:
            depth += 1
        elif character == closing and not (closing == ">" and masked[index - 1] == "-"):
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return index


def declaration(masked, start, pairs):
    """Parse the function that starts with `fun` at this offset; return (name, start of the body, end) or None."""
    index = start + 3
    while index < len(masked) and masked[index].isspace():
        index += 1
    if masked.startswith("interface", index):
        return None
    if masked[index:index + 1] == "<":
        index = skip_balanced(masked, index, "<", ">")
    while index < len(masked) and masked[index].isspace():
        index += 1
    receiver = ""
    if masked[index:index + 1] == "(":
        end = skip_balanced(masked, index, "(", ")")
        follow = RECEIVER_DOT.match(masked, end)
        if follow is None:
            return None
        receiver, index = masked[index:end] + ".", follow.end()
    open_paren, depth = None, 0
    for cursor in range(index, len(masked)):
        character = masked[cursor]
        if character == "<":
            depth += 1
        elif character == ">" and masked[cursor - 1] != "-":
            depth -= 1
        elif character == "(" and depth == 0:
            open_paren = cursor
            break
        elif character in "{}=;\n" and depth == 0:
            return None
    if open_paren is None:
        return None
    qualified = re.sub(r'\s+', "", receiver + masked[index:open_paren])
    name = qualified.rpartition(".")[2]
    if not name or not IDENTIFIER.fullmatch(name):
        return None
    close_paren = skip_balanced(masked, open_paren, "(", ")")
    kind, body = find_body(masked, close_paren, expression=True)
    if kind == "block":
        end = pairs.get(body)
        if end is None:
            return None
    elif kind == "expression":
        # Like the closing brace of a block, the end is the first character that no longer belongs to the body
        end = min(expression_end(masked, body + 1) + 1, len(masked))
    else:
        return None
    return name, body, end


def match_braces(masked):
    pairs, stack = {}, []
    for match in re.finditer(r'[{}]', masked):
        if match[0] == "{":
            stack.append(match.start())
        elif stack:
            pairs[stack.pop()] = match.start()
    return pairs
