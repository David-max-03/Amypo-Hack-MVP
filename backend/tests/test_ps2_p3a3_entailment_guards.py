"""P3-A3 PS2 reliability fix (N + E) entailment guards on the /verify path. See S/phase3/A3/PS2_RELIABILITY.md."""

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


# ---------------------------------------------------------------- N + E: entailment guards
class TestFixEntailmentGuards:
    def test_a_number_mismatch_on_a_different_predicate_is_not_about_the_claim(self):
        claim = "Water freezes at 0 degrees Celsius at standard atmospheric pressure."
        boiling = "Water has a boiling point of 100 degrees Celsius at standard atmospheric pressure."
        assert not sv._numeric_contradiction_is_about_the_claim(claim, boiling)
        assert sv._numeric_contradiction_is_about_the_claim(
            "The speed of light in a vacuum is 199,792,458 metres per second.",
            "The speed of light in a vacuum is exactly 299,792,458 metres per second.")
        assert sv._numeric_contradiction_is_about_the_claim(      # the sentence is contained in the claim
            "Billing API requests without a key are rejected with status 403.",
            "Requests without a key are rejected with status 401.")

    def test_swapped_comparison_roles_are_detected(self):
        assert sv._swapped_comparison("The mean is less sensitive to outliers than the median.",
                                      "The median is more robust to outliers than the mean, because ...")
        assert not sv._swapped_comparison("The median is less sensitive to outliers than the mean.",
                                          "The median is more robust to outliers than the mean.")
        assert not sv._swapped_comparison("A stack is LIFO.", "The median is more robust than the mean.")

    @needs_models
    def test_a_role_swapped_comparison_is_never_supported(self, warm):
        assert _status("The mean is less sensitive to outliers than the median.") != "supported"

    @needs_models
    def test_a_fact_the_corpus_does_not_state_is_not_contradicted_by_a_neighbouring_number(self, warm):
        assert _status("Water freezes at 0 degrees Celsius at standard atmospheric pressure.") != "contradicted"

    @needs_models
    def test_a_number_that_is_the_only_difference_is_still_contradicted(self, warm):
        assert _status("The speed of light in a vacuum is 199,792,458 metres per second.") == "contradicted"
        r = _verify("The Orion budget is $1,500,000 for 2025.",
                    source_context=["The Orion budget is $1,250,000 for 2025. The lead is Priya Nair."])
        assert r.verdict in {"misleading", "fabricated"}
