import secrets

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./app.db"
    data_dir: str = "./data"
    secret_key: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    llm_provider: str = "gemini"
    groq_model: str = "openai/gpt-oss-120b"
    gemini_model: str = "gemini-3.5-flash-lite"
    frontend_url: str = "http://localhost:5173"
    environment: str = "development"
    upload_max_mb: int = 10
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False)

    @model_validator(mode="after")
    def validate_deployment_settings(self):
        if self.environment.lower() in ("production", "prod"):
            if not self.secret_key:
                raise ValueError("SECRET_KEY must be configured in production")
            if not self.database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
                raise ValueError("DATABASE_URL must use PostgreSQL in production")
        elif not self.secret_key:
            self.secret_key = secrets.token_urlsafe(48)
        return self


settings = Settings()


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url
