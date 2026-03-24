FROM python:3.11-slim

WORKDIR /app

# Install curl for healthcheck
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
RUN pip install --no-cache-dir -e .

COPY . .

# Create data directory for SQLite
RUN mkdir -p /app/data

# Run migrations + start server
CMD ["sh", "-c", "alembic upgrade head && uvicorn locksim.main:app --host 0.0.0.0 --port 3001"]
