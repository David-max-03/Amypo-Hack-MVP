"""PS8 assessment generation endpoints.

    POST /assessments/jobs                 start a background generation job (202)
    GET  /assessments/jobs/{job_id}        live job state (progress, error, result)
    POST /assessments/jobs/{job_id}/cancel stop before the next question
    GET  /assessments                      saved assessments, newest first
    GET  /assessments/{assessment_id}      one saved assessment
    GET  /assessments/{assessment_id}/export?format=json|csv
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from ..ps8 import assessment as assessments
from ..ps8.assessment import AssessmentRequest

router = APIRouter(tags=["Assessments"])

_NO_JOB = "No assessment job {!r} (jobs live until the backend restarts)"


@router.post("/assessments/jobs", status_code=202, summary="Start generating an assessment")
def start_assessment_job(request: AssessmentRequest) -> dict:
    return assessments.assessment_jobs.start(request)


@router.get("/assessments/jobs/{job_id}", summary="Live state of one assessment job")
def get_assessment_job(job_id: str) -> dict:
    job = assessments.assessment_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=_NO_JOB.format(job_id))
    return job


@router.post("/assessments/jobs/{job_id}/cancel", summary="Stop an assessment job before its next question")
def cancel_assessment_job(job_id: str) -> dict:
    job = assessments.assessment_jobs.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=_NO_JOB.format(job_id))
    return job


@router.get("/assessments", summary="Saved assessments, newest first")
def list_assessments() -> list[dict]:
    return assessments.list_summaries()


@router.get("/assessments/{assessment_id}", summary="One saved assessment")
def get_assessment(assessment_id: str) -> dict:
    found = assessments.get_assessment(assessment_id)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No assessment {assessment_id!r}")
    return found


@router.get("/assessments/{assessment_id}/export", summary="Download an assessment as JSON or CSV")
def export_assessment(assessment_id: str, format: Literal["json", "csv"] = Query(default="json")) -> Response:
    found = assessments.get_assessment(assessment_id)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No assessment {assessment_id!r}")
    if format == "csv":
        body, media = assessments.to_csv(found), "text/csv; charset=utf-8"
    else:
        body, media = assessments.to_json(found), "application/json"
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{assessment_id}.{format}"'},
    )
