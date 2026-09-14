# Sync Markdown to Google Docs

[![CI](https://github.com/marmyshev/sync-markdown-to-google-docs-action/actions/workflows/ci.yml/badge.svg)](https://github.com/marmyshev/sync-markdown-to-google-docs-action/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A GitHub Action that keeps **native Google Docs** in sync with the Markdown
files in your repository. Push to `main`, and your docs are updated in Google
Drive.

Conversion is performed by Google Drive itself, so the result is a real Google
Doc — headings, lists, tables, code blocks and links all become native document
formatting, not a pasted code block.

Existing documents are updated **in place**: the document ID, URL, sharing
settings, comments and revision history are all preserved, so links you have
shared with readers never break.

---

## Contents

- [Quick start](#quick-start)
- [Google Cloud setup](#google-cloud-setup)
- [Configuration](#configuration)
  - [Option 1: shorthand inputs](#option-1-shorthand-inputs)
  - [Option 2: a configuration file](#option-2-a-configuration-file)
  - [Option 3: inline YAML](#option-3-inline-yaml)
- [Configuration reference](#configuration-reference)
- [Action inputs](#action-inputs)
- [Action outputs](#action-outputs)
- [Recipes](#recipes)
- [How syncing works](#how-syncing-works)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Development](#development)

---

## Quick start

Sync everything in `docs/` into a Google Drive folder:

```yaml
name: Sync docs to Google Docs

on:
  push:
    branches: [main]
    paths: ["docs/**.md"]
  workflow_dispatch:

jobs:
  sync:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: marmyshev/sync-markdown-to-google-docs-action@v1
        with:
          credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
          directory: docs
          folder-id: ${{ vars.GDRIVE_FOLDER_ID }}
```

---

## Google Cloud setup

> [!IMPORTANT]
> A service account has **no Drive storage quota of its own**. It therefore
> cannot create files in a regular _My Drive_ folder. Use a **Shared Drive**
> folder as the target, or pre-create each document and reference it by
> `document_id`. This is the single most common cause of setup failure.

### 1. Enable the Drive API

1. Open the [Google Cloud console](https://console.cloud.google.com/) and select
   or create a project.
2. Go to **APIs & Services → Library**.
3. Enable
   [**Google Drive API**](https://console.cloud.google.com/apis/library/drive.googleapis.com).

### 2. Create a service account and key

1. Go to **APIs & Services → Credentials → Create credentials →
   [Service account](https://console.cloud.google.com/iam-admin/serviceaccounts)**.
2. Give it a name such as `github-docs-sync` and create it. No project roles are
   required — access is granted through Drive sharing, not IAM.
3. Open the service account, go to **Keys → Add key → Create new key → JSON**,
   and download the file.

### 3. Store the key as a repository secret

1. In your repository, go to **Settings → Secrets and variables → Actions**.
2. Create a secret named `GOOGLE_SERVICE_ACCOUNT_JSON`.
3. Paste the **entire contents** of the downloaded JSON file.

Base64-encoded JSON is also accepted, if your secret store mangles newlines:

```bash
base64 -i service-account.json | tr -d '\n' | pbcopy
```

### 4. Share the Drive target with the service account

Copy the `client_email` from the key file — it looks like
`github-docs-sync@my-project.iam.gserviceaccount.com`.

**Recommended — a Shared Drive:**

1. Create a Shared Drive in Google Drive (**New → Shared drive**).
2. Open **Manage members** and add the service account e-mail as **Content
   manager**.
3. Create a folder inside the Shared Drive and copy its ID from the URL:
   `https://drive.google.com/drive/folders/` **`<FOLDER_ID>`**

**Alternative — an existing My Drive document:**

1. Open the Google Doc and share it with the service account e-mail as
   **Editor**.
2. Copy the document ID from the URL: `https://docs.google.com/document/d/`
   **`<DOCUMENT_ID>`** `/edit`
3. Reference it with `files: path.md=<DOCUMENT_ID>`. Updating an existing
   document works because the file is still owned by you, not by the service
   account.

---

## Configuration

There are three ways to configure the action, evaluated in this order of
precedence:

| Precedence | Mode                                                          | Best for                              |
| ---------- | ------------------------------------------------------------- | ------------------------------------- |
| 1          | [`config`](#option-3-inline-yaml) — inline YAML               | Full schema without committing a file |
| 2          | [`config-file`](#option-2-a-configuration-file) — a YAML file | Many entries, reviewed alongside code |
| 3          | [shorthand inputs](#option-1-shorthand-inputs)                | The simple, common cases              |

Only one mode may be active at a time. Supplying shorthand inputs while a
configuration is also available — whether inline, via `config-file`, or simply
present at the default path — is rejected with a clear error rather than
silently merged or ignored. A committed configuration file is therefore never
overridden without you being told.

### Option 1: shorthand inputs

No configuration file needed.

**Sync a whole directory:**

```yaml
- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    directory: docs
    folder-id: 1AbCdEfGhIjKlMnOpQrStUvWxYz
```

**With options:**

```yaml
- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    directory: docs
    folder-id: ${{ vars.GDRIVE_FOLDER_ID }}
    recursive: true
    mirror-subfolders: true # recreate the docs/ tree in Drive
    title-from: h1
    exclude: |
      drafts/**
      _partials/**
```

**Sync specific files to specific documents:**

Each line is `path=<documentId>`, which pins the file to that exact document.

```yaml
- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    files: |
      README.md=1QwErTyUiOpAsDfGhJkLzXcVbNm
      CHANGELOG.md=1AaBbCcDdEeFfGgHhIiJjKkLlMm
      docs/architecture.md=1ZzYyXxWwVvUuTtSsRrQqPpOoNn
```

**Both at once:**

A `files` line **without** `=<documentId>` is resolved by title inside
`folder-id`, and created there if it does not exist yet.

```yaml
- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    directory: docs
    folder-id: ${{ vars.GDRIVE_FOLDER_ID }}
    files: |
      README.md=1QwErTyUiOpAsDfGhJkLzXcVbNm
      CONTRIBUTING.md
```

### Option 2: a configuration file

For anything larger, commit a configuration file. The action reads
`.github/sync-markdown-to-google-docs.yml` by default.

```yaml
# .github/sync-markdown-to-google-docs.yml
version: 1

defaults:
  title_from: h1
  exclude: ["**/node_modules/**"]
  strip_frontmatter: true

directories:
  - path: docs
    folder_id: 1AbCdEfGhIjKlMnOpQrStUvWxYz
    recursive: true
    mirror_subfolders: true
    exclude: ["drafts/**"]

  - path: specs
    folder_id: 1ZzYyXxWwVvUuTtSsRrQqPpOoNn
    recursive: false
    title_template: "SPEC — {title}"

files:
  - path: README.md
    document_id: 1QwErTyUiOpAsDfGhJkLzXcVbNm

  - path: architecture/overview.md
    folder_id: 1AbCdEfGhIjKlMnOpQrStUvWxYz
    title: "Architecture Overview"
```

The workflow then only needs credentials:

```yaml
- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    # config-file: .github/sync-markdown-to-google-docs.yml   # this is the default
```

A fully commented template is available in
[`.github/sync-markdown-to-google-docs.example.yml`](.github/sync-markdown-to-google-docs.example.yml).

### Option 3: inline YAML

The full schema, without committing a file — useful when folder IDs come from
repository variables.

```yaml
- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    config: |
      version: 1
      defaults:
        title_from: h1
      directories:
        - path: docs
          folder_id: ${{ vars.GDRIVE_FOLDER_ID }}
          mirror_subfolders: true
      files:
        - path: README.md
          document_id: ${{ vars.README_DOC_ID }}
```

---

## Configuration reference

### Top level

| Key           | Type    | Description                            |
| ------------- | ------- | -------------------------------------- |
| `version`     | number  | Schema version. Must be `1`.           |
| `defaults`    | mapping | Shared options, overridable per entry. |
| `directories` | list    | Directory sync entries.                |
| `files`       | list    | Individual file sync entries.          |

At least one entry across `directories` and `files` is required.

### Shared options (`defaults`, or any entry)

| Key                 | Type                                          | Default       | Description                                                                                              |
| ------------------- | --------------------------------------------- | ------------- | -------------------------------------------------------------------------------------------------------- |
| `title_from`        | `h1` \| `filename` \| `frontmatter` \| `path` | `h1`          | How the document title is derived. Falls back to the humanised filename when the chosen source is empty. |
| `title_template`    | string                                        | `{title}`     | Wraps the derived title. Placeholders: `{title}`, `{path}`, `{filename}`, `{stem}`.                      |
| `include`           | list of globs                                 | `['**/*.md']` | Files to include. Directory entries only.                                                                |
| `exclude`           | list of globs                                 | `[]`          | Files to skip. Directory entries only.                                                                   |
| `strip_frontmatter` | boolean                                       | `true`        | Remove the leading `---` YAML block before upload.                                                       |
| `link_base_url`     | string                                        | `''`          | Rewrite relative links to absolute URLs, e.g. `https://github.com/o/r/blob/main/`.                       |
| `on_conflict`       | `newest` \| `error`                           | `newest`      | Behaviour when several documents share a title.                                                          |
| `on_missing_target` | `create` \| `error`                           | `create`      | Behaviour when no document matches the title.                                                            |

Glob patterns follow the usual conventions: `*` matches within a single path
segment, `**` spans directories, and `**/*.md` also matches files at the root of
the entry.

### `directories[]`

| Key                 | Type    | Default | Description                                                                                     |
| ------------------- | ------- | ------- | ----------------------------------------------------------------------------------------------- |
| `path`              | string  | —       | **Required.** Repository-relative directory.                                                    |
| `folder_id`         | string  | —       | **Required.** Target Drive folder ID.                                                           |
| `recursive`         | boolean | `true`  | Walk subdirectories.                                                                            |
| `mirror_subfolders` | boolean | `false` | Recreate the subfolder tree in Drive. When `false`, all documents land directly in `folder_id`. |
| `delete_orphans`    | boolean | `false` | Trash Drive documents whose source file no longer exists. **Destructive.**                      |

### `files[]`

| Key           | Type   | Default | Description                                                                              |
| ------------- | ------ | ------- | ---------------------------------------------------------------------------------------- |
| `path`        | string | —       | **Required.** Repository-relative file.                                                  |
| `document_id` | string | —       | Update this exact document. Mutually exclusive with `folder_id`.                         |
| `folder_id`   | string | —       | Resolve the document by title inside this folder. Mutually exclusive with `document_id`. |
| `title`       | string | —       | Exact document title, overriding `title_from`.                                           |

Exactly one of `document_id` or `folder_id` is required.

---

## Action inputs

| Input               | Required | Default                                    | Description                                                                         |
| ------------------- | -------- | ------------------------------------------ | ----------------------------------------------------------------------------------- |
| `credentials`       | yes¹     | —                                          | Service account JSON key, raw or base64. Pass from a secret.                        |
| `config`            | no       | `''`                                       | Inline YAML configuration. Highest precedence.                                      |
| `config-file`       | no       | `.github/sync-markdown-to-google-docs.yml` | Path to the YAML configuration.                                                     |
| `directory`         | no       | `''`                                       | Shorthand: one directory to sync. Requires `folder-id`.                             |
| `folder-id`         | no       | `''`                                       | Shorthand: target Drive folder ID.                                                  |
| `files`             | no       | `''`                                       | Shorthand: newline-separated `path` or `path=<documentId>` entries.                 |
| `recursive`         | no       | `true`                                     | Shorthand: walk `directory` recursively.                                            |
| `mirror-subfolders` | no       | `false`                                    | Shorthand: recreate the subfolder tree in Drive.                                    |
| `include`           | no       | `**/*.md`                                  | Shorthand: newline-separated include globs.                                         |
| `exclude`           | no       | `''`                                       | Shorthand: newline-separated exclude globs.                                         |
| `title-from`        | no       | `h1`                                       | Shorthand: `h1`, `filename`, `frontmatter` or `path`.                               |
| `working-directory` | no       | `.`                                        | Root that configuration paths resolve against.                                      |
| `dry-run`           | no       | `false`                                    | Resolve the plan against Drive and report it without writing. Requires credentials. |
| `validate-only`     | no       | `false`                                    | Validate the configuration entirely offline. No credentials needed.                 |
| `only-changed`      | no       | `false`                                    | Sync only files changed by this event.                                              |
| `fail-on-error`     | no       | `true`                                     | Fail the step when any document fails to sync.                                      |
| `log-level`         | no       | `info`                                     | `debug`, `info`, `warning` or `error`.                                              |

¹ `credentials` is required unless `validate-only: true`.

`delete_orphans` is deliberately **not** available as a shorthand input:
destructive behaviour requires an explicit configuration file.

### `dry-run` versus `validate-only`

|                             | `dry-run`                | `validate-only`         |
| --------------------------- | ------------------------ | ----------------------- |
| Contacts Google             | yes (read-only)          | **no**                  |
| Needs credentials           | yes                      | no                      |
| Writes to Drive             | no                       | no                      |
| Reports create vs update    | yes                      | no — reports `validate` |
| Safe for fork pull requests | no (secrets unavailable) | yes                     |

Use `validate-only` to catch configuration mistakes, missing files and bad glob
patterns on every pull request. Use `dry-run` when you also want to know exactly
which documents would be created versus updated.

---

## Action outputs

| Output            | Description                                                        |
| ----------------- | ------------------------------------------------------------------ |
| `result`          | JSON array of `{source, title, document_id, url, action, detail}`. |
| `synced-count`    | Documents created or updated.                                      |
| `created-count`   | Documents created.                                                 |
| `updated-count`   | Documents updated.                                                 |
| `skipped-count`   | Files skipped.                                                     |
| `failed-count`    | Files that failed.                                                 |
| `validated-count` | Files validated offline in `validate-only` mode.                   |

```yaml
- id: sync
  uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    directory: docs
    folder-id: ${{ vars.GDRIVE_FOLDER_ID }}

- name: Comment with the document links
  run: |
    echo "Synced ${{ steps.sync.outputs.synced-count }} documents"
    echo '${{ steps.sync.outputs.result }}' | jq -r '.[] | "\(.title): \(.url)"'
```

The action also writes a summary table to the job summary, listing every source
file, the action taken and a link to the resulting document.

---

## Recipes

### Validate the configuration on pull requests

`validate-only` needs no credentials, so it works on pull requests from forks.
It resolves every source file, glob and document title, and fails the check when
a configured file is missing or a pattern matches nothing.

```yaml
on:
  pull_request:
    paths: ["docs/**.md", ".github/sync-markdown-to-google-docs.yml"]

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: marmyshev/sync-markdown-to-google-docs-action@v1
        with:
          validate-only: true
```

### Preview exactly what would change

`dry-run` queries Drive read-only, so it can also report which documents would
be created versus updated. It needs credentials.

```yaml
jobs:
  preview:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: marmyshev/sync-markdown-to-google-docs-action@v1
        with:
          credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
          directory: docs
          folder-id: ${{ vars.GDRIVE_FOLDER_ID }}
          dry-run: true
```

### Only sync files that changed

Needs full history so the base commit is available for `git diff`.

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0

- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    directory: docs
    folder-id: ${{ vars.GDRIVE_FOLDER_ID }}
    only-changed: true
```

If the change set cannot be determined, the action syncs everything rather than
nothing, and says so in the log.

### Keep relative links working

```yaml
- uses: marmyshev/sync-markdown-to-google-docs-action@v1
  with:
    credentials: ${{ secrets.GOOGLE_SERVICE_ACCOUNT_JSON }}
    config: |
      version: 1
      defaults:
        link_base_url: https://github.com/${{ github.repository }}/blob/${{ github.ref_name }}/
      directories:
        - path: docs
          folder_id: ${{ vars.GDRIVE_FOLDER_ID }}
```

### Title documents from front matter

```yaml
# docs/guide.md
---
title: The Official Guide
---
```

```yaml
with:
  title-from: frontmatter
```

---

## How syncing works

For each Markdown source file:

1. **Discover** — expand `include` / `exclude` globs, optionally filtered to the
   files changed by this event.
2. **Prepare** — strip front matter and, if configured, rewrite relative links.
3. **Title** — derive the document title from the H1, filename, front matter or
   path, then apply `title_template`.
4. **Resolve the target**
   - With `document_id`: that document is updated. Always.
   - Otherwise: search the target folder for a non-trashed Google Doc with the
     same title. One match → update it. No match → create a new document.
     Several matches → update the most recently modified (`on_conflict: newest`)
     or fail (`on_conflict: error`).
5. **Upload** — send the Markdown to the Drive API as `text/markdown` with the
   target type `application/vnd.google-apps.document`, letting Drive convert it.

Updates use `files.update`, which replaces the document body while keeping the
same file. Previous content remains in the document's **version history** (File
→ Version history in Google Docs).

Transient API failures (`429`, `5xx`, rate-limit `403`) are retried with
exponential backoff. Permission errors are not retried, since they will not
resolve on their own.

---

## Limitations

These follow from how Drive imports Markdown:

- **Local images are not uploaded.** Only images with absolute URLs are
  embedded; relative image paths will not resolve. Host images externally, or
  use absolute URLs pointing at the repository.
- **Relative links are dead** inside a Google Doc unless `link_base_url` is set.
- **Mermaid and other diagram fences** render as plain code blocks; Drive does
  not execute diagram renderers.
- **HTML blocks** in Markdown are largely ignored.
- **The whole document body is replaced** on update. Edits made directly in
  Google Docs are overwritten on the next sync — treat the repository as the
  single source of truth. Previous versions remain in version history.
- **Comments and suggestions are preserved**, but comments anchored to text that
  changed may become detached.
- **Titles must be unique** within a target folder when relying on title-based
  matching. Use `document_id` when you need an unambiguous target.

---

## Troubleshooting

<details>
<summary><strong>"Service Accounts do not have storage quota"</strong></summary>

The service account is trying to create a file in a _My Drive_ folder, where it
has no quota. Either move the target folder into a **Shared Drive**, or
pre-create the document and reference it by `document_id`.

</details>

<details>
<summary><strong>HTTP 404 — File not found</strong></summary>

The ID is wrong, or the folder/document is not shared with the service account.
Confirm that the ID from the URL is correct and that the service account e-mail
(`client_email` in the key file) has at least Editor / Content manager access.

</details>

<details>
<summary><strong>HTTP 403 — insufficientPermissions</strong></summary>

The service account can see the target but not write to it. Raise its access to
**Content manager** (Shared Drive) or **Editor** (individual document).

</details>

<details>
<summary><strong>"credentials are neither valid JSON nor valid base64-encoded JSON"</strong></summary>

The secret does not hold a complete key file. Re-copy the whole JSON file,
including the opening `{` and closing `}`. If your editor reflows long lines,
store the key base64-encoded instead:
`base64 -i service-account.json | tr -d '\n'`.

</details>

<details>
<summary><strong>A duplicate document was created instead of updating the existing one</strong></summary>

Title-based matching requires an exact title match in the target folder. If the
title changed — because the H1 changed, or `title_template` changed — the action
sees no match and creates a new document. Pin critical documents with
`document_id` to make this impossible.

</details>

<details>
<summary><strong>Nothing was synced</strong></summary>

Run with `log-level: debug` and `dry-run: true`. Common causes: `include`
patterns that match nothing, an `exclude` pattern that is broader than intended,
or `only-changed: true` combined with a shallow checkout.

</details>

<details>
<summary><strong>The API is not enabled</strong></summary>

Enable the **Google Drive API** in the Cloud project that owns the service
account. The error message includes a direct activation link.

</details>

---

## Development

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

.venv/bin/ruff check .          # lint
.venv/bin/ruff format .         # format
.venv/bin/mypy                  # type-check
.venv/bin/python -m pytest      # tests
```

Run the action locally against a fixture repository, without touching Drive.
Inputs are read from `INPUT_*` environment variables; both the dashed spelling
GitHub uses (`INPUT_FOLDER-ID`) and an underscored spelling (`INPUT_FOLDER_ID`)
are accepted, the latter being easier to set from a shell:

```bash
PYTHONPATH=src \
INPUT_VALIDATE_ONLY=true \
INPUT_DIRECTORY=docs \
INPUT_FOLDER_ID=fake-folder \
INPUT_LOG_LEVEL=debug \
.venv/bin/python -m sync_md_gdocs
```

Contributions are welcome. Please keep `ruff`, `mypy` and `pytest` clean.

### Releasing

The release workflow refuses to publish unless the tag matches `version` in
[`pyproject.toml`](pyproject.toml) **and** [`CHANGELOG.md`](CHANGELOG.md) has a
section for it, because the release notes are built from that section:

```bash
# 1. Bump `version` in pyproject.toml and add a `## [1.1.0]` section to
#    CHANGELOG.md, then commit.
git commit -am 'Release v1.1.0'

# 2. Tag and push. Pushing the tag triggers the release workflow.
git tag v1.1.0
git push origin main --tags
```

The workflow then:

1. **Verifies** — lint, types and tests, the tag shape, that the tag matches
   `pyproject.toml`, that the tag exists, and that the release notes render.
2. **Publishes** a multi-arch image to GHCR, tagged `1.1.0`, `1.1`, `1` and
   `latest`.
3. **Releases** — creates or updates the GitHub release, then moves the floating
   `v1` tag so consumers pinned to `@v1` pick up the change.

The release body combines the changelog section, a usage snippet pinned to the
tag, the image reference, and GitHub's auto-generated commit and contributor
list. Preview it locally before tagging:

```bash
python scripts/release_notes.py v1.1.0 \
  --repo marmyshev/sync-markdown-to-google-docs-action \
  --image ghcr.io/marmyshev/sync-markdown-to-google-docs-action
```

Re-running the workflow is safe — the release is created *or updated*, so a
transient failure never leaves a version unreleasable. Pre-release tags such as
`v1.1.0-rc.1` are marked as pre-releases, do **not** become `latest`, and do
**not** move the `v1` tag; they reuse the `1.1.0` changelog section.

## License

[MIT](LICENSE)
