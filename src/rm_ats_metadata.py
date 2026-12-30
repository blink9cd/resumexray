"""The METADATA AND RESIDUE rows: what the file says about its author, per format.

Two halves, split by what they touch. The PURE half -- `document_metadata_
from_pdf`, `document_metadata_from_docx`, `metadata_rows` -- turns the seam's
plain dicts into a `DocumentMetadata` and that into the four `AtsFinding`
rows, and opens nothing, so a test drives every branch with a hand-built
dict. `compose` is the pipeline-facing half: it picks the seam by format,
reads `data/metadata.json` through `rm_check_config.merge` the way
`rm_ats_pipeline`'s five loaders read their own families, and returns the
rows with the values they quote. `rm_ats_pipeline` calls it once and folds
the rows into the same three post-passes every other row goes through.

**A blank value is absent; an undecodable one is present.** The seam reports
a property whose element exists but is empty as `""` (the default DOCX
template ships an empty `lastModifiedBy`) and a value it could not decode as
`None`. The first says nothing about the author and is dropped here; the
second is a string the file carries that a recipient's software will try to
read, and is quoted as undecodable. Two counters are read the same way as a
blank: python-docx reports `revision` as `0` for an absent element, and Word
writes `TotalTime` as `0` for a document it never timed, so a zero in either
records nothing (`_ZERO_RECORDS_NOTHING`).

**Which formats abstain, and why.** Plain text has no metadata container at
all, so every row is `NOT_MEASURED` before the roster post-pass ever sees it
-- the sentinel gate (`tests/test_check_applicability_matrix.py`) requires
each family to abstain on its own for the formats `data/rule_basis.json`
excludes. A PDF measures its metadata and abstains on the three residue
checks, which read revision markup only a DOCX records.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import (
    rm_check_config,
    rm_data_files,
    rm_metadata_catalog,
    rm_rule_basis,
    rm_seams,
    rm_trap_rows,
)
from .rm_metadata_catalog import (
    CHANGES_UNIT,
    COMMENTS_UNIT,
    FIELDS_UNIT,
    METADATA,
    NOT_MEASURED,
    PASS_MESSAGES,
    RUNS_UNIT,
)
from .rm_metadata_xml import MetadataEntry
from .rm_model import (
    AtsFinding,
    DocumentMetadata,
    DocumentResidue,
    MetadataField,
    MetadataSource,
    Severity,
)
from .rm_seams_metadata import DocxMetadata, PdfMetadata
from .rm_trap_rows import EQUALS

#: What every format without a metadata container reports: nothing
#: measured, in both halves.
NOT_MEASURED_METADATA = DocumentMetadata(fields=None, residue=None)

#: `(source, name)` pairs whose `"0"` is the absence of a count, not a
#: count of zero (module docstring).
_ZERO_RECORDS_NOTHING: frozenset[tuple[MetadataSource, str]] = frozenset(
    {(MetadataSource.CORE, "revision"), (MetadataSource.APP, "TotalTime")}
)

#: The three checks that read a DOCX body's revision markup, in row order.
_RESIDUE_CHECKS = ("tracked_changes", "comments", "hidden_font_runs")

#: Passing every measured row here is the count being zero.
_PASSING_COUNT = 0

#: How a quoted value renders inside a message: double-quoted, so a run of
#: hidden text reads as the string it is.
_QUOTE = '"'


def _carries_value(source: MetadataSource, entry: MetadataEntry) -> bool:
    """Whether a seam entry says anything about the author (module docstring)."""
    value = entry["value"]
    if value is None:
        return True
    if not value.strip():
        return False
    return not (value == "0" and (source, entry["name"]) in _ZERO_RECORDS_NOTHING)


def _fields(
    source: MetadataSource, entries: Sequence[MetadataEntry]
) -> list[MetadataField]:
    """Every entry that carries a value, as a `MetadataField` of `source`."""
    return [
        MetadataField(source, entry["name"], entry["value"])
        for entry in entries
        if _carries_value(source, entry)
    ]


def document_metadata_from_pdf(seam: PdfMetadata) -> DocumentMetadata:
    """A PDF's Info dictionary then its XMP packet, with no residue to measure."""
    fields = _fields(MetadataSource.INFO, seam["info"]) + _fields(
        MetadataSource.XMP, seam["xmp"]
    )
    return DocumentMetadata(fields=tuple(fields), residue=None)


def document_metadata_from_docx(seam: DocxMetadata) -> DocumentMetadata:
    """A DOCX's core then app properties, and its body residue."""
    fields = _fields(MetadataSource.CORE, seam["core"]) + _fields(
        MetadataSource.APP, seam["app"]
    )
    residue = DocumentResidue(
        tracked_insertions=seam["tracked_insertions"],
        tracked_deletions=seam["tracked_deletions"],
        comment_count=seam["comment_count"],
        hidden_runs=tuple(seam["hidden_runs"]),
    )
    return DocumentMetadata(fields=tuple(fields), residue=residue)


def _quoted(texts: Sequence[str]) -> str:
    """`"a", "b"` -- each text double-quoted, comma-separated."""
    return ", ".join(f"{_QUOTE}{text}{_QUOTE}" for text in texts)


def _counted_row(
    check_id: str,
    count: int,
    unit: str,
    severities: Mapping[str, Severity],
    *fields: object,
) -> AtsFinding:
    """A violation when `count` is above the passing zero, else the clean pass.

    Both rows carry the count as OBSERVED against a threshold of zero, so the
    table reads `5 changes  == 0 changes  WARN` and `0 changes  == 0 changes
    PASS` -- the same shape `multi_column` uses for its column count.
    """
    if count > _PASSING_COUNT:
        return rm_trap_rows.violation_row(
            check_id,
            severities,
            *fields,
            observed=count,
            threshold=_PASSING_COUNT,
            unit=unit,
            comparison=EQUALS,
            catalog=METADATA,
        )
    return rm_trap_rows.pass_row(
        check_id,
        observed=count,
        threshold=_PASSING_COUNT,
        unit=unit,
        comparison=EQUALS,
        catalog=PASS_MESSAGES,
    )


def _fields_row(
    fields: tuple[MetadataField, ...] | None, severities: Mapping[str, Severity]
) -> AtsFinding:
    """The `document_metadata` row: abstain, pass, or name every field present."""
    if fields is None:
        return rm_trap_rows.not_measured_row(
            "document_metadata", severities, catalog=NOT_MEASURED
        )
    names = ", ".join(field.name for field in fields)
    return _counted_row(
        "document_metadata", len(fields), FIELDS_UNIT, severities, len(fields), names
    )


def _residue_rows(
    residue: DocumentResidue | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The three residue rows: all abstain without a DOCX body, else each is counted."""
    if residue is None:
        return [
            rm_trap_rows.not_measured_row(check_id, severities, catalog=NOT_MEASURED)
            for check_id in _RESIDUE_CHECKS
        ]
    changes = residue.tracked_insertions + residue.tracked_deletions
    # A comments part holding nothing hides nothing: measured, and clean.
    comments = residue.comment_count or 0
    runs = residue.hidden_runs
    return [
        _counted_row(
            "tracked_changes",
            changes,
            CHANGES_UNIT,
            severities,
            residue.tracked_insertions,
            residue.tracked_deletions,
        ),
        _counted_row("comments", comments, COMMENTS_UNIT, severities, comments),
        _counted_row(
            "hidden_font_runs",
            len(runs),
            RUNS_UNIT,
            severities,
            len(runs),
            _quoted(runs),
        ),
    ]


def metadata_rows(
    metadata: DocumentMetadata,
    severities: Mapping[str, Severity],
    enabled: Mapping[str, bool],
) -> list[AtsFinding]:
    """One row per cataloged check, in catalog order, for `metadata`.

    Pure: `severities`/`enabled` reach here from `data/metadata.json` via
    `compose`, the way `data/traps.json`'s reach `detect_traps`. A switched-
    off check is replaced by its disabled row in the same post-pass every
    other family uses (`rm_trap_rows.apply_enabled`), so the measurement
    still runs and the row still appears saying why it has no verdict.
    """
    rows = [
        _fields_row(metadata.fields, severities),
        *_residue_rows(metadata.residue, severities),
    ]
    return rm_trap_rows.apply_enabled(rows, enabled, severities)


def _load_settings(
    overrides: Mapping[str, Mapping[str, object]],
) -> tuple[dict[str, Severity], dict[str, bool]]:
    """Load `data/metadata.json`'s severities and on/off map, merged with `overrides`.

    The same two calls `rm_ats_pipeline._load_typography_severities` and
    `_load_typography_enabled` make for their family, folded into one read:
    the catalog validates the shipped file's key set and its `enabled`
    keys against the convention-only rule, then `rm_check_config.merge`
    layers the user's `[checks]` table on top under the same rules.
    """
    with rm_data_files.reading("metadata.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw_checks = payload["checks"]
        kinds = rm_rule_basis.check_kinds()
        rm_metadata_catalog.parse_severities(raw_checks)
        rm_metadata_catalog.parse_enabled(raw_checks, kinds)
        merged = rm_check_config.merge(raw_checks, overrides, kinds)
        return (
            {check_id: setting.severity for check_id, setting in merged.items()},
            {check_id: setting.enabled for check_id, setting in merged.items()},
        )


def _measure(
    resume: Path | str, source_format: str, *, pdf_bytes: bytes | None = None
) -> DocumentMetadata:
    """Read the container this format has, or abstain where it has none.

    `resume` is a `Path` for a PDF or DOCX -- `rm_ingest.ingest_source` only
    ever assigns those formats to a real file -- or a plain-text `str`, which
    is never opened as a file. The DOCX read also re-applies `open_guarded_zip`
    inside `rm_seams_metadata.read_docx_metadata` so direct callers and TOCTOU
    changes remain guarded.
    """
    if source_format == "pdf":
        assert isinstance(resume, Path)
        return document_metadata_from_pdf(
            rm_seams.read_pdf_metadata(resume, data=pdf_bytes)
        )
    if source_format == "docx":
        assert isinstance(resume, Path)
        return document_metadata_from_docx(rm_seams.read_docx_metadata(resume))
    return NOT_MEASURED_METADATA


def split_rows(rows: Sequence[AtsFinding]) -> tuple[list[AtsFinding], list[AtsFinding]]:
    """`(every other family's rows, this family's rows)`, each in its original order.

    The pipeline folds this family's rows into one list so the roster
    post-passes run once, then calls this to hold them apart in the report
    (`AtsReport.metadata_findings`'s own comment says why). Membership is
    by catalog, the same authority `parse_severities` validates against.
    """
    parse = [row for row in rows if row.check_id not in METADATA]
    metadata = [row for row in rows if row.check_id in METADATA]
    return parse, metadata


def compose(
    resume: Path | str,
    source_format: str,
    overrides: Mapping[str, Mapping[str, object]],
    *,
    pdf_bytes: bytes | None = None,
) -> tuple[list[AtsFinding], DocumentMetadata]:
    """The four rows and the values they quote, for one document.

    Rows come back BEFORE the roster post-passes: `rm_ats_pipeline` runs
    `apply_applicability`, `stamped_with_basis` and `stamped_with_
    applicability` over these together with every other family's rows, so
    the roster is applied once and the sentinel gates observe one list.
    """
    severities, enabled = _load_settings(overrides)
    metadata = _measure(resume, source_format, pdf_bytes=pdf_bytes)
    return metadata_rows(metadata, severities, enabled), metadata
