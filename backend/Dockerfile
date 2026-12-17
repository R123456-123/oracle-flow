FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /build

RUN python -m venv "$VIRTUAL_ENV"

COPY pyproject.toml readme.md alembic.ini ./
COPY backend ./backend
COPY alembic ./alembic

RUN pip install --upgrade pip \
    && pip install .

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app/backend

RUN groupadd --system app \
    && useradd --system --gid app --create-home app

COPY --from=builder /opt/venv /opt/venv
COPY backend /app/backend
COPY --from=builder /build/alembic.ini /app/alembic.ini
COPY --from=builder /build/alembic /app/alembic

USER app

EXPOSE 8000

CMD ["sh", "-c", "cd /app && if [ -n \"$DATABASE_URL\" ]; then python -m alembic upgrade head; fi && cd /app/backend && exec python -m uvicorn main:app --host 0.0.0.0 --port 8000"]
