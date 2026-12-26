from datetime import datetime, timezone
from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, Integer, String, Text, Boolean
from sqlalchemy.orm import relationship
from app.core.database import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    log_files = relationship("LogFile", back_populates="owner")
    incidents = relationship("Incident", back_populates="owner")


class LogFile(Base):
    __tablename__ = "log_files"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    source_path = Column(String(512), nullable=False)
    file_size = Column(Integer, nullable=False)
    status = Column(String(32), default="processed")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    owner = relationship("User", back_populates="log_files")
    entries = relationship("LogEntry", back_populates="log_file", cascade="all, delete-orphan")
    analyses = relationship("AnalysisResult", back_populates="log_file", cascade="all, delete-orphan")


class LogEntry(Base):
    __tablename__ = "log_entries"
    id = Column(Integer, primary_key=True)
    log_file_id = Column(Integer, ForeignKey("log_files.id"), nullable=False, index=True)
    timestamp = Column(String(64), nullable=True)
    level = Column(String(32), index=True, nullable=False)
    service = Column(String(120), nullable=True)
    message = Column(Text, nullable=False)
    line_number = Column(Integer, nullable=True)
    original = Column(Text, nullable=False)
    log_file = relationship("LogFile", back_populates="entries")


class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    log_file_id = Column(Integer, ForeignKey("log_files.id"), nullable=False, index=True)
    summary = Column(Text, nullable=False)
    statistics = Column(JSON, nullable=False)
    detected_errors = Column(JSON, nullable=False)
    ai_analysis = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    log_file = relationship("LogFile", back_populates="analyses")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    filename = Column(String(255), nullable=False)
    source_path = Column(String(512), nullable=False)
    chunk_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class APIEndpoint(Base):
    __tablename__ = "api_endpoints"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    url = Column(String(2048), nullable=False)
    method = Column(String(16), default="GET")
    payload = Column(JSON, nullable=True)
    timeout_seconds = Column(Integer, default=10)
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    checks = relationship("APIHealthCheck", back_populates="endpoint", cascade="all, delete-orphan")


class APIHealthCheck(Base):
    __tablename__ = "api_health_checks"
    id = Column(Integer, primary_key=True)
    endpoint_id = Column(Integer, ForeignKey("api_endpoints.id"), nullable=False, index=True)
    status_code = Column(Integer, nullable=True)
    response_time_ms = Column(Float, nullable=True)
    success = Column(Boolean, nullable=False)
    detail = Column(Text, nullable=True)
    checked_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    endpoint = relationship("APIEndpoint", back_populates="checks")


class Incident(Base):
    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    severity = Column(String(32), nullable=False, default="Medium")
    status = Column(String(32), nullable=False, default="Open")
    error_category = Column(String(64), nullable=True)
    root_cause = Column(JSON, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    owner = relationship("User", back_populates="incidents")


class InvestigationHistory(Base):
    __tablename__ = "investigation_history"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    question = Column(Text, nullable=False)
    answer = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
