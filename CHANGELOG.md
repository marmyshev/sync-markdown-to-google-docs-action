# Changelog

All notable changes to this action are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Consumers can pin the floating major tag (`@v1`) to receive backwards-compatible
updates automatically, or pin an exact release (`@v1.0.0`) for full immutability.

## [Unreleased]

### Changed

- Release notes are now generated from this changelog. The release workflow uses
  [`softprops/action-gh-release`](https://github.com/softprops/action-gh-release),
  which creates *or updates* a release, so re-running a release no longer fails
  with `HTTP 422: Release.tag_name already exists`.
- The release body combines the changelog section for the version, a usage
  snippet pinned to the tag, the container image reference, and GitHub's
  auto-generated commit list. Preview it with
  `python scripts/release_notes.py <tag> --repo <owner/name> --image <image>`.
- Releasing now requires a changelog section for the version. The release notes
  are rendered during the verification job, so a missing entry fails before
  anything is published. Pre-release tags reuse their base version's section.

## [1.0.0] - 2025-01-01

Initial release.

### Added

- **Directory sync** — mirror a repository directory into a Google Drive folder,
  with optional recursion, `include` / `exclude` globs and `mirror_subfolders`
  to recreate the repository tree as Drive subfolders.
- **File sync** — map individual Markdown files to Google Docs, either pinned to
  an exact `document_id` or resolved by title inside a `folder_id`.
- **Three configuration modes** with a documented precedence order: inline
  `config` YAML, a committed `config-file`, or shorthand action inputs
  (`directory`, `folder-id`, `files`, …). Mixing modes is rejected rather than
  silently merged.
- **Native conversion** using the Drive API: Markdown is uploaded as
  `text/markdown` with the target type `application/vnd.google-apps.document`,
  so Google performs the conversion and the result is a real Google Doc.
- **In-place updates** via `files.update`, preserving the document ID, URL,
  sharing settings, comments and revision history.
- **Title derivation** from the first H1, the filename, YAML front matter or the
  file path, with a `title_template` for prefixes and suffixes.
- **Front matter stripping** so YAML metadata does not leak into the document.
- **Relative link rewriting** via `link_base_url`, keeping cross-file links
  usable from inside a Google Doc.
- **`validate-only`** — validate the configuration, source files and titles
  entirely offline. Requires no credentials, so it works on pull requests from
  forks.
- **`dry-run`** — resolve the full plan against Drive, reporting create versus
  update decisions without writing anything.
- **`only-changed`** — restrict a run to the files changed by the current push or
  pull request, falling back to a full sync when the base commit is unavailable.
- **`delete_orphans`** (configuration file only) — trash Drive documents whose
  source file no longer exists. Refused in combination with `only-changed`,
  where a partial file list would misidentify live documents as orphans.
- **Conflict handling** — `on_conflict` (`newest` / `error`) for duplicate
  titles, and `on_missing_target` (`create` / `error`) when no document matches.
- **Shared Drive support** — every API call passes `supportsAllDrives`.
- **Retries** with exponential backoff and jitter for `429`, `5xx` and
  rate-limited `403` responses. Permission errors are not retried.
- **Reporting** — action outputs (`result` JSON, plus created/updated/skipped/
  failed/validated counts), a job summary table with links to each document, and
  `::error::` annotations for failures.
- **Actionable error messages**, including a specific hint for the common
  service-account storage-quota failure.

### Security

- Credentials are accepted as raw or base64-encoded JSON and are never echoed to
  the log or included in exception messages.

### Notes

- Dashed inputs are read from the environment variable names the Actions runner
  actually produces (`INPUT_FOLDER-ID`, dashes preserved). The underscored
  spelling (`INPUT_FOLDER_ID`) is also accepted, which makes running the action
  directly from a shell straightforward.
- Because the runner populates *every* declared input, a shorthand input only
  counts as user intent when its value differs from the default declared in
  `action.yml`. Otherwise a default such as `mirror-subfolders: 'false'` would
  look like a deliberate choice and wrongly select shorthand mode over a
  configuration file.
- Supplying shorthand inputs alongside an available configuration is always an
  error, including when the file merely sits at the default path, so a committed
  configuration is never silently ignored.

[Unreleased]: https://github.com/marmyshev/sync-markdown-to-google-docs-action/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/marmyshev/sync-markdown-to-google-docs-action/releases/tag/v1.0.0
