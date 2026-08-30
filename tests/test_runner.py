"""Tests for plan execution."""

from __future__ import annotations

from typing import cast

import pytest

from fakes import FakeDriveClient
from sync_md_gdocs.drive import DriveClient
from sync_md_gdocs.errors import DriveError
from sync_md_gdocs.planner import Action, Plan, SyncOperation
from sync_md_gdocs.runner import Runner


def create_op(**overrides: object) -> SyncOperation:
    values: dict[str, object] = {
        "action": Action.CREATE,
        "source": "docs/a.md",
        "title": "A",
        "markdown": "# A\n",
        "folder_id": "f1",
    }
    values.update(overrides)
    return SyncOperation(**values)  # type: ignore[arg-type]


def update_op(**overrides: object) -> SyncOperation:
    values: dict[str, object] = {
        "action": Action.UPDATE,
        "source": "docs/b.md",
        "title": "B",
        "markdown": "# B\n",
        "document_id": "doc-b",
    }
    values.update(overrides)
    return SyncOperation(**values)  # type: ignore[arg-type]


def test_create_is_executed(fake_client: FakeDriveClient) -> None:
    summary = Runner(cast(DriveClient, fake_client)).run(Plan([create_op()]))
    assert summary.created == 1
    assert summary.synced == 1
    assert fake_client.created == [{"name": "A", "folder_id": "f1", "markdown": "# A\n"}]


def test_create_records_new_document_id(fake_client: FakeDriveClient) -> None:
    operation = create_op()
    Runner(cast(DriveClient, fake_client)).run(Plan([operation]))
    assert operation.document_id
    assert operation.url


def test_update_is_executed(fake_client: FakeDriveClient) -> None:
    summary = Runner(cast(DriveClient, fake_client)).run(Plan([update_op()]))
    assert summary.updated == 1
    assert fake_client.updated == [{"file_id": "doc-b", "name": "B", "markdown": "# B\n"}]


def test_trash_is_executed(fake_client: FakeDriveClient) -> None:
    operation = SyncOperation(
        action=Action.TRASH, source="orphan", title="Old", document_id="doc-old"
    )
    summary = Runner(cast(DriveClient, fake_client)).run(Plan([operation]))
    assert summary.trashed == 1
    assert fake_client.trashed == ["doc-old"]


def test_skip_and_fail_are_counted(fake_client: FakeDriveClient) -> None:
    plan = Plan(
        [
            SyncOperation(action=Action.SKIP, source="a.md", title="A", detail="unchanged"),
            SyncOperation(action=Action.FAIL, source="b.md", title="B", detail="broken"),
        ]
    )
    summary = Runner(cast(DriveClient, fake_client)).run(plan)
    assert summary.skipped == 1
    assert summary.failed == 1
    assert summary.ok is False


def test_dry_run_performs_no_writes(fake_client: FakeDriveClient) -> None:
    plan = Plan([create_op(), update_op()])
    summary = Runner(cast(DriveClient, fake_client), dry_run=True).run(plan)
    assert summary.created == 1
    assert summary.updated == 1
    assert fake_client.created == []
    assert fake_client.updated == []
    assert fake_client.trashed == []


def test_failures_are_aggregated_and_run_continues(fake_client: FakeDriveClient) -> None:
    def explode(**_: object) -> None:
        raise DriveError("creating document failed: HTTP 403 — forbidden")

    fake_client.create_document = explode  # type: ignore[assignment]

    plan = Plan([create_op(), update_op()])
    summary = Runner(cast(DriveClient, fake_client)).run(plan)

    assert summary.failed == 1
    # The second operation still ran.
    assert summary.updated == 1


def test_quota_error_gets_a_shared_drive_hint(fake_client: FakeDriveClient) -> None:
    def explode(**_: object) -> None:
        raise DriveError("creating document failed: storageQuotaExceeded")

    fake_client.create_document = explode  # type: ignore[assignment]

    operation = create_op()
    Runner(cast(DriveClient, fake_client)).run(Plan([operation]))
    assert "Shared Drive" in operation.detail


def test_not_found_error_gets_a_sharing_hint(fake_client: FakeDriveClient) -> None:
    def explode(**_: object) -> None:
        raise DriveError("updating document failed: HTTP 404 — notFound")

    fake_client.update_document = explode  # type: ignore[assignment]

    operation = update_op()
    Runner(cast(DriveClient, fake_client)).run(Plan([operation]))
    assert "shared with the service account" in operation.detail


def test_permission_error_gets_a_sharing_hint(fake_client: FakeDriveClient) -> None:
    def explode(**_: object) -> None:
        raise DriveError("updating document failed: HTTP 403 — insufficientPermissions")

    fake_client.update_document = explode  # type: ignore[assignment]

    operation = update_op()
    Runner(cast(DriveClient, fake_client)).run(Plan([operation]))
    assert "Content manager" in operation.detail


def test_results_include_every_operation(fake_client: FakeDriveClient) -> None:
    plan = Plan(
        [
            create_op(),
            SyncOperation(action=Action.SKIP, source="s.md", title="S"),
        ]
    )
    summary = Runner(cast(DriveClient, fake_client)).run(plan)
    assert len(summary.results) == 2
    assert {result["action"] for result in summary.results} == {"create", "skip"}


@pytest.mark.parametrize("dry_run", [True, False])
def test_summary_ok_when_nothing_failed(fake_client: FakeDriveClient, dry_run: bool) -> None:
    summary = Runner(cast(DriveClient, fake_client), dry_run=dry_run).run(Plan([create_op()]))
    assert summary.ok is True
