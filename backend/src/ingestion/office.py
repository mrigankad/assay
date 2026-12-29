"""Excel and PowerPoint readers. Both formats are zipped XML, read here with lxml (which python-docx already needs).

A sheet or a slide becomes one page. Long sheets are written as several tables with the header row repeated, so
every passage carries its column names. Values are written the way the sheet shows them: 0.379 formatted as a
percentage reads 37.9%, and a date reads as a date, because answers are checked against these figures.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from lxml import etree

MAX_UNPACKED = 300 * 1024 * 1024
ROWS_PER_TABLE = 40
MAX_ROWS = 20_000
MAX_COLUMNS = 100

_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_DATE_IDS = set(range(14, 23)) | {45, 46, 47}
_PERCENT_IDS = {9: 0, 10: 2}


class OfficeError(ValueError):
    pass


class _Package:
    def __init__(self, path: str):
        try:
            self.zip = zipfile.ZipFile(path)
        except zipfile.BadZipFile as exc:
            raise OfficeError("This file is damaged or protected with a password.") from exc
        if sum(i.file_size for i in self.zip.infolist()) > MAX_UNPACKED:
            self.zip.close()
            raise OfficeError("This file is too large once unpacked.")
        self.names = set(self.zip.namelist())

    def xml(self, name: str):
        if name not in self.names:
            return None
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
        try:
            return etree.fromstring(self.zip.read(name), parser)
        except (etree.XMLSyntaxError, zipfile.BadZipFile, RuntimeError) as exc:
            raise OfficeError("This file is damaged or protected with a password.") from exc

    def targets(self, part: str) -> Dict[str, str]:
        folder, name = posixpath.split(part)
        root = self.xml(f"{folder}/_rels/{name}.rels")
        out: Dict[str, str] = {}
        for r in root if root is not None else []:
            t = r.get("Target") or ""
            if r.get("TargetMode") != "External":
                out[r.get("Id")] = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(folder, t))
        return out

    def title(self) -> Optional[str]:
        root = self.xml("docProps/core.xml")
        found = root.find("{http://purl.org/dc/elements/1.1/}title") if root is not None else None
        return (found.text or "").strip() or None if found is not None else None


def _tag(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _kids(el, name: str) -> list:
    return [c for c in el.iter() if _tag(c) == name] if el is not None else []


def _text(el, name: str = "t") -> str:
    """All text runs, without the reading aids Excel keeps for Japanese."""
    return "".join(t.text or "" for t in _kids(el, name) if not any(_tag(a) == "rPh" for a in t.iterancestors()))


def _md(rows: List[List[str]]) -> str:
    width = max(len(r) for r in rows)
    cells = [[c.replace("|", "\\|").replace("\n", " ").strip() for c in r] + [""] * (width - len(r)) for r in rows]
    return "\n".join(["| " + " | ".join(cells[0]) + " |", "|" + " --- |" * width] + ["| " + " | ".join(r) + " |" for r in cells[1:]])


# ── Excel ──────────────────────────────────────────────────────────────

def _formats(pkg: _Package) -> List[Tuple[str, int]]:
    """For each cell style: ("date" | "time" | "percent" | "", decimals)."""
    root = pkg.xml("xl/styles.xml")
    if root is None:
        return []
    codes = {int(n.get("numFmtId")): n.get("formatCode") or "" for n in _kids(root, "numFmt")}
    block = next((x for x in root if _tag(x) == "cellXfs"), None)
    out: List[Tuple[str, int]] = []
    for xf in block if block is not None else []:
        fid = int(xf.get("numFmtId") or 0)
        code = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|_.', "", codes.get(fid, "")).split(";")[0].lower()
        if fid in _PERCENT_IDS or "%" in code:
            m = re.search(r"\.([0#]+)", code)
            out.append(("percent", _PERCENT_IDS.get(fid, len(m.group(1)) if m else 0)))
        elif fid in _DATE_IDS or re.search(r"[yd]|h.*m|m.*s", code):
            out.append(("date" if fid not in (18, 19, 20, 21, 45, 46, 47) and (not code or re.search(r"[yd]", code)) else "time", 0))
        else:
            out.append(("", 0))
    return out


def _number(raw: str, how: Tuple[str, int], first_day: datetime) -> str:
    try:
        v = float(raw)
    except ValueError:
        return raw
    kind, places = how
    if kind == "percent":
        shown = f"{v * 100:.{places}f}"
        return shown + "%"
    if kind == "date" and 0 < v < 2_958_466:
        d = first_day + timedelta(days=v)
        return d.strftime("%Y-%m-%d") if v == int(v) else d.strftime("%Y-%m-%d %H:%M")
    if kind == "time" and 0 <= v < 1:
        s = round(v * 86400)
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}"
    # Excel keeps 15 digits; the rest is noise from binary arithmetic.
    s = f"{v:.12g}" if "e" not in f"{v:.12g}" else repr(v)
    whole, _, part = s.partition(".")
    if re.fullmatch(r"-?\d{5,}", whole):
        whole = f"{int(whole):,}"
    return whole + (f".{part}" if part else "")


def _column(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]*", ref.upper()).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(path: str) -> dict:
    pkg = _Package(path)
    with pkg.zip:
        book = pkg.xml("xl/workbook.xml")
        if book is None:
            raise OfficeError("This is not an Excel workbook.")
        rels = pkg.targets("xl/workbook.xml")
        shared_root = pkg.xml("xl/sharedStrings.xml")
        shared = [_text(si) for si in shared_root if _tag(si) == "si"] if shared_root is not None else []
        formats = _formats(pkg)
        old_mac = any(p.get("date1904") in ("1", "true") for p in _kids(book, "workbookPr"))
        first_day = datetime(1904, 1, 1) if old_mac else datetime(1899, 12, 30)
        pages: List[Tuple[int, str]] = []
        hidden: List[str] = []
        cut: List[str] = []
        for sheet in _kids(book, "sheet"):
            name = sheet.get("name") or "Sheet"
            if sheet.get("state") in ("hidden", "veryHidden"):
                hidden.append(name)
                continue
            root = pkg.xml(rels.get(sheet.get(f"{_REL}id"), ""))
            rows: List[Tuple[int, List[str]]] = []
            for r in _kids(root, "row"):
                if len(rows) >= MAX_ROWS:
                    cut.append(name)
                    break
                cells: Dict[int, str] = {}
                for pos, c in enumerate(x for x in r if _tag(x) == "c"):
                    col = _column(c.get("r")) if c.get("r") else pos
                    if col >= MAX_COLUMNS:
                        continue
                    kind = c.get("t")
                    v = next((x.text or "" for x in c if _tag(x) == "v"), "")
                    if kind == "s":
                        shown = shared[int(v)] if v.isdigit() and int(v) < len(shared) else ""
                    elif kind == "inlineStr":
                        shown = _text(c)
                    elif kind == "b":
                        shown = "TRUE" if v == "1" else "FALSE"
                    elif kind in ("str", "e", "d") or not v:
                        shown = v
                    else:
                        style = int(c.get("s") or 0)
                        shown = _number(v, formats[style] if style < len(formats) else ("", 0), first_day)
                    if shown.strip():
                        cells[col] = shown
                if cells:
                    rows.append((int(r.get("r") or len(rows) + 1), [cells.get(i, "") for i in range(max(cells) + 1)]))
            if rows:
                pages.append((len(pages) + 1, _sheet_text(name, rows)))
        return {"pages": pages, "title": pkg.title(), "hidden": hidden, "cut": cut}


def _sheet_text(name: str, rows: List[Tuple[int, List[str]]]) -> str:
    """Lines with a single cell are titles or notes. A run of wider rows is a table."""
    parts = [f"# {name}"]
    run: List[Tuple[int, List[str]]] = []

    def flush() -> None:
        if not run:
            return
        used = [i for i in range(max(len(r) for _, r in run)) if any(i < len(r) and r[i] for _, r in run)]
        table = [[r[i] if i < len(r) else "" for i in used] for _, r in run]
        if len(table) == 1:
            parts.append(", ".join(c for c in table[0] if c))
        for i in range(1, len(table), ROWS_PER_TABLE):
            if len(table) > ROWS_PER_TABLE + 1:
                parts.append(f"## {name}, rows {run[i][0]} to {run[min(i + ROWS_PER_TABLE, len(run)) - 1][0]}")
            parts.append(_md([table[0]] + table[i:i + ROWS_PER_TABLE]))
        run.clear()

    last = None
    for number, cells in rows:
        filled = [c for c in cells if c]
        if last is not None and number > last + 1:
            flush()
        if len(filled) == 1 and not run:
            parts.append(filled[0])
        else:
            run.append((number, cells))
        last = number
    flush()
    return "\n\n".join(parts)


# ── PowerPoint ─────────────────────────────────────────────────────────

def _paragraphs(body) -> List[str]:
    out = []
    for p in _kids(body, "p"):
        line = "".join((x.text or "") if _tag(x) == "t" else " " for x in p.iter() if _tag(x) in ("t", "br"))
        if line.strip():
            out.append(" ".join(line.split()))
    return out


def _shapes(tree) -> list:
    """Shapes in reading order of the file, going into groups. A group's fallback copy is skipped."""
    out = []
    for el in tree if tree is not None else []:
        t = _tag(el)
        if t in ("grpSp", "AlternateContent", "Choice"):
            out += _shapes(el)
        elif t in ("sp", "graphicFrame"):
            out.append(el)
    return out


def read_pptx(path: str) -> dict:
    pkg = _Package(path)
    with pkg.zip:
        deck = pkg.xml("ppt/presentation.xml")
        if deck is None:
            raise OfficeError("This is not a PowerPoint file.")
        rels = pkg.targets("ppt/presentation.xml")
        pages: List[Tuple[int, str]] = []
        empty: List[int] = []
        for n, ref in enumerate(_kids(deck, "sldId"), 1):
            part = rels.get(ref.get(f"{_REL}id"), "")
            root = pkg.xml(part)
            title, parts = "", []
            for shape in _shapes(next(iter(_kids(root, "spTree")), None)):
                if _tag(shape) == "graphicFrame":
                    rows = [[" ".join(_paragraphs(c)) for c in r if _tag(c) == "tc"] for r in _kids(shape, "tr")]
                    if rows:
                        parts.append(_md(rows))
                    continue
                role = next((x.get("type") for x in _kids(shape, "ph")), None)
                lines = _paragraphs(next(iter(_kids(shape, "txBody")), None))
                if role in ("sldNum", "ftr", "dt") or not lines:
                    continue
                if role in ("title", "ctrTitle") and not title:
                    title = " ".join(lines)
                else:
                    parts.append("\n".join(lines))
            notes = next((t for t in pkg.targets(part).values() if "/notesSlides/" in t), None)
            if notes:
                said = [ln for s in _shapes(next(iter(_kids(pkg.xml(notes), "spTree")), None))
                        if next((x.get("type") for x in _kids(s, "ph")), None) == "body" for ln in _paragraphs(s)]
                if said:
                    parts.append("Speaker notes: " + "\n".join(said))
            if title or parts:
                pages.append((n, "\n\n".join([f"# {title or f'Slide {n}'}"] + parts)))
            else:
                empty.append(n)
        return {"pages": pages, "title": pkg.title(), "empty": empty, "slides": len(_kids(deck, "sldId"))}
