#!/usr/bin/env bash
# Register the bronze JSON files in S3 as an Athena table (Glue Data Catalog).
# Partition projection: Athena works out the zone/year/month folders itself,
# so new months are visible without any "repair" step.
set -euo pipefail
R=eu-north-1
A=$(aws sts get-caller-identity --query Account --output text)
B=power-market-bronze-$A
OUT=s3://$B/athena-results/

run() {  # run one Athena query and wait for it; print the first result cell
  local id state
  id=$(aws athena start-query-execution --region $R --query-string "$1" \
    --result-configuration OutputLocation=$OUT \
    --query QueryExecutionId --output text)
  while :; do
    state=$(aws athena get-query-execution --region $R --query-execution-id "$id" \
      --query QueryExecution.Status.State --output text)
    case $state in
      SUCCEEDED) break ;;
      FAILED|CANCELLED)
        aws athena get-query-execution --region $R --query-execution-id "$id" \
          --query QueryExecution.Status.StateChangeReason --output text
        exit 1 ;;
    esac
    sleep 2
  done
  aws athena get-query-results --region $R --query-execution-id "$id" \
    --query 'ResultSet.Rows[1].Data[0].VarCharValue' --output text 2>/dev/null || true
}

run "CREATE DATABASE IF NOT EXISTS power_market_bronze" >/dev/null
run "$(sed "s/__BUCKET__/$B/g" "$(dirname "$0")/bronze_price_table.sql")" >/dev/null
echo "bronze files readable by Athena: $(run "SELECT count(*) FROM \
power_market_bronze.price WHERE unix_seconds IS NOT NULL")"
