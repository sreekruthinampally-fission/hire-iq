from __future__ import annotations

import io
import json
import re
import zlib
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

import httpx
from fastapi import UploadFile

from app.core.config import settings
from app.enums import RoleFamily, StageType

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover - optional dependency for richer PDF extraction
    PdfReader = None

STOPWORDS = {
    "and",
    "the",
    "with",
    "from",
    "that",
    "this",
    "your",
    "will",
    "have",
    "has",
    "our",
    "for",
    "you",
    "are",
    "who",
    "all",
    "but",
    "can",
    "not",
    "job",
    "role",
    "team",
    "work",
    "years",
    "year",
    "using",
    "into",
    "across",
    "their",
    "about",
    "experience",
    "strong",
    "ability",
    "candidate",
    "should",
    "must",
    "preferred",
    "required",
    "need",
    "bring",
    "hands",
    "depth",
    "overview",
    "skills",
    "skill",
    "qualifications",
    "qualification",
    "aligned",
    "requires",
    "closely",
    "relevant",
}

KNOWN_SKILLS = {
    "python",
    "django",
    "fastapi",
    "flask",
    "pandas",
    "numpy",
    "sql",
    "postgresql",
    "mysql",
    "mongodb",
    "redis",
    "docker",
    "kubernetes",
    "aws",
    "azure",
    "gcp",
    "microservices",
    "architecture",
    "system",
    "design",
    "rest",
    "api",
    "react",
    "javascript",
    "typescript",
    "node",
    "linux",
    "terraform",
    "ci",
    "cd",
    "pytest",
    "ml",
    "nlp",
}

NEGATIVE_TRANSCRIPT_MARKERS = {
    "don't know",
    "do not know",
    "not sure",
    "no experience",
    "never used",
    "cannot explain",
}

POSITIVE_TRANSCRIPT_MARKERS = {
    "built",
    "designed",
    "led",
    "improved",
    "optimized",
    "deployed",
    "scaled",
    "owned",
    "implemented",
    "delivered",
}

TITLE_HINTS = {
    "engineer",
    "developer",
    "architect",
    "manager",
    "lead",
    "analyst",
    "consultant",
    "scientist",
    "specialist",
    "administrator",
}

EDUCATION_MARKERS = (
    "b.tech",
    "btech",
    "b.e",
    "be ",
    "bachelor",
    "master",
    "m.tech",
    "mtech",
    "mca",
    "msc",
    "bsc",
    "phd",
    "degree",
)

COMPANY_MARKERS = ("technologies", "technology", "solutions", "systems", "labs", "inc", "llc", "ltd", "corp")
DOCX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_CONTENT_TYPE = "application/pdf"
WORDPROCESSINGML_NAMESPACE = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
FEEDBACK_SECTION_TYPES = {"rating", "text", "recommendation", "private_notes"}

ROLE_HINTS: dict[RoleFamily, dict[str, list[str] | str]] = {
    RoleFamily.ARCHITECT: {
        "mission": "lead solution design, architecture governance, and scalable platform decisions",
        "responsibilities": [
            "Design end-to-end system architecture for new and existing platform capabilities.",
            "Drive technical trade-off decisions across scalability, security, cost, and maintainability.",
            "Partner with engineering leaders and product stakeholders to shape roadmaps and execution plans.",
            "Define architecture standards, review critical designs, and coach teams through implementation.",
        ],
        "requirements": [
            "Strong background in distributed systems, service boundaries, and integration patterns.",
            "Hands-on experience balancing delivery speed with long-term platform health.",
            "Ability to communicate complex technical decisions clearly to technical and non-technical stakeholders.",
        ],
        "preferred": [
            "Experience leading architecture reviews across multiple teams.",
            "Exposure to cloud platforms, observability, and resilience engineering practices.",
        ],
    },
    RoleFamily.PYTHON: {
        "mission": "build reliable backend systems, APIs, and developer-friendly services in Python",
        "responsibilities": [
            "Design, build, test, and maintain backend services and APIs used in production.",
            "Translate product and business requirements into maintainable Python solutions.",
            "Improve code quality, observability, deployment pipelines, and operational readiness.",
            "Collaborate with product, QA, and infrastructure teams to deliver features safely.",
        ],
        "requirements": [
            "Strong Python programming fundamentals with production backend experience.",
            "Experience with APIs, data models, testing, debugging, and performance tuning.",
            "Comfort working with SQL or NoSQL data stores and cloud-based deployments.",
        ],
        "preferred": [
            "Experience with FastAPI, Django, or other Python web frameworks.",
            "Exposure to Docker, CI/CD, monitoring, and modern engineering workflows.",
        ],
    },
    RoleFamily.GENERIC: {
        "mission": "deliver high-quality outcomes, collaborate across functions, and grow the capability of the team",
        "responsibilities": [
            "Own key deliverables aligned to the job scope and business priorities.",
            "Work closely with cross-functional partners to turn requirements into execution plans.",
            "Maintain high quality standards, clear communication, and reliable follow-through.",
            "Contribute ideas that improve team effectiveness, delivery, and customer outcomes.",
        ],
        "requirements": [
            "Relevant professional experience aligned to the scope of the role.",
            "Strong communication, problem solving, and collaboration skills.",
            "Ability to manage priorities and execute with appropriate levels of ownership.",
        ],
        "preferred": [
            "Experience in similar domains, tools, or customer environments.",
            "A track record of improving process, quality, or team effectiveness.",
        ],
    },
}

ENTRY_LEVEL_HINTS = ("fresher", "entry", "junior", "intern", "graduate", "campus", "trainee")
MID_LEVEL_HINTS = ("mid", "mid-level", "mid level", "intermediate", "sde2", "sde 2", "engineer ii", "level 2")
SENIOR_LEVEL_HINTS = ("senior", "staff", "principal", "lead", "manager", "head")
ENGINEERING_TITLE_HINTS = ("engineer", "developer", "programmer", "sde", "backend", "software")
ARCHITECTURE_SKILL_HINTS = {"solution architecture", "enterprise architecture", "architecture governance"}


def _contains_any(text: str, values: tuple[str, ...]) -> bool:
    return any(value in text for value in values)


def infer_seniority_track(
    *,
    job_title: str,
    experience_level: str | None,
    required_skills: list[str],
    role_family: RoleFamily | None = None,
) -> str:
    title_lower = job_title.lower()
    level_lower = (experience_level or "").lower()
    normalized_skills = {skill.lower() for skill in required_skills}

    if role_family == RoleFamily.ARCHITECT or "architect" in title_lower or ARCHITECTURE_SKILL_HINTS & normalized_skills:
        return "architect"

    if _contains_any(level_lower, ENTRY_LEVEL_HINTS) or _contains_any(title_lower, ("intern", "junior", "graduate")):
        return "fresher"

    if _contains_any(level_lower, MID_LEVEL_HINTS) or _contains_any(
        title_lower, ("sde 2", "sde ii", "engineer ii", "software engineer ii")
    ):
        return "mid_level"

    if _contains_any(level_lower, SENIOR_LEVEL_HINTS) or _contains_any(
        title_lower, ("senior", "staff", "principal", "lead")
    ):
        return "senior"

    year_matches = [int(match) for match in re.findall(r"\d+", level_lower)]
    if year_matches:
        minimum_year = min(year_matches)
        maximum_year = max(year_matches)
        if maximum_year <= 2 or minimum_year == 0:
            return "fresher"
        if maximum_year <= 6:
            return "mid_level"
        return "senior"

    if role_family == RoleFamily.PYTHON or _contains_any(title_lower, ENGINEERING_TITLE_HINTS):
        return "mid_level"

    return "generic"


def _choose_design_subject(job_title: str, required_skills: list[str], job_keywords: list[str]) -> str:
    combined = {item.lower() for item in required_skills + job_keywords}
    if {"fastapi", "django", "flask", "api", "rest", "microservices", "backend"} & combined:
        return "a backend API that serves high request volume"
    if {"postgresql", "mysql", "mongodb", "redis", "sql"} & combined:
        return "a data-heavy service with clean storage and retrieval paths"
    if {"aws", "azure", "gcp", "kubernetes", "docker"} & combined:
        return "a cloud-native platform workflow that needs reliability and scale"
    return f"a production system for the {job_title} role"


def _choose_dsa_subject(job_title: str, required_skills: list[str], job_keywords: list[str]) -> str:
    combined = {item.lower() for item in required_skills + job_keywords}
    if {"api", "backend", "python", "fastapi", "django"} & combined:
        return "process requests efficiently under tight time and space constraints"
    if {"sql", "postgresql", "mysql", "mongodb"} & combined:
        return "search and aggregate records efficiently at scale"
    return f"solve a coding problem relevant to the {job_title} role"


def build_role_generation_strategy(
    *,
    job_title: str,
    experience_level: str | None,
    required_skills: list[str],
    job_keywords: list[str] | None = None,
    role_family: RoleFamily | None = None,
) -> dict[str, object]:
    track = infer_seniority_track(
        job_title=job_title,
        experience_level=experience_level,
        required_skills=required_skills,
        role_family=role_family,
    )
    keywords = job_keywords or []
    design_subject = _choose_design_subject(job_title, required_skills, keywords)
    dsa_subject = _choose_dsa_subject(job_title, required_skills, keywords)

    if track == "architect":
        return {
            "track": track,
            "label": "architect",
            "jd_summary_line": "This role is centered on architecture ownership, platform trade-offs, and cross-team technical direction.",
            "responsibility_line": "Define target architecture, coach teams through implementation, and drive high-stakes technical decisions.",
            "requirement_line": "Strong distributed systems and live solution design depth are essential; DSA is secondary unless the role is hands-on.",
            "dsa_expectation": "selective",
            "system_design_expectation": "primary",
            "screening_focus": "architecture ownership, decision quality, stakeholder alignment, and communication clarity",
            "interview_focus": "live architecture scenarios, system decomposition, resilience, security, observability, and trade-offs",
            "live_exercise": f"Ask the candidate to design {design_subject} live and defend service boundaries, bottlenecks, and rollout strategy.",
            "question_rules": [
                "Prioritize architecture scenarios and trade-off questions over classic DSA.",
                "Include at least one live design exercise and one stakeholder or governance scenario.",
                "Probe resilience, scale, cost, and long-term maintainability.",
            ],
            "brief_hint": "Run this as an architecture-first interview. The strongest signals come from live design, trade-offs, and executive-level clarity.",
            "design_subject": design_subject,
            "dsa_subject": dsa_subject,
        }

    if track == "fresher":
        return {
            "track": track,
            "label": "fresher engineer",
            "jd_summary_line": "This role is a strong fit for an early-career engineer with solid coding fundamentals, learning agility, and coachability.",
            "responsibility_line": "Grow from well-scoped tasks into larger features with clear mentoring, feedback, and strong engineering habits.",
            "requirement_line": "Strong fundamentals in data structures, algorithms, debugging, and clean coding are required; system design is optional and should stay lightweight.",
            "dsa_expectation": "required",
            "system_design_expectation": "optional",
            "screening_focus": "coding fundamentals, communication, learning ability, and project clarity",
            "interview_focus": "DSA, problem solving, debugging, test thinking, and a light high-level design conversation only if relevant",
            "live_exercise": f"Use a live coding or structured DSA problem where the candidate must {dsa_subject}.",
            "question_rules": [
                "Include at least two DSA or coding-fundamentals questions.",
                "Keep system design lightweight and optional rather than making it the deciding factor.",
                "Use resume projects to judge learning speed, ownership, and clarity.",
            ],
            "brief_hint": "Favor DSA, debugging, and structured thinking. Use light design prompts only to test fundamentals, not senior-level architecture depth.",
            "design_subject": design_subject,
            "dsa_subject": dsa_subject,
        }

    if track == "senior":
        return {
            "track": track,
            "label": "senior engineer",
            "jd_summary_line": "This role needs a senior engineer who can lead complex delivery, make sound design decisions, and raise engineering quality.",
            "responsibility_line": "Lead complex features end to end, shape technical design, and improve reliability, quality, and team execution.",
            "requirement_line": "Strong coding fundamentals are expected, along with deep system design, operational judgment, and mentoring ability.",
            "dsa_expectation": "moderate",
            "system_design_expectation": "required",
            "screening_focus": "scope of ownership, design judgment, incident handling, and communication",
            "interview_focus": "system design, trade-offs, operational readiness, mentorship, and selective deep coding questions",
            "live_exercise": f"Use a live design discussion around {design_subject}, then drill into constraints, failure modes, and trade-offs.",
            "question_rules": [
                "Include at least one design question and one ownership or incident question.",
                "Use DSA selectively to confirm coding depth rather than making it the entire round.",
                "Probe mentoring, prioritization, and cross-team decision quality.",
            ],
            "brief_hint": "Balance live system design with ownership and operational judgment. Coding still matters, but seniority should show up in trade-offs and leadership.",
            "design_subject": design_subject,
            "dsa_subject": dsa_subject,
        }

    if role_family == RoleFamily.PYTHON or _contains_any(job_title.lower(), ENGINEERING_TITLE_HINTS):
        return {
            "track": "mid_level",
            "label": "mid-level engineer",
            "jd_summary_line": "This role needs an engineer who can independently ship features, solve coding problems well, and reason through moderate system design trade-offs.",
            "responsibility_line": "Own medium-complexity features from design through rollout and make strong implementation trade-offs with limited guidance.",
            "requirement_line": "Strong DSA and coding fundamentals are required, and the candidate should be comfortable with live system design discussions.",
            "dsa_expectation": "required",
            "system_design_expectation": "required",
            "screening_focus": "problem solving baseline, communication, and production-ready engineering experience",
            "interview_focus": "DSA, debugging, practical coding depth, and live system design tied to the role",
            "live_exercise": f"Use a live coding or DSA problem first, then ask the candidate to design {design_subject} and explain trade-offs.",
            "question_rules": [
                "Include at least two DSA or coding-oriented questions.",
                "Include at least one live system design or service design question.",
                "Blend resume depth, production trade-offs, and ownership questions into the round.",
            ],
            "brief_hint": "Treat this as a balanced coding plus design interview. The candidate should show solid DSA and also handle a live design conversation.",
            "design_subject": design_subject,
            "dsa_subject": dsa_subject,
        }

    return {
        "track": "generic",
        "label": "domain specialist",
        "jd_summary_line": "This role should emphasize practical execution, structured problem solving, and collaboration aligned to the job scope.",
        "responsibility_line": "Take ownership of scoped outcomes and collaborate effectively with the team.",
        "requirement_line": "Show relevant functional depth, clear communication, and consistent execution for the role.",
        "dsa_expectation": "contextual",
        "system_design_expectation": "contextual",
        "screening_focus": "role fit, communication, and practical examples",
        "interview_focus": "functional depth, trade-offs, and evidence of execution",
        "live_exercise": f"Use a practical scenario relevant to {job_title}.",
        "question_rules": [
            "Tailor the questions to the role scope and candidate background.",
            "Probe for ownership, depth, and practical reasoning.",
        ],
        "brief_hint": "Keep the round role-specific and evidence-driven.",
        "design_subject": design_subject,
        "dsa_subject": dsa_subject,
    }


def normalize_tokens(text: str) -> list[str]:
    raw_tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#./-]{1,}", text.lower())
    cleaned_tokens = [token.strip(".,/:-_") for token in raw_tokens]
    return [token for token in cleaned_tokens if token]


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = value.strip()
        key = normalized.lower()
        if normalized and key not in seen:
            seen.add(key)
            result.append(normalized)
    return result


def extract_keywords_from_jd(jd_text: str, limit: int = 20) -> list[str]:
    tokens = [token for token in normalize_tokens(jd_text) if len(token) > 2 and token not in STOPWORDS]
    token_counts = Counter(tokens)
    priority_hits = [skill for skill in sorted(KNOWN_SKILLS) if re.search(rf"\b{re.escape(skill)}\b", jd_text.lower())]
    ranked = priority_hits + [token for token, _ in token_counts.most_common(limit * 3) if token not in priority_hits]
    seen: set[str] = set()
    deduped: list[str] = []
    for token in ranked:
        if token not in seen:
            deduped.append(token)
            seen.add(token)
        if len(deduped) >= limit:
            break
    return deduped


def infer_role_family_from_title_and_skills(title: str, skills: list[str]) -> RoleFamily:
    title_lower = title.lower()
    normalized_skills = {skill.lower() for skill in skills}

    if "architect" in title_lower or ARCHITECTURE_SKILL_HINTS & normalized_skills:
        return RoleFamily.ARCHITECT
    if "python" in title_lower or "backend" in title_lower or "python" in normalized_skills:
        return RoleFamily.PYTHON
    return RoleFamily.GENERIC


def compose_jd_text(
    title: str,
    department: str | None,
    location: str | None,
    employment_type: str | None,
    experience_level: str | None,
    summary: str,
    responsibilities: list[str],
    requirements: list[str],
    preferred_qualifications: list[str],
    skills: list[str],
) -> str:
    metadata_lines = [f"Role: {title}"]
    if department:
        metadata_lines.append(f"Department: {department}")
    if location:
        metadata_lines.append(f"Location: {location}")
    if employment_type:
        metadata_lines.append(f"Employment Type: {employment_type}")
    if experience_level:
        metadata_lines.append(f"Experience Level: {experience_level}")

    sections = [
        "\n".join(metadata_lines),
        "Overview\n" + summary,
        "Key Responsibilities\n" + "\n".join(f"- {item}" for item in responsibilities),
        "Required Skills and Qualifications\n" + "\n".join(f"- {item}" for item in requirements),
        "Preferred Qualifications\n" + "\n".join(f"- {item}" for item in preferred_qualifications),
        "Core Skills\n" + "\n".join(f"- {item}" for item in skills),
    ]
    return "\n\n".join(section for section in sections if section.strip())


def build_jd_draft(
    *,
    title: str,
    department: str | None,
    location: str | None,
    employment_type: str | None,
    experience_level: str | None,
    role_family: RoleFamily,
    required_skills: list[str],
    preferred_skills: list[str],
    responsibilities_focus: list[str],
    additional_context: str | None,
) -> dict[str, object]:
    role_hint = ROLE_HINTS[role_family]
    skills = dedupe_preserve_order(required_skills)
    preferred = dedupe_preserve_order(preferred_skills)
    strategy = build_role_generation_strategy(
        job_title=title,
        experience_level=experience_level,
        required_skills=skills,
        role_family=role_family,
    )
    responsibilities = dedupe_preserve_order(
        [str(strategy["responsibility_line"])]
        + list(role_hint["responsibilities"])
        + [f"Bring hands-on depth in {skill} to the team." for skill in skills[:3]]
    )
    if responsibilities_focus:
        responsibilities = dedupe_preserve_order(responsibilities_focus + responsibilities)

    requirements = dedupe_preserve_order(
        [str(strategy["requirement_line"])]
        + [f"Hands-on experience with {skill}." for skill in skills]
        + list(role_hint["requirements"])
    )
    preferred_qualifications = dedupe_preserve_order(
        [f"Experience with {skill} is a plus." for skill in preferred] + list(role_hint["preferred"])
    )

    seniority_text = experience_level or "the expected level of ownership for this role"
    context_sentence = f" Additional context: {additional_context.strip()}" if additional_context else ""
    summary = (
        f"We are hiring a {title} to {role_hint['mission']}. "
        f"This role is aligned to {seniority_text} and requires strong collaboration, execution, and judgment."
        f" {strategy['jd_summary_line']}"
        f"{context_sentence}"
    )

    full_text = compose_jd_text(
        title=title,
        department=department,
        location=location,
        employment_type=employment_type,
        experience_level=experience_level,
        summary=summary,
        responsibilities=responsibilities,
        requirements=requirements,
        preferred_qualifications=preferred_qualifications,
        skills=skills or extract_keywords_from_jd(summary, limit=8),
    )

    return {
        "title_snapshot": title,
        "summary": summary,
        "full_text": full_text,
        "skills": skills,
        "responsibilities": responsibilities,
        "requirements": requirements,
        "preferred_qualifications": preferred_qualifications,
    }


def build_jd_version_from_text(title: str, full_text: str) -> dict[str, object]:
    summary = " ".join([line.strip() for line in full_text.splitlines() if line.strip()][:3])[:700]
    keywords = extract_keywords_from_jd(full_text, limit=12)
    requirements = [f"Demonstrated capability in {keyword}." for keyword in keywords[:5]]
    preferred = [f"Additional exposure to {keyword} is a plus." for keyword in keywords[5:8]]
    responsibilities = [
        "Own responsibilities aligned to the scope described in the job description.",
        "Collaborate with stakeholders to deliver high-quality outcomes.",
    ]
    return {
        "title_snapshot": title,
        "summary": summary,
        "full_text": full_text,
        "skills": keywords[:8],
        "responsibilities": responsibilities,
        "requirements": requirements,
        "preferred_qualifications": preferred,
    }


def llm_is_configured() -> bool:
    return bool(settings.llm_api_key and settings.llm_base_url and settings.llm_model)


def _chat_completions_endpoint(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    if normalized.endswith("/chat/completions"):
        return normalized
    if normalized.endswith("/openai/v1") or normalized.endswith("/v1"):
        return f"{normalized}/chat/completions"

    # FloTorch and similar gateways often expose an OpenAI-compatible prefix
    # under /openai/v1 rather than directly at the host root.
    if normalized.count("/") <= 2:
        return f"{normalized}/openai/v1/chat/completions"

    if "/openai/" not in normalized and not normalized.endswith("/v1"):
        return f"{normalized}/openai/v1/chat/completions"

    return f"{normalized}/chat/completions"


def _extract_text_from_chat_completion(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("LLM response did not include any choices.")

    message = choices[0].get("message", {})
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        text_parts = [
            str(part.get("text", "")).strip()
            for part in content
            if isinstance(part, dict) and part.get("type") in {None, "text"} and part.get("text")
        ]
        if text_parts:
            return "\n".join(text_parts).strip()
    raise ValueError("LLM response content was empty or unsupported.")


def _extract_json_block(text: str) -> Any:
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    decoder = json.JSONDecoder()
    for start_index, char in enumerate(cleaned):
        if char not in "[{":
            continue
        try:
            parsed, _ = decoder.raw_decode(cleaned[start_index:])
            return parsed
        except json.JSONDecodeError:
            continue
    raise ValueError("Could not parse JSON from the model response.")


def _call_openai_compatible_llm(
    *,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
    temperature: float = 0.2,
) -> str:
    if not llm_is_configured():
        raise ValueError(
            "LLM_BASE_URL, LLM_MODEL, and LLM_API_KEY must be configured to use the OpenAI-compatible gateway."
        )

    response = httpx.post(
        _chat_completions_endpoint(settings.llm_base_url),
        headers={
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        timeout=settings.llm_timeout_seconds,
    )
    response.raise_for_status()
    return _extract_text_from_chat_completion(response.json())


def _generate_jd_with_openai_compatible_llm(
    *,
    title: str,
    department: str | None,
    location: str | None,
    experience_level: str | None,
    required_skills: list[str],
    tone: str,
    extra_context: str | None,
) -> dict[str, object]:
    skills_line = ", ".join(required_skills) if required_skills else "not specified"
    role_family = infer_role_family_from_title_and_skills(title, required_skills)
    strategy = build_role_generation_strategy(
        job_title=title,
        experience_level=experience_level,
        required_skills=required_skills,
        role_family=role_family,
    )
    user_prompt = f"""Create a complete job description package for this role.

Role: {title}
Department: {department or "not specified"}
Location: {location or "not specified"}
Experience level: {experience_level or "not specified"}
Role family: {role_family.value}
Seniority profile: {strategy["label"]}
Required skills: {skills_line}
Tone: {tone}
Extra context: {extra_context or "none"}

Generation guidance:
- Emphasize this role framing: {strategy["jd_summary_line"]}
- Responsibilities should reflect: {strategy["responsibility_line"]}
- Requirements should reflect: {strategy["requirement_line"]}

Return valid JSON only with this exact shape:
{{
  "summary": "2-3 sentence recruiter-ready summary",
  "full_text": "full markdown JD with headings",
  "skills": ["skill 1", "skill 2"],
  "responsibilities": ["responsibility 1", "responsibility 2"],
  "requirements": ["requirement 1", "requirement 2"],
  "preferred_qualifications": ["preferred 1", "preferred 2"]
}}

Rules:
- Write a specific, professional JD.
- Keep responsibilities to 5-7 bullets.
- Keep requirements to 5-7 bullets.
- Keep preferred qualifications to 3-5 bullets.
- Do not include salary ranges.
- Avoid generic filler language.
- Make the level of ownership and technical depth clearly match the seniority profile."""

    text = _call_openai_compatible_llm(
        system_prompt="You are an expert technical recruiter and hiring manager.",
        user_prompt=user_prompt,
        max_tokens=1800,
    )
    payload = _extract_json_block(text)
    if not isinstance(payload, dict):
        raise ValueError("The JD generator returned an invalid response format.")

    summary = str(payload.get("summary", "")).strip()
    full_text = str(payload.get("full_text", "")).strip()
    skills = dedupe_preserve_order([str(item).strip() for item in payload.get("skills", []) if str(item).strip()])
    responsibilities = dedupe_preserve_order(
        [str(item).strip() for item in payload.get("responsibilities", []) if str(item).strip()]
    )
    requirements = dedupe_preserve_order(
        [str(item).strip() for item in payload.get("requirements", []) if str(item).strip()]
    )
    preferred_qualifications = dedupe_preserve_order(
        [str(item).strip() for item in payload.get("preferred_qualifications", []) if str(item).strip()]
    )

    if not full_text:
        if not summary:
            raise ValueError("The JD generator did not return usable content.")
        full_text = compose_jd_text(
            title=title,
            department=department,
            location=location,
            employment_type=None,
            experience_level=experience_level,
            summary=summary,
            responsibilities=responsibilities or ["Own responsibilities aligned to the scope of the role."],
            requirements=requirements or ["Relevant professional experience aligned to the role."],
            preferred_qualifications=preferred_qualifications or ["Additional relevant experience is a plus."],
            skills=skills or required_skills,
        )

    if not summary:
        summary = " ".join([line.strip() for line in full_text.splitlines() if line.strip() and not line.startswith("#")][:3])[:700]

    extracted_keywords = extract_keywords_from_jd(full_text, limit=12)
    resolved_skills = dedupe_preserve_order(required_skills + skills + extracted_keywords)
    return {
        "title_snapshot": title,
        "summary": summary,
        "full_text": full_text,
        "skills": resolved_skills[:12],
        "responsibilities": responsibilities,
        "requirements": requirements,
        "preferred_qualifications": preferred_qualifications,
    }


def _parse_resume_with_openai_compatible_llm(resume_text: str) -> dict[str, object]:
    text = _call_openai_compatible_llm(
        system_prompt=(
            "You are a resume parsing assistant. Extract structured candidate profile information from raw resume text."
            " Return valid JSON only."
        ),
        user_prompt=(
            "Extract a structured resume profile from the text below.\n\n"
            "Return JSON only in this exact shape:\n"
            "{\n"
            '  "name": "candidate name or null",\n'
            '  "email": "email or null",\n'
            '  "phone": "phone or null",\n'
            '  "headline": "short headline or null",\n'
            '  "location": "location or null",\n'
            '  "summary": "2-4 sentence summary",\n'
            '  "skills": ["skill 1", "skill 2"],\n'
            '  "years_of_experience": 0,\n'
            '  "education": ["..."],\n'
            '  "recent_titles": ["..."],\n'
            '  "recent_companies": ["..."],\n'
            '  "certifications": ["..."],\n'
            '  "highlights": ["..."],\n'
            '  "warnings": ["..."]\n'
            "}\n\n"
            "Use null for unknown scalar values and [] for unknown lists. Keep arrays concise.\n\n"
            f"Resume text:\n{resume_text[:18000]}"
        ),
        max_tokens=1800,
        temperature=0.0,
    )
    payload = _extract_json_block(text)
    if not isinstance(payload, dict):
        raise ValueError("Resume parser returned an invalid response format.")
    return payload


def _score_candidate_match_with_openai_compatible_llm(
    *,
    job_title: str,
    job_keywords: list[str],
    required_skills: list[str],
    candidate_profile: dict[str, object],
    resume_text: str,
    jd_text: str | None,
) -> tuple[float, dict[str, object]]:
    text = _call_openai_compatible_llm(
        system_prompt=(
            "You are a recruiting evaluator. Score candidate-to-job fit using the JD, required skills, and resume context."
            " Return valid JSON only."
        ),
        user_prompt=(
            f"Job title: {job_title}\n"
            f"Job keywords: {json.dumps(job_keywords)}\n"
            f"Required skills: {json.dumps(required_skills)}\n"
            f"Candidate profile: {json.dumps(candidate_profile)}\n"
            f"JD text: {(jd_text or '')[:12000]}\n"
            f"Resume text: {resume_text[:12000]}\n\n"
            "Return JSON only in this exact shape:\n"
            "{\n"
            '  "score": 0,\n'
            '  "matched_skills": ["..."],\n'
            '  "gaps": ["..."],\n'
            '  "strengths": ["..."],\n'
            '  "summary": "short explanation"\n'
            "}\n"
        ),
        max_tokens=900,
        temperature=0.1,
    )
    payload = _extract_json_block(text)
    if not isinstance(payload, dict):
        raise ValueError("Candidate scorer returned an invalid response format.")

    score = float(payload.get("score", 0))
    bounded_score = round(max(0.0, min(100.0, score)), 2)
    return bounded_score, {
        "matched_skills": [str(item).strip() for item in payload.get("matched_skills", []) if str(item).strip()],
        "gaps": [str(item).strip() for item in payload.get("gaps", []) if str(item).strip()],
        "strengths": [str(item).strip() for item in payload.get("strengths", []) if str(item).strip()],
        "summary": str(payload.get("summary", "")).strip() or None,
        "source": "llm",
    }


def _analyze_transcript_with_openai_compatible_llm(raw_text: str) -> dict[str, object]:
    text = _call_openai_compatible_llm(
        system_prompt=(
            "You are an interview transcript analyst. Summarize the interview, extract highlights and risks,"
            " and assess transcript quality. Return valid JSON only."
        ),
        user_prompt=(
            "Analyze this interview transcript.\n\n"
            "Return JSON only in this exact shape:\n"
            "{\n"
            '  "summary": "short summary",\n'
            '  "highlights": ["..."],\n'
            '  "risk_flags": ["..."],\n'
            '  "quality_score": 0,\n'
            '  "low_quality_flagged": false\n'
            "}\n\n"
            f"Transcript:\n{raw_text[:18000]}"
        ),
        max_tokens=1200,
        temperature=0.1,
    )
    payload = _extract_json_block(text)
    if not isinstance(payload, dict):
        raise ValueError("Transcript analyzer returned an invalid response format.")

    quality_score = payload.get("quality_score")
    resolved_quality = float(quality_score) if isinstance(quality_score, (int, float)) else None
    if resolved_quality is not None:
        resolved_quality = round(max(0.0, min(100.0, resolved_quality)), 2)

    return {
        "summary": str(payload.get("summary", "")).strip(),
        "highlights": [str(item).strip() for item in payload.get("highlights", []) if str(item).strip()][:5],
        "risk_flags": [str(item).strip() for item in payload.get("risk_flags", []) if str(item).strip()][:5],
        "quality_score": resolved_quality,
        "low_quality_flagged": bool(payload.get("low_quality_flagged", False)),
    }


def _score_transcript_with_openai_compatible_llm(
    *,
    raw_text: str,
    objective: str | None,
    required_keywords: list[str],
) -> tuple[float, dict[str, object]]:
    text = _call_openai_compatible_llm(
        system_prompt=(
            "You are an interview scoring assistant. Score transcript evidence against the objective and required skills."
            " Return valid JSON only."
        ),
        user_prompt=(
            f"Objective: {objective or 'Assess role fit'}\n"
            f"Required keywords: {json.dumps(required_keywords)}\n"
            f"Transcript:\n{raw_text[:18000]}\n\n"
            "Return JSON only in this exact shape:\n"
            "{\n"
            '  "score": 0,\n'
            '  "keyword_hits": ["..."],\n'
            '  "strengths": ["..."],\n'
            '  "risks": ["..."],\n'
            '  "summary": "short explanation"\n'
            "}\n"
        ),
        max_tokens=900,
        temperature=0.1,
    )
    payload = _extract_json_block(text)
    if not isinstance(payload, dict):
        raise ValueError("Transcript scorer returned an invalid response format.")

    score = float(payload.get("score", 0))
    bounded_score = round(max(0.0, min(100.0, score)), 2)
    return bounded_score, {
        "objective": objective,
        "keyword_hits": [str(item).strip() for item in payload.get("keyword_hits", []) if str(item).strip()],
        "strengths": [str(item).strip() for item in payload.get("strengths", []) if str(item).strip()],
        "risks": [str(item).strip() for item in payload.get("risks", []) if str(item).strip()],
        "summary": str(payload.get("summary", "")).strip() or None,
        "source": "llm",
    }


def generate_jd_with_ai(
    *,
    title: str,
    department: str | None,
    location: str | None,
    experience_level: str | None,
    required_skills: list[str],
    tone: str,
    extra_context: str | None,
) -> dict[str, object]:
    """Generate a JD through the configured LLM provider."""
    if llm_is_configured():
        return _generate_jd_with_openai_compatible_llm(
            title=title,
            department=department,
            location=location,
            experience_level=experience_level,
            required_skills=required_skills,
            tone=tone,
            extra_context=extra_context,
        )

    if not settings.anthropic_api_key:
        raise ValueError(
            "No LLM is configured. Set LLM_BASE_URL, LLM_MODEL, and LLM_API_KEY for FloTorch or another OpenAI-compatible gateway."
        )

    import anthropic  # local import so startup doesn't fail without the key

    skills_line = ", ".join(required_skills) if required_skills else "not specified"
    context_line = f"\nExtra context from hiring manager: {extra_context.strip()}" if extra_context else ""
    role_family = infer_role_family_from_title_and_skills(title, required_skills)
    strategy = build_role_generation_strategy(
        job_title=title,
        experience_level=experience_level,
        required_skills=required_skills,
        role_family=role_family,
    )

    prompt = f"""You are an expert technical recruiter. Write a complete, professional job description for the role below.

Role: {title}
Department: {department or "not specified"}
Location: {location or "not specified"}
Experience level: {experience_level or "not specified"}
Role family: {role_family.value}
Seniority profile: {strategy["label"]}
Required skills: {skills_line}
Tone: {tone}{context_line}

Responsibilities should reflect: {strategy["responsibility_line"]}
Requirements should reflect: {strategy["requirement_line"]}
Role framing should reflect: {strategy["jd_summary_line"]}

Output a well-structured JD with these sections (use markdown headings):
## About the Role
## What You'll Do  (5-7 bullet points)
## What We're Looking For  (5-7 bullet points)
## Nice to Have  (3-4 bullet points)
## Why Join Us

Keep it concise, specific, and compelling. Do not include salary ranges. Do not use generic filler phrases.
Make the technical depth and ownership clearly match the seniority profile."""

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=1500,
        messages=[{"role": "user", "content": prompt}],
    )
    full_text = message.content[0].text.strip()

    # Extract a summary from the first paragraph
    lines = [l.strip() for l in full_text.splitlines() if l.strip()]
    summary_lines = [l for l in lines if not l.startswith("#")][:3]
    summary = " ".join(summary_lines)[:700]

    keywords = extract_keywords_from_jd(full_text, limit=12)
    all_skills = dedupe_preserve_order(required_skills + keywords)

    return {
        "title_snapshot": title,
        "summary": summary,
        "full_text": full_text,
        "skills": all_skills[:12],
        "responsibilities": [],
        "requirements": [],
        "preferred_qualifications": [],
    }


def _extract_short_location_line(clean_lines: list[str]) -> str | None:
    for line in clean_lines[1:5]:
        lowered = line.lower()
        if "@" in line or any(char.isdigit() for char in line):
            continue
        if "," in line and len(line) <= 80:
            return line
    return None


def _extract_headline(clean_lines: list[str]) -> str | None:
    for line in clean_lines[1:5]:
        lowered = line.lower()
        if "@" in line or any(char.isdigit() for char in line):
            continue
        if 4 <= len(line.split()) <= 10:
            return line
    return None


def _extract_education(clean_lines: list[str]) -> list[str]:
    return dedupe_preserve_order(
        [line for line in clean_lines if any(marker in line.lower() for marker in EDUCATION_MARKERS)]
    )[:5]


def _extract_certifications(clean_lines: list[str]) -> list[str]:
    return dedupe_preserve_order(
        [line for line in clean_lines if "cert" in line.lower() or "certificate" in line.lower()]
    )[:5]


def _extract_recent_titles(clean_lines: list[str]) -> list[str]:
    return dedupe_preserve_order(
        [line for line in clean_lines if any(token in line.lower() for token in TITLE_HINTS)]
    )[:5]


def _extract_recent_companies(clean_lines: list[str]) -> list[str]:
    companies: list[str] = []
    for line in clean_lines:
        lowered = line.lower()
        if any(marker in lowered for marker in COMPANY_MARKERS):
            companies.append(line)
            continue
        if " at " in lowered:
            companies.append(line.split(" at ", 1)[1].strip())
    return dedupe_preserve_order(companies)[:5]


def _extract_highlights(clean_lines: list[str]) -> list[str]:
    results = []
    for line in clean_lines:
        lowered = line.lower()
        if len(line) >= 30 and any(marker in lowered for marker in POSITIVE_TRANSCRIPT_MARKERS):
            results.append(line)
    return dedupe_preserve_order(results)[:5]


def parse_resume_text(resume_text: str) -> dict[str, object]:
    if llm_is_configured():
        try:
            payload = _parse_resume_with_openai_compatible_llm(resume_text)
            skills = dedupe_preserve_order([str(item).strip() for item in payload.get("skills", []) if str(item).strip()])
            return {
                "name": payload.get("name"),
                "email": payload.get("email"),
                "phone": payload.get("phone"),
                "headline": payload.get("headline"),
                "location": payload.get("location"),
                "summary": str(payload.get("summary", "")).strip()[:700] if payload.get("summary") else None,
                "skills": skills,
                "years_of_experience": payload.get("years_of_experience"),
                "education": dedupe_preserve_order([str(item).strip() for item in payload.get("education", []) if str(item).strip()])[:5],
                "recent_titles": dedupe_preserve_order([str(item).strip() for item in payload.get("recent_titles", []) if str(item).strip()])[:5],
                "recent_companies": dedupe_preserve_order([str(item).strip() for item in payload.get("recent_companies", []) if str(item).strip()])[:5],
                "certifications": dedupe_preserve_order([str(item).strip() for item in payload.get("certifications", []) if str(item).strip()])[:5],
                "highlights": dedupe_preserve_order([str(item).strip() for item in payload.get("highlights", []) if str(item).strip()])[:5],
                "warnings": dedupe_preserve_order([str(item).strip() for item in payload.get("warnings", []) if str(item).strip()])[:5],
            }
        except Exception:
            pass

    clean_lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", resume_text)
    phone_match = re.search(r"(\+?\d[\d\s().-]{7,}\d)", resume_text)
    years_match = re.search(r"(\d+(?:\.\d+)?)\+?\s+years", resume_text.lower())

    skills = [skill for skill in sorted(KNOWN_SKILLS) if re.search(rf"\b{re.escape(skill)}\b", resume_text.lower())]
    summary = " ".join(clean_lines[:4])[:700] if clean_lines else resume_text[:700]
    education = _extract_education(clean_lines)
    certifications = _extract_certifications(clean_lines)
    recent_titles = _extract_recent_titles(clean_lines)
    recent_companies = _extract_recent_companies(clean_lines)
    highlights = _extract_highlights(clean_lines)
    headline = _extract_headline(clean_lines)
    location = _extract_short_location_line(clean_lines)
    warnings: list[str] = []
    if not skills:
        warnings.append("No known skills were detected by the lightweight parser.")
    if not years_match:
        warnings.append("Years of experience could not be confidently inferred.")

    return {
        "name": clean_lines[0] if clean_lines else None,
        "email": email_match.group(0) if email_match else None,
        "phone": phone_match.group(1) if phone_match else None,
        "headline": headline,
        "location": location,
        "skills": skills,
        "years_of_experience": float(years_match.group(1)) if years_match else None,
        "summary": summary,
        "education": education,
        "recent_titles": recent_titles,
        "recent_companies": recent_companies,
        "certifications": certifications,
        "highlights": highlights,
        "warnings": warnings,
    }


def extract_required_years_from_jd(jd_text: str | None) -> float | None:
    if not jd_text:
        return None
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-to]+\s*(\d+(?:\.\d+)?)\+?\s+years", jd_text.lower())
    if range_match:
        return float(range_match.group(1))

    single_match = re.search(r"(\d+(?:\.\d+)?)\+?\s+years", jd_text.lower())
    if single_match:
        return float(single_match.group(1))
    return None


def compute_candidate_match(
    *,
    job_title: str,
    job_keywords: list[str],
    required_skills: list[str],
    candidate_profile: dict[str, object],
    resume_text: str,
    jd_text: str | None = None,
) -> tuple[float, dict[str, object]]:
    heuristic_breakdown: dict[str, object]
    normalized_resume = resume_text.lower()
    normalized_keywords = [keyword.lower() for keyword in job_keywords]
    matched_keywords = [keyword for keyword in normalized_keywords if keyword in normalized_resume]
    candidate_skills = [str(skill) for skill in candidate_profile.get("skills", [])]
    normalized_target_skills = [skill.lower() for skill in required_skills or job_keywords]
    matched_skills = [
        skill
        for skill in normalized_target_skills
        if skill in {candidate_skill.lower() for candidate_skill in candidate_skills} or skill in normalized_resume
    ]
    coverage_ratio = len(set(matched_keywords)) / max(1, len(set(normalized_keywords)))
    skill_ratio = len(set(matched_skills)) / max(1, len(set(normalized_target_skills)))

    job_title_tokens = {
        token
        for token in normalize_tokens(job_title)
        if len(token) > 2 and token not in STOPWORDS
    }
    title_text = " ".join(
        [
            str(candidate_profile.get("headline") or ""),
            str(candidate_profile.get("summary") or ""),
            " ".join(str(item) for item in candidate_profile.get("recent_titles", [])),
        ]
    ).lower()
    title_matches = [token for token in job_title_tokens if token in title_text]
    title_alignment = len(set(title_matches)) / max(1, len(job_title_tokens))

    required_years = extract_required_years_from_jd(jd_text)
    candidate_years = candidate_profile.get("years_of_experience")
    if isinstance(candidate_years, (int, float)) and required_years:
        experience_alignment = min(1.0, float(candidate_years) / max(required_years, 1.0))
    elif candidate_years:
        experience_alignment = 0.75
    else:
        experience_alignment = 0.45

    completeness_fields = [
        candidate_profile.get("summary"),
        candidate_profile.get("skills"),
        candidate_profile.get("years_of_experience"),
        candidate_profile.get("education"),
        candidate_profile.get("recent_titles"),
        candidate_profile.get("recent_companies"),
        candidate_profile.get("certifications"),
    ]
    completeness = sum(1 for field in completeness_fields if field) / len(completeness_fields)

    score = round(
        min(
            100.0,
            (skill_ratio * 45)
            + (coverage_ratio * 25)
            + (experience_alignment * 15)
            + (title_alignment * 10)
            + (completeness * 5),
        ),
        2,
    )
    breakdown = {
        "job_title": job_title,
        "job_keywords": job_keywords,
        "required_skills": required_skills,
        "matched_skills": sorted(set(matched_skills)),
        "missing_skills": [skill for skill in required_skills if skill.lower() not in set(matched_skills)],
        "matched_keywords": sorted(set(matched_keywords)),
        "missing_keywords": [keyword for keyword in job_keywords if keyword.lower() not in set(matched_keywords)],
        "candidate_skills": candidate_skills,
        "coverage_ratio": round(coverage_ratio, 3),
        "skill_ratio": round(skill_ratio, 3),
        "title_alignment": round(title_alignment, 3),
        "title_matches": sorted(set(title_matches)),
        "required_years": required_years,
        "candidate_years_of_experience": candidate_years,
        "experience_alignment": round(experience_alignment, 3),
        "profile_completeness": round(completeness, 3),
        "resume_highlights": candidate_profile.get("highlights", []),
        "parser_warnings": candidate_profile.get("warnings", []),
    }
    heuristic_breakdown = breakdown
    if llm_is_configured() and jd_text:
        try:
            llm_score, llm_breakdown = _score_candidate_match_with_openai_compatible_llm(
                job_title=job_title,
                job_keywords=job_keywords,
                required_skills=required_skills,
                candidate_profile=candidate_profile,
                resume_text=resume_text,
                jd_text=jd_text,
            )
            blended_score = round((score * 0.45) + (llm_score * 0.55), 2)
            return blended_score, {
                "source": "hybrid",
                "heuristic_score": score,
                "llm_score": llm_score,
                "heuristic": heuristic_breakdown,
                "llm": llm_breakdown,
            }
        except Exception:
            pass

    return score, heuristic_breakdown


def build_pipeline_blueprint(role_family: RoleFamily) -> dict[str, object]:
    if role_family == RoleFamily.ARCHITECT:
        return {
            "role_family": role_family,
            "name": "Architect Hiring Pipeline",
            "description": "Pipeline focused on architecture depth, stakeholder communication, and solution trade-offs.",
            "rounds": [
                {
                    "code": "screen_1",
                    "name": "Screen 1",
                    "stage_type": StageType.SCREENING,
                    "sequence": 1,
                    "duration_minutes": 30,
                    "objective": "Validate core experience, architecture ownership, and communication baseline.",
                    "pass_threshold": 70.0,
                    "agent_name": "screening-agent",
                    "rubric": [{"label": "communication"}, {"label": "ownership"}, {"label": "architecture fit"}],
                },
                {
                    "code": "screen_2",
                    "name": "Screen 2",
                    "stage_type": StageType.SCREENING,
                    "sequence": 2,
                    "duration_minutes": 30,
                    "objective": "Probe system design patterns, trade-off thinking, and stakeholder alignment.",
                    "pass_threshold": 72.0,
                    "agent_name": "screening-agent",
                    "rubric": [{"label": "design reasoning"}, {"label": "trade-offs"}, {"label": "clarity"}],
                },
                {
                    "code": "l1",
                    "name": "L1 Architecture Interview",
                    "stage_type": StageType.INTERVIEW,
                    "sequence": 3,
                    "duration_minutes": 45,
                    "objective": "Assess system decomposition, scalability patterns, and API design quality.",
                    "pass_threshold": 75.0,
                    "agent_name": "architect-agent",
                    "rubric": [{"label": "system decomposition"}, {"label": "scalability"}, {"label": "apis"}],
                },
                {
                    "code": "l2",
                    "name": "L2 Deep Dive",
                    "stage_type": StageType.INTERVIEW,
                    "sequence": 4,
                    "duration_minutes": 60,
                    "objective": "Test platform architecture, observability, resilience, and cloud decisions.",
                    "pass_threshold": 78.0,
                    "agent_name": "architect-agent",
                    "rubric": [{"label": "resilience"}, {"label": "cloud choices"}, {"label": "observability"}],
                },
                {
                    "code": "l3",
                    "name": "L3 Leadership Round",
                    "stage_type": StageType.INTERVIEW,
                    "sequence": 5,
                    "duration_minutes": 45,
                    "objective": "Evaluate influence, mentoring, roadmap decisions, and executive communication.",
                    "pass_threshold": 75.0,
                    "agent_name": "architect-agent",
                    "rubric": [{"label": "leadership"}, {"label": "mentorship"}, {"label": "stakeholder management"}],
                },
            ],
        }

    if role_family == RoleFamily.PYTHON:
        return {
            "role_family": role_family,
            "name": "Python Hiring Pipeline",
            "description": "Pipeline focused on Python fundamentals, backend engineering, and production readiness.",
            "rounds": [
                {
                    "code": "screen_1",
                    "name": "Screen 1",
                    "stage_type": StageType.SCREENING,
                    "sequence": 1,
                    "duration_minutes": 30,
                    "objective": "Validate Python background, delivery scope, and communication clarity.",
                    "pass_threshold": 70.0,
                    "agent_name": "screening-agent",
                    "rubric": [{"label": "python baseline"}, {"label": "clarity"}, {"label": "delivery history"}],
                },
                {
                    "code": "screen_2",
                    "name": "Screen 2",
                    "stage_type": StageType.SCREENING,
                    "sequence": 2,
                    "duration_minutes": 30,
                    "objective": "Probe problem solving, backend fundamentals, and API understanding.",
                    "pass_threshold": 72.0,
                    "agent_name": "screening-agent",
                    "rubric": [{"label": "problem solving"}, {"label": "backend fundamentals"}, {"label": "apis"}],
                },
                {
                    "code": "l1",
                    "name": "L1 Python Interview",
                    "stage_type": StageType.INTERVIEW,
                    "sequence": 3,
                    "duration_minutes": 45,
                    "objective": "Assess Python depth, data structures, testing, and debugging approach.",
                    "pass_threshold": 75.0,
                    "agent_name": "python-agent",
                    "rubric": [{"label": "python depth"}, {"label": "testing"}, {"label": "debugging"}],
                },
                {
                    "code": "l2",
                    "name": "L2 Backend Systems",
                    "stage_type": StageType.INTERVIEW,
                    "sequence": 4,
                    "duration_minutes": 60,
                    "objective": "Assess APIs, database design, performance, and production operations.",
                    "pass_threshold": 78.0,
                    "agent_name": "python-agent",
                    "rubric": [{"label": "apis"}, {"label": "databases"}, {"label": "performance"}],
                },
                {
                    "code": "l3",
                    "name": "L3 Ownership Round",
                    "stage_type": StageType.INTERVIEW,
                    "sequence": 5,
                    "duration_minutes": 45,
                    "objective": "Evaluate ownership, prioritization, incident handling, and cross-team impact.",
                    "pass_threshold": 75.0,
                    "agent_name": "python-agent",
                    "rubric": [{"label": "ownership"}, {"label": "incidents"}, {"label": "collaboration"}],
                },
            ],
        }

    return {
        "role_family": RoleFamily.GENERIC,
        "name": "Generic Hiring Pipeline",
        "description": "Baseline pipeline covering screening, structured interviews, and feedback capture.",
        "rounds": [
            {
                "code": "screen_1",
                "name": "Screen 1",
                "stage_type": StageType.SCREENING,
                "sequence": 1,
                "duration_minutes": 30,
                "objective": "Validate resume fit, communication, and motivation.",
                "pass_threshold": 70.0,
                "agent_name": "screening-agent",
                "rubric": [{"label": "fit"}, {"label": "communication"}],
            },
            {
                "code": "l1",
                "name": "L1 Interview",
                "stage_type": StageType.INTERVIEW,
                "sequence": 2,
                "duration_minutes": 45,
                "objective": "Assess technical or functional competency aligned to the JD.",
                "pass_threshold": 75.0,
                "agent_name": "interview-agent",
                "rubric": [{"label": "competency"}, {"label": "clarity"}],
            },
            {
                "code": "l2",
                "name": "L2 Interview",
                "stage_type": StageType.INTERVIEW,
                "sequence": 3,
                "duration_minutes": 45,
                "objective": "Assess ownership, decision quality, and stretch capability.",
                "pass_threshold": 75.0,
                "agent_name": "interview-agent",
                "rubric": [{"label": "ownership"}, {"label": "decision quality"}],
            },
        ],
    }


def generate_round_questions(
    *,
    job_title: str,
    experience_level: str | None,
    role_family: RoleFamily | None,
    round_name: str,
    round_code: str | None,
    stage_type: StageType,
    round_objective: str | None,
    job_keywords: list[str],
    required_skills: list[str],
    candidate_profile: dict[str, object],
    rubric: list[dict[str, object]] | None = None,
) -> list[dict[str, str]]:
    strategy = build_role_generation_strategy(
        job_title=job_title,
        experience_level=experience_level,
        required_skills=required_skills,
        job_keywords=job_keywords,
        role_family=role_family,
    )

    if llm_is_configured():
        try:
            profile_snapshot = {
                "headline": candidate_profile.get("headline"),
                "summary": candidate_profile.get("summary"),
                "skills": candidate_profile.get("skills", []),
                "years_of_experience": candidate_profile.get("years_of_experience"),
                "recent_titles": candidate_profile.get("recent_titles", []),
                "recent_companies": candidate_profile.get("recent_companies", []),
                "highlights": candidate_profile.get("highlights", []),
            }
            text = _call_openai_compatible_llm(
                system_prompt=(
                    "You are a senior technical interviewer. Generate focused interview questions that map to the round objective,"
                    " job requirements, and candidate background. Return valid JSON only."
                ),
                user_prompt=(
                    "Generate exactly 6 interview questions.\n\n"
                    f"Job title: {job_title}\n"
                    f"Experience level: {experience_level or 'not specified'}\n"
                    f"Role family: {role_family.value if role_family else 'not specified'}\n"
                    f"Candidate seniority profile: {strategy['label']}\n"
                    f"Round name: {round_name}\n"
                    f"Round code: {round_code or 'not specified'}\n"
                    f"Stage type: {stage_type.value}\n"
                    f"Round objective: {round_objective or 'Assess role fit'}\n"
                    f"Job keywords: {json.dumps(job_keywords)}\n"
                    f"Required skills: {json.dumps(required_skills)}\n"
                    f"Rubric: {json.dumps(rubric or [])}\n"
                    f"Candidate profile: {json.dumps(profile_snapshot)}\n\n"
                    "Interview strategy:\n"
                    f"- Screening focus: {strategy['screening_focus']}\n"
                    f"- Interview focus: {strategy['interview_focus']}\n"
                    f"- DSA expectation: {strategy['dsa_expectation']}\n"
                    f"- System design expectation: {strategy['system_design_expectation']}\n"
                    f"- Live exercise: {strategy['live_exercise']}\n"
                    + "".join(f"- {rule}\n" for rule in strategy["question_rules"])
                    + "\n"
                    "Return JSON only in this shape:\n"
                    "{\n"
                    '  "questions": [\n'
                    '    {"question": "...", "expected_signal": "...", "source_context": "resume"}\n'
                    "  ]\n"
                    "}\n\n"
                    "Rules:\n"
                    "- Use source_context values only from: resume, round, jd, rubric, candidate.\n"
                    "- Include a mix of resume/project, skill-depth, rubric, and role-fit questions.\n"
                    "- Keep each question concise and natural for a live interviewer.\n"
                    "- Avoid repeating the same skill twice unless it is critical.\n"
                    "- Make the balance of DSA versus system design match the seniority profile."
                ),
                max_tokens=1400,
            )
            payload = _extract_json_block(text)
            if isinstance(payload, dict) and isinstance(payload.get("questions"), list):
                normalized_questions: list[dict[str, str]] = []
                for item in payload["questions"]:
                    if not isinstance(item, dict):
                        continue
                    question = str(item.get("question", "")).strip()
                    expected_signal = str(item.get("expected_signal", "")).strip()
                    source_context = str(item.get("source_context", "round")).strip().lower()
                    if question:
                        normalized_questions.append(
                            {
                                "question": question,
                                "expected_signal": expected_signal or "Clear evidence tied to the role and round objective.",
                                "source_context": source_context if source_context in {"resume", "round", "jd", "rubric", "candidate"} else "round",
                            }
                        )
                if len(normalized_questions) >= 4:
                    return normalized_questions[:6]
        except Exception:
            pass

    candidate_skills = [str(skill) for skill in candidate_profile.get("skills", [])]
    matched_skills = [skill for skill in required_skills if skill.lower() in {item.lower() for item in candidate_skills}]
    missing_skills = [skill for skill in required_skills if skill.lower() not in {item.lower() for item in candidate_skills}]
    focus_terms = matched_skills[:2] + missing_skills[:2] + [keyword for keyword in job_keywords if keyword not in candidate_skills][:2]
    objective = round_objective or f"Assess fit for {round_name}"
    headline = str(candidate_profile.get("headline") or candidate_profile.get("summary") or "their recent experience")
    recent_titles = ", ".join(str(item) for item in candidate_profile.get("recent_titles", [])[:2])
    rubric_labels = [str(item.get("label")) for item in (rubric or []) if item.get("label")]
    rubric_focus = rubric_labels[:2] or ["decision quality"]
    deep_dive_subject = recent_titles or headline
    design_subject = str(strategy["design_subject"])
    dsa_subject = str(strategy["dsa_subject"])
    track = str(strategy["track"])
    primary_skill = focus_terms[0] if focus_terms else (required_skills[0] if required_skills else job_title)

    if stage_type == StageType.SCREENING:
        questions = [
            {
                "question": f"Give me a concise overview of your background and why it fits the {job_title} role.",
                "expected_signal": "Clear summary, role alignment, and communication quality.",
                "source_context": "resume",
            },
            {
                "question": f"Your resume points to {headline}. Which part of that experience is most relevant for this round?",
                "expected_signal": "Relevant self-positioning with concrete examples.",
                "source_context": "resume",
            },
            {
                "question": f"For this {round_name}, how would you demonstrate your readiness to {objective.lower()}?",
                "expected_signal": "Concise, role-aware reasoning tied to the round objective.",
                "source_context": "round",
            },
        ]
        if track == "architect":
            questions.append(
                {
                    "question": f"Tell me about an architecture decision you owned end to end and the trade-offs you had to defend.",
                    "expected_signal": "Architecture ownership, structured trade-off thinking, and stakeholder clarity.",
                    "source_context": "resume",
                }
            )
        elif track == "fresher":
            questions.append(
                {
                    "question": f"Pick one coding or DSA problem you solved recently. How did you break it down and validate your solution?",
                    "expected_signal": "Problem solving structure, DSA fundamentals, and learning mindset.",
                    "source_context": "candidate",
                }
            )
        else:
            questions.append(
                {
                    "question": f"Tell me about a production problem you solved using {primary_skill}. What options did you consider?",
                    "expected_signal": "Hands-on depth, trade-off quality, and production judgment.",
                    "source_context": "jd",
                }
            )
        questions.append(
            {
                "question": f"This role will need strength in {rubric_focus[0]}. Can you share a concrete example that shows it?",
                "expected_signal": f"Evidence of {rubric_focus[0]} with clear ownership and outcome.",
                "source_context": "rubric",
            }
        )
        questions.append(
            {
                "question": "What kind of problems do you want to solve next, and how does this role fit that direction?",
                "expected_signal": "Reflection, motivation, and alignment with the role.",
                "source_context": "candidate",
            }
        )
        return questions[:6]

    if track == "architect":
        return [
            {
                "question": f"Walk me through the most complex architecture you have led that is relevant to the {job_title} role.",
                "expected_signal": "System scope, ownership, and business impact.",
                "source_context": "resume",
            },
            {
                "question": f"Let's design {design_subject} live. How would you decompose it, define service boundaries, and manage scale?",
                "expected_signal": "Structured live design, service decomposition, and scalability reasoning.",
                "source_context": "round",
            },
            {
                "question": "How would you trade off consistency, latency, cost, and operational simplicity in that design?",
                "expected_signal": "Nuanced trade-off thinking grounded in real-world constraints.",
                "source_context": "jd",
            },
            {
                "question": "What observability, resilience, and security guardrails would you insist on before launch?",
                "expected_signal": "Operational readiness, risk management, and platform thinking.",
                "source_context": "rubric",
            },
            {
                "question": "Tell me about a time you had to align multiple teams around an architecture decision they did not all agree with.",
                "expected_signal": "Influence, communication, and governance without losing execution momentum.",
                "source_context": "candidate",
            },
            {
                "question": "What architecture decision would you approach differently today, and what changed in your thinking?",
                "expected_signal": "Reflection, learning, and mature technical judgment.",
                "source_context": "candidate",
            },
        ]

    if track == "fresher":
        return [
            {
                "question": f"Walk me through the project or internship experience that best prepares you for the {job_title} role.",
                "expected_signal": "Clear explanation of contribution, fundamentals, and learning.",
                "source_context": "resume",
            },
            {
                "question": f"Let's do a live problem-solving exercise. How would you {dsa_subject} and which data structures would you choose first?",
                "expected_signal": "Correct DSA instincts, structured thinking, and clear communication.",
                "source_context": "round",
            },
            {
                "question": "How would you test that solution, and how would you improve its time and space complexity if needed?",
                "expected_signal": "Testing discipline, debugging habits, and optimization awareness.",
                "source_context": "round",
            },
            {
                "question": f"Tell me about a time you got stuck while working with {primary_skill}. How did you recover and learn from it?",
                "expected_signal": "Coachability, persistence, and practical problem solving.",
                "source_context": "jd",
            },
            {
                "question": f"If we asked you to sketch a simple version of {design_subject}, what are the main components you would start with?",
                "expected_signal": "Basic decomposition and reasoning without requiring advanced architecture depth.",
                "source_context": "round",
            },
            {
                "question": "What is one engineering habit you are actively trying to strengthen right now?",
                "expected_signal": "Self-awareness, growth mindset, and discipline.",
                "source_context": "candidate",
            },
        ]

    if track == "senior":
        return [
            {
                "question": f"Walk me through a recent initiative where you led both delivery and technical direction for a system relevant to the {job_title} role.",
                "expected_signal": "Leadership, technical depth, and end-to-end ownership.",
                "source_context": "resume",
            },
            {
                "question": f"Give me a coding or debugging example where you had to {dsa_subject} under production constraints.",
                "expected_signal": "Strong coding fundamentals applied to real constraints.",
                "source_context": "jd",
            },
            {
                "question": f"Let's design {design_subject} live. How would you justify the architecture, data flow, and failure handling?",
                "expected_signal": "Clear live design, trade-offs, and operational judgment.",
                "source_context": "round",
            },
            {
                "question": f"This round emphasizes {rubric_focus[0]}. Tell me about a decision where you had to balance speed, quality, and long-term maintainability.",
                "expected_signal": f"Evidence of {rubric_focus[0]} with mature trade-off reasoning.",
                "source_context": "rubric",
            },
            {
                "question": "Tell me about a time you raised the engineering bar for the team through mentoring, reviews, or incident handling.",
                "expected_signal": "Leadership, influence, and durable team impact.",
                "source_context": "candidate",
            },
            {
                "question": "What is one system or technical decision you would approach differently today, and why?",
                "expected_signal": "Reflection, learning, and senior-level judgment.",
                "source_context": "candidate",
            },
        ]

    return [
        {
            "question": f"Walk me through the most relevant project that prepares you for the {job_title} role.",
            "expected_signal": "Clear ownership, implementation depth, and business impact.",
            "source_context": "resume",
        },
        {
            "question": f"Let's do a deeper dive into {deep_dive_subject}. What decisions did you make and why?",
            "expected_signal": "Trade-off quality, technical depth, and ownership.",
            "source_context": "resume",
        },
        {
            "question": f"Let's do a live problem-solving exercise. How would you {dsa_subject}?",
            "expected_signal": "Structured coding approach and strong DSA reasoning.",
            "source_context": "round",
        },
        {
            "question": f"Now design {design_subject} live and explain the trade-offs you would make first.",
            "expected_signal": "System design structure, prioritization, and clarity.",
            "source_context": "round",
        },
        {
            "question": f"Tell me about a time you used {primary_skill} in production and what trade-offs you made.",
            "expected_signal": f"Hands-on depth in {primary_skill} and practical reasoning.",
            "source_context": "jd",
        },
        {
            "question": "What is one technical decision you would approach differently today, and why?",
            "expected_signal": "Reflection, growth mindset, and alignment with the role.",
            "source_context": "candidate",
        },
    ]


def build_interview_agent_brief(
    *,
    candidate_name: str,
    job_title: str,
    experience_level: str | None,
    jd_text: str | None,
    required_skills: list[str],
    job_keywords: list[str],
    round_name: str,
    round_code: str,
    stage_type: StageType,
    role_family: RoleFamily | None,
    agent_name: str | None,
    duration_minutes: int,
    objective: str | None,
    rubric: list[dict[str, object]],
    candidate_profile: dict[str, object],
    suggested_questions: list[dict[str, str]],
) -> dict[str, object]:
    strategy = build_role_generation_strategy(
        job_title=job_title,
        experience_level=experience_level,
        required_skills=required_skills,
        job_keywords=job_keywords,
        role_family=role_family,
    )
    candidate_skills = [str(skill) for skill in candidate_profile.get("skills", [])]
    matched_skills = [skill for skill in required_skills if skill.lower() in {item.lower() for item in candidate_skills}]
    missing_skills = [skill for skill in required_skills if skill.lower() not in {item.lower() for item in candidate_skills}]
    focus_areas = dedupe_preserve_order(
        [str(candidate_profile.get("headline") or "").strip()]
        + [str(strategy["label"])]
        + matched_skills[:2]
        + missing_skills[:2]
        + [str(objective or "").strip()]
    )
    focus_areas = [item for item in focus_areas if item]

    scoring_dimensions = [str(item.get("label")) for item in rubric if item.get("label")]
    jd_snapshot = {
        "required_skills": required_skills,
        "keywords": job_keywords[:8],
        "summary": " ".join((jd_text or "").splitlines()[:3])[:500] if jd_text else None,
    }
    candidate_snapshot = {
        "headline": candidate_profile.get("headline"),
        "summary": candidate_profile.get("summary"),
        "years_of_experience": candidate_profile.get("years_of_experience"),
        "skills": candidate_skills,
        "recent_titles": candidate_profile.get("recent_titles", []),
        "recent_companies": candidate_profile.get("recent_companies", []),
        "highlights": candidate_profile.get("highlights", []),
        "warnings": candidate_profile.get("warnings", []),
    }

    mode_label = "screening" if stage_type == StageType.SCREENING else "interview"
    interviewer_prompt = (
        f"You are the {agent_name or 'interview-agent'} running the {round_name} ({mode_label}) for {candidate_name}. "
        f"Assess fit for the {job_title} role. Keep the conversation within {duration_minutes} minutes. "
        f"Focus on: {', '.join(focus_areas[:4]) or objective or round_name}. "
        f"Use the resume, live JD, and round rubric together. "
        f"Probe depth, ask for specific examples, and score against: {', '.join(scoring_dimensions) or 'overall fit'}. "
        f"Interview strategy: {strategy['brief_hint']} "
        f"Live exercise guidance: {strategy['live_exercise']}"
    )

    completion_checklist = [
        "Cover the round objective and required skills relevant to this stage.",
        "Validate at least one strong-fit area and one risk or gap area.",
        "Capture evidence for each scoring dimension before closing.",
    ]
    if stage_type == StageType.SCREENING:
        completion_checklist.append("Confirm communication quality, motivation, and baseline role fit.")
    else:
        completion_checklist.append("Test decision quality, depth, and trade-off reasoning with follow-up questions.")
    if str(strategy["dsa_expectation"]) == "required":
        completion_checklist.append("Validate coding or DSA fundamentals clearly before closing the round.")
    if str(strategy["system_design_expectation"]) in {"required", "primary"}:
        completion_checklist.append("Run a live design discussion and capture trade-offs, constraints, and failure modes.")

    return {
        "candidate_name": candidate_name,
        "job_title": job_title,
        "round_name": round_name,
        "round_code": round_code,
        "stage_type": stage_type,
        "agent_name": agent_name,
        "duration_minutes": duration_minutes,
        "objective": objective,
        "focus_areas": focus_areas,
        "candidate_snapshot": candidate_snapshot,
        "jd_snapshot": jd_snapshot,
        "scoring_dimensions": scoring_dimensions,
        "suggested_questions": suggested_questions,
        "interviewer_prompt": interviewer_prompt,
        "completion_checklist": completion_checklist,
    }


def analyze_transcript(raw_text: str) -> dict[str, object]:
    if llm_is_configured():
        try:
            return _analyze_transcript_with_openai_compatible_llm(raw_text)
        except Exception:
            pass

    sentences = [segment.strip() for segment in re.split(r"[.\n]", raw_text) if segment.strip()]
    highlights = [
        sentence for sentence in sentences if any(marker in sentence.lower() for marker in POSITIVE_TRANSCRIPT_MARKERS)
    ]
    risk_flags = [
        sentence for sentence in sentences if any(marker in sentence.lower() for marker in NEGATIVE_TRANSCRIPT_MARKERS)
    ]
    summary_parts = highlights[:3] if highlights else sentences[:3]
    summary = ". ".join(summary_parts)[:800]

    word_count = len(normalize_tokens(raw_text))
    sentence_count = len(sentences)
    quality_score = round(
        min(
            100.0,
            (min(word_count, 400) / 400) * 60
            + min(sentence_count, 25) * 1.2
            + min(len(highlights), 5) * 4
            + min(len(risk_flags), 5) * 2,
        ),
        2,
    )
    return {
        "summary": summary,
        "highlights": highlights[:5],
        "risk_flags": risk_flags[:5],
        "quality_score": quality_score,
        "low_quality_flagged": quality_score < 35 or word_count < 60,
    }


def score_interview_transcript(
    raw_text: str,
    objective: str | None,
    required_keywords: list[str],
) -> tuple[float, dict[str, object]]:
    if llm_is_configured():
        try:
            return _score_transcript_with_openai_compatible_llm(
                raw_text=raw_text,
                objective=objective,
                required_keywords=required_keywords,
            )
        except Exception:
            pass

    lowered = raw_text.lower()
    keyword_hits = [keyword for keyword in required_keywords if keyword.lower() in lowered]
    positive_hits = sum(1 for marker in POSITIVE_TRANSCRIPT_MARKERS if marker in lowered)
    negative_hits = sum(1 for marker in NEGATIVE_TRANSCRIPT_MARKERS if marker in lowered)

    keyword_ratio = len(set(keyword_hits)) / max(1, len(set(required_keywords)))
    score = 55 + (keyword_ratio * 25) + (positive_hits * 4) - (negative_hits * 8)
    bounded_score = round(max(0.0, min(100.0, score)), 2)

    return bounded_score, {
        "objective": objective,
        "keyword_hits": sorted(set(keyword_hits)),
        "keyword_coverage": round(keyword_ratio, 3),
        "positive_markers": positive_hits,
        "negative_markers": negative_hits,
    }


def slugify_feedback_key(label: str, fallback_index: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return slug or f"section_{fallback_index}"


def normalize_feedback_template_sections(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized_sections: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    for index, raw_section in enumerate(sections, start=1):
        section = dict(raw_section)
        label = str(section.get("label") or section.get("name") or f"Section {index}").strip()
        if not label:
            raise ValueError("Feedback template sections must include a label.")

        inferred_type = "rating" if ("weight" in section or "scale_min" in section or "scale_max" in section) else "text"
        section_type = str(section.get("type") or inferred_type).strip().lower()
        if section_type not in FEEDBACK_SECTION_TYPES:
            raise ValueError(f"Unsupported feedback section type: {section_type}.")

        key = str(section.get("key") or slugify_feedback_key(label, index)).strip().lower()
        if not key:
            raise ValueError("Feedback template sections must include a key or label.")
        if key in seen_keys:
            raise ValueError(f"Duplicate feedback section key detected: {key}.")
        seen_keys.add(key)

        required = bool(section["required"]) if "required" in section else section_type in {"rating", "recommendation"}
        normalized_section: dict[str, Any] = {
            **section,
            "key": key,
            "label": label,
            "type": section_type,
            "required": required,
        }

        if section_type == "rating":
            weight = float(section.get("weight", 1.0))
            if weight <= 0:
                raise ValueError(f"Feedback section '{label}' must have a positive weight.")
            scale_min = int(section.get("scale_min", 1))
            scale_max = int(section.get("scale_max", 5))
            if scale_max <= scale_min:
                raise ValueError(f"Feedback section '{label}' must have scale_max greater than scale_min.")
            normalized_section["weight"] = weight
            normalized_section["scale_min"] = scale_min
            normalized_section["scale_max"] = scale_max

        normalized_sections.append(normalized_section)

    return normalized_sections


def evaluate_feedback_response_payload(
    *,
    template_sections: list[dict[str, Any]],
    answers: dict[str, Any],
    recommendation: str | None,
    overall_score: float | None,
    require_complete: bool,
) -> dict[str, Any]:
    known_keys = {str(section["key"]) for section in template_sections}
    normalized_answers: dict[str, Any] = {}
    resolved_recommendation = recommendation.strip() if isinstance(recommendation, str) and recommendation.strip() else None
    weighted_scores: list[tuple[float, float]] = []

    for section in template_sections:
        key = str(section["key"])
        label = str(section["label"])
        section_type = str(section["type"])
        is_required = bool(section.get("required"))
        value = answers.get(key)

        if section_type == "rating":
            if value is None:
                if require_complete and is_required:
                    raise ValueError(f"Missing required rating for '{label}'.")
                continue

            comment: str | None = None
            score_value = value
            if isinstance(value, dict):
                score_value = value.get("score")
                raw_comment = value.get("comment")
                comment = str(raw_comment).strip() if raw_comment is not None and str(raw_comment).strip() else None

            try:
                numeric_score = float(score_value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Feedback rating for '{label}' must be numeric.") from exc

            scale_min = float(section.get("scale_min", 1))
            scale_max = float(section.get("scale_max", 5))
            if numeric_score < scale_min or numeric_score > scale_max:
                raise ValueError(
                    f"Feedback rating for '{label}' must be between {scale_min:g} and {scale_max:g}."
                )

            normalized_rating = round(((numeric_score - scale_min) / (scale_max - scale_min)) * 100, 2)
            weight = float(section.get("weight", 1.0))
            weighted_scores.append((normalized_rating, weight))
            normalized_answers[key] = {"score": numeric_score}
            if comment:
                normalized_answers[key]["comment"] = comment
            continue

        if section_type == "recommendation":
            if value is not None and not resolved_recommendation and str(value).strip():
                resolved_recommendation = str(value).strip()
            if require_complete and is_required and not resolved_recommendation:
                raise ValueError(f"Missing required recommendation for '{label}'.")
            if value is not None:
                normalized_answers[key] = str(value).strip()
            continue

        if value is None:
            if require_complete and is_required:
                raise ValueError(f"Missing required response for '{label}'.")
            continue

        text_value = str(value).strip()
        if require_complete and is_required and not text_value:
            raise ValueError(f"Missing required response for '{label}'.")
        normalized_answers[key] = text_value

    for key, value in answers.items():
        if key not in known_keys:
            normalized_answers[key] = value

    computed_score = overall_score
    if weighted_scores:
        total_weight = sum(weight for _, weight in weighted_scores)
        computed_score = round(sum(score * weight for score, weight in weighted_scores) / total_weight, 2)

    if require_complete and computed_score is None:
        raise ValueError("Submitted feedback must include at least one scored rating or an overall score.")

    return {
        "answers": normalized_answers,
        "overall_score": computed_score,
        "recommendation": resolved_recommendation,
    }


def calculate_feedback_gate(
    *,
    pass_threshold: float | None,
    required_submissions: int,
    submitted_scores: list[float],
) -> dict[str, Any]:
    submitted_submissions = len(submitted_scores)
    pending_submissions = max(0, required_submissions - submitted_submissions)
    aggregate_score = round(sum(submitted_scores) / submitted_submissions, 2) if submitted_submissions else None

    if pending_submissions > 0:
        status_value = "feedback_pending"
    elif pass_threshold is not None and (aggregate_score is None or aggregate_score < pass_threshold):
        status_value = "below_threshold"
    else:
        status_value = "ready_to_advance"

    notes: list[str] = []
    if pass_threshold is None:
        notes.append("No pass threshold is configured for this round.")

    meets_threshold: bool | None
    if aggregate_score is None:
        meets_threshold = None
    elif pass_threshold is None:
        meets_threshold = True
    else:
        meets_threshold = aggregate_score >= pass_threshold

    can_advance = pending_submissions == 0 and (pass_threshold is None or bool(meets_threshold))

    return {
        "required_submissions": required_submissions,
        "submitted_submissions": submitted_submissions,
        "pending_submissions": pending_submissions,
        "aggregate_score": aggregate_score,
        "pass_threshold": pass_threshold,
        "meets_threshold": meets_threshold,
        "can_advance": can_advance,
        "status": status_value,
        "notes": notes,
    }


class UploadValidationError(ValueError):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def save_upload(
    upload: UploadFile,
    folder: str,
    *,
    allowed_extensions: set[str] | None = None,
    max_size_bytes: int | None = None,
) -> dict[str, object]:
    target_dir = Path(settings.storage_root) / folder
    target_dir.mkdir(parents=True, exist_ok=True)

    original_name = upload.filename or "upload.bin"
    suffix = Path(original_name).suffix.lower()
    if allowed_extensions is not None and suffix not in allowed_extensions:
        allowed_list = ", ".join(sorted(allowed_extensions))
        raise UploadValidationError(
            f"Unsupported file type '{suffix or 'unknown'}'. Allowed file types: {allowed_list}."
        )

    stored_name = f"{uuid4().hex}{suffix}"
    data = upload.file.read()
    if max_size_bytes is not None and len(data) > max_size_bytes:
        max_size_mb = round(max_size_bytes / (1024 * 1024), 2)
        raise UploadValidationError(f"File is too large. Maximum supported size is {max_size_mb:g} MB.")

    target_path = target_dir / stored_name
    target_path.write_bytes(data)

    extracted_text = extract_text_from_bytes(data, original_name, upload.content_type)

    return {
        "original_name": original_name,
        "stored_name": stored_name,
        "stored_path": str(target_path),
        "content_type": upload.content_type,
        "size_bytes": len(data),
        "extracted_text": extracted_text,
    }


def extract_text_from_bytes(data: bytes, filename: str, content_type: str | None) -> str | None:
    suffix = Path(filename).suffix.lower()
    normalized_content_type = (content_type or "").lower()
    is_text = normalized_content_type.startswith("text/") or suffix in {".txt", ".md", ".csv", ".json"}

    if suffix == ".docx" or normalized_content_type == DOCX_CONTENT_TYPE:
        return _extract_docx_text(data)
    if suffix == ".pdf" or normalized_content_type == PDF_CONTENT_TYPE:
        return _extract_pdf_text(data)
    if not is_text:
        return None

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="ignore")


def _extract_docx_text(data: bytes) -> str | None:
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            xml_bytes = archive.read("word/document.xml")
    except (BadZipFile, KeyError, ValueError):
        return None

    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError:
        return None

    paragraphs: list[str] = []
    for paragraph in root.findall(".//w:p", WORDPROCESSINGML_NAMESPACE):
        parts: list[str] = []
        for node in paragraph.iter():
            tag = node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""
            if tag == "t" and node.text:
                parts.append(node.text)
            elif tag == "tab":
                parts.append("\t")
            elif tag in {"br", "cr"}:
                parts.append("\n")
        text = "".join(parts).strip()
        if text:
            paragraphs.append(text)

    extracted = "\n".join(paragraphs).strip()
    return extracted or None


def _extract_pdf_text(data: bytes) -> str | None:
    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(data))
            page_text = [(page.extract_text() or "").strip() for page in reader.pages]
            combined = "\n".join(text for text in page_text if text).strip()
            if combined:
                return combined
        except Exception:
            pass

    fragments: list[str] = []
    candidate_streams = [data] + _inflate_pdf_streams(data)
    for stream in candidate_streams:
        fragments.extend(_extract_pdf_string_fragments(stream))

    combined = "\n".join(fragment.strip() for fragment in fragments if fragment.strip())
    combined = re.sub(r"\n{3,}", "\n\n", combined).strip()
    return combined or None


def _inflate_pdf_streams(data: bytes) -> list[bytes]:
    streams: list[bytes] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
        raw_stream = match.group(1).strip(b"\r\n")
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                streams.append(zlib.decompress(raw_stream, wbits))
                break
            except zlib.error:
                continue
    return streams


def _extract_pdf_string_fragments(stream: bytes) -> list[str]:
    fragments: list[str] = []

    for chunk in re.findall(rb"\((?:\\.|[^\\()])*\)\s*Tj", stream):
        literal = chunk.rsplit(b")", 1)[0][1:]
        decoded = _decode_pdf_literal(literal)
        if decoded:
            fragments.append(decoded)

    for array_chunk in re.findall(rb"\[(.*?)\]\s*TJ", stream, re.DOTALL):
        array_fragments = [
            _decode_pdf_literal(match[1:-1])
            for match in re.findall(rb"\((?:\\.|[^\\()])*\)", array_chunk)
        ]
        combined = "".join(fragment for fragment in array_fragments if fragment)
        if combined:
            fragments.append(combined)

    if fragments:
        return fragments

    ascii_fallback = [
        match.decode("latin-1", errors="ignore").strip()
        for match in re.findall(rb"[A-Za-z][A-Za-z0-9@,.:;_/\-+() ]{8,}", stream)
    ]
    return dedupe_preserve_order([fragment for fragment in ascii_fallback if fragment])


def is_image_only_pdf(data: bytes) -> bool:
    """Return True if the PDF contains no extractable text (likely image-only scan)."""
    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(data))
            for page in reader.pages:
                text = (page.extract_text() or "").strip()
                if text:
                    return False
            return True
        except Exception:
            pass
    # Fallback: check for text operators in raw PDF streams
    streams = _inflate_pdf_streams(data)
    for stream in streams:
        if re.search(rb"[A-Za-z][A-Za-z0-9]{3,}", stream):
            return False
    return True


def compute_resume_content_hash(resume_text: str) -> str:
    """Return a short hash of the resume text for duplicate detection."""
    import hashlib
    normalized = re.sub(r"\s+", " ", resume_text.lower().strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]


def detect_duplicate_candidates(
    *,
    email: str | None,
    content_hash: str | None,
    existing_candidates: list[Any],
) -> list[dict[str, Any]]:
    """Return list of duplicates found by email match or content hash match.

    Works with both ORM model instances (attribute access) and plain dicts.
    """
    duplicates: list[dict[str, Any]] = []
    for candidate in existing_candidates:
        c_id = getattr(candidate, "id", None) or (candidate.get("id") if isinstance(candidate, dict) else None)
        c_email = getattr(candidate, "email", None) or (candidate.get("email") if isinstance(candidate, dict) else None)
        c_hash = getattr(candidate, "content_hash", None) or (candidate.get("content_hash") if isinstance(candidate, dict) else None)
        if email and c_email and c_email.lower() == email.lower():
            duplicates.append({"candidate_id": c_id, "email": c_email, "match_type": "email"})
            continue
        if content_hash and c_hash and c_hash == content_hash:
            duplicates.append({"candidate_id": c_id, "content_hash": c_hash, "match_type": "content_hash"})
    return duplicates


def generate_follow_up_questions(
    *,
    original_question: str,
    candidate_answer: str,
    job_title: str,
    round_name: str,
    count: int = 2,
) -> list[str]:
    """Generate contextual follow-up questions from the candidate's captured answer."""
    if llm_is_configured():
        try:
            text = _call_openai_compatible_llm(
                system_prompt=(
                    "You are an expert interviewer. Generate sharp follow-up questions that deepen evidence gathering."
                    " Return valid JSON only."
                ),
                user_prompt=(
                    f"Original question: {original_question}\n"
                    f"Candidate answer: {candidate_answer}\n"
                    f"Job title: {job_title}\n"
                    f"Round name: {round_name}\n"
                    f"Count: {count}\n\n"
                    "Return JSON only in this shape:\n"
                    '{ "follow_ups": ["question 1", "question 2"] }\n\n'
                    "Rules:\n"
                    "- Ask short, natural follow-ups.\n"
                    "- Focus on depth, trade-offs, ownership, and outcome.\n"
                    "- Avoid repeating the original question."
                ),
                max_tokens=400,
            )
            payload = _extract_json_block(text)
            if isinstance(payload, dict) and isinstance(payload.get("follow_ups"), list):
                follow_ups = dedupe_preserve_order(
                    [str(item).strip() for item in payload["follow_ups"] if str(item).strip()]
                )
                if follow_ups:
                    return follow_ups[:count]
        except Exception:
            pass

    answer_lower = candidate_answer.lower()
    follow_ups: list[str] = []

    # Extract key nouns/topics from answer for contextual follow-ups
    tokens = normalize_tokens(candidate_answer)
    key_terms = [
        token for token in tokens
        if len(token) > 3
        and token not in STOPWORDS
        and token not in {"that", "this", "with", "from", "have", "they", "what", "when", "where", "which"}
    ][:3]

    # Depth probe
    if any(marker in answer_lower for marker in POSITIVE_TRANSCRIPT_MARKERS):
        follow_ups.append(
            f"You mentioned {key_terms[0] if key_terms else 'that work'} — what was the biggest challenge you faced and how did you resolve it?"
        )
    else:
        follow_ups.append(
            f"Can you walk me through a concrete example of that in the context of {job_title}?"
        )

    # Trade-off or scale probe
    if key_terms:
        follow_ups.append(
            f"How did you decide on that approach for {key_terms[0]}? Were there alternatives you considered?"
        )
    else:
        follow_ups.append(
            f"What trade-offs did you make in that situation and how did it affect the outcome?"
        )

    # Outcome probe
    if len(follow_ups) < count:
        follow_ups.append(
            f"What was the measurable outcome of that work, and what would you do differently today?"
        )

    return follow_ups[:count]


def infer_question_category(question: str, source_context: str | None) -> str:
    """Infer QuestionCategory from question text and source context."""
    from app.enums import QuestionCategory
    q_lower = question.lower()
    ctx = (source_context or "").lower()

    if ctx == "rubric" or any(kw in q_lower for kw in ("tell me about a time", "describe a situation", "give an example of")):
        return QuestionCategory.BEHAVIOURAL
    if ctx == "resume" or any(kw in q_lower for kw in ("your project", "your background", "your experience", "resume")):
        return QuestionCategory.RESUME_PROJECT_BASED
    if any(kw in q_lower for kw in ("how would you", "imagine", "suppose", "scenario", "what if")):
        return QuestionCategory.SCENARIO_BASED
    return QuestionCategory.TECHNICAL


def build_notification_body(
    *,
    event: str,
    candidate_name: str,
    job_title: str,
    extra: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Return (subject, body) for a notification event."""
    extra = extra or {}
    if event == "application_received":
        subject = f"Application received — {job_title}"
        body = (
            f"Dear {candidate_name},\n\n"
            f"Thank you for applying for the {job_title} position. "
            f"We have received your application and will be in touch shortly.\n\n"
            f"Best regards,\nThe Hiring Team"
        )
    elif event == "shortlisted":
        subject = f"You have been shortlisted — {job_title}"
        body = (
            f"Dear {candidate_name},\n\n"
            f"Congratulations! You have been shortlisted for the {job_title} role. "
            f"Our team will reach out to schedule your next steps.\n\n"
            f"Best regards,\nThe Hiring Team"
        )
    elif event == "interview_scheduled":
        scheduled_at = extra.get("scheduled_at", "TBD")
        round_name = extra.get("round_name", "Interview")
        subject = f"Interview scheduled — {round_name} for {job_title}"
        body = (
            f"Dear {candidate_name},\n\n"
            f"Your {round_name} for the {job_title} role has been scheduled for {scheduled_at}. "
            f"Please confirm your availability.\n\n"
            f"Recording consent: You have consented to recording and AI analysis of this session.\n\n"
            f"Best regards,\nThe Hiring Team"
        )
    elif event == "outcome_communicated":
        outcome = extra.get("outcome", "")
        if outcome == "hire":
            subject = f"Congratulations — Offer for {job_title}"
            body = (
                f"Dear {candidate_name},\n\n"
                f"We are delighted to inform you that we would like to extend an offer for the {job_title} role. "
                f"Our team will be in touch with further details.\n\n"
                f"Best regards,\nThe Hiring Team"
            )
        else:
            subject = f"Application update — {job_title}"
            body = (
                f"Dear {candidate_name},\n\n"
                f"Thank you for your interest in the {job_title} role and for the time you invested in our process. "
                f"After careful consideration, we will not be moving forward with your application at this time. "
                f"We appreciate your effort and wish you the best in your search.\n\n"
                f"Best regards,\nThe Hiring Team"
            )
    elif event == "feedback_reminder":
        subject = f"Feedback reminder — {job_title}"
        body = (
            f"Dear {candidate_name},\n\n"
            f"This is a reminder to submit your feedback for the {job_title} interview. "
            f"Please complete your feedback form at your earliest convenience.\n\n"
            f"Best regards,\nThe Hiring Team"
        )
    else:
        subject = f"HireIQ notification — {job_title}"
        body = f"Dear {candidate_name},\n\nThis is a notification regarding the {job_title} role.\n\nBest regards,\nThe Hiring Team"

    return subject, body


def build_qa_log(question_items: list[Any]) -> dict[str, Any]:
    """Build a structured Q&A log from question items."""
    entries = []
    for item in question_items:
        entries.append({
            "question_id": item.id,
            "sequence": item.sequence,
            "question": item.question,
            "category": item.category,
            "source_context": item.source_context,
            "answer": item.answer,
            "answered_at": item.answered_at,
            "is_skipped": item.is_skipped,
            "is_replaced": item.is_replaced,
            "is_interviewer_added": item.is_interviewer_added,
            "follow_ups": item.follow_ups or [],
        })
    answered_count = sum(1 for item in question_items if item.answer)
    skipped_count = sum(1 for item in question_items if item.is_skipped)
    return {
        "entries": entries,
        "total_questions": len(question_items),
        "answered_count": answered_count,
        "skipped_count": skipped_count,
    }


def write_audit_log(
    db: Any,
    *,
    action: Any,
    actor_name: str | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    change_summary: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Append an immutable audit log entry."""
    from app.models import AuditLog
    log_entry = AuditLog(
        action=action,
        actor_name=actor_name,
        actor_email=actor_email,
        actor_role=actor_role,
        entity_type=entity_type,
        entity_id=entity_id,
        change_summary=change_summary,
        extra=extra or {},
    )
    db.add(log_entry)


def build_analytics_summary(
    *,
    jobs: list[Any],
    candidates: list[Any],
    sessions: list[Any],
) -> dict[str, Any]:
    """Compute analytics summary from raw model lists."""
    total_jobs = len(jobs)
    total_candidates = len(candidates)
    total_sessions = len(sessions)

    match_scores = [c.total_match_score for c in candidates if c.total_match_score is not None]
    avg_match = round(sum(match_scores) / len(match_scores), 2) if match_scores else None

    status_counts: dict[str, int] = {}
    for c in candidates:
        key = str(c.status)
        status_counts[key] = status_counts.get(key, 0) + 1

    hired = status_counts.get("hired", 0)
    rejected = status_counts.get("rejected", 0)
    on_hold = sum(1 for c in candidates if getattr(c, "is_on_hold", False))

    # Per-round pass rates
    round_stats: dict[str, dict[str, int]] = {}
    for session in sessions:
        if not session.round_definition:
            continue
        round_name = session.round_definition.name
        if round_name not in round_stats:
            round_stats[round_name] = {"total": 0, "passed": 0}
        round_stats[round_name]["total"] += 1
        if session.score is not None and session.round_definition.pass_threshold is not None:
            if session.score >= session.round_definition.pass_threshold:
                round_stats[round_name]["passed"] += 1

    per_round = [
        {
            "round_name": name,
            "total": stats["total"],
            "passed": stats["passed"],
            "pass_rate": round(stats["passed"] / max(1, stats["total"]) * 100, 1),
        }
        for name, stats in round_stats.items()
    ]

    # Feedback SLA compliance (sessions with feedback submitted within 24h of ending)
    compliant = 0
    sla_total = 0
    from datetime import timedelta
    for session in sessions:
        if session.ended_at and session.feedback_responses:
            sla_total += 1
            for resp in session.feedback_responses:
                if resp.status == "submitted" and resp.submitted_at:
                    if (resp.submitted_at - session.ended_at) <= timedelta(hours=24):
                        compliant += 1
                        break

    sla_rate = round(compliant / max(1, sla_total) * 100, 1) if sla_total else None
    avg_sessions = round(total_sessions / max(1, total_candidates), 2) if total_candidates else None

    return {
        "total_jobs": total_jobs,
        "total_candidates": total_candidates,
        "total_sessions": total_sessions,
        "avg_match_score": avg_match,
        "hired_count": hired,
        "rejected_count": rejected,
        "on_hold_count": on_hold,
        "stage_distribution": status_counts,
        "per_round_pass_rates": per_round,
        "feedback_sla_compliance_rate": sla_rate,
        "avg_sessions_per_candidate": avg_sessions,
    }


def build_gdpr_export(candidate: Any, sessions: list[Any]) -> dict[str, Any]:
    """Build a GDPR data export package for a candidate."""
    profile = candidate.latest_resume_profile
    export: dict[str, Any] = {
        "candidate": {
            "id": candidate.id,
            "full_name": candidate.full_name,
            "email": candidate.email,
            "phone": candidate.phone,
            "linkedin_url": candidate.linkedin_url,
            "notice_period": candidate.notice_period,
            "availability_date": str(candidate.availability_date) if candidate.availability_date else None,
            "expected_compensation": candidate.expected_compensation,
            "location_preference": candidate.location_preference,
            "applied_via_portal": candidate.applied_via_portal,
            "consent_recording": candidate.consent_recording,
            "consent_ai_analysis": candidate.consent_ai_analysis,
            "consent_answer_capture": candidate.consent_answer_capture,
            "consent_given_at": str(candidate.consent_given_at) if candidate.consent_given_at else None,
            "status": str(candidate.status),
            "total_match_score": candidate.total_match_score,
            "created_at": str(candidate.created_at),
        },
        "resume_profile": {
            "skills": profile.skills if profile else [],
            "years_of_experience": profile.years_of_experience if profile else None,
            "education": profile.education if profile else [],
            "summary": profile.summary if profile else None,
        } if profile else None,
        "interview_sessions": [],
        "final_decisions": [],
    }

    for session in sessions:
        session_data: dict[str, Any] = {
            "session_id": session.id,
            "round": session.round_definition.name if session.round_definition else None,
            "scheduled_at": str(session.scheduled_at) if session.scheduled_at else None,
            "score": session.score,
            "question_answer_log": [
                {
                    "question": q.question,
                    "answer": q.answer,
                    "category": str(q.category) if q.category else None,
                }
                for q in (session.question_items or [])
            ],
            "transcript_summary": session.transcript_summary,
            "feedback": [
                {
                    "reviewer": r.reviewer_name,
                    "overall_score": r.overall_score,
                    "recommendation": r.recommendation,
                    "submitted_at": str(r.submitted_at) if r.submitted_at else None,
                }
                for r in (session.feedback_responses or [])
            ],
        }
        export["interview_sessions"].append(session_data)

    for decision in (candidate.final_decisions or []):
        export["final_decisions"].append({
            "outcome": str(decision.outcome),
            "justification": decision.justification,
            "recorded_by": decision.recorded_by_name,
            "recorded_at": str(decision.created_at),
        })

    return export


def _decode_pdf_literal(literal: bytes) -> str:
    decoded = bytearray()
    index = 0
    while index < len(literal):
        current = literal[index]
        if current != 0x5C:
            decoded.append(current)
            index += 1
            continue

        index += 1
        if index >= len(literal):
            break

        escape = literal[index]
        mapped = {
            ord("n"): b"\n",
            ord("r"): b"\r",
            ord("t"): b"\t",
            ord("b"): b"\b",
            ord("f"): b"\f",
            ord("("): b"(",
            ord(")"): b")",
            ord("\\"): b"\\",
        }.get(escape)
        if mapped is not None:
            decoded.extend(mapped)
            index += 1
            continue

        if 48 <= escape <= 55:
            octal_digits = bytes([escape])
            for offset in range(1, 3):
                if index + offset < len(literal) and 48 <= literal[index + offset] <= 55:
                    octal_digits += bytes([literal[index + offset]])
                else:
                    break
            decoded.append(int(octal_digits, 8))
            index += len(octal_digits)
            continue

        decoded.append(escape)
        index += 1

    return decoded.decode("utf-8", errors="ignore").strip()
