"""Tests for file discovery and change filtering."""

from __future__ import annotations

from pathlib import Path

import pytest

from sync_md_gdocs.config import DirectoryEntry
from sync_md_gdocs.discovery import (
    changed_files,
    discover_directory_files,
    filter_to_changed,
    matches_any,
    relative_subfolders,
)
from sync_md_gdocs.errors import ConfigError

# -- pattern matching -------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "pattern"),
    [
        ("intro.md", "**/*.md"),
        ("guides/setup.md", "**/*.md"),
        ("guides/setup.md", "guides/*.md"),
        ("drafts/wip.md", "drafts/**"),
        ("drafts", "drafts/**"),
        ("notes.markdown", "**/*.markdown"),
    ],
)
def test_matches_any_positive(path: str, pattern: str) -> None:
    assert matches_any(path, (pattern,)) is True


@pytest.mark.parametrize(
    ("path", "pattern"),
    [
        ("notes.txt", "**/*.md"),
        ("published/a.md", "drafts/**"),
        ("guides/deep/setup.md", "guides/*.md"),
    ],
)
def test_matches_any_negative(path: str, pattern: str) -> None:
    assert matches_any(path, (pattern,)) is False


def test_matches_any_with_no_patterns() -> None:
    assert matches_any("a.md", ()) is False


# -- directory discovery ----------------------------------------------------


def entry(**overrides: object) -> DirectoryEntry:
    values: dict[str, object] = {"path": "docs", "folder_id": "f1"}
    values.update(overrides)
    return DirectoryEntry(**values)  # type: ignore[arg-type]


def test_recursive_discovery_finds_nested_markdown(repo: Path) -> None:
    found = discover_directory_files(entry(), repo)
    relative = sorted(item.relative_to(repo).as_posix() for item in found)
    assert relative == [
        "docs/drafts/wip.md",
        "docs/guides/setup.md",
        "docs/intro.md",
    ]


def test_non_recursive_discovery_stays_top_level(repo: Path) -> None:
    found = discover_directory_files(entry(recursive=False), repo)
    relative = [item.relative_to(repo).as_posix() for item in found]
    assert relative == ["docs/intro.md"]


def test_exclude_patterns_are_applied(repo: Path) -> None:
    found = discover_directory_files(entry(exclude=("drafts/**",)), repo)
    relative = sorted(item.relative_to(repo).as_posix() for item in found)
    assert relative == ["docs/guides/setup.md", "docs/intro.md"]


def test_non_markdown_files_are_ignored(repo: Path) -> None:
    found = discover_directory_files(entry(), repo)
    assert all(item.suffix == ".md" for item in found)


def test_custom_include_pattern(repo: Path) -> None:
    (repo / "docs" / "extra.markdown").write_text("# Extra\n", encoding="utf-8")
    found = discover_directory_files(entry(include=("**/*.markdown",)), repo)
    relative = [item.relative_to(repo).as_posix() for item in found]
    assert relative == ["docs/extra.markdown"]


def test_missing_directory_raises(repo: Path) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        discover_directory_files(entry(path="nope"), repo)


def test_file_instead_of_directory_raises(repo: Path) -> None:
    with pytest.raises(ConfigError, match="is not a directory"):
        discover_directory_files(entry(path="README.md"), repo)


def test_directory_outside_repository_is_rejected(repo: Path) -> None:
    with pytest.raises(ConfigError, match="outside the working directory"):
        discover_directory_files(entry(path="../"), repo)


def test_results_are_sorted(repo: Path) -> None:
    found = discover_directory_files(entry(), repo)
    assert found == sorted(found)


def test_git_directory_is_never_walked(repo: Path) -> None:
    git_dir = repo / "docs" / ".git"
    git_dir.mkdir()
    (git_dir / "hook.md").write_text("# Hook\n", encoding="utf-8")
    found = discover_directory_files(entry(), repo)
    assert all(".git" not in item.parts for item in found)


# -- subfolder mapping ------------------------------------------------------


def test_relative_subfolders(repo: Path) -> None:
    root = repo / "docs"
    assert relative_subfolders(root / "guides" / "setup.md", root) == ("guides",)
    assert relative_subfolders(root / "intro.md", root) == ()


# -- change filtering -------------------------------------------------------


def test_filter_to_changed_keeps_only_matches(repo: Path) -> None:
    paths = [repo / "docs" / "intro.md", repo / "docs" / "guides" / "setup.md"]
    kept = filter_to_changed(paths, {"docs/intro.md"}, repo)
    assert kept == [repo / "docs" / "intro.md"]


def test_filter_to_changed_with_none_keeps_everything(repo: Path) -> None:
    paths = [repo / "docs" / "intro.md"]
    assert filter_to_changed(paths, None, repo) == paths


def test_changed_files_without_base_returns_none(repo: Path) -> None:
    assert changed_files(repo, env={"GITHUB_EVENT_NAME": "workflow_dispatch"}) is None


def test_changed_files_with_all_zero_base_returns_none(repo: Path) -> None:
    result = changed_files(repo, env={"GITHUB_EVENT_NAME": "push", "GITHUB_EVENT_BEFORE": "0" * 40})
    assert result is None
