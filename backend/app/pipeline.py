"""The integrated PS8 + PS2 pipeline.

    seed -> parse -> plan -> generate -> PS8 structural validation
                                      -> PS2 reliability verification
                                      -> decision -> PASS / REVIEW / REJECT
                                                        |
                                              REJECT -> regeneration (bounded)

Regeneration is feedback-driven, never blind: the exact PS8 failure reasons and PS2
flagged spans are written into the next prompt. Attempts are capped by
`settings.max_regeneration_attempts`; a candidate that still fails at the cap is
routed to REVIEW rather than looping forever or being silently dropped.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Callable

from .config import settings
from .core import storage
from .core.ollama_client import OllamaUnavailable
from .core.timing import Stopwatch
from .decision.decision_engine import combined_feedback, decide
from .answers import validator as answer_validator
from .answers.sandbox import sandbox
from .ps2 import engine as ps2_engine
from .ps8 import generation_engine, seed_parser, variation_planner
from .ps8.contract import build_contract
from .ps8.validation.engine import compute_duplicate_rate, validate_candidate
from .schemas import (
    Candidate,
    PipelineCandidate,
    PipelineSummary,
    SeedMetadata,
    VariationPlanItem,
)

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[dict], None]


def _emit(progress: ProgressCallback | None, **event) -> None:
    """Report a real pipeline step to an observer (the UI polls these). Never raises."""
    if progress is None:
        return
    try:
        progress(event)
    except Exception:  # pragma: no cover - progress reporting must not break a run
        logger.debug("progress callback failed", exc_info=True)


def _evaluate(
    candidate: Candidate,
    seed: SeedMetadata,
    *,
    generated_so_far: list[str],
    accepted_texts: list[str],
    difficulty_shift: str | None,
    verify: bool,
    watch: Stopwatch | None = None,
    verify_answers: bool = False,
    client=None,
    on_stage: Callable[[str], None] | None = None,
):
    """Run the gates on one candidate and return (decision, structural, reliability).

    `on_stage`, if given, is told as each gate starts (`validating`, `verifying`,
    `checking_answer`), so the progress view can say what is actually running.

    Answer validation runs only when the question itself passed PS8 and PS2 found
    nothing actively wrong: a question that fails is regenerated whatever its answer,
    and executing code for it would only cost time. Its result is on
    `decision.answer_validation`.

    PS2 runs on every candidate, including ones PS8 has already failed, so each
    candidate carries a reliability score, verdict, flagged spans and evidence.
    The decision is unchanged by this: a PS8 failure is still a REJECT.
    """
    watch = watch or Stopwatch()
    stage = on_stage or (lambda _name: None)
    stage("validating")
    with watch.stage("ps8.structural_validation"):
        structural = validate_candidate(
            candidate,
            seed,
            previously_generated=generated_so_far,
            previously_accepted=accepted_texts,
            difficulty_shift=difficulty_shift,
        )

    reliability = None
    if verify:
        stage("verifying")
        with watch.stage("ps2.verification"):
            reliability = ps2_engine.verify_candidate(candidate)

    answer = None
    if verify_answers:
        if structural.passed and (reliability is None or reliability.verdict not in {"fabricated", "misleading"}):
            stage("checking_answer")  # the premise check, when there is one, runs inside this
            with watch.stage("answer.validation"):
                answer = answer_validator.validate_answer(candidate, seed, reliability, client=client)
            watch.add("answer.execution", answer.execution_time_ms)
            if answer.premise is not None:
                # Only questions that claim a defect pay this; it is part of answer.validation.
                watch.add("premise.validation", answer.premise.execution_time_ms)
        else:
            answer = answer_validator.skipped("the question failed validation, so its answer was not checked")

    result = decide(structural, reliability, answer)
    return result, structural, reliability


def run_pipeline(
    seed_question: str,
    domain: str,
    count: int,
    *,
    difficulty_shift: str | None = None,
    enable_regeneration: bool = True,
    verify: bool = True,
    verify_answers: bool | None = None,
    persist: bool = True,
    use_llm_parser: bool = True,
    progress: ProgressCallback | None = None,
    client=None,
    subject_area: str | None = None,
    job_id: str | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> tuple[SeedMetadata, list[PipelineCandidate], PipelineSummary, dict[str, float], list[str]]:
    """Execute the full integrated pipeline for one seed question.

    `progress`, if given, receives one event per real step as it starts (seed parsed;
    per variation and attempt: generating, validating (PS8), verifying (PS2),
    checking_answer, then regenerating or repairing_answer, and finally decided), so a
    UI can show true progress instead of a timer.
    """
    watch = Stopwatch()
    warnings: list[str] = []
    if verify_answers is None:
        verify_answers = settings.answer_verification_enabled
    if verify_answers:
        sandbox_ok, sandbox_detail = sandbox.status()
        if not sandbox_ok:
            warnings.append(
                f"Answer verification: the execution sandbox is unavailable ({sandbox_detail}); "
                "executable answers will be UNVERIFIABLE and routed to review"
            )

    _emit(progress, stage="parsing_seed", total=count, done=0)

    # ---- Step 1-2: parse the seed -----------------------------------
    with watch.stage("ps8.seed_parsing"):
        seed = seed_parser.parse_seed(seed_question, domain, use_llm=use_llm_parser)

    # ---- Step 2b: the seed contract (local, deterministic) ----------
    # What every variation must keep; the prompt and the validator both read it.
    with watch.stage("ps8.seed_contract"):
        seed = seed.model_copy(update={"contract": build_contract(seed)})

    # ---- Step 3: plan the variations --------------------------------
    with watch.stage("ps8.variation_planning"):
        plan = variation_planner.plan_variations(
            seed, count, difficulty_shift=difficulty_shift
        )

    accepted_texts = storage.accepted_question_texts() if persist else []
    generated_texts: list[str] = []
    results: list[PipelineCandidate] = []
    regeneration_attempts = 0

    # ---- Step 4-9: generate, validate, verify, decide ---------------
    for item in plan:
        # A background job can be cancelled between candidates; what was already
        # decided stays decided (and persisted).
        if should_stop is not None and should_stop():
            warnings.append(
                f"Cancelled before variation {item.index + 1}: "
                f"{len(results)} of {count} candidates were decided"
            )
            break
        parse_errors: list[str] = []

        def stage_reporter(attempt: int, _item=item) -> Callable[[str], None]:
            # One gate starting, for this variation and attempt (progress only).
            return lambda stage: _emit(
                progress, stage=stage, total=count, done=len(results),
                variation=_item.index + 1, attempt=attempt,
            )

        _emit(
            progress, stage="generating", total=count, done=len(results),
            variation=item.index + 1, attempt=1,
            strategy=item.strategy, method=item.method,
        )
        try:
            with watch.stage("ps8.generation"):
                candidate = generation_engine.generate_one(
                    seed,
                    item,
                    avoid_questions=accepted_texts + generated_texts,
                    difficulty_shift=difficulty_shift,
                    errors=parse_errors,
                    client=client,
                )
        except OllamaUnavailable as exc:
            warnings.append(f"Generation stopped at variation {item.index + 1}: {exc}")
            logger.error("Pipeline aborted: %s", exc)
            break

        if candidate is None:
            warnings.append(
                f"Variation {item.index + 1} ({item.strategy}): model output could not "
                f"be parsed into a candidate after {len(parse_errors)} attempt(s)"
                + (f" - {parse_errors[-1]}" if parse_errors else "")
            )
            continue

        with watch.stage("pipeline.evaluation"):
            result, structural, reliability = _evaluate(
                candidate,
                seed,
                generated_so_far=generated_texts,
                accepted_texts=accepted_texts,
                difficulty_shift=difficulty_shift,
                verify=verify,
                watch=watch,
                verify_answers=verify_answers,
                client=client,
                on_stage=stage_reporter(1),
            )

        history: list[dict] = []
        attempts = 1
        answer_repairs = 0

        # ---- Step 10: bounded, feedback-driven regeneration ---------
        while (
            enable_regeneration
            and result.decision == "REJECT"
            and attempts <= settings.max_regeneration_attempts
        ):
            s_reasons, r_reasons, spans = combined_feedback(structural, reliability)
            answer = result.answer_validation
            # The question passed and only its answer failed: repair the answer and
            # keep the question (and with it the seed contract, strategy, objective
            # and difficulty), within a small budget before regenerating outright.
            answer_only = (
                answer is not None and answer.status == "FAIL" and structural.passed
                and answer_repairs < settings.max_answer_repairs
            )
            premise = answer.premise if answer is not None else None
            false_premise = premise is not None and premise.status == "FALSE"
            if false_premise:
                # A defect of the question itself: the QUESTION is regenerated, with the
                # evidence, never the answer.
                s_reasons = [f"false premise: {premise.reason}"] + s_reasons
            history.append(
                {
                    "attempt": attempts,
                    "rejected_question": candidate.question,
                    "decision": result.decision,
                    "structural_reasons": s_reasons,
                    "reliability_reasons": r_reasons,
                    "flagged_spans": spans,
                    "structural_passed": structural.passed,
                    "reliability_score": (
                        reliability.reliability_score if reliability is not None else None
                    ),
                    "verdict": reliability.verdict if reliability is not None else None,
                    "answer_status": answer.status if answer is not None else None,
                    "answer_failure": answer.failure_reason if answer is not None else None,
                    "answer_tests": (
                        f"{answer.tests_passed}/{answer.tests_run}"
                        if answer is not None and answer.tests_run else None
                    ),
                    "premise_status": premise.status if premise is not None else None,
                    "action": (
                        "regenerate question (false premise)" if false_premise
                        else "repair answer" if answer_only else "regenerate question"
                    ),
                }
            )
            if answer is not None and answer.status == "FAIL":
                r_reasons = [f"answer failed verification: {answer.failure_reason}"] + r_reasons

            _emit(
                progress, stage="repairing_answer" if answer_only else "regenerating",
                total=count, done=len(results),
                variation=item.index + 1, attempt=attempts + 1,
                reason=(s_reasons + r_reasons + ["no reason recorded"])[0],
            )
            logger.info(
                "Regenerating variation %s (attempt %s/%s): %s",
                item.index + 1,
                attempts,
                settings.max_regeneration_attempts,
                "; ".join(s_reasons[:2] + r_reasons[:1]) or "no reason recorded",
            )

            try:
                if answer_only:
                    answer_repairs += 1
                    with watch.stage("answer.repair"):
                        replacement = generation_engine.repair_answer(
                            seed,
                            candidate,
                            failure=answer.failure_reason or "the answer is wrong",
                            evidence=answer.evidence,
                            attempt=attempts,
                            client=client,
                        )
                else:
                    with watch.stage("ps8.regeneration"):
                        replacement = generation_engine.regenerate_one(
                            seed,
                            item,
                            rejected_question=candidate.question,
                            structural_reasons=s_reasons,
                            reliability_reasons=r_reasons,
                            flagged_spans=spans,
                            avoid_questions=accepted_texts + generated_texts,
                            difficulty_shift=difficulty_shift,
                            attempt=attempts,
                            client=client,
                        )
            except OllamaUnavailable as exc:
                warnings.append(f"Regeneration failed for variation {item.index + 1}: {exc}")
                break

            regeneration_attempts += 1
            attempts += 1

            if replacement is None:
                warnings.append(
                    f"Regeneration attempt {attempts - 1} for variation "
                    f"{item.index + 1} produced unparseable output"
                )
                continue

            candidate = replacement
            with watch.stage("pipeline.evaluation"):
                result, structural, reliability = _evaluate(
                    candidate,
                    seed,
                    generated_so_far=generated_texts,
                    accepted_texts=accepted_texts,
                    difficulty_shift=difficulty_shift,
                    verify=verify,
                    watch=watch,
                    verify_answers=verify_answers,
                    client=client,
                    on_stage=stage_reporter(attempts),
                )

        # Hit the cap and still failing: a human decides, we do not discard silently.
        decision = result.decision
        extra_reasons = list(result.reasons)
        if (
            decision == "REJECT"
            and enable_regeneration
            and attempts > settings.max_regeneration_attempts
        ):
            decision = "REVIEW"
            extra_reasons.append(
                f"REVIEW: reached the maximum of {settings.max_regeneration_attempts} "
                "regeneration attempts without passing both gates - routed to human "
                "review instead of being discarded"
            )

        status = {
            "PASS": "accepted",
            "REVIEW": "review",
            "REJECT": "rejected",
        }[decision]

        pipeline_candidate = PipelineCandidate(
            candidate=candidate,
            decision=decision,  # type: ignore[arg-type]
            decision_reasons=extra_reasons,
            structural_validation=structural,
            reliability_verification=reliability,
            answer_validation=result.answer_validation,
            status=status,  # type: ignore[arg-type]
            attempts=attempts,
            regeneration_history=history,
            subject_area=subject_area,
        )
        results.append(pipeline_candidate)
        _emit(
            progress, stage="decided", total=count, done=len(results),
            variation=item.index + 1, decision=decision, attempts=attempts,
            candidate=pipeline_candidate,
        )

        # Only accepted questions become duplicate-detection memory for this run;
        # a rejected candidate should not block a later good one.
        if decision == "PASS":
            generated_texts.append(candidate.question)

        # ---- Step 11: persist ---------------------------------------
        if persist:
            _persist(pipeline_candidate, seed, job_id)

    # ---- Summary ----------------------------------------------------
    with watch.stage("pipeline.summary"):
        summary = _summarise(results, requested=count, regeneration_attempts=regeneration_attempts)

    if persist:
        storage.audit(
            "pipeline_run",
            seed=seed_question[:200],
            domain=seed.domain,
            requested=count,
            passed=summary.passed,
            review=summary.review,
            rejected=summary.rejected,
            regeneration_attempts=regeneration_attempts,
        )

    return seed, results, summary, watch.as_dict(), warnings


def _persist(item: PipelineCandidate, seed: SeedMetadata, job_id: str | None = None) -> None:
    """Write one evaluated candidate to the appropriate local JSON store."""
    record = {
        "id": item.candidate.id,
        "question": item.candidate.question,
        "answer_key": item.candidate.answer_key,
        "domain": item.candidate.domain,
        "topic": item.candidate.topic,
        "subtopic": item.candidate.subtopic,
        "difficulty": item.candidate.difficulty,
        "difficulty_score": item.candidate.difficulty_score,
        "question_type": item.candidate.question_type,
        "learning_objective": item.candidate.learning_objective,
        "test_cases": [tc.model_dump() for tc in item.candidate.test_cases],
        "variation_strategy": item.candidate.variation_strategy,
        "subject_area": item.subject_area,
        "strategy_label": item.candidate.strategy_label,
        "solution_method": item.candidate.solution_method,
        "seed_question": seed.raw_seed,
        "job_id": job_id,
        "decision": item.decision,
        "validation_status": {
            "PASS": "passed both gates",
            "REVIEW": "awaiting human review",
            "REJECT": "rejected",
        }[item.decision],
        "structural_passed": (
            item.structural_validation.passed if item.structural_validation else None
        ),
        "attempts": item.attempts,
        "regeneration_history": item.regeneration_history,
        "answer_validation": item.answer_validation.model_dump() if item.answer_validation else None,
        "created_at": storage.utc_now(),
    }

    if item.reliability_verification is not None:
        record["reliability_score"] = item.reliability_verification.reliability_score
        record["verdict"] = item.reliability_verification.verdict
        record["hallucination_probability"] = (
            item.reliability_verification.hallucination_probability
        )

    if item.decision == "PASS":
        storage.save_accepted_question(record)
    elif item.decision == "REVIEW":
        storage.save_review_item(
            {
                **record,
                "review_reasons": item.decision_reasons,
                "flagged_spans": (
                    [s.model_dump() for s in item.reliability_verification.flagged_spans]
                    if item.reliability_verification
                    else []
                ),
                "evidence": (
                    [e.model_dump() for e in item.reliability_verification.evidence]
                    if item.reliability_verification
                    else []
                ),
                "structural_reasons": (
                    item.structural_validation.reasons if item.structural_validation else []
                ),
            }
        )

    storage.save_validation_report(
        {
            "candidate_id": item.candidate.id,
            "question": item.candidate.question[:400],
            "domain": item.candidate.domain,
            "subject_area": item.subject_area,
            "seed_question": seed.raw_seed,
            "job_id": job_id,
            "difficulty": item.candidate.difficulty,
            "difficulty_score": item.candidate.difficulty_score,
            "variation_strategy": item.candidate.variation_strategy,
            "solution_method": item.candidate.solution_method,
            "decision": item.decision,
            "decision_reasons": item.decision_reasons,
            "attempts": item.attempts,
            "regeneration_history": item.regeneration_history,
            "structural_validation": (
                item.structural_validation.model_dump() if item.structural_validation else None
            ),
            "reliability_verification": (
                item.reliability_verification.model_dump()
                if item.reliability_verification
                else None
            ),
            "answer_validation": item.answer_validation.model_dump() if item.answer_validation else None,
            "created_at": storage.utc_now(),
        }
    )


def _summarise(
    results: list[PipelineCandidate], *, requested: int, regeneration_attempts: int
) -> PipelineSummary:
    passed = sum(1 for r in results if r.decision == "PASS")
    review = sum(1 for r in results if r.decision == "REVIEW")
    rejected = sum(1 for r in results if r.decision == "REJECT")

    scores = [
        r.reliability_verification.reliability_score
        for r in results
        if r.reliability_verification is not None
    ]
    flagged = sum(
        len(r.reliability_verification.flagged_spans)
        for r in results
        if r.reliability_verification is not None
    )

    # Duplicate rate is measured over what we would actually ship.
    shipped = [r.candidate.question for r in results if r.decision in {"PASS", "REVIEW"}]

    return PipelineSummary(
        requested=requested,
        generated=len(results),
        passed=passed,
        review=review,
        rejected=rejected,
        duplicate_rate=compute_duplicate_rate(shipped),
        regeneration_attempts=regeneration_attempts,
        mean_reliability_score=round(sum(scores) / len(scores), 4) if scores else 0.0,
        flagged_span_count=flagged,
        answer_status_counts=dict(Counter(r.answer_validation.status for r in results if r.answer_validation)),
        answer_tests_run=sum(r.answer_validation.tests_run for r in results if r.answer_validation),
        answer_tests_passed=sum(r.answer_validation.tests_passed for r in results if r.answer_validation),
        answer_repairs=sum(1 for r in results for h in r.regeneration_history if h.get("action") == "repair answer"),
        premise_status_counts=dict(Counter(
            r.answer_validation.premise.status for r in results
            if r.answer_validation and r.answer_validation.premise
        )),
    )
