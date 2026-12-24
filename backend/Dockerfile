FROM python:3.12-slim

WORKDIR /code

# The MiniLM model (79 MB) that ChromaDB uses to search the gym rules. ChromaDB looks for it in
# this folder. The checksum makes sure we got the right file.
ADD --checksum=sha256:913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3 \
    https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz \
    /root/.cache/chroma/onnx_models/all-MiniLM-L6-v2/

# Install dependencies first, so Docker can reuse this layer when only the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
# Database migrations: run them with  docker compose exec api alembic upgrade head
COPY alembic.ini .
COPY alembic ./alembic

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
