"""P3-A3 PS2 reliability fix (D) numbers with thousands separators on the /verify path. See S/phase3/A3/PS2_RELIABILITY.md."""

from __future__ import annotations

import pytest

from backend.app.core.entailment import entailment
from backend.app.ps2 import contradiction, engine, source_verification as sv
from backend.app.schemas import Claim

needs_models = pytest.mark.skipif(not entailment.available, reason="the local entailment model is not installed")


@pytest.fixture(scope="module")
def warm():
    from backend.app.core.embeddings import embeddings

    embeddings.warm_up()
    entailment.warm_up()


def _verify(text: str, **kw):
    return engine.verify_text(text, answer_text=text, **kw)


def _status(text: str, claim_type: str = "factual") -> str:
    return sv.verify_claim(Claim(text=text, claim_type=claim_type, start=0, end=len(text))).status


# ---------------------------------------------------------------- D: numbers with commas
class TestFixNumbers:
    def test_a_thousands_separated_number_is_one_number(self):
        assert sv._specifics("light travels 299,792,458 metres per second")[1] == {"299792458"}
        assert sv._specifics("values 1,2 and 3")[1] == {"1", "2", "3"}               # a list is not a number
        assert not sv._states_the_same_specifics("about 300,000 km", "exactly 299,792,458 metres")

    def test_comma_numbers_with_units_conflict_in_the_word_level_rule(self):
        assert contradiction._numeric_conflict("Light travels 300,000 km per second.",
                                               "Light travels 150,000 km per second.")
        assert contradiction._numeric_conflict("It is 300,000 km away.", "It is 300000 km away.") is None
