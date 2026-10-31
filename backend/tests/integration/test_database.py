"""Integration tests against the local test Postgres (scripts/localdb.sh). Never touches Supabase."""

from __future__ import annotations

import uuid

import asyncpg
import pytest
from fastapi.testclient import TestClient

from researchmate.api.main import create_app

pytestmark = pytest.mark.integration


async def connect(url: str) -> asyncpg.Connection:
    return await asyncpg.connect(url)


async def test_every_public_table_has_rls(migrated_db: str) -> None:
    conn = await connect(migrated_db)
    try:
        rows = await conn.fetch(
            "select tablename from pg_tables where schemaname = 'public' and not rowsecurity"
        )
        assert [r["tablename"] for r in rows] == []
        assert await conn.fetchval("select count(*) from pg_extension where extname = 'vector'") == 1
    finally:
        await conn.close()


async def _seed(conn: asyncpg.Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    a, b = uuid.uuid4(), uuid.uuid4()
    await conn.executemany("insert into auth.users (id) values ($1)", [(a,), (b,)])
    doc = await conn.fetchval(
        "insert into documents (sha256, storage_key, parser, parser_version) values ($1, 'k', 'pymupdf', 't') returning id",
        uuid.uuid4().hex * 2,
    )
    paper_a = await conn.fetchval(
        "insert into papers (user_id, document_id, filename, classification) values ($1, $2, 'a.pdf', 'public') returning id",
        a,
        doc,
    )
    await conn.execute(
        "insert into papers (user_id, document_id, filename, classification) values ($1, $2, 'b.pdf', 'public')",
        b,
        doc,
    )
    return a, b, paper_a


async def test_rls_isolates_users_and_blocks_client_writes(migrated_db: str) -> None:
    conn = await connect(migrated_db)
    tx = conn.transaction()
    await tx.start()
    try:
        a, _, paper_a = await _seed(conn)
        await conn.execute("set local role authenticated")
        await conn.execute("select set_config('request.jwt.claim.sub', $1, true)", str(a))
        visible = await conn.fetch("select id from papers")
        assert [r["id"] for r in visible] == [paper_a]  # only own paper
        assert await conn.fetchval("select count(*) from documents") == 0  # shared table hidden
        assert await conn.fetchval("select count(*) from llm_calls") == 0
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("delete from papers")
    finally:
        await tx.rollback()
        await conn.close()


async def test_anon_sees_nothing(migrated_db: str) -> None:
    conn = await connect(migrated_db)
    tx = conn.transaction()
    await tx.start()
    try:
        await _seed(conn)
        await conn.execute("set local role anon")
        assert await conn.fetchval("select count(*) from papers") == 0
    finally:
        await tx.rollback()
        await conn.close()


async def test_confidential_paper_can_never_allow_external_llm(migrated_db: str) -> None:
    conn = await connect(migrated_db)
    tx = conn.transaction()
    await tx.start()
    try:
        a, _, _ = await _seed(conn)
        doc = await conn.fetchval("select id from documents limit 1")
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(
                "insert into papers (user_id, document_id, filename, classification, external_llm_allowed) "
                "values ($1, $2, 'c.pdf', 'confidential', true)",
                a,
                doc,
            )
    finally:
        await tx.rollback()
        await conn.close()


async def test_spend_counters_cannot_go_negative(migrated_db: str) -> None:
    conn = await connect(migrated_db)
    try:
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(
                "insert into spend_counters (period_kind, period_start, reserved_usd) values ('day', current_date, -1)"
            )
    finally:
        await conn.close()


def test_ready_endpoint_against_local_db(migrated_db: str) -> None:
    r = TestClient(create_app()).get("/v1/health/ready")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["checks"]["database"] == "ok" and body["checks"]["pgvector"] == "ok"
    assert body["checks"]["external_llm"] == "disabled"
