"""Tests for action input parsing and shorthand normalisation."""

from __future__ import annotations

from pathlib import Path

import pytest

from sync_md_gdocs.errors import InputError
from sync_md_gdocs.inputs import (
    build_shorthand_config,
    env_names,
    get_bool_input,
    get_input,
    get_multiline_input,
    load_inputs,
    resolve_config,
)

CREDENTIALS = '{"type": "service_account"}'


def env(**values: str) -> dict[str, str]:
    """Build an ``INPUT_*`` environment from friendly input names.

    Uses the underscore spelling; :func:`github_env` covers the dashed spelling
    that GitHub actually produces.
    """
    return {f"INPUT_{name.upper().replace('-', '_')}": value for name, value in values.items()}


def github_env(**values: str) -> dict[str, str]:
    """Build the environment exactly as the Actions runner does (dashes kept)."""
    return {f"INPUT_{name.upper()}": value for name, value in values.items()}


# -- environment variable naming -------------------------------------------


def test_env_names_keeps_dashes_and_also_accepts_underscores() -> None:
    # GitHub does not translate dashes; both spellings must be recognised.
    assert env_names("validate-only") == ("INPUT_VALIDATE-ONLY", "INPUT_VALIDATE_ONLY")


def test_env_names_for_a_simple_name() -> None:
    assert env_names("credentials") == ("INPUT_CREDENTIALS",)


def test_dashed_input_is_read_as_github_sets_it() -> None:
    assert get_input("folder-id", env={"INPUT_FOLDER-ID": "f1"}) == "f1"


def test_underscored_input_is_also_read() -> None:
    assert get_input("folder-id", env={"INPUT_FOLDER_ID": "f1"}) == "f1"


def test_dashed_boolean_input_is_read() -> None:
    assert get_bool_input("validate-only", env={"INPUT_VALIDATE-ONLY": "true"}) is True


def test_dashed_spelling_wins_over_underscored() -> None:
    value = get_input(
        "folder-id", env={"INPUT_FOLDER-ID": "dashed", "INPUT_FOLDER_ID": "underscored"}
    )
    assert value == "dashed"


def test_empty_value_is_not_replaced_by_the_default() -> None:
    # GitHub sets every declared input, so an explicit empty value must not
    # silently fall back to the caller's default.
    assert get_input("config-file", default="fallback", env={"INPUT_CONFIG-FILE": ""}) == ""


def test_shorthand_works_with_the_real_github_environment(tmp_path: Path) -> None:
    config, source = resolve_config(
        tmp_path,
        env=github_env(
            **{
                "directory": "docs",
                "folder-id": "gh-folder",
                "mirror-subfolders": "true",
                "config-file": ".github/sync-markdown-to-google-docs.yml",
            }
        ),
    )
    assert config.directories[0].folder_id == "gh-folder"
    assert config.directories[0].mirror_subfolders is True
    assert source == "shorthand action inputs"


# -- primitives -------------------------------------------------------------


@pytest.mark.parametrize("value", ["true", "TRUE", "yes", "1", "on"])
def test_bool_input_truthy(value: str) -> None:
    assert get_bool_input("flag", env=env(flag=value)) is True


@pytest.mark.parametrize("value", ["false", "No", "0", "off"])
def test_bool_input_falsy(value: str) -> None:
    assert get_bool_input("flag", env=env(flag=value)) is False


def test_bool_input_uses_default_when_unset() -> None:
    assert get_bool_input("flag", default=True, env={}) is True


def test_bool_input_rejects_garbage() -> None:
    with pytest.raises(InputError, match="must be a boolean"):
        get_bool_input("flag", env=env(flag="perhaps"))


def test_multiline_input_drops_blanks_and_comments() -> None:
    raw = "a.md\n\n  # a comment\n  b.md  \n"
    assert get_multiline_input("files", env=env(files=raw)) == ("a.md", "b.md")


# -- shorthand --------------------------------------------------------------


def test_shorthand_directory_only() -> None:
    raw = build_shorthand_config(env=env(directory="docs", **{"folder-id": "folder-1"}))
    assert raw["directories"] == [
        {"path": "docs", "folder_id": "folder-1", "recursive": True, "mirror_subfolders": False}
    ]
    assert raw["files"] == []


def test_shorthand_directory_requires_folder_id() -> None:
    with pytest.raises(InputError, match="`directory` requires `folder-id`"):
        build_shorthand_config(env=env(directory="docs"))


def test_shorthand_files_with_document_ids() -> None:
    raw = build_shorthand_config(env=env(files="README.md=doc1\nCHANGELOG.md=doc2"))
    assert raw["files"] == [
        {"path": "README.md", "document_id": "doc1"},
        {"path": "CHANGELOG.md", "document_id": "doc2"},
    ]


def test_shorthand_bare_file_uses_folder_id() -> None:
    raw = build_shorthand_config(env=env(files="CONTRIBUTING.md", **{"folder-id": "folder-1"}))
    assert raw["files"] == [{"path": "CONTRIBUTING.md", "folder_id": "folder-1"}]


def test_shorthand_bare_file_without_folder_id_is_rejected() -> None:
    with pytest.raises(InputError, match="`folder-id` must be set"):
        build_shorthand_config(env=env(files="CONTRIBUTING.md"))


def test_shorthand_file_with_trailing_equals_is_rejected() -> None:
    with pytest.raises(InputError, match="no document ID"):
        build_shorthand_config(env=env(files="README.md="))


def test_shorthand_directory_and_files_combined() -> None:
    raw = build_shorthand_config(
        env=env(
            directory="docs",
            files="README.md=doc1\nCONTRIBUTING.md",
            **{"folder-id": "folder-1", "mirror-subfolders": "true"},
        )
    )
    assert raw["directories"][0]["mirror_subfolders"] is True
    assert raw["files"] == [
        {"path": "README.md", "document_id": "doc1"},
        {"path": "CONTRIBUTING.md", "folder_id": "folder-1"},
    ]


def test_shorthand_exclude_and_include_patterns() -> None:
    raw = build_shorthand_config(
        env=env(
            directory="docs",
            include="**/*.md\n**/*.markdown",
            exclude="drafts/**\n_partials/**",
            **{"folder-id": "f1"},
        )
    )
    assert raw["defaults"]["include"] == ["**/*.md", "**/*.markdown"]
    assert raw["defaults"]["exclude"] == ["drafts/**", "_partials/**"]


def test_shorthand_rejects_bad_title_from() -> None:
    with pytest.raises(InputError, match="`title-from` must be one of"):
        build_shorthand_config(
            env=env(directory="docs", **{"folder-id": "f1", "title-from": "vibes"})
        )


def test_shorthand_requires_some_input() -> None:
    with pytest.raises(InputError, match="no configuration found"):
        build_shorthand_config(env={})


# -- precedence -------------------------------------------------------------


def test_config_file_wins_when_only_defaulted_shorthand_is_present(tmp_path: Path) -> None:
    """Regression: GitHub sets every declared input, including the defaults.

    A run configured purely with `config-file` still arrives with
    `INPUT_MIRROR-SUBFOLDERS=false`, `INPUT_RECURSIVE=true` and so on. Those
    must not be mistaken for a deliberate choice of shorthand mode.
    """
    path = tmp_path / ".github" / "sync-markdown-to-google-docs.yml"
    path.parent.mkdir(parents=True)
    path.write_text(
        "version: 1\ndirectories:\n  - path: docs\n    folder_id: from-file\n", encoding="utf-8"
    )

    config, source = resolve_config(
        tmp_path,
        env=github_env(
            **{
                "credentials": "",
                "config": "",
                "config-file": ".github/sync-markdown-to-google-docs.yml",
                "directory": "",
                "folder-id": "",
                "files": "",
                "recursive": "true",
                "mirror-subfolders": "false",
                "include": "**/*.md",
                "exclude": "",
                "title-from": "h1",
                "working-directory": ".",
                "dry-run": "false",
                "validate-only": "true",
                "only-changed": "false",
                "fail-on-error": "true",
                "log-level": "info",
            }
        ),
    )
    assert config.directories[0].folder_id == "from-file"
    assert "config file" in source


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("recursive", "true"),
        ("mirror-subfolders", "false"),
        ("include", "**/*.md"),
        ("title-from", "h1"),
        ("directory", ""),
        ("folder-id", ""),
        ("files", ""),
        ("exclude", ""),
    ],
)
def test_defaulted_shorthand_inputs_are_not_treated_as_intent(
    tmp_path: Path, name: str, value: str
) -> None:
    path = tmp_path / ".github" / "sync-markdown-to-google-docs.yml"
    path.parent.mkdir(parents=True)
    path.write_text("version: 1\nfiles:\n  - path: a.md\n    document_id: d\n", encoding="utf-8")
    _, source = resolve_config(tmp_path, env=github_env(**{name: value}))
    assert "config file" in source


def test_shorthand_defaults_match_action_yml() -> None:
    """The declared defaults must stay in step with `action.yml`."""
    import yaml

    from sync_md_gdocs.inputs import SHORTHAND_INPUT_DEFAULTS

    action = yaml.safe_load(Path("action.yml").read_text(encoding="utf-8"))
    for name, expected in SHORTHAND_INPUT_DEFAULTS.items():
        declared = action["inputs"][name].get("default", "")
        assert str(declared) == expected, f"`{name}` default drifted from action.yml"


def test_inline_config_wins(tmp_path: Path) -> None:
    inline = "version: 1\nfiles:\n  - path: a.md\n    document_id: inline-doc\n"
    config, source = resolve_config(tmp_path, env=env(config=inline))
    assert config.files[0].document_id == "inline-doc"
    assert "inline" in source


def test_inline_config_conflicts_with_shorthand(tmp_path: Path) -> None:
    inline = "version: 1\nfiles:\n  - path: a.md\n    document_id: d\n"
    with pytest.raises(InputError, match="cannot be combined with the shorthand"):
        resolve_config(tmp_path, env=env(config=inline, directory="docs"))


def test_config_file_is_used_when_present(tmp_path: Path) -> None:
    path = tmp_path / ".github" / "sync-markdown-to-google-docs.yml"
    path.parent.mkdir(parents=True)
    path.write_text(
        "version: 1\ndirectories:\n  - path: docs\n    folder_id: from-file\n", encoding="utf-8"
    )
    config, source = resolve_config(tmp_path, env={})
    assert config.directories[0].folder_id == "from-file"
    assert "config file" in source


def test_shorthand_used_when_no_config_file_exists(tmp_path: Path) -> None:
    config, source = resolve_config(
        tmp_path, env=env(directory="docs", **{"folder-id": "shorthand-folder"})
    )
    assert config.directories[0].folder_id == "shorthand-folder"
    assert source == "shorthand action inputs"


def test_explicit_config_file_conflicts_with_shorthand(tmp_path: Path) -> None:
    path = tmp_path / "custom.yml"
    path.write_text(
        "version: 1\ndirectories:\n  - path: docs\n    folder_id: f\n", encoding="utf-8"
    )
    with pytest.raises(InputError, match="Pick one"):
        resolve_config(
            tmp_path, env=env(directory="docs", **{"folder-id": "f", "config-file": "custom.yml"})
        )


def test_shorthand_never_silently_overrides_an_existing_config_file(tmp_path: Path) -> None:
    """A committed config file must never be ignored without saying so."""
    path = tmp_path / ".github" / "sync-markdown-to-google-docs.yml"
    path.parent.mkdir(parents=True)
    path.write_text(
        "version: 1\ndirectories:\n  - path: docs\n    folder_id: from-file\n", encoding="utf-8"
    )
    with pytest.raises(InputError, match="a configuration file already exists"):
        resolve_config(tmp_path, env=env(directory="docs", **{"folder-id": "shorthand"}))


def test_shorthand_is_used_when_the_default_config_file_is_absent(tmp_path: Path) -> None:
    config, source = resolve_config(
        tmp_path, env=env(directory="docs", **{"folder-id": "shorthand"})
    )
    assert config.directories[0].folder_id == "shorthand"
    assert source == "shorthand action inputs"


def test_missing_configuration_is_reported(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="no configuration found"):
        resolve_config(tmp_path, env={})


# -- load_inputs ------------------------------------------------------------


def test_load_inputs_requires_credentials(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="`credentials` is required"):
        load_inputs(env=env(**{"working-directory": str(tmp_path)}))


def test_load_inputs_validates_log_level(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="`log-level` must be one of"):
        load_inputs(
            env=env(
                credentials=CREDENTIALS,
                **{"working-directory": str(tmp_path), "log-level": "chatty"},
            )
        )


def test_load_inputs_validates_working_directory() -> None:
    with pytest.raises(InputError, match="is not a directory"):
        load_inputs(
            env=env(credentials=CREDENTIALS, **{"working-directory": "/definitely/not/here"})
        )


def test_load_inputs_full_shorthand_round_trip(tmp_path: Path) -> None:
    inputs = load_inputs(
        env=env(
            credentials=CREDENTIALS,
            directory="docs",
            **{
                "folder-id": "folder-1",
                "working-directory": str(tmp_path),
                "dry-run": "true",
                "only-changed": "false",
                "fail-on-error": "false",
                "log-level": "debug",
            },
        )
    )
    assert inputs.dry_run is True
    assert inputs.only_changed is False
    assert inputs.fail_on_error is False
    assert inputs.log_level == "debug"
    assert inputs.working_directory == tmp_path.resolve()
    assert inputs.config.directories[0].folder_id == "folder-1"
