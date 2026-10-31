import time
import uuid

import jwt
import pytest

from researchmate.api.auth import decode_token
from researchmate.api.errors import ApiError
from researchmate.config import get_settings
from tests.conftest import TEST_JWT_SECRET


def token(sub: str, secret: str = TEST_JWT_SECRET, aud: str = "authenticated", exp_in: int = 600) -> str:
    return jwt.encode(
        {"sub": sub, "aud": aud, "exp": int(time.time()) + exp_in, "email": "a@b.c"},
        secret,
        algorithm="HS256",
    )


def test_valid_token() -> None:
    uid = uuid.uuid4()
    user = decode_token(token(str(uid)), get_settings())
    assert user.id == uid and user.email == "a@b.c"


@pytest.mark.parametrize(
    "bad",
    [
        token(str(uuid.uuid4()), secret="wrong-secret-wrong-secret-wrong-secret!"),
        token(str(uuid.uuid4()), aud="anon"),
        token(str(uuid.uuid4()), exp_in=-10),
        token("not-a-uuid"),
        "garbage",
    ],
)
def test_invalid_tokens_rejected(bad: str) -> None:
    with pytest.raises(ApiError) as exc:
        decode_token(bad, get_settings())
    assert exc.value.status == 401
