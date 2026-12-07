-- Fails if a zone+hour or zone+day appears more than once in gold.
select 'hourly' as model, zone, cast(hour_start_utc as varchar) as k, count(*) as n
from {{ ref('gold_prices_hourly') }} group by 1, 2, 3 having count(*) > 1
union all
select 'daily', zone, cast(delivery_day as varchar), count(*)
from {{ ref('gold_daily_kpis') }} group by 1, 2, 3 having count(*) > 1
