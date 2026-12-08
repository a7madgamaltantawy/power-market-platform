"""Daily day-ahead price pipeline: wait for prices -> ingest -> dbt build."""

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from airflow.sdk import dag, task
from airflow.timetables.trigger import CronTriggerTimetable

REPO = Path(__file__).resolve().parents[2]
ZONES = ["DE-LU", "FR", "NL", "BE"]
BERLIN = ZoneInfo("Europe/Berlin")
UTC = ZoneInfo("UTC")
API = "https://api.energy-charts.info/price"
log = logging.getLogger(__name__)


def expected_quarters(day) -> int:
    """15-min intervals in a Berlin day: 92, 96 or 100 (DST days)."""
    start = datetime(day.year, day.month, day.day, tzinfo=BERLIN)
    end = start + timedelta(days=1)
    hours = (end.astimezone(UTC) - start.astimezone(UTC)).total_seconds() / 3600
    return int(hours * 4)


def alert(context) -> None:
    ti = context["ti"]
    log.error("ALERT: task %s failed in DAG %s", ti.task_id, ti.dag_id)


@dag(
    schedule=CronTriggerTimetable("0 13 * * *", timezone="Europe/Berlin"),
    start_date=datetime(2026, 12, 1, tzinfo=BERLIN),
    catchup=False,
    max_active_runs=1,  # one run at a time: protects the API rate limit
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=10),
        "on_failure_callback": alert,
    },
    tags=["energy", "prices"],
)
def daily_prices():
    @task.sensor(poke_interval=900, timeout=4 * 3600, mode="reschedule")
    def wait_for_prices(logical_date=None) -> bool:
        """True when tomorrow's prices are complete for every zone."""
        tomorrow = logical_date.astimezone(BERLIN).date() + timedelta(days=1)
        need = expected_quarters(tomorrow)
        for i, zone in enumerate(ZONES):
            if i:
                time.sleep(31)  # API allows 2 requests per minute
            r = httpx.get(
                API, params={"bzn": zone, "start": tomorrow.isoformat()}, timeout=30
            )
            if r.status_code == 404:  # the API answers 404 until a day is published
                log.info("%s %s: not published yet", zone, tomorrow)
                return False
            r.raise_for_status()
            prices = [p for p in (r.json().get("price") or []) if p is not None]
            log.info("%s %s: %d of %d prices", zone, tomorrow, len(prices), need)
            if len(prices) < need:
                return False
        return True

    @task.bash
    def ingest_prices(logical_date=None) -> str:
        """Refetch the months of the run day and the next day (idempotent)."""
        day = logical_date.astimezone(BERLIN).date()
        nxt = day + timedelta(days=1)
        return (
            f"cd {REPO} && env -u VIRTUAL_ENV uv run python -m ingestion backfill "
            f"--zones {','.join(ZONES)} --start {day:%Y-%m} --end {nxt:%Y-%m}"
        )

    @task.bash
    def dbt_build() -> str:
        """Rebuild silver and gold, and run all data tests."""
        return (
            f"cd {REPO}/transform && "
            "env -u VIRTUAL_ENV uv run dbt build --profiles-dir ."
        )

    wait_for_prices() >> ingest_prices() >> dbt_build()


daily_prices()
