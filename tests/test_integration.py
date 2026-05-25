"""
Testes de integração — validam o fluxo completo:
  API → RabbitMQ → Worker → OCR → SQLite → resposta via API

Pré-requisito: RabbitMQ rodando em localhost:5672 (WSL: service rabbitmq-server start)
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.api import app
from src.config import settings
from src.worker import consume_one
from tests.conftest import rabbitmq_required

HEADERS = {"X-API-Key": settings.api_key}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_rejeita_sem_api_key(test_db, uploads_dir, sample_pdf):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        with open(sample_pdf, "rb") as f:
            resp = await client.post(
                "/jobs",
                files={"file": ("sample.pdf", f, "application/pdf")},
            )

    assert resp.status_code == 403


@pytest.mark.asyncio
@pytest.mark.integration
async def test_rejeita_arquivo_nao_pdf(test_db, uploads_dir):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/jobs",
            files={"file": ("documento.txt", b"conteudo", "text/plain")},
            headers=HEADERS,
        )

    assert resp.status_code == 400
    assert "pdf" in resp.json()["detail"].lower()


@pytest.mark.asyncio
@pytest.mark.integration
async def test_rejeita_arquivo_grande(test_db, uploads_dir, tmp_path):
    pdf_gigante = tmp_path / "grande.pdf"
    pdf_gigante.write_bytes(b"%PDF-1.4" + b"x" * (21 * 1024 * 1024))

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        with open(pdf_gigante, "rb") as f:
            resp = await client.post(
                "/jobs",
                files={"file": ("grande.pdf", f, "application/pdf")},
                headers=HEADERS,
            )

    assert resp.status_code == 413


@pytest.mark.asyncio
@pytest.mark.integration
@rabbitmq_required
async def test_fluxo_completo_ocr(test_db, uploads_dir, sample_pdf):
    """
    Fluxo ponta a ponta:
      1. Submete PDF via API
      2. Worker consome e extrai texto
      3. Resultado está persistido e acessível via API
    """
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        with open(sample_pdf, "rb") as f:
            resp = await client.post(
                "/jobs",
                files={"file": ("sample.pdf", f, "application/pdf")},
                headers=HEADERS,
            )

    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    assert resp.json()["status"] == "pending"

    processed = await consume_one(timeout=10.0)
    assert processed, "Worker não encontrou mensagem na fila dentro do timeout"

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(f"/jobs/{job_id}", headers=HEADERS)

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "done"
    assert data["page_count"] == 1
    assert data["method"] == "native"
    assert "integracao" in data["full_text"].lower()


@pytest.mark.asyncio
@pytest.mark.integration
async def test_job_inexistente_retorna_404(test_db, uploads_dir):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/jobs/id-que-nao-existe", headers=HEADERS)

    assert resp.status_code == 404
