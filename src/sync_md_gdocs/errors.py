"""Exception types shared across the action."""

from __future__ import annotations


class SyncError(Exception):
    """Base class for all errors raised by this action."""


class InputError(SyncError):
    """An action input is missing, malformed or contradictory."""


class ConfigError(SyncError):
    """The sync configuration is invalid."""


class AuthError(SyncError):
    """Service account credentials are missing or unusable."""


class DriveError(SyncError):
    """A Google Drive API call failed."""


class DocumentSyncError(SyncError):
    """A single document failed to sync.

    Raised per-operation so the runner can aggregate failures and continue.
    """

    def __init__(self, source: str, message: str) -> None:
        super().__init__(f"{source}: {message}")
        self.source = source
        self.message = message
