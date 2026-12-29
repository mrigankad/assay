"""
Read a PDF the way it looks, with nothing but pdfium.

A plain text dump loses what a reader sees: which line is a heading, that a page has two
columns, that a figure sits under "2023". This module rebuilds that from the position, size
and weight of every character:

  headings     larger or bolder than the body      -> "## Heading"
  paragraphs   lines joined, split at real gaps
  columns      read one after the other, not across
  tables       cells lined up under each other     -> markdown table, headers merged
  furniture    page numbers, running heads         -> dropped
  no text      scanned pages                       -> reported, never silently skipped
"""

from __future__ import annotations

import ctypes
import re
from collections import Counter
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

PDFIUM = threading.Lock()       # pdfium is not thread-safe; hold this for one page at a time, never for a whole file

_NUMERIC = re.compile(r"^[\s$€£₹¥(+\-–—]*\d[\d,.\s]*[)%xX]*\s*(?:%|bps|pts?)?\)?$|^[—–-]+$|^(?:n/?a|n/?m|nil)$", re.I)
_SIGN = re.compile(r"^[$€£₹¥(]+$|^(?:US|C|A)\$$")
_LOOSE_SIGN = re.compile(r"^(.*[\d)%—–-])\s*([$€£₹¥])$")
_UNIT_LINE = re.compile(r"^\(?(?:amounts?\s+|figures?\s+|dollars?\s+|[$€£₹]\s*)?(?:are\s+)?in\s+(?:[a-z.$€£₹]+\s+){0,2}(?:thousands|millions|billions|lakhs?|crores?)\b.{0,60}$", re.I)
_TAIL = re.compile(r"^[)%]+$|^\)%$")
_BULLET = re.compile(r"^\s*(?:[•●▪■◦‣·*–—-]|\(?[a-z0-9]{1,3}[.)])\s+", re.I)
_YEARISH = re.compile(r"\b(?:19|20)\d{2}\b")
_CID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ufffd]")


@dataclass
class Seg:
    """Characters that sit together on one line."""
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float
    bold: bool


@dataclass
class Row:
    segs: List[Seg]
    y0: float
    y1: float

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segs)

    @property
    def x0(self) -> float:
        return self.segs[0].x0

    @property
    def x1(self) -> float:
        return max(s.x1 for s in self.segs)

    @property
    def size(self) -> float:
        return max((len(s.text), s.size) for s in self.segs)[1]

    @property
    def bold(self) -> bool:
        return sum(len(s.text) for s in self.segs if s.bold) > 0.7 * sum(len(s.text) for s in self.segs)


@dataclass
class PageLayout:
    page: int
    width: float
    height: float
    rows: List[Row] = field(default_factory=list)
    chars: int = 0
    images: int = 0


# ── characters -> segments -> rows ─────────────────────────────────────

def _read_page(page, number: int) -> PageLayout:
    import pypdfium2.raw as raw
    width, height = page.get_size()
    tp = page.get_textpage()
    try:
        n = tp.count_chars()
        l, r, b, t = (ctypes.c_double() for _ in range(4))
        flags = ctypes.c_int()
        name = ctypes.create_string_buffer(128)
        segs: List[Seg] = []
        cur: Optional[dict] = None
        space = False

        def close() -> None:
            nonlocal cur
            if cur and cur["text"].strip():
                bold = cur["bold"] > 0.6 * max(1, cur["ink"])
                segs.append(Seg(cur["x0"], cur["y0"], cur["x1"], cur["y1"], re.sub(r"\s+", " ", cur["text"]).strip(), cur["size"], bold))
            cur = None

        count = 0
        last_obj, em, bold, turned = None, 10.0, False, False
        m = raw.FS_MATRIX()
        loose = raw.FS_RECTF()
        for i in range(n):
            ch = chr(raw.FPDFText_GetUnicode(tp, i))
            if ch in "\r\n\t \u00a0\u2002\u2003\u2009":
                space = True
                continue
            if ch in "\u00ad\x02\ufffe":                 # pdfium marks a word broken at the line end
                if cur is not None:
                    cur["text"] += "\u00ad"
                continue
            if _CID.match(ch):
                continue
            raw.FPDFText_GetCharBox(tp, i, l, r, b, t)
            y0, y1 = b.value, t.value
            # the loose box is the width the font reserves: "1" is as wide as "8", so figures do not fall apart
            raw.FPDFText_GetLooseCharBox(tp, i, loose)
            x0, x1 = min(loose.left, loose.right), max(loose.left, loose.right)
            if x1 <= x0 and y1 <= y0:
                continue
            obj = ctypes.cast(raw.FPDFText_GetTextObject(tp, i), ctypes.c_void_p).value
            if obj != last_obj or obj is None:          # size, weight and direction belong to the run, not the letter
                last_obj = obj
                em = raw.FPDFText_GetFontSize(tp, i) or max(y1 - y0, 1.0)
                turned = False
                if raw.FPDFText_GetMatrix(tp, i, m):
                    turned = abs(m.b) > abs(m.a)
                    em *= abs(m.d) or abs(m.b) or 1.0       # the size in the file is before scaling
                raw.FPDFText_GetFontInfo(tp, i, name, 128, flags)
                fname = name.value.decode("latin-1", "ignore").lower()
                bold = raw.FPDFText_GetFontWeight(tp, i) >= 600 or any(k in fname for k in ("bold", "black", "heavy", "semib", "demi"))
            if turned:                                      # stamps and labels set sideways in the margin
                continue
            count += 1
            if cur is not None:
                mid, cmid = (y0 + y1) / 2, (cur["y0"] + cur["y1"]) / 2
                same_line = abs(mid - cmid) < 0.62 * max(cur["size"], em) and (y0 < cur["y1"] and y1 > cur["y0"] or abs(cur["base"] - y0) < 0.45 * em)
                gap = x0 - cur["x1"]
                figures = gap > 0.55 * em and cur["text"][-1] in "0123456789)%–—" and (ch.isdigit() or ch in "($€£₹–—") or gap > 0.55 * em and ch in "–—"
                if not same_line or figures or gap > 1.15 * em or gap < -1.5 * em:
                    close()
                elif space or gap > 0.17 * em:
                    cur["text"] += " "
            space = False
            if cur is None:
                cur = {"x0": x0, "x1": x1, "y0": y0, "y1": y1, "text": ch, "size": em, "bold": int(bold), "ink": 1, "base": y0}
            else:
                cur["text"] += ch
                cur["x1"] = max(cur["x1"], x1)
                cur["y0"], cur["y1"] = min(cur["y0"], y0), max(cur["y1"], y1)
                cur["size"] = max(cur["size"], em)
                cur["bold"] += int(bold)
                cur["ink"] += 1
        close()
    finally:
        tp.close()
    images = 0
    if count < 40:
        try:
            images = sum(1 for _ in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=2))
        except Exception:
            images = 0
    out = PageLayout(number, width, height, chars=count, images=images)
    out.rows = _rows(segs)
    return out


def _rows(segs: List[Seg]) -> List[Row]:
    rows: List[Row] = []
    for s in sorted(segs, key=lambda s: (-(s.y0 + s.y1) / 2, s.x0)):
        mid = (s.y0 + s.y1) / 2
        for row in rows[-4:]:
            if abs((row.y0 + row.y1) / 2 - mid) < 0.42 * max(s.size, 5.0) and all(s.x0 >= o.x1 - 1 or s.x1 <= o.x0 + 1 for o in row.segs):
                row.segs.append(s)
                row.y0, row.y1 = min(row.y0, s.y0), max(row.y1, s.y1)
                break
        else:
            rows.append(Row([s], s.y0, s.y1))
    for row in rows:
        row.segs = _join_signs(sorted(row.segs, key=lambda s: s.x0))
    return rows


def _join_signs(segs: List[Seg]) -> List[Seg]:
    """"$" and ")" are often set apart from their figure; put them back."""
    out: List[Seg] = []
    carry = ""
    for s in segs:
        if carry:
            s = Seg(s.x0, s.y0, s.x1, s.y1, carry + s.text, s.size, s.bold)
            carry = ""
        tail = _LOOSE_SIGN.match(s.text)
        if tail and s is not segs[-1]:                       # "340 $" : the sign belongs to the next figure
            carry = tail.group(2)
            s = Seg(s.x0, s.y0, s.x1 - 0.9 * s.size, s.y1, tail.group(1), s.size, s.bold)
        if out and (_SIGN.match(out[-1].text) and _NUMERIC.match(s.text) or _TAIL.match(s.text) and _NUMERIC.match(out[-1].text)):
            p = out.pop()
            # keep the figure's own position for column matching
            left = s.x0 if _SIGN.match(p.text) else p.x0
            out.append(Seg(left, min(p.y0, s.y0), s.x1, max(p.y1, s.y1), p.text + s.text, max(p.size, s.size), p.bold and s.bold))
        else:
            out.append(s)
    return out


# ── furniture ──────────────────────────────────────────────────────────

def _furniture(pages: List[PageLayout]) -> set:
    """Text that comes back in the same place on many pages, with numbers ignored."""
    seen: Counter = Counter()
    for p in pages:
        keys = set()
        for row in p.rows:
            mid = (row.y0 + row.y1) / 2
            if mid > 0.915 * p.height or mid < 0.085 * p.height:
                keys.add((re.sub(r"\d+", "#", row.text.lower()).strip(), mid > p.height / 2))
        seen.update(keys)
    need = max(3, int(0.2 * len(pages)))
    return {k for k, c in seen.items() if c >= need}


# ── columns ────────────────────────────────────────────────────────────

def _is_prose(s: Seg) -> bool:
    return len(s.text) >= 22 and sum(c.isalpha() for c in s.text) > 0.6 * len(s.text)


def _gutter(rows: List[Row], width: float) -> Optional[float]:
    """x of the white strip between two columns of running text, if the page has one."""
    prose = [s for r in rows for s in r.segs if _is_prose(s)]
    if len(prose) < 12:
        return None
    best = None
    for k in range(30, 71):
        x = width * k / 100
        left = [s for s in prose if s.x1 <= x]
        right = [s for s in prose if s.x0 >= x]
        cross = len(prose) - len(left) - len(right)
        if min(len(left), len(right)) >= 0.22 * len(prose) and cross <= 0.25 * len(prose):
            score = min(len(left), len(right)) - 2 * cross
            if best is None or score > best[0]:
                best = (score, x)
    return best[1] if best else None


def _reading_order(rows: List[Row], width: float) -> List[List[Row]]:
    x = _gutter(rows, width)
    if x is None:
        return [rows]
    regions: List[List[Row]] = []
    left: List[Row] = []
    right: List[Row] = []

    def flush() -> None:
        nonlocal left, right
        regions.extend(c for c in (left, right) if c)
        left, right = [], []

    for row in rows:
        ls, rs = [s for s in row.segs if s.x1 <= x + 1], [s for s in row.segs if s.x0 >= x - 1]
        if len(ls) + len(rs) < len(row.segs):       # something runs across: a title or a wide table
            flush()
            if regions and regions[-1] and getattr(regions[-1][-1], "_wide", False):
                regions[-1].append(row)
            else:
                regions.append([row])
            row._wide = True                         # type: ignore[attr-defined]
            continue
        if ls:
            left.append(Row(ls, min(s.y0 for s in ls), max(s.y1 for s in ls)))
        if rs:
            right.append(Row(rs, min(s.y0 for s in rs), max(s.y1 for s in rs)))
    flush()
    return regions


# ── tables ─────────────────────────────────────────────────────────────

def _numeric_cells(row: Row) -> int:
    return sum(bool(_NUMERIC.match(s.text)) for s in row.segs)


def _tabular(row: Row) -> bool:
    n = _numeric_cells(row)
    if len(row.segs) >= 2 and n >= 1:
        return not (len(row.segs) == 2 and row.segs[0].text.rstrip(".").isdigit() and len(row.segs[1].text) > 40)   # "12  Long numbered line"
    return len(row.segs) >= 3 and all(len(s.text) < 60 for s in row.segs)


def _find_tables(rows: List[Row], body: float) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    i = 0
    while i < len(rows):
        if not _tabular(rows[i]):
            i += 1
            continue
        j, last, hits = i, i, 0
        while j < len(rows):
            if _tabular(rows[j]):
                last, hits = j, hits + 1
            elif j - last > 2 or (rows[j].segs and len(rows[j].text) > 110) or rows[last].y0 - rows[j].y1 > 3.2 * body:
                break
            j += 1
        if hits >= 3:
            start = i
            # header rows above: short pieces, close by, at least two cells or a lone period label over the figures
            while start > 0 and i - start < 4:
                above = rows[start - 1]
                near = above.y0 - rows[start].y1 < 1.9 * body
                if near and ((len(above.segs) >= 2 and all(len(s.text) < 48 for s in above.segs)) or (len(above.segs) == 1 and _YEARISH.search(above.text) and len(above.text) < 60 and above.x0 > rows[i].x0 + 60)):
                    start -= 1
                else:
                    break
            spans.append((start, last))
        i = last + 1 if hits >= 3 else i + 1
    return spans


def _columns(rows: List[Row]) -> List[Tuple[float, float]]:
    """Merge overlapping figures into columns, then add text columns that stay clear of them."""
    data = [r for r in rows if _tabular(r)]
    spans = sorted((s.x0, s.x1) for r in data for s in r.segs[1:] if _NUMERIC.match(s.text))
    if not spans:
        spans = sorted((s.x0, s.x1) for r in data for s in r.segs[1:])
    cols: List[List[float]] = []
    for a, b in spans:
        if cols and a <= cols[-1][1] + 1.5:
            cols[-1][1] = max(cols[-1][1], b)
        else:
            cols.append([a, b])
    first = min(r.x0 for r in rows)
    if not cols or cols[0][0] > first + 12:
        cols.insert(0, [first, first + 1])
    extra = [(s.x0, s.x1) for r in data for s in r.segs[1:] if not _NUMERIC.match(s.text) and all(s.x1 < c[0] or s.x0 > c[1] for c in cols)]
    for a, b in sorted(extra):
        if all(b < c[0] or a > c[1] for c in cols):
            cols.append([a, b])
        else:
            for c in cols[1:]:
                if not (b < c[0] or a > c[1]):
                    c[0], c[1] = min(c[0], a), max(c[1], b)
    return [(a, b) for a, b in sorted(cols)]


def _place(s: Seg, cols: List[Tuple[float, float]], label_edge: float) -> int:
    mid = (s.x0 + s.x1) / 2
    if not _NUMERIC.match(s.text) and (s.x0 <= cols[0][0] + 2 or mid < label_edge):
        over = min(s.x1, cols[1][1]) - max(s.x0, cols[1][0]) if len(cols) > 1 else 0
        if s.x0 <= cols[0][0] + 2 or over < 0.4 * (cols[1][1] - cols[1][0]):
            return 0
        return 1                                            # a wide header reaching back over the labels
    return min(range(len(cols)), key=lambda k: 0 if cols[k][0] - 1 <= mid <= cols[k][1] + 1 else min(abs(s.x1 - cols[k][1]), abs(mid - sum(cols[k]) / 2)))


def _table_markdown(rows: List[Row]) -> Optional[str]:
    cols = _columns(rows)
    if len(cols) < 2:
        return None
    label_edge = cols[1][0] - 2 if len(cols) > 1 else cols[0][1]
    grid: List[List[str]] = []
    kinds: List[str] = []
    for row in rows:
        cells = [""] * len(cols)
        for s in row.segs:
            k = _place(s, cols, label_edge)
            cells[k] = (cells[k] + " " + s.text).strip()
        figures = [c for c in cells[1:] if c]
        header = not kinds or all(k == "h" for k in kinds)
        is_head = header and (not figures or all(not _NUMERIC.match(c) or _YEARISH.fullmatch(c.strip()) for c in figures)) and (bool(figures) or not kinds)
        if not figures and cells[0] and grid and kinds[-1] == "d" and not any(grid[-1][1:]) and cells[0][:1].islower():
            grid[-1][0] += " " + cells[0]                       # a wrapped label
            continue
        if figures and grid and kinds[-1] == "d" and not any(grid[-1][1:]) and cells[0][:1].islower():
            grid[-1] = [(grid[-1][0] + " " + cells[0]).strip()] + cells[1:]
            continue
        grid.append(cells)
        kinds.append("h" if is_head else "d")
    heads = [g for g, k in zip(grid, kinds) if k == "h"]
    body = [g for g, k in zip(grid, kinds) if k == "d"]
    if len(body) < 2:
        return None
    # A period label set once above two columns ("December 31" over 2023 and 2022) belongs to each of them.
    for h in heads[:-1]:
        filled = [k for k in range(1, len(cols)) if h[k]]
        if len(filled) == 1 and sum(bool(c) for c in heads[-1][1:]) > 1:
            for k in range(1, len(cols)):
                h[k] = h[filled[0]]
    head = [" ".join(dict.fromkeys(h[k] for h in heads if h[k])) for k in range(len(cols))] if heads else [""] * len(cols)
    keep = [k for k in range(len(cols)) if k == 0 or any(r[k] for r in body)]
    for k in range(1, len(cols)):                           # a header set beside its column rather than over it
        if k not in keep and head[k]:
            near = min(keep[1:] or [0], key=lambda q: abs(sum(cols[q]) - sum(cols[k])))
            head[near] = (head[near] + " " + head[k]).strip() if head[k] not in head[near] else head[near]
    filled = sum(bool(r[k]) for r in body for k in keep[1:])
    if len(keep) < 2 or filled < 0.3 * len(body) * (len(keep) - 1) or sum(bool(_NUMERIC.match(c)) for r in body for c in r[1:] if c) + sum(len(r[0].split()) > 1 for r in body) < len(body) * 0.6:
        return None                                          # labels scattered over a drawing, not a table
    esc = lambda c: c.replace("|", "/")
    out = ["| " + " | ".join(esc(head[k]) for k in keep) + " |", "| " + " | ".join("---" for _ in keep) + " |"]
    out += ["| " + " | ".join(esc(r[k]) for k in keep) + " |" for r in body]
    return "\n".join(out)


# ── text blocks ────────────────────────────────────────────────────────

def _is_heading(row: Row, body: float, prev: Optional[Row], nxt: Optional[Row]) -> bool:
    text = row.text
    words = text.split()
    if _UNIT_LINE.match(text) or not 1 <= len(words) <= 16 or len(text) > 120 or not re.search(r"[A-Za-z]{2}", text) or text[-1:] in ",;" or _BULLET.match(text) and not re.match(r"^\d", text):
        return False
    bigger = row.size >= 1.12 * body
    if bigger:
        return text[-1:] != "." or len(words) <= 8
    alone = (prev is None or prev.y0 - row.y1 > 0.35 * body or prev.bold) and not text.endswith(".")
    return alone and (row.bold or (text.isupper() and len(words) >= 2)) and (nxt is None or not (nxt.bold and nxt.text[:1].islower()))


def _join(a: str, b: str) -> str:
    if a.endswith("\u00ad"):
        last = a[:-1].rsplit(" ", 1)[-1]
        return a[:-1] + ("-" if "-" in last or not b[:1].islower() else "") + b
    if a.endswith("-") and len(a) > 2 and a[-2].isalpha() and b[:1].islower():
        return a[:-1] + b
    return a + " " + b


def _blocks(rows: List[Row], body: float, sizes: List[float]) -> List[str]:
    out: List[str] = []
    tables = {s: e for s, e in _find_tables(rows, body)}
    right = max((r.x1 for r in rows), default=0)
    i, para, prev = 0, "", None

    def flush() -> None:
        nonlocal para
        if para:
            out.append(para)
        para = ""

    while i < len(rows):
        if i in tables:
            md = _table_markdown(rows[i: tables[i] + 1])
            if md:
                flush()
                out.append(md)
                i, prev = tables[i] + 1, None
                continue
        row = rows[i]
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        if _is_heading(row, body, prev, nxt):
            flush()
            level = 2 + min(3, sum(z > row.size + 0.4 for z in sizes)) if row.size >= 1.12 * body else 5
            mark = "#" * level + " "
            if out and out[-1].startswith(mark) and prev is not None and prev.y0 - row.y1 < 0.7 * row.size and abs(prev.size - row.size) < 0.4 and prev is rows[i - 1]:
                out[-1] += " " + row.text                       # a heading set on two lines
            else:
                out.append(mark + row.text)
        else:
            gap = prev.y0 - row.y1 if prev is not None else 0
            new = (prev is None or _UNIT_LINE.match(row.text) or _UNIT_LINE.match(prev.text) or gap > 0.75 * body or _BULLET.match(row.text) or (para.endswith((".", ":", "?")) and prev.x1 < right - 0.18 * max(1.0, right - prev.x0))
                   or (row.x0 > prev.x0 + 1.2 * body and para.endswith(".")))
            if new:
                flush()
            para = _join(para, row.text) if para else row.text
        prev = row
        i += 1
    flush()
    return out


# ── whole document ─────────────────────────────────────────────────────

def read_pdf(path: str) -> dict:
    """{"pages": [(number, markdown)], "total": int, "unreadable": [numbers], "title": str | None}"""
    import pypdfium2 as pdfium
    with PDFIUM:
        pdf = pdfium.PdfDocument(path)
        total = len(pdf)
    try:
        pages: List[PageLayout] = []
        for i in range(total):
            with PDFIUM:
                page = pdf[i]
                pages.append(_read_page(page, i + 1))
                page.close()
        with PDFIUM:
            try:
                title = (pdf.get_metadata_dict() or {}).get("Title") or None
            except Exception:
                title = None
    finally:
        with PDFIUM:
            pdf.close()

    weights: Counter = Counter()
    for p in pages:
        for r in p.rows:
            for s in r.segs:
                weights[round(s.size * 2) / 2] += len(s.text)
    body = weights.most_common(1)[0][0] if weights else 10.0
    sizes = [z for z, c in sorted(weights.items(), reverse=True) if z >= 1.12 * body and c >= 4]
    levels: List[float] = []
    for z in sizes:
        if not levels or levels[-1] - z > 0.9:
            levels.append(z)

    gone = _furniture(pages) if len(pages) >= 3 else set()
    result: List[Tuple[int, str]] = []
    number = re.compile(r"(?:page\s*)?[-–\s]*(\d{1,4})[-–\s]*(?:of\s*\d+)?", re.I)
    unreadable: List[int] = []
    for p in pages:
        rows = []
        for r in p.rows:
            mid = (r.y0 + r.y1) / 2
            edge = mid > 0.915 * p.height or mid < 0.085 * p.height
            if edge and ((re.sub(r"\d+", "#", r.text.lower()).strip(), mid > p.height / 2) in gone or number.fullmatch(r.text)):
                continue
            rows.append(r)
        if rows and len(rows) > 3 and number.fullmatch(rows[-1].text) and rows[-1].y1 < 0.14 * p.height:
            rows.pop()
        text = "\n\n".join(b.replace("\u00ad", "") for region in _reading_order(rows, p.width) for b in _blocks(region, body, levels))
        if p.chars < 40 and p.images:
            unreadable.append(p.page)
        if text.strip():
            result.append((p.page, text))
    if title and (len(title) > 160 or re.search(r"\.(?:docx?|pdf|indd|qxd|pptx?)$|^untitled|^microsoft word", title, re.I) or not re.search(r"[A-Za-z]{3}", title)):
        title = None
    if not title and result:
        first = re.search(r"^#{2,3}\s+(.+)$", result[0][1], re.M)
        title = first.group(1)[:120] if first and result[0][0] == 1 else None
    return {"pages": result, "total": len(pages), "unreadable": unreadable, "title": title}
