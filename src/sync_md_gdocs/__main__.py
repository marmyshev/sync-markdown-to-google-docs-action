"""Entry point for the GitHub Action container."""

from __future__ import annotations

import logging
import sys

from .auth import build_credentials
from .config import validate_runtime_flags
from .drive import DriveClient
from .errors import SyncError
from .inputs import load_inputs
from .planner import Planner
from .reporting import log_console_summary, write_job_summary, write_outputs
from .runner import Runner

logger = logging.getLogger("sync_md_gdocs")

EXIT_OK = 0
EXIT_SYNC_FAILED = 1
EXIT_CONFIG_ERROR = 2


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(levelname)-8s %(message)s",
        stream=sys.stdout,
        force=True,
    )
    # The Google client logs a noisy discovery-cache warning on every run.
    logging.getLogger("googleapiclient.discovery_cache").setLevel(logging.ERROR)


def main() -> int:
    # Logging is configured twice: once with defaults so that input errors are
    # visible, then again with the user's requested level.
    configure_logging("info")

    try:
        inputs = load_inputs()
    except SyncError as exc:
        print(f"::error title=Invalid action inputs::{exc}", flush=True)  # noqa: T201
        return EXIT_CONFIG_ERROR

    configure_logging(inputs.log_level)
    logger.info("Configuration loaded from %s", inputs.config_source)

    if inputs.validate_only:
        mode = " in validate-only mode (Google is not contacted)"
    elif inputs.dry_run:
        mode = " in dry-run mode"
    else:
        mode = ""
    logger.info(
        "Planning %d directory entr(ies) and %d file entr(ies)%s",
        len(inputs.config.directories),
        len(inputs.config.files),
        mode,
    )

    client: DriveClient | None = None
    try:
        validate_runtime_flags(inputs.config, only_changed=inputs.only_changed)
        if not inputs.validate_only:
            credentials = build_credentials(inputs.credentials)
            client = DriveClient.from_credentials(credentials)
        planner = Planner(client, inputs.working_directory, only_changed=inputs.only_changed)
        plan = planner.build(inputs.config)
    except SyncError as exc:
        print(f"::error title=Markdown sync failed::{exc}", flush=True)  # noqa: T201
        logger.debug("Failure details", exc_info=True)
        return EXIT_CONFIG_ERROR

    summary = Runner(client, dry_run=inputs.dry_run).run(plan)

    write_outputs(summary)
    write_job_summary(summary, dry_run=inputs.dry_run, validate_only=inputs.validate_only)
    log_console_summary(summary, dry_run=inputs.dry_run, validate_only=inputs.validate_only)

    if not summary.ok and inputs.fail_on_error:
        return EXIT_SYNC_FAILED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
