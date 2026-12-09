-- One row per (zone, delivery_start_utc). Times in UTC.
-- Runs on DuckDB (dev) and Athena (prod); only the unpacking differs.
with unpacked as (
{% if target.type == 'athena' %}
    select b.zone, t.ts, t.price
    from {{ source('energy_charts', 'price') }} as b
    cross join unnest(b.unix_seconds, b.price) as t (ts, price)
    where b.unix_seconds is not null  -- skips the lines of _meta.json files
{% else %}
    select
        zone,
        unnest(unix_seconds) as ts,
        unnest(price) as price
    from {{ source('energy_charts', 'price') }}
{% endif %}
)
select
    zone,
{% if target.type == 'athena' %}
    cast(from_unixtime(ts) as timestamp) as delivery_start_utc,
{% else %}
    to_timestamp(ts) as delivery_start_utc,
{% endif %}
    cast(price as double) as price_eur_mwh,
    cast(
        coalesce(
            lead(ts) over (partition by zone order by ts) - ts,
            ts - lag(ts) over (partition by zone order by ts)
        ) / 60 as integer
    ) as resolution_minutes
from unpacked
