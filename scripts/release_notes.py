#!/usr/bin/env python3
"""Build the release notes body for a tag.

Combines the curated `CHANGELOG.md` section with a usage snippet and the
container image reference. GitHub appends its auto-generated commit list beneath
whatever this produces.

Rendering lives in Python rather than in the workflow's shell because a `run:`
block has GitHub expressions (``${{ ... }}``) interpolated before the shell runs,
which makes it impossible to emit a literal usage example containing them.

Usage:
    python scripts/release_notes.py v1.2.0 --repo owner/name --image ghcr.io/owner/name
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from extract_changelog import extract, normalise

# Written as a template so the literal `${{ ... }}` survives into the output.
_USAGE = """## Using this release

```yaml
      - uses: {repo}@{tag}
        with:
          credentials: {expr_open} secrets.GOOGLE_SERVICE_ACCOUNT_JSON {expr_close}
          directory: docs
          folder-id: {expr_open} vars.GDRIVE_FOLDER_ID {expr_close}
```
"""


def is_prerelease(tag: str) -> bool:
    """Whether the tag carries a pre-release suffix such as ``-rc.1``."""
    return "-" in tag


def render(
    *,
    tag: str,
    repo: str,
    image: str,
    changelog: str,
) -> str:
    """Render the full release body."""
    sections = [extract(changelog, tag)]

    sections.append(
        _USAGE.format(
            repo=repo,
            tag=tag,
            expr_open="${{",
            expr_close="}}",
        ).rstrip()
    )

    if not is_prerelease(tag):
        major = f"v{normalise(tag).split('.')[0]}"
        sections.append(
            f"Pin `{repo}@{major}` to receive backwards-compatible updates automatically."
        )
    else:
        sections.append(
            "This is a pre-release. It is not marked as latest and does not move the "
            "floating major tag."
        )

    sections.append("## Container image\n\n```\n" f"{image}:{normalise(tag)}\n" "```")
    sections.append(
        f"See the [changelog](https://github.com/{repo}/blob/{tag}/CHANGELOG.md) "
        "for the full history."
    )

    return "\n\n".join(sections) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="Tag being released, e.g. v1.2.0")
    parser.add_argument("--repo", required=True, help="owner/name of the repository")
    parser.add_argument("--image", required=True, help="Container image reference without a tag")
    parser.add_argument(
        "--file",
        default="CHANGELOG.md",
        type=Path,
        help="Path to the changelog (default: CHANGELOG.md)",
    )
    args = parser.parse_args(argv)

    try:
        changelog = args.file.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"::error::could not read {args.file}: {exc}", file=sys.stderr)
        return 2

    try:
        print(render(tag=args.tag, repo=args.repo, image=args.image, changelog=changelog))
    except LookupError as exc:
        print(
            f"::error::{exc}. Add a `## [{normalise(args.tag)}]` section to "
            f"{args.file} before releasing.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
