"""The `recognize` property campaign -- spans never overlap, for arbitrary input.

Split out of `tests/test_sections.py` when it crossed the repo-wide 500-line
cap. The seam is the one the suite already had: every
other test there states an EXAMPLE, while this file states an INVARIANT and
generates its own inputs. The campaign also carries the machinery no example
needs -- a strategy, reached-the-branch counters and their floors.

The fuzz harness requires the exact name `test_fuzz_<target>` for a
`# fuzz-target`-marked function; it searches the folder, so the method keeps
its name and moving the file does not hide it.
"""

from __future__ import annotations

import unittest

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src import rm_sections
from src.rm_model import SpanOrigin

from tests.section_fixtures import CANONICAL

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

# Measured: plain st.text() essentially never emits
# one of the ~5 fixed alias strings verbatim, so the reviewer measured ZERO
# spans across 200 examples under this suite's own derandomize=True profile
# -- the loop body the invariant lives in never ran beyond an empty list.
# Mixing real alias text into the generated lines is what lets multi-span
# (and therefore overlap-checking) examples appear at all; see the task
# report for the measured before/after fraction of examples reaching >=2
# spans.
_ALIAS_POOL: list[str] = [alias for aliases in CANONICAL.values() for alias in aliases]
_FUZZ_LINE = st.one_of(st.text(min_size=1, max_size=40), st.sampled_from(_ALIAS_POOL))


@st.composite
def _lines_and_leads(draw: st.DrawFn) -> tuple[list[str], list[str | None]]:
    """Lines plus a `leads` array that is USUALLY aligned to them, sometimes not.

    Both lengths are generated on purpose. An always-aligned array would never
    reach `_aligned_leads`' abstention branch, and an always-misaligned one
    would never reach the matching branch -- the same "did the loop body
    actually run" failure the campaign floors below exist to catch, one level
    down. The alias pool is reused for the lead values so a lead genuinely
    names a section often enough to bound spans.
    """
    lines = draw(st.lists(_FUZZ_LINE, min_size=0, max_size=60))
    size = draw(st.sampled_from([len(lines), max(0, len(lines) - 1)]))
    leads = draw(
        st.lists(st.one_of(st.none(), _FUZZ_LINE), min_size=size, max_size=size)
    )
    return lines, leads


#: What the campaign actually reached, filled in per example and checked once
#: in `tearDownClass` -- mirrors `FuzzCheckLinksTest` in `tests/
#: test_ats_content.py`. A property test whose loop body never runs (the
#: measurement above this class) is exactly the failure mode this
#: guards against: `test_fuzz_recognize` had no reached-the-branch floor, so
#: nothing proved its multi-span `zip(spans, spans[1:])` body ever executed.
_FUZZ_STATS: dict[str, int] = {
    "examples": 0,
    "spans": 0,
    "pairs_checked": 0,
    "lead_spans": 0,
}

#: Floors, deliberately well under the measured rate (100 examples, 308
#: spans, 216 pairs checked and 45 lead-named spans under this suite's own
#: derandomize=True profile) so an ordinary hypothesis or strategy change
#: cannot trip them, while a regression to the zero-spans state fails loudly.
#:
#: `lead_spans` joined them when geometry became a second route to a boundary.
#: Without it the campaign could generate `leads` arrays for a hundred
#: examples, never have one NAME a section, and still report a clean pass --
#: the new dimension exercised in form and not in substance, which is the
#: same vacuous-loop failure the counters already existed to catch.
_FUZZ_FLOORS = {
    "examples": 50,
    "spans": 100,
    "pairs_checked": 50,
    "lead_spans": 15,
}


class FuzzRecognizeTest(unittest.TestCase):
    """Property test: section spans never overlap."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start the campaign counters at zero, so the floors judge THIS run."""
        _FUZZ_STATS.update(dict.fromkeys(_FUZZ_STATS, 0))

    @classmethod
    def tearDownClass(cls) -> None:
        """Fail if the campaign never reached the branches its invariant describes."""
        short = {
            key: (_FUZZ_STATS[key], floor)
            for key, floor in _FUZZ_FLOORS.items()
            if _FUZZ_STATS[key] < floor
        }
        assert not short, (
            f"section-span property campaign under its floors (got, floor): {short}"
        )

    # The fuzz harness requires the EXACT name `test_fuzz_<target>` for a
    # `# fuzz-target`-marked `recognize` -- i.e. `test_fuzz_recognize` -- so the
    # method is named that rather than a more descriptive name like
    # `test_fuzz_spans_never_overlap`; the docstring
    # below carries the specification's own invariant text verbatim.
    @given(_lines_and_leads())
    def test_fuzz_recognize(self, example: tuple[list[str], list[str | None]]) -> None:
        """Invariant from the design contract: section spans never overlap.

        Extended with `origin`: a span's stated route in must agree with
        whether it carries a name, for arbitrary text. `SectionSpan` refuses
        the disagreeing pair at construction, so this campaign also proves
        `recognize` never tries to build one -- a raised `ValueError` here
        would surface as an error rather than as a quiet mislabel.

        Extended again with `leads`: geometry is a second, independent way for
        a line to become a boundary, so the contiguity invariant has to hold
        over arbitrary geometry as well as arbitrary text. A new input
        dimension that is never fuzzed is an invariant nobody has proven.
        """
        lines, leads = example
        spans = rm_sections.recognize(lines, CANONICAL, leads=leads)
        _FUZZ_STATS["examples"] += 1
        _FUZZ_STATS["spans"] += len(spans)
        # A span whose NAME is not the line it starts on was named by its
        # lead -- the new route. Counted so the floors can prove it ran.
        _FUZZ_STATS["lead_spans"] += sum(
            1 for span in spans if span.name != lines[span.start]
        )
        pairs = list(zip(spans, spans[1:]))
        _FUZZ_STATS["pairs_checked"] += len(pairs)
        for earlier, later in pairs:
            self.assertLessEqual(earlier.end, later.start)
        for span in spans:
            self.assertEqual(
                span.origin is SpanOrigin.ALIAS,
                bool(span.canonical),
                f"{span.name!r} claims {span.origin} while naming {span.canonical!r}",
            )
            # Every span must still start on a real line, whichever route
            # named it: `name` may now differ from that line's text.
            self.assertLess(span.start, len(lines))
