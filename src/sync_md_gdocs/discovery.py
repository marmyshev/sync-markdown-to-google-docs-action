"""Source file discovery: glob matching and changed-file filtering."""

from __future__ import annotations

import logging
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path, PurePosixPath

from .config import DirectoryEntry
from .errors import ConfigError

logger = logging.getLogger(__name__)

_GIT_TIMEOUT_SECONDS = 60


@lru_cache(maxsize=512)
def _compile_glob(pattern: str) -> re.Pattern[str]:
    """Translate a glob pattern into a regular expression.

    Unlike :mod:`fnmatch`, a single ``*`` does not cross path separators, so
    ``guides/*.md`` matches ``guides/setup.md`` but not ``guides/deep/setup.md``.
    ``**`` spans any number of segments, and a leading ``**/`` is optional so
    that ``**/*.md`` also matches a file at the root.
    """
    parts: list[str] = []
    index = 0
    length = len(pattern)

    while index < length:
        char = pattern[index]
        if char == "*":
            if pattern.startswith("**", index):
                index += 2
                if pattern.startswith("/", index):
                    index += 1
                    # `**/` may match zero segments, so the separator is optional.
                    parts.append("(?:.*/)?")
                else:
                    parts.append(".*")
            else:
                index += 1
                parts.append("[^/]*")
        elif char == "?":
            index += 1
            parts.append("[^/]")
        elif char == "[":
            closing = pattern.find("]", index + 1)
            if closing == -1:
                index += 1
                parts.append(re.escape("["))
            else:
                group = pattern[index + 1 : closing]
                index = closing + 1
                if group.startswith("!"):
                    group = f"^{group[1:]}"
                parts.append(f"[{group}]")
        else:
            index += 1
            parts.append(re.escape(char))

    return re.compile(f"\\A{''.join(parts)}\\Z")


def matches_any(relative_path: str, patterns: tuple[str, ...]) -> bool:
    """Match a POSIX-style relative path against glob patterns.

    A pattern ending in ``/**`` also matches the directory itself, so that
    ``exclude: ['drafts/**']`` covers ``drafts`` as well as its contents.
    """
    for pattern in patterns:
        if _compile_glob(pattern).match(relative_path):
            return True
        if pattern.endswith("/**") and relative_path == pattern[:-3]:
            return True
    return False


def discover_directory_files(entry: DirectoryEntry, working_directory: Path) -> list[Path]:
    """List the Markdown files selected by a ``directories`` entry.

    Paths are returned sorted so that runs are deterministic and log output is
    stable.
    """
    root = (working_directory / entry.path).resolve()
    if not root.exists():
        raise ConfigError(f"directory {entry.path!r} does not exist")
    if not root.is_dir():
        raise ConfigError(f"{entry.path!r} is not a directory")
    if not _is_within(root, working_directory):
        raise ConfigError(
            f"directory {entry.path!r} resolves outside the working directory; "
            "only paths inside the repository can be synced"
        )

    include = entry.include or ("**/*.md",)
    matches: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)

        # Never descend into VCS or dependency directories.
        dirnames[:] = sorted(name for name in dirnames if name not in {".git", "node_modules"})
        if not entry.recursive:
            dirnames[:] = []

        for filename in sorted(filenames):
            candidate = current / filename
            relative_to_entry = candidate.relative_to(root).as_posix()
            if not matches_any(relative_to_entry, include):
                continue
            if entry.exclude and matches_any(relative_to_entry, entry.exclude):
                logger.debug("Excluded by pattern: %s", relative_to_entry)
                continue
            matches.append(candidate)

    return sorted(matches)


def relative_subfolders(file_path: Path, root: Path) -> tuple[str, ...]:
    """Folder names between ``root`` and ``file_path``, excluding the file itself."""
    relative = file_path.relative_to(root)
    return tuple(PurePosixPath(relative).parts[:-1])


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _run_git(args: list[str], working_directory: Path) -> str | None:
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", *args],
            cwd=working_directory,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("`git %s` could not be executed: %s", " ".join(args), exc)
        return None

    if completed.returncode != 0:
        logger.debug(
            "`git %s` exited with %d: %s",
            " ".join(args),
            completed.returncode,
            completed.stderr.strip(),
        )
        return None
    return completed.stdout


def changed_files(
    working_directory: Path,
    env: dict[str, str] | None = None,
) -> set[str] | None:
    """Repository-relative paths changed by the current event.

    Returns ``None`` when the change set cannot be determined (for example a
    shallow clone without the base commit), which callers treat as "sync
    everything" rather than "sync nothing".
    """
    source = os.environ if env is None else env
    event_name = source.get("GITHUB_EVENT_NAME", "")
    base_sha = source.get("GITHUB_BASE_SHA") or ""
    head_sha = source.get("GITHUB_SHA", "HEAD")

    if event_name == "pull_request":
        base_ref = source.get("GITHUB_BASE_REF", "")
        if base_ref:
            merge_base = _run_git(["merge-base", f"origin/{base_ref}", head_sha], working_directory)
            if merge_base and merge_base.strip():
                base_sha = merge_base.strip()

    if not base_sha:
        base_sha = source.get("GITHUB_EVENT_BEFORE") or ""

    if not base_sha or set(base_sha) == {"0"}:
        # First push to a branch, or a manual dispatch: there is no meaningful
        # base commit to diff against.
        logger.info("No base commit available; `only-changed` will not filter any files")
        return None

    output = _run_git(
        ["diff", "--name-only", "--diff-filter=ACMRT", base_sha, head_sha], working_directory
    )
    if output is None:
        logger.warning(
            "Could not determine changed files with git; falling back to syncing every "
            "configured file. Use `actions/checkout` with `fetch-depth: 0` for reliable "
            "`only-changed` behaviour"
        )
        return None

    files = {line.strip() for line in output.splitlines() if line.strip()}
    logger.info("`only-changed` limited the run to %d changed file(s)", len(files))
    return files


def filter_to_changed(
    paths: list[Path],
    changed: set[str] | None,
    working_directory: Path,
) -> list[Path]:
    """Keep only the paths present in ``changed``."""
    if changed is None:
        return paths

    kept: list[Path] = []
    for path in paths:
        try:
            relative = path.resolve().relative_to(working_directory).as_posix()
        except ValueError:
            kept.append(path)
            continue
        if relative in changed:
            kept.append(path)
        else:
            logger.debug("Skipping unchanged file: %s", relative)
    return kept
