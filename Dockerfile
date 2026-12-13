FROM node:22-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=7860

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY scripts/ ./scripts/
COPY data/ ./data/
COPY run.py main.py README.md ./
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Ensure non-root writable permissions for SQLite data directory
RUN chmod -R 775 /app/data && chown -R 1000:1000 /app/data

EXPOSE 7860
CMD ["sh", "-c", "python run.py --host 0.0.0.0 --port ${PORT:-7860}"]
