# Hire IQ API

Backend-first V1 scaffold for a hiring workflow platform covering:

- Job creation with JD text and attachment handling
- AI-assisted JD generation from title and skills
- JD versioning, approval, and publish workflow
- JD keyword extraction
- Candidate creation linked to jobs
- Resume upload with structured parsing
- Resume profile history and re-parse support
- Resume-to-JD scoring
- Role-based interview pipeline templates
- Interview session creation and question generation
- Transcript parsing, transcript scoring, and feedback-gated round completion
- Configurable weighted feedback forms with draft and submitted responses

## Stack

- Python 3.11
- FastAPI
- SQLAlchemy
- PostgreSQL as the source-of-truth database
- Elasticsearch for full-text and filtered search

## Quick Start

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Start PostgreSQL and Elasticsearch locally with Docker:

```bash
docker compose up -d
```

Set database and search configuration before starting the API:

```powershell
$env:DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/hire_iq"
$env:ELASTICSEARCH_ENABLED="true"
$env:ELASTICSEARCH_URL="http://localhost:9200"
```

To enable LLM-backed JD generation, interview questions, resume parsing, and transcript analysis, set these environment variables before starting the API.

```powershell
$env:LLM_API_KEY="your-provider-key"
$env:LLM_BASE_URL="https://api.groq.com/openai/v1"
$env:LLM_MODEL="llama-3.1-8b-instant"
```

Notes:

- The backend expects an OpenAI-compatible chat endpoint, which matches Groq and FloTorch.
- PostgreSQL is now the default database target. The old SQLite default has been removed from the runtime config.
- Elasticsearch is optional at runtime unless `ELASTICSEARCH_ENABLED=true`. When enabled, the app creates `hire_iq_jobs` and `hire_iq_candidates` indices automatically at startup.
- The app also accepts `OPENAI_API_KEY`, `OPENAI_BASE_URL`, and `OPENAI_MODEL`. If you only set `OPENAI_API_KEY`, the base URL defaults to `https://api.openai.com/v1`.
- The app also accepts `GROQ_API_KEY`, `GROQ_BASE_URL`, and `GROQ_MODEL` directly if you prefer provider-specific env names.
- `ANTHROPIC_API_KEY` is still supported for the older JD-only path, but the shared recruiter/interview generation flow uses `LLM_*`.
- For Groq, use `https://api.groq.com/openai/v1` as the base URL.
- If your FloTorch workspace exposes a different gateway path, point `LLM_BASE_URL` at the OpenAI-compatible prefix so the app can call `.../chat/completions`.
- Interview question generation is now role-aware: fresher engineering rounds bias toward DSA and fundamentals, mid-level engineering rounds blend DSA with live system design, and architect rounds prioritize architecture scenarios and live design trade-offs.

API docs will be available at:

- `http://127.0.0.1:8000/docs`

## Access Control

All non-health API routes require request headers that identify the acting user:

- `X-User-Role`: one of `admin`, `ta`, `interviewer`, or `hiring_manager`
- `X-User-Name`: optional display name used for audit fields
- `X-User-Email`: optional email used for audit fields

Write access is role-gated. For example, job and pipeline setup is limited to recruiting/admin roles, while interview transcript and feedback actions are available to interviewer roles.

## Upload Rules

- Resume uploads accept `.pdf`, `.docx`, and `.txt` up to 5 MB.
- Job attachments accept `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, and `.json` up to 10 MB.

## Current Capabilities

### Jobs

- `POST /api/v1/jobs`
- `GET /api/v1/jobs`
- `GET /api/v1/jobs/search`
- `GET /api/v1/jobs/{job_id}`
- `POST /api/v1/jobs/{job_id}/keywords/extract`
- `POST /api/v1/jobs/{job_id}/attachments`
- `POST /api/v1/jobs/{job_id}/pipeline-template/default`
- `GET /api/v1/jobs/{job_id}/jd-versions`
- `GET /api/v1/jobs/{job_id}/jd-versions/{version_id}`
- `POST /api/v1/jobs/{job_id}/jd-versions`
- `POST /api/v1/jobs/{job_id}/jd-versions/generate`
- `POST /api/v1/jobs/{job_id}/jd-versions/generate-ai`
- `POST /api/v1/jobs/{job_id}/jd-versions/{version_id}/submit`
- `POST /api/v1/jobs/{job_id}/jd-versions/{version_id}/approve`
- `POST /api/v1/jobs/{job_id}/jd-versions/{version_id}/reject`
- `POST /api/v1/jobs/{job_id}/jd-versions/{version_id}/publish`

### Candidates

- `POST /api/v1/candidates`
- `GET /api/v1/candidates`
- `GET /api/v1/candidates/search`
- `GET /api/v1/candidates/{candidate_id}`
- `GET /api/v1/candidates/{candidate_id}/pipeline`
- `POST /api/v1/candidates/{candidate_id}/pipeline/bootstrap`
- `POST /api/v1/candidates/{candidate_id}/resume`
- `POST /api/v1/candidates/{candidate_id}/resume/reparse`
- `GET /api/v1/candidates/{candidate_id}/resume-profiles`
- `GET /api/v1/candidates/{candidate_id}/resume-profiles/latest`
- `POST /api/v1/candidates/{candidate_id}/score`
- `POST /api/v1/candidates/{candidate_id}/sessions`

### Pipelines and Interviews

- `GET /api/v1/pipelines/default-blueprints`
- `GET /api/v1/pipelines/templates`
- `GET /api/v1/pipelines/templates/{template_id}`
- `POST /api/v1/pipelines/templates/defaults/seed`
- `GET /api/v1/candidates/sessions/{session_id}`
- `GET /api/v1/candidates/sessions/{session_id}/questions`
- `POST /api/v1/candidates/sessions/{session_id}/status`
- `POST /api/v1/candidates/sessions/{session_id}/questions/generate`
- `POST /api/v1/candidates/sessions/{session_id}/agent-brief`
- `POST /api/v1/candidates/sessions/{session_id}/transcript`
- `POST /api/v1/candidates/sessions/{session_id}/score-from-transcript`

### Feedback

- `POST /api/v1/feedback/templates`
- `GET /api/v1/feedback/templates`
- `POST /api/v1/feedback/responses`
- `GET /api/v1/feedback/responses/{response_id}`

### Search Admin

- `GET /api/v1/admin/search/status`
- `POST /api/v1/admin/search/reindex`

### Public Portal

- `GET /api/v1/portal/jobs`
- `GET /api/v1/portal/jobs/search`
- `GET /api/v1/portal/jobs/{job_id}/disclosure`
- `POST /api/v1/portal/apply`

## JD Workflow

1. Create a job with title and metadata.
2. Generate a JD draft using `POST /api/v1/jobs/{job_id}/jd-versions/generate` with required skills and optional preferred skills.
3. Review and edit drafts with `POST /api/v1/jobs/{job_id}/jd-versions`.
4. Submit a version for approval.
5. Approve or reject it with audit records.
6. Publish the approved version to make it the live job JD and refresh job keywords.

## Candidate Workflow

1. Create a candidate linked to a job.
2. Upload a resume through `POST /api/v1/candidates/{candidate_id}/resume`.
3. Review the structured parsed profile from the latest resume.
4. Retrieve profile history with `GET /api/v1/candidates/{candidate_id}/resume-profiles`.
5. Re-run parsing with `POST /api/v1/candidates/{candidate_id}/resume/reparse` if parser logic changes.
6. Score the candidate against the live JD with `POST /api/v1/candidates/{candidate_id}/score`.

## Interview Workflow

1. Attach a pipeline template to the job, such as `architect` or `python`.
2. Bootstrap the candidate pipeline with `POST /api/v1/candidates/{candidate_id}/pipeline/bootstrap`.
3. Review ordered round progression with `GET /api/v1/candidates/{candidate_id}/pipeline`.
4. Generate or refresh an interview-agent brief with `POST /api/v1/candidates/sessions/{session_id}/agent-brief`.
5. Update session state with `POST /api/v1/candidates/sessions/{session_id}/status`.
6. Add transcripts and score the round to move the session into `feedback_pending`.
7. Submit feedback through `POST /api/v1/feedback/responses`; the round advances only after submitted feedback meets the round pass threshold.

## Suggested Next Build Steps

1. Replace heuristic parsing and scoring with model-backed extraction pipelines.
2. Add a frontend for recruiter workflows and interviewer scorecards.
3. Introduce background jobs for document parsing and transcript analysis.
4. Add richer audit logs, analytics, and notifications.
5. Add a real identity provider and user directory behind the current header-based access control.
