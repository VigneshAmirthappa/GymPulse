# This file can build two images from the same code:
#   local  for docker compose (the default). Volumes keep the rules and the ML files.
#   cloud  for Cloud Run, which has no volumes. The files are packed inside the image.

# The part that both images share
FROM python:3.12-slim AS base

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

# For Cloud Run:  docker build --target cloud -t gympulse-api:cloud backend
# Changes to these files on the live site are lost when it restarts. To update them for good,
# train or upload on your computer, copy the new files here, and deploy again:
#   docker compose cp api:/code/ml_models/. backend/demo_data/ml_models
#   docker compose cp api:/code/chroma_db/. backend/demo_data/chroma_db
FROM base AS cloud
COPY demo_data/ml_models ./ml_models
COPY demo_data/chroma_db ./chroma_db

# For your computer. It is last, because Docker builds the last one if you do not choose.
FROM base AS local
