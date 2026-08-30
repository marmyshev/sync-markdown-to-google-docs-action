"""Google service account authentication.

Only service account credentials are supported: the action runs unattended, so
there is no way to complete an interactive OAuth consent flow.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
from typing import Any

from google.oauth2 import service_account

from .errors import AuthError

logger = logging.getLogger(__name__)

# Full Drive scope is required: the action creates files, updates file content
# and (optionally) trashes documents.
SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/drive",)

_REQUIRED_KEY_FIELDS: tuple[str, ...] = (
    "type",
    "project_id",
    "private_key",
    "client_email",
)


def parse_credentials(raw: str) -> dict[str, Any]:
    """Parse a service account key given as raw JSON or base64-encoded JSON.

    Never include ``raw`` in an exception message: it contains a private key.
    """
    text = raw.strip()
    if not text:
        raise AuthError("no credentials were provided")

    # Anything that already looks like JSON is parsed as JSON, so that malformed
    # keys produce a JSON error rather than a misleading base64 error.
    if not text.startswith(("{", "[")):
        try:
            text = base64.b64decode(text, validate=True).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
            raise AuthError(
                "credentials are neither valid JSON nor valid base64-encoded JSON. "
                "Paste the entire contents of the service account key file into the "
                f"secret ({exc.__class__.__name__})"
            ) from exc

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AuthError(
            f"credentials are not valid JSON (line {exc.lineno}, column {exc.colno}). "
            "Make sure the secret holds the complete service account key file"
        ) from exc

    if not isinstance(parsed, dict):
        raise AuthError("credentials must be a JSON object, not a list or scalar")

    if parsed.get("type") == "authorized_user":
        raise AuthError(
            "the credentials are OAuth client credentials (`authorized_user`), but this "
            "action requires a service account key (`service_account`)"
        )

    missing = [key for key in _REQUIRED_KEY_FIELDS if not parsed.get(key)]
    if missing:
        raise AuthError(
            f"the service account key is missing required field(s): {', '.join(missing)}"
        )

    if parsed["type"] != "service_account":
        raise AuthError(f"expected a key of type `service_account`, got {parsed['type']!r}")

    return dict(parsed)


def build_credentials(raw: str) -> Any:
    """Build scoped service account credentials from an action input."""
    info = parse_credentials(raw)
    try:
        # google-auth ships no type information for this factory.
        credentials = service_account.Credentials.from_service_account_info(  # type: ignore[no-untyped-call]
            info, scopes=list(SCOPES)
        )
    except ValueError as exc:
        raise AuthError(f"the service account key was rejected by google-auth: {exc}") from exc

    logger.info("Authenticated as service account %s", info["client_email"])
    logger.debug("Google Cloud project: %s", info.get("project_id"))
    return credentials


def service_account_email(raw: str) -> str:
    """Return the service account e-mail, for use in error hints."""
    try:
        return str(parse_credentials(raw)["client_email"])
    except AuthError:
        return "<unknown service account>"
