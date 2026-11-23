# Pinned minor version; never use the `latest` tag.
FROM python:3.11-slim-bookworm

WORKDIR /app

# Tesseract + language packs for OCR fallback, Poppler for PDF rendering,
# curl for the compose-level healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-spa tesseract-ocr-deu \
        poppler-utils curl \
    && rm -rf /var/lib/apt/lists/*

# Installed before copying source so code changes do not reinstall dependencies.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN useradd --create-home --uid 1000 appuser \
    && chown -R appuser:appuser /app
# Data directories are bind-mounted from the host (different uid).
# Ensure appuser can write to them at runtime.
RUN mkdir -p /app/data/reports /app/data/processed /app/data/incoming \
    && chmod 777 /app/data/reports /app/data/processed /app/data/incoming
USER appuser

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]