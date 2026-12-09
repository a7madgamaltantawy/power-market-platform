CREATE EXTERNAL TABLE IF NOT EXISTS power_market_bronze.price (
  unix_seconds array<bigint>,
  price array<double>,
  unit string,
  license_info string,
  deprecated boolean
)
PARTITIONED BY (zone string, year int, month int)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
WITH SERDEPROPERTIES ('ignore.malformed.json' = 'true')
LOCATION 's3://__BUCKET__/bronze/energy_charts/price/'
TBLPROPERTIES (
  'projection.enabled' = 'true',
  'projection.zone.type' = 'enum',
  'projection.zone.values' = 'DE-LU,FR,NL,BE',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2023,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.month.digits' = '2',
  'storage.location.template' =
    's3://__BUCKET__/bronze/energy_charts/price/zone=${zone}/year=${year}/month=${month}/'
)
