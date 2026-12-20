"""The input representation a question defines for its list arguments (E1.2 Fix A').

A reference model left to decide for itself whether a "linked list" means a plain Python
list or a chain of nodes often decides one way for its inputs and the other way for its
code. So the representation is read here - deterministically, with no model call - from
the QUESTION (and the seed contract), and handed to the reference model as an explicit
instruction. The answer's code never decides it.

Kinds:
  none         the question involves no linked list: inputs as before
  plain        ordinary Python lists
  nodes        a singly linked list of nodes, one value per node
  nodes_multi  nodes holding several fields, in the order the question states them
  ambiguous    the question states contradictory representations: not checked
"""

from __future__ import annotations

import ast
import keyword
import re
from dataclasses import dataclass

_INVOLVED = re.compile(r"\blinked[- ]lists?\b|\bnodes?\b|\bListNode\b", re.I)

_KIND = r"(?:an?\s+)?(?:new\s+)?(?:plain\s+|ordinary\s+|regular\s+|python\s+)?"
# Explicit statements that the data are ordinary Python lists.
_PLAIN = [
    re.compile(rf"\brepresented\s+as\s+{_KIND}(?:list|array)s?\b", re.I),
    re.compile(rf"\b(?:given|passed|provided)\s+as\s+{_KIND}(?:list|array)s?\b", re.I),
    re.compile(rf"\bas\s+{_KIND}list\s+of\b", re.I),
    re.compile(r"\bpython\s+lists?\b", re.I),
]
# Explicit statements of node STRUCTURE - not the bare word "node" ("each integer is a
# node in the list" inside a plain-list definition states no structure).
_NODE = [
    re.compile(r"\beach\s+node\b(?:\s+in\s+the\s+(?:linked\s+)?list)?\s+(?:contains?|has|holds?|stores?|represents?)\b",
               re.I),
    re.compile(r"\b(?:represented|stored|kept)\s+(?:as|in)\s+an?\s+node\b", re.I),
    re.compile(r"\bhead\b", re.I),
    re.compile(r"\bpointer\s+to\s+the\s+next\b|\bnext\s+pointer\b|\.next\b", re.I),
    re.compile(r"\bListNode\b|\bnode\s+class\b"),
]
# "each node contains X and Y" - the only clause fields are read from.
_FIELDS = re.compile(r"\beach\s+node\b(?:\s+in\s+the\s+(?:linked\s+)?list)?\s+(?:contains|holds|stores|has)\s+"
                     r"(?:(?:the\s+)?(?:attributes|fields)\s+(?:for|of)\s+)?(?P<f>[^.;:\n]+)", re.I)
_POINTER_PART = re.compile(r"\b(?:pointer|reference|link)\b|\bnext\s+(?:node|pointer|element)\b", re.I)
_DETERMINERS = {"a", "an", "the", "its", "their", "his", "her", "each", "one"}
_NOT_A_FIELD = {"to", "that", "which", "where", "who", "write", "return", "returns", "reverse", "function", "should",
                "must", "will", "is", "are", "be", "list"}
_ING_NOUNS = {"string", "thing", "rating", "ranking", "heading", "setting", "building", "ending"}


@dataclass(frozen=True)
class InputFormat:
    kind: str
    fields: tuple[str, ...] = ()
    because: str = ""

    @property
    def linked(self) -> bool:
        return self.kind in ("nodes", "nodes_multi")

    def describe(self) -> str:
        what = {"plain": "plain Python lists", "nodes": "linked-list nodes",
                "nodes_multi": f"linked-list nodes holding {', '.join(self.fields)}",
                "ambiguous": "contradictory", "none": "no linked list"}[self.kind]
        return f"{what} ({self.because})" if self.because else what


def _first(patterns: list[re.Pattern], text: str) -> str | None:
    for p in patterns:
        m = p.search(text)
        if m:
            return m.group(0)
    return None


def _field(part: str) -> str | None:
    """A short noun phrase naming one field, or None if `part` is not clearly one."""
    words = part.split()
    while words and words[0].lower() in _DETERMINERS:
        words = words[1:]
    if not 1 <= len(words) <= 4:
        return None
    for w in words:
        lw = w.lower().strip("'’")
        if not re.fullmatch(r"[a-z][\w'’-]*", lw) or lw in _NOT_A_FIELD \
                or (lw.endswith("ing") and lw not in _ING_NOUNS):
            return None
    return " ".join(words)


def _fields(question: str) -> tuple[str, ...] | None:
    """The node fields, in order, when ONE clause states them clearly; None otherwise."""
    found = []
    for m in _FIELDS.finditer(question):
        parts = [p for p in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", m.group("f").strip()) if p.strip()]
        parts = [p for p in parts if not _POINTER_PART.search(p)]
        fields = [_field(p) for p in parts]
        if not parts or any(f is None for f in fields):
            return None
        found.append(tuple(fields))
    if len(set(found)) != 1:
        return None
    return found[0]


def resolve(question: str, contract=None) -> InputFormat:
    """The representation the question defines. Reads the question text and the seed
    contract only - never an answer."""
    text = question or ""
    anchor = getattr(contract, "structure_anchor", None) or ""
    if not (_INVOLVED.search(text) or _INVOLVED.search(anchor)):
        return InputFormat("none")
    plain, node = _first(_PLAIN, text), _first(_NODE, text)
    if plain and node:
        return InputFormat("ambiguous", because=f'"{plain}" vs "{node}"')
    if plain:
        return InputFormat("plain", because=f'"{plain}"')
    because = f'"{node}"' if node else "default: a linked list, no representation stated"
    fields = _fields(text)
    if fields and len(fields) >= 2:
        return InputFormat("nodes_multi", fields=fields, because=because)
    return InputFormat("nodes", because=because)


# ----------------------------------------------------------------------
# The instruction given to the reference model - no example values at all
# ----------------------------------------------------------------------
_ARGS = "- Each input is a JSON array holding the arguments in order, one element per parameter."
_VALUES = ("- Choose values of the types the question uses and within its constraints. Never use\n"
           "  values that are unrelated to the question.")


def instruction(fmt: InputFormat, heads: list[str]) -> str:
    """The input rules for the reference prompt. `heads` names the linked-list arguments."""
    rules = [_ARGS]
    if fmt.kind == "plain":
        rules.append("- The question's lists are ordinary Python lists. Write every list argument as a plain\n"
                     "  JSON list, and write your code for plain Python lists (never {\"linked_list\": ...}).")
    elif fmt.linked:
        who = (f"The argument `{heads[0]}` is" if len(heads) == 1
               else "Each of the arguments " + ", ".join(f"`{h}`" for h in heads) + " is")
        per = "one entry per node" if fmt.kind == "nodes_multi" else "one value per node"
        rules.append(f"- {who} the head of a singly linked list of nodes. Write it as\n"
                     f"  {{\"linked_list\": [...]}} holding the nodes from head to tail, {per}\n"
                     "  ({\"linked_list\": []} is the empty list). It is converted to nodes: your code receives\n"
                     "  the head node (None when the list is empty) and follows .next. Never write it as a\n"
                     "  plain list.")
        if fmt.kind == "nodes_multi":
            names = ", ".join(fmt.fields)
            slots = ", ".join(f"<{f}>" for f in fmt.fields)
            rules.append(f"- Each node holds these fields, in this order: {names}. Write each node as\n"
                         f"  [{slots}].")
    rules.append(_VALUES)
    return "\n".join(rules)


NONE_RULES = instruction(InputFormat("none"), [])


# ----------------------------------------------------------------------
# The node class a question defines (E1.3 Stage A2, RC2)
# ----------------------------------------------------------------------
# A question that defines its own node class ("class TaskNode: def __init__(self, task_id,
# next_task=None): ...") fixes the node type both the answer and the reference work on.
# The class is read here - by regex and AST parsing only, nothing in the question is ever
# executed - and the sandbox writes an equivalent class from the extracted NAMES alone.
_LINK_PARAM = re.compile(r"^(?:next|nxt|link)", re.I)
_FENCED_CODE = re.compile(r"```[\w+-]*[ \t]*\n?(.*?)```", re.S)
# The one-sentence form, which is not valid Python: "class TaskNode: def __init__(self,
# task_id, next_task=None): self.task_id = task_id, self.next_task = next_task".
_INLINE_CLASS = re.compile(r"\bclass\s+([A-Za-z_]\w*)\s*(?:\(\s*(?:object)?\s*\))?\s*:\s*"
                           r"def\s+__init__\s*\(\s*self\s*(?:,([^()]*))?\)\s*:")
_INLINE_BODY_END = re.compile(r"`|\n|\.(?=\s|$)|\bclass\s")
_SELF_ASSIGN = re.compile(r"\bself\.([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\b(?!\s*[.(\[])")


@dataclass(frozen=True)
class NodeParam:
    name: str
    attr: str                    # the attribute the constructor stores it in
    has_default: bool = False
    default: object = None       # a literal: None, bool, int, float or str


@dataclass(frozen=True)
class NodeContract:
    """A question-defined node class: its constructor parameters in order, the link
    attribute, and the attributes holding the node's values (constructor order)."""
    class_name: str
    params: tuple[NodeParam, ...]
    pointer: str
    payload_fields: tuple[str, ...]

    @property
    def pointer_param(self) -> str:
        return next(p.name for p in self.params if p.attr == self.pointer)

    def job(self) -> dict:
        """The JSON form the sandbox receives (names and literal defaults only)."""
        params = []
        for p in self.params:
            entry = {"name": p.name, "attr": p.attr}
            if p.has_default:
                entry["default"] = p.default
            params.append(entry)
        return {"class_name": self.class_name, "pointer": self.pointer, "pointer_param": self.pointer_param,
                "payload_fields": list(self.payload_fields), "params": params}


def _literal_default(node: ast.expr) -> tuple[bool, object]:
    try:
        value = ast.literal_eval(node)
    except Exception:
        return False, None
    if value is None or isinstance(value, (bool, int, float, str)):
        return True, value
    return False, None


def _contract_from(name: str, init: ast.FunctionDef, assigned: dict[str, str]) -> NodeContract | None:
    """The contract of one class from its __init__ (AST) and the `self.attr = param`
    assignments read from its body; None unless exactly one parameter is the link."""
    args = init.args
    if args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs:
        return None
    positional = args.args[1:]  # without self
    if not positional or init.args.args[0].arg != "self":
        return None
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    params = []
    for arg, default in zip(positional, defaults):
        if not arg.arg.isidentifier() or keyword.iskeyword(arg.arg):
            return None
        attr = assigned.get(arg.arg, arg.arg)
        if not attr.isidentifier() or keyword.iskeyword(attr):
            return None
        if default is None:
            params.append(NodeParam(arg.arg, attr))
        else:
            ok, value = _literal_default(default)
            if not ok:
                return None
            params.append(NodeParam(arg.arg, attr, True, value))
    links = [p for p in params if _LINK_PARAM.match(p.name) and p.has_default and p.default is None]
    if len(links) != 1:
        return None
    payload = tuple(p.attr for p in params if p is not links[0])
    if not payload or len(set(p.attr for p in params)) != len(params):
        return None
    return NodeContract(name, tuple(params), links[0].attr, payload)


def _assignments(body: list[ast.stmt]) -> dict[str, str]:
    """param -> attribute, from `self.attr = param` statements."""
    out: dict[str, str] = {}
    for stmt in body:
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Attribute)
                and isinstance(stmt.targets[0].value, ast.Name) and stmt.targets[0].value.id == "self"
                and isinstance(stmt.value, ast.Name)):
            out.setdefault(stmt.value.id, stmt.targets[0].attr)
    return out


def _fenced_classes(text: str) -> list[NodeContract | None]:
    found = []
    for block in _FENCED_CODE.findall(text):
        try:
            tree = ast.parse(block)
        except SyntaxError:
            continue
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
            init = next((f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name == "__init__"), None)
            if init is not None:
                found.append((cls.name, _contract_from(cls.name, init, _assignments(init.body))))
    return found


def _inline_classes(text: str) -> list[tuple[str, NodeContract | None]]:
    found = []
    for m in _INLINE_CLASS.finditer(text):
        try:  # only the parameter list is parsed - as a function signature, never run
            init = ast.parse(f"def __init__(self, {m.group(2) or ''}): pass").body[0]
        except SyntaxError:
            found.append((m.group(1), None))
            continue
        rest = text[m.end():]
        end = _INLINE_BODY_END.search(rest)
        body = rest[: end.start()] if end else rest
        assigned: dict[str, str] = {}
        for attr, param in _SELF_ASSIGN.findall(body):
            assigned.setdefault(param, attr)
        found.append((m.group(1), _contract_from(m.group(1), init, assigned)))
    return found


def node_contract(question: str) -> NodeContract | None:
    """The node class the question defines, or None: none defined, none with exactly one
    link parameter (next..., nxt..., link... defaulting to None), or several that differ."""
    text = question or ""
    # Fenced code is read by the AST; the inline form only outside it.
    found = _fenced_classes(text) + _inline_classes(_FENCED_CODE.sub(" ", text))
    contracts = {c for _name, c in found if c is not None}
    if len(contracts) != 1:
        return None
    return contracts.pop()
