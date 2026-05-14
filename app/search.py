from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings

try:
    from elasticsearch import Elasticsearch
    from elasticsearch import NotFoundError
except ImportError:  # pragma: no cover - optional dependency until installed
    Elasticsearch = None  # type: ignore[assignment]
    NotFoundError = Exception  # type: ignore[assignment]

if TYPE_CHECKING:
    from app.models import Candidate, InterviewSession, Job

logger = logging.getLogger(__name__)
_client: Elasticsearch | None = None


def search_is_enabled() -> bool:
    return settings.elasticsearch_enabled and bool(settings.elasticsearch_url.strip())


def _job_index_name() -> str:
    return f"{settings.elasticsearch_index_prefix}_jobs"


def _candidate_index_name() -> str:
    return f"{settings.elasticsearch_index_prefix}_candidates"


def get_search_client() -> Elasticsearch:
    global _client
    if not search_is_enabled():
        raise RuntimeError("Elasticsearch is not enabled. Set ELASTICSEARCH_ENABLED=true to use search.")
    if Elasticsearch is None:
        raise RuntimeError("The elasticsearch Python package is not installed.")
    if _client is None:
        client_kwargs: dict[str, Any] = {
            "hosts": [settings.elasticsearch_url],
            "verify_certs": settings.elasticsearch_verify_certs,
        }
        if settings.elasticsearch_api_key:
            client_kwargs["api_key"] = settings.elasticsearch_api_key
        elif settings.elasticsearch_username and settings.elasticsearch_password:
            client_kwargs["basic_auth"] = (settings.elasticsearch_username, settings.elasticsearch_password)
        _client = Elasticsearch(**client_kwargs)
    return _client


def _ensure_index(name: str, mappings: dict[str, Any]) -> None:
    client = get_search_client()
    try:
        client.indices.get(index=name)
        return
    except NotFoundError:
        pass
    client.indices.create(index=name, mappings=mappings)


def init_search_indices() -> None:
    if not search_is_enabled():
        return

    client = get_search_client()
    try:
        if not client.ping():
            raise RuntimeError("Elasticsearch ping failed.")
    except Exception as exc:  # pragma: no cover - network/integration dependent
        raise RuntimeError(f"Elasticsearch is enabled but unavailable: {exc}") from exc

    _ensure_index(
        _job_index_name(),
        {
            "properties": {
                "job_id": {"type": "integer"},
                "title": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
                "department": {"type": "keyword"},
                "location": {"type": "keyword"},
                "employment_type": {"type": "keyword"},
                "experience_level": {"type": "keyword"},
                "status": {"type": "keyword"},
                "description": {"type": "text"},
                "jd_text": {"type": "text"},
                "domain_tags": {"type": "keyword"},
                "keywords": {"type": "keyword"},
                "required_skills": {"type": "keyword"},
                "role_family": {"type": "keyword"},
                "updated_at": {"type": "date"},
            }
        },
    )
    _ensure_index(
        _candidate_index_name(),
        {
            "properties": {
                "candidate_id": {"type": "integer"},
                "job_id": {"type": "integer"},
                "job_title": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
                "full_name": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
                "email": {"type": "keyword"},
                "phone": {"type": "keyword"},
                "status": {"type": "keyword"},
                "is_on_hold": {"type": "boolean"},
                "applied_via_portal": {"type": "boolean"},
                "skills": {"type": "keyword"},
                "resume_summary": {"type": "text"},
                "headline": {"type": "text"},
                "location_preference": {"type": "keyword"},
                "recent_titles": {"type": "text"},
                "recent_companies": {"type": "keyword"},
                "transcript_summaries": {"type": "text"},
                "final_outcome": {"type": "keyword"},
                "total_match_score": {"type": "float"},
                "years_of_experience": {"type": "float"},
                "updated_at": {"type": "date"},
            }
        },
    )


def get_search_status() -> dict[str, Any]:
    status_payload = {
        "enabled": search_is_enabled(),
        "configured": bool(settings.elasticsearch_url.strip()),
        "available": False,
        "indices": {
            "jobs": _job_index_name(),
            "candidates": _candidate_index_name(),
        },
    }
    if not search_is_enabled():
        return status_payload
    try:
        client = get_search_client()
        status_payload["available"] = bool(client.ping())
    except Exception:
        status_payload["available"] = False
    return status_payload


def _safe_string_list(values: list[Any]) -> list[str]:
    return [str(value).strip() for value in values if str(value).strip()]


def _published_jd_skills(job: Job) -> list[str]:
    published = next((version for version in reversed(job.jd_versions) if version.status.value == "published"), None)
    if published and published.skills:
        return _safe_string_list(list(published.skills))
    return _safe_string_list([keyword.keyword for keyword in job.keywords])


def _job_role_family(job: Job) -> str | None:
    if job.pipeline_template:
        return job.pipeline_template.role_family.value
    return None


def _serialize_datetime(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def build_job_search_document(job: Job) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "title": job.title,
        "department": job.department,
        "location": job.location,
        "employment_type": job.employment_type,
        "experience_level": job.experience_level,
        "status": job.status.value,
        "description": job.description,
        "jd_text": job.jd_text,
        "domain_tags": _safe_string_list(list(job.domain_tags or [])),
        "keywords": _safe_string_list([keyword.keyword for keyword in job.keywords]),
        "required_skills": _published_jd_skills(job),
        "role_family": _job_role_family(job),
        "updated_at": _serialize_datetime(job.updated_at),
    }


def build_candidate_search_document(candidate: Candidate) -> dict[str, Any]:
    latest_profile = candidate.latest_resume_profile
    transcript_summaries = _safe_string_list(
        [
            session.transcript_summary
            for session in candidate.interview_sessions
            if session.transcript_summary
        ]
    )
    return {
        "candidate_id": candidate.id,
        "job_id": candidate.job_id,
        "job_title": candidate.job.title if candidate.job else None,
        "full_name": candidate.full_name,
        "email": candidate.email,
        "phone": candidate.phone,
        "status": candidate.status.value,
        "is_on_hold": candidate.is_on_hold,
        "applied_via_portal": candidate.applied_via_portal,
        "skills": _safe_string_list(list(candidate.skills or [])),
        "resume_summary": candidate.resume_summary,
        "headline": latest_profile.headline if latest_profile else None,
        "location_preference": candidate.location_preference,
        "recent_titles": _safe_string_list(list(latest_profile.recent_titles if latest_profile else [])),
        "recent_companies": _safe_string_list(list(latest_profile.recent_companies if latest_profile else [])),
        "transcript_summaries": transcript_summaries,
        "final_outcome": candidate.latest_final_decision.outcome.value if candidate.latest_final_decision else None,
        "total_match_score": candidate.total_match_score,
        "years_of_experience": candidate.years_of_experience,
        "updated_at": _serialize_datetime(candidate.updated_at),
    }


def sync_job_document(job: Job | None) -> bool:
    if not search_is_enabled():
        return False
    if job is None:
        return False
    try:
        get_search_client().index(
            index=_job_index_name(),
            id=job.id,
            document=build_job_search_document(job),
            refresh="wait_for",
        )
        return True
    except Exception as exc:  # pragma: no cover - integration dependent
        logger.warning("Failed to sync job %s to Elasticsearch: %s", job.id, exc)
        return False


def sync_candidate_document(candidate: Candidate | None) -> bool:
    if not search_is_enabled():
        return False
    if candidate is None:
        return False
    try:
        get_search_client().index(
            index=_candidate_index_name(),
            id=candidate.id,
            document=build_candidate_search_document(candidate),
            refresh="wait_for",
        )
        return True
    except Exception as exc:  # pragma: no cover - integration dependent
        logger.warning("Failed to sync candidate %s to Elasticsearch: %s", candidate.id, exc)
        return False


def delete_job_document(job_id: int) -> bool:
    if not search_is_enabled():
        return False
    try:
        get_search_client().delete(index=_job_index_name(), id=job_id, refresh="wait_for")
        return True
    except NotFoundError:
        return False
    except Exception as exc:  # pragma: no cover - integration dependent
        logger.warning("Failed to delete job %s from Elasticsearch: %s", job_id, exc)
        return False


def delete_candidate_document(candidate_id: int) -> bool:
    if not search_is_enabled():
        return False
    try:
        get_search_client().delete(index=_candidate_index_name(), id=candidate_id, refresh="wait_for")
        return True
    except NotFoundError:
        return False
    except Exception as exc:  # pragma: no cover - integration dependent
        logger.warning("Failed to delete candidate %s from Elasticsearch: %s", candidate_id, exc)
        return False


def _job_search_query(query: str | None, status: str | None) -> dict[str, Any]:
    filters: list[dict[str, Any]] = []
    must: list[dict[str, Any]] = []
    if status:
        filters.append({"term": {"status": status}})
    if query and query.strip():
        must.append(
            {
                "multi_match": {
                    "query": query.strip(),
                    "fields": [
                        "title^4",
                        "keywords^3",
                        "required_skills^3",
                        "department^2",
                        "location^2",
                        "description",
                        "jd_text",
                    ],
                    "type": "best_fields",
                    "fuzziness": "AUTO",
                }
            }
        )
    else:
        must.append({"match_all": {}})
    return {"bool": {"must": must, "filter": filters}}


def _candidate_search_query(
    query: str | None,
    job_id: int | None,
    status: str | None,
    on_hold: bool | None,
) -> dict[str, Any]:
    filters: list[dict[str, Any]] = []
    must: list[dict[str, Any]] = []
    if job_id is not None:
        filters.append({"term": {"job_id": job_id}})
    if status:
        filters.append({"term": {"status": status}})
    if on_hold is not None:
        filters.append({"term": {"is_on_hold": on_hold}})
    if query and query.strip():
        must.append(
            {
                "multi_match": {
                    "query": query.strip(),
                    "fields": [
                        "full_name^4",
                        "email^4",
                        "job_title^3",
                        "skills^3",
                        "headline^2",
                        "recent_titles^2",
                        "resume_summary",
                        "recent_companies",
                        "transcript_summaries",
                    ],
                    "type": "best_fields",
                    "fuzziness": "AUTO",
                }
            }
        )
    else:
        must.append({"match_all": {}})
    return {"bool": {"must": must, "filter": filters}}


def search_jobs(
    *,
    query: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[int], dict[int, float | None], int]:
    client = get_search_client()
    response = client.search(
        index=_job_index_name(),
        from_=offset,
        size=limit,
        query=_job_search_query(query, status),
        sort=["_score", {"updated_at": {"order": "desc"}}],
    )
    hits = response.get("hits", {})
    raw_hits = hits.get("hits", [])
    ids = [int(hit["_id"]) for hit in raw_hits]
    scores = {int(hit["_id"]): (float(hit["_score"]) if hit.get("_score") is not None else None) for hit in raw_hits}
    total_value = hits.get("total", {}).get("value", len(ids))
    return ids, scores, int(total_value)


def search_candidates(
    *,
    query: str | None,
    job_id: int | None,
    status: str | None,
    on_hold: bool | None,
    limit: int,
    offset: int,
) -> tuple[list[int], dict[int, float | None], int]:
    client = get_search_client()
    response = client.search(
        index=_candidate_index_name(),
        from_=offset,
        size=limit,
        query=_candidate_search_query(query, job_id, status, on_hold),
        sort=["_score", {"updated_at": {"order": "desc"}}],
    )
    hits = response.get("hits", {})
    raw_hits = hits.get("hits", [])
    ids = [int(hit["_id"]) for hit in raw_hits]
    scores = {int(hit["_id"]): (float(hit["_score"]) if hit.get("_score") is not None else None) for hit in raw_hits}
    total_value = hits.get("total", {}).get("value", len(ids))
    return ids, scores, int(total_value)


def reindex_jobs(db: Session) -> int:
    from app.models import JDVersion, Job, PipelineTemplate, RoundDefinition

    jobs = list(
        db.scalars(
            select(Job)
            .options(
                selectinload(Job.keywords),
                selectinload(Job.jd_versions).selectinload(JDVersion.approval_records),
                selectinload(Job.pipeline_template)
                .selectinload(PipelineTemplate.rounds)
                .selectinload(RoundDefinition.feedback_templates),
            )
            .order_by(Job.id)
        ).unique()
    )
    indexed = 0
    for job in jobs:
        if sync_job_document(job):
            indexed += 1
    return indexed


def reindex_candidates(db: Session) -> int:
    from app.models import Candidate, FinalDecision, InterviewSession, Job, ResumeProfile, Transcript

    candidates = list(
        db.scalars(
            select(Candidate)
            .options(
                selectinload(Candidate.job).selectinload(Job.keywords),
                selectinload(Candidate.resume_profiles),
                selectinload(Candidate.final_decisions),
                selectinload(Candidate.interview_sessions).selectinload(InterviewSession.transcript),
            )
            .order_by(Candidate.id)
        ).unique()
    )
    indexed = 0
    for candidate in candidates:
        if sync_candidate_document(candidate):
            indexed += 1
    return indexed
