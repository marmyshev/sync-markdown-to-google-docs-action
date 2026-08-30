"""Tests for credential parsing."""

from __future__ import annotations

import base64
import json

import pytest

from sync_md_gdocs.auth import parse_credentials, service_account_email
from sync_md_gdocs.errors import AuthError

VALID_KEY = {
    "type": "service_account",
    "project_id": "my-project",
    "private_key_id": "abc",
    "private_key": "-----BEGIN PRIVATE KEY-----\nfake\n-----END PRIVATE KEY-----\n",
    "client_email": "sync@my-project.iam.gserviceaccount.com",
    "client_id": "123",
}


def test_raw_json_is_parsed() -> None:
    parsed = parse_credentials(json.dumps(VALID_KEY))
    assert parsed["client_email"] == VALID_KEY["client_email"]


def test_json_with_surrounding_whitespace_is_parsed() -> None:
    parsed = parse_credentials(f"\n  {json.dumps(VALID_KEY)}  \n")
    assert parsed["project_id"] == "my-project"


def test_base64_json_is_parsed() -> None:
    encoded = base64.b64encode(json.dumps(VALID_KEY).encode("utf-8")).decode("ascii")
    parsed = parse_credentials(encoded)
    assert parsed["client_email"] == VALID_KEY["client_email"]


def test_empty_credentials_are_rejected() -> None:
    with pytest.raises(AuthError, match="no credentials"):
        parse_credentials("   ")


def test_garbage_is_rejected() -> None:
    with pytest.raises(AuthError, match="neither valid JSON nor valid base64"):
        parse_credentials("this is not a key!!")


def test_truncated_json_is_reported() -> None:
    with pytest.raises(AuthError, match="not valid JSON"):
        parse_credentials('{"type": "service_account"')


def test_json_array_is_rejected() -> None:
    with pytest.raises(AuthError, match="must be a JSON object"):
        parse_credentials("[1, 2, 3]")


def test_oauth_client_credentials_are_rejected() -> None:
    payload = {"type": "authorized_user", "client_id": "x", "refresh_token": "y"}
    with pytest.raises(AuthError, match="requires a service account key"):
        parse_credentials(json.dumps(payload))


def test_missing_fields_are_listed() -> None:
    incomplete = {"type": "service_account", "project_id": "p"}
    with pytest.raises(AuthError, match="private_key"):
        parse_credentials(json.dumps(incomplete))


def test_unexpected_key_type_is_rejected() -> None:
    payload = dict(VALID_KEY, type="external_account")
    with pytest.raises(AuthError, match="expected a key of type"):
        parse_credentials(json.dumps(payload))


def test_error_messages_never_leak_the_private_key() -> None:
    secret = "-----BEGIN PRIVATE KEY-----SUPERSECRET-----END PRIVATE KEY-----"
    payload = {"type": "service_account", "private_key": secret}
    with pytest.raises(AuthError) as caught:
        parse_credentials(json.dumps(payload))
    assert "SUPERSECRET" not in str(caught.value)


def test_service_account_email_helper() -> None:
    assert service_account_email(json.dumps(VALID_KEY)) == VALID_KEY["client_email"]


def test_service_account_email_helper_tolerates_bad_input() -> None:
    assert service_account_email("nonsense") == "<unknown service account>"
