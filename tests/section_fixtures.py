"""The small canonical alias mapping the `rm_sections` suites share.

A non-`test_`-prefixed helper module, following this directory's own
convention for shared test material (`ats_pages`, `host_isolation`): the
discovery loader imports those as `tests.<name>`, while a `test_`-prefixed
module is collected as a suite in its own right.

**It lives here rather than on a TestCase because two suites need it.** The
example suite and the property campaign were one file until it crossed the
line cap; importing the class across that split would bind a `TestCase` into
the importing module and unittest would then collect and run that suite a
second time, under the wrong file's name. Data has no such problem.

Deliberately tiny and hand-written rather than loaded from
`data/sections.json`: these suites test the MATCHING, and a fixed three-entry
mapping keeps a failure attributable to the code rather than to a data-file
edit. The suites that do test the shipped vocabulary read the real file.
"""

from __future__ import annotations

#: Three sections with a creative alias apiece -- enough for a compound, a
#: qualifier and a multi-span document, and small enough to read at a glance.
CANONICAL: dict[str, list[str]] = {
    "experience": ["experience", "where i've worked"],
    "education": ["education"],
    "skills": ["skills", "toolkit"],
}
