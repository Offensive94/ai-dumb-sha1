FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN useradd --create-home --uid 10001 gremlin

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

COPY config.yaml personas.example.yaml ./
RUN mkdir -p /app/data && chown -R gremlin:gremlin /app

USER gremlin
CMD ["python", "-m", "gremlin"]
