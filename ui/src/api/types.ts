export interface Job {
  id: number; title: string; department?: string; location?: string;
  employment_type?: string; experience_level?: string; hiring_manager?: string;
  status: string; description?: string; jd_text?: string; domain_tags: string[];
  keywords: { id: number; keyword: string; weight: number }[];
  pipeline_template?: PipelineTemplate; created_at: string; updated_at: string;
}
export interface PipelineTemplate {
  id: number; name: string; role_family: string; rounds: RoundDefinition[];
}
export interface RoundDefinition {
  id: number; name: string; code: string; stage_type: string; sequence: number;
  duration_minutes: number; objective?: string; pass_threshold?: number;
  blind_feedback_mode: boolean; agent_name?: string;
  feedback_templates: { id: number; name: string }[];
}
export interface Candidate {
  id: number; job_id: number; full_name: string; email?: string; phone?: string;
  status: string; resume_summary?: string; skills: string[]; years_of_experience?: number;
  total_match_score?: number; is_on_hold: boolean; applied_via_portal: boolean;
  latest_resume_profile?: ResumeProfile; interview_sessions: SessionSummary[];
  scorecards: Scorecard[]; created_at: string; updated_at: string;
}
export interface ResumeProfile {
  id: number; parse_status: string; headline?: string; skills: string[];
  years_of_experience?: number; education: string[]; recent_titles: string[];
  recent_companies: string[]; warnings: string[];
}
export interface SessionSummary {
  id: number; round_definition_id: number; status: string;
  scheduled_at?: string; score?: number; created_at: string;
}
export interface InterviewSession {
  id: number; candidate_id: number; round_definition_id: number; status: string;
  scheduled_at?: string; ended_at?: string; score?: number;
  interviewer_name?: string; interviewer_email?: string;
  agent_notes?: string; transcript_summary?: string; feedback_deadline_at?: string;
  round_definition?: RoundDefinition; question_items: QuestionItem[];
  transcript?: Transcript; feedback_responses: FeedbackResponse[];
  feedback_gate?: FeedbackGate; scorecards: Scorecard[];
  created_at: string; updated_at: string;
}
export interface QuestionItem {
  id: number; sequence: number; question: string; expected_signal?: string;
  source_context?: string; category?: string; answer?: string; answered_at?: string;
  is_skipped: boolean; is_replaced: boolean; is_interviewer_added: boolean;
  follow_ups: string[];
}
export interface Transcript {
  id: number; raw_text: string; parsed_summary?: string;
  highlights: string[]; risk_flags: string[];
  quality_score?: number; low_quality_flagged: boolean;
}
export interface FeedbackGate {
  template_id?: number; template_name?: string; required_submissions: number;
  submitted_submissions: number; aggregate_score?: number; pass_threshold?: number;
  meets_threshold?: boolean; can_advance: boolean; status: string; notes: string[];
}
export interface FeedbackTemplateSection {
  key: string; label: string; type: 'rating' | 'text' | 'recommendation' | 'private_notes';
  required: boolean; weight?: number; scale_min?: number; scale_max?: number;
}
export interface FeedbackTemplate {
  id: number; job_id?: number; round_definition_id?: number; name: string;
  guidance?: string; sections: FeedbackTemplateSection[];
  created_at: string; updated_at: string;
}
export interface FeedbackResponse {
  id: number; template_id: number; candidate_id: number;
  interview_session_id?: number; reviewer_name: string; reviewer_email?: string;
  status: string; overall_score?: number; strengths?: string; concerns?: string;
  recommendation?: string; answers: Record<string, unknown>; transcript_insights?: string;
  submitted_at?: string; created_at: string; updated_at: string;
}
export interface Scorecard {
  id: number; job_id: number; interview_session_id?: number;
  score_type: string; overall_score: number; rationale?: string;
  breakdown: Record<string, unknown>; created_at: string;
}
export interface JDVersion {
  id: number; job_id: number; version_number: number; status: string; source?: string;
  title_snapshot: string; summary?: string; full_text: string;
  skills: string[]; responsibilities: string[]; requirements: string[];
  submitted_by?: string; approved_by?: string; published_by?: string;
  published_at?: string; created_at: string; updated_at: string;
}
export interface PipelineOverview {
  candidate_id: number; candidate_name: string; candidate_status: string;
  is_on_hold: boolean; job_id: number; job_title: string;
  total_rounds: number; completed_rounds: number;
  current_round?: RoundProgress; rounds: RoundProgress[];
}
export interface RoundProgress {
  session_id?: number; round_definition_id: number; name: string; code: string;
  sequence: number; stage_type: string; status: string; score?: number;
  scheduled_at?: string; question_count: number; transcript_ready: boolean;
  can_advance?: boolean; feedback_gate?: FeedbackGate;
}
export interface KanbanBoard {
  job_id: number; job_title: string;
  columns: { stage: string; label: string; count: number; candidates: KanbanCard[] }[];
}
export interface KanbanCard {
  candidate_id: number; full_name: string; email?: string; status: string;
  is_on_hold: boolean; total_match_score?: number; current_round_name?: string;
  current_round_status?: string; can_advance: boolean; created_at: string;
}
export interface AnalyticsSummary {
  total_jobs: number; total_candidates: number; total_sessions: number;
  avg_match_score?: number; hired_count: number; rejected_count: number;
  on_hold_count: number; stage_distribution: Record<string, number>;
  per_round_pass_rates: { round: string; pass_rate: number }[];
  feedback_sla_compliance_rate?: number; avg_sessions_per_candidate?: number;
}
export interface User {
  id: number; email: string; full_name: string; role: string;
  is_active: boolean; hm_decision_recording_granted: boolean;
  deactivated_at?: string; created_at: string;
}
export interface AuditLog {
  id: number; timestamp: string; action: string; actor_name?: string;
  actor_email?: string; actor_role?: string; entity_type?: string;
  entity_id?: number; change_summary?: string;
}
