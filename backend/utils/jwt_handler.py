import os
import secrets
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from jose import jwt, JWTError

# Load local .env if present (never overrides explicit environment variables)
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if _ENV_PATH.exists():
    load_dotenv(dotenv_path=_ENV_PATH)
else:
    load_dotenv()

_INSECURE_PLACEHOLDERS = {
    "",
    "your_super_secret_key_change_later",
    "changeme",
    "secret",
    "secret_key",
    "default",
    "replace_me",
}


def _is_production_env() -> bool:
    env_name = (
        os.getenv("ENVIRONMENT")
        or os.getenv("APP_ENV")
        or os.getenv("ENV")
        or ""
    ).strip().lower()
    is_render = os.getenv("RENDER", "").strip().lower() in ("true", "1", "yes")
    return env_name in ("production", "prod") or is_render


def _load_jwt_secret() -> str:
    raw = (os.getenv("JWT_SECRET_KEY") or "").strip()
    is_prod = _is_production_env()

    if raw.lower() in _INSECURE_PLACEHOLDERS or (raw and len(raw) < 32 and is_prod):
        if is_prod:
            raise RuntimeError(
                "FATAL: JWT_SECRET_KEY environment variable must be set to a strong "
                "random secret (minimum 32 characters) in production."
            )
        if raw:
            warnings.warn(
                "Weak or placeholder JWT_SECRET_KEY detected in non-production; "
                "using ephemeral runtime secret instead.",
                RuntimeWarning,
                stacklevel=2,
            )
            raw = ""

    if not raw:
        if is_prod:
            raise RuntimeError(
                "FATAL: JWT_SECRET_KEY environment variable is missing in production."
            )
        warnings.warn(
            "JWT_SECRET_KEY is not set; generated an ephemeral secret for this "
            "non-production process only. Set JWT_SECRET_KEY in production.",
            RuntimeWarning,
            stacklevel=2,
        )
        return secrets.token_urlsafe(48)

    return raw


SECRET_KEY = _load_jwt_secret()

ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")

ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))


def create_access_token(data: dict):

    to_encode = data.copy()

    expire = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    to_encode.update(
        {
            "exp": expire
        }
    )

    encoded_jwt = jwt.encode(
        to_encode,
        SECRET_KEY,
        algorithm=ALGORITHM
    )

    return encoded_jwt


def verify_access_token(token: str):

    try:

        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        return payload

    except JWTError:

        return None