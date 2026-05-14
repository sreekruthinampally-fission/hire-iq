from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.enums import AuditAction, CandidateStatus, JobStatus, NotificationEvent
from app.models import Candidate, InterviewSession, Job, Notification, PipelineTemplate, RoundDefinition
from app.search import search_is_enabled, search_jobs as search_jobs_index, sync_candidate_document
from app.schemas import (
    CandidatePortalApply,
    CandidateRead,
    DuplicateCandidateRead,
    DuplicateCheckResult,
    JobRead,
    JobSearchHitRead,
    JobSearchResultRead,
)
from app.services import build_notification_body, detect_duplicate_candidates, write_audit_log

router = APIRouter(prefix="/portal", tags=["portal"])

_CONSENT_DISCLOSURE = (
    "By applying, you consent to HireIQ processing your personal data for recruitment purposes. "
    "Your resume, contact details, and interview responses may be reviewed by our hiring team and "
    "processed by AI systems to assist in evaluation. "
    "You have the right to request access to, correction of, or erasure of your personal data at any time. "
    "Data is retained for up to 365 days after the recruitment process concludes."
)


def _job_query():
    return (
        select(Job)
        .options(
            selectinload(Job.keywords),
            selectinload(Job.documents),
            selectinload(Job.feedback_templates),
            selectinload(Job.jd_versions),
            selectinload(Job.pipeline_template)
            .selectinload(PipelineTemplate.rounds)
            .selectinload(RoundDefinition.feedback_templates),
        )
        .order_by(Job.created_at.desc())
    )


@router.get("/jobs", response_model=list[JobRead])
def list_public_jobs(db: Session = Depends(get_db)) -> list[Job]:
    return list(db.scalars(_job_query().where(Job.status == JobStatus.ACTIVE)).unique())


@router.get("/jobs/search", response_model=JobSearchResultRead)
def search_public_jobs(
    q: str | None = None,
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
) -> JobSearchResultRead:
    if not search_is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Elasticsearch is not enabled for this environment.",
        )
    job_ids, scores, total = search_jobs_index(
        query=q,
        status=JobStatus.ACTIVE.value,
        limit=max(1, min(limit, 100)),
        offset=max(0, offset),
    )
    if not job_ids:
        return JobSearchResultRead(query=q, total=total, hits=[])
    jobs = list(db.scalars(_job_query().where(Job.id.in_(job_ids), Job.status == JobStatus.ACTIVE)).unique())
    jobs_by_id = {job.id: job for job in jobs}
    hits = [
        JobSearchHitRead(score=scores.get(job_id), job=jobs_by_id[job_id])
        for job_id in job_ids
        if job_id in jobs_by_id
    ]
    return JobSearchResultRead(query=q, total=total, hits=hits)


@router.get("/jobs/{job_id}/disclosure")
def get_consent_disclosure(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = db.get(Job, job_id)
    if not job or job.status != JobStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found or not accepting applications.")
    return {
        "job_id": job_id,
        "job_title": job.title,
        "consent_disclosure": _CONSENT_DISCLOSURE,
    }


@router.post("/apply", response_model=CandidateRead, status_code=status.HTTP_201_CREATED)
def portal_apply(payload: CandidatePortalApply, db: Session = Depends(get_db)) -> Candidate:
    job = db.get(Job, payload.job_id)
    if not job or job.status != JobStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The specified job is not currently accepting applications.",
        )

    if not payload.consent_recording and not payload.consent_ai_analysis and not payload.consent_answer_capture:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one consent field must be accepted to proceed with your application.",
        )

    existing_candidates = list(db.scalars(select(Candidate).where(Candidate.job_id == payload.job_id)))
    duplicates = detect_duplicate_candidates(email=payload.email, content_hash=None, existing_candidates=existing_candidates)
    if duplicates:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An application from this email already exists for this job (candidate id {duplicates[0]['candidate_id']}).",
        )

    candidate = Candidate(
        job_id=payload.job_id,
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        linkedin_url=payload.linkedin_url,
        notice_period=payload.notice_period,
        availability_date=payload.availability_date,
        expected_compensation=payload.expected_compensation,
        location_preference=payload.location_preference,
        status=CandidateStatus.NEW,
        applied_via_portal=True,
        consent_recording=payload.consent_recording,
        consent_ai_analysis=payload.consent_ai_analysis,
        consent_answer_capture=payload.consent_answer_capture,
        consent_given_at=datetime.utcnow(),
    )
    db.add(candidate)
    db.flush()

    subject, body = build_notification_body(
        event=NotificationEvent.APPLICATION_RECEIVED,
        candidate_name=candidate.full_name,
        job_title=job.title,
        extra={},
    )
    db.add(Notification(
        candidate_id=candidate.id,
        event=NotificationEvent.APPLICATION_RECEIVED,
        recipient_email=candidate.email,
        recipient_name=candidate.full_name,
        subject=subject,
        body=body,
        is_sent=False,
    ))

    write_audit_log(
        db,
        action=AuditAction.CANDIDATE_CREATED,
        actor_name=candidate.full_name,
        actor_email=candidate.email,
        actor_role="portal",
        entity_type="candidate",
        entity_id=candidate.id,
        change_summary=f"Candidate '{candidate.full_name}' applied via portal for job '{job.title}'.",
    )
    db.commit()
    if search_is_enabled():
        sync_candidate_document(
            db.scalar(
                select(Candidate)
                .options(
                    selectinload(Candidate.documents),
                    selectinload(Candidate.resume_profiles),
                    selectinload(Candidate.scorecards),
                    selectinload(Candidate.job),
                    selectinload(Candidate.interview_sessions),
                    selectinload(Candidate.final_decisions),
                )
                .where(Candidate.id == candidate.id)
            )
        )

    refreshed = db.scalar(
        select(Candidate)
        .options(
            selectinload(Candidate.documents),
            selectinload(Candidate.resume_profiles),
            selectinload(Candidate.scorecards),
            selectinload(Candidate.job),
            selectinload(Candidate.interview_sessions),
        )
        .where(Candidate.id == candidate.id)
    )
    return refreshed


@router.get("/apply/check-duplicate", response_model=DuplicateCheckResult)
def check_duplicate(email: str, job_id: int, db: Session = Depends(get_db)) -> DuplicateCheckResult:
    existing_candidates = list(db.scalars(select(Candidate).where(Candidate.job_id == job_id)))
    matches = detect_duplicate_candidates(email=email, content_hash=None, existing_candidates=existing_candidates)
    if not matches:
        return DuplicateCheckResult(has_duplicates=False, duplicates=[])

    result_list: list[DuplicateCandidateRead] = []
    for match in matches:
        c = db.get(Candidate, match["candidate_id"])
        if c:
            job = db.get(Job, c.job_id)
            result_list.append(
                DuplicateCandidateRead(
                    candidate_id=c.id,
                    job_id=c.job_id,
                    job_title=job.title if job else "",
                    full_name=c.full_name,
                    email=c.email,
                    status=c.status,
                    match_type=match.get("match_type", "email"),
                    created_at=c.created_at,
                )
            )
    return DuplicateCheckResult(has_duplicates=True, duplicates=result_list)
