-- Fails if any (zone, delivery_start_utc) appears more than once.
select zone, delivery_start_utc, count(*) as n
from {{ ref('silver_prices') }}
group by 1, 2
having count(*) > 1
