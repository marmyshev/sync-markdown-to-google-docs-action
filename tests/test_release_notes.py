"""Tests for the changelog extractor and release notes renderer."""

from __future__ import annotations

from pathlib import Path

import pytest

from extract_changelog import base_version, extract, normalise
from release_notes import is_prerelease, render

CHANGELOG = """# Changelog

Some preamble that must never appear in release notes.

## [Unreleased]

## [1.2.0] - 2025-06-01

### Added

- A shiny feature.

### Fixed

- A subtle bug.

## [1.1.0] - 2025-03-01

### Added

- An older feature.

[Unreleased]: https://github.com/o/r/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/o/r/releases/tag/v1.2.0
"""


# -- normalise --------------------------------------------------------------


@pytest.mark.parametrize("value", ["v1.2.0", "1.2.0", " v1.2.0 ", "V1.2.0"])
def test_normalise_strips_prefix_and_whitespace(value: str) -> None:
    assert normalise(value) == "1.2.0"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("v1.2.0", "1.2.0"), ("v1.2.0-rc.1", "1.2.0"), ("2.0.0-beta.2", "2.0.0")],
)
def test_base_version_drops_the_prerelease_suffix(value: str, expected: str) -> None:
    assert base_version(value) == expected


# -- extract ----------------------------------------------------------------


def test_extract_returns_only_the_requested_section() -> None:
    body = extract(CHANGELOG, "v1.2.0")
    assert "A shiny feature." in body
    assert "A subtle bug." in body
    # Neither neighbouring sections nor the preamble leak in.
    assert "An older feature." not in body
    assert "Some preamble" not in body


def test_extract_omits_the_version_heading() -> None:
    assert not extract(CHANGELOG, "v1.2.0").startswith("## ")


def test_extract_keeps_subsection_headings() -> None:
    body = extract(CHANGELOG, "v1.2.0")
    assert "### Added" in body
    assert "### Fixed" in body


def test_extract_drops_link_reference_definitions() -> None:
    body = extract(CHANGELOG, "v1.1.0")
    assert "An older feature." in body
    assert "https://github.com/o/r/releases/tag" not in body


def test_extract_accepts_a_bare_version() -> None:
    assert extract(CHANGELOG, "1.2.0") == extract(CHANGELOG, "v1.2.0")


def test_extract_reads_the_last_section_to_end_of_file() -> None:
    body = extract(CHANGELOG, "1.1.0")
    assert body.strip().endswith("An older feature.")


def test_prerelease_falls_back_to_the_base_version_section() -> None:
    """Changelogs document `1.2.0`, not every `1.2.0-rc.N` on the way there."""
    assert extract(CHANGELOG, "v1.2.0-rc.1") == extract(CHANGELOG, "v1.2.0")


def test_extract_rejects_an_unknown_version() -> None:
    with pytest.raises(LookupError, match="no section for version"):
        extract(CHANGELOG, "v9.9.9")


def test_unknown_prerelease_error_names_both_candidates() -> None:
    with pytest.raises(LookupError, match="'9.9.9-rc.1' or '9.9.9'"):
        extract(CHANGELOG, "v9.9.9-rc.1")


def test_extract_rejects_an_empty_section() -> None:
    with pytest.raises(LookupError, match="is empty"):
        extract(CHANGELOG, "Unreleased")


def test_extract_handles_headings_without_a_date() -> None:
    text = "## [2.0.0]\n\n- Something.\n"
    assert "Something." in extract(text, "v2.0.0")


def test_extract_handles_headings_with_a_v_prefix() -> None:
    text = "## [v2.0.0] - 2025-01-01\n\n- Something.\n"
    assert "Something." in extract(text, "v2.0.0")


def test_extract_matches_the_projects_own_changelog() -> None:
    text = Path("CHANGELOG.md").read_text(encoding="utf-8")
    body = extract(text, "v1.0.0")
    assert "Directory sync" in body
    assert "[Unreleased]:" not in body


# -- pre-release detection --------------------------------------------------


@pytest.mark.parametrize("tag", ["v1.0.0-rc.1", "v2.0.0-beta.2", "v1.0.0-alpha"])
def test_prerelease_tags_are_detected(tag: str) -> None:
    assert is_prerelease(tag) is True


@pytest.mark.parametrize("tag", ["v1.0.0", "v10.20.30"])
def test_release_tags_are_not_prereleases(tag: str) -> None:
    assert is_prerelease(tag) is False


# -- render -----------------------------------------------------------------


def build(tag: str = "v1.2.0") -> str:
    return render(
        tag=tag,
        repo="marmyshev/sync-markdown-to-google-docs-action",
        image="ghcr.io/marmyshev/sync-markdown-to-google-docs-action",
        changelog=CHANGELOG,
    )


def test_render_starts_with_the_changelog_section() -> None:
    assert build().startswith("### Added")


def test_render_includes_a_usage_snippet_pinned_to_the_tag() -> None:
    assert "uses: marmyshev/sync-markdown-to-google-docs-action@v1.2.0" in build()


def test_render_keeps_workflow_expressions_literal() -> None:
    """The usage example must show `${{ secrets... }}`, not an expanded value."""
    body = build()
    assert "${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}" in body
    assert "${{ vars.GDRIVE_FOLDER_ID }}" in body


def test_render_advertises_the_major_tag_for_a_release() -> None:
    assert "@v1` to receive backwards-compatible updates" in build()


def test_render_does_not_advertise_the_major_tag_for_a_prerelease() -> None:
    body = build("v1.2.0-rc.1")
    assert "backwards-compatible updates" not in body
    assert "This is a pre-release" in body


def test_render_includes_the_image_reference_without_the_v_prefix() -> None:
    assert "ghcr.io/marmyshev/sync-markdown-to-google-docs-action:1.2.0" in build()


def test_render_links_to_the_changelog_at_this_tag() -> None:
    assert "/blob/v1.2.0/CHANGELOG.md" in build()


def test_render_propagates_a_missing_section() -> None:
    with pytest.raises(LookupError):
        build("v9.9.9")


# -- command line interfaces ------------------------------------------------
#
# The release workflow invokes these as scripts, so the exit codes and error
# output are part of the contract.


def write_changelog(tmp_path: Path) -> Path:
    path = tmp_path / "CHANGELOG.md"
    path.write_text(CHANGELOG, encoding="utf-8")
    return path


def test_extract_cli_prints_the_section(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from extract_changelog import main

    code = main(["v1.2.0", "--file", str(write_changelog(tmp_path))])
    assert code == 0
    assert "A shiny feature." in capsys.readouterr().out


def test_extract_cli_fails_on_unknown_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from extract_changelog import main

    assert main(["v9.9.9", "--file", str(write_changelog(tmp_path))]) == 1
    assert "::error::" in capsys.readouterr().err


def test_extract_cli_fails_on_a_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from extract_changelog import main

    assert main(["v1.2.0", "--file", str(tmp_path / "nope.md")]) == 2
    assert "could not read" in capsys.readouterr().err


def test_release_notes_cli_prints_the_body(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from release_notes import main

    code = main(
        [
            "v1.2.0",
            "--repo",
            "o/r",
            "--image",
            "ghcr.io/o/r",
            "--file",
            str(write_changelog(tmp_path)),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "A shiny feature." in out
    assert "uses: o/r@v1.2.0" in out
    assert "ghcr.io/o/r:1.2.0" in out


def test_release_notes_cli_fails_on_unknown_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from release_notes import main

    code = main(
        [
            "v9.9.9",
            "--repo",
            "o/r",
            "--image",
            "ghcr.io/o/r",
            "--file",
            str(write_changelog(tmp_path)),
        ]
    )
    assert code == 1
    assert "Add a `## [9.9.9]` section" in capsys.readouterr().err


def test_release_notes_cli_fails_on_a_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from release_notes import main

    code = main(
        ["v1.2.0", "--repo", "o/r", "--image", "ghcr.io/o/r", "--file", str(tmp_path / "nope.md")]
    )
    assert code == 2
    assert "could not read" in capsys.readouterr().err
