from decimal import Decimal

import pytest
from pydantic import ValidationError

from researchmate.config import Settings


def make(**kw: object) -> Settings:
    return Settings(_env_file=None, **kw)  # type: ignore[call-arg]


def test_test_env_forbids_external_llm() -> None:
    with pytest.raises(ValidationError, match="EXTERNAL_LLM_ENABLED must be false in test"):
        make(
            environment="test",
            external_llm_enabled=True,
            global_daily_spend_limit_usd=1,
            global_monthly_spend_limit_usd=10,
        )


def test_test_env_forbids_supabase_secret_and_remote_db() -> None:
    with pytest.raises(ValidationError) as exc:
        make(environment="test", db_target="supabase", supabase_secret_key="x")
    assert "DB_TARGET must be local" in str(exc.value)
    assert "SUPABASE_SECRET_KEY must not be set" in str(exc.value)


def test_external_llm_requires_global_spend_limits() -> None:
    with pytest.raises(ValidationError, match="spend limits are required"):
        make(environment="dev", test_jwt_secret=None, external_llm_enabled=True)
    s = make(
        environment="dev",
        test_jwt_secret=None,
        external_llm_enabled=True,
        global_daily_spend_limit_usd="2.50",
        global_monthly_spend_limit_usd="40",
    )
    assert s.global_daily_spend_limit_usd == Decimal("2.50")


def test_external_llm_off_by_default() -> None:
    assert make(environment="dev", test_jwt_secret=None).external_llm_enabled is False


def test_test_jwt_secret_rejected_outside_test() -> None:
    with pytest.raises(ValidationError, match="TEST_JWT_SECRET is only allowed in test"):
        make(environment="dev", test_jwt_secret="abc")


def test_prod_requirements(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "DATABASE_URL",
        "SUPABASE_URL",
        "SUPABASE_JWKS_URL",
        "SUPABASE_SECRET_KEY",
        "TEST_JWT_SECRET",
    ):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ValidationError) as exc:
        make(environment="prod", test_jwt_secret=None, debug=True, cors_origins=["*"])
    msg = str(exc.value)
    for expected in (
        "DEBUG must be false",
        "CORS_ORIGINS",
        "DATABASE_URL is required",
        "SUPABASE_SECRET_KEY is required",
    ):
        assert expected in msg


def test_secrets_not_exposed_in_repr_or_names() -> None:
    s = make(environment="dev", test_jwt_secret=None, openai_api_key="sk-very-secret")
    assert "sk-very-secret" not in repr(s)
    assert "openai_api_key" in s.configured_names()
    assert all("sk-" not in n for n in s.configured_names())
