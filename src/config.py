from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    max_retries: int = 3
    retry_base_delay_ms: int = 30_000  # 30s base; multiplicado por tentativa
    tesseract_cmd: str = "/usr/bin/tesseract"
    ocr_lang: str = "por+eng"

    api_key: str = "troque-esta-chave"
    max_upload_mb: int = 20
    upload_retention_days: int = 7

    # Nomes das exchanges e filas — centralizados para não ficarem espalhados
    exchange_main: str = "pdf.exchange"
    exchange_dlx: str = "pdf.dlx"
    queue_ocr: str = "pdf.ocr"
    queue_retry: str = "pdf.retry"
    queue_failed: str = "pdf.failed"
    routing_key: str = "ocr"


settings = Settings()
