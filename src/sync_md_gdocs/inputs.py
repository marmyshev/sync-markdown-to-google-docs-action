"""Action input parsing and shorthand-to-configuration normalisation.

GitHub passes each declared input to a Docker action as an ``INPUT_<NAME>``
environment variable, upper-cased, with spaces (but *not* dashes) replaced by
underscores — see :func:`env_names`.

Three configuration modes are supported, in precedence order:

1. ``config``      — inline YAML (highest precedence)
2. ``config-file`` — a YAML file in the repository
3. shorthand       — ``directory``/``folder-id``/``files`` and friends

Mixing shorthand with an explicit configuration is rejected rather than merged,
so the effective configuration is never ambiguous.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import (
    SCHEMA_VERSION,
    VALID_TITLE_FROM,
    SyncConfig,
    parse_config,
    parse_config_yaml,
)
from .errors import InputError

_TRUE_VALUES = frozenset({"true", "yes", "1", "on"})
_FALSE_VALUES = frozenset({"false", "no", "0", "off", ""})

DEFAULT_CONFIG_FILE = ".github/sync-markdown-to-google-docs.yml"

#: Shorthand inputs and the defaults declared for them in ``action.yml``.
#:
#: GitHub populates *every* declared input, including those the caller left
#: alone, so presence in the environment proves nothing. An input only signals
#: user intent when its value differs from the declared default — otherwise a
#: default such as ``mirror-subfolders: 'false'`` would look like a deliberate
#: choice and wrongly select shorthand mode over a configuration file.
#:
#: Keep this in step with ``action.yml``; CI asserts that the two agree.
SHORTHAND_INPUT_DEFAULTS: dict[str, str] = {
    "directory": "",
    "folder-id": "",
    "files": "",
    "recursive": "true",
    "mirror-subfolders": "false",
    "include": "**/*.md",
    "exclude": "",
    "title-from": "h1",
}

_LOG_LEVELS: tuple[str, ...] = ("debug", "info", "warning", "error")


def env_names(input_name: str) -> tuple[str, ...]:
    """Environment variable names GitHub may use for an action input.

    The Actions toolkit builds the variable as ``INPUT_<NAME>`` with the name
    upper-cased and only *spaces* replaced by underscores — dashes are kept. So
    `validate-only` arrives as ``INPUT_VALIDATE-ONLY``. The underscore spelling
    is also accepted because it is far easier to set from a shell when running
    the action locally.
    """
    upper = input_name.upper().replace(" ", "_")
    dashed = f"INPUT_{upper}"
    underscored = f"INPUT_{upper.replace('-', '_')}"
    return (dashed,) if dashed == underscored else (dashed, underscored)


def get_input(name: str, *, default: str = "", env: dict[str, str] | None = None) -> str:
    """Read a single action input, stripped of surrounding whitespace."""
    source = os.environ if env is None else env
    for candidate in env_names(name):
        if candidate in source:
            return source[candidate].strip()
    return default.strip()


def get_multiline_input(name: str, *, env: dict[str, str] | None = None) -> tuple[str, ...]:
    """Read a newline-separated input as a tuple, dropping blanks and comments."""
    raw = get_input(name, env=env)
    return tuple(
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not line.strip().startswith("#")
    )


def get_bool_input(name: str, *, default: bool = False, env: dict[str, str] | None = None) -> bool:
    """Read a boolean input, accepting the usual YAML-ish spellings."""
    raw = get_input(name, env=env)
    if not raw:
        return default
    lowered = raw.lower()
    if lowered in _TRUE_VALUES:
        return True
    if lowered in _FALSE_VALUES:
        return False
    raise InputError(f"input `{name}` must be a boolean (true/false); got {raw!r}")


@dataclass(frozen=True)
class ActionInputs:
    """Everything the action needs, resolved from the environment."""

    credentials: str
    config: SyncConfig
    config_source: str
    working_directory: Path
    dry_run: bool
    only_changed: bool
    fail_on_error: bool
    log_level: str
    validate_only: bool = False


def _parse_files_shorthand(lines: tuple[str, ...], folder_id: str) -> list[dict[str, Any]]:
    """Turn ``path=docId`` / ``path`` lines into ``files`` entries."""
    entries: list[dict[str, Any]] = []
    for line in lines:
        path, separator, document_id = line.partition("=")
        path = path.strip()
        document_id = document_id.strip()

        if not path:
            raise InputError(f"input `files` has an entry without a path: {line!r}")
        if separator and not document_id:
            raise InputError(
                f"input `files` entry {line!r} ends with `=` but no document ID. "
                "Use `path/to/file.md=<googleDocId>`, or drop the `=` to resolve "
                "the document by title inside `folder-id`."
            )

        if document_id:
            entries.append({"path": path, "document_id": document_id})
        elif folder_id:
            entries.append({"path": path, "folder_id": folder_id})
        else:
            raise InputError(
                f"input `files` entry {path!r} has no document ID, so `folder-id` "
                "must be set to resolve the document by title. Either add "
                f"`{path}=<googleDocId>` or set the `folder-id` input."
            )
    return entries


def build_shorthand_config(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Build a raw configuration mapping from the shorthand inputs."""
    directory = get_input("directory", env=env)
    folder_id = get_input("folder-id", env=env)
    file_lines = get_multiline_input("files", env=env)

    if not directory and not file_lines:
        raise InputError(
            "no configuration found. Provide one of:\n"
            f"  - a config file at `{DEFAULT_CONFIG_FILE}` (or set `config-file`)\n"
            "  - the `config` input with inline YAML\n"
            "  - the `directory` + `folder-id` inputs, and/or the `files` input"
        )
    if directory and not folder_id:
        raise InputError("input `directory` requires `folder-id` to be set")

    title_from = get_input("title-from", default="h1", env=env) or "h1"
    if title_from not in VALID_TITLE_FROM:
        raise InputError(
            f"input `title-from` must be one of {', '.join(VALID_TITLE_FROM)}; got {title_from!r}"
        )

    include = get_multiline_input("include", env=env) or ("**/*.md",)
    exclude = get_multiline_input("exclude", env=env)

    raw: dict[str, Any] = {
        "version": SCHEMA_VERSION,
        "defaults": {
            "title_from": title_from,
            "include": list(include),
            "exclude": list(exclude),
        },
        "directories": [],
        "files": _parse_files_shorthand(file_lines, folder_id),
    }

    if directory:
        raw["directories"] = [
            {
                "path": directory,
                "folder_id": folder_id,
                "recursive": get_bool_input("recursive", default=True, env=env),
                "mirror_subfolders": get_bool_input("mirror-subfolders", env=env),
            }
        ]

    return raw


def _shorthand_inputs_in_use(env: dict[str, str] | None = None) -> list[str]:
    """Names of shorthand inputs the caller set to something other than the default.

    See :data:`SHORTHAND_INPUT_DEFAULTS` for why the comparison against defaults
    is required rather than a simple presence check.
    """
    in_use: list[str] = []
    for name, default in SHORTHAND_INPUT_DEFAULTS.items():
        value = get_input(name, env=env)
        if not value or value.lower() == default.lower():
            continue
        in_use.append(name)
    return in_use


def _config_file_explicitly_set(env: dict[str, str] | None = None) -> bool:
    """Whether the caller chose a `config-file` other than the declared default."""
    value = get_input("config-file", env=env)
    return bool(value) and value != DEFAULT_CONFIG_FILE


def resolve_config(
    working_directory: Path,
    env: dict[str, str] | None = None,
) -> tuple[SyncConfig, str]:
    """Resolve the effective configuration and a human-readable description of its origin."""
    inline = get_input("config", env=env)
    config_file = get_input("config-file", default=DEFAULT_CONFIG_FILE, env=env)
    shorthand = _shorthand_inputs_in_use(env=env)

    if inline:
        if shorthand:
            raise InputError(
                "the `config` input cannot be combined with the shorthand input(s) "
                f"{', '.join(sorted(set(shorthand)))}. Move those settings into the "
                "inline YAML, or remove the `config` input."
            )
        return parse_config_yaml(inline, source="the `config` input"), "inline `config` input"

    config_path = working_directory / config_file if config_file else None
    config_file_exists = config_path is not None and config_path.is_file()

    if shorthand:
        if config_file_exists:
            # Silently ignoring a committed configuration would be a nasty
            # surprise, so an overlap is always an error. The message differs
            # because an explicit `config-file` is a stronger signal of intent
            # than a file that merely happens to sit at the default path.
            names = ", ".join(f"`{name}`" for name in sorted(set(shorthand)))
            if _config_file_explicitly_set(env=env):
                raise InputError(
                    f"both `config-file` ({config_file}) and the shorthand input(s) "
                    f"{names} were provided. Pick one: remove the shorthand inputs to "
                    "use the file, or unset `config-file` to use the shorthand inputs."
                )
            raise InputError(
                f"the shorthand input(s) {names} were provided, but a configuration "
                f"file already exists at `{config_file}`. Pick one: remove the "
                "shorthand inputs to use the file, or move/delete the file to use the "
                "shorthand inputs."
            )
        return parse_config(build_shorthand_config(env=env)), "shorthand action inputs"

    if config_file_exists:
        assert config_path is not None  # narrowed by config_file_exists
        text = config_path.read_text(encoding="utf-8")
        return parse_config_yaml(text, source=f"`{config_file}`"), f"config file `{config_file}`"

    raise InputError(
        f"no configuration found: `{config_file}` does not exist, the `config` input is "
        "empty and no shorthand inputs were provided. Provide one of:\n"
        f"  - a config file at `{config_file}`\n"
        "  - the `config` input with inline YAML\n"
        "  - the `directory` + `folder-id` inputs, and/or the `files` input"
    )


def load_inputs(env: dict[str, str] | None = None) -> ActionInputs:
    """Read and validate every action input."""
    validate_only = get_bool_input("validate-only", env=env)
    credentials = get_input("credentials", env=env)
    if not credentials and not validate_only:
        raise InputError(
            "input `credentials` is required. Pass a Google Service Account JSON key "
            "from an encrypted secret, e.g. "
            "`credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}`. "
            "Alternatively set `validate-only: true` to check the configuration "
            "without contacting Google."
        )

    working_directory = Path(get_input("working-directory", default=".", env=env) or ".").resolve()
    if not working_directory.is_dir():
        raise InputError(f"`working-directory` {working_directory} is not a directory")

    log_level = (get_input("log-level", default="info", env=env) or "info").lower()
    if log_level not in _LOG_LEVELS:
        raise InputError(
            f"input `log-level` must be one of {', '.join(_LOG_LEVELS)}; got {log_level!r}"
        )

    config, config_source = resolve_config(working_directory, env=env)

    return ActionInputs(
        credentials=credentials,
        config=config,
        config_source=config_source,
        working_directory=working_directory,
        dry_run=get_bool_input("dry-run", env=env),
        only_changed=get_bool_input("only-changed", env=env),
        fail_on_error=get_bool_input("fail-on-error", default=True, env=env),
        log_level=log_level,
        validate_only=validate_only,
    )
