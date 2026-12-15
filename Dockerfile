# Use a lightweight Python image.
FROM python:3.14-slim

# Set the application working directory.
WORKDIR /app

# Prevent Python from writing bytecode files.
ENV PYTHONDONTWRITEBYTECODE=1

# Ensure Python logs are sent directly to the terminal.
ENV PYTHONUNBUFFERED=1

# Install Python dependencies first for better build caching.
COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy application code and database migrations.
COPY app/ ./app/
COPY alembic/ ./alembic/
COPY alembic.ini .

# Create the directory used by the persistent SQLite volume.
RUN mkdir -p /app/data

# FastAPI listens on port 8000.
EXPOSE 8000

# Apply database migrations before starting the API.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
