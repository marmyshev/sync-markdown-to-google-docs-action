"""Google Drive API wrapper.

Drive performs the Markdown → Google Doc conversion server-side: uploading media
with content type ``text/markdown`` while requesting the file metadata
``mimeType: application/vnd.google-apps.document`` produces a native Google Doc.
No Docs API call is required.
"""

from __future__ import annotations

import io
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseUpload

from .errors import DriveError

logger = logging.getLogger(__name__)

GOOGLE_DOC_MIME = "application/vnd.google-apps.document"
GOOGLE_FOLDER_MIME = "application/vnd.google-apps.folder"
MARKDOWN_MIME = "text/markdown"

_RETRYABLE_STATUSES = frozenset({403, 408, 429, 500, 502, 503, 504})
_RETRYABLE_403_REASONS = frozenset(
    {"rateLimitExceeded", "userRateLimitExceeded", "sharingRateLimitExceeded"}
)
_MAX_ATTEMPTS = 5
_BASE_DELAY_SECONDS = 1.0

T = TypeVar("T")


@dataclass(frozen=True)
class DriveFile:
    """A Drive file, reduced to the fields this action needs."""

    id: str
    name: str
    mime_type: str
    modified_time: str = ""
    web_view_link: str = ""

    @classmethod
    def from_api(cls, payload: dict[str, Any]) -> DriveFile:
        return cls(
            id=str(payload["id"]),
            name=str(payload.get("name", "")),
            mime_type=str(payload.get("mimeType", "")),
            modified_time=str(payload.get("modifiedTime", "")),
            web_view_link=str(payload.get("webViewLink", "")),
        )

    @property
    def url(self) -> str:
        return self.web_view_link or f"https://docs.google.com/document/d/{self.id}/edit"


def escape_query_value(value: str) -> str:
    """Escape a string for use inside a Drive query literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _http_status(error: HttpError) -> int:
    status: Any = getattr(getattr(error, "resp", None), "status", None)
    try:
        return int(status)
    except (TypeError, ValueError):
        return 0


def _error_reason(error: HttpError) -> str:
    try:
        details: Any = error.error_details
    except (AttributeError, ValueError):
        return ""
    if isinstance(details, list) and details and isinstance(details[0], dict):
        return str(details[0].get("reason", ""))
    return ""


def _is_retryable(error: HttpError) -> bool:
    status = _http_status(error)
    if status == 403:
        # 403 covers both quota throttling (retryable) and permission denied
        # (never retryable); only the reason distinguishes them.
        return _error_reason(error) in _RETRYABLE_403_REASONS
    return status in _RETRYABLE_STATUSES


def _describe(error: HttpError) -> str:
    status = _http_status(error)
    reason = _error_reason(error)
    try:
        message = str(error.reason or "").strip()
    except (AttributeError, ValueError):
        message = ""
    parts = [part for part in (f"HTTP {status}" if status else "", reason, message) if part]
    return " — ".join(parts) or str(error)


def with_retries(operation: Callable[[], T], description: str) -> T:
    """Execute a Drive call, retrying transient failures with backoff."""
    last_error: HttpError | None = None

    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            return operation()
        except HttpError as error:
            last_error = error
            if not _is_retryable(error) or attempt == _MAX_ATTEMPTS:
                break
            delay = _BASE_DELAY_SECONDS * (2 ** (attempt - 1)) + random.uniform(0, 0.5)  # noqa: S311
            logger.warning(
                "%s failed (%s); retrying in %.1fs (attempt %d/%d)",
                description,
                _describe(error),
                delay,
                attempt,
                _MAX_ATTEMPTS,
            )
            time.sleep(delay)

    assert last_error is not None  # a break always follows an assignment
    raise DriveError(f"{description} failed: {_describe(last_error)}") from last_error


class DriveClient:
    """Thin, typed facade over the Drive v3 ``files`` collection.

    Every call passes ``supportsAllDrives`` so that Shared Drives work; a service
    account has no personal storage quota, so Shared Drives are the normal
    target.
    """

    _FILE_FIELDS = "id, name, mimeType, modifiedTime, webViewLink"

    def __init__(self, service: Any) -> None:
        self._files = service.files()

    @classmethod
    def from_credentials(cls, credentials: Any) -> DriveClient:
        service = build("drive", "v3", credentials=credentials, cache_discovery=False)
        return cls(service)

    # -- reads ---------------------------------------------------------------

    def get_file(self, file_id: str) -> DriveFile:
        """Fetch a single file's metadata."""
        payload = with_retries(
            lambda: self._files.get(
                fileId=file_id,
                fields=self._FILE_FIELDS,
                supportsAllDrives=True,
            ).execute(),
            f"fetching metadata for file {file_id}",
        )
        return DriveFile.from_api(payload)

    def list_children(self, folder_id: str, *, mime_type: str | None = None) -> list[DriveFile]:
        """List every non-trashed child of a folder, following pagination."""
        clauses = [f"'{escape_query_value(folder_id)}' in parents", "trashed = false"]
        if mime_type:
            clauses.append(f"mimeType = '{escape_query_value(mime_type)}'")
        query = " and ".join(clauses)

        results: list[DriveFile] = []
        page_token: str | None = None
        while True:

            def fetch(token: str | None = page_token) -> Any:
                return self._files.list(
                    q=query,
                    fields=f"nextPageToken, files({self._FILE_FIELDS})",
                    pageSize=1000,
                    pageToken=token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                    corpora="allDrives",
                    orderBy="modifiedTime desc",
                ).execute()

            response = with_retries(fetch, f"listing children of folder {folder_id}")
            results.extend(DriveFile.from_api(item) for item in response.get("files", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                return results

    def find_documents_by_name(self, folder_id: str, name: str) -> list[DriveFile]:
        """Find Google Docs with an exact title inside a folder, newest first."""
        query = " and ".join(
            [
                f"name = '{escape_query_value(name)}'",
                f"'{escape_query_value(folder_id)}' in parents",
                f"mimeType = '{GOOGLE_DOC_MIME}'",
                "trashed = false",
            ]
        )
        response = with_retries(
            lambda: self._files.list(
                q=query,
                fields=f"files({self._FILE_FIELDS})",
                pageSize=100,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
                corpora="allDrives",
                orderBy="modifiedTime desc",
            ).execute(),
            f"searching for document {name!r} in folder {folder_id}",
        )
        return [DriveFile.from_api(item) for item in response.get("files", [])]

    def find_folder_by_name(self, parent_id: str, name: str) -> DriveFile | None:
        """Find a subfolder by exact name."""
        query = " and ".join(
            [
                f"name = '{escape_query_value(name)}'",
                f"'{escape_query_value(parent_id)}' in parents",
                f"mimeType = '{GOOGLE_FOLDER_MIME}'",
                "trashed = false",
            ]
        )
        response = with_retries(
            lambda: self._files.list(
                q=query,
                fields=f"files({self._FILE_FIELDS})",
                pageSize=10,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
                corpora="allDrives",
            ).execute(),
            f"searching for folder {name!r} in {parent_id}",
        )
        files = response.get("files", [])
        return DriveFile.from_api(files[0]) if files else None

    # -- writes --------------------------------------------------------------

    def create_folder(self, parent_id: str, name: str) -> DriveFile:
        """Create a subfolder."""
        payload = with_retries(
            lambda: self._files.create(
                body={"name": name, "mimeType": GOOGLE_FOLDER_MIME, "parents": [parent_id]},
                fields=self._FILE_FIELDS,
                supportsAllDrives=True,
            ).execute(),
            f"creating folder {name!r} in {parent_id}",
        )
        logger.info("Created Drive folder %r (%s)", name, payload["id"])
        return DriveFile.from_api(payload)

    def ensure_folder_path(self, root_folder_id: str, parts: tuple[str, ...]) -> str:
        """Resolve (creating as needed) a chain of subfolders, returning the leaf ID."""
        current = root_folder_id
        for part in parts:
            existing = self.find_folder_by_name(current, part)
            current = existing.id if existing else self.create_folder(current, part).id
        return current

    def create_document(self, *, name: str, folder_id: str, markdown: str) -> DriveFile:
        """Create a new Google Doc from Markdown."""
        media = self._media(markdown)
        payload = with_retries(
            lambda: self._files.create(
                body={"name": name, "mimeType": GOOGLE_DOC_MIME, "parents": [folder_id]},
                media_body=media,
                fields=self._FILE_FIELDS,
                supportsAllDrives=True,
            ).execute(),
            f"creating document {name!r} in folder {folder_id}",
        )
        logger.info("Created Google Doc %r (%s)", name, payload["id"])
        return DriveFile.from_api(payload)

    def update_document(
        self,
        *,
        file_id: str,
        markdown: str,
        name: str | None = None,
        keep_revision_forever: bool = False,
    ) -> DriveFile:
        """Replace an existing document's content.

        The document ID, URL, sharing settings and comments are preserved, and
        the previous content stays available in the document's revision history.
        """
        media = self._media(markdown)
        body: dict[str, Any] = {}
        if name:
            body["name"] = name

        payload = with_retries(
            lambda: self._files.update(
                fileId=file_id,
                body=body,
                media_body=media,
                fields=self._FILE_FIELDS,
                supportsAllDrives=True,
                keepRevisionForever=keep_revision_forever,
            ).execute(),
            f"updating document {file_id}",
        )
        logger.info("Updated Google Doc %r (%s)", payload.get("name", name), file_id)
        return DriveFile.from_api(payload)

    def trash_file(self, file_id: str) -> None:
        """Move a file to the trash (recoverable, unlike a hard delete)."""
        with_retries(
            lambda: self._files.update(
                fileId=file_id,
                body={"trashed": True},
                fields="id",
                supportsAllDrives=True,
            ).execute(),
            f"trashing file {file_id}",
        )
        logger.info("Moved Drive file %s to trash", file_id)

    @staticmethod
    def _media(markdown: str) -> Any:
        """Wrap Markdown text as resumable upload media.

        ``text/markdown`` is what triggers Drive's Markdown importer.
        """
        return MediaIoBaseUpload(
            io.BytesIO(markdown.encode("utf-8")),
            mimetype=MARKDOWN_MIME,
            resumable=True,
        )
