# syntax=docker/dockerfile:1.7
FROM traffic-python-base:latest

WORKDIR /workspace/src/worker

COPY common /workspace/src/common
COPY worker /workspace/src/worker

ENV PROJECT_ROOT=/workspace
ENV PYTHONPATH=/workspace/src/worker:/workspace/src

CMD ["python", "-m", "worker_app.main"]
