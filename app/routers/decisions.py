from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthenticatedUser, get_current_user, require_roles
from app.db import get_db
from app.enums import AuditAction, CandidateStatus, DecisionOutcome, NotificationEvent, OverrideStatus, SessionStatus, UserRole
from app.models import (
    AuditLog,
    Candidate,
    FinalDecision,
    InterviewSession,
    Notification,
    RoundDefinition,
    ThresholdOverrideRequest,
)
from app.search import sync_candidate_document
from app.schemas import (
    FinalDecisionCreate,
    FinalDecisionRead,
    OverrideRequestCreate,
    OverrideRequestRead,
    OverrideReviewRequest,
)
from app.services import build_notification_body, write_audit_log

router = APIRouter(
    prefix="/decisions",
    tags=["decisions"],
    dependencies=[Depends(get_current_user)],
)

DECISION_MAKER = require_roles(UserRole.ADMIN, UserRole.TA, UserRole.HIRING_MANAGER)
TA_OR_ADMIN = require_roles(UserRole.ADMIN, UserRole.TA)
ADMIN_ONLY = require_roles(UserRole.ADMIN)


def _load_candidate(db: Session, candidate_id: int) -> Candidate:
    candidate = db.scalar(
        select(Candidate)
        .options(
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.round_definition),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.feedback_responses),
            selectinload(Candidate.final_decisions),
            selectinload(Candidate.override_requests),
            selectinload(Candidate.job),
        )
        .where(Candidate.id == candidate_id)
    )
    if not candidate:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found.")
    return candidate


# ---------------------------------------------------------------------------
# Final decision
# ---------------------------------------------------------------------------

@router.post("/candidates/{candidate_id}/final", response_model=FinalDecisionRead, status_code=status.HTTP_201_CREATED)
def record_final_decision(
    candidate_id: int,
    payload: FinalDecisionCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(DECISION_MAKER),
) -> FinalDecision:
    candidate = _load_candidate(db, candidate_id)

    existing = candidate.latest_final_decision
    if existing and existing.outcome != DecisionOutcome.HOLD:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A final decision ({existing.outcome}) has already been recorded for this candidate. Final decisions are immutable.",
        )

    if payload.outcome == DecisionOutcome.HIRE:
        candidate.status = CandidateStatus.HIRED
    elif payload.outcome == DecisionOutcome.NO_HIRE:
        candidate.status = CandidateStatus.REJECTED
    elif payload.outcome == DecisionOutcome.HOLD:
        candidate.is_on_hold = True

    decision = FinalDecision(
        candidate_id=candidate_id,
        job_id=candidate.job_id,
        outcome=payload.outcome,
        justification=payload.justification,
        rejection_reason_code=payload.rejection_reason_code,
        rejection_private_note=payload.rejection_private_note,
        recorded_by_name=user.display_name,
        recorded_by_email=user.email,
        recorded_by_role=user.role,
    )
    db.add(decision)
    db.flush()

    event_map = {
        DecisionOutcome.HIRE: NotificationEvent.OUTCOME_COMMUNICATED,
        DecisionOutcome.NO_HIRE: NotificationEvent.OUTCOME_COMMUNICATED,
        DecisionOutcome.HOLD: None,
    }
    notify_event = event_map.get(payload.outcome)
    if notify_event and candidate.email:
        subject, body = build_notification_body(
            event=notify_event,
            candidate_name=candidate.full_name,
            job_title=candidate.job.title,
            extra={"outcome": payload.outcome.value},
        )
        db.add(Notification(
            candidate_id=candidate_id,
            event=notify_event,
            recipient_email=candidate.email,
            recipient_name=candidate.full_name,
            subject=subject,
            body=body,
            is_sent=False,
        ))
        decision.notification_sent_at = datetime.utcnow()

    write_audit_log(
        db,
        action=AuditAction.FINAL_DECISION_RECORDED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="candidate",
        entity_id=candidate_id,
        change_summary=f"Final decision '{payload.outcome}' recorded for candidate {candidate_id}.",
        extra={"outcome": payload.outcome.value, "rejection_reason_code": payload.rejection_reason_code},
    )
    db.commit()
    sync_candidate_document(_load_candidate(db, candidate_id))
    db.refresh(decision)
    return decision


@router.get("/candidates/{candidate_id}/final", response_model=list[FinalDecisionRead])
def list_final_decisions(candidate_id: int, db: Session = Depends(get_db)) -> list[FinalDecision]:
    return list(
        db.scalars(
            select(FinalDecision).where(FinalDecision.candidate_id == candidate_id).order_by(FinalDecision.created_at.desc())
        )
    )


# ---------------------------------------------------------------------------
# Hold management
# ---------------------------------------------------------------------------

@router.post("/candidates/{candidate_id}/hold", response_model=dict)
def place_on_hold(
    candidate_id: int,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(TA_OR_ADMIN),
) -> dict:
    candidate = _load_candidate(db, candidate_id)
    if candidate.is_on_hold:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Candidate is already on hold.")
    candidate.is_on_hold = True
    write_audit_log(
        db,
        action=AuditAction.CANDIDATE_HELD,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="candidate",
        entity_id=candidate_id,
        change_summary=f"Candidate {candidate_id} placed on hold.",
    )
    db.commit()
    sync_candidate_document(_load_candidate(db, candidate_id))
    return {"candidate_id": candidate_id, "is_on_hold": True}


@router.post("/candidates/{candidate_id}/unhold", response_model=dict)
def remove_from_hold(
    candidate_id: int,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(TA_OR_ADMIN),
) -> dict:
    candidate = _load_candidate(db, candidate_id)
    if not candidate.is_on_hold:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Candidate is not currently on hold.")
    candidate.is_on_hold = False
    write_audit_log(
        db,
        action=AuditAction.CANDIDATE_ADVANCED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="candidate",
        entity_id=candidate_id,
        change_summary=f"Candidate {candidate_id} removed from hold.",
    )
    db.commit()
    sync_candidate_document(_load_candidate(db, candidate_id))
    return {"candidate_id": candidate_id, "is_on_hold": False}


# ---------------------------------------------------------------------------
# Threshold override workflow
# ---------------------------------------------------------------------------

@router.post("/candidates/{candidate_id}/override-requests", response_model=OverrideRequestRead, status_code=status.HTTP_201_CREATED)
def request_threshold_override(
    candidate_id: int,
    payload: OverrideRequestCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(TA_OR_ADMIN),
) -> ThresholdOverrideRequest:
    candidate = _load_candidate(db, candidate_id)
    session = db.scalar(
        select(InterviewSession)
        .options(selectinload(InterviewSession.round_definition))
        .where(InterviewSession.id == payload.interview_session_id)
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    if session.candidate_id != candidate_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session does not belong to this candidate.")

    pending_existing = next(
        (r for r in candidate.override_requests if r.interview_session_id == session.id and r.status == OverrideStatus.PENDING),
        None,
    )
    if pending_existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A pending override request already exists for this session.")

    override = ThresholdOverrideRequest(
        candidate_id=candidate_id,
        interview_session_id=session.id,
        round_definition_id=session.round_definition_id,
        ta_justification=payload.ta_justification,
        actual_score=session.score,
        pass_threshold=session.round_definition.pass_threshold if session.round_definition else None,
        requested_by_name=user.display_name,
        requested_by_email=user.email,
        status=OverrideStatus.PENDING,
    )
    db.add(override)
    db.flush()
    write_audit_log(
        db,
        action=AuditAction.THRESHOLD_OVERRIDE_REQUESTED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="threshold_override_request",
        entity_id=override.id,
        change_summary=f"Threshold override requested for candidate {candidate_id}, session {session.id}.",
        extra={"actual_score": session.score, "pass_threshold": override.pass_threshold},
    )
    db.commit()
    sync_candidate_document(_load_candidate(db, candidate_id))
    db.refresh(override)
    return override


@router.get("/override-requests", response_model=list[OverrideRequestRead])
def list_override_requests(
    pending_only: bool = False,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(TA_OR_ADMIN),
) -> list[ThresholdOverrideRequest]:
    query = select(ThresholdOverrideRequest).order_by(ThresholdOverrideRequest.created_at.desc())
    if pending_only:
        query = query.where(ThresholdOverrideRequest.status == OverrideStatus.PENDING)
    return list(db.scalars(query))


@router.post("/override-requests/{override_id}/review", response_model=OverrideRequestRead)
def review_threshold_override(
    override_id: int,
    payload: OverrideReviewRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> ThresholdOverrideRequest:
    override = db.scalar(
        select(ThresholdOverrideRequest)
        .options(selectinload(ThresholdOverrideRequest.candidate))
        .where(ThresholdOverrideRequest.id == override_id)
    )
    if not override:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Override request not found.")
    if override.status != OverrideStatus.PENDING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Override request is already {override.status}.")

    override.status = OverrideStatus.APPROVED if payload.approve else OverrideStatus.REJECTED
    override.admin_note = payload.admin_note
    override.reviewed_by_name = user.display_name
    override.reviewed_at = datetime.utcnow()

    audit_action = AuditAction.THRESHOLD_OVERRIDE_APPROVED if payload.approve else AuditAction.THRESHOLD_OVERRIDE_REJECTED
    write_audit_log(
        db,
        action=audit_action,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="threshold_override_request",
        entity_id=override_id,
        change_summary=f"Override request {override_id} {'approved' if payload.approve else 'rejected'} by admin.",
        extra={"admin_note": payload.admin_note},
    )

    if payload.approve:
        session = db.get(InterviewSession, override.interview_session_id)
        if session and session.status != SessionStatus.COMPLETED:
            session.status = SessionStatus.COMPLETED
            session.agent_notes = f"Threshold override approved by {user.display_name}. {payload.admin_note}"

    db.commit()
    sync_candidate_document(_load_candidate(db, override.candidate_id))
    db.refresh(override)
    return override


@router.get("/candidates/{candidate_id}/override-requests", response_model=list[OverrideRequestRead])
def list_candidate_override_requests(
    candidate_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(TA_OR_ADMIN),
) -> list[ThresholdOverrideRequest]:
    return list(
        db.scalars(
            select(ThresholdOverrideRequest)
            .where(ThresholdOverrideRequest.candidate_id == candidate_id)
            .order_by(ThresholdOverrideRequest.created_at.desc())
        )
    )
