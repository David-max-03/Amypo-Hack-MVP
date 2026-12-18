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
