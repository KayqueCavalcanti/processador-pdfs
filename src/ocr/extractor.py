"""
Extração de texto de PDFs com fallback para OCR página a página.

Estratégia de memória:
- fitz.open() com stream=bytes mantém o buffer no heap Python, sem arquivo temporário.
- Cada página é carregada individualmente via gerador — nunca mais de uma em memória.
- Pixmap é deletado explicitamente após conversão para liberar memória nativa (C heap).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import fitz  # pymupdf
import pytesseract
from PIL import Image

from src.config import settings

pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

_NATIVE_TEXT_THRESHOLD = 30


@dataclass(slots=True)
class _PageResult:
    text: str
    used_ocr: bool


def extract_pages(pdf_path: str | Path) -> tuple[list[str], str]:
    """Retorna (textos por página, método: 'native' | 'mixed')."""
    raw = Path(pdf_path).read_bytes()

    with fitz.open(stream=raw, filetype="pdf") as doc:
        results = list(_iter_pages(doc))

    pages = [r.text for r in results]
    method = "mixed" if any(r.used_ocr for r in results) else "native"
    return pages, method


def _iter_pages(doc: fitz.Document) -> Iterator[_PageResult]:
    for page_num in range(len(doc)):
        page = doc.load_page(page_num)
        text = page.get_text("text").strip()

        if len(text) >= _NATIVE_TEXT_THRESHOLD:
            yield _PageResult(text=text, used_ocr=False)
        else:
            yield _PageResult(text=_ocr_page(page), used_ocr=True)


def _ocr_page(page: fitz.Page, dpi: int = 300) -> str:
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=mat, alpha=False)

    try:
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return pytesseract.image_to_string(
            img,
            lang=settings.ocr_lang,
            config="--psm 3",
        ).strip()
    finally:
        del pix
