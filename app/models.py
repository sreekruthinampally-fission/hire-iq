from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Enum as SQLEnum, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.enums import (
    AuditAction,
    CandidateStatus,
    DecisionOutcome,
    DocumentKind,
    FeedbackStatus,
    JDApprovalDecision,
    JDVersionStatus,
    JobStatus,
    NotificationEvent,
    OverrideStatus,
    QuestionCategory,
    RoleFamily,
    ResumeParseStatus,
    ScoreType,
    SessionStatus,
    StageType,
    UserRole,
)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


# ---------------------------------------------------------------------------
# Organisation
# ---------------------------------------------------------------------------

class Organisation(TimestampMixin, Base):
    __tablename__ = "organisations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), default="Default Organisation")
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    primary_colour: Mapped[str | None] = mapped_column(String(20), nullable=True)
    hm_decision_recording_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    data_retention_days: Mapped[int] = mapped_column(Integer, default=365)
    default_notification_from_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sla_feedback_hours: Mapped[int] = mapped_column(Integer, default=24)

    users: Mapped[list["User"]] = relationship(
        back_populates="organisation",
        cascade="all, delete-orphan",
        order_by="User.created_at",
    )
    prompt_configurations: Mapped[list["PromptConfiguration"]] = relationship(
        back_populates="organisation",
        cascade="all, delete-orphan",
        order_by="PromptConfiguration.created_at",
    )


# ---------------------------------------------------------------------------
# User
# ---------------------------------------------------------------------------

class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    organisation_id: Mapped[int | None] = mapped_column(ForeignKey("organisations.id", ondelete="SET NULL"), nullable=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[UserRole] = mapped_column(SQLEnum(UserRole, native_enum=False), index=True)
    domain_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    hm_decision_recording_granted: Mapped[bool] = mapped_column(Boolean, default=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    organisation: Mapped[Organisation | None] = relationship(back_populates="users")


# ---------------------------------------------------------------------------
# PromptConfiguration
# ---------------------------------------------------------------------------

class PromptConfiguration(TimestampMixin, Base):
    __tablename__ = "prompt_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    organisation_id: Mapped[int | None] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), nullable=True, index=True)
    feature_name: Mapped[str] = mapped_column(String(100), index=True)
    version: Mapped[str] = mapped_column(String(30), default="1.0")
    instruction_layer: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    organisation: Mapped[Organisation | None] = relationship(back_populates="prompt_configurations")


# ---------------------------------------------------------------------------
# RejectionReasonCode
# ---------------------------------------------------------------------------

class RejectionReasonCode(TimestampMixin, Base):
    __tablename__ = "rejection_reason_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------------------------------------------------------------------------
# JobTemplate
# ---------------------------------------------------------------------------

class JobTemplate(TimestampMixin, Base):
    __tablename__ = "job_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    role_family: Mapped[RoleFamily] = mapped_column(SQLEnum(RoleFamily, native_enum=False), default=RoleFamily.GENERIC)
    domain_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    title_snapshot: Mapped[str] = mapped_column(String(200))
    jd_full_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    jd_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    preferred_skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    responsibilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    requirements: Mapped[list[str]] = mapped_column(JSON, default=list)
    round_configurations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    feedback_schema_snapshots: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_by: Mapped[str | None] = mapped_column(String(120), nullable=True)


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------

class Job(TimestampMixin, Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    experience_level: Mapped[str | None] = mapped_column(String(60), nullable=True)
    hiring_manager: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[JobStatus] = mapped_column(SQLEnum(JobStatus, native_enum=False), default=JobStatus.DRAFT)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    jd_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain_tags: Mapped[list[str]] = mapped_column(JSON, default=list)

    keywords: Mapped[list["JobKeyword"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobKeyword.keyword",
    )
    documents: Mapped[list["Document"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="Document.created_at",
    )
    candidates: Mapped[list["Candidate"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="Candidate.created_at",
    )
    pipeline_template: Mapped["PipelineTemplate | None"] = relationship(
        back_populates="job",
        uselist=False,
        cascade="all, delete-orphan",
    )
    feedback_templates: Mapped[list["FeedbackTemplate"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="FeedbackTemplate.created_at",
    )
    jd_versions: Mapped[list["JDVersion"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JDVersion.version_number",
    )


class JDVersion(TimestampMixin, Base):
    __tablename__ = "jd_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(60), default="manual")
    status: Mapped[JDVersionStatus] = mapped_column(
        SQLEnum(JDVersionStatus, native_enum=False),
        default=JDVersionStatus.DRAFT,
        index=True,
    )
    title_snapshot: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    full_text: Mapped[str] = mapped_column(Text)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    responsibilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    requirements: Mapped[list[str]] = mapped_column(JSON, default=list)
    preferred_qualifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    builder_inputs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    submitter_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approver_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    job: Mapped[Job] = relationship(back_populates="jd_versions")
    approval_records: Mapped[list["JDApproval"]] = relationship(
        back_populates="jd_version",
        cascade="all, delete-orphan",
        order_by="JDApproval.created_at",
    )


class JDApproval(TimestampMixin, Base):
    __tablename__ = "jd_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    jd_version_id: Mapped[int] = mapped_column(ForeignKey("jd_versions.id", ondelete="CASCADE"), index=True)
    reviewer_name: Mapped[str] = mapped_column(String(120))
    reviewer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decision: Mapped[JDApprovalDecision] = mapped_column(
        SQLEnum(JDApprovalDecision, native_enum=False),
        index=True,
    )
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)

    jd_version: Mapped[JDVersion] = relationship(back_populates="approval_records")


class JobKeyword(Base):
    __tablename__ = "job_keywords"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str] = mapped_column(String(120), index=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    source: Mapped[str] = mapped_column(String(60), default="jd")

    job: Mapped[Job] = relationship(back_populates="keywords")


class PipelineTemplate(TimestampMixin, Base):
    __tablename__ = "pipeline_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    role_family: Mapped[RoleFamily] = mapped_column(
        SQLEnum(RoleFamily, native_enum=False),
        default=RoleFamily.GENERIC,
        index=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_default: Mapped[bool] = mapped_column(default=False)

    job: Mapped[Job | None] = relationship(back_populates="pipeline_template")
    rounds: Mapped[list["RoundDefinition"]] = relationship(
        back_populates="pipeline_template",
        cascade="all, delete-orphan",
        order_by="RoundDefinition.sequence",
    )


class RoundDefinition(TimestampMixin, Base):
    __tablename__ = "round_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    pipeline_template_id: Mapped[int] = mapped_column(ForeignKey("pipeline_templates.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str] = mapped_column(String(40), index=True)
    stage_type: Mapped[StageType] = mapped_column(SQLEnum(StageType, native_enum=False), default=StageType.SCREENING)
    sequence: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=45)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    pass_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    rubric: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    agent_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    blind_feedback_mode: Mapped[bool] = mapped_column(Boolean, default=False)

    pipeline_template: Mapped[PipelineTemplate] = relationship(back_populates="rounds")
    interview_sessions: Mapped[list["InterviewSession"]] = relationship(
        back_populates="round_definition",
        cascade="all, delete-orphan",
        order_by="InterviewSession.created_at",
    )
    feedback_templates: Mapped[list["FeedbackTemplate"]] = relationship(
        back_populates="round_definition",
        cascade="all, delete-orphan",
        order_by="FeedbackTemplate.created_at",
    )


# ---------------------------------------------------------------------------
# Candidate
# ---------------------------------------------------------------------------

class Candidate(TimestampMixin, Base):
    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[CandidateStatus] = mapped_column(
        SQLEnum(CandidateStatus, native_enum=False),
        default=CandidateStatus.NEW,
    )
    resume_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    years_of_experience: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Application portal fields
    notice_period: Mapped[str | None] = mapped_column(String(100), nullable=True)
    availability_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expected_compensation: Mapped[str | None] = mapped_column(String(200), nullable=True)
    location_preference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Pipeline management
    is_on_hold: Mapped[bool] = mapped_column(Boolean, default=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    applied_via_portal: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_recording: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_ai_analysis: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_answer_capture: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_given_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    job: Mapped[Job] = relationship(back_populates="candidates")
    documents: Mapped[list["Document"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="Document.created_at",
    )
    resume_profiles: Mapped[list["ResumeProfile"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="ResumeProfile.created_at",
    )
    interview_sessions: Mapped[list["InterviewSession"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="InterviewSession.created_at",
    )
    scorecards: Mapped[list["Scorecard"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="Scorecard.created_at",
    )
    feedback_responses: Mapped[list["FeedbackResponse"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="FeedbackResponse.created_at",
    )
    final_decisions: Mapped[list["FinalDecision"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="FinalDecision.created_at",
    )
    override_requests: Mapped[list["ThresholdOverrideRequest"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="ThresholdOverrideRequest.created_at",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="Notification.created_at",
    )

    @property
    def latest_resume_profile(self) -> "ResumeProfile | None":
        if not self.resume_profiles:
            return None
        return self.resume_profiles[-1]

    @property
    def latest_final_decision(self) -> "FinalDecision | None":
        if not self.final_decisions:
            return None
        return self.final_decisions[-1]


# ---------------------------------------------------------------------------
# InterviewSession
# ---------------------------------------------------------------------------

class InterviewSession(TimestampMixin, Base):
    __tablename__ = "interview_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    round_definition_id: Mapped[int] = mapped_column(ForeignKey("round_definitions.id", ondelete="CASCADE"), index=True)
    status: Mapped[SessionStatus] = mapped_column(
        SQLEnum(SessionStatus, native_enum=False),
        default=SessionStatus.PENDING,
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    transcript_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    agent_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    feedback_deadline_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    interviewer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    interviewer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    candidate: Mapped[Candidate] = relationship(back_populates="interview_sessions")
    round_definition: Mapped[RoundDefinition] = relationship(back_populates="interview_sessions")
    question_items: Mapped[list["QuestionItem"]] = relationship(
        back_populates="interview_session",
        cascade="all, delete-orphan",
        order_by="QuestionItem.sequence",
    )
    documents: Mapped[list["Document"]] = relationship(
        back_populates="interview_session",
        cascade="all, delete-orphan",
        order_by="Document.created_at",
    )
    transcript: Mapped["Transcript | None"] = relationship(
        back_populates="interview_session",
        uselist=False,
        cascade="all, delete-orphan",
    )
    feedback_responses: Mapped[list["FeedbackResponse"]] = relationship(
        back_populates="interview_session",
        cascade="all, delete-orphan",
        order_by="FeedbackResponse.created_at",
    )
    scorecards: Mapped[list["Scorecard"]] = relationship(
        back_populates="interview_session",
        cascade="all, delete-orphan",
        order_by="Scorecard.created_at",
    )


# ---------------------------------------------------------------------------
# QuestionItem
# ---------------------------------------------------------------------------

class QuestionItem(Base):
    __tablename__ = "question_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    interview_session_id: Mapped[int] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(Text)
    expected_signal: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_context: Mapped[str | None] = mapped_column(String(120), nullable=True)
    category: Mapped[QuestionCategory | None] = mapped_column(
        SQLEnum(QuestionCategory, native_enum=False), nullable=True
    )
    answer: Mapped[str | None] = mapped_column(String(500), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_skipped: Mapped[bool] = mapped_column(Boolean, default=False)
    is_replaced: Mapped[bool] = mapped_column(Boolean, default=False)
    is_interviewer_added: Mapped[bool] = mapped_column(Boolean, default=False)
    follow_ups: Mapped[list[str]] = mapped_column(JSON, default=list)

    interview_session: Mapped[InterviewSession] = relationship(back_populates="question_items")


# ---------------------------------------------------------------------------
# Transcript
# ---------------------------------------------------------------------------

class Transcript(TimestampMixin, Base):
    __tablename__ = "transcripts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    interview_session_id: Mapped[int] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        unique=True,
        index=True,
    )
    raw_text: Mapped[str] = mapped_column(Text)
    parsed_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    highlights: Mapped[list[str]] = mapped_column(JSON, default=list)
    risk_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    low_quality_flagged: Mapped[bool] = mapped_column(Boolean, default=False)

    interview_session: Mapped[InterviewSession] = relationship(back_populates="transcript")


# ---------------------------------------------------------------------------
# Document
# ---------------------------------------------------------------------------

class Document(TimestampMixin, Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True, index=True)
    candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    interview_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    kind: Mapped[DocumentKind] = mapped_column(SQLEnum(DocumentKind, native_enum=False), default=DocumentKind.OTHER)
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    job: Mapped[Job | None] = relationship(back_populates="documents")
    candidate: Mapped[Candidate | None] = relationship(back_populates="documents")
    interview_session: Mapped[InterviewSession | None] = relationship(back_populates="documents")
    resume_profiles: Mapped[list["ResumeProfile"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="ResumeProfile.created_at",
    )


# ---------------------------------------------------------------------------
# ResumeProfile
# ---------------------------------------------------------------------------

class ResumeProfile(TimestampMixin, Base):
    __tablename__ = "resume_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    parser_name: Mapped[str] = mapped_column(String(80), default="heuristic_resume_v2")
    parse_status: Mapped[ResumeParseStatus] = mapped_column(
        SQLEnum(ResumeParseStatus, native_enum=False),
        default=ResumeParseStatus.PARSED,
        index=True,
    )
    parsed_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    parsed_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    parsed_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(255), nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    years_of_experience: Mapped[float | None] = mapped_column(Float, nullable=True)
    education: Mapped[list[str]] = mapped_column(JSON, default=list)
    recent_titles: Mapped[list[str]] = mapped_column(JSON, default=list)
    recent_companies: Mapped[list[str]] = mapped_column(JSON, default=list)
    certifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    highlights: Mapped[list[str]] = mapped_column(JSON, default=list)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    parse_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    candidate: Mapped[Candidate] = relationship(back_populates="resume_profiles")
    document: Mapped[Document] = relationship(back_populates="resume_profiles")


# ---------------------------------------------------------------------------
# FeedbackTemplate / FeedbackResponse
# ---------------------------------------------------------------------------

class FeedbackTemplate(TimestampMixin, Base):
    __tablename__ = "feedback_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True, index=True)
    round_definition_id: Mapped[int | None] = mapped_column(
        ForeignKey("round_definitions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200))
    guidance: Mapped[str | None] = mapped_column(Text, nullable=True)
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)

    job: Mapped[Job | None] = relationship(back_populates="feedback_templates")
    round_definition: Mapped[RoundDefinition | None] = relationship(back_populates="feedback_templates")
    responses: Mapped[list["FeedbackResponse"]] = relationship(
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="FeedbackResponse.created_at",
    )


class FeedbackResponse(TimestampMixin, Base):
    __tablename__ = "feedback_responses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("feedback_templates.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    interview_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    reviewer_name: Mapped[str] = mapped_column(String(120))
    reviewer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[FeedbackStatus] = mapped_column(
        SQLEnum(FeedbackStatus, native_enum=False),
        default=FeedbackStatus.DRAFT,
    )
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    strengths: Mapped[str | None] = mapped_column(Text, nullable=True)
    concerns: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    answers: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    transcript_insights: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    template: Mapped[FeedbackTemplate] = relationship(back_populates="responses")
    candidate: Mapped[Candidate] = relationship(back_populates="feedback_responses")
    interview_session: Mapped[InterviewSession | None] = relationship(back_populates="feedback_responses")


# ---------------------------------------------------------------------------
# Scorecard
# ---------------------------------------------------------------------------

class Scorecard(TimestampMixin, Base):
    __tablename__ = "scorecards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    interview_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    score_type: Mapped[ScoreType] = mapped_column(SQLEnum(ScoreType, native_enum=False), index=True)
    overall_score: Mapped[float] = mapped_column(Float)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)

    candidate: Mapped[Candidate] = relationship(back_populates="scorecards")
    interview_session: Mapped[InterviewSession | None] = relationship(back_populates="scorecards")


# ---------------------------------------------------------------------------
# FinalDecision
# ---------------------------------------------------------------------------

class FinalDecision(TimestampMixin, Base):
    __tablename__ = "final_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    outcome: Mapped[DecisionOutcome] = mapped_column(SQLEnum(DecisionOutcome, native_enum=False), index=True)
    justification: Mapped[str] = mapped_column(Text)
    rejection_reason_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rejection_private_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by_name: Mapped[str] = mapped_column(String(200))
    recorded_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recorded_by_role: Mapped[str] = mapped_column(String(60))
    notification_sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    candidate: Mapped[Candidate] = relationship(back_populates="final_decisions")


# ---------------------------------------------------------------------------
# ThresholdOverrideRequest
# ---------------------------------------------------------------------------

class ThresholdOverrideRequest(TimestampMixin, Base):
    __tablename__ = "threshold_override_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    interview_session_id: Mapped[int] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True)
    round_definition_id: Mapped[int] = mapped_column(ForeignKey("round_definitions.id", ondelete="CASCADE"), index=True)
    ta_justification: Mapped[str] = mapped_column(Text)
    actual_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    pass_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[OverrideStatus] = mapped_column(
        SQLEnum(OverrideStatus, native_enum=False),
        default=OverrideStatus.PENDING,
        index=True,
    )
    requested_by_name: Mapped[str] = mapped_column(String(200))
    requested_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    candidate: Mapped[Candidate] = relationship(back_populates="override_requests")


# ---------------------------------------------------------------------------
# AuditLog
# ---------------------------------------------------------------------------

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    action: Mapped[AuditAction] = mapped_column(SQLEnum(AuditAction, native_enum=False), index=True)
    actor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(60), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


# ---------------------------------------------------------------------------
# Notification
# ---------------------------------------------------------------------------

class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), nullable=True, index=True)
    interview_session_id: Mapped[int | None] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    event: Mapped[NotificationEvent] = mapped_column(SQLEnum(NotificationEvent, native_enum=False), index=True)
    recipient_email: Mapped[str] = mapped_column(String(255))
    recipient_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)

    candidate: Mapped[Candidate | None] = relationship(back_populates="notifications")
