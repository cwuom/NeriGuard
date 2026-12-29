"""Write a piece of Python with braces, so that one reader of blocks is enough for all languages.

for x in items: assert x > 0 becomes for (x of items) { assert(x > 0); } and all(x > 0 for x in items) becomes items.every(lambda x: x > 0).
"""

import ast
import copy
import textwrap

from .python_tests import FUNCTION


class Chains(ast.NodeTransformer):
    """Turn what goes through a list into calls of that list."""

    def chain(self, node):
        """Return (the list with its conditions, the names of an element, the code for one) of a comprehension over one list, or None."""
        first = node.generators[0]
        if len(node.generators) > 1 or not isinstance(first.target, (ast.Name, ast.Tuple)):
            return None
        names = [first.target] if isinstance(first.target, ast.Name) else first.target.elts
        if not all(isinstance(one, ast.Name) for one in names):
            return None
        found = self.visit(first.iter)
        for condition in first.ifs:
            found = call(found, "filter", function(names, self.visit(condition)))
        return found, names, None if isinstance(node, ast.DictComp) else self.visit(node.elt)

    def visit_Call(self, node):
        name, given = node.func.id if isinstance(node.func, ast.Name) else "", node.args
        if name in ("all", "any") and len(given) == 1 and isinstance(given[0], (ast.GeneratorExp, ast.ListComp)) and (parts := self.chain(given[0])):
            return call(parts[0], "every" if name == "all" else "some", function(*parts[1:]))
        if name in ("filter", "map") and len(given) == 2 and not node.keywords:
            return call(self.visit(given[1]), name, self.visit(given[0]))
        return self.generic_visit(node)

    def visit_ListComp(self, node):
        parts = self.chain(node)
        if not parts:
            return self.generic_visit(node)
        found, names, element = parts
        return found if len(names) == 1 and isinstance(element, ast.Name) and element.id == names[0].id else call(found, "map", function(names, element))

    visit_GeneratorExp = visit_SetComp = visit_ListComp


def call(subject, name, code):
    return ast.Call(ast.Attribute(subject, name, ast.Load()), [code], [])


def function(names, body):
    return ast.Lambda(ast.arguments([], [ast.arg(one.id) for one in names], None, [], [], None, []), body)


def said(node):
    return " ".join(ast.unparse(ast.fix_missing_locations(Chains().visit(copy.deepcopy(node)))).split("\n")) if node is not None else ""


def block(statements, depth):
    return "{\n" + "".join(written(one, depth + 1) for one in statements) + "    " * depth + "}"


def written(node, depth=0):
    """Return a statement with braces."""
    space = "    " * depth
    if isinstance(node, FUNCTION):
        text = f"{'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}function {node.name}({', '.join(one.arg for one in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs))}) {block(node.body, depth)}"
    elif isinstance(node, ast.ClassDef):
        text = f"class {node.name} {block(node.body, depth)}"
    elif isinstance(node, (ast.For, ast.AsyncFor)):
        text = f"for ({said(node.target).strip('()')} of {said(node.iter)}) {block(node.body, depth)}{f' {block(node.orelse, depth)}' if node.orelse else ''}"
    elif isinstance(node, ast.While):
        text = f"while ({said(node.test)}) {block(node.body, depth)}"
    elif isinstance(node, ast.If):
        text = f"if ({said(node.test)}) {block(node.body, depth)}{f' else {block(node.orelse, depth)}' if node.orelse else ''}"
    elif isinstance(node, (ast.With, ast.AsyncWith)):
        text = f"with ({', '.join(said(one.context_expr) for one in node.items)}) {block(node.body, depth)}"
        kept = [(said(one.optional_vars), said(one.context_expr)) for one in node.items if one.optional_vars is not None]
        text = "".join(f"{name} = {value};\n{space}" for name, value in kept) + text
    elif isinstance(node, (ast.Try, getattr(ast, "TryStar", ast.Try))):
        # What stands in else runs when nothing was raised, like the rest of the body
        text = f"try {block([*node.body, *node.orelse], depth)}" + "".join(
            f" catch ({said(one.type) or 'BaseException'}{f' as {one.name}' if one.name else ''}) {block(one.body, depth)}" for one in node.handlers) + (f" finally {block(node.finalbody, depth)}" if node.finalbody else "")
    elif isinstance(node, getattr(ast, "Match", ())):
        text = f"when ({said(node.subject)}) {{\n" + "".join(f"{space}    if (matches) {block(one.body, depth + 1)}\n" for one in node.cases) + f"{space}}}"
    elif isinstance(node, ast.Assert):
        # A generator is an object, and that is always true
        text = "assert([generator]);" if isinstance(node.test, ast.GeneratorExp) else f"assert({said(node.test)});"
    elif isinstance(node, ast.Raise):
        text = f"throw {said(node.exc)};"
    elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Return, ast.Expr)):
        value = said(node.value)
        before = " = ".join(said(one).strip("()") for one in node.targets) + " =" if isinstance(node, ast.Assign) else f"{said(node.target)} =" if isinstance(node, ast.AnnAssign) else "return" if isinstance(node, ast.Return) else ""
        text = f"{said(node)};" if isinstance(node, ast.AugAssign) else f"{before} {value};".strip()
    else:
        text = f"{said(node)};"
    return f"{space}{text}\n"


def with_braces(source):
    """Return a piece of Python with braces, or None when it cannot be read."""
    try:
        return "".join(written(one) for one in ast.parse(textwrap.dedent(source)).body)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None



def decorators(head):
    """Return the decorators in front of a Python test, one text for each."""
    try:
        return [said(one) for one in ast.parse(f"{textwrap.dedent(head).strip()}\ndef test():\n    pass\n").body[-1].decorator_list] if "@" in head else []
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
