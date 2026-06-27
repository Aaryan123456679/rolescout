FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml .
COPY src ./src
COPY config ./config
RUN pip install --no-cache-dir -e .

# Persisted across runs via volumes
VOLUME ["/app/data", "/app/output", "/app/logs"]

# Default: one full run (schedule externally via host cron / k8s CronJob / compose)
ENTRYPOINT ["rolescout"]
CMD ["run"]
