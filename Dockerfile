# YANDOW AI (ญาณดาว) — Production Dockerfile for Google Cloud Run
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    YANDOW_CHROME_PATH=/usr/bin/chromium \
    PORT=8080

# Install Chromium + Thai fonts for crisp PNG Card & A4 PDF rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    fonts-thai-tlwg \
    fonts-noto-core \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY yandow ./yandow

# Cloud Run listens on $PORT (default 8080)
EXPOSE 8080
CMD ["sh", "-c", "uvicorn yandow.api.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
