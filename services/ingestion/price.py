import argparse
import json
import logging
import re
import time
from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable, Iterator

import httpx

API_URL = "https://api.energy-charts.info/price"
MIN_REQUEST_INTERVAL_SECONDS = 31
MAX_ATTEMPTS = 5
logger = logging.getLogger("ingestion")


def parse_month(value: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}", value):
        raise argparse.ArgumentTypeError(f"invalid month {value!r}; expected YYYY-MM")
    try:
        return date.fromisoformat(f"{value}-01")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid month {value!r}; expected YYYY-MM"
        ) from exc


def _months(start: date, end: date) -> Iterator[date]:
    if start.day != 1 or end.day != 1 or start > end:
        raise ValueError("start and end must be valid months, with start <= end")
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield date(year, month, 1)
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1


def _month_params(zone: str, month: date) -> dict[str, str]:
    last_day = monthrange(month.year, month.month)[1]
    return {
        "bzn": zone,
        "start": month.isoformat(),
        "end": date(month.year, month.month, last_day).isoformat(),
    }


def _row_count(payload: object) -> int:
    if not isinstance(payload, dict):
        raise ValueError("Energy-Charts response must be a JSON object")
    unix_seconds = payload.get("unix_seconds")
    prices = payload.get("price")
    if not isinstance(unix_seconds, list) or not isinstance(prices, list):
        raise ValueError("Energy-Charts response must contain row arrays")
    if len(unix_seconds) != len(prices):
        raise ValueError("Energy-Charts response row arrays have different lengths")
    if not unix_seconds:
        raise ValueError("Energy-Charts response has no rows")
    return len(unix_seconds)


def _is_complete_partition(data_path: Path, month: date) -> bool:
    metadata_path = data_path.with_name("_meta.json")
    if not data_path.exists() or not metadata_path.exists():
        return False

    try:
        metadata = json.loads(metadata_path.read_bytes())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(metadata, dict) or not isinstance(
        metadata.get("fetched_at"), str
    ):
        return False

    try:
        fetched_at = datetime.fromisoformat(metadata["fetched_at"])
    except ValueError:
        return False
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=UTC)

    month_end = date(month.year, month.month, monthrange(month.year, month.month)[1])
    complete_after = datetime.combine(
        month_end + timedelta(days=2),
        datetime.min.time(),
        tzinfo=UTC,
    )
    return fetched_at.astimezone(UTC) > complete_after


def _retry_after_seconds(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())


class _RequestPacer:
    def __init__(
        self,
        sleep: Callable[[float], None],
        monotonic: Callable[[], float],
    ) -> None:
        self.sleep = sleep
        self.monotonic = monotonic
        self.last_request_at: float | None = None

    def wait(self, retry_delay: float | None) -> None:
        if self.last_request_at is not None:
            elapsed = self.monotonic() - self.last_request_at
            wait_seconds = max(
                MIN_REQUEST_INTERVAL_SECONDS - elapsed,
                retry_delay or 0.0,
            )
            if wait_seconds > 0:
                self.sleep(wait_seconds)
        self.last_request_at = self.monotonic()


def _get_month(
    client: httpx.Client,
    params: dict[str, str],
    pacer: _RequestPacer,
) -> httpx.Response:
    retry_delay: float | None = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        pacer.wait(retry_delay)
        try:
            response = client.get(API_URL, params=params, timeout=30.0)
        except httpx.TimeoutException:
            if attempt == MAX_ATTEMPTS:
                raise
            retry_delay = 2 ** (attempt - 1)
            continue

        if response.status_code == 429:
            if attempt == MAX_ATTEMPTS:
                response.raise_for_status()
            pacer.last_request_at = pacer.monotonic()
            retry_delay = _retry_after_seconds(response.headers.get("Retry-After"))
            if retry_delay is None:
                retry_delay = 2 ** (attempt - 1)
            continue

        if 500 <= response.status_code <= 599:
            if attempt == MAX_ATTEMPTS:
                response.raise_for_status()
            pacer.last_request_at = pacer.monotonic()
            retry_delay = 2 ** (attempt - 1)
            continue

        response.raise_for_status()
        return response

    raise RuntimeError("request attempts exhausted")


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f"{path.name}.tmp")
    temporary_path.write_bytes(content)
    temporary_path.replace(path)


def _log_result(
    zone: str,
    month: date,
    status: str,
    row_count: int,
    error: str | None = None,
) -> None:
    record = {
        "zone": zone,
        "year": month.year,
        "month": f"{month.month:02d}",
        "status": status,
        "row_count": row_count,
    }
    if error is not None:
        record["error"] = error
    logger.info(json.dumps(record, separators=(",", ":")))


def backfill_prices(
    zones: list[str],
    start: date,
    end: date,
    output_dir: str | Path = "data/bronze/energy_charts/price",
    *,
    client: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    current_month: date | None = None,
) -> None:
    months = list(_months(start, end))
    if not zones or any(not zone for zone in zones):
        raise ValueError("at least one non-empty zone is required")
    active_month = current_month or datetime.now(UTC).date().replace(day=1)
    root = Path(output_dir)
    own_client = client is None
    http_client = client or httpx.Client()
    pacer = _RequestPacer(sleep, monotonic)
    try:
        for zone in zones:
            for month in months:
                data_path = (
                    root
                    / f"zone={zone}"
                    / f"year={month.year}"
                    / f"month={month.month:02d}"
                    / "data.json"
                )
                try:
                    if month != active_month and _is_complete_partition(
                        data_path, month
                    ):
                        row_count = _row_count(json.loads(data_path.read_bytes()))
                        _log_result(zone, month, "skipped", row_count)
                        continue

                    params = _month_params(zone, month)
                    response = _get_month(http_client, params, pacer)
                    payload = response.json()
                    row_count = _row_count(payload)
                    fetched_at = datetime.now(UTC).isoformat()
                    metadata = {
                        "fetched_at": fetched_at,
                        "url": str(response.url),
                        "params": params,
                        "row_count": row_count,
                    }
                    _atomic_write(
                        data_path.with_name("_meta.json"),
                        json.dumps(metadata, indent=2).encode("utf-8"),
                    )
                    _atomic_write(data_path, response.content)
                    _log_result(zone, month, "success", row_count)
                except (httpx.HTTPError, OSError, ValueError) as exc:
                    _log_result(zone, month, "failed", 0, str(exc))
                    raise
    finally:
        if own_client:
            http_client.close()
