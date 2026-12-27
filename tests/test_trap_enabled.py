"""A trap may be switched off only where its declared basis is a CONVENTION.

`best_practices.json` and `traps.json` both carry an `enabled` key. The two
were brought level deliberately rather than symmetrically: a best-practice check
encodes a convention a user may legitimately reject, while most traps report a
MECHANICAL fact about the file -- glyphs that do not decode, a page with no
text layer -- and switching one of those off hides a defect rather than
configuring a tool.

**The file is not the right unit for that distinction, which is the whole
design rule.** Every mechanical `ats` check is a trap, but not every trap is
mechanical: `sparse_trailing_page` is graded `convention` in
`data/rule_basis.json`, and its basis note closes with the same sentence
`page_count`'s does -- "treat this as a prompt to check, not a defect". So the
switch follows the declared `kind`, not the filename, which also means a future
trap graded `convention` becomes switchable with no code change.

The consequence worth stating: `data/rule_basis.json` is no longer only
documentation. It is a behavior input, so re-grading a check's `kind` changes
what a user may turn off.
"""

from __future__ import annotations

import json
import unittest
from collections.abc import Mapping

from src import rm_paths, rm_traps
from src.rm_model import AtsFinding, DISABLED_MESSAGE, Severity, counts_as_failure
from src.rm_model_enums import BasisKind
from src.rm_seams import PdfPage
from src.rm_trap_catalog import TRAPS, parse_enabled
from tests.ats_pages import (
    SHIPPED_SEVERITIES,
    UNRESTRICTED,
    UNTAGGED,
    _agreeing_engine_texts,
    _agreeing_stream_texts,
    _chars,
    _page,
    _page_with_black_text,
)

_PAGE_HEIGHT = 792.0

#: The one trap the shipped `rule_basis.json` grades `convention`, and so the
#: only one this rule lets a user switch off today. Named rather than
#: derived: the point of the tests below is that THIS id behaves differently
#: from the mechanical ones, and deriving both sides would assert nothing.
_CONVENTION_TRAP = "sparse_trailing_page"

#: A mechanical trap, for the refusal cases. `broken_font_encoding` is the
#: clearest example of the class -- a document whose glyphs do not decode is
#: unreadable whatever anyone's opinion of it is.
_MECHANICAL_TRAP = "broken_font_encoding"


def _shipped_kinds() -> dict[str, BasisKind]:
    """Every `ats` check's declared basis kind, from the shipped data file.

    Read through the real file rather than hand-built, so these tests fail if
    a re-grading changes which traps may be disabled -- which is exactly the
    coupling this change introduces and the thing most worth noticing.
    """
    payload = json.loads(
        rm_paths.data_file("rule_basis.json").read_text(encoding="utf-8")
    )
    return {
        check_id: BasisKind(basis["kind"])
        for check_id, basis in payload["bases"]["ats"].items()
    }


def _checks(
    overrides: Mapping[str, Mapping[str, object]] | None = None,
) -> dict[str, Mapping[str, object]]:
    """A well-formed `traps.json` `"checks"` mapping, with rows replaced.

    Overrides arrive as one mapping rather than as `**kwargs`: a keyword dict
    is invariant in its value type, so a caller's `{"enabled": False}` would
    not satisfy a `dict[str, object]` parameter without a cast at every site.
    """
    checks: dict[str, Mapping[str, object]] = {
        check_id: {"severity": "warn"} for check_id in TRAPS
    }
    checks.update(overrides or {})
    return checks


def _page_filled_to(fraction: float) -> PdfPage:
    """A page whose glyphs span `fraction` of its height, starting at the top.

    The same construction `test_trailing_page.py` uses, kept local rather than
    imported from that suite: this module needs a page that TRIPS the trailing
    -page trap, and borrowing another suite's private helper would couple two
    files that are otherwise independent.
    """
    top = _PAGE_HEIGHT - 72.0
    bottom = top - fraction * _PAGE_HEIGHT
    return _page(
        _chars("top of the content", x0=72.0, y0=top)
        + _chars("bottom of the content", x0=72.0, y0=bottom)
    )


def _traps(
    pages: list[PdfPage] | None, enabled: dict[str, bool]
) -> dict[str, AtsFinding]:
    """Every trap for `pages` at shipped severities, keyed by check id."""
    return {
        finding.check_id: finding
        for finding in rm_traps.detect_traps(
            pages,
            has_tables=None,
            image_only=False,
            unrecognized_headings=(),
            severities=SHIPPED_SEVERITIES,
            contact_in_header_footer=None,
            stream_texts=_agreeing_stream_texts(pages),
            engine_texts=_agreeing_engine_texts(pages),
            structure=None if pages is None else UNTAGGED,
            enabled=enabled,
            text_box_word_counts=None,
            extraction=None if pages is None else UNRESTRICTED,
            hidden_text=None if pages is None else [],
            mixed_script_tokens=(),
        )
    }


class TestParseEnabled(unittest.TestCase):
    """The pure parse step: a checks mapping plus kinds in, id -> bool out."""

    def test_a_mapping_with_no_enabled_keys_enables_everything(self) -> None:
        # Absent means enabled, matching `rm_practices`' own
        # `raw_cfg.get("enabled", True)`, so a file that never mentions the
        # key behaves exactly as it did before this key existed.
        parsed = parse_enabled(_checks(), _shipped_kinds())
        self.assertEqual(parsed, dict.fromkeys(TRAPS, True))

    def test_a_convention_trap_may_be_switched_off(self) -> None:
        parsed = parse_enabled(
            _checks({_CONVENTION_TRAP: {"severity": "warn", "enabled": False}}),
            _shipped_kinds(),
        )
        self.assertFalse(parsed[_CONVENTION_TRAP])
        # Only the named row changes; the rest stay on.
        self.assertTrue(all(v for k, v in parsed.items() if k != _CONVENTION_TRAP))

    def test_a_convention_trap_may_be_switched_explicitly_on(self) -> None:
        parsed = parse_enabled(
            _checks({_CONVENTION_TRAP: {"severity": "warn", "enabled": True}}),
            _shipped_kinds(),
        )
        self.assertTrue(parsed[_CONVENTION_TRAP])

    def test_a_mechanical_trap_refuses_being_switched_off(self) -> None:
        with self.assertRaises(ValueError) as caught:
            parse_enabled(
                _checks({_MECHANICAL_TRAP: {"severity": "fail", "enabled": False}}),
                _shipped_kinds(),
            )
        self.assertIn(_MECHANICAL_TRAP, str(caught.exception))

    def test_a_mechanical_trap_refuses_the_key_even_set_true(self) -> None:
        # The PRESENCE is refused, not just the `false` value: a file shipping
        # `"enabled": true` on a row that would reject `false` advertises a
        # knob that does not exist, which is worse than having no key at all.
        with self.assertRaises(ValueError) as caught:
            parse_enabled(
                _checks({_MECHANICAL_TRAP: {"severity": "fail", "enabled": True}}),
                _shipped_kinds(),
            )
        self.assertIn(_MECHANICAL_TRAP, str(caught.exception))

    def test_a_non_boolean_enabled_is_refused(self) -> None:
        # JSON has a real boolean, so a string here is a mistake rather than a
        # spelling of one -- and truthiness would read "false" as ON.
        with self.assertRaises(ValueError) as caught:
            parse_enabled(
                _checks({_CONVENTION_TRAP: {"severity": "warn", "enabled": "no"}}),
                _shipped_kinds(),
            )
        self.assertIn(_CONVENTION_TRAP, str(caught.exception))

    def test_a_trap_with_no_declared_basis_is_refused(self) -> None:
        # Mirrors `_stamped_with_basis`' index-don't-`.get` reasoning: a trap
        # whose kind is unknown cannot be judged switchable either way, and
        # guessing would quietly pick one.
        kinds = _shipped_kinds()
        del kinds[_CONVENTION_TRAP]
        with self.assertRaises(ValueError) as caught:
            parse_enabled(_checks(), kinds)
        self.assertIn(_CONVENTION_TRAP, str(caught.exception))


class TestShippedTrapsFile(unittest.TestCase):
    """The file as shipped, which a user's first run parses."""

    def test_the_shipped_file_parses_against_the_shipped_kinds(self) -> None:
        payload = json.loads(
            rm_paths.data_file("traps.json").read_text(encoding="utf-8")
        )
        parsed = parse_enabled(payload["checks"], _shipped_kinds())
        self.assertEqual(set(parsed), set(TRAPS))

    def test_no_trap_ships_disabled(self) -> None:
        # A regression pin, not a restated derivable value: nothing else
        # records that this change was required to alter no default verdict.
        payload = json.loads(
            rm_paths.data_file("traps.json").read_text(encoding="utf-8")
        )
        parsed = parse_enabled(payload["checks"], _shipped_kinds())
        self.assertEqual(parsed, dict.fromkeys(TRAPS, True))


class TestDisabledTrapRow(unittest.TestCase):
    """What a disabled trap actually reports, which is not silence."""

    def test_a_disabled_trap_reports_instead_of_firing(self) -> None:
        # The page pair below TRIPS the trailing-page trap, so this asserts
        # the disable SUPPRESSES A REAL FINDING rather than merely agreeing
        # with a check that had nothing to say.
        pages = [_page_with_black_text()[0], _page_filled_to(0.01)]
        fired = _traps(pages, dict.fromkeys(TRAPS, True))[_CONVENTION_TRAP]
        self.assertTrue(fired.applicable)
        self.assertEqual(fired.configured_severity, Severity.WARN)

        enabled = dict.fromkeys(TRAPS, True) | {_CONVENTION_TRAP: False}
        row = _traps(pages, enabled)[_CONVENTION_TRAP]
        self.assertFalse(row.applicable)
        self.assertEqual(row.message, DISABLED_MESSAGE)

    def test_a_disabled_trap_keeps_its_configured_severity(self) -> None:
        # The same contract `not_measured_row` documents: a row that scored
        # nothing still says what a violation WOULD have scored, so `diff`
        # does not read a config change as a document change.
        enabled = dict.fromkeys(TRAPS, True) | {_CONVENTION_TRAP: False}
        row = _traps([_page_with_black_text()[0]], enabled)[_CONVENTION_TRAP]
        self.assertEqual(row.configured_severity, SHIPPED_SEVERITIES[_CONVENTION_TRAP])

    def test_a_disabled_trap_cannot_fail_a_strict_run(self) -> None:
        # `counts_as_failure` gates on `applicable`, so this holds without a
        # severity coercion -- the bare-severity read is what once made a
        # DISABLED practice check fail the build.
        enabled = dict.fromkeys(TRAPS, True) | {_CONVENTION_TRAP: False}
        pages = [_page_with_black_text()[0], _page_filled_to(0.01)]
        row = _traps(pages, enabled)[_CONVENTION_TRAP]
        self.assertFalse(counts_as_failure(row))

    def test_every_trap_still_emits_exactly_one_row(self) -> None:
        # The invariant a disable must not break: the report
        # still shows the check exists and says why it has no verdict.
        enabled = dict.fromkeys(TRAPS, True) | {_CONVENTION_TRAP: False}
        rows = _traps([_page_with_black_text()[0]], enabled)
        self.assertEqual(set(rows), set(TRAPS))

    def test_disabling_one_trap_leaves_the_others_measuring(self) -> None:
        pages = [_page_with_black_text()[0], _page_filled_to(0.01)]
        enabled = dict.fromkeys(TRAPS, True) | {_CONVENTION_TRAP: False}
        rows = _traps(pages, enabled)
        self.assertTrue(rows["multi_column"].applicable)
        self.assertTrue(rows["unrecognized_headings"].applicable)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
