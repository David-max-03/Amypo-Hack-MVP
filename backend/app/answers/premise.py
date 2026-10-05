"""Is the question's own premise true?

"The following query does not work - fix it" is only a valid question if the query
really does not work. Answer validation checks the answer; it cannot notice that the
material the question calls wrong is in fact correct, so such a question used to PASS
with a correct answer to a false premise.

The check reuses the answer validator unchanged: the material the question gives
(code, a query, a stated result) is validated exactly as an answer would be - the same
independent reference, the same inputs, the same sandbox.

    material passes the reference  -> FALSE   (the question claims a defect that is not there)
    material fails the reference   -> TRUE    (the defect is real; the answer is checked next)
    cannot be established          -> UNVERIFIABLE
    the question claims no defect  -> NOT_APPLICABLE (nothing extra is done)

Detection is a small grammar, not a phrase list. A claim only counts when it is about
material the question itself presents ("the error in the query", "the function
contains a bug", "the student's solution is incorrect"); "write a function that finds
errors in a log file" or "explain how errors are handled" claim nothing.
"""

from __future__ import annotations

import re
import time

from ..schemas import Candidate, PremiseValidation
from . import reference as refs
from .sandbox import SandboxUnavailable, sandbox

# ----------------------------------------------------------------------
# Detection
# ----------------------------------------------------------------------
_DEFECT = r"(?:errors?|bugs?|mistakes?|flaws?|issues?|problems?)"
# "error-handling", "error messages", "error codes" are not claims of a defect.
_COMPOUND = r"(?:handling|handlers?|messages?|codes?|cases?|checks?|checking|rates?|logs?|bars?|terms?|reporting|correction)"
_DNP = rf"(?<![\w-]){_DEFECT}\b(?![\s-]*{_COMPOUND}\b)"
# What a question can present to the learner as material.
_ARTIFACT = (
    r"(?:code|query|queries|sql|function|method|class|program|snippet|script|implementation|"
    r"solution|algorithm|calculation|computation|derivation|factori[sz]ation|working|work|"
    r"answer|proof|steps?|result|statement|expression|formula)"
)
_FINDING = (
    r"(?:find|finds|finding|identify|identifies|identifying|locate|locating|spot|fix|fixes|"
    r"fixing|correct|corrects|correcting|debug|debugging|diagnose|diagnosing|explain|"
    r"explaining|point\s+out|describe|describing)"
)
# Words that turn "explain ... errors" into a description, not a claim.
_STOP = {"how", "why", "when", "where", "whether", "which", "handle", "handles", "handled",
         "handling", "log", "logs", "logged", "raise", "raises", "raised", "throw", "throws",
         "catch", "catches", "report", "reports", "avoid", "avoids", "prevent", "prevents"}
_PRESENTS = re.compile(
    r"```|\bthe following\b|\bbelow\b|\bgiven\b|\bprovided\b|\bstudent'?s?\b|\bhere is\b|"
    r"\bpartial solution\b|\bthis (?:code|query|function|solution|implementation|calculation)\b",
    re.I,
)
# The defect noun is the object: "the error in the query", "a bug present in the code"
# - but not "errors are handled in the code" (a verb in between makes it a description).
_DEFECT_IN_ARTIFACT = re.compile(
    rf"{_DNP}\s+(?:(?!(?:is|are|was|were|be|been|handled|raised|logged|reported|caught)\b)\w+\s+)?"
    rf"(?:in|with|of)\b[^.?!\n]{{0,30}}?\b{_ARTIFACT}\b", re.I)
# The material must be the subject of the defect predicate: the gap may not cross a
# clause ("a function that returns False if the password is wrong" is not a claim).
_GAP = r"(?:(?!\b(?:that|which|who|if|when|whether|unless|where|because|so|returns?|takes?|given)\b)[^.?!\n]){0,60}?"
_ARTIFACT_IS_WRONG = re.compile(
    rf"\b{_ARTIFACT}\b{_GAP}\b(?:is|are|was|were)\s+(?:not\s+correct|incorrect|"
    rf"wrong|flawed|buggy|broken|faulty|erroneous)\b", re.I)
_ARTIFACT_HAS_DEFECT = re.compile(
    rf"\b{_ARTIFACT}\b{_GAP}\b(?:contains?|has|have|had)\b[^.?!\n]{{0,25}}?{_DNP}", re.I)
_ARTIFACT_FAILS = re.compile(
    rf"\b{_ARTIFACT}\b{_GAP}\b(?:does\s+not|doesn'?t|did\s+not|didn'?t|fails?\s+to|"
    rf"will\s+not|won'?t)\s+(?:\w+\s+){{0,2}}?(?:work|produce|return|compute|give|sort|find|handle)\b",
    re.I)
_WHAT_IS_WRONG = re.compile(r"\bwhat(?:'s|\s+is|\s+went)\s+wrong\b", re.I)


# "standard error", "truncation error", "margin of error" name quantities, not defects.
_ERROR_QUANTITY = re.compile(
    r"\b(?:standard|truncation|rounding|round-off|roundoff|absolute|relative|approximation|squared|"
    r"measurement|sampling|percentage|percent|quantization|discretization|type\s+(?:i|ii|1|2))\s+errors?\b"
    r"|\bmargins?\s+of\s+errors?\b|\berror\s+(?:bounds?|terms?|estimates?|analysis|propagation|functions?)\b",
    re.I)
# A claim that names a non-functional defect cannot be refuted by correct outputs.
NON_FUNCTIONAL = re.compile(
    r"\b(?:performance|perform(?:s|ing)?\s+poorly|slow|slowly|inefficien\w*|efficien\w*|complexity|"
    r"time\s+limit|memory|readab\w*|style|naming|maintainab\w*|security|secure|vulnerab\w*|injection|"
    r"unsafe|deprecated|warning)\b", re.I)
# "Explain why the query does not return duplicates" describes behaviour; it claims no defect.
_DESCRIBES = re.compile(r"\b(?:why|how|whether)\b", re.I)


def _sentence_before(text: str, index: int) -> str:
    start = max(text.rfind(".", 0, index), text.rfind("?", 0, index), text.rfind("!", 0, index),
                text.rfind("\n", 0, index))
    return text[start + 1:index]


def _finding_claim(question: str) -> str | None:
    """'find / identify / fix ... the error' with no 'how / why / handle' in between."""
    for m in re.finditer(rf"\b{_FINDING}\b", question, re.I):
        words = re.findall(r"[\w'-]+", question[m.end():m.end() + 80])[:6]
        for i, w in enumerate(words):
            if w.lower() in _STOP:
                break
            if re.fullmatch(_DEFECT, w, re.I):
                if i + 1 < len(words) and re.fullmatch(_COMPOUND, words[i + 1], re.I):
                    break
                return f"{m.group(0)} {' '.join(words[:i + 1])}"
            if "-" in w and re.match(_DEFECT, w, re.I):
                break  # "error-handling"
    return None


def premise_claim(question: str) -> str | None:
    """The text claiming that the question's own material is wrong, or None."""
    question = _ERROR_QUANTITY.sub("quantity", question or "")
    for pattern in (_ARTIFACT_IS_WRONG, _ARTIFACT_HAS_DEFECT, _ARTIFACT_FAILS, _DEFECT_IN_ARTIFACT):
        for m in pattern.finditer(question):
            if _DESCRIBES.search(_sentence_before(question, m.start())):
                continue
            return m.group(0).strip()
    if _PRESENTS.search(question):
        m = _WHAT_IS_WRONG.search(question)
        if m:
            return m.group(0)
        return _finding_claim(question)
    return None


# ----------------------------------------------------------------------
# Material and checks
# ----------------------------------------------------------------------
# Sentences that report someone's work: only their results are the material.
_ATTRIBUTED = re.compile(
    r"\b(?:student|concludes?|concluded|found|finds|got|gets|obtained|obtains|claims?|claimed|"
    r"calculated|computed|wrote|writes|answered|solution|result|working|partial)\b", re.I)


def _status_from(answer_status: str) -> str:
    return {"PASS": "FALSE", "FAIL": "TRUE"}.get(answer_status, "UNVERIFIABLE")


def _code_premise(candidate: Candidate, kind: str, claim: str, client) -> PremiseValidation:
    from . import validator  # the validator imports this module

    # Material shown in a code block is the material; prose such as "should select all
    # customers" is not a query.
    fenced = "\n".join(re.findall(r"```[\w+-]*\n?(.*?)```", candidate.question or "", re.S))
    source = fenced or candidate.question
    material = validator.extract_python(source) if kind == "python" else validator.extract_sql(source)
    if not material:
        return PremiseValidation(status="UNVERIFIABLE", claim=claim, artifact_kind=kind, method="none",
                                 reason="the question claims its material is wrong but does not contain it")
    probe = candidate.model_copy(update={"answer_key": material, "test_cases": []})
    # Strict: "the material has no error" needs an exact match with the reference.
    check = (validator.validate_python(probe, client, strict=True) if kind == "python"
             else validator.validate_sql(probe, client, strict=True))
    # A query SQLite cannot run stays UNVERIFIABLE: the failure may come from another
    # dialect (SQL Server TOP, PostgreSQL ::) or from table/column names the generated
    # schema chose differently, so it does not prove the material defective - and a
    # TRUE premise followed by a SQLite-compatible answer could otherwise PASS.
    status = _status_from(check.status)
    if status == "FALSE" and len({e.get("expected") for e in check.evidence}) < 2:
        # Every expected result was the same (e.g. NULL on every dataset): such checks
        # cannot tell correct material from wrong material, so they prove nothing.
        status = "UNVERIFIABLE"
        check.failure_reason = "every reference result was identical, so the checks cannot show the material is correct"
    if status == "FALSE" and NON_FUNCTIONAL.search(claim + " " + (candidate.question or "")):
        # Correct outputs do not refute a claim about speed, style or security.
        status = "UNVERIFIABLE"
    noun = "code" if kind == "python" else "query"
    reason = {
        "FALSE": (f"the {noun} the question calls wrong passes all {check.tests_run} checks against an "
                  f"independent reference - it contains no error"),
        "TRUE": f"the {noun} is indeed wrong: {check.failure_reason}",
        "UNVERIFIABLE": (f"the claimed defect could not be checked: "
                         + (check.failure_reason or "the claim is about more than the outputs, which match the reference")),
    }[status]
    return PremiseValidation(status=status, claim=claim, artifact_kind=kind, method=check.method,
                             tests_run=check.tests_run, tests_passed=check.tests_passed,
                             reason=reason, evidence=check.evidence[:6])


def _math_premise(candidate: Candidate, claim: str, client) -> PremiseValidation:
    from . import validator

    text = (candidate.question or "").replace("\\(", "").replace("\\)", "").replace("$", "")
    stated: list[list[str]] = []
    for sentence in re.split(r"\n+|(?<=[.?!])\s+", text):
        markers = list(_ATTRIBUTED.finditer(sentence))
        if not markers:
            continue
        # The work being judged follows its attribution ("... partial solution: g'(x) = 12x^2 - 2",
        # "... concludes that x = 2 and x = 3"); the problem's own givens come before it.
        found = (validator._results_in(sentence[markers[-1].end():].strip().rstrip("."))
                 or validator._results_in(sentence.strip().rstrip(".")))
        if found and found not in stated:
            stated.append(found)
    if not stated:
        return PremiseValidation(status="UNVERIFIABLE", claim=claim, artifact_kind="math", method="math",
                                 reason="the question calls a result wrong but states no result to check")
    ref = refs.reference("math", candidate.question, client=client)
    if not ref or ref.get("computable") is False or not isinstance(ref.get("program"), str) \
            or not ref["program"].strip():
        return PremiseValidation(status="UNVERIFIABLE", claim=claim, artifact_kind="math", method="math",
                                 reason="the question could not be turned into an independent calculation")
    evidence = []
    for values in stated[:4]:
        run = sandbox.run({"mode": "math", "program": ref["program"], "candidate": values})
        res = run.get("result", {}) if run.get("ok") else {}
        if not res or "reference_error" in res:
            return PremiseValidation(status="UNVERIFIABLE", claim=claim, artifact_kind="math", method="math",
                                     evidence=evidence, reason="the independent calculation did not run")
        evidence.append({"input": "result the question calls wrong", "expected": ", ".join(res.get("reference", [])),
                         "actual": ", ".join(values), "passed": bool(res.get("match"))})
        if res.get("match"):
            return PremiseValidation(
                status="FALSE", claim=claim, artifact_kind="math", method="math", tests_run=len(evidence),
                tests_passed=1, evidence=evidence,
                reason=(f"the result the question calls wrong ({', '.join(values)}) equals an independent "
                        f"calculation - there is no error to find"))
    return PremiseValidation(status="TRUE", claim=claim, artifact_kind="math", method="math",
                             tests_run=len(evidence), evidence=evidence,
                             reason="the result the question calls wrong differs from an independent calculation")


def check_premise(candidate: Candidate, kind: str, client=None) -> PremiseValidation:
    """The premise of `candidate`'s question. Never raises."""
    claim = premise_claim(candidate.question)
    if claim is None:
        return PremiseValidation(status="NOT_APPLICABLE")
    started = time.perf_counter()
    try:
        if kind in {"python", "sql"}:
            result = _code_premise(candidate, kind, claim, client)
        elif kind == "math":
            result = _math_premise(candidate, claim, client)
        else:
            result = PremiseValidation(
                status="UNVERIFIABLE", claim=claim, artifact_kind=kind, method="none",
                reason="the question claims its material is wrong, and that kind of material cannot be checked objectively")
    except SandboxUnavailable as exc:
        result = PremiseValidation(status="UNVERIFIABLE", claim=claim, artifact_kind=kind,
                                   reason=f"the execution sandbox is unavailable: {exc}")
    except Exception as exc:  # a checker bug must never decide a premise
        result = PremiseValidation(status="UNVERIFIABLE", claim=claim, artifact_kind=kind,
                                   reason=f"premise check error: {type(exc).__name__}: {exc}"[:200])
    result.execution_time_ms = round((time.perf_counter() - started) * 1000, 1)
    return result
