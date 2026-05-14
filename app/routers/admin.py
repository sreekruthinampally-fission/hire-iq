from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthenticatedUser, get_current_user, require_roles
from app.db import get_db
from app.enums import AuditAction, UserRole
from app.models import (
    AuditLog,
    Candidate,
    InterviewSession,
    Job,
    Organisation,
    PromptConfiguration,
    RejectionReasonCode,
    User,
)
from app.search import get_search_status, init_search_indices, reindex_candidates, reindex_jobs, sync_candidate_document
from app.schemas import (
    AnalyticsSummaryRead,
    AuditLogRead,
    GDPRExportRead,
    GDPRPurgeResult,
    OrganisationRead,
    OrganisationUpdate,
    PromptConfigCreate,
    PromptConfigRead,
    PromptConfigTestRequest,
    RejectionReasonCodeCreate,
    RejectionReasonCodeRead,
    SearchReindexResultRead,
    SearchStatusRead,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.services import build_analytics_summary, build_gdpr_export, write_audit_log

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(get_current_user)],
)

ADMIN_ONLY = require_roles(UserRole.ADMIN)


# ---------------------------------------------------------------------------
# Organisation settings
# ---------------------------------------------------------------------------

def _get_or_create_org(db: Session) -> Organisation:
    org = db.scalar(select(Organisation).limit(1))
    if org is None:
        org = Organisation()
        db.add(org)
        db.commit()
        db.refresh(org)
    return org


@router.get("/org", response_model=OrganisationRead)
def get_org_settings(db: Session = Depends(get_db), _user: AuthenticatedUser = Depends(ADMIN_ONLY)) -> Organisation:
    return _get_or_create_org(db)


@router.patch("/org", response_model=OrganisationRead)
def update_org_settings(
    payload: OrganisationUpdate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> Organisation:
    org = _get_or_create_org(db)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(org, field, value)
    write_audit_log(
        db,
        action=AuditAction.HM_DECISION_GRANT_CHANGED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="organisation",
        entity_id=org.id,
        change_summary="Organisation settings updated.",
        extra=payload.model_dump(exclude_none=True),
    )
    db.commit()
    db.refresh(org)
    return org


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------

@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> User:
    if db.scalar(select(User).where(User.email == payload.email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists.")
    new_user = User(**payload.model_dump())
    db.add(new_user)
    db.flush()
    write_audit_log(
        db,
        action=AuditAction.USER_CREATED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="user",
        entity_id=new_user.id,
        change_summary=f"User '{new_user.email}' created with role {new_user.role}.",
    )
    db.commit()
    db.refresh(new_user)
    return new_user


@router.get("/users", response_model=list[UserRead])
def list_users(db: Session = Depends(get_db), _user: AuthenticatedUser = Depends(ADMIN_ONLY)) -> list[User]:
    return list(db.scalars(select(User).order_by(User.created_at.desc())))


@router.get("/users/{user_id}", response_model=UserRead)
def get_user(user_id: int, db: Session = Depends(get_db), _user: AuthenticatedUser = Depends(ADMIN_ONLY)) -> User:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return u


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> User:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    old_grant = u.hm_decision_recording_granted
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(u, field, value)
    if payload.hm_decision_recording_granted is not None and old_grant != u.hm_decision_recording_granted:
        write_audit_log(
            db,
            action=AuditAction.HM_DECISION_GRANT_CHANGED,
            actor_name=user.display_name,
            actor_email=user.email,
            actor_role=user.role,
            entity_type="user",
            entity_id=u.id,
            change_summary=f"HM decision grant changed to {u.hm_decision_recording_granted} for user {u.email}.",
        )
    db.commit()
    db.refresh(u)
    return u


@router.post("/users/{user_id}/deactivate", response_model=UserRead)
def deactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> User:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if not u.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already deactivated.")
    u.is_active = False
    u.deactivated_at = datetime.utcnow()
    write_audit_log(
        db,
        action=AuditAction.USER_DEACTIVATED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="user",
        entity_id=u.id,
        change_summary=f"User '{u.email}' deactivated.",
    )
    db.commit()
    db.refresh(u)
    return u


# ---------------------------------------------------------------------------
# Prompt configuration
# ---------------------------------------------------------------------------

@router.post("/prompt-configs", response_model=PromptConfigRead, status_code=status.HTTP_201_CREATED)
def create_prompt_config(
    payload: PromptConfigCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> PromptConfiguration:
    config = PromptConfiguration(
        feature_name=payload.feature_name,
        instruction_layer=payload.instruction_layer,
        created_by=user.display_name,
    )
    db.add(config)
    db.flush()
    write_audit_log(
        db,
        action=AuditAction.PROMPT_CONFIG_UPDATED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="prompt_configuration",
        entity_id=config.id,
        change_summary=f"Prompt config created for feature '{config.feature_name}'.",
    )
    db.commit()
    db.refresh(config)
    return config


@router.get("/prompt-configs", response_model=list[PromptConfigRead])
def list_prompt_configs(db: Session = Depends(get_db), _user: AuthenticatedUser = Depends(ADMIN_ONLY)) -> list[PromptConfiguration]:
    return list(db.scalars(select(PromptConfiguration).order_by(PromptConfiguration.created_at.desc())))


@router.post("/prompt-configs/{config_id}/activate", response_model=PromptConfigRead)
def activate_prompt_config(
    config_id: int,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> PromptConfiguration:
    config = db.get(PromptConfiguration, config_id)
    if not config:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt config not found.")
    others = list(db.scalars(
        select(PromptConfiguration)
        .where(PromptConfiguration.feature_name == config.feature_name, PromptConfiguration.id != config_id)
    ))
    for other in others:
        other.is_active = False
    config.is_active = True
    config.activated_at = datetime.utcnow()
    write_audit_log(
        db,
        action=AuditAction.PROMPT_CONFIG_UPDATED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="prompt_configuration",
        entity_id=config.id,
        change_summary=f"Prompt config {config_id} activated for feature '{config.feature_name}'.",
    )
    db.commit()
    db.refresh(config)
    return config


@router.post("/prompt-configs/{config_id}/test", response_model=dict)
def test_prompt_config(
    config_id: int,
    payload: PromptConfigTestRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> dict:
    config = db.get(PromptConfiguration, config_id)
    if not config:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt config not found.")
    preview = config.instruction_layer
    for key, value in payload.sample_inputs.items():
        preview = preview.replace(f"{{{{{key}}}}}", str(value))
    return {
        "config_id": config_id,
        "feature_name": config.feature_name,
        "rendered_preview": preview,
        "sample_inputs": payload.sample_inputs,
    }


# ---------------------------------------------------------------------------
# Rejection reason codes
# ---------------------------------------------------------------------------

@router.post("/rejection-codes", response_model=RejectionReasonCodeRead, status_code=status.HTTP_201_CREATED)
def create_rejection_code(
    payload: RejectionReasonCodeCreate,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> RejectionReasonCode:
    if db.scalar(select(RejectionReasonCode).where(RejectionReasonCode.code == payload.code)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Rejection code '{payload.code}' already exists.")
    code = RejectionReasonCode(**payload.model_dump())
    db.add(code)
    db.commit()
    db.refresh(code)
    return code


@router.get("/rejection-codes", response_model=list[RejectionReasonCodeRead])
def list_rejection_codes(db: Session = Depends(get_db), _user: AuthenticatedUser = Depends(ADMIN_ONLY)) -> list[RejectionReasonCode]:
    return list(db.scalars(select(RejectionReasonCode).order_by(RejectionReasonCode.code)))


@router.patch("/rejection-codes/{code_id}/deactivate", response_model=RejectionReasonCodeRead)
def deactivate_rejection_code(
    code_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> RejectionReasonCode:
    code = db.get(RejectionReasonCode, code_id)
    if not code:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rejection code not found.")
    code.is_active = False
    db.commit()
    db.refresh(code)
    return code


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

@router.get("/audit-logs", response_model=list[AuditLogRead])
def list_audit_logs(
    entity_type: str | None = None,
    entity_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> list[AuditLog]:
    query = select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(limit).offset(offset)
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        query = query.where(AuditLog.entity_id == entity_id)
    return list(db.scalars(query))


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------

@router.get("/analytics", response_model=AnalyticsSummaryRead)
def get_analytics(db: Session = Depends(get_db), _user: AuthenticatedUser = Depends(ADMIN_ONLY)) -> AnalyticsSummaryRead:
    jobs = list(db.scalars(select(Job)))
    candidates = list(db.scalars(select(Candidate)))
    sessions = list(db.scalars(select(InterviewSession)))
    summary = build_analytics_summary(jobs, candidates, sessions)
    return AnalyticsSummaryRead(**summary)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

@router.get("/search/status", response_model=SearchStatusRead)
def get_elasticsearch_status(
    _user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> SearchStatusRead:
    return SearchStatusRead(**get_search_status())


@router.post("/search/reindex", response_model=SearchReindexResultRead)
def reindex_elasticsearch(
    scope: str = "all",
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> SearchReindexResultRead:
    normalized_scope = scope.strip().lower()
    if normalized_scope not in {"all", "jobs", "candidates"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="scope must be one of: all, jobs, candidates.",
        )

    init_search_indices()
    jobs_indexed = reindex_jobs(db) if normalized_scope in {"all", "jobs"} else 0
    candidates_indexed = reindex_candidates(db) if normalized_scope in {"all", "candidates"} else 0
    return SearchReindexResultRead(
        scope=normalized_scope,
        jobs_indexed=jobs_indexed,
        candidates_indexed=candidates_indexed,
    )


# ---------------------------------------------------------------------------
# GDPR
# ---------------------------------------------------------------------------

@router.get("/candidates/{candidate_id}/gdpr-export", response_model=GDPRExportRead)
def gdpr_export(
    candidate_id: int,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> GDPRExportRead:
    candidate = db.scalar(
        select(Candidate)
        .options(
            selectinload(Candidate.documents),
            selectinload(Candidate.resume_profiles),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.question_items),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.transcript),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.feedback_responses),
            selectinload(Candidate.final_decisions),
        )
        .where(Candidate.id == candidate_id)
    )
    if not candidate:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found.")
    sessions = list(candidate.interview_sessions)
    write_audit_log(
        db,
        action=AuditAction.GDPR_EXPORT,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="candidate",
        entity_id=candidate_id,
        change_summary=f"GDPR data export performed for candidate {candidate_id}.",
    )
    db.commit()
    data = build_gdpr_export(candidate, sessions)
    return GDPRExportRead(
        candidate_id=candidate_id,
        exported_at=datetime.utcnow(),
        data=data,
    )


@router.post("/candidates/{candidate_id}/gdpr-purge", response_model=GDPRPurgeResult)
def gdpr_purge(
    candidate_id: int,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(ADMIN_ONLY),
) -> GDPRPurgeResult:
    from app.enums import CandidateStatus
    candidate = db.scalar(
        select(Candidate)
        .options(
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.question_items),
            selectinload(Candidate.resume_profiles),
        )
        .where(Candidate.id == candidate_id)
    )
    if not candidate:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found.")

    nullified: list[str] = []

    def _nullify(obj, field: str) -> None:
        if getattr(obj, field, None) is not None:
            setattr(obj, field, None)
            nullified.append(field)

    _nullify(candidate, "full_name")
    candidate.full_name = "[PURGED]"
    _nullify(candidate, "email")
    _nullify(candidate, "phone")
    _nullify(candidate, "linkedin_url")
    _nullify(candidate, "resume_summary")
    candidate.skills = []
    candidate.content_hash = None
    candidate.status = CandidateStatus.DATA_PURGED
    nullified.extend(["full_name", "email", "phone", "linkedin_url", "resume_summary", "skills"])

    for profile in candidate.resume_profiles:
        profile.parsed_name = None
        profile.parsed_email = None
        profile.parsed_phone = None
        profile.summary = None
        profile.skills = []
        profile.highlights = []
        profile.recent_titles = []
        profile.recent_companies = []
        nullified.append(f"resume_profile_{profile.id}")

    for session in candidate.interview_sessions:
        for qi in session.question_items:
            if qi.answer:
                qi.answer = None
                qi.answered_at = None
                nullified.append(f"question_item_{qi.id}_answer")

    purged_at = datetime.utcnow()
    write_audit_log(
        db,
        action=AuditAction.GDPR_PURGE,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="candidate",
        entity_id=candidate_id,
        change_summary=f"GDPR purge executed for candidate {candidate_id}. Fields nullified: {len(nullified)}.",
        extra={"fields_nullified": nullified},
    )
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
            .where(Candidate.id == candidate_id)
        )
    )
    return GDPRPurgeResult(
        candidate_id=candidate_id,
        purged_at=purged_at,
        fields_nullified=nullified,
        status="purged",
    )
