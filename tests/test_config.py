"""Tests for configuration parsing and validation."""

from __future__ import annotations

import pytest

from sync_md_gdocs.config import (
    SyncConfig,
    parse_config,
    parse_config_yaml,
    validate_runtime_flags,
)
from sync_md_gdocs.errors import ConfigError


def test_minimal_directory_config() -> None:
    config = parse_config(
        {"version": 1, "directories": [{"path": "docs", "folder_id": "folder-1"}]}
    )
    assert len(config.directories) == 1
    entry = config.directories[0]
    assert entry.path == "docs"
    assert entry.folder_id == "folder-1"
    assert entry.recursive is True
    assert entry.mirror_subfolders is False
    assert entry.delete_orphans is False
    assert entry.include == ("**/*.md",)


def test_minimal_file_config_with_document_id() -> None:
    config = parse_config({"files": [{"path": "README.md", "document_id": "doc-1"}]})
    entry = config.files[0]
    assert entry.document_id == "doc-1"
    assert entry.folder_id is None


def test_defaults_are_inherited_and_overridable() -> None:
    config = parse_config(
        {
            "defaults": {
                "title_from": "filename",
                "exclude": ["drafts/**"],
                "strip_frontmatter": False,
            },
            "directories": [
                {"path": "docs", "folder_id": "f1"},
                {"path": "specs", "folder_id": "f2", "title_from": "h1"},
            ],
        }
    )
    assert config.directories[0].title_from == "filename"
    assert config.directories[0].exclude == ("drafts/**",)
    assert config.directories[0].strip_frontmatter is False
    # An entry-level value wins over defaults.
    assert config.directories[1].title_from == "h1"
    # ...but unrelated defaults still apply.
    assert config.directories[1].exclude == ("drafts/**",)


def test_version_must_be_supported() -> None:
    with pytest.raises(ConfigError, match="unsupported configuration version"):
        parse_config({"version": 2, "files": [{"path": "a.md", "document_id": "d"}]})


def test_at_least_one_entry_required() -> None:
    with pytest.raises(ConfigError, match="at least one entry"):
        parse_config({"version": 1, "directories": [], "files": []})


def test_directory_requires_folder_id() -> None:
    with pytest.raises(ConfigError, match=r"directories\[0\]\.folder_id is required"):
        parse_config({"directories": [{"path": "docs"}]})


def test_directory_requires_path() -> None:
    with pytest.raises(ConfigError, match=r"directories\[0\]\.path is required"):
        parse_config({"directories": [{"folder_id": "f1"}]})


def test_file_requires_exactly_one_target() -> None:
    with pytest.raises(ConfigError, match="requires either document_id or folder_id"):
        parse_config({"files": [{"path": "README.md"}]})

    with pytest.raises(ConfigError, match="specify exactly one"):
        parse_config({"files": [{"path": "README.md", "document_id": "d1", "folder_id": "f1"}]})


def test_unknown_keys_are_rejected() -> None:
    with pytest.raises(ConfigError, match="unknown key"):
        parse_config({"directories": [{"path": "docs", "folder_id": "f", "recurse": True}]})


def test_title_is_only_valid_on_file_entries() -> None:
    # `title` is absent from the directory key set, so it surfaces as unknown.
    with pytest.raises(ConfigError, match="unknown key\\(s\\): title"):
        parse_config({"directories": [{"path": "docs", "folder_id": "f", "title": "X"}]})


def test_invalid_choice_values_are_rejected() -> None:
    with pytest.raises(ConfigError, match="title_from must be one of"):
        parse_config({"directories": [{"path": "d", "folder_id": "f", "title_from": "magic"}]})

    with pytest.raises(ConfigError, match="on_conflict must be one of"):
        parse_config({"directories": [{"path": "d", "folder_id": "f", "on_conflict": "maybe"}]})


def test_duplicate_document_ids_are_rejected() -> None:
    with pytest.raises(ConfigError, match="can only have one source file"):
        parse_config(
            {
                "files": [
                    {"path": "a.md", "document_id": "same"},
                    {"path": "b.md", "document_id": "same"},
                ]
            }
        )


def test_duplicate_directory_targets_are_rejected() -> None:
    with pytest.raises(ConfigError, match="more than once"):
        parse_config(
            {
                "directories": [
                    {"path": "docs", "folder_id": "f1"},
                    {"path": "docs/", "folder_id": "f1"},
                ]
            }
        )


def test_same_directory_to_different_folders_is_allowed() -> None:
    config = parse_config(
        {
            "directories": [
                {"path": "docs", "folder_id": "f1"},
                {"path": "docs", "folder_id": "f2"},
            ]
        }
    )
    assert len(config.directories) == 2


def test_parse_config_yaml_reports_bad_yaml() -> None:
    with pytest.raises(ConfigError, match="not valid YAML"):
        parse_config_yaml("directories: [\n  - unbalanced")


def test_parse_config_yaml_rejects_empty_document() -> None:
    with pytest.raises(ConfigError, match="is empty"):
        parse_config_yaml("")


def test_scalar_include_is_accepted() -> None:
    config = parse_config(
        {"directories": [{"path": "docs", "folder_id": "f", "include": "*.markdown"}]}
    )
    assert config.directories[0].include == ("*.markdown",)


def test_delete_orphans_conflicts_with_only_changed() -> None:
    config = parse_config(
        {"directories": [{"path": "docs", "folder_id": "f", "delete_orphans": True}]}
    )
    validate_runtime_flags(config, only_changed=False)

    with pytest.raises(ConfigError, match="cannot be combined with `delete_orphans`"):
        validate_runtime_flags(config, only_changed=True)


def test_only_changed_is_fine_without_delete_orphans() -> None:
    config = parse_config({"directories": [{"path": "docs", "folder_id": "f"}]})
    validate_runtime_flags(config, only_changed=True)


def test_config_must_be_a_mapping() -> None:
    with pytest.raises(ConfigError, match="must be a mapping"):
        parse_config(["docs"])


def test_directories_must_be_a_list() -> None:
    with pytest.raises(ConfigError, match="directories must be a list"):
        parse_config({"directories": {"path": "docs"}})


def test_default_config_is_empty() -> None:
    assert SyncConfig().directories == ()
    assert SyncConfig().files == ()
