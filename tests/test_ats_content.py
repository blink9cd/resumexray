"""`rm_ats`'s content checks: hidden text and hyperlinks.

The measured half of the suite is in `test_ats.py`, the structural traps in
`test_traps.py`; the page builders all three drive are in `ats_pages.py`. The specification's own tests for these checks are
included verbatim, each paired with a sibling driving the same
function to the opposite result; each was deliberately mutated to prove
neither half is vacuous.
"""

from __future__ import annotations

import unittest

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src import rm_ats, rm_hidden_text
from tests.ats_pages import (
    _KEYWORD_ROW,
    _WHITE,
    _chars,
    _link_over,
    _page,
    _page_with_black_text,
    _page_with_link,
    _page_with_white_text,
    _page_without_links,
)

# Determinism convention for Hypothesis: register/load BEFORE any @given test is
# decorated (decoration snapshots the then-current settings), so the in-suite run
# stays reproducible and `--explore` can still re-stamp its own settings object.
# too_slow is suppressed as well: on a cold .hypothesis cache the first draw also
# pays Hypothesis's one-time setup (the unicode tables a text strategy needs, a scan
# of the local modules for constants), which under load outlasts even the limit
# left without a deadline.
settings.register_profile(
    "deterministic",
    derandomize=True,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("deterministic")


class TestHiddenText(unittest.TestCase):
    """The white-on-white keyword block, quoted rather than merely asserted."""

    def test_matching_fill_and_background_is_hidden(self) -> None:
        hidden = rm_hidden_text.find_hidden_text(
            _page_with_white_text(), (1.0, 1.0, 1.0)
        )
        self.assertTrue(hidden)
        self.assertIn("kubernetes", hidden[0].text.lower())

    def test_ordinary_black_text_is_not_reported(self) -> None:
        self.assertEqual(
            rm_hidden_text.find_hidden_text(_page_with_black_text(), (1.0, 1.0, 1.0)),
            [],
        )

    def test_the_quoted_run_carries_its_color_and_length(self) -> None:
        hidden = rm_hidden_text.find_hidden_text(
            _page_with_white_text(), (1.0, 1.0, 1.0)
        )
        self.assertEqual(hidden[0].text, _KEYWORD_ROW)
        self.assertEqual(hidden[0].fill_color, _WHITE)
        # Against the row's own length, not against `hidden[0].text` -- comparing
        # the subject's two outputs to each other would assert nothing.
        self.assertEqual(hidden[0].char_count, len(_KEYWORD_ROW))

    def test_a_near_white_fill_still_counts_as_matching(self) -> None:
        chars = _chars("kubernetes", x0=72.0, y0=700.0, fill=(1.0, 0.995, 1.0))
        self.assertTrue(
            rm_hidden_text.find_hidden_text([_page(chars)], (1.0, 1.0, 1.0))
        )

    def test_a_clearly_different_fill_is_not_hidden(self) -> None:
        # 0.8 gray: the #CCCCCC of a light caption, a 1.6:1 contrast a reader
        # sees. It was 0.9 while the tolerance was 0.02; the measured 0.1
        # (`rm_hidden_text.FILL_MATCH_TOLERANCE`) puts 0.9 exactly AT the line, and
        # the boundary itself is pinned in `test_hidden_text_family.py`.
        chars = _chars("kubernetes", x0=72.0, y0=700.0, fill=(0.8, 0.8, 0.8))
        self.assertEqual(
            rm_hidden_text.find_hidden_text([_page(chars)], (1.0, 1.0, 1.0)), []
        )

    def test_a_character_with_no_reported_color_is_not_hidden(self) -> None:
        chars = _chars("kubernetes", x0=72.0, y0=700.0, fill=None)
        self.assertEqual(
            rm_hidden_text.find_hidden_text([_page(chars)], (1.0, 1.0, 1.0)), []
        )

    def test_a_run_of_hidden_whitespace_alone_is_not_worth_reporting(self) -> None:
        chars = _chars("   ", x0=72.0, y0=700.0, fill=_WHITE)
        self.assertEqual(
            rm_hidden_text.find_hidden_text([_page(chars)], (1.0, 1.0, 1.0)), []
        )

    def test_each_hidden_row_is_reported_separately(self) -> None:
        chars = _chars("kubernetes", x0=72.0, y0=700.0, fill=_WHITE)
        chars.extend(_chars("terraform", x0=72.0, y0=680.0, fill=_WHITE))
        hidden = rm_hidden_text.find_hidden_text([_page(chars)], (1.0, 1.0, 1.0))
        self.assertEqual([entry.text for entry in hidden], ["kubernetes", "terraform"])


class TestLinks(unittest.TestCase):
    """A text-only URL is dead in a PDF someone clicks."""

    def test_url_text_without_an_annotation_is_flagged(self) -> None:
        findings = rm_ats.check_links(
            [_page_without_links()], "see example.com/in/jane"
        )
        self.assertFalse(findings[0].is_real_link)

    def test_visible_text_target_mismatch_is_flagged(self) -> None:
        page = _page_with_link(
            visible="example.com/in/jane", target="https://example.com/tracking?id=1"
        )
        self.assertTrue(rm_ats.check_links([page], "example.com/in/jane")[0].mismatch)

    def test_an_annotated_url_is_a_real_link(self) -> None:
        # The discriminating half of the text-only test: a function hardcoding
        # is_real_link=False would pass that one and fail this.
        page = _page_with_link(
            visible="example.com/in/jane", target="https://example.com/in/jane"
        )
        finding = rm_ats.check_links([page], "example.com/in/jane")[0]
        self.assertTrue(finding.is_real_link)
        self.assertEqual(finding.target, "https://example.com/in/jane")

    def test_a_target_agreeing_with_its_visible_text_is_not_a_mismatch(self) -> None:
        page = _page_with_link(
            visible="example.com/in/jane", target="https://example.com/in/jane"
        )
        self.assertFalse(rm_ats.check_links([page], "example.com/in/jane")[0].mismatch)

    def test_prose_and_an_email_address_yield_no_link_findings(self) -> None:
        # B.S. and a bare address both carry dots; neither is a hyperlink.
        page = _page(_chars("B.S. jordan.example@example.com", x0=72.0, y0=700.0))
        self.assertEqual(rm_ats.check_links([page], "B.S. x@example.com"), [])

    def test_a_url_in_text_with_no_pages_at_all_is_still_reported(self) -> None:
        findings = rm_ats.check_links([], "portfolio: example.com/in/jane")
        self.assertEqual(
            [(f.visible_text, f.is_real_link) for f in findings],
            [("example.com/in/jane", False)],
        )

    def test_a_sentence_full_stop_is_not_part_of_the_url(self) -> None:
        # The path part is greedy, so it swallows the sentence's own full stop;
        # the reported text has to be the URL a reader would copy.
        findings = rm_ats.check_links([], "portfolio: example.com/in/jane.")
        self.assertEqual(findings[0].visible_text, "example.com/in/jane")

    def test_a_url_already_seen_on_a_page_is_not_reported_twice(self) -> None:
        findings = rm_ats.check_links(
            [_page_without_links()], "see example.com/in/jane"
        )
        self.assertEqual(len(findings), 1)

    def test_an_uppercase_url_produces_the_same_finding_as_its_lowercase_twin(
        self,
    ) -> None:
        # Compiled without re.IGNORECASE, _URL let an upper-case résumé
        # hyperlink escape this check ENTIRELY -- not a wrong finding, no
        # finding at all. The sharper consequence of the two, since this is a
        # DIFFERENT command reaching the same shared module.
        lower = rm_ats.check_links([], "Portfolio: www.janedoe.example")
        upper = rm_ats.check_links([], "Portfolio: WWW.JANEDOE.EXAMPLE")
        self.assertEqual(len(lower), 1)
        self.assertEqual(len(upper), 1)
        self.assertEqual(upper[0].visible_text, "WWW.JANEDOE.EXAMPLE")
        self.assertEqual(upper[0].is_real_link, lower[0].is_real_link)


# Plain `st.text()` essentially never emits a URL-shaped run, so the first
# version of the property test below produced ZERO findings across all 100
# examples and its loop body never ran -- unfalsifiable, and passing cleanly.
# These strategies build URL-shaped fragments explicitly and interleave them
# with free text, so a generated row genuinely reaches the checker.
_URL_LIKE = st.builds(
    lambda label, tld, path: f"{label}.{tld}{path}",
    st.from_regex(r"[a-z0-9-]{1,8}", fullmatch=True),
    st.sampled_from(("com", "org", "io")),
    st.sampled_from(("", "/in/jane", "/portfolio", "/a.b", "/x?id=1")),
)
_FUZZ_ROW = st.lists(
    st.one_of(_URL_LIKE, st.text(min_size=1, max_size=12)), min_size=1, max_size=4
).map(" ".join)

#: The target a generated annotation points at. Fixed rather than generated: it
#: agrees with some drawn URLs and not others, so `mismatch` varies without the
#: strategy having to model agreement itself.
_FUZZ_TARGET = "https://example.com/in/jane"

#: What the campaign actually reached, filled in per example and checked once in
#: `tearDownClass`. A property test that never reaches its own loop body is the
#: failure mode this guards; counting is the only way to see it from inside.
_FUZZ_STATS: dict[str, int] = {
    "examples": 0,
    "findings": 0,
    "real_links": 0,
    "mismatches": 0,
}

#: Floors, deliberately well under the measured rate (recorded in the task
#: report) so an ordinary hypothesis or strategy change cannot trip them, while
#: a regression to the zero-findings state fails loudly.
_FUZZ_FLOORS = {
    "examples": 50,
    "findings": 20,
    "real_links": 10,
    "mismatches": 10,
}


class FuzzCheckLinksTest(unittest.TestCase):
    """Property test: link checking never crashes or invents a target."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start the campaign counters at zero, so the floors judge THIS run."""
        _FUZZ_STATS.update(dict.fromkeys(_FUZZ_STATS, 0))

    @classmethod
    def tearDownClass(cls) -> None:
        """Fail if the campaign never reached the branches its invariants describe."""
        short = {
            key: (_FUZZ_STATS[key], floor)
            for key, floor in _FUZZ_FLOORS.items()
            if _FUZZ_STATS[key] < floor
        }
        assert not short, (
            f"link property campaign under its floors (got, floor): {short}"
        )

    @given(_FUZZ_ROW, _FUZZ_ROW, st.booleans())
    def test_fuzz_check_links(
        self, drawn: str, extracted: str, annotated: bool
    ) -> None:
        """A finding is a real link exactly when it has a target, and quotes real text."""
        chars = _chars(drawn, x0=72.0, y0=700.0)
        links = [_link_over(chars, uri=_FUZZ_TARGET)] if annotated else []
        findings = rm_ats.check_links([_page(chars, links=links)], extracted)
        _FUZZ_STATS["examples"] += 1
        _FUZZ_STATS["findings"] += len(findings)
        _FUZZ_STATS["real_links"] += sum(1 for f in findings if f.is_real_link)
        _FUZZ_STATS["mismatches"] += sum(1 for f in findings if f.mismatch)
        for finding in findings:
            self.assertEqual(finding.is_real_link, finding.target is not None)
            # Every quoted run must be a substring of what was actually drawn or
            # extracted -- a mis-sliced span would invent text the resume never
            # carried, which no example-based test over fixed strings would show.
            self.assertTrue(
                finding.visible_text in drawn or finding.visible_text in extracted
            )
            # A mismatch is a statement ABOUT a destination, so it can never be
            # reported where there is no destination to disagree with.
            self.assertFalse(finding.mismatch and finding.target is None)


if __name__ == "__main__":
    unittest.main()
