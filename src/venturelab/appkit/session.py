"""Local session cookie. PROVISIONAL. See VL-006.

Mutations require this cookie and an allowed Origin. The secret stays in
data/session.secret and is never returned by the API.
"""

from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from venturelab.settings import Settings

COOKIE = "vl_session"
MAX_AGE = 60 * 60 * 24 * 7


def secret_path(settings: Settings) -> Path:
    path = Path(settings.session_secret_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        # Publish a complete owner-only secret exactly once across server processes.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            candidate = Path(handle.name)
            try:
                handle.write(secrets.token_hex(32).encode("ascii"))
                handle.flush()
                os.link(candidate, path)
            except FileExistsError:
                pass
            finally:
                candidate.unlink(missing_ok=True)
    return path


def serializer(settings: Settings) -> URLSafeTimedSerializer:
    secret = secret_path(settings).read_text(encoding="ascii")
    return URLSafeTimedSerializer(secret, salt="venturelab-local-session")


def issue_token(settings: Settings) -> str:
    return serializer(settings).dumps({"v": 1})


def token_ok(settings: Settings, token: str | None) -> bool:
    if not token:
        return False
    try:
        payload = serializer(settings).loads(token, max_age=MAX_AGE)
    except (BadSignature, SignatureExpired):
        return False
    return isinstance(payload, dict) and payload.get("v") == 1
