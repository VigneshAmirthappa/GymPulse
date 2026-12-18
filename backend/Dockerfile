FROM python:3.12-slim

WORKDIR /code

# Install dependencies first, so Docker can reuse this layer when only the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
# Database migrations: run them with  docker compose exec api alembic upgrade head
COPY alembic.ini .
COPY alembic ./alembic

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
