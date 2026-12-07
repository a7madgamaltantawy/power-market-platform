-- One row per (zone, hour in UTC). 15-min prices are averaged (price is a rate).
select
    zone,
    date_trunc('hour', delivery_start_utc) as hour_start_utc,
    avg(price_eur_mwh) as price_eur_mwh,
    count(*) as intervals,
    count(price_eur_mwh) as intervals_with_price,
    count(price_eur_mwh) = count(*) as is_complete
from {{ ref('silver_prices') }}
group by 1, 2
