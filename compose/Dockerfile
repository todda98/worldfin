FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    WORLDFIN_LAKE=/lake

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY schema ./schema
COPY services ./services
COPY frontend ./frontend
COPY scripts ./scripts
COPY seed_now.py run_local.py ./

RUN mkdir -p /lake /app/logs

EXPOSE 8003
CMD ["uvicorn", "services.web.app:app", "--host", "0.0.0.0", "--port", "8003"]
