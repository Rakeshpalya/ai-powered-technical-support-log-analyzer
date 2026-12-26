import pytest
from pydantic import ValidationError

from app.core.config import Settings, normalize_database_url, settings
from app.main import configured_cors_origins
from sqlalchemy import create_engine


def test_neon_urls_use_installed_psycopg_v3_driver():
    normalized = normalize_database_url("postgres://user:secret@db.example/neondb?sslmode=require")
    engine = create_engine(normalized)
    assert engine.dialect.name == "postgresql"
    assert engine.dialect.driver == "psycopg"


def test_production_cors_does_not_add_localhost(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "frontend_url", "https://support.example.com")
    origins = configured_cors_origins()
    assert origins == ["https://support.example.com"]


def test_production_requires_secret_and_postgresql():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment="production", database_url="postgresql://db.example/app")
    with pytest.raises(ValidationError, match="PostgreSQL"):
        Settings(environment="production", secret_key="configured-secret",
                 database_url="sqlite:///./app.db")
