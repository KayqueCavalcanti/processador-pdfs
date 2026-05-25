from __future__ import annotations

import socket
from pathlib import Path

import fitz
import pytest
import pytest_asyncio

import src.api as api_mod
import src.database as db_mod
from src.database import init_db


def _rabbitmq_running() -> bool:
    try:
        with socket.create_connection(("localhost", 5672), timeout=1):
            return True
    except OSError:
        return False


rabbitmq_required = pytest.mark.skipif(
    not _rabbitmq_running(),
    reason="RabbitMQ não está rodando em localhost:5672",
)


@pytest_asyncio.fixture
async def test_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Banco SQLite isolado para cada teste."""
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    await init_db()
    return db_path


@pytest_asyncio.fixture
async def uploads_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Diretório de uploads isolado para cada teste."""
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(api_mod, "UPLOADS_DIR", uploads)
    return uploads


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    """PDF simples com texto nativo conhecido."""
    pdf_path = tmp_path / "sample.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Texto de integracao para teste automatizado.")
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path
