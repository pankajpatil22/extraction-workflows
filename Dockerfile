FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.8.22 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then SSL_CERT_FILE=/run/secrets/build_ca uv sync --frozen --no-dev; else uv sync --frozen --no-dev; fi
COPY app ./app
COPY integrations ./integrations
COPY examples ./examples
COPY migrations ./migrations
COPY alembic.ini ./
RUN useradd --uid 10001 --create-home engine && mkdir -p /data/artifacts && chown -R engine:engine /data /app
USER engine
CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
