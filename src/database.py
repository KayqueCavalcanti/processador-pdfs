from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from src.models import JobResponse, JobStatus, OCRResult, PDFJob

DB_PATH = Path("processador.db")


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                job_id        TEXT PRIMARY KEY,
                original_name TEXT NOT NULL,
                file_path     TEXT NOT NULL,
                status        TEXT NOT NULL DEFAULT 'pending',
                submitted_at  TEXT NOT NULL,
                completed_at  TEXT,
                page_count    INTEGER,
                method        TEXT,
                full_text     TEXT,
                error         TEXT
            )
        """)
        await db.commit()


async def create_job(job: PDFJob) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO jobs (job_id, original_name, file_path, status, submitted_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                job.job_id,
                job.original_name,
                job.file_path,
                job.status.value,
                job.submitted_at.isoformat(),
            ),
        )
        await db.commit()


async def update_job_done(job_id: str, result: OCRResult) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE jobs
            SET status = ?, completed_at = ?, page_count = ?, method = ?, full_text = ?
            WHERE job_id = ?
            """,
            (
                JobStatus.DONE.value,
                result.completed_at.isoformat(),
                result.page_count,
                result.method,
                result.full_text,
                job_id,
            ),
        )
        await db.commit()


async def update_job_failed(job_id: str, error: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE jobs
            SET status = ?, error = ?, completed_at = ?
            WHERE job_id = ?
            """,
            (
                JobStatus.FAILED.value,
                error,
                datetime.now(timezone.utc).isoformat(),
                job_id,
            ),
        )
        await db.commit()


async def get_job(job_id: str) -> JobResponse | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
        ) as cursor:
            row = await cursor.fetchone()

    if row is None:
        return None
    return JobResponse(**dict(row))
