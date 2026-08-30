"""Test doubles for the Google Drive client."""

from __future__ import annotations

from typing import Any

from sync_md_gdocs.drive import DriveFile


class FakeDriveClient:
    """In-memory stand-in for :class:`sync_md_gdocs.drive.DriveClient`.

    Mirrors only the surface the planner and runner use, and records every write
    so tests can assert on behaviour rather than on Google API call shapes.
    """

    def __init__(self) -> None:
        # folder_id -> documents in that folder
        self.documents: dict[str, list[DriveFile]] = {}
        self.folders: dict[tuple[str, str], str] = {}
        self.created: list[dict[str, Any]] = []
        self.updated: list[dict[str, Any]] = []
        self.trashed: list[str] = []
        self._next_id = 1

    # -- helpers for tests ---------------------------------------------------

    def add_document(self, folder_id: str, name: str, *, file_id: str = "") -> DriveFile:
        resolved_id = file_id or self._allocate_id()
        document = DriveFile(
            id=resolved_id,
            name=name,
            mime_type="application/vnd.google-apps.document",
            modified_time="2025-01-01T00:00:00.000Z",
            web_view_link=f"https://docs.google.com/document/d/{resolved_id}/edit",
        )
        self.documents.setdefault(folder_id, []).append(document)
        return document

    def _allocate_id(self) -> str:
        file_id = f"doc{self._next_id}"
        self._next_id += 1
        return file_id

    # -- DriveClient surface -------------------------------------------------

    def find_documents_by_name(self, folder_id: str, name: str) -> list[DriveFile]:
        return [item for item in self.documents.get(folder_id, []) if item.name == name]

    def list_children(self, folder_id: str, *, mime_type: str | None = None) -> list[DriveFile]:
        return list(self.documents.get(folder_id, []))

    def ensure_folder_path(self, root_folder_id: str, parts: tuple[str, ...]) -> str:
        current = root_folder_id
        for part in parts:
            key = (current, part)
            if key not in self.folders:
                self.folders[key] = f"{current}-{part}"
            current = self.folders[key]
        return current

    def create_document(self, *, name: str, folder_id: str, markdown: str) -> DriveFile:
        self.created.append({"name": name, "folder_id": folder_id, "markdown": markdown})
        return self.add_document(folder_id, name)

    def update_document(self, *, file_id: str, markdown: str, name: str | None = None) -> DriveFile:
        self.updated.append({"file_id": file_id, "name": name, "markdown": markdown})
        return DriveFile(
            id=file_id,
            name=name or "",
            mime_type="application/vnd.google-apps.document",
            web_view_link=f"https://docs.google.com/document/d/{file_id}/edit",
        )

    def trash_file(self, file_id: str) -> None:
        self.trashed.append(file_id)
