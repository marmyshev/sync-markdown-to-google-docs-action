"""Configuration schema, parsing and validation.

The action supports three ways of being configured (inline YAML, a YAML file, or
shorthand action inputs). All three are normalised into the dataclasses defined
here so that everything downstream has a single representation to work with.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, cast

import yaml

from .errors import ConfigError

SCHEMA_VERSION = 1

TitleFrom = Literal["h1", "filename", "frontmatter", "path"]
OnConflict = Literal["newest", "error"]
OnMissingTarget = Literal["create", "error"]

VALID_TITLE_FROM: tuple[str, ...] = ("h1", "filename", "frontmatter", "path")
VALID_ON_CONFLICT: tuple[str, ...] = ("newest", "error")
VALID_ON_MISSING_TARGET: tuple[str, ...] = ("create", "error")

DEFAULT_INCLUDE: tuple[str, ...] = ("**/*.md",)

# Keys accepted in `defaults` and, as overrides, on every entry.
_SHARED_KEYS: tuple[str, ...] = (
    "title_from",
    "title_template",
    "include",
    "exclude",
    "strip_frontmatter",
    "link_base_url",
    "on_conflict",
    "on_missing_target",
)

_DIRECTORY_KEYS: tuple[str, ...] = (
    *_SHARED_KEYS,
    "path",
    "folder_id",
    "recursive",
    "mirror_subfolders",
    "delete_orphans",
)

_FILE_KEYS: tuple[str, ...] = (
    *_SHARED_KEYS,
    "path",
    "folder_id",
    "document_id",
    "title",
)


@dataclass(frozen=True)
class Defaults:
    """Options shared by every entry, overridable per entry."""

    title_from: TitleFrom = "h1"
    title_template: str = "{title}"
    include: tuple[str, ...] = DEFAULT_INCLUDE
    exclude: tuple[str, ...] = ()
    strip_frontmatter: bool = True
    link_base_url: str = ""
    on_conflict: OnConflict = "newest"
    on_missing_target: OnMissingTarget = "create"


@dataclass(frozen=True)
class DirectoryEntry:
    """A repository directory mirrored into a Google Drive folder."""

    path: str
    folder_id: str
    recursive: bool = True
    mirror_subfolders: bool = False
    delete_orphans: bool = False
    title_from: TitleFrom = "h1"
    title_template: str = "{title}"
    include: tuple[str, ...] = DEFAULT_INCLUDE
    exclude: tuple[str, ...] = ()
    strip_frontmatter: bool = True
    link_base_url: str = ""
    on_conflict: OnConflict = "newest"
    on_missing_target: OnMissingTarget = "create"


@dataclass(frozen=True)
class FileEntry:
    """A single Markdown file synced to one Google Doc.

    Exactly one of ``document_id`` (pinned document) or ``folder_id`` (resolved
    by title inside that folder) is set.
    """

    path: str
    document_id: str | None = None
    folder_id: str | None = None
    title: str | None = None
    title_from: TitleFrom = "h1"
    title_template: str = "{title}"
    strip_frontmatter: bool = True
    link_base_url: str = ""
    on_conflict: OnConflict = "newest"
    on_missing_target: OnMissingTarget = "create"


@dataclass(frozen=True)
class SyncConfig:
    """A fully validated configuration."""

    version: int = SCHEMA_VERSION
    defaults: Defaults = field(default_factory=Defaults)
    directories: tuple[DirectoryEntry, ...] = ()
    files: tuple[FileEntry, ...] = ()


# ---------------------------------------------------------------------------
# Primitive coercion helpers
# ---------------------------------------------------------------------------


def _require_mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping, got {type(value).__name__}")
    return cast(dict[str, Any], value)


def _require_sequence(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise ConfigError(f"{where} must be a list, got {type(value).__name__}")
    return value


def _as_bool(value: Any, where: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "yes", "1", "on"):
            return True
        if lowered in ("false", "no", "0", "off", ""):
            return False
    raise ConfigError(f"{where} must be a boolean, got {value!r}")


def _as_str(value: Any, where: str) -> str:
    if isinstance(value, str):
        return value
    raise ConfigError(f"{where} must be a string, got {type(value).__name__}")


def _as_pattern_tuple(value: Any, where: str) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value.strip() else ()
    items = _require_sequence(value, where)
    return tuple(_as_str(item, f"{where}[]") for item in items)


def _as_choice(value: Any, where: str, allowed: tuple[str, ...]) -> str:
    text = _as_str(value, where)
    if text not in allowed:
        raise ConfigError(f"{where} must be one of {', '.join(allowed)}; got {text!r}")
    return text


def _reject_unknown_keys(data: dict[str, Any], allowed: tuple[str, ...], where: str) -> None:
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ConfigError(
            f"{where} has unknown key(s): {', '.join(unknown)}. "
            f"Allowed keys: {', '.join(sorted(allowed))}"
        )


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _parse_defaults(raw: Any, where: str = "defaults") -> Defaults:
    if raw is None:
        return Defaults()
    data = _require_mapping(raw, where)
    _reject_unknown_keys(data, _SHARED_KEYS, where)
    base = Defaults()
    return Defaults(
        title_from=cast(
            TitleFrom,
            _as_choice(data["title_from"], f"{where}.title_from", VALID_TITLE_FROM)
            if "title_from" in data
            else base.title_from,
        ),
        title_template=(
            _as_str(data["title_template"], f"{where}.title_template")
            if "title_template" in data
            else base.title_template
        ),
        include=(
            _as_pattern_tuple(data["include"], f"{where}.include")
            if "include" in data
            else base.include
        ),
        exclude=(
            _as_pattern_tuple(data["exclude"], f"{where}.exclude")
            if "exclude" in data
            else base.exclude
        ),
        strip_frontmatter=(
            _as_bool(data["strip_frontmatter"], f"{where}.strip_frontmatter")
            if "strip_frontmatter" in data
            else base.strip_frontmatter
        ),
        link_base_url=(
            _as_str(data["link_base_url"], f"{where}.link_base_url")
            if "link_base_url" in data
            else base.link_base_url
        ),
        on_conflict=cast(
            OnConflict,
            _as_choice(data["on_conflict"], f"{where}.on_conflict", VALID_ON_CONFLICT)
            if "on_conflict" in data
            else base.on_conflict,
        ),
        on_missing_target=cast(
            OnMissingTarget,
            _as_choice(
                data["on_missing_target"],
                f"{where}.on_missing_target",
                VALID_ON_MISSING_TARGET,
            )
            if "on_missing_target" in data
            else base.on_missing_target,
        ),
    )


def _shared_overrides(data: dict[str, Any], defaults: Defaults, where: str) -> dict[str, Any]:
    """Resolve the shared option set for an entry, falling back to ``defaults``."""
    return {
        "title_from": (
            _as_choice(data["title_from"], f"{where}.title_from", VALID_TITLE_FROM)
            if "title_from" in data
            else defaults.title_from
        ),
        "title_template": (
            _as_str(data["title_template"], f"{where}.title_template")
            if "title_template" in data
            else defaults.title_template
        ),
        "strip_frontmatter": (
            _as_bool(data["strip_frontmatter"], f"{where}.strip_frontmatter")
            if "strip_frontmatter" in data
            else defaults.strip_frontmatter
        ),
        "link_base_url": (
            _as_str(data["link_base_url"], f"{where}.link_base_url")
            if "link_base_url" in data
            else defaults.link_base_url
        ),
        "on_conflict": (
            _as_choice(data["on_conflict"], f"{where}.on_conflict", VALID_ON_CONFLICT)
            if "on_conflict" in data
            else defaults.on_conflict
        ),
        "on_missing_target": (
            _as_choice(
                data["on_missing_target"],
                f"{where}.on_missing_target",
                VALID_ON_MISSING_TARGET,
            )
            if "on_missing_target" in data
            else defaults.on_missing_target
        ),
    }


def _parse_directory(raw: Any, defaults: Defaults, index: int) -> DirectoryEntry:
    where = f"directories[{index}]"
    data = _require_mapping(raw, where)
    _reject_unknown_keys(data, _DIRECTORY_KEYS, where)

    if not data.get("path"):
        raise ConfigError(f"{where}.path is required")
    if not data.get("folder_id"):
        raise ConfigError(f"{where}.folder_id is required")

    shared = _shared_overrides(data, defaults, where)
    return DirectoryEntry(
        path=_as_str(data["path"], f"{where}.path"),
        folder_id=_as_str(data["folder_id"], f"{where}.folder_id"),
        recursive=(
            _as_bool(data["recursive"], f"{where}.recursive") if "recursive" in data else True
        ),
        mirror_subfolders=(
            _as_bool(data["mirror_subfolders"], f"{where}.mirror_subfolders")
            if "mirror_subfolders" in data
            else False
        ),
        delete_orphans=(
            _as_bool(data["delete_orphans"], f"{where}.delete_orphans")
            if "delete_orphans" in data
            else False
        ),
        include=(
            _as_pattern_tuple(data["include"], f"{where}.include")
            if "include" in data
            else defaults.include
        ),
        exclude=(
            _as_pattern_tuple(data["exclude"], f"{where}.exclude")
            if "exclude" in data
            else defaults.exclude
        ),
        title_from=cast(TitleFrom, shared["title_from"]),
        title_template=cast(str, shared["title_template"]),
        strip_frontmatter=cast(bool, shared["strip_frontmatter"]),
        link_base_url=cast(str, shared["link_base_url"]),
        on_conflict=cast(OnConflict, shared["on_conflict"]),
        on_missing_target=cast(OnMissingTarget, shared["on_missing_target"]),
    )


def _parse_file(raw: Any, defaults: Defaults, index: int) -> FileEntry:
    where = f"files[{index}]"
    data = _require_mapping(raw, where)
    _reject_unknown_keys(data, _FILE_KEYS, where)

    if not data.get("path"):
        raise ConfigError(f"{where}.path is required")

    document_id = data.get("document_id") or None
    folder_id = data.get("folder_id") or None
    if document_id and folder_id:
        raise ConfigError(
            f"{where} sets both document_id and folder_id; specify exactly one. "
            "Use document_id to update a known document, or folder_id to resolve "
            "the document by title inside that folder."
        )
    if not document_id and not folder_id:
        raise ConfigError(f"{where} requires either document_id or folder_id")

    shared = _shared_overrides(data, defaults, where)
    return FileEntry(
        path=_as_str(data["path"], f"{where}.path"),
        document_id=_as_str(document_id, f"{where}.document_id") if document_id else None,
        folder_id=_as_str(folder_id, f"{where}.folder_id") if folder_id else None,
        title=_as_str(data["title"], f"{where}.title") if data.get("title") else None,
        title_from=cast(TitleFrom, shared["title_from"]),
        title_template=cast(str, shared["title_template"]),
        strip_frontmatter=cast(bool, shared["strip_frontmatter"]),
        link_base_url=cast(str, shared["link_base_url"]),
        on_conflict=cast(OnConflict, shared["on_conflict"]),
        on_missing_target=cast(OnMissingTarget, shared["on_missing_target"]),
    )


def parse_config(raw: Any) -> SyncConfig:
    """Validate a raw configuration mapping and build a :class:`SyncConfig`."""
    data = _require_mapping(raw, "configuration")
    _reject_unknown_keys(data, ("version", "defaults", "directories", "files"), "configuration")

    version = data.get("version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise ConfigError(
            f"unsupported configuration version {version!r}; this action supports "
            f"version {SCHEMA_VERSION}"
        )

    defaults = _parse_defaults(data.get("defaults"))

    raw_directories = _require_sequence(data.get("directories") or [], "directories")
    raw_files = _require_sequence(data.get("files") or [], "files")

    directories = tuple(
        _parse_directory(item, defaults, index) for index, item in enumerate(raw_directories)
    )
    files = tuple(_parse_file(item, defaults, index) for index, item in enumerate(raw_files))

    if not directories and not files:
        raise ConfigError(
            "configuration must define at least one entry under `directories` or `files`"
        )

    config = SyncConfig(
        version=SCHEMA_VERSION,
        defaults=defaults,
        directories=directories,
        files=files,
    )
    _validate_no_duplicates(config)
    return config


def parse_config_yaml(text: str, source: str = "configuration") -> SyncConfig:
    """Parse YAML text into a validated :class:`SyncConfig`."""
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{source} is not valid YAML: {exc}") from exc
    if raw is None:
        raise ConfigError(f"{source} is empty")
    return parse_config(raw)


def _validate_no_duplicates(config: SyncConfig) -> None:
    """Reject configurations that would write two sources to the same target."""
    seen_pinned: dict[str, str] = {}
    for file_entry in config.files:
        if file_entry.document_id is None:
            continue
        previous = seen_pinned.get(file_entry.document_id)
        if previous is not None:
            raise ConfigError(
                f"document_id {file_entry.document_id} is targeted by both {previous!r} and "
                f"{file_entry.path!r}; a document can only have one source file"
            )
        seen_pinned[file_entry.document_id] = file_entry.path

    seen_dirs: set[tuple[str, str]] = set()
    for directory_entry in config.directories:
        key = (directory_entry.path.rstrip("/"), directory_entry.folder_id)
        if key in seen_dirs:
            raise ConfigError(
                f"directory {directory_entry.path!r} is synced to folder "
                f"{directory_entry.folder_id} more than once"
            )
        seen_dirs.add(key)


def validate_runtime_flags(config: SyncConfig, *, only_changed: bool) -> None:
    """Reject flag combinations that are unsafe at run time.

    ``delete_orphans`` trashes documents whose source file no longer exists.
    With ``only-changed`` the action sees a partial file list, so every
    unchanged document would look like an orphan.
    """
    if not only_changed:
        return
    offenders = [entry.path for entry in config.directories if entry.delete_orphans]
    if offenders:
        raise ConfigError(
            "`only-changed` cannot be combined with `delete_orphans` for "
            f"{', '.join(repr(path) for path in offenders)}: only changed files are "
            "visible, so existing documents would be incorrectly treated as orphans"
        )
