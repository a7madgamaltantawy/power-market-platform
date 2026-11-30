# Ingestion

This service ingests raw market data for the target bidding zones.

## Energy-Charts day-ahead prices

Run a month-by-month backfill from the repository root:

```sh
uv run python -m ingestion backfill \
  --zones DE-LU,FR,NL,BE \
  --start 2023-01 \
  --end 2026-11
```

Each zone-month request writes the unmodified response to
`data/bronze/energy_charts/price/zone={zone}/year={YYYY}/month={MM}/data.json`
and records fetch metadata in `_meta.json` in the same partition. Existing
past-month partitions are skipped; the current month is always fetched again.
Partitions are local delivery months (the API interprets dates in the zone's local time).
