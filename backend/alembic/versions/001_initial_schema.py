"""Initial application schema

Revision ID: 001_initial
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True))
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table("log_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("source_path", sa.String(512), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True))
    op.create_index("ix_log_files_user_id", "log_files", ["user_id"])
    op.create_table("log_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("log_file_id", sa.Integer(), sa.ForeignKey("log_files.id"), nullable=False),
        sa.Column("timestamp", sa.String(64)),
        sa.Column("level", sa.String(32), nullable=False),
        sa.Column("service", sa.String(120)),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("line_number", sa.Integer()),
        sa.Column("original", sa.Text(), nullable=False))
    op.create_index("ix_log_entries_log_file_id", "log_entries", ["log_file_id"])
    op.create_index("ix_log_entries_level", "log_entries", ["level"])
    op.create_table("analysis_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("log_file_id", sa.Integer(), sa.ForeignKey("log_files.id"), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("statistics", sa.JSON(), nullable=False),
        sa.Column("detected_errors", sa.JSON(), nullable=False),
        sa.Column("ai_analysis", sa.JSON()),
        sa.Column("created_at", sa.DateTime(), nullable=True))
    op.create_index("ix_analysis_results_user_id", "analysis_results", ["user_id"])
    op.create_index("ix_analysis_results_log_file_id", "analysis_results", ["log_file_id"])
    op.create_table("incidents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_category", sa.String(64)),
        sa.Column("root_cause", sa.JSON()),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True))
    op.create_index("ix_incidents_user_id", "incidents", ["user_id"])
    op.create_table("knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("source_path", sa.String(512), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True))
    op.create_index("ix_knowledge_documents_user_id", "knowledge_documents", ["user_id"])
    op.create_table("api_endpoints",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("method", sa.String(16), nullable=True),
        sa.Column("payload", sa.JSON()),
        sa.Column("timeout_seconds", sa.Integer(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True))
    op.create_index("ix_api_endpoints_user_id", "api_endpoints", ["user_id"])
    op.create_table("api_health_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("endpoint_id", sa.Integer(), sa.ForeignKey("api_endpoints.id"), nullable=False),
        sa.Column("status_code", sa.Integer()),
        sa.Column("response_time_ms", sa.Float()),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("detail", sa.Text()),
        sa.Column("checked_at", sa.DateTime(), nullable=True))
    op.create_index("ix_api_health_checks_endpoint_id", "api_health_checks", ["endpoint_id"])
    op.create_table("investigation_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True))
    op.create_index("ix_investigation_history_user_id", "investigation_history", ["user_id"])


def downgrade():
    for table in ("investigation_history", "api_health_checks", "api_endpoints",
                  "knowledge_documents", "incidents", "analysis_results",
                  "log_entries", "log_files", "users"):
        op.drop_table(table)
