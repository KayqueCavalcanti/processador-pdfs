from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import aio_pika
import structlog
from fastapi import Depends, FastAPI, File, HTTPException, Security, UploadFile
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from src.cleanup import run_cleanup_loop
from src.config import settings
from src.database import create_job, get_job, init_db
from src.models import JobResponse, PDFJob
from src.producer import publish_job
from src.topology import setup_topology

log = structlog.get_logger()

UPLOADS_DIR = Path("uploads")

_api_key_header = APIKeyHeader(name="X-API-Key")


def require_api_key(key: str = Security(_api_key_header)) -> None:
    if key != settings.api_key:
        raise HTTPException(status_code=403, detail="API key inválida")


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOADS_DIR.mkdir(exist_ok=True)
    await init_db()

    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        await setup_topology(channel)

    cleanup_task = asyncio.create_task(run_cleanup_loop(UPLOADS_DIR))
    log.info("api.ready")
    yield
    cleanup_task.cancel()


app = FastAPI(title="Processador de PDFs", lifespan=lifespan)


@app.post("/jobs", response_model=JobResponse, status_code=202)
async def submit_job(
    file: UploadFile = File(...),
    _: None = Depends(require_api_key),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Envie um arquivo .pdf")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Arquivo vazio")

    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"Arquivo excede o limite de {settings.max_upload_mb}MB",
        )

    # Path.name descarta qualquer componente de diretório (ex: ../../etc/passwd)
    safe_name = Path(file.filename).name
    dest = UPLOADS_DIR / safe_name
    dest.write_bytes(content)

    job = PDFJob(file_path=str(dest.resolve()), original_name=safe_name)
    await create_job(job)
    await publish_job(job)

    log.info("api.job_submitted", job_id=job.job_id, file=safe_name)
    return JobResponse(
        job_id=job.job_id,
        original_name=job.original_name,
        file_path=str(dest),
        status=job.status.value,
        submitted_at=job.submitted_at.isoformat(),
    )


@app.get("/jobs/{job_id}", response_model=JobResponse)
async def get_job_status(job_id: str, _: None = Depends(require_api_key)):
    job = await get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    return job


@app.get("/health")
async def health():
    return JSONResponse({"status": "ok"})
