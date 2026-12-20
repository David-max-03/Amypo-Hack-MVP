"""P3-A3 PS2 reliability fix (A + F) free-text sentence kinds on the /verify path. See S/phase3/A3/PS2_RELIABILITY.md."""

from __future__ import annotations

import pytest

from backend.app.core.entailment import entailment
from backend.app.ps2 import contradiction, engine, source_verification as sv
from backend.app.ps2.response_analyzer import classify_claim, classify_response_sentence, extract_claims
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


# ---------------------------------------------------------------- A + F: typing
class TestFixTyping:
    @pytest.mark.parametrize("s", ["Insulin raises blood glucose.", "The Thames flows through Paris.",
                                   "Git rebase rewrites commit history.", "Photosynthesis consumes oxygen."])
    def test_a_declarative_sentence_with_an_unlisted_verb_is_checked(self, s):
        assert classify_claim(s) == "inference"          # the old free-text label: never checked
        assert classify_response_sentence(s) == "factual"

    @pytest.mark.parametrize("s, kind", [
        ("Therefore the list is sorted.", "inference"),            # marked conclusion
        ("I think recursion is clearer.", "opinion"),
        ("Assume the input is valid.", "assumption"),
        ("Fast enough?", "inference"),                             # question / too short
        ("foo(bar) doubles the counter value.", "inference"),      # code-like
    ])
    def test_marked_and_non_declarative_sentences_keep_their_label(self, s, kind):
        assert classify_response_sentence(s) == kind

    @pytest.mark.parametrize("s, kind", [
        ("Functional programming is overrated.", "opinion"),
        ("Tabs are nicer than spaces.", "opinion"),
        ("Python is the best language for teaching.", "opinion"),
        ("Suppose the table is empty.", "assumption"),
        ("Treat every edge as having weight one.", "assumption"),
        ("For this exercise the network never drops packets.", "assumption"),
        ("The tests passed, so the bug is in the deploy script.", "inference"),
        ("The server returned 404, meaning the page is gone.", "inference"),
        ("The cache was cold, which suggests the warm-up never ran.", "inference"),
    ])
    def test_kinds_without_marker_words(self, s, kind):
        assert classify_response_sentence(s) == kind

    @pytest.mark.parametrize("s", ["Overfitting is more likely with a complex model and little data.",
                                   "Merge sort has the best worst-case bound of the simple sorts.",
                                   "A queue processes elements in first-in, first-out order."])
    def test_facts_are_not_mistaken_for_opinions_or_inferences(self, s):
        assert classify_response_sentence(s) == "factual"

    def test_generated_candidate_typing_is_unchanged(self):
        # The /verify rules apply only when there is no question/answer split.
        text = "Explain it.\n\nInsulin raises blood glucose."
        claims = extract_claims(text, question_end=len("Explain it."))
        assert [c.claim_type for c in claims][-1] == "factual"      # answer-key rule, as before
        assert classify_claim("Insulin raises blood glucose.") == "inference"

    @needs_models
    def test_the_false_insulin_claim_is_checked_and_no_longer_shown_as_supported(self, warm):
        # Before: typed "inference", never checked, and its evidence row said "supported".
        r = _verify("Insulin raises blood glucose.")
        assert [c.claim_type for c in r.claims] == ["factual"]
        assert r.evidence[0].status != "supported"
