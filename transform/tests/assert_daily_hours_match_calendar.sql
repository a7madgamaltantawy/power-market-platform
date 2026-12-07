{{ config(severity='warn') }}
-- Each Berlin day must cover 23, 24 or 25 hours (DST days). Anything else = missing intervals.
select zone, delivery_day, covered_hours
from {{ ref('gold_daily_kpis') }}
where covered_hours not in (23, 24, 25)
