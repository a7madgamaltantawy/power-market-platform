# Ingestion service image: small, no dev tools, runs once and exits (an ECS task).
FROM python:3.12-slim
RUN pip install --no-cache-dir "httpx==0.28.*" "boto3==1.*" \
    && useradd --create-home app
WORKDIR /app
COPY services/ingestion ./ingestion
COPY services/ingestion/run.sh ./run.sh
RUN mkdir -p /data && chown app /data
USER app
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["sh", "/app/run.sh"]
