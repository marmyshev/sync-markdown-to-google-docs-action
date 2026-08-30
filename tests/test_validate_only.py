"""Tests for offline validation (`validate-only`).

Offline mode must resolve source files, globs and titles without touching the
Drive API, so a configuration can be checked in CI without credentials.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sync_md_gdocs.config import parse_config
from sync_md_gdocs.inputs import load_inputs
from sync_md_gdocs.planner import Action, Planner
from sync_md_gdocs.reporting import build_summary_markdown
from sync_md_gdocs.runner import Runner


def env(**values: str) -> dict[str, str]:
    return {f"INPUT_{name.upper().replace('-', '_')}": value for name, value in values.items()}


def test_planner_is_offline_without_a_client(repo: Path) -> None:
    planner = Planner(None, repo)
    assert planner.offline is True


def test_directory_entries_are_validated_offline(repo: Path) -> None:
    planner = Planner(None, repo)
    plan = planner.build(parse_config({"directories": [{"path": "docs", "folder_id": "f1"}]}))
    assert {operation.action for operation in plan.operations} == {Action.VALIDATE}
    assert sorted(operation.title for operation in plan.operations) == [
        "Introduction",
        "Setup Guide",
        "WIP",
    ]


def test_pinned_files_are_validated_offline(repo: Path) -> None:
    planner = Planner(None, repo)
    plan = planner.build(parse_config({"files": [{"path": "README.md", "document_id": "d1"}]}))
    operation = plan.operations[0]
    assert operation.action is Action.VALIDATE
    assert operation.document_id == "d1"
    assert operation.title == "Read Me"


def test_missing_files_still_fail_offline(repo: Path) -> None:
    planner = Planner(None, repo)
    plan = planner.build(parse_config({"files": [{"path": "gone.md", "document_id": "d1"}]}))
    assert plan.operations[0].action is Action.FAIL


def test_mirror_subfolders_reports_intended_path_offline(repo: Path) -> None:
    planner = Planner(None, repo)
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
    assert targets["docs/guides/setup.md"] == "f1/guides"


def test_orphan_detection_is_inert_offline(repo: Path) -> None:
    planner = Planner(None, repo)
    plan = planner.build(
        parse_config(
            {
                "directories": [
                    {"path": "docs", "folder_id": "f1", "delete_orphans": True},
                ]
            }
        )
    )
    assert all(operation.action is not Action.TRASH for operation in plan.operations)


def test_runner_counts_validations_and_writes_nothing(repo: Path) -> None:
    planner = Planner(None, repo)
    plan = planner.build(parse_config({"directories": [{"path": "docs", "folder_id": "f1"}]}))
    summary = Runner(None).run(plan)

    assert summary.validated == 3
    assert summary.created == 0
    assert summary.updated == 0
    assert summary.ok is True


def test_validation_results_are_reported(repo: Path) -> None:
    planner = Planner(None, repo)
    plan = planner.build(parse_config({"files": [{"path": "README.md", "folder_id": "f1"}]}))
    summary = Runner(None).run(plan)
    markdown = build_summary_markdown(summary, validate_only=True)

    assert "(validation only)" in markdown
    assert "validated" in markdown
    assert "Read Me" in markdown


def test_credentials_are_optional_in_validate_only_mode(repo: Path) -> None:
    inputs = load_inputs(
        env=env(
            **{
                "working-directory": str(repo),
                "directory": "docs",
                "folder-id": "f1",
                "validate-only": "true",
            }
        )
    )
    assert inputs.validate_only is True
    assert inputs.credentials == ""


def test_credentials_are_required_without_validate_only(repo: Path) -> None:
    from sync_md_gdocs.errors import InputError

    with pytest.raises(InputError, match="`credentials` is required"):
        load_inputs(
            env=env(**{"working-directory": str(repo), "directory": "docs", "folder-id": "f1"})
        )


def test_missing_credentials_error_mentions_validate_only(repo: Path) -> None:
    from sync_md_gdocs.errors import InputError

    with pytest.raises(InputError, match="validate-only"):
        load_inputs(env=env(**{"working-directory": str(repo)}))
