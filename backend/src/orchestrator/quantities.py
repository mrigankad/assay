"""
Read figures the way a person does, so "1.5 million" and "1,500,000" are the same
and "3 million" and "3 billion" are not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

_SCALE = {
    "thousand": 1e3, "k": 1e3, "lakh": 1e5, "lakhs": 1e5, "million": 1e6, "millions": 1e6, "mn": 1e6, "mm": 1e6, "m": 1e6,
    "crore": 1e7, "crores": 1e7, "cr": 1e7, "billion": 1e9, "billions": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12,
}
_SHORT_SCALE = {"k", "m", "b", "mm", "cr"}          # only a scale when money is written next to it
_CURRENCY = {
    "$": "USD", "us$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD", "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "£": "GBP", "gbp": "GBP", "₹": "INR", "inr": "INR", "rs": "INR", "rs.": "INR", "rupees": "INR", "¥": "JPY", "jpy": "JPY", "yen": "JPY",
    "chf": "CHF", "cad": "CAD", "aud": "AUD",
}
_WORDS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "eighteen": 18, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
_NUM = re.compile(
    r"(?P<cur>us\$|[$€£₹¥]|\b(?:usd|eur|gbp|inr|rs\.?|jpy|chf|cad|aud)\b)?\s*\(?"
    r"(?<![\w.])(?P<num>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\)?\s*(?P<pct>%|per\s?cent\b|percent\b|pct\b)?"
    r"(?P<bps>\s*(?:bps\b|basis points?\b|percentage points?\b))?"
    r"(?:\s*-?\s*(?P<scale>thousands?|lakhs?|millions?|mn|mm|crores?|cr|billions?|bn|trillions?|tn|k|m|b)\b)?"
    r"(?:\s*(?:of\s+)?(?P<cur2>usd|eur|gbp|inr|jpy|chf|cad|aud|us dollars?|dollars?|euros?|rupees|yen)\b)?",
    re.I,
)
_WORD_NUM = re.compile(r"\b(" + "|".join(_WORDS) + r")\b(?:\s+(thousand|lakh|million|crore|billion|trillion)\b)?", re.I)
_TABLE_SCALE = re.compile(r"(?:\bin|\()\s*(?:[a-z.$€£₹]+\s+){0,2}(thousands|millions|billions|lakhs|crores)\b", re.I)


@dataclass(frozen=True)
class Quantity:
    value: float
    kind: str                       # number | percent | points | year
    currency: Optional[str]
    raw: str
    start: int
    end: int
    digits: int                     # significant digits as written
    scaled: bool = False            # "million" etc. was written out
    word: bool = False              # written as a word ("three")


def _digits(num: str) -> int:
    n = num.replace(",", "")
    if "." in n:
        return max(1, len(n.replace(".", "").lstrip("0")))
    return max(1, len(n.strip("0")) or 1)


def quantities(text: str) -> List[Quantity]:
    out: List[Quantity] = []
    for m in _NUM.finditer(text):
        num, cur = m.group("num"), (m.group("cur") or m.group("cur2") or "").lower().strip()
        cur = cur.replace("us dollars", "usd").replace("us dollar", "usd")
        currency = _CURRENCY.get(cur)
        value = float(num.replace(",", ""))
        scale = (m.group("scale") or "").lower()
        if scale in _SHORT_SCALE and not currency:
            scale = ""
        factor = _SCALE.get(scale, _SCALE.get(scale.rstrip("s"), 1.0)) if scale else 1.0
        kind = "number"
        if m.group("bps"):
            kind = "points"
        elif m.group("pct"):
            kind = "percent"
        elif not currency and not scale and re.fullmatch(r"(?:19|20)\d{2}", num):
            kind = "year"
        out.append(Quantity(value * factor, kind, currency, m.group(0).strip(" ()"), m.start("num"), m.end(), _digits(num), bool(scale)))
    for m in _WORD_NUM.finditer(text):
        factor = _SCALE.get((m.group(2) or "").lower(), 1.0)
        out.append(Quantity(_WORDS[m.group(1).lower()] * factor, "number", None, m.group(0), m.start(), m.end(), 1, factor > 1, True))
    return sorted(out, key=lambda q: q.start)


def table_scale(text: str) -> float:
    """Filings write "(in millions)" once above the table: figures below it are in millions."""
    m = _TABLE_SCALE.search(text)
    return _SCALE.get(m.group(1).lower().rstrip("s"), 1.0) if m else 1.0


def _round_sig(x: float, digits: int) -> float:
    return float(f"{x:.{max(1, digits)}g}") if x else 0.0


def same(claim: Quantity, source: Quantity, scale: float = 1.0) -> bool:
    """True when the claim states the source's figure, written another way or rounded."""
    percentish = {"percent", "points"}
    if claim.kind != source.kind:
        if claim.kind in percentish or source.kind in percentish:
            # a table column headed "%" often drops the sign, so a bare equal figure still counts
            if not (source.kind == "number" and claim.kind == "percent"):
                return False
        elif not (claim.value == source.value):
            return False
    if claim.kind == "year" or source.kind == "year":
        return claim.value == source.value
    candidates = {source.value}
    if scale != 1.0 and not source.scaled and claim.kind == "number":
        candidates.add(source.value * scale)
    for c in candidates:
        if abs(claim.value - c) <= 1e-9 * max(1.0, abs(c)):
            return True
        # rounding: fewer digits in the claim than in the source, and it rounds to the same figure
        if claim.digits >= 2 and claim.digits < max(source.digits, 3) and abs(_round_sig(c, claim.digits) - claim.value) <= 1e-9 * max(1.0, abs(c)):
            return True
    return False


def currency_clash(claim: Quantity, source: Quantity) -> bool:
    return bool(claim.currency and source.currency and claim.currency != source.currency)


def worked_out(q: Quantity, others: List[Quantity]) -> Optional[str]:
    """A figure that is simple arithmetic on two other figures: a gap or a sum keeps the unit, a rate comes out as a percentage."""
    vals = [o for o in others if o is not q and o.kind != "year" and o.value]
    for a in vals:
        for b in vals:
            if a is b:
                continue
            percent = q.kind == "percent"
            tries = []
            if percent == (a.kind == "percent") and percent == (b.kind == "percent"):
                tries += [(a.value - b.value, "minus"), (a.value + b.value, "plus")]
            if percent and a.kind == b.kind:
                tries += [((a.value - b.value) / b.value * 100, "change from"), (a.value / b.value * 100, "as a share of")]
            elif not percent:
                tries += [(a.value / b.value, "divided by")]
            for v, how in tries:
                if v and abs(abs(v) - q.value) <= max(0.006 * q.value, 10 ** -max(0, len(q.raw.split(".")[-1]) if "." in q.raw else 0) * 0.51):
                    return f"{a.raw} {how} {b.raw}"
    return None
