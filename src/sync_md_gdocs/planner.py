"""Turn a validated configuration into a concrete list of sync operations.

The planner reads the filesystem and queries Drive to decide, per source file,
whether a document must be created or updated. Nothing is written here, so the
same code path serves both real runs and ``dry-run``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from .config import DirectoryEntry, FileEntry, SyncConfig
from .discovery import (
    changed_files,
    discover_directory_files,
    filter_to_changed,
    relative_subfolders,
)
from .drive import DriveClient, DriveFile
from .errors import ConfigError, DriveError
from .markdown import derive_title, prepare_markdown

logger = logging.getLogger(__name__)


class Action(str, Enum):
    """What the runner should do with a planned operation."""

    CREATE = "create"
    UPDATE = "update"
    TRASH = "trash"
    SKIP = "skip"
    FAIL = "fail"
    #: Offline validation only: the source file was resolved and its title
    #: derived, but Drive was never contacted, so create-vs-update is unknown.
    VALIDATE = "validate"


@dataclass
class SyncOperation:
    """A single unit of work: one source file to one Google Doc."""

    action: Action
    source: str
    title: str
    markdown: str = ""
    document_id: str | None = None
    folder_id: str | None = None
    url: str = ""
    detail: str = ""

    def as_result(self) -> dict[str, str]:
        """Serialisable form used for the `result` action output."""
        return {
            "source": self.source,
            "title": self.title,
            "document_id": self.document_id or "",
            "url": self.url,
            "action": self.action.value,
            "detail": self.detail,
        }


@dataclass
class Plan:
    """Everything the runner needs to execute."""

    operations: list[SyncOperation] = field(default_factory=list)

    @property
    def actionable(self) -> list[SyncOperation]:
        return [
            operation
            for operation in self.operations
            if operation.action in (Action.CREATE, Action.UPDATE, Action.TRASH)
        ]


class Planner:
    """Builds a :class:`Plan` from a :class:`SyncConfig`.

    Passing ``client=None`` enables **offline validation**: source files, globs
    and titles are all resolved, but Drive is never contacted, so create-vs-update
    cannot be determined and every entry is reported as
    :attr:`Action.VALIDATE`. This is what makes it possible to verify a
    configuration in CI without credentials.
    """

    def __init__(
        self,
        client: DriveClient | None,
        working_directory: Path,
        *,
        only_changed: bool = False,
        env: dict[str, str] | None = None,
    ) -> None:
        self._client = client
        self._root = working_directory
        self._only_changed = only_changed
        self._changed: set[str] | None = None
        if only_changed:
            self._changed = changed_files(working_directory, env=env)
        # Folder listings are reused across files in the same target folder.
        self._folder_cache: dict[str, list[DriveFile]] = {}

    @property
    def offline(self) -> bool:
        return self._client is None

    def build(self, config: SyncConfig) -> Plan:
        plan = Plan()
        for directory_entry in config.directories:
            plan.operations.extend(self._plan_directory(directory_entry))
        for file_entry in config.files:
            plan.operations.append(self._plan_file(file_entry))
        return plan

    # -- directories ---------------------------------------------------------

    def _plan_directory(self, entry: DirectoryEntry) -> list[SyncOperation]:
        root = (self._root / entry.path).resolve()
        discovered = discover_directory_files(entry, self._root)
        selected = filter_to_changed(discovered, self._changed, self._root)

        skipped = len(discovered) - len(selected)
        logger.info(
            "Directory %s: %d file(s) selected%s",
            entry.path,
            len(selected),
            f", {skipped} unchanged" if skipped else "",
        )

        operations: list[SyncOperation] = []
        # Maps target folder -> titles produced, for orphan detection.
        produced: dict[str, set[str]] = {}

        for path in selected:
            operation = self._plan_directory_file(entry, path, root, produced)
            operations.append(operation)

        if entry.delete_orphans:
            operations.extend(self._plan_orphans(entry, produced))

        return operations

    def _plan_directory_file(
        self,
        entry: DirectoryEntry,
        path: Path,
        root: Path,
        produced: dict[str, set[str]],
    ) -> SyncOperation:
        relative = self._relative(path)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return SyncOperation(
                action=Action.FAIL,
                source=relative,
                title="",
                detail=f"could not read file: {exc}",
            )

        markdown, frontmatter = prepare_markdown(
            text=text,
            relative_path=relative,
            strip_frontmatter=entry.strip_frontmatter,
            link_base_url=entry.link_base_url,
        )
        title = derive_title(
            text=text,
            relative_path=relative,
            title_from=entry.title_from,
            frontmatter=frontmatter,
            title_template=entry.title_template,
        )

        try:
            folder_id = self._target_folder(entry, path, root)
        except DriveError as exc:
            return SyncOperation(action=Action.FAIL, source=relative, title=title, detail=str(exc))

        produced.setdefault(folder_id, set()).add(title)

        return self._resolve_by_title(
            source=relative,
            title=title,
            markdown=markdown,
            folder_id=folder_id,
            on_conflict=entry.on_conflict,
            on_missing_target=entry.on_missing_target,
        )

    def _target_folder(self, entry: DirectoryEntry, path: Path, root: Path) -> str:
        if not entry.mirror_subfolders:
            return entry.folder_id
        parts = relative_subfolders(path, root)
        if not parts:
            return entry.folder_id
        if self._client is None:
            # Offline: report the intended path without creating folders.
            return "/".join((entry.folder_id, *parts))
        return self._client.ensure_folder_path(entry.folder_id, parts)

    def _plan_orphans(
        self, entry: DirectoryEntry, produced: dict[str, set[str]]
    ) -> list[SyncOperation]:
        """Trash documents in the target folders that no source file produces."""
        operations: list[SyncOperation] = []
        for folder_id, titles in produced.items():
            for existing in self._children(folder_id):
                if existing.name in titles:
                    continue
                operations.append(
                    SyncOperation(
                        action=Action.TRASH,
                        source=f"{entry.path} (orphan)",
                        title=existing.name,
                        document_id=existing.id,
                        folder_id=folder_id,
                        url=existing.url,
                        detail="no source file produces this document",
                    )
                )
        return operations

    # -- individual files ----------------------------------------------------

    def _plan_file(self, entry: FileEntry) -> SyncOperation:
        path = (self._root / entry.path).resolve()
        relative = self._relative(path)

        if not path.is_file():
            return SyncOperation(
                action=Action.FAIL,
                source=entry.path,
                title=entry.title or "",
                document_id=entry.document_id,
                folder_id=entry.folder_id,
                detail="file does not exist",
            )

        if self._changed is not None and relative not in self._changed:
            return SyncOperation(
                action=Action.SKIP,
                source=relative,
                title=entry.title or "",
                document_id=entry.document_id,
                folder_id=entry.folder_id,
                detail="unchanged in this event",
            )

        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return SyncOperation(
                action=Action.FAIL,
                source=relative,
                title=entry.title or "",
                detail=f"could not read file: {exc}",
            )

        markdown, frontmatter = prepare_markdown(
            text=text,
            relative_path=relative,
            strip_frontmatter=entry.strip_frontmatter,
            link_base_url=entry.link_base_url,
        )
        title = derive_title(
            text=text,
            relative_path=relative,
            title_from=entry.title_from,
            frontmatter=frontmatter,
            title_template=entry.title_template,
            explicit_title=entry.title,
        )

        if entry.document_id:
            # A pinned document is always updated in place: keeping the ID stable
            # is the whole point, so a missing document is an error, not a create.
            return SyncOperation(
                action=Action.VALIDATE if self.offline else Action.UPDATE,
                source=relative,
                title=title,
                markdown=markdown,
                document_id=entry.document_id,
                url=f"https://docs.google.com/document/d/{entry.document_id}/edit",
            )

        assert entry.folder_id is not None  # guaranteed by config validation
        return self._resolve_by_title(
            source=relative,
            title=title,
            markdown=markdown,
            folder_id=entry.folder_id,
            on_conflict=entry.on_conflict,
            on_missing_target=entry.on_missing_target,
        )

    # -- shared resolution ---------------------------------------------------

    def _resolve_by_title(
        self,
        *,
        source: str,
        title: str,
        markdown: str,
        folder_id: str,
        on_conflict: str,
        on_missing_target: str,
    ) -> SyncOperation:
        """Decide create vs update by looking for a document with this title."""
        if self._client is None:
            return SyncOperation(
                action=Action.VALIDATE,
                source=source,
                title=title,
                markdown=markdown,
                folder_id=folder_id,
                detail="validated offline; Drive was not contacted",
            )

        try:
            matches = self._client.find_documents_by_name(folder_id, title)
        except DriveError as exc:
            return SyncOperation(
                action=Action.FAIL, source=source, title=title, folder_id=folder_id, detail=str(exc)
            )

        if len(matches) > 1:
            if on_conflict == "error":
                ids = ", ".join(match.id for match in matches)
                return SyncOperation(
                    action=Action.FAIL,
                    source=source,
                    title=title,
                    folder_id=folder_id,
                    detail=(
                        f"{len(matches)} documents in folder {folder_id} are titled {title!r} "
                        f"({ids}); resolve the duplicates or set `on_conflict: newest`"
                    ),
                )
            logger.warning(
                "%d documents titled %r in folder %s; updating the most recently modified one",
                len(matches),
                title,
                folder_id,
            )

        if matches:
            # `find_documents_by_name` orders by modifiedTime desc.
            target = matches[0]
            return SyncOperation(
                action=Action.UPDATE,
                source=source,
                title=title,
                markdown=markdown,
                document_id=target.id,
                folder_id=folder_id,
                url=target.url,
            )

        if on_missing_target == "error":
            return SyncOperation(
                action=Action.FAIL,
                source=source,
                title=title,
                folder_id=folder_id,
                detail=(
                    f"no document titled {title!r} exists in folder {folder_id} and "
                    "`on_missing_target` is set to `error`"
                ),
            )

        return SyncOperation(
            action=Action.CREATE,
            source=source,
            title=title,
            markdown=markdown,
            folder_id=folder_id,
        )

    def _children(self, folder_id: str) -> list[DriveFile]:
        from .drive import GOOGLE_DOC_MIME

        if self._client is None:
            return []
        if folder_id not in self._folder_cache:
            self._folder_cache[folder_id] = self._client.list_children(
                folder_id, mime_type=GOOGLE_DOC_MIME
            )
        return self._folder_cache[folder_id]

    def _relative(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self._root).as_posix()
        except ValueError as exc:
            raise ConfigError(f"{path} is outside the working directory {self._root}") from exc
