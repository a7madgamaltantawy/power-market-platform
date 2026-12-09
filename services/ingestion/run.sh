#!/bin/sh
# Daily job inside the container: fetch the current and next month, then upload.
set -eu
START=$(date -u +%Y-%m)
END=$(date -u -d tomorrow +%Y-%m)
python -m ingestion backfill --zones "${ZONES:-DE-LU,FR,NL,BE}" \
  --start "$START" --end "$END" --output-dir /data/bronze/energy_charts/price
python -m ingestion.upload /data/bronze "s3://${BUCKET}/bronze"
