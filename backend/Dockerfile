# Slim stateless production image for Google Cloud Run / Hugging Face Spaces / Render
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

# Minimal system binaries for Graphviz diagrams, FFmpeg video muxing, and DejaVu fonts
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    graphviz \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as non-root user for container security
RUN useradd --create-home --shell /bin/bash appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

# Cloud Run injects $PORT; default 8080 works across Cloud Run, Render, and HF Spaces (7860 override via ENV)
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
