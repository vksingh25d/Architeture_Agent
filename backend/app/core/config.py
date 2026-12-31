import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings. Secrets are resolved through managed identity / Key Vault in Azure;
    nothing sensitive needs to live in this file or in .env for local development."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="AEA_", extra="ignore")

    app_name: str = "Architecture Evaluation Agent"
    environment: Literal["local", "dev", "test", "prod"] = "local"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    database_url: str = f"sqlite+aiosqlite:///{BASE_DIR / 'data' / 'aea.db'}"
    data_dir: Path = BASE_DIR / "data"

    # Auth: "demo" issues signed local tokens for seeded DEMO users; "entra" validates Microsoft Entra ID JWTs.
    auth_mode: Literal["demo", "entra"] = "demo"
    # Random per process unless AEA_DEMO_TOKEN_SECRET is set, so demo tokens cannot be forged from source code.
    demo_token_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    entra_tenant_id: str | None = None
    entra_api_audience: str | None = None

    # Adapter selection: "mock" adapters are clearly labelled and need no Azure credentials.
    storage_provider: Literal["local", "azure"] = "local"
    queue_provider: Literal["inprocess", "azure"] = "inprocess"
    llm_provider: Literal["mock", "azure"] = "mock"
    search_provider: Literal["local", "azure"] = "local"
    docintel_provider: Literal["mock", "azure"] = "mock"
    malware_provider: Literal["mock", "defender"] = "mock"

    azure_storage_account_url: str | None = None
    azure_storage_container: str = "architecture-documents"
    azure_servicebus_namespace: str | None = None
    azure_servicebus_queue: str = "evaluation-requests"
    azure_openai_endpoint: str | None = None
    azure_openai_chat_deployment: str = "gpt-4o"
    azure_openai_embedding_deployment: str = "text-embedding-3-large"
    azure_openai_api_version: str = "2024-10-21"
    azure_search_endpoint: str | None = None
    azure_search_index: str = "enterprise-standards"
    azure_docintel_endpoint: str | None = None
    azure_keyvault_url: str | None = None
    applicationinsights_connection_string: str | None = None

    max_upload_mb: int = 25
    allowed_upload_extensions: list[str] = Field(default_factory=lambda: [".png", ".jpg", ".jpeg", ".pdf", ".svg", ".drawio", ".xml", ".vsdx"])
    rate_limit_per_minute: int = 300
    agent_timeout_seconds: int = 60
    agent_max_retries: int = 2
    agent_max_concurrency: int = 4
    llm_cost_per_1k_input_tokens: float = 0.0025
    llm_cost_per_1k_output_tokens: float = 0.01
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    seed_demo_data: bool = True

    @model_validator(mode="after")
    def _demo_auth_only_locally(self):
        if self.auth_mode == "demo" and self.environment not in ("local", "test"):
            raise ValueError("Demo sign-in is only allowed when AEA_ENVIRONMENT is local or test; use AEA_AUTH_MODE=entra")
        return self


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
