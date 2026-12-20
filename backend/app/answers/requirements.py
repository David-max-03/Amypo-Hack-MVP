"""Explicit behavioural requirements a coding question states (E1.3 Stage A1, RC1).

Comparing outputs with a model-written reference cannot check a requirement the reference
model ignores: for "the original list must remain unchanged" every captured reference
modified the list too. So the requirements are read here - deterministically, with no
model call, from the QUESTION only (never from an answer) - and checked against the
answer's own behaviour in the sandbox (see validator.py).

  preserve_inputs  the question says the input must not be modified
  must_return      the question says the result (the sorted/reversed/new list ...) is returned
  in_place         the question says the work is done in place

Patterns are narrow on purpose: a clause that is not clearly one of these is not read, and
a question that asks for both an unchanged input and in-place work is contradictory, so
neither requirement is checked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The input as the object of a clause: "the original list", "the input array", "the given
# linked list's nodes", "the list".
_INPUT_OBJECT = (r"(?:the\s+)?(?:(?:original|input|given)(?:\s+(?:linked\s+)?"
                 r"(?:list|array|queue|nodes?|input|argument|data))?(?:'s\s+nodes)?"
                 r"|(?:linked\s+)?(?:list|array)(?:'s\s+nodes)?)\b"
                 # "the linked list class" is the class definition, not the input.
                 r"(?!\s+(?:class|definition|implementation|type)\b)")
_MODIFY = r"(?:modify|modifies|modifying|change|changes|changing|alter|alters|altering|mutate|mutates|mutating)"
_MODIFIED = r"(?:modified|changed|altered|mutated)"

_PRESERVE = [
    # "The function must not modify the original list's nodes", "should not change the input".
    re.compile(rf"\b(?:(?:must|should|shall|may|do|does)\s+not|cannot|can\s+not|(?:is|are)\s+not\s+allowed\s+to)"
               rf"\s+{_MODIFY}\s+{_INPUT_OBJECT}", re.I),
    re.compile(rf"\b(?:must|should|shall|do|does)n[’']t\s+{_MODIFY}\s+{_INPUT_OBJECT}", re.I),
    re.compile(rf"\bnever\s+{_MODIFY}\s+{_INPUT_OBJECT}", re.I),
    # "The original list must not be modified", "the input array should remain unchanged".
    re.compile(r"\bthe\s+(?:original|input|given)\s+(?:linked\s+)?(?:list|array|queue)(?:'s\s+nodes)?\s+"
               rf"(?:must|should|shall|is\s+to|has\s+to)\s+(?:not\s+be\s+{_MODIFIED}|remain\s+"
               r"(?:unchanged|unmodified|intact|unaltered)|stay\s+(?:unchanged|unmodified|intact))\b", re.I),
    # "without modifying the original list".
    re.compile(rf"\bwithout\s+(?:modifying|changing|altering|mutating)\s+{_INPUT_OBJECT}", re.I),
]

_RESULT_NOUN = r"(?:linked\s+list|list|array|head)"
_RESULT_ADJ = r"(?:sorted|reversed|new|resulting|merged)"
_MUST_RETURN = [
    # "return the sorted array", "returns the new head of the reversed list".
    re.compile(rf"\breturns?\s+the\s+{_RESULT_ADJ}\s+(?:{_RESULT_ADJ}\s+)?{_RESULT_NOUN}\b", re.I),
    # "returns the head of the reversed list".
    re.compile(rf"\breturns?\s+the\s+head\s+of\s+the\s+{_RESULT_ADJ}\s+(?:linked\s+)?list\b", re.I),
    # "return a new sorted list", "returns a new linked list".
    re.compile(rf"\breturns?\s+an?\s+new\s+(?:(?:sorted|reversed)\s+)?(?:linked\s+list|list|array)\b", re.I),
    # "a new list should be returned".
    re.compile(r"\ban?\s+new\s+(?:(?:sorted|reversed)\s+)?(?:linked\s+list|list|array)\s+"
               r"(?:should|must|is\s+to)\s+be\s+returned\b", re.I),
]

_IN_PLACE = [
    re.compile(r"\bin[- ]place\b", re.I),
    re.compile(r"\bmodif(?:y|ies|ying)\s+the\s+(?:linked\s+)?(?:list|array)\s+directly\b", re.I),
    re.compile(r"\bwithout\s+creating\s+(?:any\s+)?new\s+nodes\b", re.I),
]


@dataclass(frozen=True)
class Requirements:
    preserve_inputs: bool = False
    must_return: bool = False
    in_place: bool = False
    evidence: str = ""

    @property
    def any(self) -> bool:
        return self.preserve_inputs or self.must_return


def _first(patterns: list[re.Pattern], text: str) -> str | None:
    for p in patterns:
        m = p.search(text)
        if m:
            return m.group(0).strip()
    return None


def read(question: str) -> Requirements:
    """The explicit requirements of `question`. Reads the question text only."""
    text = re.sub(r"\s+", " ", question or "")
    preserve, must_return, in_place = _first(_PRESERVE, text), _first(_MUST_RETURN, text), _first(_IN_PLACE, text)
    if preserve and in_place:
        return Requirements(in_place=True,
                            evidence=f'contradictory requirements, not checked ("{preserve}" vs "{in_place}")')
    if in_place:
        # An in-place algorithm may return nothing: no return contract is applied.
        return Requirements(in_place=True, evidence=f'"{in_place}"')
    shown = "; ".join(f'"{c}"' for c in (preserve, must_return) if c)
    return Requirements(preserve_inputs=bool(preserve), must_return=bool(must_return), evidence=shown)
