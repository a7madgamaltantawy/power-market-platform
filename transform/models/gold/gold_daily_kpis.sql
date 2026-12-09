-- One row per (zone, Berlin delivery day). Durations are summed from minutes, not counted from rows.
select
    zone,
    cast(delivery_start_utc at time zone 'Europe/Berlin' as date) as delivery_day,
    avg(price_eur_mwh) as avg_price,
    min(price_eur_mwh) as min_price,
    max(price_eur_mwh) as max_price,
    max(price_eur_mwh) - min(price_eur_mwh) as daily_spread,
    sum(case when price_eur_mwh < 0 then resolution_minutes else 0 end) / 60.0 as negative_price_hours,
    sum(case when price_eur_mwh is null then resolution_minutes else 0 end) / 60.0 as missing_hours,
    sum(resolution_minutes) / 60.0 as covered_hours,
    sum(case when price_eur_mwh is null then 1 else 0 end) = 0 as is_complete
from {{ ref('silver_prices') }}
group by 1, 2
