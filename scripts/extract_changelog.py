#!/usr/bin/env python3
"""Extract one version's section from a Keep a Changelog file.

Used by the release workflow to build the release body from `CHANGELOG.md`, so
that curated notes accompany GitHub's auto-generated commit list.

Usage:
    python scripts/extract_changelog.py v1.2.0 [--file CHANGELOG.md]

Exits non-zero when the version has no section, which fails the release rather
than publishing empty notes.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Matches `## [1.2.0] - 2025-01-01`, `## 1.2.0`, `## [v1.2.0]` and similar.
_HEADING = re.compile(r"^##\s+\[?v?(?P<version>[^\]\s]+)\]?(?P<rest>.*)$")


def normalise(version: str) -> str:
    """Reduce a tag or heading to a bare version for comparison."""
    return version.strip().lstrip("vV").strip()


def base_version(version: str) -> str:
    """Drop any pre-release suffix: ``1.2.0-rc.1`` becomes ``1.2.0``."""
    return normalise(version).split("-", 1)[0]


def _find_section(lines: list[str], wanted: str) -> tuple[int, int] | None:
    """Locate the body line range for a version heading, if present."""
    start: int | None = None
    end = len(lines)

    for index, line in enumerate(lines):
        match = _HEADING.match(line)
        if match is None:
            continue
        if start is None and normalise(match.group("version")) == wanted:
            start = index + 1
        elif start is not None:
            # The next version heading ends the section.
            end = index
            break

    return None if start is None else (start, end)


def extract(text: str, version: str) -> str:
    """Return the body of the section for ``version``, without its heading.

    A pre-release tag falls back to its base version, because changelogs
    document ``1.2.0`` rather than every ``1.2.0-rc.N`` leading up to it.

    Raises:
        LookupError: the version has no section, or the section is empty.
    """
    lines = text.splitlines()

    candidates = [normalise(version)]
    base = base_version(version)
    if base != candidates[0]:
        candidates.append(base)

    found = next(
        (span for span in (_find_section(lines, name) for name in candidates) if span), None
    )
    if found is None:
        wanted = " or ".join(repr(name) for name in candidates)
        raise LookupError(f"no section for version {wanted}")

    start, end = found
    body = "\n".join(lines[start:end]).strip()

    # Link-reference definitions such as `[1.0.0]: https://...` are footnotes
    # for the whole file, not release notes.
    body = "\n".join(
        line for line in body.splitlines() if not re.match(r"^\[[^\]]+\]:\s+http", line)
    ).strip()

    if not body:
        raise LookupError(f"the section for version {version!r} is empty")
    return body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Version or tag to extract, e.g. v1.2.0")
    parser.add_argument(
        "--file",
        default="CHANGELOG.md",
        type=Path,
        help="Path to the changelog (default: CHANGELOG.md)",
    )
    args = parser.parse_args(argv)

    try:
        text = args.file.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"::error::could not read {args.file}: {exc}", file=sys.stderr)
        return 2

    try:
        print(extract(text, args.version))
    except LookupError as exc:
        print(
            f"::error::{exc}. Add a `## [{base_version(args.version)}]` section to "
            f"{args.file} before releasing.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
