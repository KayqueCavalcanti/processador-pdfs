from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiosqlite
import structlog

from src.config import settings
from src.database import DB_PATH

log = structlog.get_logger()


async def delete_old_uploads(uploads_dir: Path) -> int:
    """
    Remove arquivos de uploads cujos jobs foram concluídos (done/failed)
    há mais de `upload_retention_days` dias.
    Retorna o número de arquivos deletados.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.upload_retention_days)
    deleted = 0

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT file_path FROM jobs
            WHERE status IN ('done', 'failed')
              AND completed_at IS NOT NULL
              AND completed_at < ?
            """,
            (cutoff.isoformat(),),
        ) as cursor:
            rows = await cursor.fetchall()

    for row in rows:
        path = Path(row["file_path"])
        if path.exists() and path.is_relative_to(uploads_dir):
            path.unlink()
            log.info("cleanup.deleted", path=str(path))
            deleted += 1

    return deleted


async def run_cleanup_loop(uploads_dir: Path, interval_seconds: int = 3600) -> None:
    """Loop infinito que executa a limpeza a cada `interval_seconds`."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            n = await delete_old_uploads(uploads_dir)
            if n:
                log.info("cleanup.cycle_done", deleted=n)
        except Exception as exc:
            log.warning("cleanup.error", error=str(exc))
