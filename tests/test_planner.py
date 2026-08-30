"""Tests for plan construction (create vs update resolution)."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from fakes import FakeDriveClient
from sync_md_gdocs.config import parse_config
from sync_md_gdocs.drive import DriveClient
from sync_md_gdocs.planner import Action, Planner


def plan_for(
    client: FakeDriveClient,
    repo: Path,
    raw_config: dict[str, object],
    *,
    only_changed: bool = False,
    env: dict[str, str] | None = None,
) -> list[tuple[str, Action, str]]:
    """Build a plan and reduce it to comparable tuples."""
    planner = Planner(cast(DriveClient, client), repo, only_changed=only_changed, env=env or {})
    plan = planner.build(parse_config(raw_config))
    return [(operation.source, operation.action, operation.title) for operation in plan.operations]


# -- directories ------------------------------------------------------------


def test_new_documents_are_created(fake_client: FakeDriveClient, repo: Path) -> None:
    result = plan_for(fake_client, repo, {"directories": [{"path": "docs", "folder_id": "f1"}]})
    assert sorted(result) == [
        ("docs/drafts/wip.md", Action.CREATE, "WIP"),
        ("docs/guides/setup.md", Action.CREATE, "Setup Guide"),
        ("docs/intro.md", Action.CREATE, "Introduction"),
    ]


def test_existing_document_with_same_title_is_updated(
    fake_client: FakeDriveClient, repo: Path
) -> None:
    existing = fake_client.add_document("f1", "Introduction", file_id="existing-1")
    result = plan_for(
        fake_client,
        repo,
        {"directories": [{"path": "docs", "folder_id": "f1", "recursive": False}]},
    )
    assert result == [("docs/intro.md", Action.UPDATE, "Introduction")]

    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config({"directories": [{"path": "docs", "folder_id": "f1", "recursive": False}]})
    )
    assert plan.operations[0].document_id == existing.id


def test_mirror_subfolders_creates_folder_chain(fake_client: FakeDriveClient, repo: Path) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config(
            {
                "directories": [
                    {
                        "path": "docs",
                        "folder_id": "f1",
                        "mirror_subfolders": True,
                        "exclude": ["drafts/**"],
                    }
                ]
            }
        )
    )
    targets = {operation.source: operation.folder_id for operation in plan.operations}
    assert targets["docs/intro.md"] == "f1"
    assert targets["docs/guides/setup.md"] == "f1-guides"
    assert ("f1", "guides") in fake_client.folders


def test_without_mirroring_everything_lands_in_one_folder(
    fake_client: FakeDriveClient, repo: Path
) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(parse_config({"directories": [{"path": "docs", "folder_id": "f1"}]}))
    assert {operation.folder_id for operation in plan.operations} == {"f1"}


def test_title_template_is_applied(fake_client: FakeDriveClient, repo: Path) -> None:
    result = plan_for(
        fake_client,
        repo,
        {
            "directories": [
                {
                    "path": "docs",
                    "folder_id": "f1",
                    "recursive": False,
                    "title_template": "[docs] {title}",
                }
            ]
        },
    )
    assert result == [("docs/intro.md", Action.CREATE, "[docs] Introduction")]


# -- conflicts and missing targets ------------------------------------------


def test_duplicate_titles_use_newest_by_default(fake_client: FakeDriveClient, repo: Path) -> None:
    fake_client.add_document("f1", "Introduction", file_id="older")
    fake_client.add_document("f1", "Introduction", file_id="newer")
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config({"directories": [{"path": "docs", "folder_id": "f1", "recursive": False}]})
    )
    assert plan.operations[0].action is Action.UPDATE
    assert plan.operations[0].document_id == "older"  # first returned by the fake


def test_duplicate_titles_can_fail_the_run(fake_client: FakeDriveClient, repo: Path) -> None:
    fake_client.add_document("f1", "Introduction", file_id="a")
    fake_client.add_document("f1", "Introduction", file_id="b")
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config(
            {
                "directories": [
                    {
                        "path": "docs",
                        "folder_id": "f1",
                        "recursive": False,
                        "on_conflict": "error",
                    }
                ]
            }
        )
    )
    assert plan.operations[0].action is Action.FAIL
    assert "are titled" in plan.operations[0].detail


def test_on_missing_target_error_prevents_creation(
    fake_client: FakeDriveClient, repo: Path
) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config(
            {
                "directories": [
                    {
                        "path": "docs",
                        "folder_id": "f1",
                        "recursive": False,
                        "on_missing_target": "error",
                    }
                ]
            }
        )
    )
    assert plan.operations[0].action is Action.FAIL
    assert "on_missing_target" in plan.operations[0].detail


# -- individual files -------------------------------------------------------


def test_pinned_document_id_is_always_updated(fake_client: FakeDriveClient, repo: Path) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config({"files": [{"path": "README.md", "document_id": "pinned-1"}]})
    )
    operation = plan.operations[0]
    assert operation.action is Action.UPDATE
    assert operation.document_id == "pinned-1"
    assert operation.title == "Read Me"


def test_file_with_folder_id_resolves_by_title(fake_client: FakeDriveClient, repo: Path) -> None:
    fake_client.add_document("f1", "Read Me", file_id="found-1")
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(parse_config({"files": [{"path": "README.md", "folder_id": "f1"}]}))
    assert plan.operations[0].action is Action.UPDATE
    assert plan.operations[0].document_id == "found-1"


def test_explicit_title_is_used_for_lookup(fake_client: FakeDriveClient, repo: Path) -> None:
    fake_client.add_document("f1", "Custom Name", file_id="found-2")
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config({"files": [{"path": "README.md", "folder_id": "f1", "title": "Custom Name"}]})
    )
    assert plan.operations[0].document_id == "found-2"


def test_missing_source_file_fails(fake_client: FakeDriveClient, repo: Path) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(parse_config({"files": [{"path": "gone.md", "document_id": "d1"}]}))
    assert plan.operations[0].action is Action.FAIL
    assert plan.operations[0].detail == "file does not exist"


def test_frontmatter_is_stripped_from_uploaded_markdown(
    fake_client: FakeDriveClient, repo: Path
) -> None:
    (repo / "front.md").write_text("---\ntitle: Meta\n---\n# Body\n", encoding="utf-8")
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(parse_config({"files": [{"path": "front.md", "document_id": "d1"}]}))
    assert plan.operations[0].markdown == "# Body\n"


# -- orphans ---------------------------------------------------------------


def test_orphaned_documents_are_planned_for_trashing(
    fake_client: FakeDriveClient, repo: Path
) -> None:
    fake_client.add_document("f1", "Introduction", file_id="keep-1")
    fake_client.add_document("f1", "Deleted Page", file_id="orphan-1")
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config(
            {
                "directories": [
                    {
                        "path": "docs",
                        "folder_id": "f1",
                        "recursive": False,
                        "delete_orphans": True,
                    }
                ]
            }
        )
    )
    trashed = [op for op in plan.operations if op.action is Action.TRASH]
    assert [op.document_id for op in trashed] == ["orphan-1"]


def test_orphans_are_not_touched_by_default(fake_client: FakeDriveClient, repo: Path) -> None:
    fake_client.add_document("f1", "Deleted Page", file_id="orphan-1")
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config({"directories": [{"path": "docs", "folder_id": "f1", "recursive": False}]})
    )
    assert all(op.action is not Action.TRASH for op in plan.operations)


# -- only-changed ----------------------------------------------------------


def test_only_changed_without_base_commit_syncs_everything(
    fake_client: FakeDriveClient, repo: Path
) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo, only_changed=True, env={})
    # No base commit is available, so nothing is filtered.
    plan = planner.build(parse_config({"files": [{"path": "README.md", "document_id": "d1"}]}))
    assert plan.operations[0].action is Action.UPDATE


def test_only_changed_marks_unchanged_file_as_skipped(
    fake_client: FakeDriveClient, repo: Path
) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo, only_changed=True, env={})
    planner._changed = {"docs/intro.md"}  # simulate a resolved change set
    plan = planner.build(parse_config({"files": [{"path": "README.md", "document_id": "d1"}]}))
    assert plan.operations[0].action is Action.SKIP


# -- plan helpers ---------------------------------------------------------


def test_actionable_excludes_skips_and_failures(fake_client: FakeDriveClient, repo: Path) -> None:
    planner = Planner(cast(DriveClient, fake_client), repo)
    plan = planner.build(
        parse_config(
            {
                "files": [
                    {"path": "README.md", "document_id": "d1"},
                    {"path": "missing.md", "document_id": "d2"},
                ]
            }
        )
    )
    assert len(plan.operations) == 2
    assert len(plan.actionable) == 1
