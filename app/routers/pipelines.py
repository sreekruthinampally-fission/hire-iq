from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthenticatedUser, get_current_user, require_roles
from app.db import get_db
from app.enums import RoleFamily, UserRole
from app.models import PipelineTemplate, RoundDefinition
from app.schemas import DefaultTemplateSeedRequest, PipelineBlueprintRead, PipelineTemplateRead
from app.services import build_pipeline_blueprint

router = APIRouter(prefix="/pipelines", tags=["pipelines"], dependencies=[Depends(get_current_user)])

PIPELINE_EDITOR = require_roles(UserRole.ADMIN, UserRole.TA, UserRole.HIRING_MANAGER)


@router.get("/default-blueprints", response_model=list[PipelineBlueprintRead])
def list_default_blueprints() -> list[dict[str, object]]:
    return [
        build_pipeline_blueprint(role_family)
        for role_family in (RoleFamily.ARCHITECT, RoleFamily.PYTHON, RoleFamily.GENERIC)
    ]


@router.get("/templates", response_model=list[PipelineTemplateRead])
def list_pipeline_templates(job_id: int | None = None, db: Session = Depends(get_db)) -> list[PipelineTemplate]:
    query = (
        select(PipelineTemplate)
        .options(selectinload(PipelineTemplate.rounds).selectinload(RoundDefinition.feedback_templates))
        .order_by(PipelineTemplate.created_at.desc())
    )
    if job_id is not None:
        query = query.where(PipelineTemplate.job_id == job_id)
    return list(db.scalars(query).unique())


@router.get("/templates/{template_id}", response_model=PipelineTemplateRead)
def get_pipeline_template(template_id: int, db: Session = Depends(get_db)) -> PipelineTemplate:
    template = db.scalar(
        select(PipelineTemplate)
        .options(selectinload(PipelineTemplate.rounds).selectinload(RoundDefinition.feedback_templates))
        .where(PipelineTemplate.id == template_id)
    )
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline template not found.")
    return template


@router.post("/templates/defaults/seed", response_model=list[PipelineTemplateRead])
def seed_default_templates(
    payload: DefaultTemplateSeedRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(PIPELINE_EDITOR),
) -> list[PipelineTemplate]:
    created_or_updated: list[PipelineTemplate] = []

    for role_family in payload.role_families:
        existing = db.scalar(
            select(PipelineTemplate)
            .options(selectinload(PipelineTemplate.rounds).selectinload(RoundDefinition.feedback_templates))
            .where(PipelineTemplate.is_default.is_(True), PipelineTemplate.job_id.is_(None), PipelineTemplate.role_family == role_family)
        )

        if existing and payload.overwrite:
            db.delete(existing)
            db.flush()
            existing = None

        if existing:
            created_or_updated.append(existing)
            continue

        blueprint = build_pipeline_blueprint(role_family)
        template = PipelineTemplate(
            name=str(blueprint["name"]),
            role_family=role_family,
            description=str(blueprint["description"]),
            is_default=True,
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
        created_or_updated.append(template)

    db.commit()
    return list(
        db.scalars(
            select(PipelineTemplate)
            .options(selectinload(PipelineTemplate.rounds).selectinload(RoundDefinition.feedback_templates))
            .where(PipelineTemplate.id.in_([template.id for template in created_or_updated]))
        ).unique()
    )
