"""Shared test fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from fakes import FakeDriveClient


@pytest.fixture
def fake_client() -> FakeDriveClient:
    return FakeDriveClient()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A minimal repository tree used by discovery and planner tests."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guides").mkdir()
    (tmp_path / "docs" / "drafts").mkdir()

    (tmp_path / "README.md").write_text("# Read Me\n\nRoot document.\n", encoding="utf-8")
    (tmp_path / "docs" / "intro.md").write_text("# Introduction\n\nHello.\n", encoding="utf-8")
    (tmp_path / "docs" / "guides" / "setup.md").write_text(
        "# Setup Guide\n\nSteps.\n", encoding="utf-8"
    )
    (tmp_path / "docs" / "drafts" / "wip.md").write_text("# WIP\n", encoding="utf-8")
    (tmp_path / "docs" / "notes.txt").write_text("not markdown\n", encoding="utf-8")
    return tmp_path
