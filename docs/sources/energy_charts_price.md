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
| Resolution | There are 720 hourly gaps, all in September 2025; from 1 October 2025, every gap is 15 minutes. The EU day-ahead market (SDAC) switched from 60- to 15-minute market time units for delivery day 1 October 2025 ([European Commission](https://energy.ec.europa.eu/news/eu-electricity-trading-day-ahead-markets-becomes-more-dynamic-2025-10-01_en)). | The grain is mixed over time; store `resolution_minutes` on each row instead of assuming a fixed cadence. |
| Berlin-local daily row counts | 2025-10-26 has 100 rows: 25 local hours × 4 quarters on the fall-back day. | Expected rows per local day depend on resolution and DST: 23/24/25 hours, or 92/96/100 quarter-hour rows. Validate against local-day length and interval resolution. |
| Nulls and observed price range | The sample has 3,700 rows, 0 null timestamps, 0 null prices, a minimum of -53.4 and a maximum of 508.38 EUR / MWh. No missing-value cause was observed in this sample. | Require non-null timestamps and prices in pipeline validation; retain the observed range as a profile, not an arbitrary clamp. |
| Negative prices | The sample has 259 negative prices. These are real market outcomes, including during renewable surplus. | Never filter or clamp negative prices; preserve them as source values. |
| Duplicate timestamps | No duplicate timestamp rows were returned. | Use `(zone, delivery_start_utc)` as the unique key; retain a duplicate check to guard future ingestions. |

## Decisions

- **Grain:** one row per `(zone, delivery_start_utc)`, with `resolution_minutes`.
- **Timestamp semantics:** timestamps mark the start of the delivery interval (the first `ts` is 00:00 Europe/Berlin); store them in UTC.
- **Silver and gold:** silver keeps the native resolution; gold also provides an hourly aggregate (the mean of the quarters) for cross-year analysis and forecasting.
- **Backfill:** one request per zone per month (one call returned 2 months). 3 years × 4 zones ≈ 144 requests ≈ 72 minutes at 2 requests/min.

## Open questions

- Spring-forward days (late March) should have 92/23 rows. Verify with a March sample.

## Resolved

- The 100 rows on 2025-10-26 are 25 local hours × 4 quarter-hour intervals: the fall-back transition repeats one local hour. Daily expectations therefore account for DST day length and resolution.
- Negative prices are real market outcomes, including during renewable surplus; preserve them without filtering or clamping.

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
