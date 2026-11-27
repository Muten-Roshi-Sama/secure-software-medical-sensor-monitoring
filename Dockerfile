FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY src/ src/
COPY scripts/demo-audit/ scripts/demo-audit/
COPY scripts/sensors-keys/generate_sensor_keypair.py scripts/sensors-keys/
