FROM python:3.10-slim

WORKDIR /app

# Install system dependencies for ODBC/SQL Server
RUN apt-get update && apt-get install -y \
    unixodbc \
    unixodbc-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements.txt pyproject.toml ./

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application (NOT .env file)
COPY app/ ./app
COPY tests/ ./tests
COPY conftest.py ./

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:/ || exit 1

# Start Uvicorn - Render injects PORT env variable
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port "]
