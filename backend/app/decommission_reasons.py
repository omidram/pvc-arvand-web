"""Decommission reason titles.

Assembly Data stores free workshop notes in ``elements.decommission_reason`` (Excel «توضیحات»,
bubble-test minutes, repair remarks ...). Only short titles belong in the combo; a note is mapped
to its title when it clearly names one, otherwise it is not offered as a choice.
"""

from __future__ import annotations

import re

TITLES = [
    "High Voltage",
    "Low Voltage",
    "Bubble Test",
    "Body Leakage",
    "Element Leakage",
    "Coating Problem",
    "Unknown Reason",
]

# (title, patterns) - first match wins; matched on lower-case text with spaces and ZWNJ removed.
_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Low Voltage", ("lowvoltage", "voltagelow", "ولتاژپایین", "ولتازپایین", "ولتاژکم")),
    ("High Voltage", ("highvoltage", "voltagehigh", "ولتاژبالا", "ولتازبالا", "ولتاجبالا")),
    ("Element Leakage", ("elementleak", "نشتیالمان", "نشتیالمنت")),
    ("Body Leakage", ("bodyleak", "نشتیبدنه", "نشتیبدنۀ")),
    ("Bubble Test", ("bubbletest", "بابلتست", "بابل")),
    ("Coating Problem", ("coatingproblem", "مشکلپوشش", "ریکوت", "recoat")),
    ("Unknown Reason", ("unknownreason", "نامشخص")),
]

_MAX_TITLE = 40


def _squash(text: str | None) -> str:
    raw = (text or "").replace("\u200c", "").replace("ي", "ی").replace("ك", "ک")
    return re.sub(r"[\s_\-]+", "", raw).lower()


def official_reason(text: str | None) -> str:
    """Canonical title a stored value stands for, or '' when it names none."""
    squashed = _squash(text)
    if not squashed:
        return ""
    for title in TITLES:
        if squashed == _squash(title):
            return title
    if len(squashed) > 60:
        return ""
    for title, needles in _RULES:
        if any(needle in squashed for needle in needles):
            return title
    return ""


def keep_custom_title(text: str | None) -> bool:
    """A plant-defined short title (not a note with minutes, quotes, dates or sentences)."""
    clean = " ".join((text or "").split())
    if not clean or len(clean) > _MAX_TITLE:
        return False
    if re.search(r"[\d\"'.،:/()]", clean):
        return False
    return len(clean.split()) <= 4
