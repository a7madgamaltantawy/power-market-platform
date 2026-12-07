"""European day-ahead power prices dashboard. Reads only the gold layer."""

from pathlib import Path

import altair as alt
import duckdb
import streamlit as st

DB = Path(__file__).resolve().parents[1] / "data" / "warehouse.duckdb"

st.set_page_config(page_title="European Power Prices", layout="wide")


@st.cache_data(ttl=600)
def q(sql: str, params: list | None = None):
    with duckdb.connect(str(DB), read_only=True) as con:
        return con.execute(sql, params or []).df()


st.title("European day-ahead power prices")
st.caption(
    "Source: Energy-Charts (Fraunhofer ISE), data from Bundesnetzagentur | "
    "SMARD.de, CC BY 4.0. Built from the gold layer of power-market-platform."
)

zones_all = q("select distinct zone from gold_daily_kpis order by 1")["zone"].tolist()
years = q(
    "select min(year(delivery_day)) lo, max(year(delivery_day)) hi from gold_daily_kpis"
)
lo, hi = int(years["lo"][0]), int(years["hi"][0])

with st.sidebar:
    zones = st.multiselect("Bidding zones", zones_all, default=zones_all)
    yr = st.slider("Years", lo, hi, (lo, hi))
if not zones:
    st.info("Pick at least one zone.")
    st.stop()
f = [zones, yr[0], yr[1]]
where = "list_contains(?, zone) and year(delivery_day) between ? and ?"

# KPI tiles: last 30 days per zone
kpi = q(
    """select zone,
           avg(avg_price) as avg_price,
           sum(negative_price_hours) as neg_hours
        from gold_daily_kpis
        where list_contains(?, zone)
          and delivery_day > (select max(delivery_day) from gold_daily_kpis) - 30
        group by 1 order by 1""",
    [zones],
)
st.subheader("Last 30 days")
cols = st.columns(len(kpi))
for c, row in zip(cols, kpi.itertuples()):
    c.metric(
        row.zone,
        f"{row.avg_price:.1f} €/MWh",
        f"{row.neg_hours:.0f} h negative",
        delta_color="off",
    )

# 1. Monthly average price
monthly = q(
    f"""select zone, date_trunc('month', delivery_day) as month,
           avg(avg_price) as avg_price,
           sum(negative_price_hours) as negative_hours
        from gold_daily_kpis where {where}
        group by 1, 2 order by 2""",
    f,
)
st.subheader("Monthly average price")
st.altair_chart(
    alt.Chart(monthly)
    .mark_line(point=False)
    .encode(
        x=alt.X("month:T", title=None),
        y=alt.Y("avg_price:Q", title="€/MWh"),
        color=alt.Color("zone:N", title="Zone"),
        tooltip=[
            "zone",
            alt.Tooltip("month:T", format="%b %Y"),
            alt.Tooltip("avg_price:Q", format=".1f"),
        ],
    )
    .properties(height=320),
    width="stretch",
)

left, right = st.columns(2)

# 2. Negative-price hours per year (summed from minutes, not counted rows)
with left:
    st.subheader("Negative-price hours per year")
    neg = q(
        f"""select zone, year(delivery_day) as year,
               sum(negative_price_hours) as hours
            from gold_daily_kpis where {where} group by 1, 2""",
        f,
    )
    st.altair_chart(
        alt.Chart(neg)
        .mark_bar()
        .encode(
            x=alt.X("year:O", title=None),
            y=alt.Y("hours:Q", title="Hours"),
            color="zone:N",
            xOffset="zone:N",
            tooltip=["zone", "year", alt.Tooltip("hours:Q", format=".0f")],
        )
        .properties(height=300),
        width="stretch",
    )
    st.caption("Counted as time (minutes / 60), so 15-minute rows are not overcounted.")

# 3. Daily spread on a fixed hourly grain, comparable across the Oct 2025 switch
with right:
    st.subheader("Average daily spread (hourly basis)")
    spread = q(
        f"""with h as (
              select zone,
                     (hour_start_utc at time zone 'Europe/Berlin')::date
                         as delivery_day,
                     price_eur_mwh
              from gold_prices_hourly
            ), d as (
              select zone, delivery_day,
                     max(price_eur_mwh) - min(price_eur_mwh) as spread
              from h where {where} group by 1, 2
            )
            select zone, year(delivery_day) as year, avg(spread) as spread
            from d group by 1, 2""",
        f,
    )
    st.altair_chart(
        alt.Chart(spread)
        .mark_bar()
        .encode(
            x=alt.X("year:O", title=None),
            y=alt.Y("spread:Q", title="€/MWh"),
            color="zone:N",
            xOffset="zone:N",
            tooltip=["zone", "year", alt.Tooltip("spread:Q", format=".1f")],
        )
        .properties(height=300),
        width="stretch",
    )
    st.caption(
        "Max minus min of 24 hourly prices per day, so every year uses the same grain."
    )

# 4. Price by hour of day: the solar dip
st.subheader("Average price by hour of day")
zone_pick = st.selectbox("Zone", zones, index=0)
profile = q(
    """select year(hour_start_utc at time zone 'Europe/Berlin') as year,
           hour(hour_start_utc at time zone 'Europe/Berlin') as hour,
           avg(price_eur_mwh) as avg_price
        from gold_prices_hourly
        where zone = ?
          and year(hour_start_utc at time zone 'Europe/Berlin') between ? and ?
        group by 1, 2 order by 1, 2""",
    [zone_pick, yr[0], yr[1]],
)
st.altair_chart(
    alt.Chart(profile)
    .mark_line()
    .encode(
        x=alt.X("hour:O", title="Hour of day (Berlin)"),
        y=alt.Y("avg_price:Q", title="€/MWh"),
        color=alt.Color("year:N", title="Year"),
        tooltip=["year", "hour", alt.Tooltip("avg_price:Q", format=".1f")],
    )
    .properties(height=320),
    width="stretch",
)
st.caption("The midday dip deepens as more solar enters the market.")

# 5. Data completeness
st.subheader("Data completeness")
gaps = q(
    f"""select zone, delivery_day, missing_hours
        from gold_daily_kpis where not is_complete and {where}
        order by delivery_day, zone""",
    f,
)
if gaps.empty:
    st.success("No missing prices in the selected range.")
else:
    st.warning(
        f"{len(gaps)} zone-days have missing prices from the source. "
        "They are kept empty, not filled, so averages are not distorted."
    )
    st.dataframe(gaps, hide_index=True, width="stretch")
