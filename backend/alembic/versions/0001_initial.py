"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-10-31
"""

from __future__ import annotations

import os

from alembic import op

from sqlutil import load

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = [
    "gold_annotations",
    "usage_quotas",
    "embedding_cache",
    "llm_cache",
    "spend_counters",
    "llm_calls",
    "model_prices",
    "deletion_requests",
    "jobs",
    "qa_messages",
    "qa_threads",
    "issues",
    "field_overrides",
    "field_evidence",
    "extracted_fields",
    "extraction_runs",
    "chunks",
    "doc_tables",
    "text_blocks",
    "sections",
    "pages",
    "papers",
    "documents",
    "user_consents",
    "profiles",
]


def _local() -> bool:
    return os.environ.get("DB_TARGET", "local") == "local"


def upgrade() -> None:
    if _local():
        for stmt in load("local_auth_shim.sql"):
            op.execute(stmt)
    for stmt in load("0001_initial.sql"):
        op.execute(stmt)
    if _local():
        for stmt in load("local_grants.sql"):
            op.execute(stmt)


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"drop table if exists {t} cascade")
