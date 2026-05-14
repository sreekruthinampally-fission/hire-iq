from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[2]
for env_name in (".env", ".env.local"):
    env_path = ROOT_DIR / env_name
    if env_path.exists():
        load_dotenv(env_path, override=False)


@dataclass(slots=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "Hire IQ API")
    api_prefix: str = os.getenv("API_PREFIX", "/api/v1")
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/hire_iq",
    )
    storage_root: str = os.getenv("STORAGE_ROOT", "storage")
    elasticsearch_enabled: bool = os.getenv("ELASTICSEARCH_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    elasticsearch_url: str = os.getenv("ELASTICSEARCH_URL", "http://localhost:9200")
    elasticsearch_username: str = os.getenv("ELASTICSEARCH_USERNAME", "")
    elasticsearch_password: str = os.getenv("ELASTICSEARCH_PASSWORD", "")
    elasticsearch_api_key: str = os.getenv("ELASTICSEARCH_API_KEY", "")
    elasticsearch_verify_certs: bool = os.getenv("ELASTICSEARCH_VERIFY_CERTS", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    elasticsearch_index_prefix: str = os.getenv("ELASTICSEARCH_INDEX_PREFIX", "hire_iq")
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    llm_api_key: str = (
        os.getenv("LLM_API_KEY")
        or os.getenv("OPENAI_API_KEY", "")
        or os.getenv("GROQ_API_KEY", "")
        or os.getenv("FLOTORCH_API_KEY", "")
    )
    llm_base_url: str = (
        os.getenv("LLM_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or os.getenv("GROQ_BASE_URL", "")
        or os.getenv("FLOTORCH_BASE_URL", "")
        or ("https://api.openai.com/v1" if os.getenv("OPENAI_API_KEY") else "")
    )
    llm_model: str = (
        os.getenv("LLM_MODEL")
        or os.getenv("OPENAI_MODEL", "")
        or os.getenv("GROQ_MODEL", "")
        or os.getenv("FLOTORCH_MODEL", "")
    )
    llm_timeout_seconds: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "45"))


settings = Settings()
