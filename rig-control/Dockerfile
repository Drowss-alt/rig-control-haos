FROM python:3.11-slim

# Force rebuild 2026-12-10
RUN apt-get update && \
    apt-get install -y --no-install-recommends jq curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py .
COPY run.sh .

RUN chmod +x /app/run.sh

CMD ["/app/run.sh"]