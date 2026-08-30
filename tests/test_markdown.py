"""Tests for Markdown pre-processing and title derivation."""

from __future__ import annotations

from sync_md_gdocs.markdown import (
    derive_title,
    find_first_heading,
    humanize_filename,
    humanize_path,
    prepare_markdown,
    rewrite_relative_links,
    split_frontmatter,
    strip_inline_markup,
)

# -- front matter -----------------------------------------------------------


def test_split_frontmatter_extracts_mapping() -> None:
    text = "---\ntitle: Hello\ntags: [a, b]\n---\n# Body\n"
    data, body = split_frontmatter(text)
    assert data == {"title": "Hello", "tags": ["a", "b"]}
    assert body == "# Body\n"


def test_split_frontmatter_without_frontmatter() -> None:
    text = "# Body\n\nContent.\n"
    data, body = split_frontmatter(text)
    assert data == {}
    assert body == text


def test_horizontal_rule_is_not_frontmatter() -> None:
    text = "Intro\n\n---\n\nMore\n"
    data, body = split_frontmatter(text)
    assert data == {}
    assert body == text


def test_unparseable_frontmatter_is_ignored_but_stripped() -> None:
    text = "---\n: : :\n\tbad\n---\n# Body\n"
    data, body = split_frontmatter(text)
    assert data == {}
    assert body == "# Body\n"


def test_non_mapping_frontmatter_yields_empty_dict() -> None:
    text = "---\n- one\n- two\n---\nBody\n"
    data, body = split_frontmatter(text)
    assert data == {}
    assert body == "Body\n"


# -- headings ---------------------------------------------------------------


def test_find_atx_heading() -> None:
    assert find_first_heading("# My Title\n\ntext") == "My Title"


def test_find_atx_heading_with_closing_hashes() -> None:
    assert find_first_heading("# My Title #\n") == "My Title"


def test_find_setext_heading() -> None:
    assert find_first_heading("My Title\n========\n\ntext") == "My Title"


def test_heading_inside_code_fence_is_ignored() -> None:
    text = "```\n# Not A Title\n```\n\n# Real Title\n"
    assert find_first_heading(text) == "Real Title"


def test_tilde_fence_is_respected() -> None:
    text = "~~~\n# Not A Title\n~~~\n\n# Real Title\n"
    assert find_first_heading(text) == "Real Title"


def test_h2_is_not_treated_as_h1() -> None:
    assert find_first_heading("## Subtitle\n") is None


def test_heading_markup_is_stripped() -> None:
    assert find_first_heading("# **Bold** and `code`\n") == "Bold and code"


def test_heading_link_keeps_text_only() -> None:
    assert find_first_heading("# [Guide](https://example.com)\n") == "Guide"


def test_strip_inline_markup_handles_mixed_markup() -> None:
    assert strip_inline_markup("__x__ *y* ~~z~~") == "x y z"


def test_no_heading_returns_none() -> None:
    assert find_first_heading("Just prose.\n") is None


# -- filename / path humanisation -------------------------------------------


def test_humanize_filename() -> None:
    assert humanize_filename("docs/getting-started.md") == "Getting Started"
    assert humanize_filename("docs/my_notes.md") == "My Notes"
    assert humanize_filename("API.md") == "API"


def test_humanize_path() -> None:
    assert humanize_path("docs/guides/setup.md") == "docs / guides / Setup"


# -- titles -----------------------------------------------------------------


def test_derive_title_from_h1() -> None:
    title = derive_title(
        text="# Real Title\n",
        relative_path="docs/file.md",
        title_from="h1",
        frontmatter={},
    )
    assert title == "Real Title"


def test_derive_title_falls_back_to_filename() -> None:
    title = derive_title(
        text="no heading here\n",
        relative_path="docs/my-doc.md",
        title_from="h1",
        frontmatter={},
    )
    assert title == "My Doc"


def test_derive_title_from_frontmatter() -> None:
    title = derive_title(
        text="# Ignored\n",
        relative_path="docs/file.md",
        title_from="frontmatter",
        frontmatter={"title": "From Front Matter"},
    )
    assert title == "From Front Matter"


def test_derive_title_from_path() -> None:
    title = derive_title(
        text="",
        relative_path="docs/guides/setup.md",
        title_from="path",
        frontmatter={},
    )
    assert title == "docs / guides / Setup"


def test_explicit_title_bypasses_template() -> None:
    title = derive_title(
        text="# Heading\n",
        relative_path="docs/file.md",
        title_from="h1",
        frontmatter={},
        title_template="[docs] {title}",
        explicit_title="Exact Title",
    )
    assert title == "Exact Title"


def test_title_template_placeholders() -> None:
    title = derive_title(
        text="# Heading\n",
        relative_path="docs/file.md",
        title_from="h1",
        frontmatter={},
        title_template="{title} ({path}) [{filename}] <{stem}>",
    )
    assert title == "Heading (docs/file.md) [file.md] <file>"


# -- link rewriting ---------------------------------------------------------

BASE = "https://github.com/o/r/blob/main"


def test_relative_link_is_rewritten() -> None:
    text = "See [setup](setup.md).\n"
    result = rewrite_relative_links(text, "docs/intro.md", BASE)
    assert result == f"See [setup]({BASE}/docs/setup.md).\n"


def test_parent_relative_link_is_resolved() -> None:
    text = "See [root](../README.md).\n"
    result = rewrite_relative_links(text, "docs/guides/intro.md", BASE)
    assert result == f"See [root]({BASE}/docs/README.md).\n"


def test_absolute_links_are_left_alone() -> None:
    text = "[x](https://example.com) [y](/abs) [z](mailto:a@b.c) [w](#anchor)\n"
    assert rewrite_relative_links(text, "docs/a.md", BASE) == text


def test_anchor_is_preserved_when_rewriting() -> None:
    text = "[x](setup.md#install)\n"
    result = rewrite_relative_links(text, "docs/a.md", BASE)
    assert result == f"[x]({BASE}/docs/setup.md#install)\n"


def test_image_links_are_rewritten() -> None:
    text = "![diagram](img/arch.png)\n"
    result = rewrite_relative_links(text, "docs/a.md", BASE)
    assert result == f"![diagram]({BASE}/docs/img/arch.png)\n"


def test_reference_definitions_are_rewritten() -> None:
    text = "[ref]: other.md\n"
    result = rewrite_relative_links(text, "docs/a.md", BASE)
    assert result == f"[ref]: {BASE}/docs/other.md\n"


def test_links_in_code_fences_are_untouched() -> None:
    text = "```md\n[x](setup.md)\n```\n"
    assert rewrite_relative_links(text, "docs/a.md", BASE) == text


def test_no_base_url_disables_rewriting() -> None:
    text = "[x](setup.md)\n"
    assert rewrite_relative_links(text, "docs/a.md", "") == text


# -- prepare_markdown -------------------------------------------------------


def test_prepare_markdown_strips_frontmatter_by_default() -> None:
    text = "---\ntitle: T\n---\n# Body\n"
    prepared, frontmatter = prepare_markdown(text=text, relative_path="a.md")
    assert prepared == "# Body\n"
    assert frontmatter == {"title": "T"}


def test_prepare_markdown_can_keep_frontmatter() -> None:
    text = "---\ntitle: T\n---\n# Body\n"
    prepared, frontmatter = prepare_markdown(
        text=text, relative_path="a.md", strip_frontmatter=False
    )
    assert prepared == text
    # Front matter is still parsed so `title_from: frontmatter` keeps working.
    assert frontmatter == {"title": "T"}


def test_prepare_markdown_applies_link_rewriting() -> None:
    text = "[x](setup.md)\n"
    prepared, _ = prepare_markdown(text=text, relative_path="docs/a.md", link_base_url=BASE)
    assert prepared == f"[x]({BASE}/docs/setup.md)\n"
