"""Tests for the Drive client wrapper, using a stubbed API surface."""

from __future__ import annotations

from typing import Any

import pytest
from googleapiclient.errors import HttpError

from sync_md_gdocs.drive import (
    GOOGLE_DOC_MIME,
    MARKDOWN_MIME,
    DriveClient,
    DriveFile,
    escape_query_value,
    with_retries,
)
from sync_md_gdocs.errors import DriveError


class FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status
        self.reason = "stub"


def http_error(status: int, reason: str = "") -> HttpError:
    content = (
        b'{"error": {"errors": [{"reason": "' + reason.encode() + b'"}], "message": "stub"}}'
        if reason
        else b'{"error": {"message": "stub"}}'
    )
    return HttpError(FakeResponse(status), content)  # type: ignore[arg-type]


class FakeRequest:
    def __init__(self, result: Any) -> None:
        self._result = result

    def execute(self) -> Any:
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class FakeFiles:
    """Records the keyword arguments every Drive call receives."""

    def __init__(self, responses: dict[str, Any] | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.responses = responses or {}

    def _record(self, method: str, kwargs: dict[str, Any]) -> FakeRequest:
        self.calls.append((method, kwargs))
        return FakeRequest(self.responses.get(method, {"id": "new-id", "name": "N"}))

    def get(self, **kwargs: Any) -> FakeRequest:
        return self._record("get", kwargs)

    def list(self, **kwargs: Any) -> FakeRequest:
        return self._record("list", kwargs)

    def create(self, **kwargs: Any) -> FakeRequest:
        return self._record("create", kwargs)

    def update(self, **kwargs: Any) -> FakeRequest:
        return self._record("update", kwargs)


class FakeService:
    def __init__(self, files: FakeFiles) -> None:
        self._files = files

    def files(self) -> FakeFiles:
        return self._files


def client_with(responses: dict[str, Any] | None = None) -> tuple[DriveClient, FakeFiles]:
    files = FakeFiles(responses)
    return DriveClient(FakeService(files)), files


# -- query escaping ---------------------------------------------------------


def test_escape_single_quotes() -> None:
    assert escape_query_value("O'Reilly") == "O\\'Reilly"


def test_escape_backslashes() -> None:
    assert escape_query_value("a\\b") == "a\\\\b"


def test_titles_with_quotes_do_not_break_queries() -> None:
    client, files = client_with({"list": {"files": []}})
    client.find_documents_by_name("f1", "It's a Title")
    query = files.calls[0][1]["q"]
    assert "It\\'s a Title" in query


# -- shared-drive parameters ------------------------------------------------


def test_all_calls_support_all_drives() -> None:
    client, files = client_with(
        {"list": {"files": []}, "create": {"id": "c1"}, "update": {"id": "u1"}}
    )
    client.find_documents_by_name("f1", "A")
    client.create_document(name="A", folder_id="f1", markdown="# A\n")
    client.update_document(file_id="u1", markdown="# A\n")
    client.trash_file("u1")
    client.get_file("u1")

    assert all(kwargs.get("supportsAllDrives") is True for _, kwargs in files.calls)


def test_list_calls_include_shared_drive_items() -> None:
    client, files = client_with({"list": {"files": []}})
    client.find_documents_by_name("f1", "A")
    _, kwargs = files.calls[0]
    assert kwargs["includeItemsFromAllDrives"] is True
    assert kwargs["corpora"] == "allDrives"


# -- document creation / update --------------------------------------------


def test_create_requests_google_doc_conversion() -> None:
    client, files = client_with({"create": {"id": "c1", "name": "A"}})
    client.create_document(name="A", folder_id="f1", markdown="# A\n")
    _, kwargs = files.calls[0]
    assert kwargs["body"]["mimeType"] == GOOGLE_DOC_MIME
    assert kwargs["body"]["parents"] == ["f1"]
    assert kwargs["media_body"].mimetype() == MARKDOWN_MIME


def test_update_sends_media_and_optional_name() -> None:
    client, files = client_with({"update": {"id": "u1", "name": "New"}})
    client.update_document(file_id="u1", markdown="# A\n", name="New")
    _, kwargs = files.calls[0]
    assert kwargs["fileId"] == "u1"
    assert kwargs["body"] == {"name": "New"}
    assert kwargs["media_body"].mimetype() == MARKDOWN_MIME


def test_update_without_name_sends_empty_body() -> None:
    client, files = client_with({"update": {"id": "u1"}})
    client.update_document(file_id="u1", markdown="# A\n")
    assert files.calls[0][1]["body"] == {}


def test_trash_sets_the_trashed_flag() -> None:
    client, files = client_with({"update": {"id": "u1"}})
    client.trash_file("u1")
    assert files.calls[0][1]["body"] == {"trashed": True}


def test_search_filters_to_documents_in_folder() -> None:
    client, files = client_with({"list": {"files": []}})
    client.find_documents_by_name("folder-9", "Title")
    query = files.calls[0][1]["q"]
    assert "'folder-9' in parents" in query
    assert f"mimeType = '{GOOGLE_DOC_MIME}'" in query
    assert "trashed = false" in query


def test_ensure_folder_path_reuses_existing_folders() -> None:
    client, files = client_with({"list": {"files": [{"id": "existing", "name": "guides"}]}})
    assert client.ensure_folder_path("root", ("guides",)) == "existing"
    assert [method for method, _ in files.calls] == ["list"]


def test_ensure_folder_path_creates_missing_folders() -> None:
    files = FakeFiles()
    files.responses["list"] = {"files": []}
    files.responses["create"] = {"id": "made", "name": "guides"}
    client = DriveClient(FakeService(files))
    assert client.ensure_folder_path("root", ("guides",)) == "made"
    assert [method for method, _ in files.calls] == ["list", "create"]


def test_list_children_follows_pagination() -> None:
    class PaginatedFiles(FakeFiles):
        def __init__(self) -> None:
            super().__init__()
            self.page = 0

        def list(self, **kwargs: Any) -> FakeRequest:
            self.calls.append(("list", kwargs))
            self.page += 1
            if self.page == 1:
                return FakeRequest(
                    {"files": [{"id": "a", "name": "A"}], "nextPageToken": "token-2"}
                )
            return FakeRequest({"files": [{"id": "b", "name": "B"}]})

    files = PaginatedFiles()
    client = DriveClient(FakeService(files))
    results = client.list_children("f1")
    assert [item.id for item in results] == ["a", "b"]
    assert files.calls[1][1]["pageToken"] == "token-2"


# -- retries ---------------------------------------------------------------


def test_retryable_status_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sync_md_gdocs.drive.time.sleep", lambda _: None)
    attempts: list[int] = []

    def flaky() -> str:
        attempts.append(1)
        if len(attempts) < 3:
            raise http_error(503)
        return "ok"

    assert with_retries(flaky, "test call") == "ok"
    assert len(attempts) == 3


def test_permission_denied_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sync_md_gdocs.drive.time.sleep", lambda _: None)
    attempts: list[int] = []

    def denied() -> str:
        attempts.append(1)
        raise http_error(403, "insufficientPermissions")

    with pytest.raises(DriveError, match="test call failed"):
        with_retries(denied, "test call")
    assert len(attempts) == 1


def test_rate_limited_403_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sync_md_gdocs.drive.time.sleep", lambda _: None)
    attempts: list[int] = []

    def limited() -> str:
        attempts.append(1)
        if len(attempts) < 2:
            raise http_error(403, "rateLimitExceeded")
        return "ok"

    assert with_retries(limited, "test call") == "ok"
    assert len(attempts) == 2


def test_persistent_failure_raises_drive_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sync_md_gdocs.drive.time.sleep", lambda _: None)

    def always_fails() -> str:
        raise http_error(500)

    with pytest.raises(DriveError) as caught:
        with_retries(always_fails, "listing things")
    assert "listing things failed" in str(caught.value)
    assert "HTTP 500" in str(caught.value)


# -- DriveFile ------------------------------------------------------------


def test_drive_file_url_prefers_web_view_link() -> None:
    file = DriveFile(id="x", name="A", mime_type=GOOGLE_DOC_MIME, web_view_link="https://link")
    assert file.url == "https://link"


def test_drive_file_url_falls_back_to_docs_url() -> None:
    file = DriveFile(id="x", name="A", mime_type=GOOGLE_DOC_MIME)
    assert file.url == "https://docs.google.com/document/d/x/edit"


def test_drive_file_from_api_tolerates_missing_fields() -> None:
    file = DriveFile.from_api({"id": "x"})
    assert file.id == "x"
    assert file.name == ""
