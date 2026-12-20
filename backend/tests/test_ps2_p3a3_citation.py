"""P3-A3 PS2 reliability fix (C) citation claims on the /verify path. See S/phase3/A3/PS2_RELIABILITY.md."""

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


# ---------------------------------------------------------------- C: citations
class TestFixCitation:
    @pytest.mark.parametrize("text, content", [
        ("Merge sort runs in O(n^2) time in the worst case (Cormen et al., 2009).",
         "Merge sort runs in O(n^2) time in the worst case."),
        ("According to RFC 793, TCP is a connectionless protocol.", "TCP is a connectionless protocol."),
        ("Insulin is produced by the liver, as shown in the 2017 Lancet Review [2].", "Insulin is produced by the liver."),
    ])
    def test_citation_markup_is_removed_before_judging(self, text, content):
        assert sv._without_citations(text) == content

    def test_cited_names(self):
        assert sv._cited_names("TCP is reliable (Guyton and Hall, 2020).") == ["guyton"]
        assert sv._cited_names("Binary search halves the range [3].") == [""]
        assert sv._cited_names("According to RFC 791, IPv4 addresses have 32 bits.") == ["rfc 791"]

    def test_a_name_must_match_a_whole_word(self):
        who = sv.CorpusEntry(id="x", title="t", text="the whole picture", domain="d", source="s")
        assert not sv._citations_known("Type 1 diabetes is autoimmune (WHO, 2019).", [who])

    @needs_models
    def test_a_true_claim_with_an_unknown_citation_is_not_supported(self, warm):
        text = "TCP uses a three-way handshake to open a connection (Ramaswamy, 2014)."
        assert _status(text, "citation") != "supported"

    @needs_models
    def test_a_false_claim_behind_a_citation_is_still_compared(self, warm):
        assert _status("According to RFC 793, TCP is a connectionless protocol.", "citation") == "contradicted"

    @needs_models
    def test_the_fabricated_reference_rule_still_sees_the_original_text(self, warm):
        r = _verify("According to the 2019 Stanford Algorithms Report, quicksort is 47.3% faster than merge sort.")
        assert r.verdict == "fabricated"
