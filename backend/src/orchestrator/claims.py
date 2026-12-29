"""
Claim check, first reader: fixed rules, no model call.

Every sentence of an answer is compared with the *lines* it cites, not with the
passage as one bag of words. Word overlap alone calls "not capped" and "capped"
the same (see docs/research/claim-checking.md), so after the overlap test each
sentence is checked for the ways an answer goes wrong while still sounding right:

  figures     every figure must be in the source, whatever way it is written
  opposite    not / never, rose / fell, minimum / maximum, who did what to whom
  mix-up      the right figure for the wrong year, unit or currency
  stronger    "may" became "will", "up to 5%" became "5%", a forecast became a fact

Statuses, worst first:
  contradicted  the source says something else
  unsupported   a figure or most of the wording is not in the cited source
  overstated    the source says it more weakly
  uncited       states a figure and cites nothing
  partial       worth a look: loosely worded, or the two readers disagree
  supported     nothing wrong found

The second reader (second_reader.py) uses a model and is merged in afterwards.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from src.contracts import Evidence

from .quantities import Quantity, currency_clash, quantities, same, table_scale, worked_out

_CITE = re.compile(r"\[(\d{1,3})\]")
# Sentences about the answer itself, or about what the documents do not say, are not claims about the documents.
_META = re.compile(r"^(?:here(?:'s| is| are)\b.*:?$|(?:based on|according to) (?:the|these) (?:given |provided |cited )?(?:passages?|sources?|documents?|context),? *(?:here(?:'s| is)\b.*)?:?$|unable to answer|it (?:also )?(?:does not|doesn't|do not|don't) (?:also )?(?:mention|provide|contain|say|state|specify|include|give|address|cover|explain|define|name|list|show)\b|"
                   r"(?:therefore,? |so,? |unfortunately,? )?i (?:cannot|can't|could not|am unable)|note:|sources?:)|\b(?:passages?|documents?|sources?|context|excerpts?|extracts?|evidence) (?:provided )?(?:do(?:es)? not|don't|doesn't|did not) "
                   r"(?:\w+ )?(?:mention|provide|contain|say|state|specify|include|give|address|cover|offer|explain|use|name|define|list|show|break)|\bnot (?:explicitly )?(?:mentioned|stated|specified|covered) in the\b", re.I)
_POINTER = re.compile(r"\b(?:passages?|sources?|steps?|items?|options?|points?|notes?)\s+\d+(?:(?:,|\s+and|\s*,\s*and)\s+\d+)*\b", re.I)   # "passage 2" is a pointer, not a figure
_CLAUSE = re.compile(r"\b(?:clauses?|sections?|articles?|annex(?:es)?|schedules?|appendix|chapters?|pages?|tables?|figures?|paragraphs?)\s+[A-Z]?\d[\w.]*", re.I)   # a place, not a figure
_WORD = re.compile(r"[a-z][a-z'-]*[a-z]")
_STOP = set("""the and for are but with that this from was were has have had its it's into than then a an of in on at to by as is be or if so we
they them their there these those which while what when where who whom will would shall should could can i it he she his her our
may might must also just very such about upon your does did done being been per via out off yet nor both either neither not no
under over during within between through after before above below""".split())

SEVERITY = {"supported": 0, "partial": 1, "uncited": 2, "overstated": 3, "unsupported": 4, "contradicted": 5}

_NEG = {"not", "never", "cannot", "neither", "nor"}
_NEGATIVE = _NEG | {"no", "none", "avoid", "avoids", "avoided", "avoiding", "prevent", "prevents", "prevented", "preventing", "stop", "stops", "refuse", "refused",
                    "deny", "denied", "denies", "prohibited", "prohibits", "forbidden", "barred", "excluded", "excludes", "unless", "except", "only", "lack", "lacks", "unable",
                    "fail", "fails", "failed", "against", "opposition", "opposes", "despite", "rather", "instead", "whereas", "yet", "still", "un"}
_NEG_IDIOM = re.compile(r"\b(?:no|not) (?:later|more|less|fewer|earlier|greater|longer|sooner|only|exceeding|to exceed|limited to)\b|\bno\.\s*\d", re.I)
_WEAK = {"may", "might", "could", "possibly", "potentially", "likely", "perhaps", "suggests", "suggest", "suggested", "appears", "appear", "seems"}
_HEDGE = _WEAK | {"can", "possible", "potential", "sometimes", "typically", "generally", "often", "usually", "some"}
_ALLOWED = {"allowed", "permitted", "entitled", "option", "right", "able", "risk", "unlikely", "uncertain"}
_STRONG = {"must", "will", "always", "shall", "required", "requires", "guarantees", "guaranteed", "guarantee", "ensures", "certainly", "definitely", "proves", "proven"}
_ALL = {"all", "every", "everyone", "always", "entire", "entirely", "any", "each", "never", "solely", "exclusively"}
_FORECAST = {"expects", "expect", "expected", "forecast", "forecasts", "projected", "projects", "plans", "planned", "intends", "anticipates",
             "anticipated", "anticipate", "target", "targets", "targeted", "budgeted", "guidance", "outlook", "aims", "proposed", "estimates", "estimated"}
_FUTURE = {"will", "would", "should", "shall", "future", "upcoming", "next"}
_NOW = {"currently", "today", "presently", "nowadays"}
_CAUSE = re.compile(r"\b(caus(?:e|es|ed|ing)|because of|because|due to|owing to|led to|leads? to|result(?:s|ed)? in|drove|driven by|attributable to|responsible for|triggered|prevents?|prevented)\b", re.I)
_ASSOC = re.compile(r"\b(associat\w+|correlat\w+|linked|related to|coincid\w+|alongside)\b", re.I)
_APPROX = re.compile(r"(?:\b(?:about|approximately|around|nearly|roughly|almost|circa|up to|as much as|at least|at most|more than|less than|fewer than|over|under|"
                     r"below|above|no more than|not more than|no less than|not less than|no later than|a maximum of|a minimum of|maximum|minimum|not exceed(?:ing)?|exceeds?|within)\s*|~|≈|<|>|≤|≥)\s*(?:[$€£₹]|usd|eur|inr)?\s*$", re.I)
_LIMIT = re.compile(r"\b(cap(?:s|ped)?|limit\w*|maximum|minimum|ceiling|floor|at least|at most|up to|as much as|more than|less than|fewer than|exceed\w*|about|approximately|around|nearly|"
                    r"roughly|almost|over|under|below|above|within|between|range\w*|no later|estimated)\b|[~≈<>≤≥]", re.I)
_RANGE = re.compile(r"\bbetween\b[^.;]{0,40}\band\b|\d\s*(?:%|percent)?\s*(?:–|—|-|to)\s*(?:[$€£₹])?\d", re.I)
_UP = {"rose", "rise", "rises", "risen", "increase", "increased", "increases", "grew", "grow", "grown", "growth", "higher", "gained", "gain", "improved", "climbed", "up"}
_DOWN = {"fell", "fall", "falls", "fallen", "decrease", "decreased", "decreases", "declined", "decline", "declines", "dropped", "drop", "lower", "shrank", "reduced", "reduction", "worsened", "down"}
_OPPOSITES = [(_UP, _DOWN), ({"minimum", "least"}, {"maximum", "most"}), ({"before", "prior"}, {"after", "following"}),
              ({"includes", "include", "including", "included"}, {"excludes", "exclude", "excluding", "excluded"}),
              ({"accepted", "approved", "agreed"}, {"rejected", "refused", "declined"}), ({"profit", "gain"}, {"loss"}),
              ({"above", "exceeds", "exceeded"}, {"below"}), ({"inflow", "inflows"}, {"outflow", "outflows"})]
_PER = re.compile(r"\b(?:per|a|each|every)\s+(second|minute|hour|day|night|week|fortnight|month|quarter|year|annum|user|person|employee|unit|share|tonne|ton|kg)\b|\b(daily|nightly|weekly|monthly|quarterly|yearly|annually|annual)\b", re.I)
_PER_NORM = {"annum": "year", "yearly": "year", "annually": "year", "annual": "year", "monthly": "month", "weekly": "week", "daily": "day", "nightly": "night",
             "quarterly": "quarter", "ton": "tonne", "person": "user", "employee": "user"}
_PERIOD = {"second", "minute", "hour", "day", "night", "week", "fortnight", "month", "quarter", "year"}


@dataclass
class Issue:
    level: str                       # contradicted | overstated | unsupported | partial
    kind: str
    say: str                         # one plain sentence for the reader
    source_words: str = ""

    def to_dict(self) -> dict:
        return {"level": self.level, "kind": self.kind, "say": self.say, "source_words": self.source_words}


@dataclass
class Line:
    """One sentence, clause or table row of a cited passage."""
    text: str
    marker: int
    words: Set[str]
    quants: List[Quantity]
    header: Optional[List[str]] = None      # column heads, for a table row
    cells: Optional[List[str]] = None
    score: float = 0.0


# ── text helpers ───────────────────────────────────────────────────────

def _stem(w: str) -> str:
    w = w.replace("'s", "").replace("'", "")
    for suf, keep in (("ations", 4), ("ation", 4), ("ments", 4), ("ment", 4), ("ingly", 4), ("ings", 3), ("ing", 3), ("ities", 3), ("ity", 3),
                      ("ies", 2), ("ied", 2), ("ed", 3), ("es", 3), ("ly", 4), ("s", 3), ("e", 3)):
        if w.endswith(suf) and len(w) - len(suf) >= keep:
            w = w[: -len(suf)]
            break
    return w[:-1] if len(w) > 4 and w[-1] == w[-2] and w[-1] not in "aeiou" else w


def _tokens(text: str) -> List[str]:
    return _WORD.findall(text.lower().replace("’", "'"))


def _content(text: str) -> Set[str]:
    return {_stem(w) for w in _tokens(text) if w not in _STOP and len(w) > 2}


def _context_by_number(context: str) -> Dict[int, str]:
    out: Dict[int, str] = {}
    for part in context.split("\n\n---\n\n"):
        m = re.match(r"\s*\[(\d{1,3})\]", part)
        if m:
            out[int(m.group(1))] = part
    return out


_ABBR = re.compile(r"\b(?:no|nos|inc|ltd|co|corp|vs|dr|mr|ms|mrs|st|art|sec|cl|fig|approx|e\.g|i\.e|u\.s|u\.k)\.$", re.I)


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[$€£₹])", text)
    out: List[str] = []
    for p in parts:
        if out and _ABBR.search(out[-1]):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def _sentences(text: str) -> List[Tuple[str, int]]:
    """(sentence, paragraph index). A citation after the stop, even on the next line, joins its sentence."""
    text = re.sub(r"^[ \t]*#{1,6}[ \t].*$|^[ \t]*(\*\*|__)[^*_\n]{1,90}\1:?[ \t]*$", "", text, flags=re.M)      # headings are not claims
    text = re.sub(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+", "", text, flags=re.M)      # list bullets
    text = re.sub(r"[*_#`]", "", text)                                         # markdown emphasis
    text = re.sub(r"([.!?])((?:\s*\[\d{1,3}\])+)",
                  lambda m: " " + " ".join(re.findall(r"\[\d{1,3}\]", m.group(2))) + m.group(1), text)
    out = []
    for k, para in enumerate(re.split(r"\n+", text)):
        if para.strip().startswith("|"):
            out.extend(_table_claims(para, k))
            continue
        for p in _split_sentences(para):
            if len(p.strip()) > 12:
                out.append((p.strip(), k))
    return out


def _table_claims(row: str, k: int) -> List[Tuple[str, int]]:
    """A table row in the answer is one claim: "Hotel, tier 1: 220 USD [1]"."""
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    if len(cells) < 2 or all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) or not _CITE.search(row):
        return []
    return [(f"{cells[0]}: " + ", ".join(c for c in cells[1:] if c), k)]


def _is_heading(line: str) -> bool:
    return line.startswith("#") or (len(line.split()) <= 8 and line[-1:] not in ".,;:!?)" and not re.search(r"\d\s*%|[$€£₹]", line))


def _lines(passage: str, marker: int) -> List[Line]:
    body = re.sub(r"^\s*\[\d{1,3}\][^\n]*\n", "", passage, count=1) if re.match(r"\s*\[\d{1,3}\]", passage) else passage
    out: List[Line] = []
    header: Optional[List[str]] = None
    prose: List[str] = []

    def flush() -> None:
        if prose:
            joined = re.sub(r"\s+", " ", " ".join(prose)).strip()
            for s in _split_sentences(joined):
                if s.strip():
                    out.append(Line(s.strip(), marker, _content(s), quantities(s)))
            prose.clear()

    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("|") and line.count("|") >= 2:
            flush()
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) or not c for c in cells):
                continue
            if header is None:
                header = cells
            out.append(Line(" ".join(c for c in cells if c), marker, _content(line), quantities(" | ".join(cells)), header, cells))
        elif not line:
            flush()
            header = None
        else:
            header = None
            if prose and _is_heading(prose[-1]) and line[:1].isupper():
                prose.pop()                     # a heading is not part of the sentence below it
            prose.append(line)
    flush()
    return out


def _clauses(line: str) -> List[str]:
    return [c for c in re.split(r";|,?\s+(?:and|but|while|whereas|although|however|compared (?:with|to)|versus)\s+|,\s+(?=[a-z]+ \d)", line) if c and c.strip()]


# ── the checks (each compares one claim with one line) ─────────────────

def _heads(text: str, markers: Set[str], reach: int = 3) -> Set[str]:
    """Stems of the words a marker acts on: "shall not assign" -> {"assign"}."""
    toks = _tokens(re.sub(r"n['’]t\b", " not", _NEG_IDIOM.sub(" ", text)))
    out: Set[str] = set()
    for i, t in enumerate(toks):
        if t in markers:
            n = 0
            for w in toks[i + 1: i + 1 + reach + 2]:
                if w in _STOP or w in markers or w in _WEAK or w in _STRONG:
                    continue
                out.add(_stem(w))
                n += 1
                if n >= 1:
                    break
    return out


def _plain(text: str) -> str:
    return re.sub(r"n['’]t\b", " not", _NEG_IDIOM.sub(" ", text))


def _check_negation(claim: str, line: Line) -> Optional[Issue]:
    ct, lt = set(_tokens(_plain(claim))), set(_tokens(_plain(line.text)))
    lw, cw = {_stem(w) for w in lt}, {_stem(w) for w in ct}
    if ct & _NEG and not lt & _NEGATIVE and _heads(claim, _NEG) & lw:
        return Issue("contradicted", "opposite", "The answer says not, the source does not.", line.text)
    if lt & _NEG and not ct & _NEGATIVE and _heads(line.text, _NEG) & cw:
        return Issue("contradicted", "opposite", "The source says not, the answer leaves it out.", line.text)
    return None


def _check_opposites(claim: str, line: Line) -> Optional[Issue]:
    c, l = set(_tokens(claim)), set(_tokens(line.text))
    for a, b in _OPPOSITES:
        for x, y in ((a, b), (b, a)):
            if (c & x) and not (c & y) and (l & y) and not (l & x):
                return Issue("contradicted", "opposite", f"The answer says “{sorted(c & x)[0]}”, the source says “{sorted(l & y)[0]}”.", line.text)
    m = re.search(r"\bfrom\b(.{1,40}?)\bto\b(.{1,30})", claim, re.I)
    if m:
        a, b = quantities(m.group(1)), quantities(m.group(2))
        if a and b and a[-1].kind != "year" and a[-1].kind == b[0].kind:
            if (c & _UP and not c & _DOWN and a[-1].value > b[0].value) or (c & _DOWN and not c & _UP and a[-1].value < b[0].value):
                return Issue("contradicted", "opposite", f"The figures go the other way: {a[-1].raw} to {b[0].raw}.", line.text)
    return None


def _check_certainty(claim: str, line: Line) -> Optional[Issue]:
    c = set(_tokens(claim))
    if c & (_HEDGE | _ALLOWED):
        return None
    cw = {_stem(w) for w in c}
    clause = max(_clauses(line.text) or [line.text], key=lambda x: len(_content(x) & cw))
    weak = [w for w in _tokens(clause) if w in _WEAK or (w == "can" and c & _STRONG)]
    if not weak or re.search(r"\b(?:may|can|could|might) (?:not|only)\b|\bas soon as\b", clause, re.I):
        return None
    heads = _heads(clause, set(weak))
    if heads & cw:
        strong = sorted(c & _STRONG)
        said = f"“{strong[0]}”" if strong else "it as a fact"
        return Issue("overstated", "certainty", f"The source says “{weak[0]}”, the answer states {said}.", line.text)
    return None


def _check_forecast(claim: str, line: Line, hit: List[Quantity]) -> Optional[Issue]:
    c = set(_tokens(claim))
    if c & (_FORECAST | _FUTURE | _WEAK) or re.search(r"\bto be\b", claim):
        return None
    clauses = [x for x in _clauses(line.text) if not hit or any(same(h, q) for h in hit for q in quantities(x))] or [line.text]
    f = [w for w in _tokens(clauses[0]) if w in _FORECAST]
    if f and hit:
        return Issue("overstated", "forecast", f"The source gives this as “{f[0]}”, the answer states it as done.", line.text)
    return None


def _check_now(claim: str, line: Line) -> Optional[Issue]:
    c = set(_tokens(claim))
    if (c & _NOW) and not any(q.kind == "year" for q in quantities(claim)):
        years = [q.raw for q in line.quants if q.kind == "year"]
        if years and not (set(_tokens(line.text)) & _NOW):
            return Issue("overstated", "date", f"The source is dated {years[0]}, the answer says “{sorted(c & _NOW)[0]}”.", line.text)
    return None


def _check_cause(claim: str, line: Line, passage: str) -> Optional[Issue]:
    m = _CAUSE.search(claim)
    if not m or _CAUSE.search(line.text):
        return None
    a = _ASSOC.search(line.text)
    if a:
        return Issue("overstated", "cause", f"The source says “{a.group(0)}”, the answer says “{m.group(0)}”.", line.text)
    if not _CAUSE.search(passage):
        return Issue("partial", "cause", f"The answer gives a cause (“{m.group(0)}”). The source does not state one.", line.text)
    return None


def _check_scope(claim: str, line: Line) -> Optional[Issue]:
    ltoks = set(_tokens(line.text))
    if ltoks & _ALL or line.cells:
        return None
    lw = {_stem(w) for w in ltoks}
    toks = _tokens(claim)
    for i, t in enumerate(toks[:-1]):
        if t in {"all", "every", "everyone", "entire", "always"} and (t in {"everyone", "always"} or _stem(toks[i + 1]) in lw):
            qual = re.search(r"\b(full-time|part-time|some|most|certain|eligible|selected|in [A-Z]\w+|for [A-Z]\w+|where|if|only|except|unless|subject to)\b", line.text)
            return Issue("overstated" if qual else "partial", "scope",
                         f"The answer says “{t}”. The source limits it" + (f": “{qual.group(0)}”." if qual else " to what it names."), line.text)
    return None


def _check_exactness(claim: str, line: Line, pairs: List[Tuple[Quantity, Quantity]]) -> Optional[Issue]:
    if _LIMIT.search(claim) or line.cells:
        return None
    for cq, sq in pairs:
        if sq.kind == "year" or cq.word:
            continue
        before = line.text[max(0, sq.start - 28): sq.start]
        m = _APPROX.search(before)
        if m:
            return Issue("overstated", "exactness", f"The source says “{m.group(0).strip()} {sq.raw}”, the answer gives {cq.raw} as exact.", line.text)
        for r in _RANGE.finditer(line.text):
            if r.start() <= sq.start <= r.end() + 6 and not re.search(r"\bfrom\b[^.]{0,20}$", line.text[max(0, r.start() - 24): r.start() + 1], re.I):
                inside = [q for q in line.quants if r.start() - 2 <= q.start <= r.end() + 6 and q.kind == sq.kind]
                stated = [q for q in quantities(claim) if any(same(q, i) for i in inside)]
                if len(inside) >= 2 and len(stated) == 1:
                    return Issue("overstated", "exactness", f"The source gives a range, {inside[0].raw} to {inside[1].raw}. The answer gives only {cq.raw}.", line.text)
    return None


def _periods(text: str) -> Set[str]:
    out = set()
    for m in _PER.finditer(text):
        u = (m.group(1) or m.group(2)).lower()
        out.add(_PER_NORM.get(u, u))
    return out & _PERIOD


_FY = re.compile(r"\bFY\s?['’]?(\d{4}|\d{2})\b", re.I)


def _years(text: str) -> List[float]:
    """Calendar years, and financial years written FY26, FY 2026 or FY'26."""
    return [q.value for q in quantities(text) if q.kind == "year"] + [float(y) if len(y) == 4 else 2000.0 + int(y) for y in _FY.findall(text)]


def _year_name(year: float, text: str) -> str:
    return next((m.group(0) for m in _FY.finditer(text) if int(m.group(1)) % 100 == int(year) % 100), str(int(year)))


def _check_mixup(claim: str, line: Line, pairs: List[Tuple[Quantity, Quantity]]) -> Optional[Issue]:
    years = sorted(set(_years(claim)))
    for cq, sq in pairs:
        if sq.kind == "year":
            continue
        if currency_clash(cq, sq):
            return Issue("contradicted", "unit", f"The source gives {sq.raw}, the answer gives {cq.raw}.", line.text)
        if len(years) == 1:
            y = years[0]
            if line.cells and line.header:
                cols = [i for i, c in enumerate(line.cells) if any(same(cq, q) for q in quantities(c))]
                heads = [_years(line.header[i]) for i in cols if i < len(line.header)]
                if heads and all(h and y not in h for h in heads):
                    return Issue("contradicted", "mix-up", f"In the source {sq.raw} is the figure for {_year_name(heads[0][0], ' '.join(line.header))}, not {_year_name(y, claim)}.", line.text)
            else:
                for cl in _clauses(line.text):
                    qs = quantities(cl)
                    if any(same(cq, q) for q in qs if q.kind != "year"):
                        ys = _years(cl)
                        if ys and y not in ys:
                            return Issue("contradicted", "mix-up", f"In the source {sq.raw} is the figure for {_year_name(ys[0], cl)}, not {_year_name(y, claim)}.", line.text)
                        break
    cp, lp = _periods(claim), _periods(line.text)
    if cp and lp and not (cp & lp) and any(sq.kind != "year" for _, sq in pairs):
        return Issue("contradicted", "unit", f"The answer says per {sorted(cp)[0]}, the source says per {sorted(lp)[0]}.", line.text)
    return None


_NAME = re.compile(r"\b[A-Z][A-Za-z&-]{2,}(?:\s+[A-Z][A-Za-z&-]{2,})*\b")


_NOT_NAMES = set("""january february march april may june july august september october november december monday tuesday wednesday thursday
friday saturday sunday the this that these those""".split())


_PROPER = re.compile(r"(?<=[a-z,;:)] )[A-Z][a-z]{3,}\b")


def _check_who(claim: str, line: Line) -> Optional[Issue]:
    """Same two names around the same verb, the other way round."""
    names = [n.group(0) for n in _NAME.finditer(claim) if n.group(0) in line.text and n.group(0).lower() not in _NOT_NAMES]
    names = [n for i, n in enumerate(names) if n not in names[:i]]
    if len(names) != 2 or line.cells:
        return None
    a, b = names

    def between(t: str, x: str, y: str) -> Optional[str]:
        i, j = t.find(x), t.find(y)
        return t[i + len(x): j] if 0 <= i < j else None
    mid_c, mid_l = between(claim, a, b), between(line.text, b, a)
    if mid_c is None or mid_l is None:
        return None
    verbs = {_stem(w) for w in _tokens(mid_c) if w not in _STOP} & {_stem(w) for w in _tokens(mid_l) if w not in _STOP}
    passive = lambda t: bool(re.search(r"\b(?:was|were|is|are|been|be)\b.*\bby\b", t))
    if verbs and passive(mid_c) == passive(mid_l) and not re.search(r"\band\b|\bor\b|,", mid_c + mid_l):
        return Issue("contradicted", "who", f"In the source it is {b}, then {a}. The answer has them the other way round.", line.text)
    return None


# ── one claim against its sources ──────────────────────────────────────

def _score(words: Set[str], quants: Sequence[Quantity], line: Line, scale: float) -> float:
    w = len(words & line.words) / max(1, len(words))
    qs = [q for q in quants if not q.word]
    n = sum(any(same(q, s, scale) for s in line.quants) for q in qs) / len(qs) if qs else 0.0
    return w + (0.8 * n if qs else 0.0)


def _row_change(body: str, words: Set[str], q: Quantity, line: Line) -> Optional[str]:
    """"Revenue grew by 6.4%" worked out from the revenue row: the label, the years and the direction must all agree."""
    if q.kind != "percent" or not line.cells or not line.header or len(line.header) != len(line.cells):
        return None
    label = _content(line.cells[0])
    toks = set(_tokens(body))
    up, down = bool(toks & _UP), bool(toks & _DOWN)
    if not label or not label <= words or up == down:
        return None
    by_year: Dict[float, Quantity] = {}
    for head, cell in zip(line.header[1:], line.cells[1:]):
        years = _years(head)
        figures = [x for x in quantities(cell) if x.kind != "year" and x.value]
        if len(years) == 1 and len(figures) == 1:
            by_year[years[0]] = figures[0]
    named = sorted(set(_years(body)))
    order = sorted(by_year)
    if len(order) < 2 or len(named) > 2 or any(y not in by_year for y in named):
        return None
    new = named[-1] if named else order[-1]
    old = named[0] if len(named) == 2 else max((y for y in order if y < new), default=None)
    if old is None or old == new:
        return None
    a, b = by_year[new], by_year[old]
    change = (abs(a.value) - abs(b.value)) / abs(b.value) * 100
    places = len(q.raw.split(".")[-1].rstrip("% ")) if "." in q.raw else 0
    if (change > 0) != up or abs(abs(change) - q.value) > 0.51 * 10 ** -places:
        return None
    return f"{a.raw} against {b.raw}"


def judge(body: str, markers: List[int], sources: Dict[int, str], before: Optional[List[Quantity]] = None) -> dict:
    """``before`` holds the figures of the sentences just before that are in their source: "that is 51% more" is worked out from them."""
    words = _content(body)
    quants = quantities(_POINTER.sub(lambda m: re.sub(r"\d", " ", m.group(0)), body))
    passages = {m: sources[m] for m in markers}
    scales = {m: table_scale(p) for m, p in passages.items()}
    all_text = "\n".join(passages.values())
    src_quants = {m: quantities(p) for m, p in passages.items()}

    lines = [ln for m in markers for ln in _lines(passages[m], m)]
    missing: List[str] = []
    notes: List[str] = []
    explained: Set[str] = set()
    for q in quants:
        if q.word or any(same(q, s, scales[m]) for m in markers for s in src_quants[m]):
            continue
        how = worked_out(q, quants + (before or []))
        if not how:
            how = next((h for h in (_row_change(body, words, q, ln) for ln in lines) if h), None)
            explained |= {_stem(w) for w in _UP | _DOWN} if how else set()      # a table shows growth without the word "grew"
        if how:
            notes.append(f"{q.raw} is worked out: {how}.")
        elif q.raw not in missing:
            missing.append(q.raw)

    low = all_text.lower()
    strange = [n for n in dict.fromkeys(m.group(0) for m in _PROPER.finditer(body)) if n.lower() not in low and _stem(n.lower()) not in _content(all_text)
               and n.lower() not in _NOT_NAMES | _STOP]

    src_words = _content(all_text)
    told = words - explained
    overlap = len(told & src_words) / len(told) if told else 1.0

    for ln in lines:
        ln.score = _score(words, quants, ln, scales[ln.marker])
    lines.sort(key=lambda x: -x.score)
    best = lines[0] if lines else None

    def issues_for(ln: Line) -> List[Issue]:
        scale = scales[ln.marker]
        pairs = [(c, s) for c in quants for s in ln.quants if same(c, s, scale)]
        hit = [c for c, _ in pairs if c.kind != "year" and not c.word]
        # A rule may only speak when this line is plainly the same statement. Looser matches go to the second reader.
        shared = len(words & ln.words)
        near_copy = shared / max(1, len(words)) >= 0.7 and shared / max(1, len(ln.words)) >= 0.45
        found = [_check_mixup(body, ln, pairs)] if shared / max(1, len(words)) >= 0.5 else []
        if near_copy or (len(words) <= 4 and shared >= 1 and hit):
            found += [_check_exactness(body, ln, pairs), _check_forecast(body, ln, hit), _check_now(body, ln)]
        if near_copy or (len(words) <= 4 and shared / max(1, len(words)) >= 0.5):
            found += [_check_negation(body, ln), _check_opposites(body, ln), _check_who(body, ln), _check_certainty(body, ln),
                      _check_scope(body, ln), _check_cause(body, ln, all_text)]
        return [f for f in found if f]

    issues: List[Issue] = []
    if best and best.score > 0:
        # Another line that fits about as well and raises nothing clears the claim.
        near = [ln for ln in lines[:6] if ln.score >= 0.85 * best.score]
        per_line = [(issues_for(ln), ln) for ln in near]
        clean = next((ln for iss, ln in per_line if not iss), None)
        if clean is not None:
            best = clean
        else:
            issues, best = min(per_line, key=lambda t: (max(SEVERITY[i.level] for i in t[0]), -t[1].score))

    if missing:
        issues.append(Issue("unsupported", "figure", f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not in the cited source.", best.text if best else ""))
    if strange:
        issues.append(Issue("partial", "name", f"{', '.join(strange[:3])} {'is' if len(strange) == 1 else 'are'} not in the cited source.", best.text if best else ""))
    if overlap < 0.25:
        issues.append(Issue("unsupported", "wording", "Almost none of this wording is in the cited source.", best.text if best else ""))
    elif overlap < 0.55 and not issues:
        issues.append(Issue("partial", "wording", "Loosely worded: read the source line to be sure.", best.text if best else ""))

    issues.sort(key=lambda i: -SEVERITY[i.level])
    return {
        "text": body, "markers": markers, "status": issues[0].level if issues else "supported",
        "missing": missing, "overlap": round(overlap, 2), "issues": [i.to_dict() for i in issues], "notes": notes,
        "line": best.text[:600] if best else "", "line_marker": best.marker if best else None, "readers": ["rules"],
    }


class RecentFigures:
    """The figures of the last two sentences that were found in their source."""

    def __init__(self) -> None:
        self._last: List[List[Quantity]] = []

    def get(self) -> List[Quantity]:
        return [q for part in self._last for q in part]

    def add(self, claim: dict) -> dict:
        found = [q for q in quantities(claim["text"]) if not q.word and q.kind != "year" and q.raw not in claim["missing"]]
        self._last = (self._last + [found])[-2:]
        return claim


def sources_by_marker(evidence: List[Evidence], context: str = "") -> Dict[int, str]:
    full = _context_by_number(context)
    return {i + 1: (full.get(i + 1) or ev.snippet) for i, ev in enumerate(evidence)}


def _look_elsewhere(claim: dict, sources: Dict[int, str]) -> dict:
    """The figure may be real and only the citation wrong: say which passage has it."""
    gone = [q for q in quantities(claim["text"]) if q.raw in claim["missing"]]
    for m, passage in sources.items():
        if gone and m not in claim["markers"]:
            there = quantities(passage)
            if all(any(same(g, s, table_scale(passage)) for s in there) and len(_content(claim["text"]) & _content(passage)) >= 2 for g in gone):
                claim["elsewhere"] = m
                claim["issues"][0] = dict(claim["issues"][0], kind="citation", say=f"{', '.join(claim['missing'])}: not in the source it cites, but in source {m}.")
                break
    return claim


def _no_source(body: str) -> dict:
    return {"text": body, "markers": [], "status": "uncited", "missing": [], "overlap": 0.0, "notes": [], "line": "", "line_marker": None, "readers": ["rules"],
            "issues": [Issue("uncited", "citation", "States a figure and cites nothing.").to_dict()]}


def check_claims(text: str, evidence: List[Evidence], context: str = "") -> List[dict]:
    sources = sources_by_marker(evidence, context)
    parsed = []
    for sent, para in _sentences(text):
        markers = sorted({int(n) for n in _CITE.findall(sent) if int(n) in sources})
        body = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s{2,}", " ", _CITE.sub("", sent))).strip()
        body = re.sub(r"^[A-Z][A-Za-z ]{0,30}:\s+(?=[A-Z])", "", body)   # "Trigger: ..." list labels are not claims
        parsed.append((body, markers, para))
    claims: List[dict] = []
    recent = RecentFigures()
    for i, (body, markers, para) in enumerate(parsed):
        if _META.search(body.replace("’", "'")):
            continue
        if markers:
            claims.append(recent.add(_look_elsewhere(judge(body, markers, sources, recent.get()), sources)))
            continue
        # One citation often covers the sentences before it in the same paragraph: borrow it.
        borrowed = next((m for _, m, p in parsed[i + 1:] if p == para and m), None)
        if borrowed:
            claims.append(recent.add(judge(body, borrowed, sources, recent.get())))
        elif any(not q.word for q in quantities(_CLAUSE.sub("", _POINTER.sub("", body)))):
            claims.append(_no_source(body))
    return claims[:60]


def summarize(claims: List[dict]) -> dict:
    """The one line shown above an answer."""
    n = len(claims)
    bad = [c for c in claims if SEVERITY[c["status"]] >= SEVERITY["uncited"]]
    look = [c for c in claims if c["status"] == "partial"]
    return {"sentences": n, "hold": n - len(bad) - len(look), "wrong": len(bad), "look": len(look),
            "second_reader": any("model" in c.get("readers", []) for c in claims)}
