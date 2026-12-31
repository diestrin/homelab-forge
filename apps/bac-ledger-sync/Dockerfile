# Build context: repository root (mirrors apps/family-agile-sync/Dockerfile).
FROM python:3.12-slim AS runtime

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

# poppler-utils: pdftotext -layout, which the statement parsers rely on.
RUN apt-get update && \
    apt-get install -y --no-install-recommends poppler-utils && \
    rm -rf /var/lib/apt/lists/*

RUN addgroup --system --gid 1001 app && \
    adduser --system --uid 1001 --ingroup app app

COPY apps/bac-ledger-sync/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY apps/bac-ledger-sync/src ./src

USER app
ENTRYPOINT ["python", "-m", "bac_ledger_sync"]
CMD ["notices"]
