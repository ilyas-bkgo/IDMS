FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng tesseract-ocr-fra tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ backend/
COPY frontend/ frontend/

RUN mkdir -p /app/data && chown 1000:1000 /app/data
USER 1000:1000
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && exec uvicorn --app-dir backend main:app --host 127.0.0.1 --port 8000 --no-proxy-headers"]
