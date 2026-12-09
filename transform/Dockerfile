# dbt image: builds silver and gold on Athena, runs the tests, then exits (an ECS task).
FROM python:3.12-slim
RUN pip install --no-cache-dir "dbt-core==1.12.*" "dbt-athena==1.*" \
    && useradd --create-home app
WORKDIR /app/transform
COPY --chown=app transform/ ./
RUN chown app /app/transform
USER app
ENV DBT_PROFILES_DIR=/app/transform PYTHONUNBUFFERED=1
ENTRYPOINT ["dbt", "build", "--target", "prod"]
