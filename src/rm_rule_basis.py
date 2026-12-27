"""`data/rule_basis.json` -- every subcommand's declared provenance, in one loader.

Each report states, per row, WHY that row is a finding: a measured parser
behavior, a convention, or a heuristic. Those declarations all live in one
shipped file, keyed first by subcommand and then by check or section id.

**Its own module so provenance loading lives in one place.** Parameterizing
the subcommand key in `payload["bases"]` avoids duplicating `_load_rule_bases`
across callers and gives `check_kinds` a home that is not coupled to
`rm_ats_pipeline`, so config validation (`rm_check_config.validate_overrides`)
can read the declared bases without depending on the report builder.

**Deliberately not cached.** The obvious `functools.lru_cache` would collapse
the repeated reads a single report performs, and it would also serve a stale
success to `tests/test_data_file_errors.py`, which removes this very file to
prove a missing data file is reported by name. The file is small, the reads
are few, and a cache that breaks a test's ability to simulate absence buys
less than it costs.
"""

from __future__ import annotations

import json

from . import rm_data_files
from .rm_model_enums import BasisKind

#: The `ats` bases are the only ones keyed by CHECK id rather than by report
#: section, which is what makes `check_kinds` meaningful for that key alone.
ATS = "ats"

#: Canonical rendering order for formats, used wherever a format set is
#: turned into something a person or a JSON consumer reads. Both
#: `rm_ats_stamps` (stamping `applies_to`) and `rm_report_ats_groups`
#: (ordering the groups) need it, and a second copy of an ORDER is a second
#: thing to reorder. `html` is deliberately absent: `rm_ingest._ingest_plain`
#: builds an identical `RawParse` for it and for `text`, so the two share one
#: measurement capability, aliased at `capability_class` rather than doubled
#: into every row of the data file.
FORMAT_ORDER = ("pdf", "docx", "text")

#: The `source_format` values a check can declare -- the same three, DERIVED
#: from the order rather than spelled a second time, so a fourth format
#: cannot be added to one and forgotten in the other. The set and the order
#: were separate literals until a review counted three hand-written copies of
#: this fact; deriving eliminates this one outright, and
#: `tests/test_report_ats_groups.py` gates the third
#: (`rm_report_ats_groups._FORMAT_NOUNS`, which cannot be derived because a
#: format's English NAME is not its key).
FORMATS = frozenset(FORMAT_ORDER)

#: `source_format` values measured under another format's capability class.
_FORMAT_ALIASES = {"html": "text"}


def capability_class(source_format: str) -> str:
    """The roster key a `RawParse.source_format` is measured under.

    `html` maps to `text` (see `FORMATS`); every other value is its own key.
    An unknown value passes through unchanged and simply matches no check,
    which reports every check as unmeasurable rather than inventing verdicts
    for a format nothing has taught this tool to read.
    """
    return _FORMAT_ALIASES.get(source_format, source_format)


def check_formats() -> dict[str, frozenset[str]]:
    """Every `ats` check's declared measurable formats.

    Read from the same file and the same table as `check_kinds`, and
    validated here rather than at the call site: a check declaring no
    formats, or one outside `FORMATS`, would silently become unmeasurable
    on every input, which reads in the report exactly like a format
    limitation and is not one.

    Raises:
        rm_data_files.DataFileError: the file is missing or unparseable, or
            a check declares an empty or unknown format set.
    """
    with rm_data_files.reading("rule_basis.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        declared = {
            check_id: frozenset(basis["formats"])
            for check_id, basis in payload["bases"][ATS].items()
        }
        for check_id, formats in declared.items():
            if not formats or not formats <= FORMATS:
                # A ValueError, not a KeyError: this is a bad VALUE in an
                # existing row, not a missing key -- `_DATA_FAILURES` maps
                # both to the same `DataFileError`, so the distinction
                # changes nothing a caller sees, only what a debugger would.
                raise ValueError(
                    f"{check_id} declares formats {sorted(formats)}; "
                    f"expected a non-empty subset of {sorted(FORMATS)}"
                )
        return declared


def rule_bases(subcommand: str) -> dict[str, tuple[BasisKind, str]]:
    """Load `subcommand`'s declared provenance from `data/rule_basis.json`.

    Args:
        subcommand: a key of the file's `"bases"` table -- `"ats"`,
            `"match"`, `"profile"` or `"quality"`.

    Returns:
        One `(kind, note)` pair per check id (`ats`) or report section id
        (every other subcommand).

    Raises:
        rm_data_files.DataFileError: the file is missing, unparseable, or
            does not declare `subcommand` -- `rm_data_files.reading` maps
            every failure inside the block, this `KeyError` included.
    """
    with rm_data_files.reading("rule_basis.json") as path:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return {
            row_id: (BasisKind(basis["kind"]), basis["note"])
            for row_id, basis in payload["bases"][subcommand].items()
        }


def check_kinds() -> dict[str, BasisKind]:
    """Every `ats` check's declared `BasisKind`, dropping the prose note.

    The note is what a report renders; the KIND is what configuration turns
    on (`rm_check_config`'s rules 4 and 5 both read it), so the two consumers
    want different halves of the same row.
    """
    return {check_id: kind for check_id, (kind, _) in rule_bases(ATS).items()}
