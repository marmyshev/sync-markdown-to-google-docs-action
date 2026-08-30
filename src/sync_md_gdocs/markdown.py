"""Markdown pre-processing: front matter, titles and link rewriting.

Google Drive performs the actual Markdown → Google Doc conversion, so this
module only prepares the source text and derives the document title.
"""

from __future__ import annotations

import logging
import re
from pathlib import PurePosixPath
from typing import Any

import yaml

logger = logging.getLogger(__name__)

_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_ATX_H1_RE = re.compile(r"^#[ \t]+(?P<title>.+?)[ \t]*#*[ \t]*$")
_SETEXT_H1_RE = re.compile(r"^=+[ \t]*$")
_FENCE_RE = re.compile(r"^(?P<fence>```+|~~~+)")
_INLINE_LINK_RE = re.compile(r"(?P<prefix>!?\[[^\]]*\]\()(?P<target>[^)\s]+)(?P<suffix>[^)]*\))")
_REFERENCE_LINK_RE = re.compile(r"^(?P<prefix>[ \t]{0,3}\[[^\]]+\]:[ \t]*)(?P<target>\S+)")
_INLINE_MARKUP_RE = re.compile(r"(\*\*|__|\*|_|`|~~)")
_MD_LINK_TEXT_RE = re.compile(r"!?\[(?P<text>[^\]]*)\]\([^)]*\)")
_ABSOLUTE_TARGET_RE = re.compile(r"\A(?:[a-zA-Z][a-zA-Z0-9+.\-]*:|//|#|mailto:)")


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split leading YAML front matter from the Markdown body.

    Returns ``({}, text)`` unchanged when there is no front matter or it is not
    a YAML mapping.
    """
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        return {}, text

    body = text[match.end() :]
    try:
        parsed = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        logger.warning("Ignoring unparseable YAML front matter: %s", exc)
        return {}, body

    if not isinstance(parsed, dict):
        return {}, body
    return dict(parsed), body


def strip_inline_markup(text: str) -> str:
    """Reduce inline Markdown to plain text, for use in document titles."""
    without_links = _MD_LINK_TEXT_RE.sub(lambda match: match.group("text"), text)
    return _INLINE_MARKUP_RE.sub("", without_links).strip()


def find_first_heading(text: str) -> str | None:
    """Return the first level-1 heading, ignoring fenced code blocks.

    Both ATX (``# Title``) and setext (``Title`` over ``===``) styles are
    recognised.
    """
    fence: str | None = None
    previous_line: str | None = None

    for line in text.splitlines():
        fence_match = _FENCE_RE.match(line.strip())
        if fence_match:
            marker = fence_match.group("fence")[0]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            previous_line = line
            continue

        if fence is not None:
            previous_line = line
            continue

        atx = _ATX_H1_RE.match(line)
        if atx:
            title = strip_inline_markup(atx.group("title"))
            if title:
                return title

        if (
            previous_line is not None
            and previous_line.strip()
            and _SETEXT_H1_RE.match(line)
            and not _ATX_H1_RE.match(previous_line)
        ):
            title = strip_inline_markup(previous_line)
            if title:
                return title

        previous_line = line

    return None


def humanize_filename(relative_path: str) -> str:
    """Turn ``docs/getting-started.md`` into ``Getting Started``."""
    stem = PurePosixPath(relative_path).stem
    words = re.split(r"[-_\s]+", stem.strip())
    cleaned = [word for word in words if word]
    if not cleaned:
        return stem
    return " ".join(word if word.isupper() else word.capitalize() for word in cleaned)


def humanize_path(relative_path: str) -> str:
    """Turn ``docs/guides/setup.md`` into ``docs / guides / Setup``."""
    pure = PurePosixPath(relative_path)
    parts = [*pure.parts[:-1], humanize_filename(pure.name)]
    return " / ".join(parts)


def derive_title(
    *,
    text: str,
    relative_path: str,
    title_from: str,
    frontmatter: dict[str, Any],
    title_template: str = "{title}",
    explicit_title: str | None = None,
) -> str:
    """Derive the Google Doc title for a Markdown source file.

    An ``explicit_title`` from the configuration wins outright and is not passed
    through ``title_template``, since the user already wrote the exact title.
    """
    if explicit_title:
        return explicit_title

    title: str | None = None
    if title_from == "h1":
        title = find_first_heading(text)
    elif title_from == "frontmatter":
        raw = frontmatter.get("title")
        title = str(raw).strip() if raw not in (None, "") else None
    elif title_from == "path":
        title = humanize_path(relative_path)
    elif title_from == "filename":
        title = humanize_filename(relative_path)

    if not title:
        # Any strategy can come up empty (no heading, no front matter title);
        # the filename is always available.
        title = humanize_filename(relative_path)

    rendered = title_template.replace("{title}", title)
    rendered = rendered.replace("{path}", relative_path)
    rendered = rendered.replace("{filename}", PurePosixPath(relative_path).name)
    rendered = rendered.replace("{stem}", PurePosixPath(relative_path).stem)
    return rendered.strip() or title


def _rewrite_target(target: str, relative_path: str, base_url: str) -> str:
    """Resolve one relative link target against ``base_url``."""
    if _ABSOLUTE_TARGET_RE.match(target) or target.startswith("/"):
        return target

    anchor = ""
    if "#" in target:
        target, _, fragment = target.partition("#")
        anchor = f"#{fragment}"
        if not target:
            return f"{anchor}"

    resolved = PurePosixPath(PurePosixPath(relative_path).parent, target)
    normalised: list[str] = []
    for part in resolved.parts:
        if part == ".":
            continue
        if part == ".." and normalised and normalised[-1] != "..":
            normalised.pop()
            continue
        normalised.append(part)

    return f"{base_url.rstrip('/')}/{'/'.join(normalised)}{anchor}"


def rewrite_relative_links(text: str, relative_path: str, base_url: str) -> str:
    """Rewrite relative Markdown links so they resolve outside the repository.

    Relative links are meaningless inside a Google Doc; pointing them at the
    repository (for example ``https://github.com/o/r/blob/main/``) keeps them
    usable. Links inside fenced code blocks are left untouched.
    """
    if not base_url:
        return text

    output: list[str] = []
    fence: str | None = None

    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        fence_match = _FENCE_RE.match(stripped)
        if fence_match:
            marker = fence_match.group("fence")[0]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            output.append(line)
            continue

        if fence is not None:
            output.append(line)
            continue

        rewritten = _INLINE_LINK_RE.sub(
            lambda match: (
                f"{match.group('prefix')}"
                f"{_rewrite_target(match.group('target'), relative_path, base_url)}"
                f"{match.group('suffix')}"
            ),
            line,
        )
        rewritten = _REFERENCE_LINK_RE.sub(
            lambda match: (
                f"{match.group('prefix')}"
                f"{_rewrite_target(match.group('target'), relative_path, base_url)}"
            ),
            rewritten,
        )
        output.append(rewritten)

    return "".join(output)


def prepare_markdown(
    *,
    text: str,
    relative_path: str,
    strip_frontmatter: bool = True,
    link_base_url: str = "",
) -> tuple[str, dict[str, Any]]:
    """Return the Markdown to upload plus the parsed front matter.

    Front matter is always parsed (titles may come from it) but only removed
    when ``strip_frontmatter`` is set. Left in place, Drive would render it as a
    stray paragraph or horizontal rule.
    """
    frontmatter, body = split_frontmatter(text)
    prepared = body if strip_frontmatter else text
    if link_base_url:
        prepared = rewrite_relative_links(prepared, relative_path, link_base_url)
    return prepared, frontmatter
