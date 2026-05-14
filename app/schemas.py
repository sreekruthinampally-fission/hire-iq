from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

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


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Organisation
# ---------------------------------------------------------------------------

class OrganisationRead(ORMModel):
    id: int
    name: str
    logo_url: str | None
    primary_colour: str | None
    hm_decision_recording_enabled: bool
    data_retention_days: int
    default_notification_from_email: str | None
    sla_feedback_hours: int
    created_at: datetime
    updated_at: datetime


class OrganisationUpdate(BaseModel):
    name: str | None = None
    logo_url: str | None = None
    primary_colour: str | None = None
    hm_decision_recording_enabled: bool | None = None
    data_retention_days: int | None = None
    default_notification_from_email: str | None = None
    sla_feedback_hours: int | None = None


# ---------------------------------------------------------------------------
# User
# ---------------------------------------------------------------------------

class UserCreate(BaseModel):
    email: str
    full_name: str
    role: UserRole
    domain_tags: list[str] = Field(default_factory=list)
    hm_decision_recording_granted: bool = False


class UserRead(ORMModel):
    id: int
    email: str
    full_name: str
    role: UserRole
    domain_tags: list[str] = Field(default_factory=list)
    is_active: bool
    hm_decision_recording_granted: bool
    deactivated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = None
    role: UserRole | None = None
    domain_tags: list[str] | None = None
    hm_decision_recording_granted: bool | None = None


# ---------------------------------------------------------------------------
# PromptConfiguration
# ---------------------------------------------------------------------------

class PromptConfigCreate(BaseModel):
    feature_name: str
    instruction_layer: str


class PromptConfigRead(ORMModel):
    id: int
    feature_name: str
    version: str
    instruction_layer: str
    is_active: bool
    created_by: str | None
    activated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PromptConfigTestRequest(BaseModel):
    sample_inputs: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# RejectionReasonCode
# ---------------------------------------------------------------------------

class RejectionReasonCodeCreate(BaseModel):
    code: str
    label: str


class RejectionReasonCodeRead(ORMModel):
    id: int
    code: str
    label: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# JobTemplate
# ---------------------------------------------------------------------------

class JobTemplateRead(ORMModel):
    id: int
    name: str
    role_family: RoleFamily
    domain_tags: list[str] = Field(default_factory=list)
    title_snapshot: str
    jd_summary: str | None
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    round_configurations: list[dict[str, Any]] = Field(default_factory=list)
    feedback_schema_snapshots: list[dict[str, Any]] = Field(default_factory=list)
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class SaveJobTemplateRequest(BaseModel):
    name: str


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------

class JobCreate(BaseModel):
    title: str
    department: str | None = None
    location: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    hiring_manager: str | None = None
    status: JobStatus = JobStatus.DRAFT
    description: str | None = None
    jd_text: str | None = None
    domain_tags: list[str] = Field(default_factory=list)


class JobUpdate(BaseModel):
    title: str | None = None
    department: str | None = None
    location: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    hiring_manager: str | None = None
    status: JobStatus | None = None
    description: str | None = None
    domain_tags: list[str] | None = None


class JobKeywordRead(ORMModel):
    id: int
    keyword: str
    weight: float
    source: str


class DocumentRead(ORMModel):
    id: int
    kind: DocumentKind
    original_name: str
    stored_path: str
    content_type: str | None
    size_bytes: int
    extracted_text: str | None
    created_at: datetime


class FeedbackTemplateSummaryRead(ORMModel):
    id: int
    job_id: int | None
    round_definition_id: int | None
    name: str
    created_at: datetime


class RoundDefinitionRead(ORMModel):
    id: int
    name: str
    code: str
    stage_type: StageType
    sequence: int
    duration_minutes: int
    objective: str | None
    pass_threshold: float | None = None
    rubric: list[dict[str, Any]] = Field(default_factory=list)
    agent_name: str | None
    blind_feedback_mode: bool
    feedback_templates: list[FeedbackTemplateSummaryRead] = Field(default_factory=list)


class PipelineTemplateRead(ORMModel):
    id: int
    job_id: int | None
    name: str
    role_family: RoleFamily
    description: str | None
    is_default: bool
    rounds: list[RoundDefinitionRead] = Field(default_factory=list)


class JobRead(ORMModel):
    id: int
    title: str
    department: str | None
    location: str | None
    employment_type: str | None
    experience_level: str | None
    hiring_manager: str | None
    status: JobStatus
    description: str | None
    jd_text: str | None
    domain_tags: list[str] = Field(default_factory=list)
    keywords: list[JobKeywordRead] = Field(default_factory=list)
    documents: list[DocumentRead] = Field(default_factory=list)
    pipeline_template: PipelineTemplateRead | None = None
    created_at: datetime
    updated_at: datetime


class JobSearchHitRead(BaseModel):
    score: float | None = None
    job: JobRead


class JobSearchResultRead(BaseModel):
    query: str | None = None
    total: int
    hits: list[JobSearchHitRead] = Field(default_factory=list)


class JDApprovalRead(ORMModel):
    id: int
    reviewer_name: str
    reviewer_email: str | None
    decision: JDApprovalDecision
    comments: str | None
    created_at: datetime
    updated_at: datetime


class JDVersionRead(ORMModel):
    id: int
    job_id: int
    version_number: int
    source: str
    status: JDVersionStatus
    title_snapshot: str
    summary: str | None
    full_text: str
    skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    preferred_qualifications: list[str] = Field(default_factory=list)
    builder_inputs: dict[str, Any] = Field(default_factory=dict)
    notes: str | None
    rejection_reason: str | None
    submitted_by: str | None
    submitter_email: str | None
    submitted_at: datetime | None
    approved_by: str | None
    approver_email: str | None
    approved_at: datetime | None
    published_by: str | None
    published_at: datetime | None
    approval_records: list[JDApprovalRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class JDVersionCreate(BaseModel):
    title_snapshot: str | None = None
    summary: str | None = None
    full_text: str | None = None
    skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    preferred_qualifications: list[str] = Field(default_factory=list)
    notes: str | None = None
    source: str = "manual"


class JDBuilderRequest(BaseModel):
    title: str | None = None
    role_family: RoleFamily | None = None
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    responsibilities_focus: list[str] = Field(default_factory=list)
    additional_context: str | None = None
    notes: str | None = None


class JDAIGenerateRequest(BaseModel):
    required_skills: list[str] = Field(default_factory=list)
    experience_level: str | None = None
    tone: str = "professional"
    extra_context: str | None = None


class JDPreCreateAssistRequest(BaseModel):
    title: str
    department: str | None = None
    location: str | None = None
    experience_level: str | None = None
    required_skills: list[str] = Field(default_factory=list)
    tone: str = "professional"
    extra_context: str | None = None


class JDPreCreateAssistRead(BaseModel):
    summary: str | None = None
    full_text: str
    skills: list[str] = Field(default_factory=list)
    source: str


class JDVersionSubmitRequest(BaseModel):
    submitted_by: str | None = None
    submitter_email: str | None = None
    notes: str | None = None


class JDVersionDecisionRequest(BaseModel):
    reviewer_name: str | None = None
    reviewer_email: str | None = None
    comments: str | None = None


class JDVersionPublishRequest(BaseModel):
    publisher_name: str | None = None


class JDVersionRevertRequest(BaseModel):
    version_number: int
    reason: str | None = None


# ---------------------------------------------------------------------------
# Candidate
# ---------------------------------------------------------------------------

class CandidateCreate(BaseModel):
    job_id: int
    full_name: str
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    status: CandidateStatus = CandidateStatus.NEW
    notice_period: str | None = None
    availability_date: datetime | None = None
    expected_compensation: str | None = None
    location_preference: str | None = None


class CandidatePortalApply(BaseModel):
    """Public-facing application portal payload."""
    job_id: int
    full_name: str
    email: str
    phone: str | None = None
    linkedin_url: str | None = None
    notice_period: str | None = None
    availability_date: datetime | None = None
    expected_compensation: str | None = None
    location_preference: str | None = None
    consent_recording: bool = False
    consent_ai_analysis: bool = False
    consent_answer_capture: bool = False


class DuplicateCandidateRead(BaseModel):
    candidate_id: int
    job_id: int
    job_title: str
    full_name: str
    email: str | None
    status: CandidateStatus
    match_type: str
    created_at: datetime


class DuplicateCheckResult(BaseModel):
    has_duplicates: bool
    duplicates: list[DuplicateCandidateRead] = Field(default_factory=list)


class ResumeProfileRead(ORMModel):
    id: int
    candidate_id: int
    document_id: int
    parser_name: str
    parse_status: ResumeParseStatus
    parsed_name: str | None
    parsed_email: str | None
    parsed_phone: str | None
    headline: str | None
    location: str | None
    summary: str | None
    skills: list[str] = Field(default_factory=list)
    years_of_experience: float | None
    education: list[str] = Field(default_factory=list)
    recent_titles: list[str] = Field(default_factory=list)
    recent_companies: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    parse_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ScorecardRead(ORMModel):
    id: int
    job_id: int
    interview_session_id: int | None
    score_type: ScoreType
    overall_score: float
    breakdown: dict[str, Any] = Field(default_factory=dict)
    rationale: str | None
    created_at: datetime


class InterviewSessionSummaryRead(ORMModel):
    id: int
    round_definition_id: int
    status: SessionStatus
    scheduled_at: datetime | None
    score: float | None
    created_at: datetime


class CandidateRead(ORMModel):
    id: int
    job_id: int
    full_name: str
    email: str | None
    phone: str | None
    linkedin_url: str | None
    status: CandidateStatus
    resume_summary: str | None
    skills: list[str] = Field(default_factory=list)
    years_of_experience: float | None
    total_match_score: float | None
    notice_period: str | None
    availability_date: datetime | None
    expected_compensation: str | None
    location_preference: str | None
    is_on_hold: bool
    applied_via_portal: bool
    consent_recording: bool
    consent_ai_analysis: bool
    consent_answer_capture: bool
    consent_given_at: datetime | None
    latest_resume_profile: ResumeProfileRead | None = None
    documents: list[DocumentRead] = Field(default_factory=list)
    interview_sessions: list[InterviewSessionSummaryRead] = Field(default_factory=list)
    scorecards: list[ScorecardRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CandidateSearchHitRead(BaseModel):
    score: float | None = None
    candidate: CandidateRead


class CandidateSearchResultRead(BaseModel):
    query: str | None = None
    total: int
    hits: list[CandidateSearchHitRead] = Field(default_factory=list)


class ResumeUploadResult(BaseModel):
    candidate: CandidateRead
    resume_profile: ResumeProfileRead | None = None
    parsed_profile: dict[str, Any] = Field(default_factory=dict)
    latest_scorecard: ScorecardRead | None = None
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

class PipelineSeedRequest(BaseModel):
    role_family: RoleFamily = RoleFamily.GENERIC
    overwrite: bool = False
    name: str | None = None


class DefaultTemplateSeedRequest(BaseModel):
    role_families: list[RoleFamily] = Field(
        default_factory=lambda: [RoleFamily.ARCHITECT, RoleFamily.PYTHON]
    )
    overwrite: bool = False


class QuestionGenerationRequest(BaseModel):
    force: bool = False


class PipelineBootstrapRequest(BaseModel):
    generate_questions: bool = True
    force_regenerate_questions: bool = False


class InterviewSessionStatusUpdate(BaseModel):
    status: SessionStatus | None = None
    scheduled_at: datetime | None = None
    agent_notes: str | None = None
    interviewer_name: str | None = None
    interviewer_email: str | None = None


class InterviewAgentBriefRequest(BaseModel):
    refresh_questions: bool = False


class QuestionItemRead(ORMModel):
    id: int
    sequence: int
    question: str
    expected_signal: str | None
    source_context: str | None
    category: QuestionCategory | None
    answer: str | None
    answered_at: datetime | None
    is_skipped: bool
    is_replaced: bool
    is_interviewer_added: bool
    follow_ups: list[str] = Field(default_factory=list)


class GeneratedQuestionRead(BaseModel):
    sequence: int
    question: str
    expected_signal: str | None
    source_context: str | None
    category: QuestionCategory | None = None


class AnswerCaptureRequest(BaseModel):
    answer: str = Field(max_length=500)


class FollowUpRequest(BaseModel):
    question_id: int
    answer_context: str = Field(max_length=500)


class FollowUpRead(BaseModel):
    question_id: int
    follow_up_questions: list[str] = Field(default_factory=list)


class QuestionOverrideRequest(BaseModel):
    replacement_question: str | None = None
    skip: bool = False


class QALogEntryRead(BaseModel):
    question_id: int
    sequence: int
    question: str
    category: QuestionCategory | None
    source_context: str | None
    answer: str | None
    answered_at: datetime | None
    is_skipped: bool
    is_replaced: bool
    is_interviewer_added: bool
    follow_ups: list[str] = Field(default_factory=list)


class QALogRead(BaseModel):
    session_id: int
    round_name: str
    stage_type: StageType
    entries: list[QALogEntryRead] = Field(default_factory=list)
    total_questions: int
    answered_count: int
    skipped_count: int


class TranscriptUpsert(BaseModel):
    raw_text: str = Field(min_length=1)


class TranscriptRead(ORMModel):
    id: int
    interview_session_id: int
    raw_text: str
    parsed_summary: str | None
    highlights: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    quality_score: float | None
    low_quality_flagged: bool
    created_at: datetime
    updated_at: datetime


class FeedbackResponseSummaryRead(ORMModel):
    id: int
    template_id: int
    reviewer_name: str
    reviewer_email: str | None
    status: FeedbackStatus
    overall_score: float | None
    recommendation: str | None
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FeedbackGateRead(BaseModel):
    template_id: int | None = None
    template_name: str | None = None
    required_submissions: int = 0
    submitted_submissions: int = 0
    pending_submissions: int = 0
    aggregate_score: float | None = None
    pass_threshold: float | None = None
    meets_threshold: bool | None = None
    can_advance: bool = False
    status: str
    notes: list[str] = Field(default_factory=list)


class InterviewSessionRead(ORMModel):
    id: int
    candidate_id: int
    round_definition_id: int
    status: SessionStatus
    scheduled_at: datetime | None
    ended_at: datetime | None
    transcript_summary: str | None
    agent_notes: str | None
    score: float | None
    feedback_deadline_at: datetime | None
    interviewer_name: str | None
    interviewer_email: str | None
    round_definition: RoundDefinitionRead | None = None
    question_items: list[QuestionItemRead] = Field(default_factory=list)
    transcript: TranscriptRead | None = None
    feedback_responses: list[FeedbackResponseSummaryRead] = Field(default_factory=list)
    feedback_gate: FeedbackGateRead | None = None
    scorecards: list[ScorecardRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PipelineRoundProgressRead(BaseModel):
    session_id: int | None = None
    round_definition_id: int
    name: str
    code: str
    sequence: int
    stage_type: StageType
    agent_name: str | None = None
    objective: str | None = None
    pass_threshold: float | None = None
    blind_feedback_mode: bool = False
    status: str
    scheduled_at: datetime | None = None
    score: float | None = None
    question_count: int = 0
    transcript_ready: bool = False
    session_exists: bool = False
    rubric: list[dict[str, Any]] = Field(default_factory=list)
    feedback_templates: list[FeedbackTemplateSummaryRead] = Field(default_factory=list)
    feedback_gate: FeedbackGateRead | None = None


class CandidatePipelineRead(BaseModel):
    candidate_id: int
    candidate_name: str
    candidate_status: CandidateStatus
    is_on_hold: bool
    job_id: int
    job_title: str
    pipeline_template_id: int
    pipeline_name: str
    role_family: RoleFamily
    total_rounds: int
    completed_rounds: int
    ready_rounds: int
    in_progress_rounds: int
    current_round: PipelineRoundProgressRead | None = None
    next_round: PipelineRoundProgressRead | None = None
    rounds: list[PipelineRoundProgressRead] = Field(default_factory=list)


class InterviewAgentBriefRead(BaseModel):
    session_id: int
    candidate_id: int
    candidate_name: str
    job_title: str
    round_name: str
    round_code: str
    stage_type: StageType
    agent_name: str | None
    duration_minutes: int
    objective: str | None
    focus_areas: list[str] = Field(default_factory=list)
    candidate_snapshot: dict[str, Any] = Field(default_factory=dict)
    jd_snapshot: dict[str, Any] = Field(default_factory=dict)
    scoring_dimensions: list[str] = Field(default_factory=list)
    suggested_questions: list[GeneratedQuestionRead] = Field(default_factory=list)
    interviewer_prompt: str
    completion_checklist: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------

class FeedbackTemplateCreate(BaseModel):
    job_id: int | None = None
    round_definition_id: int | None = None
    name: str
    guidance: str | None = None
    sections: list[dict[str, Any]] = Field(default_factory=list)


class FeedbackTemplateRead(ORMModel):
    id: int
    job_id: int | None
    round_definition_id: int | None
    name: str
    guidance: str | None
    sections: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class FeedbackResponseCreate(BaseModel):
    template_id: int
    candidate_id: int
    interview_session_id: int | None = None
    reviewer_name: str | None = None
    reviewer_email: str | None = None
    status: FeedbackStatus = FeedbackStatus.DRAFT
    overall_score: float | None = None
    strengths: str | None = None
    concerns: str | None = None
    recommendation: str | None = None
    answers: dict[str, Any] = Field(default_factory=dict)


class FeedbackResponseRead(ORMModel):
    id: int
    template_id: int
    candidate_id: int
    interview_session_id: int | None
    reviewer_name: str
    reviewer_email: str | None
    status: FeedbackStatus
    overall_score: float | None
    strengths: str | None
    concerns: str | None
    recommendation: str | None
    answers: dict[str, Any] = Field(default_factory=dict)
    transcript_insights: str | None
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FeedbackDeadlineStatusRead(BaseModel):
    session_id: int
    feedback_deadline_at: datetime | None
    hours_since_ended: float | None
    is_overdue: bool
    pending_reviewer_emails: list[str] = Field(default_factory=list)
    notifications_sent: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Final Decision
# ---------------------------------------------------------------------------

class FinalDecisionCreate(BaseModel):
    outcome: DecisionOutcome
    justification: str = Field(min_length=50)
    rejection_reason_code: str | None = None
    rejection_private_note: str | None = None


class FinalDecisionRead(ORMModel):
    id: int
    candidate_id: int
    job_id: int
    outcome: DecisionOutcome
    justification: str
    rejection_reason_code: str | None
    rejection_private_note: str | None
    recorded_by_name: str
    recorded_by_email: str | None
    recorded_by_role: str
    notification_sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Threshold Override
# ---------------------------------------------------------------------------

class OverrideRequestCreate(BaseModel):
    interview_session_id: int
    ta_justification: str = Field(min_length=100)


class OverrideRequestRead(ORMModel):
    id: int
    candidate_id: int
    interview_session_id: int
    round_definition_id: int
    ta_justification: str
    actual_score: float | None
    pass_threshold: float | None
    status: OverrideStatus
    requested_by_name: str
    requested_by_email: str | None
    admin_note: str | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class OverrideReviewRequest(BaseModel):
    approve: bool
    admin_note: str = Field(min_length=10)


# ---------------------------------------------------------------------------
# Audit Log
# ---------------------------------------------------------------------------

class AuditLogRead(BaseModel):
    id: int
    timestamp: datetime
    action: AuditAction
    actor_name: str | None
    actor_email: str | None
    actor_role: str | None
    entity_type: str | None
    entity_id: int | None
    change_summary: str | None
    extra: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

class NotificationRead(ORMModel):
    id: int
    candidate_id: int | None
    interview_session_id: int | None
    event: NotificationEvent
    recipient_email: str
    recipient_name: str | None
    subject: str
    body: str
    sent_at: datetime | None
    is_sent: bool
    error_message: str | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------

class AnalyticsSummaryRead(BaseModel):
    total_jobs: int
    total_candidates: int
    total_sessions: int
    avg_match_score: float | None
    hired_count: int
    rejected_count: int
    on_hold_count: int
    stage_distribution: dict[str, int] = Field(default_factory=dict)
    per_round_pass_rates: list[dict[str, Any]] = Field(default_factory=list)
    feedback_sla_compliance_rate: float | None
    avg_sessions_per_candidate: float | None


class SearchStatusRead(BaseModel):
    enabled: bool
    configured: bool
    available: bool
    indices: dict[str, str] = Field(default_factory=dict)


class SearchReindexResultRead(BaseModel):
    scope: str
    jobs_indexed: int = 0
    candidates_indexed: int = 0


# ---------------------------------------------------------------------------
# Pipeline Blueprints
# ---------------------------------------------------------------------------

class PipelineRoundBlueprintRead(BaseModel):
    code: str
    name: str
    stage_type: StageType
    sequence: int
    duration_minutes: int
    objective: str
    agent_name: str
    pass_threshold: float | None = None
    rubric: list[dict[str, Any]] = Field(default_factory=list)


class PipelineBlueprintRead(BaseModel):
    role_family: RoleFamily
    name: str
    description: str
    rounds: list[PipelineRoundBlueprintRead] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Kanban
# ---------------------------------------------------------------------------

class KanbanCandidateCard(BaseModel):
    candidate_id: int
    full_name: str
    email: str | None
    status: CandidateStatus
    is_on_hold: bool
    total_match_score: float | None
    current_round_name: str | None
    current_round_status: str | None
    can_advance: bool
    applied_via_portal: bool
    created_at: datetime


class KanbanColumnRead(BaseModel):
    stage: str
    label: str
    count: int
    candidates: list[KanbanCandidateCard] = Field(default_factory=list)


class KanbanBoardRead(BaseModel):
    job_id: int
    job_title: str
    columns: list[KanbanColumnRead] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# GDPR
# ---------------------------------------------------------------------------

class GDPRExportRead(BaseModel):
    candidate_id: int
    exported_at: datetime
    data: dict[str, Any] = Field(default_factory=dict)


class GDPRPurgeResult(BaseModel):
    candidate_id: int
    purged_at: datetime
    fields_nullified: list[str] = Field(default_factory=list)
    status: str
