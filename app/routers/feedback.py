from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthenticatedUser, get_current_user, require_roles
from app.db import get_db
from app.enums import CandidateStatus, FeedbackStatus, SessionStatus, StageType, UserRole
from app.models import Candidate, FeedbackResponse, FeedbackTemplate, InterviewSession, Job, RoundDefinition
from app.search import sync_candidate_document
from app.schemas import (
    FeedbackDeadlineStatusRead,
    FeedbackResponseCreate,
    FeedbackResponseRead,
    FeedbackTemplateCreate,
    FeedbackTemplateRead,
)
from app.services import (
    calculate_feedback_gate,
    evaluate_feedback_response_payload,
    normalize_feedback_template_sections,
)

router = APIRouter(prefix="/feedback", tags=["feedback"], dependencies=[Depends(get_current_user)])

FEEDBACK_TEMPLATE_EDITOR = require_roles(UserRole.ADMIN, UserRole.TA, UserRole.HIRING_MANAGER)
FEEDBACK_RESPONDER = require_roles(UserRole.ADMIN, UserRole.TA, UserRole.INTERVIEWER, UserRole.HIRING_MANAGER)


def _ordered_sessions(candidate: Candidate) -> list[InterviewSession]:
    return sorted(
        candidate.interview_sessions,
        key=lambda session: session.round_definition.sequence if session.round_definition else 999,
    )


def _current_open_session(candidate: Candidate) -> InterviewSession | None:
    return next((session for session in _ordered_sessions(candidate) if session.status != SessionStatus.COMPLETED), None)


def _normalize_pipeline_sessions(candidate: Candidate) -> None:
    current_session = _current_open_session(candidate)
    for session in _ordered_sessions(candidate):
        if session.status == SessionStatus.COMPLETED:
            continue
        if current_session and session.id == current_session.id:
            if session.status not in {SessionStatus.IN_PROGRESS, SessionStatus.FEEDBACK_PENDING}:
                session.status = SessionStatus.READY
            continue
        session.status = SessionStatus.PENDING


def _sync_candidate_pipeline_status(candidate: Candidate) -> None:
    if not candidate.interview_sessions:
        candidate.status = CandidateStatus.NEW
        return

    sessions = _ordered_sessions(candidate)
    incomplete_screening = [
        session
        for session in sessions
        if session.round_definition and session.round_definition.stage_type == StageType.SCREENING and session.status != SessionStatus.COMPLETED
    ]
    incomplete_interviews = [
        session
        for session in sessions
        if session.round_definition and session.round_definition.stage_type == StageType.INTERVIEW and session.status != SessionStatus.COMPLETED
    ]

    if incomplete_screening:
        candidate.status = CandidateStatus.SCREENING
    elif incomplete_interviews:
        candidate.status = CandidateStatus.INTERVIEWING
    elif sessions and all(session.status == SessionStatus.COMPLETED for session in sessions):
        candidate.status = CandidateStatus.FINAL_REVIEW
    else:
        candidate.status = CandidateStatus.NEW


def _resolve_feedback_template(session: InterviewSession) -> tuple[FeedbackTemplate | None, str | None]:
    round_templates = list(session.round_definition.feedback_templates)
    if round_templates:
        if len(round_templates) > 1:
            return None, "round_template_conflict"
        return round_templates[0], None

    job_templates = [
        template
        for template in session.candidate.job.feedback_templates
        if template.round_definition_id is None
    ]
    if len(job_templates) > 1:
        return None, "job_template_conflict"
    return (job_templates[0], None) if job_templates else (None, None)


def _feedback_gate_notes_for_missing_prerequisites(session: InterviewSession) -> list[str]:
    notes: list[str] = []
    if session.transcript is None:
        notes.append("Upload the interview transcript before feedback can clear this round.")
    if session.score is None:
        notes.append("Score the transcript before feedback can clear this round.")
    return notes


def _candidate_has_progressed_beyond_session(candidate: Candidate, session: InterviewSession) -> bool:
    current_sequence = session.round_definition.sequence if session.round_definition else -1
    for later_session in _ordered_sessions(candidate):
        later_sequence = later_session.round_definition.sequence if later_session.round_definition else -1
        if later_sequence > current_sequence and later_session.status != SessionStatus.PENDING:
            return True
    return False


def _feedback_response_is_idempotent(
    response: FeedbackResponse,
    *,
    reviewer_name: str,
    reviewer_email: str | None,
    status_value: FeedbackStatus,
    evaluated: dict[str, object],
    strengths: str | None,
    concerns: str | None,
    transcript_insights: str | None,
) -> bool:
    return (
        response.reviewer_name == reviewer_name
        and response.reviewer_email == reviewer_email
        and response.status == status_value
        and response.overall_score == evaluated["overall_score"]
        and response.strengths == strengths
        and response.concerns == concerns
        and response.recommendation == evaluated["recommendation"]
        and response.answers == evaluated["answers"]
        and response.transcript_insights == transcript_insights
    )


def _apply_feedback_gate(session: InterviewSession) -> None:
    template, resolution_issue = _resolve_feedback_template(session)
    if resolution_issue is not None:
        session.status = SessionStatus.FEEDBACK_PENDING
        session.agent_notes = "Multiple feedback templates are configured for this round scope."
        _normalize_pipeline_sessions(session.candidate)
        _sync_candidate_pipeline_status(session.candidate)
        return

    if template is None:
        session.status = SessionStatus.FEEDBACK_PENDING
        session.agent_notes = "Feedback template is missing for this round."
        _normalize_pipeline_sessions(session.candidate)
        _sync_candidate_pipeline_status(session.candidate)
        return

    prerequisite_notes = _feedback_gate_notes_for_missing_prerequisites(session)
    if prerequisite_notes:
        session.status = SessionStatus.FEEDBACK_PENDING
        session.agent_notes = " ".join(prerequisite_notes)
        _normalize_pipeline_sessions(session.candidate)
        _sync_candidate_pipeline_status(session.candidate)
        return

    submitted_responses = [
        response
        for response in session.feedback_responses
        if response.template_id == template.id and response.status == FeedbackStatus.SUBMITTED
    ]
    if len(submitted_responses) > 1:
        session.status = SessionStatus.FEEDBACK_PENDING
        session.agent_notes = "Multiple submitted feedback responses were found for this round."
        _normalize_pipeline_sessions(session.candidate)
        _sync_candidate_pipeline_status(session.candidate)
        return

    submitted_scores = [
        float(response.overall_score)
        for response in submitted_responses
        if response.overall_score is not None
    ]
    gate = calculate_feedback_gate(
        pass_threshold=session.round_definition.pass_threshold,
        required_submissions=1,
        submitted_scores=submitted_scores,
    )
    if gate["can_advance"]:
        session.status = SessionStatus.COMPLETED
        session.agent_notes = "Feedback submitted and round cleared for advancement."
    else:
        session.status = SessionStatus.FEEDBACK_PENDING
        if gate["status"] == "below_threshold":
            session.agent_notes = "Feedback submitted, but the round did not meet the pass threshold."
        else:
            session.agent_notes = "Feedback submission is pending for this round."
    _normalize_pipeline_sessions(session.candidate)
    _sync_candidate_pipeline_status(session.candidate)


@router.post("/templates", response_model=FeedbackTemplateRead, status_code=status.HTTP_201_CREATED)
def create_feedback_template(
    payload: FeedbackTemplateCreate,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(FEEDBACK_TEMPLATE_EDITOR),
) -> FeedbackTemplate:
    if payload.job_id is not None and db.get(Job, payload.job_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    round_definition: RoundDefinition | None = None
    if payload.round_definition_id is not None:
        round_definition = db.scalar(
            select(RoundDefinition)
            .options(selectinload(RoundDefinition.pipeline_template))
            .where(RoundDefinition.id == payload.round_definition_id)
        )
        if round_definition is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Round definition not found.")

    resolved_job_id = payload.job_id
    if round_definition is not None:
        round_job_id = round_definition.pipeline_template.job_id if round_definition.pipeline_template else None
        if resolved_job_id is None:
            resolved_job_id = round_job_id
        elif round_job_id is not None and resolved_job_id != round_job_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Feedback template job_id must match the job attached to the selected round.",
            )
        existing_round_template = db.scalar(
            select(FeedbackTemplate).where(FeedbackTemplate.round_definition_id == round_definition.id)
        )
        if existing_round_template is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only one feedback template can be attached to a round.",
            )
    elif resolved_job_id is not None:
        existing_job_template = db.scalar(
            select(FeedbackTemplate).where(
                FeedbackTemplate.job_id == resolved_job_id,
                FeedbackTemplate.round_definition_id.is_(None),
            )
        )
        if existing_job_template is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only one job-level feedback template can be attached to a job.",
            )

    try:
        normalized_sections = normalize_feedback_template_sections(payload.sections)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    template = FeedbackTemplate(
        **payload.model_dump(exclude={"job_id", "sections"}),
        job_id=resolved_job_id,
        sections=normalized_sections,
    )
    db.add(template)
    db.commit()
    db.refresh(template)
    return template


@router.get("/templates", response_model=list[FeedbackTemplateRead])
def list_feedback_templates(
    job_id: int | None = None,
    round_definition_id: int | None = None,
    db: Session = Depends(get_db),
) -> list[FeedbackTemplate]:
    query = select(FeedbackTemplate).order_by(FeedbackTemplate.created_at.desc())
    if job_id is not None:
        query = query.where(FeedbackTemplate.job_id == job_id)
    if round_definition_id is not None:
        query = query.where(FeedbackTemplate.round_definition_id == round_definition_id)
    return list(db.scalars(query))


@router.get("/templates/{template_id}", response_model=FeedbackTemplateRead)
def get_feedback_template(template_id: int, db: Session = Depends(get_db)) -> FeedbackTemplate:
    template = db.get(FeedbackTemplate, template_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback template not found.")
    return template


@router.post("/responses", response_model=FeedbackResponseRead, status_code=status.HTTP_201_CREATED)
def create_feedback_response(
    payload: FeedbackResponseCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(FEEDBACK_RESPONDER),
) -> FeedbackResponse:
    template = db.scalar(
        select(FeedbackTemplate)
        .options(selectinload(FeedbackTemplate.round_definition))
        .where(FeedbackTemplate.id == payload.template_id)
    )
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback template not found.")

    candidate = db.scalar(
        select(Candidate)
        .options(
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.round_definition),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.feedback_responses),
            selectinload(Candidate.job).selectinload(Job.feedback_templates),
        )
        .where(Candidate.id == payload.candidate_id)
    )
    if not candidate:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found.")

    transcript_insights: str | None = None
    interview_session: InterviewSession | None = None
    if payload.interview_session_id is not None:
        interview_session = db.scalar(
            select(InterviewSession)
            .options(
                selectinload(InterviewSession.feedback_responses),
                selectinload(InterviewSession.round_definition).selectinload(RoundDefinition.feedback_templates),
                selectinload(InterviewSession.candidate).selectinload(Candidate.job).selectinload(Job.feedback_templates),
                selectinload(InterviewSession.candidate).selectinload(Candidate.interview_sessions).selectinload(InterviewSession.round_definition),
                selectinload(InterviewSession.candidate).selectinload(Candidate.interview_sessions).selectinload(InterviewSession.feedback_responses),
            )
            .where(InterviewSession.id == payload.interview_session_id)
        )
        if not interview_session:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
        if interview_session.candidate_id != candidate.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Interview session does not belong to the given candidate.",
            )
        transcript_insights = interview_session.transcript_summary

    if template.job_id is not None and template.job_id != candidate.job_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Feedback template does not belong to the candidate's linked job.",
        )

    if template.round_definition_id is not None:
        if interview_session is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A round-scoped feedback template requires interview_session_id.",
            )
        if interview_session.round_definition_id != template.round_definition_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Feedback template does not belong to the interview session's round.",
            )
        if payload.status == FeedbackStatus.SUBMITTED:
            if interview_session.transcript is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Upload the interview transcript before submitting feedback for this round.",
                )
            if interview_session.score is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Score the interview transcript before submitting feedback for this round.",
                )

    try:
        evaluated = evaluate_feedback_response_payload(
            template_sections=template.sections,
            answers=payload.answers,
            recommendation=payload.recommendation,
            overall_score=payload.overall_score,
            require_complete=payload.status == FeedbackStatus.SUBMITTED,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    reviewer_name = user.display_name
    reviewer_email = user.email or payload.reviewer_email
    existing_responses = list(
        db.scalars(
            select(FeedbackResponse)
            .where(
                FeedbackResponse.template_id == payload.template_id,
                FeedbackResponse.candidate_id == payload.candidate_id,
                FeedbackResponse.interview_session_id == payload.interview_session_id,
            )
            .order_by(FeedbackResponse.created_at.desc())
        )
    )
    if len(existing_responses) > 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Multiple feedback responses already exist for this template and session. Resolve the duplicates first.",
        )

    existing_response = existing_responses[0] if existing_responses else None
    if (
        existing_response is not None
        and (
            existing_response.reviewer_name != reviewer_name
            or existing_response.reviewer_email != reviewer_email
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A feedback response for this template and session already exists for another reviewer.",
        )
    if (
        existing_response is None
        and interview_session is not None
        and payload.status == FeedbackStatus.SUBMITTED
        and _candidate_has_progressed_beyond_session(candidate, interview_session)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback for a completed earlier round cannot be submitted after later rounds have started.",
        )
    if (
        existing_response is not None
        and interview_session is not None
        and _candidate_has_progressed_beyond_session(candidate, interview_session)
        and (existing_response.status == FeedbackStatus.SUBMITTED or payload.status == FeedbackStatus.SUBMITTED)
        and not _feedback_response_is_idempotent(
            existing_response,
            reviewer_name=reviewer_name,
            reviewer_email=reviewer_email,
            status_value=payload.status,
            evaluated=evaluated,
            strengths=payload.strengths,
            concerns=payload.concerns,
            transcript_insights=transcript_insights,
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Submitted feedback cannot be changed after later rounds have started.",
        )

    if existing_response is None:
        response = FeedbackResponse(
            template_id=payload.template_id,
            candidate_id=payload.candidate_id,
            interview_session_id=payload.interview_session_id,
            reviewer_name=reviewer_name,
            reviewer_email=reviewer_email,
        )
        db.add(response)
    else:
        response = existing_response

    previous_status = response.status
    response.reviewer_name = reviewer_name
    response.reviewer_email = reviewer_email
    response.status = payload.status
    response.overall_score = evaluated["overall_score"]
    response.strengths = payload.strengths
    response.concerns = payload.concerns
    response.recommendation = evaluated["recommendation"]
    response.answers = evaluated["answers"]
    response.transcript_insights = transcript_insights
    response.submitted_at = datetime.utcnow() if payload.status == FeedbackStatus.SUBMITTED else None

    db.flush()
    if interview_session is not None and (
        payload.status == FeedbackStatus.SUBMITTED or previous_status == FeedbackStatus.SUBMITTED
    ):
        db.refresh(interview_session)
        _apply_feedback_gate(interview_session)

    db.commit()
    sync_candidate_document(
        db.scalar(
            select(Candidate)
            .options(
                selectinload(Candidate.documents),
                selectinload(Candidate.resume_profiles),
                selectinload(Candidate.scorecards),
                selectinload(Candidate.job).selectinload(Job.keywords),
                selectinload(Candidate.interview_sessions).selectinload(InterviewSession.transcript),
                selectinload(Candidate.final_decisions),
            )
            .where(Candidate.id == candidate.id)
        )
    )
    db.refresh(response)
    return response


@router.get("/responses/{response_id}", response_model=FeedbackResponseRead)
def get_feedback_response(response_id: int, db: Session = Depends(get_db)) -> FeedbackResponse:
    response = db.get(FeedbackResponse, response_id)
    if not response:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback response not found.")
    return response


@router.get("/sessions/{session_id}/deadline", response_model=FeedbackDeadlineStatusRead)
def get_feedback_deadline_status(session_id: int, db: Session = Depends(get_db)) -> FeedbackDeadlineStatusRead:
    session = db.scalar(
        select(InterviewSession)
        .options(
            selectinload(InterviewSession.feedback_responses),
            selectinload(InterviewSession.round_definition),
        )
        .where(InterviewSession.id == session_id)
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")

    now = datetime.utcnow()
    hours_since_ended: float | None = None
    if session.ended_at:
        hours_since_ended = round((now - session.ended_at).total_seconds() / 3600, 2)

    is_overdue = bool(
        session.feedback_deadline_at and now > session.feedback_deadline_at
    )
    submitted = {r.reviewer_email for r in session.feedback_responses if r.status == FeedbackStatus.SUBMITTED and r.reviewer_email}
    pending = [r.reviewer_email for r in session.feedback_responses if r.status != FeedbackStatus.SUBMITTED and r.reviewer_email and r.reviewer_email not in submitted]
    return FeedbackDeadlineStatusRead(
        session_id=session_id,
        feedback_deadline_at=session.feedback_deadline_at,
        hours_since_ended=hours_since_ended,
        is_overdue=is_overdue,
        pending_reviewer_emails=pending,
        notifications_sent=[],
    )


@router.get("/responses", response_model=list[FeedbackResponseRead])
def list_feedback_responses(
    candidate_id: int | None = None,
    interview_session_id: int | None = None,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(FEEDBACK_RESPONDER),
) -> list[FeedbackResponse]:
    query = select(FeedbackResponse).order_by(FeedbackResponse.created_at.desc())
    if candidate_id is not None:
        query = query.where(FeedbackResponse.candidate_id == candidate_id)
    if interview_session_id is not None:
        session_obj = db.scalar(
            select(InterviewSession)
            .options(selectinload(InterviewSession.round_definition))
            .where(InterviewSession.id == interview_session_id)
        )
        if session_obj and session_obj.round_definition and session_obj.round_definition.blind_feedback_mode:
            reviewer_email = user.email
            reviewer_name = user.display_name
            own = db.scalar(
                select(FeedbackResponse)
                .where(
                    FeedbackResponse.interview_session_id == interview_session_id,
                    FeedbackResponse.status == FeedbackStatus.SUBMITTED,
                    FeedbackResponse.reviewer_email == reviewer_email,
                )
            )
            if own is None:
                return list(
                    db.scalars(
                        query.where(
                            FeedbackResponse.interview_session_id == interview_session_id,
                            FeedbackResponse.reviewer_name == reviewer_name,
                        )
                    )
                )
        query = query.where(FeedbackResponse.interview_session_id == interview_session_id)
    return list(db.scalars(query))
