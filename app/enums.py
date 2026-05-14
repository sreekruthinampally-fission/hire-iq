from __future__ import annotations

from enum import StrEnum


class JobStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    ON_HOLD = "on_hold"
    CLOSED = "closed"


class CandidateStatus(StrEnum):
    NEW = "new"
    SCREENING = "screening"
    INTERVIEWING = "interviewing"
    FINAL_REVIEW = "final_review"
    OFFERED = "offered"
    REJECTED = "rejected"
    HIRED = "hired"
    DATA_PURGED = "data_purged"


class DocumentKind(StrEnum):
    JD = "jd"
    JOB_ATTACHMENT = "job_attachment"
    RESUME = "resume"
    TRANSCRIPT = "transcript"
    OTHER = "other"


class UserRole(StrEnum):
    ADMIN = "admin"
    TA = "ta"
    INTERVIEWER = "interviewer"
    HIRING_MANAGER = "hiring_manager"


class RoleFamily(StrEnum):
    ARCHITECT = "architect"
    PYTHON = "python"
    GENERIC = "generic"


class StageType(StrEnum):
    SCREENING = "screening"
    INTERVIEW = "interview"


class SessionStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    FEEDBACK_PENDING = "feedback_pending"
    COMPLETED = "completed"


class FeedbackStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"


class ScoreType(StrEnum):
    RESUME_MATCH = "resume_match"
    INTERVIEW_ROUND = "interview_round"
    FINAL = "final"


class ResumeParseStatus(StrEnum):
    PARSED = "parsed"
    IMAGE_ONLY = "image_only"
    NEEDS_SUPPORTED_FORMAT = "needs_supported_format"
    FAILED = "failed"


class JDVersionStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    PUBLISHED = "published"


class JDApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class QuestionCategory(StrEnum):
    TECHNICAL = "technical"
    SCENARIO_BASED = "scenario_based"
    RESUME_PROJECT_BASED = "resume_project_based"
    BEHAVIOURAL = "behavioural"


class DecisionOutcome(StrEnum):
    HIRE = "hire"
    NO_HIRE = "no_hire"
    HOLD = "hold"


class OverrideStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class NotificationEvent(StrEnum):
    APPLICATION_RECEIVED = "application_received"
    SHORTLISTED = "shortlisted"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    OUTCOME_COMMUNICATED = "outcome_communicated"
    FEEDBACK_REMINDER = "feedback_reminder"
    FEEDBACK_ESCALATION = "feedback_escalation"
    FEEDBACK_COMPLIANCE_ALERT = "feedback_compliance_alert"


class AuditAction(StrEnum):
    CANDIDATE_CREATED = "candidate_created"
    CANDIDATE_ADVANCED = "candidate_advanced"
    CANDIDATE_REJECTED = "candidate_rejected"
    CANDIDATE_HELD = "candidate_held"
    ANSWER_CAPTURED = "answer_captured"
    SESSION_STARTED = "session_started"
    SESSION_COMPLETED = "session_completed"
    THRESHOLD_EVALUATED = "threshold_evaluated"
    THRESHOLD_OVERRIDE_REQUESTED = "threshold_override_requested"
    THRESHOLD_OVERRIDE_APPROVED = "threshold_override_approved"
    THRESHOLD_OVERRIDE_REJECTED = "threshold_override_rejected"
    FINAL_DECISION_RECORDED = "final_decision_recorded"
    JD_PUBLISHED = "jd_published"
    GDPR_PURGE = "gdpr_purge"
    GDPR_EXPORT = "gdpr_export"
    USER_CREATED = "user_created"
    USER_DEACTIVATED = "user_deactivated"
    PROMPT_CONFIG_UPDATED = "prompt_config_updated"
    HM_DECISION_GRANT_CHANGED = "hm_decision_grant_changed"
