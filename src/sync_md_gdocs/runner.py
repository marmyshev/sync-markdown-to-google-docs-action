"""Execute a plan against Google Drive."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .drive import DriveClient
from .errors import DriveError
from .planner import Action, Plan, SyncOperation

logger = logging.getLogger(__name__)

_QUOTA_HINT = (
    "Service accounts have no personal Drive storage quota, so they cannot create "
    "files in a My Drive folder. Use a Shared Drive folder as the target, or "
    "pre-create the document and reference it with `document_id`."
)


@dataclass
class SyncSummary:
    """Aggregated outcome of a run."""

    created: int = 0
    updated: int = 0
    trashed: int = 0
    skipped: int = 0
    failed: int = 0
    validated: int = 0
    results: list[dict[str, str]] = field(default_factory=list)

    @property
    def synced(self) -> int:
        return self.created + self.updated

    @property
    def ok(self) -> bool:
        return self.failed == 0


class Runner:
    """Applies planned operations, aggregating rather than propagating failures."""

    def __init__(self, client: DriveClient | None, *, dry_run: bool = False) -> None:
        self._client = client
        self._dry_run = dry_run or client is None

    def run(self, plan: Plan) -> SyncSummary:
        summary = SyncSummary()

        for operation in plan.operations:
            if operation.action is Action.SKIP:
                summary.skipped += 1
                logger.info("Skipped %s (%s)", operation.source, operation.detail or "no changes")
            elif operation.action is Action.FAIL:
                summary.failed += 1
                logger.error("Failed %s: %s", operation.source, operation.detail)
            elif operation.action is Action.VALIDATE:
                summary.validated += 1
                logger.info(
                    "Validated %s -> %r%s",
                    operation.source,
                    operation.title,
                    f" in folder {operation.folder_id}" if operation.folder_id else "",
                )
            elif self._dry_run:
                self._log_dry_run(operation)
                self._count(summary, operation.action)
            else:
                self._execute(operation, summary)

            summary.results.append(operation.as_result())

        return summary

    # -- execution -----------------------------------------------------------

    def _execute(self, operation: SyncOperation, summary: SyncSummary) -> None:
        assert self._client is not None  # `dry_run` is forced on when absent
        try:
            if operation.action is Action.CREATE:
                assert operation.folder_id is not None
                created = self._client.create_document(
                    name=operation.title,
                    folder_id=operation.folder_id,
                    markdown=operation.markdown,
                )
                operation.document_id = created.id
                operation.url = created.url
                summary.created += 1

            elif operation.action is Action.UPDATE:
                assert operation.document_id is not None
                updated = self._client.update_document(
                    file_id=operation.document_id,
                    markdown=operation.markdown,
                    name=operation.title,
                )
                operation.url = updated.url
                summary.updated += 1

            elif operation.action is Action.TRASH:
                assert operation.document_id is not None
                self._client.trash_file(operation.document_id)
                summary.trashed += 1

        except DriveError as exc:
            operation.action = Action.FAIL
            operation.detail = self._annotate(str(exc))
            summary.failed += 1
            logger.error("Failed %s: %s", operation.source, operation.detail)

    def _log_dry_run(self, operation: SyncOperation) -> None:
        if operation.action is Action.CREATE:
            logger.info(
                "[dry-run] would create %r in folder %s (from %s)",
                operation.title,
                operation.folder_id,
                operation.source,
            )
        elif operation.action is Action.UPDATE:
            logger.info(
                "[dry-run] would update document %s titled %r (from %s)",
                operation.document_id,
                operation.title,
                operation.source,
            )
        elif operation.action is Action.TRASH:
            logger.info(
                "[dry-run] would trash document %s titled %r",
                operation.document_id,
                operation.title,
            )

    @staticmethod
    def _count(summary: SyncSummary, action: Action) -> None:
        if action is Action.CREATE:
            summary.created += 1
        elif action is Action.UPDATE:
            summary.updated += 1
        elif action is Action.TRASH:
            summary.trashed += 1

    @staticmethod
    def _annotate(message: str) -> str:
        """Append actionable hints to opaque Drive errors."""
        lowered = message.lower()
        if "storagequotaexceeded" in lowered or "storage quota" in lowered:
            return f"{message}. {_QUOTA_HINT}"
        if "notfound" in lowered or "http 404" in lowered:
            return (
                f"{message}. Check that the ID is correct and that the document or folder "
                "is shared with the service account"
            )
        if "http 403" in lowered:
            return (
                f"{message}. Share the target folder or document with the service account "
                "e-mail, granting at least Content manager / Editor access"
            )
        return message
