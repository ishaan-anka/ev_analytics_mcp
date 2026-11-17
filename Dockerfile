FROM python:3.11-slim

RUN pip install --no-cache-dir uv

WORKDIR /app

# Install dependencies first so code changes don't bust this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen

COPY config.py snowflake_client.py sql_guard.py audit.py server.py ./
COPY catalog ./catalog

# Private key and .env are mounted at runtime, never baked into the image.
CMD ["uv", "run", "python", "server.py"]
