FROM python:3.11-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app

ENV PYTHONUNBUFFERED=1

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY url_shortener ./url_shortener

EXPOSE 8080

CMD [".venv/bin/uvicorn", "url_shortener.app:app", "--host", "0.0.0.0", "--port", "8080"]
