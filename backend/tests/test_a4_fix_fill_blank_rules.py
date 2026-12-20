"""P3-A4 fix_fill_blank_rules: A3-D6 (one blank only) and A3-D7 (key not given away)."""

from __future__ import annotations

import pytest

from backend.app.ps8 import assessment as A

from .test_assessment import RoutingFake, blank, request


def _validate(question, key):
    return A.validate_item("fill_in_blank", {"question": question, "answer_key": key}, [])


@pytest.mark.parametrize("question", ["The ____ points to the ____ of the list.",
                                      "A ____ is LIFO and a ____ is FIFO; both are ____."])
def test_more_than_one_blank_is_rejected(question):
    item, reasons = _validate(question, "head")
    assert item is None and "blanks; write exactly one" in reasons[0]


@pytest.mark.parametrize("question,key", [
    ("A stack follows ____ (LIFO) ordering of elements.", "LIFO"),
    ("An object keeps moving in the same direction unless a force changes its ____ (direction).", "direction"),
    ("In Python, a list comprehension such as [x*2 for x in xs] builds a new ____; a new list is returned.", "list"),
    ("The ____ of a binary heap, called the Root, holds the minimum.", "root."),
])
def test_key_given_away_in_the_sentence_is_rejected(question, key):
    item, reasons = _validate(question, key)
    assert item is None and "already appears in the sentence" in reasons[0]


@pytest.mark.parametrize("question,key", [
    ("A stack removes the ____ element first.", "most recently added"),
    ("Water boils at ____ degrees Celsius at sea level.", "100"),
    ("The ____ keyword defines a function in Python.", "def"),        # "def" only inside "defines": not a word match
    ("The time complexity of binary search is ____.", "O(log n)"),
    ("Bob has 12 apples and eats 10, leaving ____.", "2"),            # short keys are not checked
])
def test_valid_single_blank_items_pass(question, key):
    item, reasons = _validate(question, key)
    assert reasons == [] and item["answer_key"] == key


def test_multi_blank_output_is_regenerated_not_delivered(temp_data_dir):
    fake = RoutingFake(scripted={"fill_in_blank": [{"question": "The ____ points to the ____ node.",
                                                    "answer_key": "head", "subtopic": "x"}]})
    asmt, _ = A.generate_assessment(request(total_questions=1, question_types=["fill_in_blank"]), client=fake)
    [q] = asmt.questions
    assert q.question.count("____") == 1 and asmt.timings_ms["regenerations"] == 1
    assert "blanks; write exactly one" in fake.prompts[1]


def test_prompt_proposal_asks_for_a_statement_with_one_blank():
    slot = A.Slot(index=0, difficulty="easy", question_type="fill_in_blank")
    prompt = A.build_prompt(slot, "Stacks", "Data Structures", [], [])
    assert "not a question" in prompt and "exactly one blank" in prompt and "Example:" in prompt
