"""Authenticated multi-case MVP foundation.

Revision ID: 0001_mvp_foundation
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_mvp_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_table(
        "legal_cases",
        sa.Column("id", sa.String(48), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_legal_cases_owner_id", "legal_cases", ["owner_id"])
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("case_id", sa.String(48), sa.ForeignKey("legal_cases.id"), nullable=True),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(60), nullable=True),
        sa.Column("entity_id", sa.String(100), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    for name, columns in (("user_id", ["user_id"]), ("case_id", ["case_id"]), ("action", ["action"]), ("created_at", ["created_at"])):
        op.create_index(f"ix_audit_logs_{name}", "audit_logs", columns)
    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("case_id", sa.String(48), sa.ForeignKey("legal_cases.id"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    for name in ("case_id", "owner_id", "status"):
        op.create_index(f"ix_processing_jobs_{name}", "processing_jobs", [name])
    op.create_table(
        "draft_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_id", sa.String(48), sa.ForeignKey("legal_cases.id"), nullable=False),
        sa.Column("draft_type", sa.String(60), nullable=False),
        sa.Column("section_id", sa.String(100), nullable=False),
        sa.Column("sentence_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("edited_text", sa.Text(), nullable=True),
        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "draft_type", "section_id", "sentence_index", name="uq_draft_reviews_case_id"),
    )
    op.create_index("ix_draft_reviews_case_id", "draft_reviews", ["case_id"])
    op.create_table(
        "legal_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_key", sa.String(200), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("provision", sa.String(200), nullable=True),
        sa.Column("jurisdiction", sa.String(100), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(2000), nullable=False),
        sa.Column("effective_from", sa.String(20), nullable=True),
        sa.Column("effective_to", sa.String(20), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("source_key", name="uq_legal_sources_source_key"),
        sa.UniqueConstraint("checksum", name="uq_legal_sources_checksum"),
    )
    for name in ("source_key", "provision"):
        op.create_index(f"ix_legal_sources_{name}", "legal_sources", [name])


def downgrade():
    op.drop_table("legal_sources")
    op.drop_table("draft_reviews")
    op.drop_table("processing_jobs")
    op.drop_table("audit_logs")
    op.drop_table("legal_cases")
    op.drop_table("users")
