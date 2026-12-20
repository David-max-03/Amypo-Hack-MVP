"""P3-A4 fix_fill_numeric: A3-D2 - fill-in numbers are compared by value."""

from __future__ import annotations

import pytest

from backend.app.ps8 import assessment as A

from .test_assessment import RoutingFake, blank, request


def _check(key, solver):
    slot = A.Slot(index=0, difficulty="easy", question_type="fill_in_blank")
    item = {"question": "The expected value of the game is ____ points.", "answer_key": key, "options": None}
    return A.check_answer(item, slot, "Probability", "mathematics", verify=True,
                          client=RoutingFake(solver_blank=solver))


@pytest.mark.parametrize("key,solver", [("3", "3.0"), ("0.5", ".5"), ("1000", "1e3"), ("2.50", "2.5"),
                                        ("1,000", "1000.0"), ("1/2", "0.5"), ("-4", "-4.00"), ("12", "12.0")])
def test_same_value_is_verified(key, solver):
    check = _check(key, solver)
    assert check.status == "verified" and "same value" in check.reason


@pytest.mark.parametrize("key,solver", [("12", "13"), ("0.5", "0.55"), ("1/2", "1/3"),
                                        ("1000", "1e4"), ("3", "3.0000001"),
                                        # the text comparison drops signs and points: these were VERIFIED before
                                        ("1.5", "15"), ("-4", "4"), ("0.25", "25")])
def test_different_values_still_fail(key, solver):
    assert _check(key, solver).status == "failed"


@pytest.mark.parametrize("key,solver", [("nan", "nan"), ("infinity", "inf"), ("5 cm", "5"), ("x = 3", "3")])
def test_non_numbers_are_not_judged_by_value(key, solver):
    check = _check(key, solver)
    assert "same value" not in (check.reason or "")
    if key == "nan":  # textually identical words still verify by the normal text comparison
        assert check.status == "verified"
    else:
        assert check.status == "unverifiable"


def test_numerically_equal_key_is_delivered_not_regenerated(temp_data_dir):
    fake = RoutingFake(scripted={"fill_in_blank": [blank(1, key="0.50")]}, solver_blank=".5")
    asmt, _ = A.generate_assessment(request(total_questions=1, question_types=["fill_in_blank"],
                                            verify_answer_keys=True), client=fake)
    [q] = asmt.questions
    assert q.answer_check.status == "verified" and q.answer_key == "0.50"
    assert asmt.timings_ms["regenerations"] == 0
