"""Test configuration: forces ENVIRONMENT=test, local DB, no external network."""

from __future__ import annotations

import ipaddress
import os
import socket
import subprocess
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
TEST_JWT_SECRET = "test-only-secret-not-used-anywhere-else-0123456789"


def _local_db_url() -> str:
    url = subprocess.run(
        [str(BACKEND / "scripts" / "localdb.sh"), "url"], capture_output=True, text=True, check=True
    ).stdout.strip()
    return url


# Must be set before researchmate modules read settings.
os.environ["ENVIRONMENT"] = "test"
os.environ["DB_TARGET"] = "local"
os.environ["TEST_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["EXTERNAL_LLM_ENABLED"] = "false"
os.environ["STORAGE_BACKEND"] = "local"
os.environ.pop("SUPABASE_SECRET_KEY", None)
os.environ.setdefault("TEST_DATABASE_URL", _local_db_url())
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]


_real_connect = socket.socket.connect


def _guarded_connect(self: socket.socket, address: object) -> object:
    host = address[0] if isinstance(address, tuple) else None
    if host is not None and self.family in (socket.AF_INET, socket.AF_INET6):
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is None or not ip.is_loopback:
            raise RuntimeError(f"external network access blocked in tests: {address!r}")
    return _real_connect(self, address)  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def _no_external_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)


@pytest.fixture(scope="session")
def migrated_db() -> str:
    """Recreate the test database and apply all migrations. Fails loudly if the DB is down.

    Locally only the private cluster from scripts/localdb.sh is ever reset. In CI (CI_EXTERNAL_DB=1) the
    database is a fresh service container, so it is migrated without a reset.
    """
    url = os.environ["DATABASE_URL"]
    if not os.environ.get("CI_EXTERNAL_DB"):
        script = BACKEND / "scripts" / "localdb.sh"
        if url != _local_db_url():
            pytest.fail(f"refusing to reset a database that is not the local test cluster: {url}")
        status = subprocess.run([str(script), "status"], capture_output=True, text=True)
        if status.returncode != 0:
            pytest.fail(
                "local test Postgres is not running: run `scripts/localdb.sh init && scripts/localdb.sh start`"
            )
        subprocess.run([str(script), "reset"], check=True, capture_output=True)
    subprocess.run(["alembic", "upgrade", "head"], cwd=BACKEND, check=True, capture_output=True)
    return url
