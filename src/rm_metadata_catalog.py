"""Every metadata-and-residue check's wording and its two parsers, held as data.

The fourth check family, and the third built on `rm_trap_catalog`'s shape --
`rm_typography_catalog` was the second, and its docstring already states the
mechanism neither repeats: `METADATA` is what a violation says, `NOT_MEASURED`
what a format that cannot answer says, `PASS_MESSAGES` what a clean run says,
and `parse_severities`/`parse_enabled` are the pure steps that turn
`data/metadata.json`'s rows into the arguments `rm_ats_metadata.metadata_rows`
takes. Reading the file is a caller's job, so this module stays importable by
a build that ships no filesystem.

**What the four checks are, and why they are graded as they are.** They
report what a file carries OUTSIDE any page -- what a recipient's software
sees and a person proofreading the printout never does -- from the
applicant's side, quoting the value, the way the hidden-text check quotes a
white run. `document_metadata` (a PDF's Info dictionary and XMP packet; a
DOCX's core and app properties) is graded `info` and `convention`: whether an
author name or a template name in the file properties is a leak is a privacy
convention the applicant may legitimately reject, so it may be switched off.
The three residue checks -- `tracked_changes`, `comments`, `hidden_font_runs`
-- are graded `warn` and `mechanical`: each CARRIES CONTENT a parser reads
whether or not the page shows it, and a fact about what a parser reads is
not something configuration can make untrue.

**Why these live outside the parsability tally.** None of the four says
anything about whether the document can be READ; each says something about
what it SAYS. `rm_ats_pipeline` holds their rows in `AtsReport.
metadata_findings`, apart from `findings`, so the summary line keeps
counting one thing.
"""

from __future__ import annotations

from collections.abc import Mapping

from .rm_model import Severity
from .rm_model_enums import BasisKind

#: The unit strings the four measured rows render (`rm_trap_rows`'s own
#: vocabulary, extended): each row's OBSERVED is a plain count of the thing
#: named, and passing is that count being zero.
FIELDS_UNIT = "fields"
CHANGES_UNIT = "changes"
COMMENTS_UNIT = "comments"
RUNS_UNIT = "runs"

#: Every check's violation message and suggestion, keyed by check id. A
#: message may carry `{}` fields, filled by `rm_trap_rows.violation_row`;
#: none carries a literal brace.
#:
#: This mapping is also the authority on WHICH checks exist: `parse_severities`
#: refuses a `data/metadata.json` whose key set disagrees with it, and the test
#: suites derive their expected check-id sets from it.
METADATA: dict[str, tuple[str, str]] = {
    "document_metadata": (
        "Metadata travels with the file outside any page ({} fields): {}.",
        "Clear the document properties before sending, or export with them "
        "stripped; a recipient's software reads them whether or not a person "
        "does, and the values are quoted below.",
    ),
    "tracked_changes": (
        "Tracked changes remain in the document: {} insertions, {} deletions.",
        "Accept or reject every change and save. Measured on this tool's own "
        "extractor: python-docx reads neither the inserted nor the deleted text, "
        "while a parser that reads every text node keeps the deleted text as if "
        "it were still there -- two recipients see two documents.",
    ),
    "comments": (
        "The file carries a comments part holding {} comments.",
        "Delete every comment before sending; a comment travels with the file "
        "and is shown by software that reads the part.",
    ),
    "hidden_font_runs": (
        "Runs carrying Word's Hidden font property do not print but are read "
        "({} runs): {}.",
        "Remove the hidden runs or make them visible; a parser reads the text "
        "whether or not the page shows it, and the runs are quoted below.",
    ),
}

#: What each check says when the FORMAT cannot supply the data it needs. The
#: three residue checks read revision markup only a DOCX records; the
#: metadata check needs a container, which plain text does not have.
NOT_MEASURED: dict[str, tuple[str, str]] = {
    "document_metadata": (
        "Document metadata could not be measured for this format.",
        "Plain text carries no metadata container: there is nothing outside "
        "the page to read.",
    ),
    "tracked_changes": (
        "Tracked changes could not be measured for this format.",
        "Only a DOCX records revisions as markup; measure it on the .docx the "
        "document was written in, or check the original by eye.",
    ),
    "comments": (
        "Comments could not be measured for this format.",
        "Only a DOCX carries a comments part; measure it on the .docx the "
        "document was written in.",
    ),
    "hidden_font_runs": (
        "Runs carrying Word's Hidden font property could not be measured for "
        "this format.",
        "Only a DOCX records the property; a PDF's invisible text is what the "
        "HIDDEN TEXT section's fill-color check reads instead.",
    ),
}

#: What each check says when it ran and found nothing to report.
PASS_MESSAGES: dict[str, str] = {
    "document_metadata": "No metadata field travels with the file outside its pages.",
    "tracked_changes": "No tracked change remains in the document.",
    "comments": "No comment remains in the document.",
    "hidden_font_runs": "No run carries Word's Hidden font property.",
}


def parse_severities(
    checks: Mapping[str, Mapping[str, object]],
) -> dict[str, Severity]:
    """Turn `data/metadata.json`'s `"checks"` mapping into one severity per check.

    Pure, and takes the already-parsed mapping rather than a path, so this
    module stays importable by a build that ships no filesystem and so the
    validation below is testable without a fixture file. The same
    both-directions refusal `rm_trap_catalog.parse_severities` documents
    applies here for the same reason -- see that docstring.

    Raises:
        ValueError: the key set disagrees with `METADATA`, a row carries no
            `severity`, or a severity is not one this tool defines.
    """
    missing = sorted(set(METADATA) - set(checks))
    unknown = sorted(set(checks) - set(METADATA))
    if missing or unknown:
        raise ValueError(
            "data/metadata.json must name exactly the cataloged checks; "
            f"missing: {missing}, unknown: {unknown}"
        )
    severities: dict[str, Severity] = {}
    for check_id, row in checks.items():
        raw = row.get("severity")
        if not isinstance(raw, str):
            raise ValueError(
                f"metadata check {check_id!r} has no string 'severity' in "
                "data/metadata.json"
            )
        try:
            severities[check_id] = Severity(raw)
        except ValueError as exc:  # re-raised with the offending id named
            raise ValueError(
                f"metadata check {check_id!r} has unknown severity {raw!r}"
            ) from exc
    return severities


def parse_enabled(
    checks: Mapping[str, Mapping[str, object]],
    kinds: Mapping[str, BasisKind],
) -> dict[str, bool]:
    """Turn `data/metadata.json`'s rows into one on/off answer per check.

    Pure, for the same reason `parse_severities` is. The same convention-only
    rule `rm_trap_catalog.parse_enabled` documents applies: only
    `document_metadata` is graded `convention` in `data/rule_basis.json`, so
    it is the one check here that may carry the key at all -- switching off
    a residue check would hide content a parser reads rather than configure
    anything.

    Args:
        checks: `data/metadata.json`'s `"checks"` mapping, assumed to have
            already passed `parse_severities`, which validates its key set.
        kinds: every `ats` check's declared `BasisKind`, from
            `data/rule_basis.json` -- a superset covering every family.

    Raises:
        ValueError: a check has no declared basis in `kinds`, a
            non-convention check carries the `enabled` key at all, or the
            value is not a bool.
    """
    enabled: dict[str, bool] = {}
    for check_id in METADATA:
        row = checks.get(check_id, {})
        if check_id not in kinds:
            raise ValueError(
                f"metadata check {check_id!r} has no declared basis in "
                "data/rule_basis.json"
            )
        if "enabled" not in row:
            enabled[check_id] = True
            continue
        if kinds[check_id] is not BasisKind.CONVENTION:
            raise ValueError(
                f"metadata check {check_id!r} is graded "
                f"{kinds[check_id].value!r}, not 'convention', so it cannot "
                "carry an 'enabled' key: switching it off would hide the "
                "content rather than configure it"
            )
        raw = row["enabled"]
        if not isinstance(raw, bool):
            raise ValueError(
                f"metadata check {check_id!r} has a non-boolean 'enabled' value {raw!r}"
            )
        enabled[check_id] = raw
    return enabled
