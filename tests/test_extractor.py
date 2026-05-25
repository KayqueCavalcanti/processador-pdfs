"""Testa a lógica de extração sem depender de Tesseract ou arquivos reais."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.ocr.extractor import _NATIVE_TEXT_THRESHOLD, extract_pages


def _make_fake_doc(text: str, with_pixmap: bool = False) -> MagicMock:
    page = MagicMock()
    page.get_text.return_value = text

    if with_pixmap:
        pix = MagicMock()
        pix.samples = b"\x00" * 9
        pix.width = 1
        pix.height = 1
        page.get_pixmap.return_value = pix

    doc = MagicMock()
    doc.__len__.return_value = 1
    doc.load_page.return_value = page
    doc.__enter__.return_value = doc
    doc.__exit__.return_value = False
    return doc


@patch("pathlib.Path.read_bytes", return_value=b"fake-pdf-bytes")
@patch("src.ocr.extractor.fitz.open")
def test_uses_native_text_when_rich_enough(mock_fitz_open, _mock_read):
    rich_text = "A" * (_NATIVE_TEXT_THRESHOLD + 1)
    mock_fitz_open.return_value = _make_fake_doc(rich_text)

    pages, method = extract_pages("/fake/path.pdf")

    assert pages == [rich_text]
    assert method == "native"


@patch("src.ocr.extractor.pytesseract.image_to_string", return_value="ocr result")
@patch("src.ocr.extractor.Image.frombytes")
@patch("pathlib.Path.read_bytes", return_value=b"fake-pdf-bytes")
@patch("src.ocr.extractor.fitz.open")
def test_falls_back_to_ocr_for_sparse_pages(mock_fitz_open, _mock_read, _mock_img, _mock_tess):
    mock_fitz_open.return_value = _make_fake_doc("", with_pixmap=True)

    pages, method = extract_pages("/fake/scan.pdf")

    assert pages == ["ocr result"]
    assert method == "mixed"
