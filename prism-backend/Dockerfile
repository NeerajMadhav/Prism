# PRISM backend: API, WebSocket and scheduled jobs in one process.
# Build: docker build -t prism-backend prism-backend
# Normally started by ../docker-compose.yml. Settings come from the environment, never the image.

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# Dependencies before the code, so a code change does not install them again.
COPY pyproject.toml ./
RUN mkdir src && pip install --no-cache-dir . && rm -rf build *.egg-info

COPY src ./src

RUN useradd --system --no-create-home prism
USER prism

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "30"]
