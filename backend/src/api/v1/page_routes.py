"""
Page images and highlighted regions for cited passages (PDFs).

GET  /documents/{id}/pages/{n}.png      render page n (1-based) as PNG
POST /documents/{id}/pages/{n}/locate   {"text": "..."} -> rectangles (0..1, top-left origin)

Located on demand from the stored original, so documents indexed before this
feature get highlights too. Same access rules as downloading the file.
"""

from __future__ import annotations

import asyncio
import io
import os
import re
from typing import List

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from src.api.v1.ingestion_routes import _get_owned
from src.core.config import settings
from src.core.dependency_injection import CurrentUser, DbSession
from src.ingestion.pdf_layout import PDFIUM

router = APIRouter()


def _pdf_path(doc, document_id: str) -> str:
    if (doc.file_type or "").lower() != "pdf":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Page images are available for PDFs only")
    path = os.path.join(settings.upload_dir, f"{document_id}.pdf")
    if not os.path.exists(path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Original file not found")
    return path


def _open_page(path: str, n: int):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(path)
    if n < 1 or n > len(pdf):
        pdf.close()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such page")
    return pdf, pdf[n - 1]


def _render(path: str, n: int, scale: float) -> bytes:
    with PDFIUM:
        pdf, page = _open_page(path, n)
        try:
            img = page.render(scale=max(0.5, min(scale, 3.0))).to_pil()
        finally:
            pdf.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=4)
    return buf.getvalue()


@router.get("/documents/{document_id}/pages/{n}.png")
async def page_image(document_id: str, n: int, db: DbSession, user: CurrentUser, scale: float = 1.6):
    doc = await _get_owned(db, user, document_id)
    png = await asyncio.to_thread(_render, _pdf_path(doc, document_id), n, scale)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


class LocateIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=8000)


def _phrases(text: str) -> List[str]:
    """Searchable pieces of a passage: sentences, lines and table rows, without repeats."""
    out, seen = [], set()
    for line in text.splitlines():
        if re.fullmatch(r"[|\s:-]*", line):
            continue
        pieces = [line] if line.strip().startswith("|") else re.split(r"(?<=[.!?;])\s+", line)
        for p in pieces:
            key = _squash(p)
            if len(key) >= 12 and key not in seen:
                seen.add(key)
                out.append(key)
    return out[:60]


def _squash(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def _find(path: str, n: int, text: str) -> tuple[float, float, List[List[float]]]:
    """One padded box per text line of each phrase found."""
    # Match on letters and digits only, so line breaks, hyphens and table bars never get in the way.
    with PDFIUM:
        pdf, page = _open_page(path, n)
        try:
            width, height = page.get_size()
            tp = page.get_textpage()
            letters, index = [], []
            for i, ch in enumerate(_chars(tp)):
                for c in ch.lower():
                    if c.isalnum():
                        letters.append(c)
                        index.append(i)
            hay = "".join(letters)
            boxes: List[List[float]] = []
            for key in _phrases(text):
                at = hay.find(key)
                if at < 0 and len(key) > 70:                # the passage may start or stop mid-sentence
                    for part in (key[:60], key[-60:]):
                        at = hay.find(part)
                        if at >= 0:
                            key = part
                            break
                if at < 0:
                    continue
                first, last = index[at], index[at + len(key) - 1]
                # merged phrase by phrase: two columns side by side must not become one wide box
                boxes.extend(_merge_lines([list(tp.get_rect(k)) for k in range(tp.count_rects(first, last - first + 1))]))
            tp.close()
        finally:
            pdf.close()
    return width, height, boxes


def _chars(tp) -> List[str]:
    import pypdfium2.raw as raw
    return [chr(raw.FPDFText_GetUnicode(tp, i)) for i in range(tp.count_chars())]


@router.post("/documents/{document_id}/pages/{n}/locate")
async def locate(document_id: str, n: int, body: LocateIn, db: DbSession, user: CurrentUser):
    doc = await _get_owned(db, user, document_id)
    width, height, boxes = await asyncio.to_thread(_find, _pdf_path(doc, document_id), n, body.text)
    rects = [[round(l / width, 4), round(1 - t / height, 4), round(r / width, 4), round(1 - b / height, 4)]
             for l, b, r, t in boxes[:80]]
    return {"page": n, "width": width, "height": height, "rects": rects, "found": bool(rects)}


def _merge_lines(boxes: List[List[float]]) -> List[List[float]]:
    """Glyph boxes -> one padded box per text line (like a marker stroke)."""
    lines: List[List[float]] = []
    for l, b, r, t in sorted(boxes, key=lambda x: (-x[3], x[0])):
        mid = (b + t) / 2
        for line in lines:
            if line[1] - 2 <= mid <= line[3] + 2:
                line[0], line[1], line[2], line[3] = min(line[0], l), min(line[1], b), max(line[2], r), max(line[3], t)
                break
        else:
            lines.append([l, b, r, t])
    padded = []
    for l, b, r, t in lines:
        h = max(t - b, 6.0)
        padded.append([l - 2, b - h * 0.3, r + 2, t + h * 0.3])
    return padded[:40]
