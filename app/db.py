from __future__ import annotations

from collections.abc import Generator
import json

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _apply_runtime_migrations()


def _apply_runtime_migrations() -> None:
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    dialect_name = engine.dialect.name

    type_names = {
        "datetime": "TIMESTAMP" if dialect_name != "sqlite" else "DATETIME",
        "boolean_default_false": "BOOLEAN DEFAULT FALSE" if dialect_name != "sqlite" else "BOOLEAN DEFAULT 0",
        "json": "JSON",
    }

    def add_column_if_missing(table_name: str, column_name: str, column_sql: str) -> None:
        if table_name not in table_names:
            return
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        if column_name not in columns:
            with engine.begin() as connection:
                connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}"))

    def normalize_null_json_array(table_name: str, column_name: str) -> None:
        if table_name not in table_names:
            return
        if dialect_name == "postgresql":
            statement = text(
                f"UPDATE {table_name} SET {column_name} = CAST(:value AS JSON) WHERE {column_name} IS NULL"
            )
        else:
            statement = text(f"UPDATE {table_name} SET {column_name} = :value WHERE {column_name} IS NULL")
        with engine.begin() as connection:
            connection.execute(statement, {"value": json.dumps([])})

    if "round_definitions" in table_names:
        add_column_if_missing("round_definitions", "pass_threshold", "FLOAT")
        add_column_if_missing("round_definitions", "blind_feedback_mode", type_names["boolean_default_false"])

    add_column_if_missing("jobs", "domain_tags", type_names["json"])
    add_column_if_missing("jobs", "experience_level", "VARCHAR(60)")
    normalize_null_json_array("jobs", "domain_tags")

    add_column_if_missing("candidates", "notice_period", "VARCHAR(100)")
    add_column_if_missing("candidates", "availability_date", type_names["datetime"])
    add_column_if_missing("candidates", "expected_compensation", "VARCHAR(200)")
    add_column_if_missing("candidates", "location_preference", "VARCHAR(200)")
    add_column_if_missing("candidates", "is_on_hold", type_names["boolean_default_false"])
    add_column_if_missing("candidates", "content_hash", "VARCHAR(64)")
    add_column_if_missing("candidates", "applied_via_portal", type_names["boolean_default_false"])
    add_column_if_missing("candidates", "consent_recording", type_names["boolean_default_false"])
    add_column_if_missing("candidates", "consent_ai_analysis", type_names["boolean_default_false"])
    add_column_if_missing("candidates", "consent_answer_capture", type_names["boolean_default_false"])
    add_column_if_missing("candidates", "consent_given_at", type_names["datetime"])

    add_column_if_missing("interview_sessions", "ended_at", type_names["datetime"])
    add_column_if_missing("interview_sessions", "feedback_deadline_at", type_names["datetime"])
    add_column_if_missing("interview_sessions", "interviewer_name", "VARCHAR(200)")
    add_column_if_missing("interview_sessions", "interviewer_email", "VARCHAR(255)")

    add_column_if_missing("question_items", "category", "VARCHAR(50)")
    add_column_if_missing("question_items", "answer", "VARCHAR(500)")
    add_column_if_missing("question_items", "answered_at", type_names["datetime"])
    add_column_if_missing("question_items", "is_skipped", type_names["boolean_default_false"])
    add_column_if_missing("question_items", "is_replaced", type_names["boolean_default_false"])
    add_column_if_missing("question_items", "is_interviewer_added", type_names["boolean_default_false"])
    add_column_if_missing("question_items", "follow_ups", type_names["json"])

    add_column_if_missing("transcripts", "quality_score", "FLOAT")
    add_column_if_missing("transcripts", "low_quality_flagged", type_names["boolean_default_false"])
