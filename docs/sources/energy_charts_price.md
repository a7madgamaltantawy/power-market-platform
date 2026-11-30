# Energy-Charts price source

## Contract

- **License:** CC BY 4.0, attributed in the sample to Bundesnetzagentur | SMARD.de.
- **Rate limit:** At most 2 requests per minute.
- **Throttling:** On HTTP 429, honor the `Retry-After` response header before retrying.
- **Endpoint and area:** Energy-Charts `/price`, DE-LU.

## Sample

The profiled sample is `data/raw/de_lu_2025-09-10.json`, covering September–October 2025. It contains parallel `unix_seconds` and `price` arrays; the price unit is EUR / MWh. The profiling SQL unnests the arrays positionally and converts Unix seconds to timestamps.

## Findings

| Check | Result | Implication for pipeline |
|---|---|---|
| Gap between consecutive timestamps | 900 seconds for 2,979 intervals; 3,600 seconds for 720 intervals. | Preserve source timestamps and support both observed cadences; do not assume one fixed interval. |
| Berlin-local daily row counts other than 24 or 96 | 2025-10-26 has 100 rows. | Daily validation must account for daylight-saving days and source cadence rather than enforce only 24 or 96 rows. |
| Nulls and price range | 3,700 rows; 0 null timestamps; 0 null prices; minimum -53.4 and maximum 508.38 EUR / MWh; 259 negative prices. | Retain negative prices as source values; validate nulls and range without assuming prices are non-negative. |
| Duplicate timestamps | No duplicate timestamp rows were returned. | No deduplication is indicated for this sample; keep a duplicate-timestamp check in ongoing ingestion validation. |

## Decisions

- Pair the timestamp and price arrays by position when loading.
- Store timestamps as instants derived from Unix seconds, and use Europe/Berlin only for local-day checks.
- Do not normalize the observed hourly and quarter-hourly intervals into a single cadence.
- Do not reject or clamp negative prices based on sign alone.

## Open questions

- The 100-row count on 2025-10-26 is plausibly related to the Europe/Berlin daylight-saving fall-back day (25 local hours at quarter-hourly resolution). The daily-count query does not establish that explanation, and the sample also contains hourly gaps. Confirm the per-date cadence and source behavior around that transition before encoding an exact expected row count.
- Confirm whether the observed negative prices and the range from -53.4 to 508.38 EUR / MWh are expected domain values for this product and period.

## Evidence

Raw output from `~/.duckdb/cli/latest/duckdb < analysis/profiling/energy_charts_price.sql`:

```text
duckdb agent mode on: AI_AGENT is set and stdout is not a terminal; -no-agent turns it off, .help agent explains the output
| gap_seconds:BIGINT | intervals:BIGINT |
|---|---|
| 900 | 2979 |
| 3600 | 720 |
| local_date:DATE | rows:BIGINT |
|---|---|
| 2025-10-26 | 100 |
| row_count:BIGINT | null_ts_count:BIGINT | null_price_count:BIGINT | min_price:DOUBLE | max_price:DOUBLE | negative_price_count:BIGINT |
|---|---|---|---|---|---|
| 3700 | 0 | 0 | -53.4 | 508.38 | 259 |
| ts:TIMESTAMP WITH TIME ZONE | duplicate_count:BIGINT |
|---|---|
0 rows, hash 0000000000000000
```
