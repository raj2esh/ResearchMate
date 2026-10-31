import socket
import sys
from pathlib import Path

import pytest

from researchmate.providers.base import LLMRequest, Message
from researchmate.providers.fake import FakeEmbeddingProvider, FakeLLMProvider
from researchmate.storage.base import LocalBlobStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "alembic"))
from sqlutil import split_sql  # noqa: E402


def test_split_sql_keeps_dollar_bodies() -> None:
    script = """
-- comment
create table a (x int);
do $$
begin
  perform 1; perform 2;
end
$$;
create function f() returns int language sql as $$ select 1; $$;
"""
    stmts = split_sql(script)
    assert len(stmts) == 3
    assert stmts[1].startswith("do $$") and "perform 2;" in stmts[1]


def test_initial_migration_parses() -> None:
    sql_dir = Path(__file__).resolve().parents[2] / "alembic" / "sql"
    stmts = split_sql((sql_dir / "0001_initial.sql").read_text())
    assert sum(s.lower().startswith("create table") for s in stmts) == 25


async def test_local_blob_store_roundtrip_and_traversal(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    await store.put("papers/abc.pdf", b"%PDF-1.7", "application/pdf")
    assert await store.exists("papers/abc.pdf")
    assert await store.get("papers/abc.pdf") == b"%PDF-1.7"
    await store.delete("papers/abc.pdf")
    assert not await store.exists("papers/abc.pdf")
    with pytest.raises(ValueError):
        await store.put("../escape.pdf", b"x", "application/pdf")


async def test_fake_providers_are_deterministic() -> None:
    llm = FakeLLMProvider(responder=lambda r: "no evidence found")
    req = LLMRequest(messages=[Message(role="user", content="what lr?")], prompt_version="t1")
    out = await llm.generate(req)
    assert out.text == "no evidence found" and llm.calls == [req]
    emb = FakeEmbeddingProvider(dim=4)
    assert await emb.embed(["a"]) == await emb.embed(["a"])
    assert len((await emb.embed(["a"]))[0]) == 4


def test_external_network_is_blocked() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    with pytest.raises(RuntimeError, match="external network access blocked"):
        s.connect(("1.1.1.1", 443))
    s.close()
