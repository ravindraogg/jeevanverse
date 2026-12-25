FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Build context is the repository root so policy PDFs and V2 model artifacts can
# be packaged into the image alongside the backend application.
COPY backend/pyproject.toml ./
COPY backend/app ./app
COPY backend/scripts ./scripts
RUN pip install --no-cache-dir ".[ml]"

COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY dataset/policies ./dataset/policies
COPY ml/artifacts_v2 ./ml/artifacts_v2

EXPOSE 8000

# Migrations are idempotent and make a SQLite backup before upgrading.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
