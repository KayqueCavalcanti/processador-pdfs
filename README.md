# Async PDF OCR Processor

A production-grade asynchronous PDF processing system built with Python. Accepts PDF uploads via a REST API, queues them for processing through RabbitMQ, and extracts text using native parsing with an automatic OCR fallback for scanned documents.

---

## Architecture

```
┌─────────────┐     POST /jobs      ┌─────────────┐     AMQP      ┌─────────────┐
│   Client    │ ─────────────────►  │  FastAPI    │ ────────────► │  RabbitMQ   │
│             │                     │  REST API   │               │             │
│  curl/HTTP  │ ◄─────────────────  │  + SQLite   │               │  pdf.ocr    │
│             │   job_id (202)      └─────────────┘               └──────┬──────┘
└─────────────┘                                                           │
                                                                          │ consume
                                                                          ▼
                                                                   ┌─────────────┐
                                                                   │   Worker    │
                                                                   │             │
                                                                   │  PyMuPDF    │
                                                                   │  +Tesseract │
                                                                   └──────┬──────┘
                                                                          │
                                                               ┌──────────┴──────────┐
                                                               │                     │
                                                          text found            no text (image)
                                                               │                     │
                                                          native extract         OCR (Tesseract)
                                                               │                     │
                                                               └──────────┬──────────┘
                                                                          │
                                                                   ┌──────▼──────┐
                                                                   │   SQLite    │
                                                                   │  (result)   │
                                                                   └─────────────┘
```

### Queue Topology

```
pdf.exchange ──► [pdf.ocr] ──[nack]──► pdf.dlx ──► [pdf.retry] (TTL) ──► pdf.exchange
                                                └──► [pdf.failed] (permanent DLQ)

Retry backoff: 30s → 60s → 120s (exponential via per-message TTL header)
Max attempts:  3 (configurable via MAX_RETRIES)
DLQ retention: 7 days
```

Failed messages cycle through `pdf.retry` with exponential TTL. After exhausting retries, messages are routed to `pdf.failed` for manual inspection or replay.

---

## Tech Stack

| Layer | Technology |
|---|---|
| API | FastAPI + Uvicorn |
| Queue | RabbitMQ via aio-pika |
| PDF parsing | PyMuPDF (fitz) |
| OCR | Tesseract 5 via pytesseract |
| Database | SQLite via aiosqlite |
| Validation | Pydantic v2 |
| Testing | pytest + pytest-asyncio |

---

## Features

- **Async end-to-end** — API, queue consumer, and database operations are fully async
- **Smart extraction** — uses native text extraction first; falls back to OCR only for image-based pages
- **Memory-efficient** — PDF pages are processed one at a time via generators; pixmaps freed immediately after use
- **Resilient delivery** — dead letter queue with exponential backoff retry (30s / 60s / 120s)
- **API key authentication** — all endpoints protected via `X-API-Key` header
- **Upload limits** — configurable max file size (default 20MB)
- **Path traversal protection** — filenames sanitized on upload
- **Automatic cleanup** — background task removes processed PDFs after configurable retention period
- **Integration tested** — full end-to-end test: API → queue → worker → OCR → database

---

## Getting Started

### Prerequisites

- Python 3.10+
- RabbitMQ 3.x
- Tesseract OCR 5.x

**RabbitMQ via WSL (Windows):**
```bash
apt-get install -y rabbitmq-server
service rabbitmq-server start
```

**Tesseract on Windows:**
Download the installer from [UB-Mannheim/tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and add to PATH.

### Installation

```bash
git clone https://github.com/your-username/processador-pdfs.git
cd processador-pdfs

pip install -r requirements.txt

cp .env.example .env
# Edit .env with your settings
```

### Configuration

| Variable | Description | Default |
|---|---|---|
| `RABBITMQ_URL` | RabbitMQ connection string | `amqp://guest:guest@localhost:5672/` |
| `API_KEY` | Secret key for API authentication | — |
| `MAX_UPLOAD_MB` | Maximum PDF size in MB | `20` |
| `UPLOAD_RETENTION_DAYS` | Days before processed files are deleted | `7` |
| `MAX_RETRIES` | Max processing attempts before DLQ | `3` |
| `TESSERACT_CMD` | Path to tesseract binary | `/usr/bin/tesseract` |
| `OCR_LANG` | Tesseract language(s) | `por+eng` |

### Running

Start each component in a separate terminal:

```bash
# API server
python -m uvicorn src.api:app --reload --port 8000

# Worker
python -m src.worker
```

---

## API Reference

### Submit a PDF

```
POST /jobs
Header: X-API-Key: <your-key>
Body:   multipart/form-data  { file: <pdf> }
```

```bash
curl -X POST http://localhost:8000/jobs \
  -H "X-API-Key: your-key" \
  -F "file=@document.pdf"
```

**Response `202 Accepted`:**
```json
{
  "job_id": "ee201719-e430-40af-8044-0c56a6186874",
  "status": "pending",
  "original_name": "document.pdf",
  "submitted_at": "2026-05-25T11:37:37.577080+00:00"
}
```

### Query Result

```
GET /jobs/{job_id}
Header: X-API-Key: <your-key>
```

```bash
curl http://localhost:8000/jobs/ee201719-e430-40af-8044-0c56a6186874 \
  -H "X-API-Key: your-key"
```

**Response `200 OK` (when done):**
```json
{
  "job_id": "ee201719-e430-40af-8044-0c56a6186874",
  "status": "done",
  "page_count": 3,
  "method": "native",
  "full_text": "Extracted text content...",
  "completed_at": "2026-05-25T11:37:40.123456+00:00"
}
```

**Status values:** `pending` → `processing` → `done` | `failed`

**Method values:** `native` (text PDF) · `mixed` (some pages required OCR)

### Health Check

```
GET /health
```

---

## Running Tests

```bash
# All tests (requires RabbitMQ for the integration test)
python -m pytest tests/ -v

# Skip tests that require RabbitMQ
python -m pytest tests/ -v -m "not integration"
```

The integration test spins up a real end-to-end flow: submits a PDF via the API, triggers the worker, and asserts the extracted text is persisted in the database. Tests that require RabbitMQ are automatically skipped if it is not reachable.

---

## Project Structure

```
processador-pdfs/
├── src/
│   ├── api.py          # FastAPI app — endpoints, auth, file upload
│   ├── worker.py       # RabbitMQ consumer — OCR pipeline, retry logic
│   ├── producer.py     # Publishes jobs to the queue
│   ├── topology.py     # Declares RabbitMQ exchanges and queues
│   ├── database.py     # SQLite operations via aiosqlite
│   ├── cleanup.py      # Background task — deletes old uploaded files
│   ├── config.py       # Settings via pydantic-settings (.env)
│   ├── models.py       # Pydantic schemas — PDFJob, OCRResult, JobResponse
│   └── ocr/
│       └── extractor.py  # PDF text extraction + Tesseract fallback
├── tests/
│   ├── conftest.py         # Shared fixtures — isolated DB, uploads dir, sample PDF
│   ├── test_extractor.py   # Unit tests — extraction logic (no Tesseract required)
│   └── test_integration.py # Integration tests — full API → worker → DB flow
├── uploads/            # Uploaded PDFs (auto-cleaned after retention period)
├── docker-compose.yml  # RabbitMQ for local development
├── requirements.txt
└── .env.example
```

---

## Design Decisions

**Per-message TTL for retry backoff** — instead of declaring multiple delay queues, each retry message carries its own `expiration` header. This allows exponential backoff (30s, 60s, 120s) with a single `pdf.retry` queue.

**Native extraction before OCR** — PyMuPDF extracts text directly from the PDF structure when available. Tesseract is only invoked for pages below a character threshold, avoiding unnecessary compute on text-based PDFs.

**Generator-based page processing** — pages are yielded one at a time and pixmaps are freed explicitly (`del pix`) after conversion. A 500-page PDF never holds more than one rasterized page in memory simultaneously.

**SQLite for persistence** — chosen for zero infrastructure overhead. The schema and queries are standard SQL; swapping to PostgreSQL requires only changing the connection string and driver.

---

## License

MIT
