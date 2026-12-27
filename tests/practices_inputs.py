"""Hand-built `RawParse` and check-config inputs the `rm_practices` suites share.

Extracted from `test_practices.py` when that suite reached the repo-wide
500-line cap and its largest group moved out to
`test_practices_discriminate.py`. Both halves build their inputs the same
way, so the builders became shared rather than duplicated -- the
`tests/ats_pages.py` and `tests/host_isolation.py` convention, and the
reason those names are public here while they were underscore-private as
one suite's own helpers.

This module owns no file I/O. Every input is built by hand, matching this
project's `rm_ingest` test-double convention rather than reading a real
fixture, which is also what keeps these suites running in milliseconds.

`layout_signals` is named for what it returns rather than the shorter
`layout`, because `layout` is the keyword `RawParse` takes and a fixture
sharing that spelling would be shadowed by the local at every call site
that binds one.
"""

from __future__ import annotations

from src.rm_model import LayoutSignals, RawParse, Typography


def layout_signals(
    *, is_image_only: bool = False, embedded_image_count: int | None = 0
) -> LayoutSignals:
    """Default `LayoutSignals`: single column, no tables, nothing in the header.

    `embedded_image_count` defaults to `0` rather than `None` because these
    inputs stand in for a PDF, and a PDF always CAN count its images -- a
    default of `None` would quietly turn every check reading it into
    `NOT_MEASURED` and hide whatever the test meant to assert. Pass `None`
    explicitly for the plain-text case, where the format genuinely cannot
    answer.
    """
    return LayoutSignals(
        has_tables=False,
        est_columns=1,
        contact_in_header_footer=False,
        is_image_only=is_image_only,
        embedded_image_count=embedded_image_count,
        # `None`, the PDF answer these inputs stand in for: a PDF stores no
        # text-box objects, and the trap reading this is DOCX-only.
        text_box_word_counts=None,
        extraction=None,
        extractable_chars=0,
        total_content_chars=0,
    )


def parsed_with_text(
    text: str,
    *,
    page_count: int = 1,
    is_image_only: bool = False,
    embedded_image_count: int | None = 0,
    source_format: str = "pdf",
) -> RawParse:
    """A `RawParse` carrying `text`, with every other signal left at its default."""
    return RawParse(
        text=text,
        source_format=source_format,
        page_count=page_count,
        layout=layout_signals(
            is_image_only=is_image_only,
            embedded_image_count=embedded_image_count,
        ),
        typography=Typography(applicable=False, min_body_pt=None),
        sections=(),
    )


def parsed_with_pages(page_count: int) -> RawParse:
    """A minimal `RawParse` whose only interesting property is its page count."""
    return parsed_with_text("Jane Doe", page_count=page_count)


def parsed_with_headshot() -> RawParse:
    """A `RawParse` that is nothing but image content -- a full-page scan.

    `is_image_only` and a non-zero count together, because that is the only
    coherent pairing: a page with no extractable text is image-only
    BECAUSE it carries an image, so a count of zero beside it would be a
    state no ingest path can produce.
    """
    return parsed_with_text(
        "Jane Doe\nSummary", is_image_only=True, embedded_image_count=1
    )


def parsed_with_photo_beside_text() -> RawParse:
    """A readable document that also embeds one image -- the ordinary resume photo.

    The case `is_image_only` structurally cannot see, and the one
    `no_embedded_headshot` used to report as carrying no image content at
    all. `tests/test_embedded_image_check.py` pins the same behavior
    against a real file read through the real seam; this is its
    hand-built, millisecond counterpart.
    """
    return parsed_with_text(
        "Jane Doe\nSummary", is_image_only=False, embedded_image_count=1
    )


def parsed_without_headshot() -> RawParse:
    """The `parsed_with_headshot` counterpart that reports no image content."""
    return parsed_with_text("Jane Doe\nSummary", is_image_only=False)


def parsed_from_a_format_that_cannot_count_images() -> RawParse:
    """Plain text: no images, and no way to have any -- the `NOT_MEASURED` input."""
    return parsed_with_text(
        "Jane Doe\nSummary", source_format="text", embedded_image_count=None
    )


def all_enabled() -> dict[str, dict[str, object]]:
    """Every real check_id, enabled -- mirrors `data/best_practices.json`'s own shape."""
    return {
        "page_count": {"severity": "warn", "enabled": True, "max_pages": 2},
        "contact_block_complete": {"severity": "fail", "enabled": True},
        "dates_on_every_role": {"severity": "warn", "enabled": True},
        "consistent_date_format": {"severity": "warn", "enabled": True},
        "reverse_chronological": {"severity": "warn", "enabled": True},
        "no_embedded_headshot": {"severity": "info", "enabled": True},
    }
