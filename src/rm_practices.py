"""Best-practice convention checks driven by `data/best_practices.json`.

`check` is a pure function: it takes an already-built `RawParse`, section
spans, and the `best_practices.json` `"checks"` mapping, and never reads a
file itself -- the CLI edge loads `best_practices.json` once and passes its
`"checks"` value in, per this project's "pure stages take their data as
arguments" constraint.

`spans` is a SEPARATE argument from `parsed.sections` deliberately: every
`rm_ingest` path leaves `RawParse.sections` an empty tuple (section
detection is not wired into ingest yet), so a caller must compute spans
itself -- via `rm_sections.recognize` -- and pass them in here.

**Row-per-key contract.** `check` iterates `config`'s own keys, never a
hardcoded check-id list: a config file is the single source of truth for
which checks exist, so adding a check to `best_practices.json` alone is
enough to have it run. Every key in `config` produces exactly one
`AtsFinding` row, always -- a disabled check, an unknown check_id, or a
check that could not run for lack of a required section all still produce a
row whose `outcome` is `DISABLED` or `NOT_MEASURED` (`applicable` derives to
`False` from either); nothing is ever silently dropped, and nothing
not-applicable is ever reported as if it passed (per-check disable is a
first-class behavior, not an afterthought, since "no photo" is normal advice
in one country and wrong in another).

**Severity semantics.** A row's `configured_severity` is the CONFIGURED
severity (`best_practices.json`'s own value, never hardcoded) when `outcome`
is `Outcome.VIOLATED`; a check that ran and found nothing wrong (`outcome`
is `Outcome.CLEAN`) reports `Severity.INFO` regardless of what severity a
violation of it would carry. Read `outcome` BEFORE `configured_severity`:
`Severity.INFO` is not on its own "ran, nothing to report" -- a VIOLATED row
configured at INFO means the opposite, "found and reported, but this
check's convention is deliberately non-gating." Only the pair disambiguates
the four cases a reader sees rendered as PASS/INFO/WARN/FAIL (`status_label`
in `rm_report_ats_checks` is that reader-facing translation): PASS is
`(CLEAN, *)`, INFO is `(VIOLATED, INFO)`, and WARN/FAIL are `(VIOLATED,
WARN/FAIL)`.

**`no_embedded_headshot` counts images; it does not identify them**, and
its finding says so rather than claiming a detection it cannot make --
`_check_no_embedded_headshot` below carries that contract in full, and is
where a reader of this module lands anyway.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from .rm_model import (
    DISABLED_MESSAGE,
    Outcome,
    AtsFinding,
    RawParse,
    SectionSpan,
    Severity,
)
from . import rm_file_checks, rm_role_lines
from .rm_offenders import quote_line, quote_offenders
from .rm_text_shapes import has_email, has_phone


#: What each best-practice check says when the input's format supplies none
#: of the data it reads, keyed by check id. Same `(message, suggestion)`
#: shape as `rm_trap_abstentions.NOT_MEASURED` and
#: `rm_typography_catalog.NOT_MEASURED` on purpose: `rm_trap_rows.
#: apply_applicability` reads all three as one mapping, so a family whose
#: catalog had its own shape would need a special case there.
#:
#: Both suggestions are empty, matching what these two rows carried as
#: inline literals: neither has advice to give beyond the message.
NOT_MEASURED: dict[str, tuple[str, str]] = {
    "page_count": ("Page count could not be measured for this format.", ""),
    "no_embedded_headshot": (
        "This format does not report embedded images, so none were counted.",
        "",
    ),
}


def _severity(cfg: Mapping[str, object]) -> Severity:
    """Read a check's configured severity.

    No default. This used to fall back to `Severity.INFO` on a missing key
    -- the same quiet-disable loophole rule 5 of `rm_check_config.merge`
    closes one layer up, since `counts_as_failure` treats INFO as
    non-gating: a best-practice check whose `severity` key went missing
    would have left `--strict`'s failure set with no error at all. Every
    caller now goes through `rm_ats_pipeline._load_best_practices_checks`,
    which calls `merge` and so guarantees a valid `"severity"` string on
    every row it returns -- the same guarantee `parse_severities` already
    gives traps and typography. A missing key here means that guarantee
    broke upstream, which is a defect in the caller, not a request for INFO.
    """
    raw = cfg.get("severity")
    assert isinstance(raw, str)  # rm_check_config.merge's own shape guarantee
    return Severity(raw)


# --- individual checks -----------------------------------------------------
# Each returns a fully-formed AtsFinding: `configured_severity` is the
# CONFIGURED severity on a genuine violation, Severity.INFO on a clean pass
# -- see the module docstring's "Severity semantics."


def _check_page_count(
    parsed: RawParse,
    spans: Sequence[SectionSpan],
    cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    # `rm_ingest` measures a real page count only on the PDF path
    # (`_ingest_pdf`'s own `len(pages)`); DOCX and plain-text/HTML ingest
    # both set `page_count=1` as an unmeasured placeholder -- `python-docx`
    # exposes no page-count property short of rendering the document (that
    # module's own comment). Reading the placeholder as a measurement here
    # printed "Resume is 1 page(s), within the recommended maximum of 2" for
    # a resume of any real length -- report it as
    # not-applicable instead of asserting a page count nothing measured.
    if parsed.source_format != "pdf":
        message, suggestion = NOT_MEASURED["page_count"]
        return AtsFinding(
            "page_count", severity, message, suggestion, Outcome.NOT_MEASURED
        )
    max_pages = cfg.get("max_pages", 2)
    assert isinstance(max_pages, int)
    page_word = "page" if parsed.page_count == 1 else "pages"
    if parsed.page_count > max_pages:
        return AtsFinding(
            "page_count",
            severity,
            f"Resume is {parsed.page_count} {page_word}; recommended maximum is {max_pages}.",
            "Trim content to fit within the recommended page count.",
            Outcome.VIOLATED,
            observed=float(parsed.page_count),
            threshold=float(max_pages),
            comparison="<=",
        )
    return AtsFinding(
        "page_count",
        Severity.INFO,
        f"Resume is {parsed.page_count} {page_word}, within the recommended maximum of {max_pages}.",
        "",
        Outcome.CLEAN,
        observed=float(parsed.page_count),
        threshold=float(max_pages),
        comparison="<=",
    )


def _contact_text(parsed: RawParse, spans: Sequence[SectionSpan]) -> str:
    span = rm_role_lines.span_for("contact", spans)
    if span is None:
        # Most resumes place contact details in the first few lines with no
        # dedicated heading at all -- fall back to the whole document rather
        # than report a false "missing contact" for that common case.
        return parsed.text
    return "\n".join(rm_role_lines.lines_of(parsed)[span.start : span.end])


def _check_contact_block_complete(
    parsed: RawParse,
    spans: Sequence[SectionSpan],
    cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    text = _contact_text(parsed, spans)
    # `rm_text_shapes` owns both predicates so `rm_ats` cannot answer the
    # same question differently; see that module's docstring.
    email_found = has_email(text)
    phone_found = has_phone(text)
    if email_found and phone_found:
        return AtsFinding(
            "contact_block_complete",
            Severity.INFO,
            "Contact block includes both an email address and a phone number.",
            "",
            Outcome.CLEAN,
        )
    missing = [
        label
        for present, label in (
            (email_found, "an email address"),
            (phone_found, "a phone number"),
        )
        if not present
    ]
    return AtsFinding(
        "contact_block_complete",
        severity,
        f"Contact block is missing {' and '.join(missing)}.",
        "Add complete contact details near the top of the resume.",
        Outcome.VIOLATED,
    )


def _check_dates_on_every_role(
    parsed: RawParse,
    spans: Sequence[SectionSpan],
    cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    span = rm_role_lines.span_for("experience", spans)
    if span is None:
        return AtsFinding(
            "dates_on_every_role",
            severity,
            "No experience section was detected.",
            "",
            Outcome.NOT_MEASURED,
        )
    roles = rm_role_lines.role_lines(parsed, span)
    if not roles:
        return AtsFinding(
            "dates_on_every_role",
            severity,
            "No role entries were detected in the experience section.",
            "",
            Outcome.NOT_MEASURED,
        )
    missing_dates = [role for role in roles if rm_role_lines.max_year(role) is None]
    if missing_dates:
        role_phrase = "role line has" if len(missing_dates) == 1 else "role lines have"
        return AtsFinding(
            "dates_on_every_role",
            severity,
            f"{len(missing_dates)} of {len(roles)} {role_phrase} no visible "
            f"date: {quote_offenders(missing_dates)}.",
            "Add a start/end date to every role.",
            Outcome.VIOLATED,
        )
    return AtsFinding(
        "dates_on_every_role",
        Severity.INFO,
        "Every detected role line carries a date.",
        "",
        Outcome.CLEAN,
    )


def _check_consistent_date_format(
    parsed: RawParse,
    spans: Sequence[SectionSpan],
    cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    examples = rm_role_lines.format_examples(parsed.text)
    if len(examples) > 1:
        named = ", ".join(f"{name} ({quote_line(line)})" for name, line in examples)
        return AtsFinding(
            "consistent_date_format",
            severity,
            f"Multiple date formats are used: {named}.",
            "Use one consistent date format throughout.",
            Outcome.VIOLATED,
        )
    if len(examples) == 0:
        # Regression (structurally identical to _check_reverse_chronological's
        # own len(dated) < 2 branch, one function apart): zero recognized
        # dates is not "checked and found consistent" -- it is "there was
        # nothing to compare". Reporting CLEAN here affirmed a convention
        # this check never examined.
        return AtsFinding(
            "consistent_date_format",
            severity,
            "No dates were recognized to compare for a consistent format.",
            "",
            Outcome.NOT_MEASURED,
        )
    return AtsFinding(
        "consistent_date_format",
        Severity.INFO,
        "Dates use a single consistent format.",
        "",
        Outcome.CLEAN,
    )


def _check_reverse_chronological(
    parsed: RawParse,
    spans: Sequence[SectionSpan],
    cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    span = rm_role_lines.span_for("experience", spans)
    if span is None:
        return AtsFinding(
            "reverse_chronological",
            severity,
            "No experience section was detected.",
            "",
            Outcome.NOT_MEASURED,
        )
    roles = rm_role_lines.role_candidate_lines(parsed, span)
    dated = [
        (role, year)
        for role, year in ((role, rm_role_lines.max_year(role)) for role in roles)
        if year is not None
    ]
    if len(dated) < 2:
        return AtsFinding(
            "reverse_chronological",
            severity,
            "Not enough dated roles to verify chronological order.",
            "",
            Outcome.NOT_MEASURED,
        )
    # The FIRST adjacent pair that breaks the order is the only place the
    # claim is falsifiable, so it is the pair the message names.
    break_at = next(
        (
            index
            for index, ((_, top), (_, bottom)) in enumerate(zip(dated, dated[1:]))
            if bottom > top
        ),
        None,
    )
    if break_at is not None:
        above = quote_line(dated[break_at][0])
        below = quote_line(dated[break_at + 1][0])
        return AtsFinding(
            "reverse_chronological",
            severity,
            "Roles do not appear in reverse-chronological (most-recent-first) "
            f"order: {above} appears above {below}.",
            "List roles from most recent to oldest.",
            Outcome.VIOLATED,
        )
    return AtsFinding(
        "reverse_chronological",
        Severity.INFO,
        "Roles appear in reverse-chronological order.",
        "",
        Outcome.CLEAN,
    )


#: What this check can and cannot tell, said to the reader of every
#: violation rather than only to the reader of the source. `rm_seams`
#: reports a per-page image COUNT and no bounding boxes, so a portrait, a
#: logo and a rule drawn as a raster are indistinguishable here. Disclosing
#: that is the difference between an honest count and a guess dressed as a
#: detection -- the check keeps its `no_embedded_headshot` id, which is an
#: operator-facing config key and a contract, but its PROSE may only claim
#: what was measured.
_ANY_IMAGE_CAVEAT = (
    "This check counts any embedded image and cannot tell a photo "
    "from a logo or a divider."
)

_IMAGE_SUGGESTION = "Avoid embedding photos/images; use plain text."


def _check_no_embedded_headshot(
    parsed: RawParse,
    spans: Sequence[SectionSpan],
    cfg: Mapping[str, object],
    severity: Severity,
) -> AtsFinding:
    """Report embedded raster images, counted -- not inferred from page emptiness.

    Three outcomes, and the middle one is the whole point of the check:

    * `NOT_MEASURED` when the format cannot answer (plain text, and fetched
      text with it). This used to return `CLEAN`, recording a pass for a
      measurement that never happened -- the confusion `Outcome` was
      introduced to end, and worse than silence, because a reader takes a
      pass as evidence.
    * `VIOLATED` when the count is non-zero. An image-only page keeps its
      own, more specific wording: a full-page scan and a corner portrait
      are different problems and the report is worth more for saying which
      it found.
    * `CLEAN` only when a format that CAN count images counted none.

    It read `layout.is_image_only` alone until this fix -- true only for a
    page holding no extractable text -- so a photo beside ordinary text
    reported clean, asserting "No embedded image content was detected."
    Over 350 externally-produced resumes, 68 carried a raster; all 68 were
    called clean.

    **Deliberately leaves `observed`/`threshold` unset**, though the count
    is a number. `rm_report_ats_checks` collapses a MEASURED violation to
    its row plus its SUGGESTION, soundly, because such a message only
    restates OBSERVED/TEST. That does not hold here: half this message is
    the caveat above, which the row cannot carry. Populating those fields
    bought a `1 image / <= 0 image` row and silently cost the disclosure
    in the default text format -- a check NAMED for headshots flagging
    without ever saying it cannot recognize one. This is a presence
    finding whose count is evidence, not a magnitude, and it renders like
    `unrecognized_headings`: no measurement, message as the whole row.
    """
    count = parsed.layout.embedded_image_count
    if count is None:
        message, suggestion = NOT_MEASURED["no_embedded_headshot"]
        return AtsFinding(
            "no_embedded_headshot", severity, message, suggestion, Outcome.NOT_MEASURED
        )
    if parsed.layout.is_image_only:
        return AtsFinding(
            "no_embedded_headshot",
            severity,
            "The page appears to be image content rather than extractable text, "
            "consistent with an embedded photo or a full-page scan.",
            _IMAGE_SUGGESTION,
            Outcome.VIOLATED,
        )
    if count:
        plural = "s were" if count > 1 else " was"
        return AtsFinding(
            "no_embedded_headshot",
            severity,
            f"{count} embedded image{plural} found alongside extractable "
            f"text. {_ANY_IMAGE_CAVEAT}",
            _IMAGE_SUGGESTION,
            Outcome.VIOLATED,
        )
    return AtsFinding(
        "no_embedded_headshot",
        Severity.INFO,
        "No embedded images were found.",
        "",
        Outcome.CLEAN,
    )


_CheckImpl = Callable[
    [RawParse, Sequence[SectionSpan], Mapping[str, object], Severity], AtsFinding
]

_CHECKS: dict[str, _CheckImpl] = {
    "page_count": _check_page_count,
    "contact_block_complete": _check_contact_block_complete,
    "dates_on_every_role": _check_dates_on_every_role,
    "consistent_date_format": _check_consistent_date_format,
    "reverse_chronological": _check_reverse_chronological,
    "no_embedded_headshot": _check_no_embedded_headshot,
    "file_size": rm_file_checks.check_file_size,
    "filename_hygiene": rm_file_checks.check_filename_hygiene,
}


def check(
    parsed: RawParse, spans: Sequence[SectionSpan], config: Mapping[str, object]
) -> list[AtsFinding]:
    """Run every check named in `config` and return one finding row per key.

    See the module docstring for the row-per-key and severity contracts.
    """
    findings: list[AtsFinding] = []
    for check_id, raw_cfg in config.items():
        assert isinstance(raw_cfg, dict)  # best_practices.json's own shape guarantee
        severity = _severity(raw_cfg)
        if check_id not in _CHECKS:
            findings.append(
                AtsFinding(
                    check_id,
                    severity,
                    f"Unknown check id: {check_id!r}.",
                    "",
                    Outcome.NOT_MEASURED,
                )
            )
            continue
        if not raw_cfg.get("enabled", True):
            findings.append(
                AtsFinding(check_id, severity, DISABLED_MESSAGE, "", Outcome.DISABLED)
            )
            continue
        findings.append(_CHECKS[check_id](parsed, spans, raw_cfg, severity))
    return findings
