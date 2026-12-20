"""P3-A4 fix_duplicates: semantic near-duplicates, filled-in fill-ins, cross-type avoid list,
and summary.duplicate_rate. Deterministic: the semantic scorer is replaced by a scripted one,
except one test that uses the real MiniLM model on pairs seen live (skipped without it)."""

from __future__ import annotations

import json

import pytest

from backend.app.config import settings
from backend.app.core.embeddings import embeddings
from backend.app.ps8 import assessment as A

from .test_assessment import RoutingFake, mcq, request


class ScriptedSimilarity:
    """Cosine 0.95 between texts that share a marker word, else 0.1."""

    def __init__(self, markers):
        self.markers = markers

    def __call__(self, text, others):
        def score(a, b):
            return 0.95 if any(m in a and m in b for m in self.markers) else 0.1
        return [score(text, o) for o in others]


@pytest.fixture
def semantic(monkeypatch):
    def install(markers):
        monkeypatch.setattr(A, "_semantic_scores", ScriptedSimilarity(markers))
        monkeypatch.setattr(A, "duplicate_rate", lambda texts: 0.0)
    return install


def test_paraphrase_is_rejected_when_semantically_close(semantic):
    semantic(["LIFO"])
    others = ["Which principle does a stack follow? (LIFO order)"]
    assert A.is_duplicate("A stack works in a last-in, first-out manner (LIFO). Why?", others) == others[0]
    assert A.is_duplicate("What does a hash function compute?", others) is None


def test_semantic_check_can_be_switched_off(semantic, monkeypatch):
    semantic(["LIFO"])
    monkeypatch.setattr(A, "SEMANTIC_DUPLICATES", False)
    assert A.is_duplicate("A stack is LIFO: explain.", ["Stacks are LIFO structures?"]) is None


def test_semantic_failure_falls_back_to_lexical_only(monkeypatch):
    def boom(text, others):
        raise RuntimeError("model missing")
    monkeypatch.setattr(A, "_semantic_scores", boom)
    assert A.is_duplicate("Explain how a queue works in practice.", ["What is a hash table?"]) is None
    assert A.is_duplicate("what is a hash table", ["What is a hash table?"]) == "What is a hash table?"


def test_fill_in_is_compared_with_its_blank_filled():
    assert A.comparable_text("fill_in_blank", "A stack follows ____ order.", "LIFO") == "A stack follows LIFO order."
    assert A.comparable_text("fill_in_blank", "Use a ____ here.", r"\d+ re\1") == r"Use a \d+ re\1 here."
    assert A.comparable_text("mcq", "Which is LIFO?", "Stack") == "Which is LIFO?"


def test_fill_in_restating_an_mcq_is_now_caught_lexically(monkeypatch):
    monkeypatch.setattr(A, "SEMANTIC_DUPLICATES", False)
    existing = ["An object keeps moving at the same speed and direction unless acted on by a net force"]
    data = {"question": "An object keeps moving at the same speed and ____ unless acted on by a net force",
            "answer_key": "direction"}
    item, reasons = A.validate_item("fill_in_blank", data, existing)
    assert item is None and "near-duplicate" in reasons[0]


def test_semantic_duplicate_is_regenerated_in_a_run(temp_data_dir, semantic):
    semantic(["SORTED"])
    first = mcq(1); first["question"] = "Which algorithm is best for NEARLY SORTED data?"
    second = mcq(2); second["question"] = "For an almost SORTED array, which sort is most efficient?"
    fake = RoutingFake(scripted={"mcq": [first, second]})
    asmt, _ = A.generate_assessment(request(total_questions=2, question_types=["mcq"],
                                            difficulty_distribution={"easy": 100, "medium": 0, "hard": 0}),
                                    client=fake)
    texts = [q.question for q in asmt.questions]
    assert texts[0] == first["question"] and second["question"] not in texts
    assert asmt.timings_ms["regenerations"] == 1
    assert "near-duplicate of an earlier question" in fake.prompts[2]


def test_rewrite_of_a_key_rejected_question_is_not_blocked_semantically(temp_data_dir, semantic, monkeypatch):
    # Live P1: a coding key failed, and every corrected rewrite of the same task was then rejected
    # as a semantic near-duplicate of the REJECTED attempt, so the slot was lost.
    monkeypatch.setattr(A.random.Random, "shuffle", lambda self, x: None)
    semantic(["RESIZE"])
    wrong = mcq(1, key="Bravo option"); wrong["question"] = "RESIZE a hash table: which step comes first?"
    rewrite = mcq(2); rewrite["question"] = "When you RESIZE a hash table, what must happen to every key?"
    fake = RoutingFake(scripted={"mcq": [wrong, rewrite]}, solver_mcq="A")  # key Bravo fails, Alpha passes
    asmt, _ = A.generate_assessment(request(total_questions=1, question_types=["mcq"], verify_answer_keys=True,
                                            difficulty_distribution={"easy": 100, "medium": 0, "hard": 0}),
                                    client=fake)
    [q] = asmt.questions
    assert q.question == rewrite["question"] and q.answer_check.status == "verified"
    # a verbatim repeat of the rejected question is still refused (lexical check unchanged)
    assert A.is_duplicate(wrong["question"], [wrong["question"]], []) == wrong["question"]


def test_lexical_near_rewrite_of_a_key_rejected_question_is_allowed(temp_data_dir, monkeypatch):
    # Live B5 and P3: a correct key was falsely failed, and every regeneration (a near-verbatim
    # rewrite) was refused as a near-duplicate of the REJECTED attempt, so the slot was lost.
    monkeypatch.setattr(A.random.Random, "shuffle", lambda self, x: None)
    monkeypatch.setattr(A, "SEMANTIC_DUPLICATES", False)
    monkeypatch.setattr(A, "duplicate_rate", lambda texts: 0.0)
    first = mcq(1, key="Bravo option"); first["question"] = "Which tense describes an action that started in the past and continues now?"
    again = mcq(2); again["question"] = "Which tense describes an action that started in the past and still continues now?"
    assert A.jaccard(first["question"], again["question"]) >= A.DUPLICATE_JACCARD  # a lexical near-copy
    fake = RoutingFake(scripted={"mcq": [first, again]}, solver_mcq="A")
    asmt, _ = A.generate_assessment(request(total_questions=1, question_types=["mcq"], verify_answer_keys=True,
                                            difficulty_distribution={"easy": 100, "medium": 0, "hard": 0}),
                                    client=fake)
    [q] = asmt.questions
    assert q.question == again["question"] and q.answer_check.status == "verified"
    assert A.is_duplicate(first["question"] + " ", [first["question"]], []) == first["question"]  # exact still refused


def test_near_duplicates_of_kept_questions_are_still_refused():
    kept = "Which statement about hash collision chaining buckets is correct?"
    near = "Which statement about chaining buckets in hash collision is correct?"
    assert A.is_duplicate(near, [kept], [kept]) == kept
    assert A.is_duplicate(near, [kept]) == kept


def test_semantic_pool_still_blocks_kept_questions(semantic):
    semantic(["RESIZE"])
    kept = "RESIZE a table when its load factor passes 0.75: why?"
    assert A.is_duplicate("Explain why we RESIZE at load 0.75.", [kept], [kept]) == kept
    assert A.is_duplicate("Explain why we RESIZE at load 0.75.", [kept], []) is None


def test_avoid_list_spans_all_types(temp_data_dir, monkeypatch):
    monkeypatch.setattr(A, "SEMANTIC_DUPLICATES", False)
    fake = RoutingFake()
    A.generate_assessment(request(total_questions=4), client=fake)  # concurrency 1: sequential slots
    last = fake.prompts[-1]
    assert "Do not repeat these questions" in last
    assert last.count("\n- ") == 3  # the 3 earlier questions, whatever their type


def test_summary_reports_duplicate_rate(temp_data_dir, monkeypatch):
    seen = {}

    def fake_rate(texts):
        seen["texts"] = texts
        return 0.25
    monkeypatch.setattr(A, "SEMANTIC_DUPLICATES", False)
    monkeypatch.setattr(A, "duplicate_rate", fake_rate)
    asmt, _ = A.generate_assessment(request(total_questions=4), client=RoutingFake())
    assert asmt.summary.duplicate_rate == 0.25
    assert len(seen["texts"]) == 4 and not any("____" in t for t in seen["texts"])  # fill-in filled
    assert "duplicate_rate" in json.dumps(asmt.model_dump())


def test_duplicate_rate_is_none_when_it_cannot_be_computed(monkeypatch):
    import backend.app.ps8.validation.engine as eng

    def boom(texts):
        raise RuntimeError("no model")
    monkeypatch.setattr(eng, "compute_duplicate_rate", boom)
    assert A.duplicate_rate(["a b c", "d e f"]) is None


def test_avoid_list_is_run_local_never_the_bank_or_other_domains(temp_data_dir, monkeypatch):
    # Contrast with /generate, which feeds every accepted bank question (any domain) into its
    # avoid list (A2 finding): the assessment prompt lists only THIS run's own questions.
    from backend.app.core import storage
    monkeypatch.setattr(A, "SEMANTIC_DUPLICATES", False)
    monkeypatch.setattr(A, "duplicate_rate", lambda texts: 0.0)
    storage.save_accepted_question({"id": "bank1", "question": "BANKMARK reverse a linked list of plates",
                                    "answer_key": "def f(h): ...", "domain": "programming"})
    other = RoutingFake(scripted={
        "mcq": [{**mcq(1), "question": "FIRSTRUNMARK which organelle makes ATP in a cell?"}],
        "fill_in_blank": [{"question": "FIRSTRUNMARK the ____ holds the genetic material.", "answer_key": "nucleus",
                           "subtopic": "x"}]})
    first, _ = A.generate_assessment(request(total_questions=2, topic="Cell biology", domain="science"), client=other)
    assert len(first.questions) == 2
    A.save_assessment(first)
    fake = RoutingFake()
    second, _ = A.generate_assessment(request(total_questions=4), client=fake)
    gen_prompts = [p for p in fake.prompts if p.startswith("Topic: ")]
    assert gen_prompts and not any("BANKMARK" in p for p in gen_prompts)
    assert not any("FIRSTRUNMARK" in p for p in gen_prompts)  # nor an earlier saved assessment
    own = [q.question[:60] for q in second.questions]
    listed = [ln[2:62] for p in gen_prompts for ln in p.splitlines() if ln.startswith("- ")]
    assert listed and all(any(o.startswith(x[:40]) or x.startswith(o[:40]) for o in own) for x in listed)


@pytest.mark.skipif(not embeddings.is_minilm, reason="needs the MiniLM embedding model")
def test_real_minilm_flags_the_live_near_duplicate_and_spares_distinct_questions():
    # A3 live R3 q1/q2 (verbatim): the fill-in (filled) restates the MCQ and gives its answer away.
    mcq_q = ("Which law of motion states that an object at rest stays at rest and an object in motion stays in "
             "motion with the same speed and in the same direction unless acted upon by an unbalanced force?")
    fill_q = A.comparable_text("fill_in_blank", "According to Newton's first law of motion, an object at rest "
                               "stays at rest, and an object in motion continues in motion with the same speed and "
                               "in the same ____ unless acted upon by an unbalanced force.", "direction")
    distinct = "Calculate the acceleration of a 5 kg cart pushed with a net force of 20 N."
    assert A.is_duplicate(fill_q, [mcq_q]) == mcq_q
    assert A.is_duplicate(distinct, [mcq_q]) is None
    assert settings.duplicate_semantic_max == 0.86
