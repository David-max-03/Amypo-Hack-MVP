"""P3-A3 PS2 reliability fix (G) internal contradictions behind a clause on the /verify path. See S/phase3/A3/PS2_RELIABILITY.md."""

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


# ---------------------------------------------------------------- G: internal contradictions
class TestFixInternalClause:
    def test_main_clause(self):
        assert contradiction._main_clause("Python lists are immutable, so they cannot change.") == \
            "Python lists are immutable"
        assert contradiction._main_clause("Lists are mutable.") == "Lists are mutable."

    @needs_models
    def test_a_qualifying_clause_does_not_hide_a_self_contradiction(self, warm):
        r = _verify("Python lists are mutable. Python lists are immutable, so their elements cannot be changed.")
        assert any(c["type"] == "internal" for c in r.contradictions)

    @needs_models
    def test_two_statements_about_different_things_still_do_not_conflict(self, warm):
        r = _verify("Python lists are mutable. Python tuples are immutable.")
        assert not any(c["type"] == "internal" for c in r.contradictions)
