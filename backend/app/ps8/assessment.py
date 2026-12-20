"""PS8 assessment generation: a full question set with metadata tags and an answer key.

The user names a topic, optional subtopics, a subject area, a total, a difficulty
distribution (percentages) and the question types. The set is generated with the local
model (Ollama; no paid API), one slot per model call:

    allocate slots (difficulty x type x subtopic)
      -> generate one question per slot (JSON)
      -> deterministic validation; an invalid slot is regenerated (max 2 retries)
      -> optional answer-key check
      -> Assessment (questions + summary + timings), persisted to assessments.json

Validation (deterministic, structural - it says the item is well formed, NOT that its
answer is correct):

    every type      non-empty question and answer key; not a near-duplicate of a question
                    already in the set (content-token Jaccard >= 0.8, text_utils.jaccard, or
                    MiniLM cosine >= settings.duplicate_semantic_max; a fill-in question is
                    compared with its blank filled in). summary.duplicate_rate reports the
                    PS8 near-duplicate metric over the delivered set.
    mcq             exactly 4 distinct non-empty options; the answer key names exactly one
                    of them ("B", "Option B", "(B)", "B) text" are normalised to the text)
    fill_in_blank   the question contains exactly one blank (``___`` or longer), and the
                    answer key does not already appear in the sentence
    coding          the answer key contains code
    descriptive     the answer key has at least `settings.answer_key_min_words` words

A slot that is still invalid after its retries is reported in `summary.shortfall` with
its reasons; the set is never padded with invalid questions (nor with questions whose
answer key failed its check - see below).

Answer-key check status (`answer_check.status`) - honest, never inferred from structure:

    mcq             method "independent_solver": a separate model call answers the question
                    from the options WITHOUT seeing the key. Same option -> verified;
                    a different option -> failed; no usable answer -> unverifiable.
                    (It is the same local model, called independently; agreement is
                    evidence, not proof.)
    fill_in_blank   method "independent_solver": a separate call fills the blank without
                    the key. Same answer (after normalising case, articles, spacing and
                    punctuation, or the same number by value) -> verified; both numeric
                    and different in value -> failed; any
                    other difference -> unverifiable (it may be a synonym, so it is not
                    called wrong).
    coding          method "execution": answers/validator.validate_answer runs the answer
                    and an independently written reference in the sandbox.
                    PASS -> verified; FAIL -> failed; UNVERIFIABLE / SKIPPED -> unverifiable,
                    except two outcomes treated as failed (regenerated, never delivered):
                    a key the first independent reference CONTRADICTED with no other
                    reference confirming it, and a question whose premise was found false.
    descriptive     method "ps2": the PS2 engine verifies question + answer key against
                    the reference corpus. trustworthy -> verified; misleading /
                    fabricated -> failed; partially_reliable / unverifiable -> unverifiable.
                    Exception: trustworthy with NO corpus-supported statement ->
                    unverifiable (PS2 scores claim-free text neutrally; nothing was
                    actually confirmed, so it is not called verified).

    verify_answer_keys = false  -> every question is "not_checked" (method "none").
    Ollama / sandbox unavailable, or a checker error -> "unverifiable" with the reason.

A "failed" check is treated like a validation failure: every question must ship with a
correct key, so the slot is regenerated within the same retry budget (the failure reason
is fed back to the model), and a slot whose key still fails after its retries is NOT
delivered - it goes to `summary.shortfall` with reason "answer key failed its check:
<reason>". "unverifiable" and "not_checked" questions are delivered, honestly labelled.
Delivered questions therefore never carry status "failed".
"""

from __future__ import annotations

import copy
import csv
import io
import json
import logging
import math
import random
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .. import taxonomy
from ..answers import validator as answer_validator
from ..config import settings
from ..core import ollama_client, storage
from ..core.embeddings import embeddings
from ..core.ollama_client import OllamaUnavailable
from ..core.text_utils import jaccard, normalize
from ..ps2 import engine as ps2_engine
from ..schemas import Candidate
from . import seed_parser
from .candidate_builder import extract_json_object

logger = logging.getLogger(__name__)

STORE = "assessments.json"
MAX_STORED = 50
MAX_RETRIES = 2
DUPLICATE_JACCARD = 0.8
SEMANTIC_DUPLICATES = True  # MiniLM cosine check at settings.duplicate_semantic_max
AVOID_RECENT = 6  # accepted questions (any type) listed as "do not repeat" in the prompt
DIFFICULTIES = ("easy", "medium", "hard")
QUESTION_TYPES = ("mcq", "fill_in_blank", "coding", "descriptive")
QuestionType = Literal["mcq", "fill_in_blank", "coding", "descriptive"]
CheckStatus = Literal["verified", "failed", "unverifiable", "not_checked"]
TERMINAL = ("completed", "failed", "cancelled")

CSV_COLUMNS = [
    "id", "question", "question_type", "options", "answer_key", "explanation",
    "topic", "subtopic", "difficulty", "domain", "answer_check_status",
]


# ======================================================================
# Models
# ======================================================================
class DifficultyDistribution(BaseModel):
    easy: int = Field(ge=0, le=100)
    medium: int = Field(ge=0, le=100)
    hard: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _sums_to_100(self) -> "DifficultyDistribution":
        total = self.easy + self.medium + self.hard
        if total != 100:
            raise ValueError(f"difficulty_distribution percentages must sum to 100 (got {total})")
        return self


class AssessmentRequest(BaseModel):
    topic: str
    # Bounded before the (quadratic) de-duplicating validator runs: an oversized list is
    # rejected by size alone, so it cannot stall the event loop. At most 10 remain after it.
    subtopics: list[str] = Field(default_factory=list, max_length=50)
    domain: str = "programming"
    total_questions: int = Field(ge=1, le=60)
    difficulty_distribution: DifficultyDistribution
    question_types: list[QuestionType] = Field(min_length=1)
    verify_answer_keys: bool = True

    @field_validator("topic")
    @classmethod
    def _topic(cls, v: str) -> str:
        v = (v or "").strip()
        if not 3 <= len(v) <= 200:
            raise ValueError("topic must be 3 to 200 characters")
        return v

    @field_validator("subtopics")
    @classmethod
    def _subtopics(cls, v: list[str]) -> list[str]:
        cleaned: list[str] = []
        for s in v:
            s = (s or "").strip()
            if not s:
                raise ValueError("subtopics must not contain empty strings")
            if len(s) > 200:
                raise ValueError("each subtopic must be at most 200 characters")
            if s.lower() not in {c.lower() for c in cleaned}:
                cleaned.append(s)
        if len(cleaned) > 10:
            raise ValueError("at most 10 subtopics are allowed")
        return cleaned

    @field_validator("domain")
    @classmethod
    def _domain(cls, v: str) -> str:
        v = (v or "").strip()
        if taxonomy.pipeline_domain_for(v) is None:
            known = ", ".join(a["id"] for a in taxonomy.subject_areas())
            raise ValueError(f"unknown domain {v!r}; use a subject-area id from GET /api/v1/taxonomy ({known})")
        return v

    @field_validator("question_types")
    @classmethod
    def _types(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))  # de-duplicate, keep order


class AnswerCheck(BaseModel):
    status: CheckStatus
    method: str
    reason: str | None = None


class QuestionTags(BaseModel):
    topic: str
    subtopic: str
    difficulty: str
    question_type: str
    domain: str


class Question(BaseModel):
    id: str
    question: str
    question_type: QuestionType
    options: list[str] | None = None
    answer_key: str
    explanation: str | None = None
    difficulty: Literal["easy", "medium", "hard"]
    tags: QuestionTags
    answer_check: AnswerCheck


class ShortfallItem(BaseModel):
    difficulty: str
    question_type: str
    reason: str


class AssessmentSummary(BaseModel):
    requested: int
    generated: int
    by_difficulty: dict[str, int]
    by_type: dict[str, int]
    answer_checks: dict[str, int]
    # Share of delivered questions that are near-duplicates of an earlier one (the PS8
    # scorer's metric; target < 0.10). None when the embedding model could not be used.
    duplicate_rate: float | None = None
    shortfall: list[ShortfallItem] = Field(default_factory=list)
    # Requested subtopics no delivered question covers (more subtopics than questions, or
    # their questions ended in shortfall).
    uncovered_subtopics: list[str] = Field(default_factory=list)


class Assessment(BaseModel):
    assessment_id: str
    created_at: str
    request: dict[str, Any]
    questions: list[Question]
    summary: AssessmentSummary
    timings_ms: dict[str, float] = Field(default_factory=dict)


class Slot(BaseModel):
    index: int
    difficulty: Literal["easy", "medium", "hard"]
    question_type: QuestionType
    subtopic: str | None = None


# ======================================================================
# Allocation
# ======================================================================
def allocate_difficulties(total: int, distribution: dict[str, int]) -> dict[str, int]:
    """Counts per difficulty from percentages, by largest remainder; always sums to `total`.
    Ties in the remainder go to the earlier difficulty (easy, medium, hard)."""
    exact = {d: total * int(distribution.get(d, 0)) / 100.0 for d in DIFFICULTIES}
    counts = {d: int(exact[d]) for d in DIFFICULTIES}
    left = total - sum(counts.values())
    order = sorted(DIFFICULTIES, key=lambda d: (-(exact[d] - counts[d]), DIFFICULTIES.index(d)))
    for d in order[:left]:
        counts[d] += 1
    return counts


def plan_slots(request: AssessmentRequest) -> list[Slot]:
    """One slot per question: difficulty by largest remainder, types round-robin over the
    whole set (counts differ by at most one), subtopics round-robin within each type so a
    type is not always paired with the same subtopic."""
    counts = allocate_difficulties(request.total_questions, request.difficulty_distribution.model_dump())
    types = list(request.question_types)
    slots: list[Slot] = []
    for d in DIFFICULTIES:
        for _ in range(counts[d]):
            slots.append(Slot(index=len(slots), difficulty=d, question_type=types[len(slots) % len(types)]))
    if request.subtopics:
        n = 0
        for t in types:
            for s in slots:
                if s.question_type == t:
                    s.subtopic = request.subtopics[n % len(request.subtopics)]
                    n += 1
    return slots


# ======================================================================
# Prompts (short on purpose: every token costs time on a local 7B model)
# ======================================================================
SYSTEM = "You write accurate assessment questions with correct answer keys. Reply with one JSON object only."

_LEVEL = {
    "easy": "easy (recall or a basic definition)",
    "medium": "medium (apply the idea to a concrete case)",
    "hard": "hard (analyse, multi-step reasoning or an edge case)",
}
_TYPE_RULES = {
    "mcq": ('a multiple-choice question. "options": exactly 4 distinct answer texts without letters. '
            '"answer_key": the exact text of the one correct option.'),
    "fill_in_blank": ('a fill-in-the-blank question: one statement (not a question) with exactly one blank '
                      'written as ____; the answer must not appear elsewhere in it. '
                      '"answer_key": the word or short phrase that fills the blank. '
                      'Example: "Water boils at ____ degrees Celsius at sea level." -> "100".'),
    "coding": ('a coding question asking for one Python function; name the function and its parameters '
               'in the question. "answer_key": the complete, correct Python code.'),
    "descriptive": ('a short-answer question that asks to explain or compare. '
                    '"answer_key": a model answer of 2-4 factual sentences.'),
}
_MAX_TOKENS = {"mcq": 400, "fill_in_blank": 300, "coding": 800, "descriptive": 450}


def build_prompt(slot: Slot, topic: str, domain_label: str, avoid: list[str], problems: list[str]) -> str:
    sub = (f'Subtopic: "{slot.subtopic}".' if slot.subtopic
           else "Choose one specific subtopic of the topic.")
    keys = '"question", ' + ('"options", ' if slot.question_type == "mcq" else "") + \
        '"answer_key", "explanation" (one sentence), "subtopic"'
    lines = [
        f'Topic: "{topic}" ({domain_label}). {sub}',
        f"Write one {_LEVEL[slot.difficulty]} {_TYPE_RULES[slot.question_type]}",
        f"JSON keys: {keys}.",
    ]
    if avoid:
        lines.append("Do not repeat these questions or ask about the same fact:\n"
                     + "\n".join(f"- {q[:110]}" for q in avoid[-AVOID_RECENT:]))
    if problems:
        lines.append("Your previous attempt was rejected: " + "; ".join(problems) + ". Fix this.")
    return "\n".join(lines)


# ======================================================================
# Deterministic validation
# ======================================================================
_BLANK_RE = re.compile(r"_{3,}")
_LETTER_PREFIX_RE = re.compile(r"^\s*(?:option\s+)?\(?([A-Da-d])\s*[\).:\-]\s*", re.I)
_LETTER_ONLY_RE = re.compile(
    r"^\s*(?:(?:the\s+)?(?:correct\s+)?(?:option|answer|choice)(?:\s+is)?\s*[:\-]?\s*)?"
    r"\(?([A-Da-d])\)?\s*[.:)]?\s*$", re.I)
# Options whose meaning depends on their position or on the other options' letters.
_POSITIONAL_RE = re.compile(
    r"\b(?:all|none|both|neither)\s+of\s+the\s+(?:above|following)\b"
    r"|^\s*(?:both|only|neither|either)?\s*\(?[A-D]\)?(?:\s*,\s*\(?[A-D]\)?)*\s*(?:and|or|nor|&)\s*\(?[A-D]\)?"
    r"\s*(?:only)?\s*\.?\s*$", re.I)
_CODE_RE = re.compile(
    r"\bdef\s+\w+\s*\(|\bclass\s+\w+|\bfunction\s*\w*\s*\(|\b(?:fn|func)\s+\w+\s*\("
    r"|\b(?:public|private|static)\b[^\n]*\(|\bSELECT\b[\s\S]+?\bFROM\b|#include\s*<",
    re.I,
)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return "\n".join(_text(v) for v in value).strip()
    return str(value).strip()


def _strip_letter(option: str) -> str:
    return _LETTER_PREFIX_RE.sub("", option, count=1).strip()


def strip_option_letters(options: list[str]) -> list[str]:
    """Drop "A) " style prefixes, but only when the options are lettered A-D in order:
    an option that merely starts with "a: " is left alone."""
    letters = [(_LETTER_PREFIX_RE.match(o) or [None, ""])[1].lower() for o in options]
    if letters == list("abcd"[: len(options)]):
        return [_strip_letter(o) for o in options]
    return list(options)


def _canon(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower()).rstrip(".")


def normalise_mcq_key(key: str, options: list[str]) -> str | None:
    """The option text the key designates ("B", "Option B", "(B)", "B) text" or the text
    itself), or None if it designates none or more than one."""
    key = (key or "").strip()
    if not key or len(options) != 4:
        return None
    exact = [o for o in options if _canon(o) == _canon(key)]
    if len(exact) == 1:
        return exact[0]
    m = _LETTER_ONLY_RE.match(key)
    if m:
        return options["abcd".index(m.group(1).lower())]
    m = _LETTER_PREFIX_RE.match(key)
    if m:  # "B) text": the letter and the text must designate the same option
        named = options["abcd".index(m.group(1).lower())]
        return named if _canon(named) == _canon(_strip_letter(key)) else None
    return None


def _gives_away(question: str, answer: str) -> bool:
    """The answer key (3+ characters) appears as a whole word or phrase in the sentence
    outside the blank, e.g. "A stack follows ____ (LIFO) ordering" with key "LIFO"."""
    key = re.sub(r"\s+", " ", answer.strip().strip(".").lower())
    if len(key) < 3:
        return False
    text = re.sub(r"\s+", " ", _BLANK_RE.sub(" ", question).lower())
    return re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", text) is not None


def comparable_text(question_type: str, question: str, answer: str | None) -> str:
    """The text compared for duplicates: a fill-in question with its blank filled in by the
    key, so the blank is not a shared token and a restatement of another question is seen."""
    if question_type == "fill_in_blank" and answer:
        return _BLANK_RE.sub(lambda _m: answer, question, count=1)
    return question


def _semantic_scores(text: str, others: list[str]) -> list[float]:
    return [float(s) for s in embeddings.similarity_matrix([text], others)[0]]


def is_duplicate(question: str, others: list[str], semantic_others: list[str] | None = None) -> str | None:
    """An exact repeat of any of `others` is a duplicate. Near-duplicates (Jaccard, MiniLM) are
    judged against `semantic_others` (default: the same list). The run passes there only the
    questions whose key was not rejected: a rejected question blocks its verbatim repeat, but not
    a corrected rewrite (live B5, P1, P3 lost slots to that loop)."""
    pool = others if semantic_others is None else semantic_others
    for other in others:
        if _canon(question) == _canon(other):
            return other
    for other in pool:
        if jaccard(question, other) >= DUPLICATE_JACCARD:
            return other
    if SEMANTIC_DUPLICATES and pool:
        try:
            scores = _semantic_scores(question, pool)
        except Exception:  # the lexical check still ran; a missing model must not stop generation
            logger.warning("semantic duplicate check unavailable", exc_info=True)
            return None
        best = max(range(len(pool)), key=scores.__getitem__)
        if scores[best] >= settings.duplicate_semantic_max:
            return pool[best]
    return None


def duplicate_rate(texts: list[str]) -> float | None:
    """The PS8 near-duplicate metric over a delivered set (None if it cannot be computed)."""
    from .validation.engine import compute_duplicate_rate  # noqa: PLC0415 (heavy import)
    try:
        return round(compute_duplicate_rate(texts), 4)
    except Exception:
        logger.warning("duplicate rate unavailable", exc_info=True)
        return None


def validate_item(question_type: str, data: dict[str, Any] | None, existing: list[str],
                  semantic_existing: list[str] | None = None) -> tuple[dict | None, list[str]]:
    """Normalise one generated item. Returns (item, []) when valid, (None, reasons) otherwise."""
    if not isinstance(data, dict):
        return None, ["the model output was not a JSON object"]
    reasons: list[str] = []
    question = _text(data.get("question"))
    answer = _text(data.get("answer_key") if data.get("answer_key") is not None else data.get("answer"))
    explanation = _text(data.get("explanation")) or None
    subtopic = _text(data.get("subtopic")) or None
    options: list[str] | None = None
    if len(question) < 10:
        reasons.append("the question is empty or too short")
    if not answer:
        reasons.append("the answer key is empty")

    if question_type == "mcq":
        raw = data.get("options")
        if isinstance(raw, dict):
            raw = list(raw.values())
        if not isinstance(raw, list):
            reasons.append("an MCQ needs an options list")
        else:
            options = strip_option_letters([_text(o) for o in raw])
            if len(options) != 4:
                reasons.append(f"an MCQ needs exactly 4 options (got {len(options)})")
            elif any(not o for o in options):
                reasons.append("an MCQ option is empty")
            elif len({_canon(o) for o in options}) != 4:
                reasons.append("the MCQ options are not distinct")
            elif answer:
                chosen = normalise_mcq_key(answer, options)
                if chosen is None:
                    reasons.append("the answer key does not match exactly one option")
                else:
                    answer = chosen
    elif question_type == "fill_in_blank":
        blanks = len(_BLANK_RE.findall(question))
        if question and not blanks:
            reasons.append("the question has no blank (____)")
        elif blanks > 1:
            reasons.append(f"the question has {blanks} blanks; write exactly one ____")
        elif answer and _gives_away(question, answer):
            reasons.append("the answer key already appears in the sentence, so the blank gives nothing to answer")
    elif question_type == "coding":
        if answer and not (answer_validator.extract_python(answer) or _CODE_RE.search(answer)):
            reasons.append("the answer key contains no code")
    elif question_type == "descriptive":
        if answer and len(answer.split()) < settings.answer_key_min_words:
            reasons.append("the answer key is too short to be a model answer")

    if question and not reasons:
        dup = is_duplicate(comparable_text(question_type, question, answer), existing, semantic_existing)
        if dup is not None:
            reasons.append(f"near-duplicate of an earlier question (\"{dup[:60]}\")")
    if reasons:
        return None, reasons
    return {"question": question, "options": options, "answer_key": answer,
            "explanation": explanation, "subtopic": subtopic}, []


# ======================================================================
# Answer-key checks
# ======================================================================
def _default_client():
    return ollama_client.ollama


def _solver_mcq(question: str, options: list[str], key: str, client) -> AnswerCheck:
    method = "independent_solver"
    listing = "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(options))
    prompt = (f"Answer this multiple-choice question.\n{question}\n{listing}\n"
              'Reply as JSON: {"answer": "<A, B, C or D>"}')
    raw = client.generate(prompt, temperature=0.0, max_tokens=30, json_mode=True)
    data, _ = extract_json_object(raw)
    picked = normalise_mcq_key(_text((data or {}).get("answer")), options) if data else None
    if picked is None:
        return AnswerCheck(status="unverifiable", method=method,
                           reason="the independent solver gave no usable option")
    if _canon(picked) == _canon(key):
        return AnswerCheck(status="verified", method=method,
                           reason="an independent model call, not shown the key, chose the same option")
    return AnswerCheck(status="failed", method=method,
                       reason=f"an independent model call, not shown the key, chose \"{picked[:80]}\"")


def _blank_canon(text: str) -> str:
    t = normalize(text)
    t = re.sub(r"\b(a|an|the)\b", " ", t)
    return re.sub(r"[^a-z0-9+#]", "", t)


_DECIMAL_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?", re.I)
_FRACTION_RE = re.compile(r"([+-]?\d+)\s*/\s*(\d+)")


def _number(text: str) -> float | None:
    """The value of a plain number ("1,000", "2.50", ".5", "1e3", "-4", "1/2"), else None.
    Words such as "nan" or "infinity" are not numbers here."""
    t = (text or "").replace(",", "").strip()
    if _DECIMAL_RE.fullmatch(t):
        return float(t)
    m = _FRACTION_RE.fullmatch(t)
    if m and int(m.group(2)) != 0:
        return int(m.group(1)) / int(m.group(2))
    return None


def _solver_blank(question: str, key: str, client) -> AnswerCheck:
    method = "independent_solver"
    prompt = (f"Fill in the blank (____) with the correct word or short phrase.\n{question}\n"
              'Reply as JSON: {"answer": "<the missing text>"}')
    raw = client.generate(prompt, temperature=0.0, max_tokens=40, json_mode=True)
    data, _ = extract_json_object(raw)
    got = _text((data or {}).get("answer")) if data else ""
    if not got:
        return AnswerCheck(status="unverifiable", method=method,
                           reason="the independent solver gave no answer")
    a, b = _number(got), _number(key)
    if a is not None and b is not None:
        # Numbers are compared by value, BEFORE the text comparison: that drops signs and
        # decimal points, so it would call "-4" = "4" and "1.5" = "15" the same answer.
        if math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12):
            return AnswerCheck(status="verified", method=method,
                               reason=f"an independent model call, not shown the key, filled the same value ({got[:40]})")
        return AnswerCheck(status="failed", method=method,
                           reason=f"an independent model call, not shown the key, answered {got[:40]}")
    if _blank_canon(got) and _blank_canon(got) == _blank_canon(key):
        return AnswerCheck(status="verified", method=method,
                           reason="an independent model call, not shown the key, filled the same answer")
    return AnswerCheck(status="unverifiable", method=method,
                       reason=f"an independent model call answered \"{got[:60]}\"; it differs from the key "
                              "but may be a synonym, so it was not judged")


# The validator's UNVERIFIABLE outcomes in which the first independent reference ran and
# CONTRADICTED the answer, and no other reference confirmed that it was wrong
# (answers/validator.py: Python disputed inputs, SQL disputed datasets, math calculation). The checker saw the key contradicted, so an
# assessment does not ship it as merely "unverifiable" (A3-D8).
_CONTRADICTED_RE = re.compile(
    r"^(?:the first reference contradicts the answer|the answer and the independent reference disagree on"
    r"|the answer's query and the reference disagree on|the answer and the independent calculation disagree)",
    re.I)


def _check_coding(item: dict, slot: Slot, topic: str, pipeline_domain: str, client) -> AnswerCheck:
    method = "execution"
    if not settings.answer_verification_enabled:
        return AnswerCheck(status="unverifiable", method=method,
                           reason="answer execution is disabled by configuration")
    candidate = _as_candidate(item, slot, topic, pipeline_domain)
    seed = seed_parser.heuristic_parse(item["question"], pipeline_domain)
    result = answer_validator.validate_answer(candidate, seed, None, client=client)
    status = {"PASS": "verified", "FAIL": "failed"}.get(result.status, "unverifiable")
    if result.status == "PASS":
        reason = (f"{result.tests_passed}/{result.tests_run} sandbox tests matched an independently written "
                  f"reference" + (f" ({result.reference_agreement})" if result.reference_agreement else ""))
    else:
        reason = result.failure_reason or result.reference_agreement
    if result.status == "SKIPPED" and result.method == "premise":
        # The question itself is defective (e.g. "fix the bug" in correct code): regenerate it.
        status, reason = "failed", f"the question is defective: {reason}"
    elif result.status == "UNVERIFIABLE" and _CONTRADICTED_RE.match(result.failure_reason or ""):
        status, reason = "failed", f"contradicted by an independent reference and not confirmed: {reason}"
    return AnswerCheck(status=status, method=method, reason=reason)


def _check_descriptive(item: dict, slot: Slot, topic: str, pipeline_domain: str) -> AnswerCheck:
    verification = ps2_engine.verify_candidate(_as_candidate(item, slot, topic, pipeline_domain))
    verdict = verification.verdict
    supported = sum(1 for e in verification.evidence if e.supported)
    status = ("verified" if verdict == "trustworthy"
              else "failed" if verdict in ("misleading", "fabricated") else "unverifiable")
    detail = "; ".join(verification.reasons[:2])
    reason = f"PS2 verdict {verdict} (reliability {verification.reliability_score:.2f})"
    if status == "verified" and supported == 0:
        # PS2 scores a text with no checkable claim neutrally; nothing was confirmed.
        status = "unverifiable"
        reason += ", but no statement of the answer was confirmed by the reference corpus"
    elif status == "verified":
        reason += f", {supported} statement(s) confirmed by the reference corpus"
    return AnswerCheck(status=status, method="ps2", reason=reason + (f": {detail}" if detail else ""))


def _as_candidate(item: dict, slot: Slot, topic: str, pipeline_domain: str) -> Candidate:
    return Candidate(
        id=f"slot{slot.index}", question=item["question"], answer_key=item["answer_key"],
        domain=pipeline_domain, topic=topic, subtopic=item.get("subtopic"), difficulty=slot.difficulty,
        question_type=slot.question_type,
        learning_objective=f"The learner should understand {item.get('subtopic') or topic}.",
        variation_strategy="assessment",
    )


def check_answer(item: dict, slot: Slot, topic: str, pipeline_domain: str, *, verify: bool, client) -> AnswerCheck:
    """The answer-key check for one valid item. Never raises."""
    if not verify:
        return AnswerCheck(status="not_checked", method="none", reason="answer-key checks were not requested")
    try:
        if slot.question_type == "mcq":
            return _solver_mcq(item["question"], item["options"], item["answer_key"], client)
        if slot.question_type == "fill_in_blank":
            return _solver_blank(item["question"], item["answer_key"], client)
        if slot.question_type == "coding":
            return _check_coding(item, slot, topic, pipeline_domain, client)
        return _check_descriptive(item, slot, topic, pipeline_domain)
    except OllamaUnavailable as exc:
        return AnswerCheck(status="unverifiable", method="independent_solver",
                           reason=f"the local model is unavailable: {exc}"[:300])
    except Exception as exc:  # a checker bug must never verify or fail a key
        logger.exception("answer-key check failed")
        return AnswerCheck(status="unverifiable", method="none",
                           reason=f"answer-key check error: {type(exc).__name__}: {exc}"[:300])


# ======================================================================
# Generation
# ======================================================================
class _Run:
    """Shared state of one assessment run (accessed from the worker threads)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.accepted: list[str] = []  # question texts accepted so far, for duplicate checks
        self.by_type: dict[str, list[str]] = {}
        self.recent: list[str] = []  # accepted question texts of every type, for the prompt
        self.semantic_pool: list[str] = []  # accepted texts minus those whose key was rejected
        self.fatal: str | None = None
        self.gen_ms = 0.0
        self.check_ms = 0.0
        self.calls = 0
        self.retries = 0


def _generate_slot(slot: Slot, request: AssessmentRequest, run: _Run, client, domain_label: str,
                   pipeline_domain: str, stage: Callable[[str], None], stop: Callable[[], bool],
                   assessment_id: str) -> tuple[dict | None, list[str], AnswerCheck | None]:
    problems: list[str] = []
    for attempt in range(MAX_RETRIES + 1):
        if run.fatal:
            return None, [run.fatal], None
        if stop():
            return None, ["cancelled before this question was generated"], None
        with run.lock:
            avoid = list(run.recent)
        prompt = build_prompt(slot, request.topic, domain_label, avoid, problems)
        stage("generating" if attempt == 0 else "regenerating")
        started = time.perf_counter()
        try:
            raw = client.generate(
                prompt, system=SYSTEM, json_mode=True, max_tokens=_MAX_TOKENS[slot.question_type],
                temperature=0.7 if attempt == 0 else settings.regeneration_temperature,
            )
        except OllamaUnavailable as exc:
            # One failed call (a transient error or a single timeout) is retried within the
            # slot's budget; only a model still unavailable on the last attempt ends the run.
            if attempt < MAX_RETRIES:
                continue
            with run.lock:
                run.fatal = run.fatal or f"Local model unavailable: {exc}"
            return None, [run.fatal], None
        finally:
            with run.lock:
                run.gen_ms += (time.perf_counter() - started) * 1000
                run.calls += 1
                run.retries += 1 if attempt else 0
        data, parse_warnings = extract_json_object(raw)
        with run.lock:  # validate + claim the question atomically, so parallel slots cannot both pass
            item, problems = validate_item(slot.question_type, data, run.accepted, run.semantic_pool)
            if data is None:
                problems = [parse_warnings[-1] if parse_warnings else "unparseable output"]
            if item is not None:
                run.accepted.append(comparable_text(slot.question_type, item["question"], item["answer_key"]))
                run.recent.append(item["question"])
                run.semantic_pool.append(run.accepted[-1])
                run.by_type.setdefault(slot.question_type, []).append(item["question"])
        if item is not None:
            _shuffle_options(item, slot.index, assessment_id)  # before the solver sees them
            if request.verify_answer_keys:
                stage("checking_answer")
            started = time.perf_counter()
            check = check_answer(item, slot, request.topic, pipeline_domain,
                                 verify=request.verify_answer_keys, client=client)
            with run.lock:
                run.check_ms += (time.perf_counter() - started) * 1000
            if check.status != "failed":
                return item, [], check
            with run.lock:  # its corrected rewrite must not be blocked as a semantic near-duplicate
                compared = comparable_text(slot.question_type, item["question"], item["answer_key"])
                if compared in run.semantic_pool:
                    run.semantic_pool.remove(compared)
            # A key its own check calls wrong is not delivered: regenerate within the same
            # retry budget. The rejected question stays in `accepted`, so it is listed as one
            # not to repeat and a near-copy of it is rejected as a duplicate.
            problems = [f"answer key failed its check: {check.reason or 'no reason given'}"]
    return None, problems, None


def _shuffle_options(item: dict, slot_index: int, assessment_id: str) -> None:
    """Models put the right answer first far too often; a seeded shuffle spreads it. Items
    with a positional option ("All of the above", "Both A and B") keep their order."""
    if item.get("options") and not any(_POSITIONAL_RE.search(o) for o in item["options"]):
        rng = random.Random(f"{assessment_id}:{slot_index}")
        rng.shuffle(item["options"])


def generate_assessment(
    request: AssessmentRequest,
    *,
    client=None,
    progress: Callable[[dict[str, Any]], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    assessment_id: str | None = None,
) -> tuple[Assessment, str | None]:
    """Generate one assessment. Returns (assessment, fatal_error_or_None).

    The assessment always holds whatever was generated, so a failed or cancelled run
    still returns its partial result."""
    client = client or _default_client()
    stop = should_stop or (lambda: False)
    report = progress or (lambda _e: None)
    assessment_id = assessment_id or f"asmt_{uuid.uuid4().hex[:12]}"
    started = time.perf_counter()
    pipeline_domain = taxonomy.pipeline_domain_for(request.domain) or "programming"
    domain_label = next((a["label"] for a in taxonomy.subject_areas() if a["id"] == request.domain), request.domain)
    slots = plan_slots(request)
    run = _Run()
    done = [0]
    done_lock = threading.Lock()

    def stage_for(slot: Slot) -> Callable[[str], None]:
        def stage(name: str) -> None:
            with done_lock:
                report({"done": done[0], "total": len(slots), "stage": name, "slot": slot.index})
        return stage

    def work(slot: Slot):
        result = _generate_slot(slot, request, run, client, domain_label, pipeline_domain, stage_for(slot), stop,
                                assessment_id)
        with done_lock:
            done[0] += 1
            report({"done": done[0], "total": len(slots), "stage": "generated", "slot": slot.index})
        return result

    report({"done": 0, "total": len(slots), "stage": "generating"})
    workers = max(1, int(settings.generation_concurrency))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="assessment") as pool:
        outcomes = list(pool.map(work, slots))

    questions: list[Question] = []
    shortfall: list[ShortfallItem] = []
    for slot, (item, problems, check) in zip(slots, outcomes):
        if item is None:
            shortfall.append(ShortfallItem(difficulty=slot.difficulty, question_type=slot.question_type,
                                           reason="; ".join(problems) or "not generated"))
            continue
        subtopic = slot.subtopic or item.get("subtopic") or request.topic
        questions.append(Question(
            id=f"q{len(questions) + 1}", question=item["question"], question_type=slot.question_type,
            options=item["options"] if slot.question_type == "mcq" else None,
            answer_key=item["answer_key"], explanation=item.get("explanation"), difficulty=slot.difficulty,
            tags=QuestionTags(topic=request.topic, subtopic=subtopic, difficulty=slot.difficulty,
                              question_type=slot.question_type, domain=request.domain),
            answer_check=check or AnswerCheck(status="not_checked", method="none"),
        ))

    total_ms = (time.perf_counter() - started) * 1000
    summary = AssessmentSummary(
        requested=request.total_questions,
        generated=len(questions),
        by_difficulty={d: sum(1 for q in questions if q.difficulty == d) for d in DIFFICULTIES},
        by_type={t: sum(1 for q in questions if q.question_type == t) for t in request.question_types},
        answer_checks={s: sum(1 for q in questions if q.answer_check.status == s)
                       for s in ("verified", "failed", "unverifiable", "not_checked")},
        duplicate_rate=duplicate_rate([comparable_text(q.question_type, q.question, q.answer_key)
                                       for q in questions]),
        shortfall=shortfall,
        uncovered_subtopics=[s for s in request.subtopics if s not in {q.tags.subtopic for q in questions}],
    )
    assessment = Assessment(
        assessment_id=assessment_id,
        created_at=storage.utc_now(),
        request=request.model_dump(mode="json"),
        questions=questions,
        summary=summary,
        timings_ms={
            "generation_ms": round(run.gen_ms, 1),
            "answer_check_ms": round(run.check_ms, 1),
            "total_ms": round(total_ms, 1),
            "avg_per_question_ms": round(total_ms / len(questions), 1) if questions else 0.0,
            "model_calls": float(run.calls),
            "regenerations": float(run.retries),
        },
    )
    return assessment, run.fatal


# ======================================================================
# Persistence and export
# ======================================================================
def save_assessment(assessment: Assessment) -> None:
    storage.append_to(STORE, "assessments", assessment.model_dump(mode="json"), cap=MAX_STORED)


def load_assessments() -> list[dict]:
    return list(reversed(storage.read_json(STORE, default={"assessments": []}).get("assessments", [])))


def get_assessment(assessment_id: str) -> dict | None:
    return next((a for a in load_assessments() if a.get("assessment_id") == assessment_id), None)


def list_summaries() -> list[dict]:
    return [
        {
            "assessment_id": a.get("assessment_id"),
            "topic": (a.get("request") or {}).get("topic"),
            "created_at": a.get("created_at"),
            "total": (a.get("summary") or {}).get("generated", len(a.get("questions") or [])),
            "by_difficulty": (a.get("summary") or {}).get("by_difficulty", {}),
            "by_type": (a.get("summary") or {}).get("by_type", {}),
        }
        for a in load_assessments()
    ]


def export_rows(assessment: dict) -> list[dict[str, str]]:
    domain = (assessment.get("request") or {}).get("domain", "")
    rows = []
    for q in assessment.get("questions") or []:
        tags = q.get("tags") or {}
        rows.append({
            "id": q.get("id", ""),
            "question": q.get("question", ""),
            "question_type": q.get("question_type", ""),
            "options": " | ".join(q.get("options") or []),
            "answer_key": q.get("answer_key", ""),
            "explanation": q.get("explanation") or "",
            "topic": tags.get("topic", ""),
            "subtopic": tags.get("subtopic", ""),
            "difficulty": q.get("difficulty", ""),
            "domain": tags.get("domain", domain),
            "answer_check_status": (q.get("answer_check") or {}).get("status", ""),
        })
    return rows


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: Any) -> Any:
    """Generated text opened in a spreadsheet must stay text: a cell starting with a
    formula character is prefixed with an apostrophe (CSV/formula injection)."""
    return "'" + value if isinstance(value, str) and value.startswith(_FORMULA_START) else value


_csv_safe = csv_safe  # former private name, kept so existing callers keep working


def to_csv(assessment: dict) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    writer.writerows({k: csv_safe(v) for k, v in row.items()} for row in export_rows(assessment))
    return buf.getvalue()


def to_json(assessment: dict) -> str:
    return json.dumps(assessment, indent=2, ensure_ascii=False)


# ======================================================================
# Background jobs (mirrors backend/app/jobs.py, kept separate so the generation-job
# contract is untouched)
# ======================================================================
class AssessmentJobs:
    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def start(self, request: AssessmentRequest, *, client=None) -> dict[str, Any]:
        job_id = f"ajob_{uuid.uuid4().hex[:12]}"
        job = {
            "job_id": job_id,
            "status": "queued",
            "progress": {"done": 0, "total": request.total_questions, "stage": "queued"},
            "error": None,
            "assessment_id": None,
            "result": None,
            "_cancel": False,
        }
        with self._lock:
            self._jobs[job_id] = job
            while len(self._jobs) > MAX_STORED:
                oldest = next(iter(self._jobs))
                if self._jobs[oldest]["status"] not in TERMINAL:
                    break
                self._jobs.pop(oldest)
        threading.Thread(target=self._run, args=(job_id, request, client),
                         name=f"assessment-{job_id}", daemon=True).start()
        return {"job_id": job_id, "status": "queued"}

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            return {k: copy.deepcopy(v) for k, v in job.items() if not k.startswith("_")}

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job["status"] not in TERMINAL:
                job["_cancel"] = True
                job["progress"]["stage"] = "cancelling"
            return {"job_id": job_id, "status": job["status"]}

    def wait_idle(self, timeout: float = 60.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if not any(j["status"] not in TERMINAL for j in self._jobs.values()):
                    return True
            time.sleep(0.05)
        return False

    def _cancelled(self, job_id: str) -> bool:
        with self._lock:
            return bool(self._jobs[job_id]["_cancel"])

    def _progress(self, job_id: str) -> Callable[[dict[str, Any]], None]:
        def record(event: dict[str, Any]) -> None:
            with self._lock:
                job = self._jobs[job_id]
                job["progress"]["done"] = int(event.get("done", job["progress"]["done"]))
                job["progress"]["total"] = int(event.get("total", job["progress"]["total"]))
                if not job["_cancel"] and event.get("stage"):
                    job["progress"]["stage"] = event["stage"]
        return record

    def _run(self, job_id: str, request: AssessmentRequest, client) -> None:
        with self._lock:
            self._jobs[job_id]["status"] = "running"
            self._jobs[job_id]["progress"]["stage"] = "starting"
        try:
            assessment, fatal = generate_assessment(
                request, client=client, progress=self._progress(job_id),
                should_stop=lambda: self._cancelled(job_id),
            )
            cancelled = self._cancelled(job_id)
            status = "cancelled" if cancelled else ("failed" if fatal else "completed")
            if status == "completed":
                self._set_stage(job_id, "saving")
                save_assessment(assessment)
            logger.info("Assessment job %s %s: %s/%s questions, timings %s", job_id, status,
                        assessment.summary.generated, assessment.summary.requested, assessment.timings_ms)
            with self._lock:
                job = self._jobs[job_id]
                job["result"] = assessment.model_dump(mode="json")
                job["assessment_id"] = assessment.assessment_id if status == "completed" else None
                job["error"] = fatal if status == "failed" else None
                job["progress"]["stage"] = status
                job["status"] = status
        except Exception as exc:  # the job must always end in a terminal state
            logger.exception("Assessment job %s failed", job_id)
            with self._lock:
                job = self._jobs[job_id]
                job["error"] = f"{type(exc).__name__}: {exc}"
                job["progress"]["stage"] = "failed"
                job["status"] = "failed"

    def _set_stage(self, job_id: str, stage: str) -> None:
        with self._lock:
            self._jobs[job_id]["progress"]["stage"] = stage


assessment_jobs = AssessmentJobs()
