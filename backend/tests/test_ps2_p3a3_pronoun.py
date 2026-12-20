"""P3-A3 PS2 reliability fix (B) pronoun-led corpus sentences on the /verify path. See S/phase3/A3/PS2_RELIABILITY.md."""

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


# ---------------------------------------------------------------- B: pronoun-led corpus sentences
class TestFixPronoun:
    def test_a_leading_pronoun_takes_the_previous_subject(self):
        got = sv._resolved_sentences("Insulin is a hormone made in the pancreas. It lowers blood glucose. "
                                     "Glucagon raises blood glucose.")
        assert got[1] == "Insulin lowers blood glucose."
        assert got[2] == "Glucagon raises blood glucose."

    def test_an_unclear_antecedent_leaves_the_sentence_alone(self):
        text = "The Riverside library opens at 9 am on weekdays. It is closed on Sundays."
        assert sv._resolved_sentences(text)[1] == "It is closed on Sundays."
        assert sv._resolved_sentences("It is important to test. It runs fast.") == \
            ["It is important to test.", "It runs fast."]

    @needs_models
    def test_the_sentence_that_says_the_opposite_is_now_read(self, warm):
        assert _status("Insulin raises blood glucose.") == "contradicted"
        assert _status("Insulin lowers blood glucose.") == "supported"

    @needs_models
    @pytest.mark.skipif(not hasattr(__import__("backend.app.ps2.response_analyzer", fromlist=["x"]),
                                    "classify_response_sentence"), reason="needs the typing fix (A) as well")
    def test_with_the_typing_fix_the_known_gap_pair_gets_different_verdicts(self, warm):
        wrong, right = _verify("Insulin raises blood glucose."), _verify("Insulin lowers blood glucose.")
        assert wrong.verdict in {"misleading", "fabricated"} and wrong.contradictions
        assert right.verdict not in {"misleading", "fabricated"}
