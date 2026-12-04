-- One row per (zone, delivery_start_utc). Times in UTC.
with unpacked as (
    select
        zone,
        unnest(unix_seconds) as ts,
        unnest(price) as price
    from {{ source('energy_charts', 'price') }}
)
select
    zone,
    to_timestamp(ts) as delivery_start_utc,
    price::double as price_eur_mwh,
    coalesce(
        lead(ts) over (partition by zone order by ts) - ts,
        ts - lag(ts) over (partition by zone order by ts)
    ) // 60 as resolution_minutes
from unpacked
