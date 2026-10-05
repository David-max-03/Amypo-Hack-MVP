"""Shared fixtures.

The unit suite never touches Ollama: generation is faked so the tests are fast and
deterministic. Tests that genuinely need the model are marked `integration` and skip
themselves when Ollama is not reachable.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from backend.app.config import settings
from backend.app.core import storage
from backend.app.ps2.source_verification import corpus
from backend.app.ps8 import seed_parser, variation_planner
from backend.app.schemas import Candidate, SeedMetadata, VariationPlanItem

REPO_ROOT = Path(__file__).resolve().parents[2]

# A coding question's answer key must be real code, so fixtures default to one.
REFERENCE_SOLUTION = (
    "def reverse(head):\n"
    "    prev = None\n"
    "    while head:\n"
    "        head.next, prev, head = prev, head, head.next\n"
    "    return prev\n"
    "Three pointers rewire each next pointer in one O(n) pass."
)
# Plan item 2 of a coding seed is assigned the recursive method.
RECURSIVE_SOLUTION = (
    "def reverse(head, prev=None):\n"
    "    if head is None:\n"
    "        return prev\n"
    "    rest = head.next\n"
    "    head.next = prev\n"
    "    return reverse(rest, head)\n"
    "Each call reverses one link and recurses on the rest of the list."
)


@pytest.fixture(autouse=True)
def _answer_verification_off_by_default(request, monkeypatch):
    """Tests written before answer verification fake the model with scripted outputs
    that cannot also serve as independent references, so answer verification is off
    for them. Tests about it opt in with @pytest.mark.answer_verification."""
    if request.node.get_closest_marker("answer_verification") is None:
        monkeypatch.setattr(settings, "answer_verification_enabled", False)
    if request.node.get_closest_marker("sandbox") is not None:
        from backend.app.answers.sandbox import sandbox

        ok, detail = sandbox.status(refresh=True)
        if not ok:
            pytest.skip(f"execution sandbox unavailable: {detail}")


@pytest.fixture
def temp_data_dir(monkeypatch):
    """Point storage at a throwaway directory seeded with the real corpus."""
    tmp = Path(tempfile.mkdtemp(prefix="amypo-test-"))
    shutil.copy(
        REPO_ROOT / "data" / "reference_corpus.json", tmp / "reference_corpus.json"
    )
    monkeypatch.setattr(settings, "data_dir", tmp)
    corpus.reset()
    storage.ensure_data_files()
    yield tmp
    corpus.reset()
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def seed() -> SeedMetadata:
    """A deterministic seed - parsed heuristically, so no model is involved."""
    return seed_parser.heuristic_parse(
        "Write a function to reverse a singly linked list.", "programming"
    )


@pytest.fixture
def plan(seed) -> list[VariationPlanItem]:
    return variation_planner.plan_variations(seed, 5)


def make_candidate(
    question: str,
    *,
    answer_key: str = REFERENCE_SOLUTION,
    difficulty: str = "medium",
    difficulty_score: float = 0.55,
    domain: str = "programming",
    strategy: str = "scenario",
    **kwargs,
) -> Candidate:
    """Build a Candidate directly, bypassing the model."""
    defaults = dict(
        id="q_test",
        question=question,
        answer_key=answer_key,
        domain=domain,
        topic="Singly Linked List",
        difficulty=difficulty,
        difficulty_score=difficulty_score,
        question_type="coding",
        learning_objective="The learner should be able to implement singly linked list.",
        variation_strategy=strategy,
        strategy_label=strategy.title(),
    )
    defaults.update(kwargs)
    return Candidate(**defaults)


@pytest.fixture
def candidate_factory():
    return make_candidate


class FakeOllama:
    """Returns scripted responses in order, recording every prompt it received."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []
        self.calls = 0

    def generate(self, prompt: str, **kwargs) -> str:
        self.prompts.append(prompt)
        self.calls += 1
        if not self.responses:
            raise AssertionError("FakeOllama ran out of scripted responses")
        return self.responses.pop(0)

    def status(self):  # pragma: no cover - only used by health checks
        from backend.app.core.ollama_client import OllamaStatus

        return OllamaStatus(True, "fake", "fake-model", True, ["fake-model"], "ok")


@pytest.fixture
def fake_ollama():
    return FakeOllama


def candidate_json(question: str, answer: str = None, **extra) -> str:
    answer = REFERENCE_SOLUTION if answer is None else answer
    payload = {
        "question": question,
        "answer_key": answer,
        "domain": "programming",
        "topic": "Linked Lists",
        "difficulty": "medium",
        "question_type": "coding",
        "learning_objective": "The learner should be able to implement linked list reversal.",
        "test_cases": [],
    }
    payload.update(extra)
    return json.dumps(payload)


@pytest.fixture
def ollama_available() -> bool:
    from backend.app.core.ollama_client import ollama

    status = ollama.status()
    return status.reachable and status.model_available


requires_ollama = pytest.mark.skipif(
    not __import__("backend.app.core.ollama_client", fromlist=["ollama"])
    .ollama.status()
    .model_available,
    reason="Ollama is not running or the configured model is not pulled",
)
