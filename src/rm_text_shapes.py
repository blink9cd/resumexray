"""Recognizing contact-shaped and URL-shaped runs in extracted résumé text.

The MECHANISM half of the same policy/mechanism seam `rm_geometry` sits on
for page geometry: this module knows what an email address, a phone number
and a URL look like as text, and nothing about findings, thresholds or
report wording. `rm_ats` (structural ATS traps) and `rm_practices`
(best-practice conventions) both import it.

**One predicate, not two.** Both modules previously carried their own
`_EMAIL` regex and their own phone test, and the two disagreed: given a row
reading "Analyst 2021-2026 | Manager 2019-2020", one said a phone number was
present and the other said it was not. Two answers to one question, ten
lines apart in a single composed report, is the defect this module exists to
make unrepresentable -- so the predicates live here once and are imported,
never restated.

Pure stage: every function takes its data as an argument
and opens nothing.
"""

from __future__ import annotations

import re

# A URL-shaped run: STRUCTURALLY a URL, not merely dotted-and-lettered --
# Narrowed deliberately: the bare `label.TLD` form (no scheme, no `www.`, no
# path) proved destructive over whole-document prose rather than merely over
# link text: "Built the Node.js service", "Shipped an ASP.NET
# api" and "Reduced cost.Improved quality" (two glued sentences with no space
# after the period) all
# matched, silently deleting a real technology name or splicing two
# sentences into a false compound. The forward cost was worse: a résumé
# and a job posting both naming "Node.js" would BOTH lose the token in
# keyword extraction, reporting the requirement uncovered with no evidence
# available to show why -- a false negative invisible to every gate.
#
# The fix requires AT LEAST ONE explicit structural marker -- a scheme, a
# `www.` prefix, or a `/path` -- rather than gating the bare `label.TLD`
# form behind a known-TLD allowlist. A TLD list was rejected: `.net` (as in
# "ASP.NET") is itself a real, live gTLD, so an allowlist permissive enough
# to be useful still misfires on this exact motivating case -- one example
# is enough to reject the approach. (An earlier version of this comment
# also claimed ".js" was Japan's ccTLD, to extend the same argument to
# "Node.js"; that was wrong on two counts -- Japan's ccTLD is ".jp", and no
# ISO 3166-1 country code "JS" exists at all -- corrected here rather than
# left standing on a fact that does not hold; ".net" alone already carries
# the argument.) A TLD allowlist would also need ongoing upkeep as new TLDs
# are registered, which this project has already rejected once for the
# same reason (a hand-curated list "would need sustained upkeep"). A structural-marker
# gate needs no list and does not misfire on either motivating case, at a
# real, accepted cost: a bare, pathless mention of a real domain ("Contact
# via example.com") is not treated as a URL either -- but that shape only
# ever produced junk compound tokens no skill term could match, so losing it
# costs nothing. The lookbehind and
# lookahead keep an email address out of it -- `jordan.example@example.com`
# matches nowhere, because every candidate start is preceded by a word
# character, a dot or an `@`.
#
# re.IGNORECASE: schemes and hosts are case-insensitive by RFC (RFC 3986).
# Without the flag, the literal "https"/"www" substrings and lookaround `\w`
# classes are in practice lowercase-only outside the already-case-covering
# `[A-Za-z...]` character classes -- so "WWW.EXAMPLE.COM" or
# "HTTPS://EXAMPLE.COM" match nowhere,
# silently letting an upper/mixed-case contact line's URL fragments back
# into `count_terms`, AND (the sharper miss, since it is a different,
# already-shipped command) letting an upper-case résumé hyperlink escape
# `rm_ats.check_links`'s coverage entirely -- not a wrong finding, no
# finding. Matches the existing convention this file already uses for
# `_PHONE_CANDIDATE` below. Character classes that already spell out both
# cases (`[A-Za-z0-9-]`, `[A-Za-z]`) are unaffected by the flag; it changes
# only the pattern's case-sensitive LITERALS ("https", "www"), never which
# alternative (structural-marker vs. bare-plus-path) a candidate must
# satisfy -- so this cannot resurrect the bare `label.TLD` match the
# narrowing above removed (proven, not merely reasoned: see `tests/test_text_shapes.py`'s
# `TestUrlSpansAreCaseInsensitive.test_narrowing_survives_case_
# insensitivity`).
_URL = re.compile(
    r"(?<![\w@.])"
    r"(?:"
    r"(?:https?://|www\.)(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?:/[^\s]*)?"
    r"|"
    r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}/[^\s]*"
    r")"
    r"(?![@\w])",
    re.IGNORECASE,
)
_URL_TRAILING_PUNCTUATION = ".,;:!?)]}>"
_URL_PREFIX = re.compile(r"^(?:https?://)?(?:www\.)?")

#: What may follow the visible URL inside its own target before the target
#: stops being the same resource: a path, a query or a fragment. Anything
#: else -- another label character, another dotted label -- means the target
#: EXTENDS the visible text rather than continuing beneath it.
_URL_PATH_BOUNDARY = ("/", "?", "#")

# Negative lookbehind prevents quadratic backtracking across long non-email word runs.
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

#: A phone-shaped run of digits and dialing punctuation, PLUS an optional
#: "x<digits>" extension suffix ("555-1234 x5678"). A single space or tab
#: may sit BETWEEN groups ("+1 (555) 010-0100"), and a newline never may
#: (kept below the line-by-line boundary `rm_practices` and `rm_ats` both
#: rely on). This is deliberately permissive -- it also matches two glued
#: career-date ranges ("2021-2026 2019-2020", or, with no separator at all,
#: "2021-20262019-2020") -- because `_looks_like_concatenated_dates` below
#: is what actually rejects those, not this pattern.
_PHONE_CANDIDATE = re.compile(
    r"\+?\d[\d().\-]*(?:[ \t][\d().\-]+)*(?:[ \t]*x[ \t]*\d+)?", re.IGNORECASE
)

#: Digits needed before a run reads as a phone number rather than a date
#: range -- a career range ("2021-2026") carries eight, every real phone
#: number ten. The character-class candidate above cannot tell the two apart
#: on its own (a date range uses the same alphabet); the digit count can.
_MIN_PHONE_DIGITS = 10

#: A digit group must be exactly this long to be considered for the
#: year-shaped test below. Shorter or longer groups (an area code "202", a
#: run-together subscriber block "0100147") are never calendar years and
#: are never rejected on that basis, whatever their value.
_YEAR_DIGIT_LENGTH = 4

#: The calendar-year window a resume's own career dates plausibly fall in --
#: the ONE thing this rejection exists to catch. Bounded, not "any 4-digit
#: group": a UK area code ("7946") or subscriber block ("0958") is also
#: four digits but is not shaped like a career date, and rejecting on length
#: alone made "020 7946 0958" -- a real phone number -- read as two glued
#: years.
_YEAR_LOWER_BOUND = 1900
_YEAR_UPPER_BOUND = 2100

#: A whitespace-separated year or year range (`2022 - 2026`, `2021-2026`, `2024`)
#: sitting immediately before or after a phone number on the same row.
_TRAILING_DATE_TOKEN = re.compile(
    r"[ \t]+(?:19|20)\d{2}(?:[ \t]*[-–—][ \t]*(?:19|20)\d{2})*$"
)
_LEADING_DATE_TOKEN = re.compile(
    r"^(?:19|20)\d{2}(?:[ \t]*[-–—][ \t]*(?:19|20)\d{2})*[ \t]+"
)


def _is_year_shaped(digit_group: str) -> bool:
    """True when `digit_group` reads as a calendar year, not a phone digit group.

    Both the length AND the value must match -- length alone cannot tell
    "2021" (a year) from "7946" (a UK area code): both are four digits, but
    only one falls in `_YEAR_LOWER_BOUND`..`_YEAR_UPPER_BOUND`.
    """
    return (
        len(digit_group) == _YEAR_DIGIT_LENGTH
        and _YEAR_LOWER_BOUND <= int(digit_group) <= _YEAR_UPPER_BOUND
    )


def _looks_like_concatenated_dates(candidate: str) -> bool:
    """True when `candidate` is shaped like two or more glued-together years.

    A token-boundary rule, not a whitespace rule: a multi-column page's
    flattened row can place two career date ranges side by side with no
    separator ("2021-20262019-2020") or a single space ("2021-2026 2019-2020"),
    and three bare years ("2021 2022 2023") share the same shape. Splitting
    the candidate into its digit groups and counting how many are YEAR-SHAPED
    (`_is_year_shaped`, not merely 4+ digits long) catches all three without
    caring what character, if any, sits between them, and without also
    rejecting a real phone number whose own groups happen to be four digits
    long.
    """
    groups = re.findall(r"\d+", candidate)
    year_shaped_groups = sum(1 for group in groups if _is_year_shaped(group))
    return year_shaped_groups >= 2


#: Scheme-less host suffixes / hosts that denote programming ecosystems rather
#: than web URLs when written with a slash (`Node.js/Express`, `ASP.NET/Core`).
_NON_URL_SCHEMELESS_TLDS = frozenset({"js"})
_NON_URL_SCHEMELESS_HOSTS = frozenset({"asp.net"})


def _is_tech_stack_slash_pair(candidate: str) -> bool:
    """True when a scheme-less `host/path` match is a tech pair like `Node.js/Express`."""
    lowered = candidate.casefold()
    if lowered.startswith(("http://", "https://", "www.")):
        return False
    host = lowered.partition("/")[0]
    if host in _NON_URL_SCHEMELESS_HOSTS:
        return True
    tld = host.rsplit(".", 1)[-1]
    return tld in _NON_URL_SCHEMELESS_TLDS


def url_spans(text: str) -> list[tuple[int, int]]:
    """Every URL-shaped span in `text`, with trailing sentence punctuation trimmed."""
    spans: list[tuple[int, int]] = []
    for match in _URL.finditer(text):
        start, end = match.span()
        # Terminates without a bound check: the pattern's mandatory `[A-Za-z]{2,}`
        # TLD sits before the optional path, so the scan always meets a letter
        # inside the match itself and `end` never reaches `start`.
        while text[end - 1] in _URL_TRAILING_PUNCTUATION:
            end -= 1
        if _is_tech_stack_slash_pair(text[start:end]):
            continue
        spans.append((start, end))
    return spans


def _normalize_url(text: str) -> str:
    """Fold a URL to the form two are compared in: no scheme, no `www.`, no slash."""
    return _URL_PREFIX.sub("", text.strip().casefold()).rstrip("/")


def is_mismatch(visible: str, target: str) -> bool:
    """True when a link's destination does not begin with the URL the reader sees.

    A prefix test rather than equality, so visible text that truncates its own
    destination ("example.com" pointing at "example.com/in/jane") reads as
    honest; a different host, or a tracking path bolted on, is not a prefix and
    is reported.

    The prefix must end on a real path/query/fragment boundary, though. A bare
    `startswith` also accepts a target that EXTENDS the visible label itself --
    "example.com" pointing at "example.com.attacker.example/steal", or
    "example.com/in/jane" pointing at "example.com/in/janedoe-tracking" -- which
    is a false negative in the one direction this check exists to catch.
    """
    normalized_visible = _normalize_url(visible)
    normalized_target = _normalize_url(target)
    if normalized_target == normalized_visible:
        return False
    if not normalized_target.startswith(normalized_visible):
        return True
    # Not equal and a prefix, so the target is strictly longer: indexing the
    # character just past the visible text is always in range.
    return normalized_target[len(normalized_visible)] not in _URL_PATH_BOUNDARY


def has_email(text: str) -> bool:
    """True when `text` carries something shaped like an email address."""
    return bool(_EMAIL.search(text))


def email_spans(text: str) -> list[tuple[int, int]]:
    """Every email-shaped span in `text`, in order.

    The span-returning sibling of `has_email` (`url_spans` is `has_email`'s
    own sibling for URLs) -- locates WHERE an email sits so callers can
    remove it from a token stream, not merely whether one is present.
    """
    return [match.span() for match in _EMAIL.finditer(text)]


def _is_phone_shaped(candidate: str) -> bool:
    """True when `candidate` reads as a phone number rather than glued-together dates."""
    if _looks_like_concatenated_dates(candidate):
        return False
    return sum(character.isdigit() for character in candidate) >= _MIN_PHONE_DIGITS


def _trim_adjacent_dates(candidate: str, start: int, end: int) -> tuple[str, int, int]:
    """Trim whitespace-separated leading/trailing date tokens when glued to a phone."""
    while _looks_like_concatenated_dates(candidate):
        trailing = _TRAILING_DATE_TOKEN.search(candidate)
        if trailing is not None:
            candidate = candidate[: trailing.start()]
            end = start + len(candidate)
            continue
        leading = _LEADING_DATE_TOKEN.match(candidate)
        if leading is not None:
            candidate = candidate[leading.end() :]
            start += leading.end()
            continue
        break
    return candidate, start, end


def phone_spans(text: str) -> list[tuple[int, int]]:
    """Every phone-shaped span in `text` (see `has_phone` for what qualifies), in order."""
    spans: list[tuple[int, int]] = []
    for match in _PHONE_CANDIDATE.finditer(text):
        candidate, start, end = _trim_adjacent_dates(
            match.group(0), match.start(), match.end()
        )
        if _is_phone_shaped(candidate):
            spans.append((start, end))
    return spans


def has_phone(text: str) -> bool:
    """True when `text` carries a candidate run holding enough digits for a phone number.

    See `_PHONE_CANDIDATE`, `_MIN_PHONE_DIGITS` and
    `_looks_like_concatenated_dates` for why neither the character class nor
    the raw digit count can decide this alone. Defined in terms of
    `phone_spans` rather than its own scan, so the two can never disagree
    about which candidates qualify.
    """
    return bool(phone_spans(text))


#: The fifty state postal codes plus DC. A CLOSED, stable reference set --
#: not a gazetteer, and deliberately not one: a list of CITY names would
#: strip `Washington` out of "University of Mary Washington" and `Jackson`
#: out of a surname, because an institution named after a place is not a
#: place. What distinguishes a location is its SHAPE, and the postal code
#: is the part of that shape nothing else wears.
_POSTAL_CODES = frozenset(
    """AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN
    MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA
    WV WI WY DC""".split()
)

#: A "City, ST" run, optionally with the comma that attaches it to whatever
#: it follows. The city is one to three capitalized words, which covers
#: "Arlington", "San Antonio" and "Salt Lake City" without reaching back
#: over a whole sentence; the postal code is validated against
#: `_POSTAL_CODES` afterwards, since the pattern alone would accept any two
#: capitals ("Reverse Engineering, VP").
#:
#: Upper case on the code is load-bearing: "as", "at", "of" and "in" are
#: two letters too, and a case-insensitive rule turns the end of an
#: ordinary sentence into a phantom location.
_LOCATION = re.compile(
    r",?\s*(?:[A-Z][A-Za-z.'-]+\s+){0,2}[A-Z][A-Za-z.'-]+,\s*([A-Z]{2})\b"
)


def location_spans(text: str) -> list[tuple[int, int]]:
    """Every "City, ST" suffix in `text`, left to right.

    Résumés write a location after an employer and after a school
    ("Raytheon, Arlington, VA"), and those tokens then compete for room in
    the frequency report against actual vocabulary -- measured on a real
    résumé, three of the top twenty-five terms were a city, a state code
    and a place that was also an employer's town.

    Removed through the same seam as a contact run, which also breaks the
    segment there, so stripping one cannot leave the words on either side
    falsely adjacent.

    **Not folded into `contact_spans`.** That function defines
    `has_contact_shape`, which the ATS contact-block check is built on; a
    location is not contact detail, and adding one there would make a
    résumé with a city but no email look like it had contact details.
    """
    return [
        match.span()
        for match in _LOCATION.finditer(text)
        if match.group(1) in _POSTAL_CODES
    ]


def _merge_spans(spans: set[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sort `spans` left to right, fusing any that overlap or touch.

    Shared by `contact_spans` and `frequency_excluded_spans`: two
    independently-correct span lists can still overlap, and a caller slicing
    text on un-merged ranges either slices wrong or removes content twice.
    """
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            prev_start, prev_end = merged[-1]
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def frequency_excluded_spans(text: str) -> list[tuple[int, int]]:
    """Every non-vocabulary span (contact shapes and location suffixes), merged.

    The union of the contact shapes and the location suffixes, merged. One
    function so the frequency path has a single answer to "what is not
    vocabulary", rather than each caller remembering to ask both.
    """
    return _merge_spans({*contact_spans(text), *location_spans(text)})


def contact_spans(text: str) -> list[tuple[int, int]]:
    """Every email/URL/phone-shaped span in `text`, merged and sorted left to right.

    The span-returning sibling of `has_contact_shape`, for callers that need
    to REMOVE contact-shaped runs from running text rather than merely ask
    whether one is present. Overlapping
    or touching spans from different detectors are merged into one -- a
    genuine case, not merely a defensive guard: an email's leading digit
    run (`"5550100100@example.com"`) is independently phone-shaped on its
    own (`_PHONE_CANDIDATE` needs no `@` to match), so `email_spans` and
    `phone_spans` can return two spans sharing the same start. Un-merged, a
    caller slicing text on these spans would receive two overlapping
    ranges and either slice wrong or double-remove content.
    """
    return _merge_spans({*email_spans(text), *url_spans(text), *phone_spans(text)})


def has_contact_shape(text: str) -> bool:
    """True when `text` carries an email address, a URL, or a phone-shaped run.

    Defined in terms of `contact_spans` rather than its own three-way `or`,
    so the predicate and the span list can never disagree about what counts.
    """
    return bool(contact_spans(text))
