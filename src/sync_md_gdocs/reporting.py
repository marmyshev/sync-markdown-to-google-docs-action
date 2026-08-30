"""Write action outputs and the job summary."""

from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path

from .planner import Action
from .runner import SyncSummary

logger = logging.getLogger(__name__)

_ACTION_LABELS: dict[str, str] = {
    Action.CREATE.value: "🆕 created",
    Action.UPDATE.value: "🔄 updated",
    Action.TRASH.value: "🗑️ trashed",
    Action.SKIP.value: "⏭️ skipped",
    Action.FAIL.value: "❌ failed",
    Action.VALIDATE.value: "✅ validated",
}


def _write_key_value(path: Path, name: str, value: str) -> None:
    """Append a value using the heredoc syntax so multi-line values are safe."""
    delimiter = f"ghadelimiter_{uuid.uuid4().hex}"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{name}<<{delimiter}\n{value}\n{delimiter}\n")


def write_outputs(summary: SyncSummary, env: dict[str, str] | None = None) -> None:
    """Publish the action outputs via ``GITHUB_OUTPUT``."""
    source = os.environ if env is None else env
    output_file = source.get("GITHUB_OUTPUT")
    values = {
        "result": json.dumps(summary.results, ensure_ascii=False),
        "synced-count": str(summary.synced),
        "created-count": str(summary.created),
        "updated-count": str(summary.updated),
        "skipped-count": str(summary.skipped),
        "failed-count": str(summary.failed),
        "validated-count": str(summary.validated),
    }

    if not output_file:
        logger.debug("GITHUB_OUTPUT is not set; skipping action outputs")
        return

    path = Path(output_file)
    for name, value in values.items():
        _write_key_value(path, name, value)


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def build_summary_markdown(
    summary: SyncSummary, *, dry_run: bool = False, validate_only: bool = False
) -> str:
    """Render the job summary table."""
    heading = "## Markdown → Google Docs sync"
    if validate_only:
        heading += " (validation only)"
    elif dry_run:
        heading += " (dry run)"

    counts = (
        f"**{summary.created}** created · **{summary.updated}** updated · "
        f"**{summary.trashed}** trashed · **{summary.skipped}** skipped · "
        f"**{summary.failed}** failed"
    )
    if summary.validated:
        counts = f"**{summary.validated}** validated · {counts}"

    lines = [heading, "", counts, ""]

    if not summary.results:
        lines.append("_No Markdown files matched the configuration._")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| Source | Action | Document | Detail |",
            "| --- | --- | --- | --- |",
        ]
    )
    for result in summary.results:
        label = _ACTION_LABELS.get(result["action"], result["action"])
        title = _escape_cell(result["title"]) or "—"
        document = f"[{title}]({result['url']})" if result["url"] else title
        lines.append(
            f"| `{_escape_cell(result['source'])}` | {label} | {document} | "
            f"{_escape_cell(result['detail'])} |"
        )

    return "\n".join(lines) + "\n"


def write_job_summary(
    summary: SyncSummary,
    *,
    dry_run: bool = False,
    validate_only: bool = False,
    env: dict[str, str] | None = None,
) -> None:
    """Append the summary table to ``GITHUB_STEP_SUMMARY``."""
    source = os.environ if env is None else env
    summary_file = source.get("GITHUB_STEP_SUMMARY")
    if not summary_file:
        logger.debug("GITHUB_STEP_SUMMARY is not set; skipping job summary")
        return

    with Path(summary_file).open("a", encoding="utf-8") as handle:
        handle.write(build_summary_markdown(summary, dry_run=dry_run, validate_only=validate_only))


def log_console_summary(
    summary: SyncSummary, *, dry_run: bool = False, validate_only: bool = False
) -> None:
    """Log a one-line recap plus GitHub error annotations for failures."""
    if validate_only:
        prefix = "[validate-only] "
    elif dry_run:
        prefix = "[dry-run] "
    else:
        prefix = ""
    logger.info(
        "%s%d validated, %d created, %d updated, %d trashed, %d skipped, %d failed",
        prefix,
        summary.validated,
        summary.created,
        summary.updated,
        summary.trashed,
        summary.skipped,
        summary.failed,
    )

    for result in summary.results:
        if result["action"] == Action.FAIL.value:
            # GitHub renders `::error::` lines as annotations on the job.
            print(  # noqa: T201 - workflow command, must go to stdout
                f"::error title=Markdown sync failed::{result['source']}: {result['detail']}",
                flush=True,
            )
