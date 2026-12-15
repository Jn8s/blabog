FROM python:3.12-slim
# TMPDIR: uploads are spooled to disk in the data volume (not RAM, and not the read-only root filesystem)
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data TMPDIR=/data/tmp
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python fetch_fonts.py && rm fetch_fonts.py \
 && useradd -r -u 10001 blabog && mkdir -p /data && chown blabog /data && chmod 700 /data
USER blabog
EXPOSE 8000
# X-Forwarded-For is only trusted from localhost by default. docker-compose.prod.yml widens this to Caddy's
# fixed address. Never use "*": then any client could fake its address and dodge the login limit.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1", "--no-access-log", "--no-server-header"]
