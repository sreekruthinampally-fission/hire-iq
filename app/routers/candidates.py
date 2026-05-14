from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthenticatedUser, get_current_user, require_roles
from app.db import get_db
from app.enums import AuditAction, CandidateStatus, DocumentKind, FeedbackStatus, ResumeParseStatus, ScoreType, SessionStatus, StageType, UserRole
from app.models import AuditLog, Candidate, Document, FeedbackTemplate, InterviewSession, Job, Organisation, PipelineTemplate, QuestionItem, ResumeProfile, RoundDefinition, Scorecard, Transcript
from app.search import search_candidates as search_candidates_index, search_is_enabled, sync_candidate_document
from app.schemas import (
    AnswerCaptureRequest,
    CandidatePipelineRead,
    CandidateCreate,
    CandidateRead,
    CandidateSearchHitRead,
    CandidateSearchResultRead,
    DuplicateCheckResult,
    DuplicateCandidateRead,
    FollowUpRead,
    GeneratedQuestionRead,
    InterviewAgentBriefRead,
    InterviewAgentBriefRequest,
    InterviewSessionRead,
    InterviewSessionStatusUpdate,
    KanbanBoardRead,
    KanbanCandidateCard,
    KanbanColumnRead,
    PipelineBootstrapRequest,
    PipelineRoundProgressRead,
    QALogRead,
    QuestionGenerationRequest,
    QuestionItemRead,
    QuestionOverrideRequest,
    ResumeProfileRead,
    ResumeUploadResult,
    ScorecardRead,
    TranscriptRead,
    TranscriptUpsert,
)
from app.services import (
    analyze_transcript,
    build_interview_agent_brief,
    build_qa_log,
    calculate_feedback_gate,
    compute_candidate_match,
    compute_resume_content_hash,
    detect_duplicate_candidates,
    extract_text_from_bytes,
    generate_follow_up_questions,
    generate_round_questions,
    infer_question_category,
    parse_resume_text,
    save_upload,
    score_interview_transcript,
    write_audit_log,
    UploadValidationError,
)

router = APIRouter(prefix="/candidates", tags=["candidates"], dependencies=[Depends(get_current_user)])

CANDIDATE_EDITOR = require_roles(UserRole.ADMIN, UserRole.TA)
SESSION_OPERATOR = require_roles(UserRole.ADMIN, UserRole.TA, UserRole.INTERVIEWER)
RESUME_MAX_SIZE_BYTES = 5 * 1024 * 1024
RESUME_EXTENSIONS = {".docx", ".pdf", ".txt"}


def _candidate_query():
    return (
        select(Candidate)
        .options(
            selectinload(Candidate.documents),
            selectinload(Candidate.resume_profiles),
            selectinload(Candidate.scorecards),
            selectinload(Candidate.job).selectinload(Job.keywords),
            selectinload(Candidate.job).selectinload(Job.jd_versions),
            selectinload(Candidate.job).selectinload(Job.feedback_templates),
            selectinload(Candidate.job)
            .selectinload(Job.pipeline_template)
            .selectinload(PipelineTemplate.rounds)
            .selectinload(RoundDefinition.feedback_templates),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.round_definition),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.question_items),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.transcript),
            selectinload(Candidate.interview_sessions).selectinload(InterviewSession.feedback_responses),
        )
        .order_by(Candidate.created_at.desc())
    )


def _session_query():
    return select(InterviewSession).options(
        selectinload(InterviewSession.question_items),
        selectinload(InterviewSession.scorecards),
        selectinload(InterviewSession.transcript),
        selectinload(InterviewSession.candidate).selectinload(Candidate.job).selectinload(Job.keywords),
        selectinload(InterviewSession.candidate).selectinload(Candidate.job).selectinload(Job.jd_versions),
        selectinload(InterviewSession.candidate).selectinload(Candidate.job).selectinload(Job.feedback_templates),
        selectinload(InterviewSession.candidate).selectinload(Candidate.documents),
        selectinload(InterviewSession.candidate).selectinload(Candidate.resume_profiles),
        selectinload(InterviewSession.feedback_responses),
        selectinload(InterviewSession.round_definition).selectinload(RoundDefinition.feedback_templates),
    )


def _get_candidate(db: Session, candidate_id: int) -> Candidate:
    candidate = db.scalar(_candidate_query().where(Candidate.id == candidate_id))
    if not candidate:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found.")
    return candidate


def _sync_candidate_to_search(db: Session, candidate_id: int) -> None:
    if not search_is_enabled():
        return
    sync_candidate_document(_get_candidate(db, candidate_id))


def _get_session(db: Session, session_id: int) -> InterviewSession:
    session = db.scalar(_session_query().where(InterviewSession.id == session_id))
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    return session


def _get_live_jd_context(job: Job) -> tuple[list[str], str | None]:
    live_jd_version = next((version for version in reversed(job.jd_versions) if version.status.value == "published"), None)
    required_skills = list(live_jd_version.skills) if live_jd_version and live_jd_version.skills else [keyword.keyword for keyword in job.keywords]
    jd_text = live_jd_version.full_text if live_jd_version else job.jd_text
    return required_skills, jd_text


def _build_candidate_profile_payload(candidate: Candidate) -> dict[str, object]:
    profile = candidate.latest_resume_profile
    if profile and profile.parse_status == ResumeParseStatus.PARSED:
        return {
            "headline": profile.headline,
            "summary": profile.summary,
            "skills": profile.skills,
            "years_of_experience": profile.years_of_experience,
            "education": profile.education,
            "recent_titles": profile.recent_titles,
            "recent_companies": profile.recent_companies,
            "certifications": profile.certifications,
            "highlights": profile.highlights,
            "warnings": profile.warnings,
        }
    return {
        "headline": None,
        "summary": candidate.resume_summary,
        "skills": candidate.skills,
        "years_of_experience": candidate.years_of_experience,
        "education": [],
        "recent_titles": [],
        "recent_companies": [],
        "certifications": [],
        "highlights": [],
        "warnings": ["No parsed resume profile is available yet."],
    }


def _ordered_sessions(candidate: Candidate) -> list[InterviewSession]:
    return sorted(
        candidate.interview_sessions,
        key=lambda session: session.round_definition.sequence if session.round_definition else 999,
    )


def _current_open_session(candidate: Candidate) -> InterviewSession | None:
    return next((session for session in _ordered_sessions(candidate) if session.status != SessionStatus.COMPLETED), None)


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


def _build_feedback_gate(session: InterviewSession) -> dict[str, object]:
    template, resolution_issue = _resolve_feedback_template(session)
    if resolution_issue is not None:
        return {
            "template_id": None,
            "template_name": None,
            "required_submissions": 1,
            "submitted_submissions": 0,
            "pending_submissions": 1,
            "aggregate_score": None,
            "pass_threshold": session.round_definition.pass_threshold,
            "meets_threshold": None,
            "can_advance": False,
            "status": resolution_issue,
            "notes": ["Multiple feedback templates are configured for this round scope. Keep only one active template."],
        }
    if template is None:
        return {
            "template_id": None,
            "template_name": None,
            "required_submissions": 1,
            "submitted_submissions": 0,
            "pending_submissions": 1,
            "aggregate_score": None,
            "pass_threshold": session.round_definition.pass_threshold,
            "meets_threshold": None,
            "can_advance": False,
            "status": "template_missing",
            "notes": ["No feedback template is configured for this round."],
        }

    submitted_responses = [
        response
        for response in session.feedback_responses
        if response.template_id == template.id and response.status == FeedbackStatus.SUBMITTED
    ]
    submitted_scores = [
        float(response.overall_score)
        for response in submitted_responses
        if response.overall_score is not None
    ]
    if len(submitted_responses) > 1:
        aggregate_score = round(sum(submitted_scores) / len(submitted_scores), 2) if submitted_scores else None
        return {
            "template_id": template.id,
            "template_name": template.name,
            "required_submissions": 1,
            "submitted_submissions": len(submitted_responses),
            "pending_submissions": 0,
            "aggregate_score": aggregate_score,
            "pass_threshold": session.round_definition.pass_threshold,
            "meets_threshold": None,
            "can_advance": False,
            "status": "feedback_conflict",
            "notes": ["Multiple submitted feedback responses were found for this round. Resolve the conflict before advancing."],
        }

    gate = calculate_feedback_gate(
        pass_threshold=session.round_definition.pass_threshold,
        required_submissions=1,
        submitted_scores=submitted_scores,
    )
    prerequisite_notes = _feedback_gate_notes_for_missing_prerequisites(session)
    if prerequisite_notes:
        gate["can_advance"] = False
        gate["status"] = "transcript_pending" if session.transcript is None else "scoring_pending"
        gate["notes"] = prerequisite_notes + list(gate["notes"])

    return {
        "template_id": template.id,
        "template_name": template.name,
        **gate,
    }


def _normalize_pipeline_sessions(candidate: Candidate) -> None:
    ordered_sessions = _ordered_sessions(candidate)
    current_session = _current_open_session(candidate)
    for session in ordered_sessions:
        if session.status == SessionStatus.COMPLETED:
            continue
        if current_session and session.id == current_session.id:
            if session.status not in {SessionStatus.IN_PROGRESS, SessionStatus.FEEDBACK_PENDING}:
                session.status = SessionStatus.READY
            continue
        session.status = SessionStatus.PENDING


def _ensure_session_is_current(candidate: Candidate, session: InterviewSession, requested_status: SessionStatus) -> None:
    if requested_status not in {
        SessionStatus.READY,
        SessionStatus.IN_PROGRESS,
        SessionStatus.FEEDBACK_PENDING,
        SessionStatus.COMPLETED,
    }:
        return

    current_session = _current_open_session(candidate)
    if current_session is None:
        if requested_status == SessionStatus.COMPLETED:
            return
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="All rounds are already complete for this candidate.",
        )

    if current_session.id != session.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot move {session.round_definition.name} to {requested_status.value} until "
                f"{current_session.round_definition.name} is completed."
            ),
        )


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


def _ensure_candidate_sessions(db: Session, candidate: Candidate) -> Candidate:
    pipeline = candidate.job.pipeline_template
    if not pipeline:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The linked job does not have a pipeline template yet.",
        )

    existing_round_ids = {session.round_definition_id for session in candidate.interview_sessions}
    for round_definition in pipeline.rounds:
        if round_definition.id in existing_round_ids:
            continue
        db.add(
            InterviewSession(
                candidate_id=candidate.id,
                round_definition_id=round_definition.id,
                status=SessionStatus.PENDING,
            )
        )
    db.flush()
    db.expire(candidate, ["interview_sessions"])
    refreshed_candidate = _get_candidate(db, candidate.id)
    _normalize_pipeline_sessions(refreshed_candidate)
    _sync_candidate_pipeline_status(refreshed_candidate)
    db.flush()
    db.expire(refreshed_candidate, ["interview_sessions"])
    return _get_candidate(db, candidate.id)


def _ensure_feedback_gate_allows_completion(session: InterviewSession) -> None:
    gate = _build_feedback_gate(session)
    if not bool(gate["can_advance"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This round cannot be completed until feedback is submitted and the pass threshold is met.",
        )


def _feedback_sla_hours(db: Session) -> int:
    org = db.scalar(select(Organisation).limit(1))
    return int(org.sla_feedback_hours) if org and org.sla_feedback_hours else 24


def _set_feedback_window(db: Session, session: InterviewSession) -> None:
    ended_at = session.ended_at or datetime.utcnow()
    session.ended_at = ended_at
    session.feedback_deadline_at = ended_at + timedelta(hours=_feedback_sla_hours(db))


def _generate_questions_for_session_object(session: InterviewSession, force: bool = False) -> None:
    if session.question_items and not force:
        return
    if force:
        session.question_items.clear()

    required_skills, _ = _get_live_jd_context(session.candidate.job)
    candidate_profile = _build_candidate_profile_payload(session.candidate)
    questions = generate_round_questions(
        job_title=session.candidate.job.title,
        experience_level=session.candidate.job.experience_level,
        role_family=session.candidate.job.pipeline_template.role_family if session.candidate.job.pipeline_template else None,
        round_name=session.round_definition.name,
        round_code=session.round_definition.code,
        stage_type=session.round_definition.stage_type,
        round_objective=session.round_definition.objective,
        job_keywords=[keyword.keyword for keyword in session.candidate.job.keywords],
        required_skills=required_skills,
        candidate_profile=candidate_profile,
        rubric=session.round_definition.rubric,
    )
    for index, item in enumerate(questions, start=1):
        category_value = infer_question_category(item["question"], item.get("source_context"))
        session.question_items.append(
            QuestionItem(
                sequence=index,
                question=item["question"],
                expected_signal=item["expected_signal"],
                source_context=item["source_context"],
                category=category_value,
            )
        )


def _build_pipeline_overview(candidate: Candidate) -> CandidatePipelineRead:
    pipeline = candidate.job.pipeline_template
    if not pipeline:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The linked job does not have a pipeline template yet.",
        )

    session_by_round = {session.round_definition_id: session for session in candidate.interview_sessions}
    rounds: list[PipelineRoundProgressRead] = []
    for round_definition in pipeline.rounds:
        session = session_by_round.get(round_definition.id)
        rounds.append(
            PipelineRoundProgressRead(
                session_id=session.id if session else None,
                round_definition_id=round_definition.id,
                name=round_definition.name,
                code=round_definition.code,
                sequence=round_definition.sequence,
                stage_type=round_definition.stage_type,
                agent_name=round_definition.agent_name,
                objective=round_definition.objective,
                pass_threshold=round_definition.pass_threshold,
                blind_feedback_mode=round_definition.blind_feedback_mode,
                status=session.status.value if session else "not_created",
                scheduled_at=session.scheduled_at if session else None,
                score=session.score if session else None,
                question_count=len(session.question_items) if session else 0,
                transcript_ready=bool(session and session.transcript),
                session_exists=bool(session),
                rubric=round_definition.rubric,
                feedback_templates=list(round_definition.feedback_templates),
                feedback_gate=_build_feedback_gate(session) if session else None,
            )
        )

    current_round = next(
        (
            item
            for item in rounds
            if item.status in {
                SessionStatus.IN_PROGRESS.value,
                SessionStatus.FEEDBACK_PENDING.value,
                SessionStatus.READY.value,
            }
        ),
        None,
    )
    if current_round is None:
        current_round = next((item for item in rounds if item.status in {SessionStatus.PENDING.value, "not_created"}), None)

    next_round = None
    if current_round:
        upcoming = [item for item in rounds if item.sequence > current_round.sequence and item.status != SessionStatus.COMPLETED.value]
        next_round = upcoming[0] if upcoming else None

    return CandidatePipelineRead(
        candidate_id=candidate.id,
        candidate_name=candidate.full_name,
        candidate_status=candidate.status,
        is_on_hold=candidate.is_on_hold,
        job_id=candidate.job_id,
        job_title=candidate.job.title,
        pipeline_template_id=pipeline.id,
        pipeline_name=pipeline.name,
        role_family=pipeline.role_family,
        total_rounds=len(rounds),
        completed_rounds=sum(1 for item in rounds if item.status == SessionStatus.COMPLETED.value),
        ready_rounds=sum(1 for item in rounds if item.status == SessionStatus.READY.value),
        in_progress_rounds=sum(1 for item in rounds if item.status == SessionStatus.IN_PROGRESS.value),
        current_round=current_round,
        next_round=next_round,
        rounds=rounds,
    )


def _create_resume_profile(
    db: Session,
    *,
    candidate: Candidate,
    document: Document,
    parser_name: str,
) -> tuple[ResumeProfile | None, Scorecard | None, dict[str, object], list[str]]:
    if not document.extracted_text:
        warnings = ["Resume was uploaded, but text could not be extracted from this file format yet."]
        profile = ResumeProfile(
            candidate_id=candidate.id,
            document_id=document.id,
            parser_name=parser_name,
            parse_status=ResumeParseStatus.NEEDS_SUPPORTED_FORMAT,
            warnings=warnings,
            parse_metadata={"content_type": document.content_type, "filename": document.original_name},
        )
        db.add(profile)
        db.flush()
        return profile, None, {}, warnings

    parsed_profile = parse_resume_text(str(document.extracted_text))
    profile = ResumeProfile(
        candidate_id=candidate.id,
        document_id=document.id,
        parser_name=parser_name,
        parse_status=ResumeParseStatus.PARSED,
        parsed_name=parsed_profile.get("name"),  # type: ignore[arg-type]
        parsed_email=parsed_profile.get("email"),  # type: ignore[arg-type]
        parsed_phone=parsed_profile.get("phone"),  # type: ignore[arg-type]
        headline=parsed_profile.get("headline"),  # type: ignore[arg-type]
        location=parsed_profile.get("location"),  # type: ignore[arg-type]
        summary=parsed_profile.get("summary"),  # type: ignore[arg-type]
        skills=list(parsed_profile.get("skills") or []),
        years_of_experience=parsed_profile.get("years_of_experience"),  # type: ignore[arg-type]
        education=list(parsed_profile.get("education") or []),
        recent_titles=list(parsed_profile.get("recent_titles") or []),
        recent_companies=list(parsed_profile.get("recent_companies") or []),
        certifications=list(parsed_profile.get("certifications") or []),
        highlights=list(parsed_profile.get("highlights") or []),
        warnings=list(parsed_profile.get("warnings") or []),
        parse_metadata={"content_type": document.content_type, "filename": document.original_name},
    )
    db.add(profile)
    db.flush()

    candidate.resume_summary = profile.summary
    candidate.skills = list(profile.skills)
    candidate.years_of_experience = profile.years_of_experience
    if not candidate.email and profile.parsed_email:
        candidate.email = profile.parsed_email
    if not candidate.phone and profile.parsed_phone:
        candidate.phone = profile.parsed_phone
    candidate.content_hash = compute_resume_content_hash(str(document.extracted_text))

    required_skills, jd_text = _get_live_jd_context(candidate.job)
    scorecard: Scorecard | None = None
    if required_skills or candidate.job.keywords:
        score, breakdown = compute_candidate_match(
            job_title=candidate.job.title,
            job_keywords=[keyword.keyword for keyword in candidate.job.keywords],
            required_skills=required_skills,
            candidate_profile=parsed_profile,
            resume_text=str(document.extracted_text),
            jd_text=jd_text,
        )
        candidate.total_match_score = score
        scorecard = Scorecard(
            candidate_id=candidate.id,
            job_id=candidate.job_id,
            interview_session_id=None,
            score_type=ScoreType.RESUME_MATCH,
            overall_score=score,
            breakdown=breakdown,
            rationale="Auto-generated from parsed resume signals and the live JD requirements.",
        )
        db.add(scorecard)
        db.flush()

    return profile, scorecard, parsed_profile, list(profile.warnings)


@router.post("", response_model=CandidateRead, status_code=status.HTTP_201_CREATED)
def create_candidate(
    payload: CandidateCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(CANDIDATE_EDITOR),
) -> Candidate:
    job = db.get(Job, payload.job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked job not found.")

    existing_candidates = list(db.scalars(select(Candidate).where(Candidate.job_id == payload.job_id)))
    if payload.email:
        duplicates = detect_duplicate_candidates(email=payload.email, content_hash=None, existing_candidates=existing_candidates)
        if duplicates:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate candidate detected: email already linked to candidate id {duplicates[0]['candidate_id']}.",
            )

    candidate = Candidate(**payload.model_dump())
    db.add(candidate)
    db.flush()
    write_audit_log(
        db,
        action=AuditAction.CANDIDATE_CREATED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="candidate",
        entity_id=candidate.id,
        change_summary=f"Candidate '{candidate.full_name}' created for job '{job.title}'.",
    )
    db.commit()
    _sync_candidate_to_search(db, candidate.id)
    return _get_candidate(db, candidate.id)


@router.get("", response_model=list[CandidateRead])
def list_candidates(job_id: int | None = None, db: Session = Depends(get_db)) -> list[Candidate]:
    query = _candidate_query()
    if job_id is not None:
        query = query.where(Candidate.job_id == job_id)
    return list(db.scalars(query).unique())


@router.get("/search", response_model=CandidateSearchResultRead)
def search_candidates(
    q: str | None = None,
    job_id: int | None = None,
    status_filter: CandidateStatus | None = None,
    on_hold: bool | None = None,
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
) -> CandidateSearchResultRead:
    if not search_is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Elasticsearch is not enabled for this environment.",
        )
    candidate_ids, scores, total = search_candidates_index(
        query=q,
        job_id=job_id,
        status=status_filter.value if status_filter else None,
        on_hold=on_hold,
        limit=max(1, min(limit, 100)),
        offset=max(0, offset),
    )
    if not candidate_ids:
        return CandidateSearchResultRead(query=q, total=total, hits=[])

    candidates = list(db.scalars(_candidate_query().where(Candidate.id.in_(candidate_ids))).unique())
    candidates_by_id = {candidate.id: candidate for candidate in candidates}
    ordered_hits = [
        CandidateSearchHitRead(score=scores.get(candidate_id), candidate=candidates_by_id[candidate_id])
        for candidate_id in candidate_ids
        if candidate_id in candidates_by_id
    ]
    return CandidateSearchResultRead(query=q, total=total, hits=ordered_hits)


@router.get("/{candidate_id}", response_model=CandidateRead)
def get_candidate(candidate_id: int, db: Session = Depends(get_db)) -> Candidate:
    return _get_candidate(db, candidate_id)


@router.get("/{candidate_id}/pipeline", response_model=CandidatePipelineRead)
def get_candidate_pipeline(candidate_id: int, db: Session = Depends(get_db)) -> CandidatePipelineRead:
    candidate = _get_candidate(db, candidate_id)
    return _build_pipeline_overview(candidate)


@router.post("/{candidate_id}/pipeline/bootstrap", response_model=CandidatePipelineRead)
def bootstrap_candidate_pipeline(
    candidate_id: int,
    payload: PipelineBootstrapRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(CANDIDATE_EDITOR),
) -> CandidatePipelineRead:
    candidate = _get_candidate(db, candidate_id)
    candidate = _ensure_candidate_sessions(db, candidate)

    if payload.generate_questions:
        current_session = _current_open_session(candidate)
        if current_session is not None:
            session = _get_session(db, current_session.id)
            _generate_questions_for_session_object(session, force=payload.force_regenerate_questions)

    db.commit()
    _sync_candidate_to_search(db, candidate_id)
    refreshed_candidate = _get_candidate(db, candidate_id)
    return _build_pipeline_overview(refreshed_candidate)


@router.post("/{candidate_id}/resume", response_model=ResumeUploadResult)
def upload_resume(
    candidate_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(CANDIDATE_EDITOR),
) -> ResumeUploadResult:
    candidate = _get_candidate(db, candidate_id)
    try:
        file_info = save_upload(
            file,
            "resumes",
            allowed_extensions=RESUME_EXTENSIONS,
            max_size_bytes=RESUME_MAX_SIZE_BYTES,
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.detail) from exc
    document = Document(
        job_id=candidate.job_id,
        candidate_id=candidate.id,
        kind=DocumentKind.RESUME,
        **file_info,
    )
    db.add(document)
    db.flush()

    resume_profile, latest_scorecard, parsed_profile, warnings = _create_resume_profile(
        db,
        candidate=candidate,
        document=document,
        parser_name="heuristic_resume_v2",
    )

    db.commit()
    _sync_candidate_to_search(db, candidate_id)
    if resume_profile:
        db.refresh(resume_profile)
    if latest_scorecard:
        db.refresh(latest_scorecard)

    refreshed_candidate = _get_candidate(db, candidate_id)
    return ResumeUploadResult(
        candidate=refreshed_candidate,
        resume_profile=resume_profile,
        parsed_profile=parsed_profile,
        latest_scorecard=latest_scorecard,
        warnings=warnings,
    )


@router.post("/{candidate_id}/score", response_model=ScorecardRead)
def score_candidate_against_job(
    candidate_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(CANDIDATE_EDITOR),
) -> Scorecard:
    candidate = _get_candidate(db, candidate_id)
    resume_documents = [doc for doc in candidate.documents if doc.kind == DocumentKind.RESUME and doc.extracted_text]
    resume_text = resume_documents[-1].extracted_text if resume_documents else candidate.resume_summary
    required_skills, jd_text = _get_live_jd_context(candidate.job)
    job_keywords = [keyword.keyword for keyword in candidate.job.keywords]
    latest_profile = candidate.latest_resume_profile

    if not resume_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No parsed resume text available. Upload a text-readable resume first.",
        )
    if not job_keywords and not required_skills:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The linked job does not have extracted keywords yet.",
        )

    if not latest_profile or latest_profile.parse_status != ResumeParseStatus.PARSED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A parsed resume profile is required before scoring.",
        )

    profile_payload = {
        "headline": latest_profile.headline,
        "summary": latest_profile.summary,
        "skills": latest_profile.skills,
        "years_of_experience": latest_profile.years_of_experience,
        "education": latest_profile.education,
        "recent_titles": latest_profile.recent_titles,
        "recent_companies": latest_profile.recent_companies,
        "certifications": latest_profile.certifications,
        "highlights": latest_profile.highlights,
        "warnings": latest_profile.warnings,
    }
    score, breakdown = compute_candidate_match(
        job_title=candidate.job.title,
        job_keywords=job_keywords,
        required_skills=required_skills,
        candidate_profile=profile_payload,
        resume_text=resume_text,
        jd_text=jd_text,
    )
    candidate.total_match_score = score
    scorecard = Scorecard(
        candidate_id=candidate.id,
        job_id=candidate.job_id,
        interview_session_id=None,
        score_type=ScoreType.RESUME_MATCH,
        overall_score=score,
        breakdown=breakdown,
        rationale="Refreshed from the latest parsed resume profile and current live JD requirements.",
    )
    db.add(scorecard)
    db.commit()
    _sync_candidate_to_search(db, candidate_id)
    db.refresh(scorecard)
    return scorecard


@router.get("/{candidate_id}/resume-profiles", response_model=list[ResumeProfileRead])
def list_resume_profiles(candidate_id: int, db: Session = Depends(get_db)) -> list[ResumeProfile]:
    _get_candidate(db, candidate_id)
    return list(
        db.scalars(
            select(ResumeProfile)
            .where(ResumeProfile.candidate_id == candidate_id)
            .order_by(ResumeProfile.created_at.desc())
        )
    )


@router.get("/{candidate_id}/resume-profiles/latest", response_model=ResumeProfileRead)
def get_latest_resume_profile(candidate_id: int, db: Session = Depends(get_db)) -> ResumeProfile:
    candidate = _get_candidate(db, candidate_id)
    if not candidate.latest_resume_profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No parsed resume profile found.")
    return candidate.latest_resume_profile


@router.post("/{candidate_id}/resume/reparse", response_model=ResumeUploadResult)
def reparse_latest_resume(
    candidate_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(CANDIDATE_EDITOR),
) -> ResumeUploadResult:
    candidate = _get_candidate(db, candidate_id)
    latest_resume_document = next(
        (document for document in reversed(candidate.documents) if document.kind == DocumentKind.RESUME),
        None,
    )
    if not latest_resume_document:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume document found for candidate.")

    resume_profile, latest_scorecard, parsed_profile, warnings = _create_resume_profile(
        db,
        candidate=candidate,
        document=latest_resume_document,
        parser_name="heuristic_resume_v2_reparse",
    )
    db.commit()
    _sync_candidate_to_search(db, candidate_id)
    if resume_profile:
        db.refresh(resume_profile)
    if latest_scorecard:
        db.refresh(latest_scorecard)

    refreshed_candidate = _get_candidate(db, candidate_id)
    return ResumeUploadResult(
        candidate=refreshed_candidate,
        resume_profile=resume_profile,
        parsed_profile=parsed_profile,
        latest_scorecard=latest_scorecard,
        warnings=warnings,
    )


@router.post("/{candidate_id}/sessions", response_model=list[InterviewSessionRead], status_code=status.HTTP_201_CREATED)
def create_interview_sessions(
    candidate_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(CANDIDATE_EDITOR),
) -> list[InterviewSession]:
    candidate = _get_candidate(db, candidate_id)
    candidate = _ensure_candidate_sessions(db, candidate)
    db.commit()
    _sync_candidate_to_search(db, candidate_id)
    session_ids = [session.id for session in candidate.interview_sessions]
    if not session_ids:
        return []
    return list(
        db.scalars(_session_query().where(InterviewSession.id.in_(session_ids)).order_by(InterviewSession.created_at)).unique()
    )


@router.get("/sessions/{session_id}", response_model=InterviewSessionRead)
def get_interview_session(session_id: int, db: Session = Depends(get_db)) -> InterviewSession:
    session = _get_session(db, session_id)
    setattr(session, "feedback_gate", _build_feedback_gate(session))
    return session


@router.get("/sessions/{session_id}/questions", response_model=list[QuestionItemRead])
def list_session_questions(session_id: int, db: Session = Depends(get_db)) -> list[QuestionItem]:
    session = _get_session(db, session_id)
    return list(session.question_items)


@router.post("/sessions/{session_id}/questions/generate", response_model=InterviewSessionRead)
def generate_questions_for_session(
    session_id: int,
    payload: QuestionGenerationRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> InterviewSession:
    session = _get_session(db, session_id)
    if session.question_items and not payload.force:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Questions already exist for this session. Set force=true to replace them.",
        )
    _generate_questions_for_session_object(session, force=payload.force)

    db.commit()
    return _get_session(db, session_id)


@router.post("/sessions/{session_id}/agent-brief", response_model=InterviewAgentBriefRead)
def generate_agent_brief_for_session(
    session_id: int,
    payload: InterviewAgentBriefRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> InterviewAgentBriefRead:
    session = _get_session(db, session_id)
    if payload.refresh_questions or not session.question_items:
        _generate_questions_for_session_object(session, force=payload.refresh_questions)
        db.commit()
        session = _get_session(db, session_id)

    required_skills, jd_text = _get_live_jd_context(session.candidate.job)
    candidate_profile = _build_candidate_profile_payload(session.candidate)
    suggested_questions = [
        {
            "sequence": item.sequence,
            "question": item.question,
            "expected_signal": item.expected_signal,
            "source_context": item.source_context,
        }
        for item in session.question_items
    ]
    brief = build_interview_agent_brief(
        candidate_name=session.candidate.full_name,
        job_title=session.candidate.job.title,
        experience_level=session.candidate.job.experience_level,
        jd_text=jd_text,
        required_skills=required_skills,
        job_keywords=[keyword.keyword for keyword in session.candidate.job.keywords],
        round_name=session.round_definition.name,
        round_code=session.round_definition.code,
        stage_type=session.round_definition.stage_type,
        role_family=session.candidate.job.pipeline_template.role_family if session.candidate.job.pipeline_template else None,
        agent_name=session.round_definition.agent_name,
        duration_minutes=session.round_definition.duration_minutes,
        objective=session.round_definition.objective,
        rubric=session.round_definition.rubric,
        candidate_profile=candidate_profile,
        suggested_questions=suggested_questions,
    )
    return InterviewAgentBriefRead(
        session_id=session.id,
        candidate_id=session.candidate_id,
        **brief,
    )


@router.post("/sessions/{session_id}/status", response_model=InterviewSessionRead)
@router.patch("/sessions/{session_id}/status", response_model=InterviewSessionRead)
def update_interview_session_status(
    session_id: int,
    payload: InterviewSessionStatusUpdate,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> InterviewSession:
    session = _get_session(db, session_id)
    if payload.status is not None:
        _ensure_session_is_current(session.candidate, session, payload.status)
        if payload.status == SessionStatus.COMPLETED:
            _ensure_feedback_gate_allows_completion(session)
        session.status = payload.status
        if payload.status in {SessionStatus.FEEDBACK_PENDING, SessionStatus.COMPLETED}:
            _set_feedback_window(db, session)
    if payload.scheduled_at is not None:
        session.scheduled_at = payload.scheduled_at
    if payload.agent_notes is not None:
        session.agent_notes = payload.agent_notes
    if payload.interviewer_name is not None:
        session.interviewer_name = payload.interviewer_name
    if payload.interviewer_email is not None:
        session.interviewer_email = payload.interviewer_email

    candidate = session.candidate
    _normalize_pipeline_sessions(candidate)
    _sync_candidate_pipeline_status(candidate)
    db.commit()
    _sync_candidate_to_search(db, session.candidate_id)
    refreshed = _get_session(db, session_id)
    setattr(refreshed, "feedback_gate", _build_feedback_gate(refreshed))
    return refreshed


@router.post("/sessions/{session_id}/transcript", response_model=TranscriptRead)
def upsert_transcript(
    session_id: int,
    payload: TranscriptUpsert | None = Body(default=None),
    file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> Transcript:
    session = _get_session(db, session_id)
    if file is not None:
        raw_bytes = file.file.read()
        if len(raw_bytes) > 10 * 1024 * 1024:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Transcript file is too large.")
        raw_text = extract_text_from_bytes(raw_bytes, file.filename or "transcript.txt", file.content_type)
        if not raw_text:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The uploaded transcript file could not be converted into text.",
            )
    elif payload is not None:
        raw_text = payload.raw_text
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either raw_text JSON or upload a transcript file.",
        )

    analysis = analyze_transcript(raw_text)

    transcript = session.transcript
    if transcript is None:
        transcript = Transcript(
            interview_session_id=session.id,
            raw_text=raw_text,
            parsed_summary=str(analysis["summary"]),
            highlights=list(analysis["highlights"]),
            risk_flags=list(analysis["risk_flags"]),
            quality_score=analysis.get("quality_score"),  # type: ignore[arg-type]
            low_quality_flagged=bool(analysis.get("low_quality_flagged", False)),
        )
        db.add(transcript)
    else:
        transcript.raw_text = raw_text
        transcript.parsed_summary = str(analysis["summary"])
        transcript.highlights = list(analysis["highlights"])
        transcript.risk_flags = list(analysis["risk_flags"])
        transcript.quality_score = analysis.get("quality_score")  # type: ignore[assignment]
        transcript.low_quality_flagged = bool(analysis.get("low_quality_flagged", False))

    session.transcript_summary = str(analysis["summary"])
    if transcript.low_quality_flagged:
        session.agent_notes = "Transcript quality is low. Review before relying on automated analysis."
    elif analysis["risk_flags"]:
        session.agent_notes = "Potential concerns captured in transcript review."
    db.commit()
    _sync_candidate_to_search(db, session.candidate_id)
    db.refresh(transcript)
    return transcript


@router.post("/sessions/{session_id}/score-from-transcript", response_model=ScorecardRead)
def score_session_from_transcript(
    session_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> Scorecard:
    session = _get_session(db, session_id)
    if not session.transcript:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Upload a transcript before scoring the session.",
        )

    required_skills, _ = _get_live_jd_context(session.candidate.job)
    score, breakdown = score_interview_transcript(
        raw_text=session.transcript.raw_text,
        objective=session.round_definition.objective,
        required_keywords=required_skills or [keyword.keyword for keyword in session.candidate.job.keywords],
    )
    session.score = score
    scorecard = Scorecard(
        candidate_id=session.candidate_id,
        job_id=session.candidate.job_id,
        interview_session_id=session.id,
        score_type=ScoreType.INTERVIEW_ROUND,
        overall_score=score,
        breakdown=breakdown,
        rationale=f"Transcript-based score for {session.round_definition.name}.",
    )
    db.add(scorecard)
    if session.status != SessionStatus.COMPLETED:
        _ensure_session_is_current(session.candidate, session, SessionStatus.FEEDBACK_PENDING)
        session.status = SessionStatus.FEEDBACK_PENDING
        _set_feedback_window(db, session)
        _normalize_pipeline_sessions(session.candidate)
        _sync_candidate_pipeline_status(session.candidate)
    db.commit()
    _sync_candidate_to_search(db, session.candidate_id)
    db.refresh(scorecard)
    return scorecard


# ---------------------------------------------------------------------------
# Live interview room: answer capture, follow-ups, Q&A log, question override
# ---------------------------------------------------------------------------

@router.post("/sessions/{session_id}/questions/{question_id}/answer", response_model=QuestionItemRead)
def capture_answer(
    session_id: int,
    question_id: int,
    payload: AnswerCaptureRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> QuestionItem:
    session = _get_session(db, session_id)
    question = next((q for q in session.question_items if q.id == question_id), None)
    if question is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found in this session.")
    if question.is_skipped:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot capture answer for a skipped question.")

    from datetime import datetime as _dt
    question.answer = payload.answer
    question.answered_at = _dt.utcnow()
    write_audit_log(
        db,
        action=AuditAction.ANSWER_CAPTURED,
        actor_name=user.display_name,
        actor_email=user.email,
        actor_role=user.role,
        entity_type="question_item",
        entity_id=question.id,
        change_summary=f"Answer captured for question {question.sequence} in session {session_id}.",
    )
    db.commit()
    db.refresh(question)
    return question


@router.post("/sessions/{session_id}/questions/{question_id}/follow-ups", response_model=FollowUpRead)
def generate_follow_ups(
    session_id: int,
    question_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> FollowUpRead:
    session = _get_session(db, session_id)
    question = next((q for q in session.question_items if q.id == question_id), None)
    if question is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found in this session.")
    if not question.answer:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Capture an answer first before generating follow-ups.")

    follow_ups = generate_follow_up_questions(
        original_question=question.question,
        candidate_answer=question.answer,
        job_title=session.candidate.job.title,
        round_name=session.round_definition.name,
    )
    question.follow_ups = follow_ups
    db.commit()
    return FollowUpRead(question_id=question_id, follow_up_questions=follow_ups)


@router.get("/sessions/{session_id}/qa-log", response_model=QALogRead)
def get_qa_log(session_id: int, db: Session = Depends(get_db)) -> QALogRead:
    session = _get_session(db, session_id)
    log_data = build_qa_log(session.question_items)
    return QALogRead(
        session_id=session_id,
        round_name=session.round_definition.name,
        stage_type=session.round_definition.stage_type,
        **log_data,
    )


@router.patch("/sessions/{session_id}/questions/{question_id}/override", response_model=QuestionItemRead)
def override_question(
    session_id: int,
    question_id: int,
    payload: QuestionOverrideRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> QuestionItem:
    session = _get_session(db, session_id)
    question = next((q for q in session.question_items if q.id == question_id), None)
    if question is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found in this session.")
    if payload.skip and payload.replacement_question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide either skip=true or replacement_question, not both.")
    if not payload.skip and not payload.replacement_question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide skip=true or a replacement_question.")

    if payload.skip:
        question.is_skipped = True
        question.answer = None
        question.answered_at = None
    else:
        question.question = payload.replacement_question
        question.is_replaced = True
        question.category = infer_question_category(payload.replacement_question, question.source_context)

    db.commit()
    db.refresh(question)
    return question


@router.post("/sessions/{session_id}/questions/add", response_model=QuestionItemRead, status_code=status.HTTP_201_CREATED)
def add_interviewer_question(
    session_id: int,
    payload: QuestionOverrideRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(SESSION_OPERATOR),
) -> QuestionItem:
    session = _get_session(db, session_id)
    if not payload.replacement_question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="replacement_question is required to add a new question.")
    max_seq = max((q.sequence for q in session.question_items), default=0)
    new_question = QuestionItem(
        interview_session_id=session_id,
        sequence=max_seq + 1,
        question=payload.replacement_question,
        category=infer_question_category(payload.replacement_question, None),
        is_interviewer_added=True,
    )
    db.add(new_question)
    db.commit()
    db.refresh(new_question)
    return new_question


# ---------------------------------------------------------------------------
# Kanban board
# ---------------------------------------------------------------------------

@router.get("/kanban", response_model=KanbanBoardRead)
def get_kanban_board(job_id: int, db: Session = Depends(get_db)) -> KanbanBoardRead:
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    candidates = list(db.scalars(_candidate_query().where(Candidate.job_id == job_id)).unique())

    stage_order = [
        ("new", "New"),
        ("screening", "Screening"),
        ("interviewing", "Interviewing"),
        ("final_review", "Final Review"),
        ("offered", "Offered"),
        ("hired", "Hired"),
        ("rejected", "Rejected"),
        ("on_hold", "On Hold"),
    ]
    columns: dict[str, list[KanbanCandidateCard]] = {stage: [] for stage, _ in stage_order}

    for candidate in candidates:
        ordered = _ordered_sessions(candidate)
        current_session = _current_open_session(candidate)
        current_round_name: str | None = None
        current_round_status: str | None = None
        can_advance = False

        if current_session:
            current_round_name = current_session.round_definition.name if current_session.round_definition else None
            current_round_status = current_session.status.value
            gate = _build_feedback_gate(current_session)
            can_advance = bool(gate.get("can_advance", False))

        stage = "on_hold" if candidate.is_on_hold else candidate.status.value
        card = KanbanCandidateCard(
            candidate_id=candidate.id,
            full_name=candidate.full_name,
            email=candidate.email,
            status=candidate.status,
            is_on_hold=candidate.is_on_hold,
            total_match_score=candidate.total_match_score,
            current_round_name=current_round_name,
            current_round_status=current_round_status,
            can_advance=can_advance,
            applied_via_portal=candidate.applied_via_portal,
            created_at=candidate.created_at,
        )
        if stage in columns:
            columns[stage].append(card)
        else:
            columns["new"].append(card)

    result_columns = [
        KanbanColumnRead(stage=stage, label=label, count=len(columns[stage]), candidates=columns[stage])
        for stage, label in stage_order
    ]
    return KanbanBoardRead(job_id=job_id, job_title=job.title, columns=result_columns)
