"""P3-A4 fix_mcq_formats: A3-D4, A3-D5, A3-D11."""

from __future__ import annotations

import pytest

from backend.app.ps8 import assessment as A

from .test_assessment import RoutingFake, mcq, request

OPTS = ["Alpha option", "Bravo option", "Charlie option", "Delta option"]


@pytest.mark.parametrize("key", ["Answer: B", "answer - b", "The answer is B", "The correct answer is (B)",
                                 "Correct option: B", "Choice B", "B)Bravo option", "(B)Bravo option"])
def test_more_key_spellings_designate_the_option(key):
    assert A.normalise_mcq_key(key, OPTS) == "Bravo option"


@pytest.mark.parametrize("key", ["B)Charlie option", "The answer is E", "Answer: AB", "answers B", "Bravo",
                                 "B) Charlie option", "E", "AB", ""])
def test_still_rejected(key):
    assert A.normalise_mcq_key(key, OPTS) is None


def test_unspaced_letters_are_stripped_and_unlettered_texts_untouched():
    assert A.strip_option_letters(["A)one", "B)two", "C)three", "D)four"]) == ["one", "two", "three", "four"]
    assert A.strip_option_letters(["(A)one", "(B)two", "(C)three", "(D)four"]) == ["one", "two", "three", "four"]
    # not lettered A-D in order: left alone
    kept = ["C++ is compiled", "A.I. learns", "B-trees", "D-day"]
    assert A.strip_option_letters(kept) == kept


@pytest.mark.parametrize("option", ["All of the above", "None of the above.", "Both A and B", "A and C",
                                    "Neither A nor B", "A, B and C", "Only B and D", "all of the following"])
def test_positional_options_are_detected(option):
    assert A._POSITIONAL_RE.search(option)


@pytest.mark.parametrize("option", ["Vitamin A and B12", "A balanced tree", "Both stacks and queues",
                                    "Above average load", "None", "Breadth-first search"])
def test_ordinary_options_are_not_positional(option):
    assert not A._POSITIONAL_RE.search(option)


def test_items_with_positional_options_keep_their_order(temp_data_dir):
    items = []
    for i in range(1, 7):
        item = mcq(i, key="All of the above")
        item["options"] = ["Alpha option", "Bravo option", "Charlie option", "All of the above"]
        items.append(item)
    fake = RoutingFake(scripted={"mcq": items}, solver_mcq="D")
    asmt, _ = A.generate_assessment(request(total_questions=6, question_types=["mcq"], verify_answer_keys=True),
                                    client=fake)
    assert len(asmt.questions) == 6
    for q in asmt.questions:
        assert q.options[3] == "All of the above" and q.answer_check.status == "verified"


def test_ordinary_items_are_still_shuffled(temp_data_dir):
    asmt, _ = A.generate_assessment(request(total_questions=8, question_types=["mcq"]), client=RoutingFake())
    assert len({q.options.index("Alpha option") for q in asmt.questions}) > 1
