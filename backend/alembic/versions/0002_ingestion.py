"""PDF ingestion: document metadata, dedupe scope, error codes, section source, job kinds

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-31
"""

from __future__ import annotations

from alembic import op

from sqlutil import load

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for stmt in load("0002_ingestion.sql"):
        op.execute(stmt)


def downgrade() -> None:
    op.execute("drop index if exists jobs_document_idx")
    op.execute("alter table jobs drop column if exists document_id")
    op.execute("alter table jobs drop constraint if exists jobs_kind_check")
    op.execute("alter table jobs drop column if exists error_code")
    op.execute("alter table sections drop column if exists source")
    op.execute("alter table documents drop constraint if exists documents_sha256_scope_key")
    op.execute("alter table documents drop column if exists dedupe_scope")
    op.execute("alter table documents add constraint documents_sha256_key unique (sha256)")
    for col in ("parsed_at", "parse_error_code", "metadata", "byte_size"):
        op.execute(f"alter table documents drop column if exists {col}")
