FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python fetch_fonts.py && rm fetch_fonts.py \
 && useradd -r -u 10001 blabog && mkdir -p /data && chown blabog /data
USER blabog
EXPOSE 8000
# No proxy headers by default: if this port is ever reachable directly, clients can't fake X-Forwarded-For
# to dodge the login limit. docker-compose.prod.yml turns them on for Caddy's fixed address only.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header", \
     "--limit-concurrency", "64", "--timeout-keep-alive", "5"]
