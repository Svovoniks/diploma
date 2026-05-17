# syntax=docker/dockerfile:1.7
FROM traffic-python-base:latest

WORKDIR /workspace/src/backend

COPY common /workspace/src/common
COPY backend/app /workspace/src/backend/app
COPY backend/bytetrack.yaml /workspace/src/backend/bytetrack.yaml

ENV PROJECT_ROOT=/workspace
ENV PYTHONPATH=/workspace/src/backend:/workspace/src

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
