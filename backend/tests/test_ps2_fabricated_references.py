"""PS2: fabricated references are classified "fabricated", not "unverifiable".

The official statement asks the verifier to "detect incorrect or fabricated references and
citations" and to classify a response as trustworthy, partially reliable, misleading,
fabricated or unverifiable. Before this change the demo response "According to the 2019
Stanford Algorithms Report, this approach is 47.3% faster ..." was flagged with reasons
but classified "unverifiable" - the class for content the corpus simply does not cover.

A fabricated reference is now a citation claim that attributes a precise figure to a named
source (both in the same sentence) which no trusted source - the reference corpus or the
caller's source_context - confirms or even mentions. It caps the score inside the
fabricated band (so the verdict and the score never disagree). Everything else is
unchanged: a citation without a precise figure, a bare figure, a citation the trusted
sources confirm or name, and grounded content are never "fabricated" through this rule.
"""

from __future__ import annotations

import json

import pytest

from backend.app.config import settings
from backend.app.core.entailment import entailment
from backend.app.ps2 import hallucination_detector, reliability_scoring
from backend.app.ps2.engine import verify_text
from backend.app.ps2.source_verification import ClaimVerification
from backend.app.schemas import Claim
from backend.tests.conftest import REPO_ROOT

STANFORD = ("According to the 2019 Stanford Algorithms Report, this approach is 47.3% faster than the recursive "
            "version on modern CPUs.")
DEMO = {c["id"]: c for c in json.loads(
    (REPO_ROOT / "data" / "demo" / "problematic_responses.json").read_text())["cases"]}


def _v(text: str, status: str, claim_type: str = "citation") -> ClaimVerification:
    return ClaimVerification(claim=Claim(text=text, claim_type=claim_type, start=0, end=len(text)), status=status,
                             similarity=0.5, keyword_grounding=0.2, entry=None, detail="test")


class TestTheRule:
    """hallucination_detector.fabricated_references on hand-built verifications (no model)."""

    @pytest.mark.parametrize("status", ["unsupported", "partially_supported"])
    def test_an_unconfirmed_attributed_precise_figure_is_a_fabricated_reference(self, status):
        assert len(hallucination_detector.fabricated_references([_v(STANFORD, status)])) == 1

    @pytest.mark.parametrize("status", ["supported", "contradicted"])
    def test_a_confirmed_or_contradicted_citation_is_not(self, status):
        assert hallucination_detector.fabricated_references([_v(STANFORD, status)]) == []

    @pytest.mark.parametrize("text", [
        "According to the 2019 Stanford Algorithms Report, iterative reversal is faster than recursion.",  # no figure
        "Iterative reversal is 47.3% faster than the recursive version on modern CPUs.",                  # no source
        "Binary search runs in O(log n) time [3].",                                                       # numbered ref
    ])
    def test_one_fingerprint_alone_is_not_enough(self, text):
        assert hallucination_detector.fabricated_references([_v(text, "unsupported")]) == []

    def test_only_citation_claims_are_considered(self):
        assert hallucination_detector.fabricated_references([_v(STANFORD, "unsupported", "factual")]) == []

    @pytest.mark.parametrize("trusted", [
        "The 2019 Stanford Algorithms Report compares list reversal techniques.",   # names the source
        "Benchmarks found the iterative version 47.3% faster.",                     # states the figure
    ])
    def test_a_reference_a_trusted_text_names_or_quantifies_is_not_fabricated(self, trusted):
        assert hallucination_detector.fabricated_references([_v(STANFORD, "unsupported")], [trusted]) == []

    def test_an_unrelated_trusted_text_changes_nothing(self):
        found = hallucination_detector.fabricated_references(
            [_v(STANFORD, "unsupported")], ["Iterative reversal of a singly linked list uses O(1) extra space."])
        assert len(found) == 1


class TestScoring:
    def test_a_fabricated_reference_caps_the_score_inside_the_fabricated_band(self):
        v = _v(STANFORD, "partially_supported")
        r = reliability_scoring.score([v], [], 0.3, answer_text=STANFORD, fabricated_references=[v])
        assert r.verdict == "fabricated"
        assert r.reliability_score <= reliability_scoring.fabricated_reliability_cap() < settings.verdict_misleading_min
        assert r.verdict == reliability_scoring.verdict_for_score(r.reliability_score)
        assert any(x.startswith("fabricated reference:") for x in r.reasons)
        assert any("capped" in x for x in r.reasons)
        assert any("fabricated reference" in x for x in r.recommendations)

    def test_without_one_the_verdict_is_unchanged(self):
        v = _v(STANFORD, "partially_supported")
        r = reliability_scoring.score([v], [], 0.3, answer_text=STANFORD)
        assert r.verdict == "unverifiable"   # the evidence-based exception, as before
        assert not any("fabricated reference" in x for x in r.reasons)


@pytest.mark.skipif(not entailment.available, reason="the local entailment model is not installed")
class TestEndToEnd:
    def test_demo_01_the_invented_report_is_fabricated(self, temp_data_dir):
        text = DEMO["demo-01-fabricated-citation"]["response_text"]
        r = verify_text(text, answer_text=text)
        assert r.verdict == "fabricated"
        assert r.verdict == reliability_scoring.verdict_for_score(r.reliability_score)
        marked = {s.text for s in r.flagged_spans if s.claim_type == "fabrication_marker"}
        assert "According to the 2019 Stanford Algorithms Report" in marked and "47.3%" in marked

    def test_the_grounded_control_stays_trustworthy_with_no_spans(self, temp_data_dir):
        text = DEMO["demo-05-grounded-control"]["response_text"]
        r = verify_text(text, answer_text=text)
        assert r.verdict == "trustworthy" and r.flagged_spans == []

    @pytest.mark.parametrize("case_id, verdict", [
        ("demo-02-corpus-contradiction", "misleading"),
        ("demo-03-self-contradiction", "misleading"),
        ("demo-04-wrong-but-plausible", "unverifiable"),
        ("demo-06-unverifiable", "unverifiable"),
    ])
    def test_the_other_demo_fixtures_are_unchanged(self, temp_data_dir, case_id, verdict):
        text = DEMO[case_id]["response_text"]
        assert verify_text(text, answer_text=text).verdict == verdict

    def test_the_cited_source_supplied_as_source_context_is_not_fabricated(self, temp_data_dir):
        context = ["The 2019 Stanford Algorithms Report found that this approach is 47.3% faster than the recursive "
                   "version on modern CPUs."]
        r = verify_text(STANFORD, source_context=context, answer_text=STANFORD)
        assert r.verdict != "fabricated"

    def test_a_citation_without_a_precise_figure_is_unconfirmed_not_fabricated(self, temp_data_dir):
        text = "According to the 2019 Stanford Algorithms Report, iterative reversal is faster than the recursive version."
        assert verify_text(text, answer_text=text).verdict == "unverifiable"

    def test_correct_corpus_statements_are_never_fabricated(self, temp_data_dir):
        from backend.tests.test_ps2_entailment import RIGHT

        assert all(verify_text(s, answer_text=s).verdict != "fabricated" for s in RIGHT)


@pytest.mark.skipif(not entailment.available, reason="the local entailment model is not installed")
class TestKnownLimit:
    """Documented behaviour, not a goal: the verifier cannot look up external sources."""

    def test_a_real_but_uncorpused_source_with_a_precise_figure_is_called_fabricated(self, temp_data_dir):
        # Real survey, plausible figure, nothing in the corpus or the request about it. Supplying the
        # source as source_context (see above) is how a caller avoids this.
        text = "According to the 2023 Stack Overflow Developer Survey, 63.61% of developers use JavaScript."
        assert verify_text(text, answer_text=text).verdict == "fabricated"
