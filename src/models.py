from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, computed_field


class JobStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class PDFJob(BaseModel):
    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    file_path: str
    original_name: str
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: JobStatus = JobStatus.PENDING


class OCRResult(BaseModel):
    job_id: str
    pages: list[str]
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    method: str

    @computed_field
    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def full_text(self) -> str:
        return "\n\n".join(self.pages)


class JobResponse(BaseModel):
    """Schema de resposta da API — espelha a tabela jobs do SQLite."""

    job_id: str
    original_name: str
    file_path: str
    status: str
    submitted_at: str
    completed_at: str | None = None
    page_count: int | None = None
    method: str | None = None
    full_text: str | None = None
    error: str | None = None
