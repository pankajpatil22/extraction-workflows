from typing import Literal
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    app_env: str = "production"
    auth_enabled: bool = True
    database_url: str = "postgresql+psycopg://engine:engine@localhost:5432/engine"
    storage_root: str = "/tmp/fliptype-artifacts"
    storage_backend: Literal["local", "s3"] = "local"
    s3_bucket: str = ""
    s3_prefix: str = "fliptype/"
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    task_queue: str = "fliptype-v1"
    jwt_secret: str = ""
    jwt_issuer: str = "fliptype"
    jwt_audience: str = "workflow-engine"
    ai_provider: Literal["mock", "openai", "azure"] = "mock"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model: str = "gpt-4.1-mini"
    azure_api_version: str = "2024-10-21"
    max_upload_bytes: int = 20 * 1024 * 1024
    max_extraction_chars: int = 500000
    max_pages: int = 500

    @property
    def local_auth_disabled(self) -> bool:
        return self.app_env == "local" and not self.auth_enabled

    def validate_auth_configuration(self) -> None:
        if not self.auth_enabled and self.app_env != "local":
            raise ValueError("AUTH_ENABLED=false is permitted only when APP_ENV=local")

    @model_validator(mode="after")
    def validate_auth_mode(self):
        self.validate_auth_configuration()
        return self

settings = Settings()
