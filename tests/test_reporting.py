"""Tests for output and summary reporting."""

from __future__ import annotations

import json
from pathlib import Path

from sync_md_gdocs.reporting import (
    build_summary_markdown,
    write_job_summary,
    write_outputs,
)
from sync_md_gdocs.runner import SyncSummary


def sample_summary() -> SyncSummary:
    return SyncSummary(
        created=1,
        updated=2,
        trashed=0,
        skipped=1,
        failed=1,
        results=[
            {
                "source": "docs/a.md",
                "title": "A",
                "document_id": "doc-a",
                "url": "https://docs.google.com/document/d/doc-a/edit",
                "action": "create",
                "detail": "",
            },
            {
                "source": "docs/b.md",
                "title": "B",
                "document_id": "",
                "url": "",
                "action": "fail",
                "detail": "boom",
            },
        ],
    )


def test_outputs_are_written_with_heredoc(tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.touch()
    write_outputs(sample_summary(), env={"GITHUB_OUTPUT": str(output)})

    content = output.read_text(encoding="utf-8")
    assert "synced-count<<" in content
    assert "\n3\n" in content  # 1 created + 2 updated
    assert "failed-count<<" in content


def test_result_output_is_valid_json(tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.touch()
    write_outputs(sample_summary(), env={"GITHUB_OUTPUT": str(output)})

    lines = output.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith("result<<"))
    payload = json.loads(lines[start + 1])
    assert [item["source"] for item in payload] == ["docs/a.md", "docs/b.md"]


def test_outputs_are_skipped_without_env(tmp_path: Path) -> None:
    # Must not raise when running outside GitHub Actions.
    write_outputs(sample_summary(), env={})


def test_summary_markdown_contains_counts_and_links() -> None:
    markdown = build_summary_markdown(sample_summary())
    assert "## Markdown → Google Docs sync" in markdown
    assert "**1** created" in markdown
    assert "[A](https://docs.google.com/document/d/doc-a/edit)" in markdown
    assert "boom" in markdown


def test_summary_markdown_marks_dry_run() -> None:
    markdown = build_summary_markdown(sample_summary(), dry_run=True)
    assert "(dry run)" in markdown


def test_summary_markdown_handles_empty_results() -> None:
    markdown = build_summary_markdown(SyncSummary())
    assert "No Markdown files matched" in markdown


def test_summary_escapes_pipes_in_titles() -> None:
    summary = SyncSummary(
        results=[
            {
                "source": "a.md",
                "title": "A | B",
                "document_id": "",
                "url": "",
                "action": "create",
                "detail": "",
            }
        ]
    )
    markdown = build_summary_markdown(summary)
    assert r"A \| B" in markdown


def test_job_summary_is_appended(tmp_path: Path) -> None:
    summary_file = tmp_path / "summary.md"
    summary_file.write_text("existing\n", encoding="utf-8")
    write_job_summary(sample_summary(), env={"GITHUB_STEP_SUMMARY": str(summary_file)})

    content = summary_file.read_text(encoding="utf-8")
    assert content.startswith("existing\n")
    assert "Markdown → Google Docs sync" in content


def test_job_summary_is_skipped_without_env() -> None:
    write_job_summary(sample_summary(), env={})
