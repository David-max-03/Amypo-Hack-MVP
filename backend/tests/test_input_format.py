"""E1.2 Fix A': the input representation is read from the QUESTION, never from an answer.

No model, no sandbox: the resolver is a pure function of the question text and the seed
contract, and the instruction it produces carries no example values.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.answers import input_format, validator
from backend.app.answers.input_format import InputFormat, instruction, resolve

EVALUATED = json.loads((Path(__file__).parent / "fixtures" / "answer_reliability" / "evaluated_questions.json")
                       .read_text())["questions"]


# ----------------------------------------------------------------------
# The 19 evaluated questions (pinned, M1_2_E1_2_PLAN.md section 12.1)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("case", EVALUATED, ids=[c["id"] for c in EVALUATED])
def test_every_evaluated_question_resolves_as_pinned(case):
    fmt = resolve(case["question"])
    assert (fmt.kind, list(fmt.fields)) == (case["kind"], case["fields"])
    assert fmt.because.startswith("default:") == case["default"]
    assert fmt.because                                   # every decision names what decided it


def test_the_pinned_set_covers_every_kind_the_evaluation_needs():
    kinds = [c["kind"] for c in EVALUATED]
    assert (kinds.count("plain"), kinds.count("nodes_multi"), kinds.count("nodes")) == (1, 3, 15)
    assert sum(c["default"] for c in EVALUATED) == 3


# ----------------------------------------------------------------------
# Contradictory, silent, non-linked-list and plain cases
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "The linked list is represented as a list of integers. Return the new head of the reversed list.",
    "Each node contains an integer. The data is given as a Python list; reverse it.",
    "The input is represented as an array where each node has a value and a pointer to the next node.",
])
def test_explicit_contradictory_representations_are_ambiguous(question):
    fmt = resolve(question)
    assert fmt.kind == "ambiguous" and " vs " in fmt.because


@pytest.mark.parametrize("question", [
    "Write a function to reverse a singly linked list.",
    "Reverse a linked list of employee records.",
    "Implement a recursive function that reverses a linked list of integers and returns the reversed list.",
])
def test_a_silent_linked_list_defaults_to_nodes(question):
    fmt = resolve(question)
    assert fmt.kind == "nodes" and fmt.because.startswith("default:")


@pytest.mark.parametrize("question", [
    "Write a function to check whether a number is prime.",
    "Given a list of integers, return the second largest value.",
    "Reverse a string without using slicing.",
])
def test_a_question_with_no_linked_list_is_none(question):
    assert resolve(question) == InputFormat("none")


def test_the_seed_contract_decides_involvement_only():
    contract = SimpleNamespace(structure_anchor="linked list")
    assert resolve("Reverse the sequence of records.", contract).kind == "nodes"      # involved via the contract
    assert resolve("Reverse the records, represented as a list of integers.", contract).kind == "plain"  # question wins


def test_each_integer_is_a_node_inside_a_plain_definition_states_no_structure():
    q = ("The linked list is represented as a list of integers where each integer is a node in the list. "
         "Reverse the linked list and return the reversed list as a new list of integers.")
    assert resolve(q).kind == "plain"


# ----------------------------------------------------------------------
# Fields: nodes_multi only when fields and order are clear
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question, fields", [
    ("Each node contains an employee's name, ID, and department.", ("employee's name", "ID", "department")),
    ("Each node in the list holds the order number and the amount.", ("order number", "amount")),
    ("Each node has attributes for book title and author.", ("book title", "author")),
])
def test_clear_fields_give_nodes_multi_in_question_order(question, fields):
    fmt = resolve(question)
    assert fmt.kind == "nodes_multi" and fmt.fields == fields


@pytest.mark.parametrize("question", [
    "Given a singly linked list where each node contains a string representing a word, write a function to reverse it.",
    "Each node contains an integer, write an iterative function to reverse the list.",
    "Each node contains a value and a pointer to the next node.",                       # one field after the pointer
    "Each node contains the name and age. Each node contains the score and rank.",      # two clauses disagree
    "Each node stores data that should be reversed in place.",                          # not a list of fields
])
def test_unclear_or_single_fields_fall_back_to_single_payload_nodes(question):
    fmt = resolve(question)
    assert fmt.kind == "nodes" and fmt.fields == ()


# ----------------------------------------------------------------------
# Multi-parameter functions: which argument is the list (call contract)
# ----------------------------------------------------------------------
NODES = InputFormat("nodes", because='"each node contains"')


@pytest.mark.parametrize("params, heads", [
    (["linked_list"], [0]),                 # one parameter: it is the list, whatever its name
    (["head", "k"], [0]),                   # one list among scalars
    (["l1", "l2"], [0, 1]),                 # two lists
    (["data", "k"], None),                  # unclear which argument is the list
])
def test_the_linked_list_arguments_come_from_the_call_contract(params, heads):
    assert validator._list_heads(NODES, params) == heads
    assert validator._list_heads(InputFormat("plain", because="x"), params) == []


def test_an_unclear_list_argument_is_unverifiable_before_any_reference(monkeypatch):
    monkeypatch.setattr(validator.refs, "reference", lambda *a, **k: pytest.fail("no reference may be requested"))
    cand = validator.Candidate(id="q", question="Each node contains an integer. Rotate the list by k places.",
                               answer_key="def rotate(data, k):\n    return data\n", domain="programming",
                               topic="linked lists", difficulty="medium", question_type="coding",
                               learning_objective="rotate", variation_strategy="scenario")
    result = validator.validate_python(cand)
    assert result.status == "UNVERIFIABLE" and "unclear which of the arguments" in result.failure_reason


def test_a_contradictory_question_is_unverifiable_before_any_reference(monkeypatch):
    monkeypatch.setattr(validator.refs, "reference", lambda *a, **k: pytest.fail("no reference may be requested"))
    cand = validator.Candidate(id="q", question="The linked list is represented as a list of integers. Return the "
                                                "new head.",
                               answer_key="def rev(head):\n    return head\n", domain="programming",
                               topic="linked lists", difficulty="medium", question_type="coding",
                               learning_objective="reverse", variation_strategy="scenario")
    result = validator.validate_python(cand)
    assert result.status == "UNVERIFIABLE" and "contradictory input representations" in result.failure_reason


# ----------------------------------------------------------------------
# The instruction: explicit, and no example values for any kind
# ----------------------------------------------------------------------
FORMATS = [InputFormat("none"), InputFormat("plain", because="x"), InputFormat("nodes", because="x"),
           InputFormat("nodes_multi", fields=("student's ID", "name"), because="x")]


@pytest.mark.parametrize("fmt", FORMATS, ids=[f.kind for f in FORMATS])
def test_no_instruction_carries_example_values(fmt):
    rules = instruction(fmt, ["head"])
    assert not re.search(r"\d", rules) and "Alice" not in rules and "Bob" not in rules
    assert "Never use\n  values that are unrelated to the question" in rules


def test_each_kind_gets_its_own_explicit_instruction():
    assert "linked" not in instruction(InputFormat("none"), []).lower()
    plain = instruction(InputFormat("plain", because="x"), [])
    assert "ordinary Python lists" in plain and "plain\n  JSON list" in plain
    nodes = instruction(InputFormat("nodes", because="x"), ["head"])
    assert "The argument `head` is the head of a singly linked list of nodes" in nodes and "one value per node" in nodes
    multi = instruction(InputFormat("nodes_multi", fields=("student's ID", "name"), because="x"), ["head"])
    assert "in this order: student's ID, name" in multi and "[<student's ID>, <name>]" in multi
    two = instruction(InputFormat("nodes", because="x"), ["l1", "l2"])
    assert "Each of the arguments `l1`, `l2` is the head" in two


def test_the_instructions_of_the_evaluated_questions_name_their_fields():
    for case in EVALUATED:
        rules = instruction(resolve(case["question"]), ["head"])
        for f in case["fields"]:
            assert f in rules
        assert not re.search(r"\d", rules)


def test_the_resolver_reads_no_answer():
    # Its whole interface: the question and the seed contract.
    code = input_format.resolve.__code__
    assert list(code.co_varnames[:code.co_argcount]) == ["question", "contract"]
