# Single image: builds the dashboard, then serves API + dashboard + mock bank from FastAPI on :8000.
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AEGIS_RUNTIME_DIR=/app/runtime AEGIS_SECRETS_DIR=/app/secrets
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY scripts/ scripts/
COPY agents/ agents/
COPY data/ data/
COPY models/ models/
COPY results/ results/
COPY docs/ docs/
COPY --from=web /web/dist frontend/dist
RUN useradd -m aegis && mkdir -p /app/runtime /app/secrets /app/agents/.keys && chown -R aegis /app/runtime /app/secrets /app/agents/.keys
USER aegis
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.api.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
