# Small Python image for qdrant_init.py and the scripts/ helpers. Draft by Claude, 2026-12-17.
FROM python:3.12-slim
COPY infra/requirements-tools.txt /tmp/requirements-tools.txt
RUN pip install --no-cache-dir -r /tmp/requirements-tools.txt
