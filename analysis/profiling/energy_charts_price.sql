CREATE OR REPLACE TABLE prices AS
SELECT
    to_timestamp(unnest(unix_seconds)) AS ts,
    unnest(price) AS price
FROM read_json_auto('data/raw/de_lu_2025-09-10.json');

-- Check the distribution of gaps between consecutive timestamps.
WITH consecutive AS (
    SELECT
        date_diff('second', ts, lead(ts) OVER (ORDER BY ts)) AS gap_seconds
    FROM prices
)
SELECT gap_seconds, count(*) AS intervals
FROM consecutive
WHERE gap_seconds IS NOT NULL
GROUP BY gap_seconds
ORDER BY gap_seconds;

-- Check Berlin-local days whose row count is neither hourly nor quarter-hourly.
SELECT
    CAST(ts AT TIME ZONE 'Europe/Berlin' AS DATE) AS local_date,
    count(*) AS rows
FROM prices
GROUP BY local_date
HAVING count(*) NOT IN (24, 96)
ORDER BY local_date;

-- Check row count, null timestamps, null prices, price range, and negative prices.
SELECT
    count(*) AS row_count,
    count(*) FILTER (WHERE ts IS NULL) AS null_ts_count,
    count(*) FILTER (WHERE price IS NULL) AS null_price_count,
    min(price) AS min_price,
    max(price) AS max_price,
    count(*) FILTER (WHERE price < 0) AS negative_price_count
FROM prices;

-- Check for duplicate timestamps.
SELECT ts, count(*) AS duplicate_count
FROM prices
GROUP BY ts
HAVING count(*) > 1
ORDER BY ts;
