from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthenticatedUser, get_current_user, require_roles
from app.core.config import settings
from app.db import get_db
from app.enums import DocumentKind, JDApprovalDecision, JDVersionStatus, JobStatus, UserRole
from app.models import Document, JDApproval, JDVersion, Job, JobKeyword, JobTemplate, PipelineTemplate, RoundDefinition
from app.search import search_is_enabled, search_jobs as search_jobs_index, sync_job_document
from app.schemas import (
    DocumentRead,
    JDPreCreateAssistRead,
    JDPreCreateAssistRequest,
    JDAIGenerateRequest,
    JDBuilderRequest,
    JDVersionCreate,
    JDVersionDecisionRequest,
    JDVersionPublishRequest,
    JDVersionRead,
    JDVersionRevertRequest,
    JDVersionSubmitRequest,
    JobCreate,
    JobRead,
    JobSearchHitRead,
    JobSearchResultRead,
    JobTemplateRead,
    JobUpdate,
    PipelineSeedRequest,
    PipelineTemplateRead,
    SaveJobTemplateRequest,
)
from app.services import (
    build_jd_draft,
    build_jd_version_from_text,
    build_pipeline_blueprint,
    compose_jd_text,
    dedupe_preserve_order,
    extract_keywords_from_jd,
    generate_jd_with_ai,
    infer_role_family_from_title_and_skills,
    save_upload,
    UploadValidationError,
)

router = APIRouter(prefix="/jobs", tags=["jobs"], dependencies=[Depends(get_current_user)])

JOB_EDITOR = require_roles(UserRole.ADMIN, UserRole.TA, UserRole.HIRING_MANAGER)
ATTACHMENT_MAX_SIZE_BYTES = 10 * 1024 * 1024
JOB_ATTACHMENT_EXTENSIONS = {".csv", ".docx", ".json", ".md", ".pdf", ".txt"}


def _job_query():
    return (
        select(Job)
        .options(
            selectinload(Job.keywords),
            selectinload(Job.documents),
            selectinload(Job.feedback_templates),
            selectinload(Job.jd_versions).selectinload(JDVersion.approval_records),
            selectinload(Job.pipeline_template)
            .selectinload(PipelineTemplate.rounds)
            .selectinload(RoundDefinition.feedback_templates),
        )
        .order_by(Job.created_at.desc())
    )


def _get_job(db: Session, job_id: int) -> Job:
    job = db.scalar(_job_query().where(Job.id == job_id))
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job


def _sync_job_to_search(db: Session, job_id: int) -> None:
    if not search_is_enabled():
        return
    sync_job_document(_get_job(db, job_id))


def _llm_generation_available() -> bool:
    return bool(
        (settings.llm_api_key and settings.llm_base_url and settings.llm_model)
        or settings.anthropic_api_key
    )


def _replace_job_keywords(job: Job, keywords: list[str]) -> None:
    job.keywords.clear()
    total = max(1, len(keywords))
    for index, keyword in enumerate(keywords, start=1):
        weight = round((total - index + 1) / total, 2)
        job.keywords.append(JobKeyword(keyword=keyword, weight=weight, source="jd"))


def _sync_live_job_jd(job: Job, full_text: str, summary: str | None, priority_skills: list[str] | None = None) -> None:
    job.jd_text = full_text
    job.description = summary
    keywords = dedupe_preserve_order((priority_skills or []) + extract_keywords_from_jd(full_text))
    _replace_job_keywords(job, keywords)


def _mark_job_live(job: Job) -> None:
    if job.status == JobStatus.DRAFT:
        job.status = JobStatus.ACTIVE


def _jd_version_query():
    return (
        select(JDVersion)
        .options(selectinload(JDVersion.approval_records))
        .order_by(JDVersion.version_number.desc(), JDVersion.created_at.desc())
    )


def _get_jd_version(db: Session, job_id: int, version_id: int) -> JDVersion:
    version = db.scalar(_jd_version_query().where(JDVersion.job_id == job_id, JDVersion.id == version_id))
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="JD version not found.")
    return version


def _next_version_number(db: Session, job_id: int) -> int:
    current = db.scalar(select(func.max(JDVersion.version_number)).where(JDVersion.job_id == job_id))
    return int(current or 0) + 1


def _create_jd_version(
    db: Session,
    job: Job,
    *,
    source: str,
    status_value: JDVersionStatus,
    title_snapshot: str,
    summary: str | None,
    full_text: str,
    skills: list[str],
    responsibilities: list[str],
    requirements: list[str],
    preferred_qualifications: list[str],
    builder_inputs: dict[str, object] | None = None,
    notes: str | None = None,
) -> JDVersion:
    version = JDVersion(
        job_id=job.id,
        version_number=_next_version_number(db, job.id),
        source=source,
        status=status_value,
        title_snapshot=title_snapshot,
        summary=summary,
        full_text=full_text,
        skills=skills,
        responsibilities=responsibilities,
        requirements=requirements,
        preferred_qualifications=preferred_qualifications,
        builder_inputs=builder_inputs or {},
        notes=notes,
    )
    db.add(version)
    db.flush()
    return version


def _ensure_live_jd_baseline_version(db: Session, job: Job) -> None:
    if job.jd_text and not job.jd_versions:
        snapshot = build_jd_version_from_text(job.title, job.jd_text)
        baseline = _create_jd_version(
            db,
            job,
            source="legacy_live_jd",
            status_value=JDVersionStatus.PUBLISHED,
            title_snapshot=str(snapshot["title_snapshot"]),
            summary=snapshot["summary"],  # type: ignore[arg-type]
            full_text=str(snapshot["full_text"]),
            skills=list(snapshot["skills"]),
            responsibilities=list(snapshot["responsibilities"]),
            requirements=list(snapshot["requirements"]),
            preferred_qualifications=list(snapshot["preferred_qualifications"]),
            builder_inputs={"backfilled": True},
            notes="Baseline version created from existing live JD.",
        )
        baseline.published_by = "system"
        baseline.published_at = datetime.utcnow()
        db.flush()


@router.post("", response_model=JobRead, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobCreate,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> Job:
    payload_data = payload.model_dump()
    initial_jd_text = payload_data.pop("jd_text", None)
    job = Job(**payload_data)
    db.add(job)
    db.flush()

    if initial_jd_text:
        snapshot = build_jd_version_from_text(job.title, initial_jd_text)
        if not job.description and snapshot["summary"]:
            job.description = str(snapshot["summary"])
        _create_jd_version(
            db,
            job,
            source="job_create",
            status_value=JDVersionStatus.DRAFT,
            title_snapshot=str(snapshot["title_snapshot"]),
            summary=snapshot["summary"],  # type: ignore[arg-type]
            full_text=str(snapshot["full_text"]),
            skills=list(snapshot["skills"]),
            responsibilities=list(snapshot["responsibilities"]),
            requirements=list(snapshot["requirements"]),
            preferred_qualifications=list(snapshot["preferred_qualifications"]),
            builder_inputs={"created_with_job": True},
            notes="Initial JD draft created with the job record. Publish this version to make it live.",
        )

    db.commit()
    _sync_job_to_search(db, job.id)
    return _get_job(db, job.id)


@router.post("/assist/jd-draft", response_model=JDPreCreateAssistRead)
def assist_jd_before_job_create(
    payload: JDPreCreateAssistRequest,
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDPreCreateAssistRead:
    required_skills = dedupe_preserve_order(payload.required_skills)
    if _llm_generation_available():
        try:
            draft = generate_jd_with_ai(
                title=payload.title,
                department=payload.department,
                location=payload.location,
                experience_level=payload.experience_level,
                required_skills=required_skills,
                tone=payload.tone,
                extra_context=payload.extra_context,
            )
            return JDPreCreateAssistRead(
                summary=draft.get("summary"),  # type: ignore[arg-type]
                full_text=str(draft["full_text"]),
                skills=list(draft.get("skills") or []),
                source="llm",
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"AI JD assist failed: {exc}") from exc

    role_family = infer_role_family_from_title_and_skills(payload.title, required_skills)
    draft = build_jd_draft(
        title=payload.title,
        department=payload.department,
        location=payload.location,
        employment_type=None,
        experience_level=payload.experience_level,
        role_family=role_family,
        required_skills=required_skills,
        preferred_skills=[],
        responsibilities_focus=[],
        additional_context=payload.extra_context,
    )
    return JDPreCreateAssistRead(
        summary=draft.get("summary"),  # type: ignore[arg-type]
        full_text=str(draft["full_text"]),
        skills=list(draft.get("skills") or []),
        source="template",
    )


@router.get("", response_model=list[JobRead])
def list_jobs(db: Session = Depends(get_db)) -> list[Job]:
    return list(db.scalars(_job_query()).unique())


@router.get("/search", response_model=JobSearchResultRead)
def search_jobs(
    q: str | None = None,
    status_filter: JobStatus | None = None,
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
        status=status_filter.value if status_filter else None,
        limit=max(1, min(limit, 100)),
        offset=max(0, offset),
    )
    if not job_ids:
        return JobSearchResultRead(query=q, total=total, hits=[])

    jobs = list(db.scalars(_job_query().where(Job.id.in_(job_ids))).unique())
    jobs_by_id = {job.id: job for job in jobs}
    ordered_hits = [
        JobSearchHitRead(score=scores.get(job_id), job=jobs_by_id[job_id])
        for job_id in job_ids
        if job_id in jobs_by_id
    ]
    return JobSearchResultRead(query=q, total=total, hits=ordered_hits)


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: int, db: Session = Depends(get_db)) -> Job:
    return _get_job(db, job_id)


@router.patch("/{job_id}", response_model=JobRead)
def update_job(
    job_id: int,
    payload: JobUpdate,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> Job:
    job = _get_job(db, job_id)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(job, field, value)
    db.commit()
    _sync_job_to_search(db, job.id)
    return _get_job(db, job_id)


@router.post("/{job_id}/keywords/extract", response_model=JobRead)
def extract_job_keywords(
    job_id: int,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> Job:
    job = _get_job(db, job_id)
    source_text = job.jd_text or job.description
    if not source_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Job needs jd_text or description before keywords can be extracted.",
        )

    _replace_job_keywords(job, extract_keywords_from_jd(source_text))
    db.commit()
    _sync_job_to_search(db, job.id)
    return _get_job(db, job_id)


@router.post("/{job_id}/attachments", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_job_attachment(
    job_id: int,
    file: UploadFile = File(...),
    kind: DocumentKind = Form(DocumentKind.JOB_ATTACHMENT),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> Document:
    job = _get_job(db, job_id)
    _ensure_live_jd_baseline_version(db, job)
    try:
        file_info = save_upload(
            file,
            "jobs",
            allowed_extensions=JOB_ATTACHMENT_EXTENSIONS,
            max_size_bytes=ATTACHMENT_MAX_SIZE_BYTES,
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.detail) from exc

    document = Document(job_id=job.id, kind=kind, **file_info)
    db.add(document)
    db.flush()

    if kind == DocumentKind.JD and file_info["extracted_text"]:
        extracted_text = str(file_info["extracted_text"])
        snapshot = build_jd_version_from_text(job.title, extracted_text)
        _create_jd_version(
            db,
            job,
            source="attachment_upload",
            status_value=JDVersionStatus.DRAFT,
            title_snapshot=str(snapshot["title_snapshot"]),
            summary=snapshot["summary"],  # type: ignore[arg-type]
            full_text=str(snapshot["full_text"]),
            skills=list(snapshot["skills"]),
            responsibilities=list(snapshot["responsibilities"]),
            requirements=list(snapshot["requirements"]),
            preferred_qualifications=list(snapshot["preferred_qualifications"]),
            builder_inputs={"document_id": document.id, "filename": document.original_name},
            notes="JD draft created from uploaded attachment. Publish this version to make it live.",
        )

    db.commit()
    db.refresh(document)
    return document


@router.post("/{job_id}/pipeline-template/default", response_model=PipelineTemplateRead)
def attach_default_pipeline(
    job_id: int,
    payload: PipelineSeedRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> PipelineTemplate:
    job = _get_job(db, job_id)
    blueprint = build_pipeline_blueprint(payload.role_family)

    if job.pipeline_template:
        if not payload.overwrite:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Job already has a pipeline template. Set overwrite=true to replace it.",
            )
        db.delete(job.pipeline_template)
        db.flush()

    template = PipelineTemplate(
        job_id=job.id,
        name=payload.name or str(blueprint["name"]),
        role_family=payload.role_family,
        description=str(blueprint["description"]),
        is_default=False,
    )
    db.add(template)
    db.flush()

    for round_data in blueprint["rounds"]:
        template.rounds.append(
            RoundDefinition(
                name=str(round_data["name"]),
                code=str(round_data["code"]),
                stage_type=round_data["stage_type"],
                sequence=int(round_data["sequence"]),
                duration_minutes=int(round_data["duration_minutes"]),
                objective=str(round_data["objective"]),
                pass_threshold=round_data.get("pass_threshold"),
                rubric=list(round_data["rubric"]),
                agent_name=str(round_data["agent_name"]),
            )
        )

    db.commit()
    _sync_job_to_search(db, job.id)
    template = db.scalar(
        select(PipelineTemplate)
        .options(selectinload(PipelineTemplate.rounds).selectinload(RoundDefinition.feedback_templates))
        .where(PipelineTemplate.id == template.id)
    )
    return template


@router.get("/{job_id}/jd-versions", response_model=list[JDVersionRead])
def list_jd_versions(job_id: int, db: Session = Depends(get_db)) -> list[JDVersion]:
    job = _get_job(db, job_id)
    _ensure_live_jd_baseline_version(db, job)
    db.commit()
    return list(db.scalars(_jd_version_query().where(JDVersion.job_id == job_id)).unique())


@router.get("/{job_id}/jd-versions/{version_id}", response_model=JDVersionRead)
def get_jd_version(job_id: int, version_id: int, db: Session = Depends(get_db)) -> JDVersion:
    job = _get_job(db, job_id)
    _ensure_live_jd_baseline_version(db, job)
    db.commit()
    return _get_jd_version(db, job_id, version_id)


@router.post("/{job_id}/jd-versions", response_model=JDVersionRead, status_code=status.HTTP_201_CREATED)
def create_jd_version(
    job_id: int,
    payload: JDVersionCreate,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    job = _get_job(db, job_id)
    _ensure_live_jd_baseline_version(db, job)

    title_snapshot = payload.title_snapshot or job.title
    full_text = payload.full_text
    derived_snapshot = build_jd_version_from_text(title_snapshot, full_text) if full_text else None
    resolved_summary = payload.summary or (str(derived_snapshot["summary"]) if derived_snapshot else None)
    resolved_skills = payload.skills or (list(derived_snapshot["skills"]) if derived_snapshot else [])
    resolved_responsibilities = payload.responsibilities or (
        list(derived_snapshot["responsibilities"]) if derived_snapshot else []
    )
    resolved_requirements = payload.requirements or (list(derived_snapshot["requirements"]) if derived_snapshot else [])
    resolved_preferred = payload.preferred_qualifications or (
        list(derived_snapshot["preferred_qualifications"]) if derived_snapshot else []
    )
    if not full_text:
        if not resolved_summary:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide full_text or enough structured JD content to compose the document.",
            )
        full_text = compose_jd_text(
            title=title_snapshot,
            department=job.department,
            location=job.location,
            employment_type=job.employment_type,
            experience_level=job.experience_level,
            summary=resolved_summary,
            responsibilities=resolved_responsibilities or ["Own responsibilities aligned to the job scope."],
            requirements=resolved_requirements or ["Relevant professional experience aligned to the role."],
            preferred_qualifications=resolved_preferred or ["Additional relevant experience is a plus."],
            skills=resolved_skills or extract_keywords_from_jd(resolved_summary, limit=8),
        )

    version = _create_jd_version(
        db,
        job,
        source=payload.source,
        status_value=JDVersionStatus.DRAFT,
        title_snapshot=title_snapshot,
        summary=resolved_summary,
        full_text=full_text,
        skills=resolved_skills,
        responsibilities=resolved_responsibilities,
        requirements=resolved_requirements,
        preferred_qualifications=resolved_preferred,
        builder_inputs={},
        notes=payload.notes,
    )
    db.commit()
    return _get_jd_version(db, job_id, version.id)


@router.post("/{job_id}/jd-versions/generate", response_model=JDVersionRead, status_code=status.HTTP_201_CREATED)
def generate_jd_version(
    job_id: int,
    payload: JDBuilderRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    job = _get_job(db, job_id)
    _ensure_live_jd_baseline_version(db, job)

    title = payload.title or job.title
    required_skills = payload.required_skills or [keyword.keyword for keyword in job.keywords[:8]]
    if not required_skills:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide required_skills or extract job keywords first.",
        )

    role_family = payload.role_family or infer_role_family_from_title_and_skills(title, required_skills + payload.preferred_skills)
    draft = build_jd_draft(
        title=title,
        department=job.department,
        location=job.location,
        employment_type=job.employment_type,
        experience_level=job.experience_level,
        role_family=role_family,
        required_skills=required_skills,
        preferred_skills=payload.preferred_skills,
        responsibilities_focus=payload.responsibilities_focus,
        additional_context=payload.additional_context,
    )
    version = _create_jd_version(
        db,
        job,
        source="ai_builder",
        status_value=JDVersionStatus.DRAFT,
        title_snapshot=str(draft["title_snapshot"]),
        summary=draft["summary"],  # type: ignore[arg-type]
        full_text=str(draft["full_text"]),
        skills=list(draft["skills"]),
        responsibilities=list(draft["responsibilities"]),
        requirements=list(draft["requirements"]),
        preferred_qualifications=list(draft["preferred_qualifications"]),
        builder_inputs=payload.model_dump(),
        notes=payload.notes,
    )
    db.commit()
    return _get_jd_version(db, job_id, version.id)


@router.post("/{job_id}/jd-versions/generate-ai", response_model=JDVersionRead, status_code=status.HTTP_201_CREATED)
def generate_jd_version_ai(
    job_id: int,
    payload: JDAIGenerateRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    job = _get_job(db, job_id)
    _ensure_live_jd_baseline_version(db, job)

    try:
        draft = generate_jd_with_ai(
            title=job.title,
            department=job.department,
            location=job.location,
            experience_level=payload.experience_level or job.experience_level,
            required_skills=payload.required_skills or [k.keyword for k in job.keywords[:8]],
            tone=payload.tone,
            extra_context=payload.extra_context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"AI generation failed: {exc}")

    version = _create_jd_version(
        db,
        job,
        source="ai_claude",
        status_value=JDVersionStatus.DRAFT,
        title_snapshot=str(draft["title_snapshot"]),
        summary=draft["summary"],  # type: ignore[arg-type]
        full_text=str(draft["full_text"]),
        skills=list(draft["skills"]),
        responsibilities=list(draft["responsibilities"]),
        requirements=list(draft["requirements"]),
        preferred_qualifications=list(draft["preferred_qualifications"]),
        builder_inputs=payload.model_dump(),
        notes=None,
    )
    db.commit()
    return _get_jd_version(db, job_id, version.id)


@router.post("/{job_id}/jd-versions/{version_id}/submit", response_model=JDVersionRead)
def submit_jd_version(
    job_id: int,
    version_id: int,
    payload: JDVersionSubmitRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    version = _get_jd_version(db, job_id, version_id)
    if version.status not in {JDVersionStatus.DRAFT, JDVersionStatus.REJECTED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft or rejected JD versions can be submitted for approval.",
        )

    version.status = JDVersionStatus.PENDING_APPROVAL
    version.submitted_by = user.display_name
    version.submitter_email = user.email or payload.submitter_email
    version.submitted_at = datetime.utcnow()
    if payload.notes:
        version.notes = payload.notes
    version.rejection_reason = None
    db.commit()
    return _get_jd_version(db, job_id, version_id)


@router.post("/{job_id}/jd-versions/{version_id}/approve", response_model=JDVersionRead)
def approve_jd_version(
    job_id: int,
    version_id: int,
    payload: JDVersionDecisionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    version = _get_jd_version(db, job_id, version_id)
    if version.status != JDVersionStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending JD versions can be approved.",
        )

    version.status = JDVersionStatus.APPROVED
    version.approved_by = user.display_name
    version.approver_email = user.email or payload.reviewer_email
    version.approved_at = datetime.utcnow()
    version.rejection_reason = None
    version.approval_records.append(
        JDApproval(
            reviewer_name=user.display_name,
            reviewer_email=user.email or payload.reviewer_email,
            decision=JDApprovalDecision.APPROVED,
            comments=payload.comments,
        )
    )
    db.commit()
    return _get_jd_version(db, job_id, version_id)


@router.post("/{job_id}/jd-versions/{version_id}/reject", response_model=JDVersionRead)
def reject_jd_version(
    job_id: int,
    version_id: int,
    payload: JDVersionDecisionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    version = _get_jd_version(db, job_id, version_id)
    if version.status != JDVersionStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending JD versions can be rejected.",
        )

    version.status = JDVersionStatus.REJECTED
    version.rejection_reason = payload.comments or "Rejected during review."
    version.approval_records.append(
        JDApproval(
            reviewer_name=user.display_name,
            reviewer_email=user.email or payload.reviewer_email,
            decision=JDApprovalDecision.REJECTED,
            comments=payload.comments,
        )
    )
    db.commit()
    return _get_jd_version(db, job_id, version_id)


@router.post("/{job_id}/jd-versions/{version_id}/publish", response_model=JDVersionRead)
def publish_jd_version(
    job_id: int,
    version_id: int,
    payload: JDVersionPublishRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    job = _get_job(db, job_id)
    version = _get_jd_version(db, job_id, version_id)
    if version.status not in {JDVersionStatus.APPROVED, JDVersionStatus.PUBLISHED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only approved JD versions can be published.",
        )

    for existing_version in job.jd_versions:
        if existing_version.id != version.id and existing_version.status == JDVersionStatus.PUBLISHED:
            existing_version.status = JDVersionStatus.APPROVED

    version.status = JDVersionStatus.PUBLISHED
    version.published_by = user.display_name
    version.published_at = datetime.utcnow()

    _sync_live_job_jd(job, version.full_text, version.summary, version.skills)
    _mark_job_live(job)

    db.commit()
    _sync_job_to_search(db, job.id)
    return _get_jd_version(db, job_id, version_id)


@router.post("/{job_id}/jd-versions/revert", response_model=JDVersionRead, status_code=status.HTTP_201_CREATED)
def revert_jd_version(
    job_id: int,
    payload: JDVersionRevertRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JDVersion:
    job = _get_job(db, job_id)
    source_version = db.scalar(
        _jd_version_query().where(JDVersion.job_id == job_id, JDVersion.version_number == payload.version_number)
    )
    if not source_version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"JD version {payload.version_number} not found for this job.")

    revert_notes = payload.reason or f"Reverted from version {payload.version_number}."
    new_version = _create_jd_version(
        db,
        job,
        source="revert",
        status_value=JDVersionStatus.DRAFT,
        title_snapshot=source_version.title_snapshot,
        summary=source_version.summary,
        full_text=source_version.full_text,
        skills=list(source_version.skills),
        responsibilities=list(source_version.responsibilities),
        requirements=list(source_version.requirements),
        preferred_qualifications=list(source_version.preferred_qualifications),
        builder_inputs={"reverted_from_version": payload.version_number},
        notes=revert_notes,
    )
    db.commit()
    return _get_jd_version(db, job_id, new_version.id)


# ---------------------------------------------------------------------------
# Job Template Library
# ---------------------------------------------------------------------------

@router.get("/templates", response_model=list[JobTemplateRead])
def list_job_templates(db: Session = Depends(get_db)) -> list[JobTemplate]:
    return list(db.scalars(select(JobTemplate).order_by(JobTemplate.created_at.desc())))


@router.get("/templates/{template_id}", response_model=JobTemplateRead)
def get_job_template(template_id: int, db: Session = Depends(get_db)) -> JobTemplate:
    template = db.get(JobTemplate, template_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job template not found.")
    return template


@router.post("/{job_id}/save-as-template", response_model=JobTemplateRead, status_code=status.HTTP_201_CREATED)
def save_job_as_template(
    job_id: int,
    payload: SaveJobTemplateRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> JobTemplate:
    job = _get_job(db, job_id)
    live_jd = next((v for v in reversed(job.jd_versions) if v.status == JDVersionStatus.PUBLISHED), None)
    if not live_jd and not job.jd_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Publish a JD version before saving this job as a template.",
        )

    existing = db.scalar(select(JobTemplate).where(JobTemplate.name == payload.name))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"A template named '{payload.name}' already exists.")

    round_configs: list[dict] = []
    if job.pipeline_template:
        for rd in job.pipeline_template.rounds:
            round_configs.append({
                "name": rd.name,
                "code": rd.code,
                "stage_type": rd.stage_type.value,
                "sequence": rd.sequence,
                "duration_minutes": rd.duration_minutes,
                "objective": rd.objective,
                "pass_threshold": rd.pass_threshold,
                "rubric": list(rd.rubric),
                "agent_name": rd.agent_name,
                "blind_feedback_mode": rd.blind_feedback_mode,
            })

    feedback_snapshots: list[dict] = []
    for ft in job.feedback_templates:
        feedback_snapshots.append({
            "name": ft.name,
            "guidance": ft.guidance,
            "sections": list(ft.sections),
            "round_definition_code": None,
        })
    if job.pipeline_template:
        for rd in job.pipeline_template.rounds:
            for ft in rd.feedback_templates:
                feedback_snapshots.append({
                    "name": ft.name,
                    "guidance": ft.guidance,
                    "sections": list(ft.sections),
                    "round_definition_code": rd.code,
                })

    template = JobTemplate(
        name=payload.name,
        role_family=job.pipeline_template.role_family if job.pipeline_template else "generic",
        domain_tags=list(job.domain_tags or []),
        title_snapshot=job.title,
        jd_full_text=live_jd.full_text if live_jd else job.jd_text,
        jd_summary=live_jd.summary if live_jd else job.description,
        required_skills=list(live_jd.skills if live_jd else [kw.keyword for kw in job.keywords]),
        preferred_skills=list(live_jd.preferred_qualifications if live_jd else []),
        responsibilities=list(live_jd.responsibilities if live_jd else []),
        requirements=list(live_jd.requirements if live_jd else []),
        round_configurations=round_configs,
        feedback_schema_snapshots=feedback_snapshots,
        created_by=user.display_name,
    )
    db.add(template)
    db.commit()
    db.refresh(template)
    return template


@router.post("/from-template/{template_id}", response_model=JobRead, status_code=status.HTTP_201_CREATED)
def create_job_from_template(
    template_id: int,
    payload: JobCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(JOB_EDITOR),
) -> Job:
    template = db.get(JobTemplate, template_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job template not found.")

    job_data = payload.model_dump()
    job_data.pop("jd_text", None)
    if not job_data.get("domain_tags"):
        job_data["domain_tags"] = list(template.domain_tags)
    job = Job(**job_data)
    db.add(job)
    db.flush()

    if template.jd_full_text:
        _create_jd_version(
            db,
            job,
            source="template",
            status_value=JDVersionStatus.DRAFT,
            title_snapshot=job.title,
            summary=template.jd_summary,
            full_text=template.jd_full_text,
            skills=list(template.required_skills),
            responsibilities=list(template.responsibilities),
            requirements=list(template.requirements),
            preferred_qualifications=list(template.preferred_skills),
            builder_inputs={"template_id": template_id, "template_name": template.name},
            notes=f"JD seeded from template '{template.name}'.",
        )
        if template.required_skills:
            _replace_job_keywords(job, template.required_skills)

    if template.round_configurations:
        from app.enums import StageType as _StageType
        pipeline_tmpl = PipelineTemplate(
            job_id=job.id,
            name=f"{job.title} Pipeline",
            role_family=template.role_family,
            is_default=False,
        )
        db.add(pipeline_tmpl)
        db.flush()
        for rd_data in template.round_configurations:
            pipeline_tmpl.rounds.append(
                RoundDefinition(
                    name=str(rd_data["name"]),
                    code=str(rd_data["code"]),
                    stage_type=rd_data["stage_type"],
                    sequence=int(rd_data["sequence"]),
                    duration_minutes=int(rd_data.get("duration_minutes", 45)),
                    objective=rd_data.get("objective"),
                    pass_threshold=rd_data.get("pass_threshold"),
                    rubric=list(rd_data.get("rubric", [])),
                    agent_name=rd_data.get("agent_name"),
                    blind_feedback_mode=bool(rd_data.get("blind_feedback_mode", False)),
                )
            )

    db.commit()
    _sync_job_to_search(db, job.id)
    return _get_job(db, job.id)
