import json
from datetime import date
from pathlib import Path

import httpx
from ingestion.price import API_URL, backfill_prices


def make_response(
    request: httpx.Request,
    body: bytes = b'{"unix_seconds":[1,2],"price":[10.0,20.0]}',
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    return httpx.Response(
        status_code,
        request=request,
        content=body,
        headers=headers,
    )


def invoke_backfill(
    tmp_path: Path,
    transport: httpx.MockTransport,
    current_month: date = date(2026, 11, 1),
    **kwargs: object,
) -> None:
    with httpx.Client(transport=transport) as client:
        backfill_prices(
            zones=["DE-LU"],
            start=date(2025, 9, 1),
            end=date(2025, 9, 1),
            output_dir=tmp_path,
            client=client,
            current_month=current_month,
            **kwargs,
        )


def test_writes_raw_response_to_partition_path(tmp_path: Path) -> None:
    raw_body = b'{ "unix_seconds": [1], "price": [12.5] }\n'

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == (
            f"{API_URL}?bzn=DE-LU&start=2025-09-01&end=2025-09-30"
        )
        return make_response(request, raw_body)

    invoke_backfill(tmp_path, httpx.MockTransport(handler))

    partition = tmp_path / "zone=DE-LU" / "year=2025" / "month=09"
    assert (partition / "data.json").read_bytes() == raw_body
    metadata = json.loads((partition / "_meta.json").read_text())
    assert metadata["params"] == {
        "bzn": "DE-LU",
        "start": "2025-09-01",
        "end": "2025-09-30",
    }
    assert metadata["row_count"] == 1
    assert metadata["url"] == str(
        httpx.URL(
            API_URL,
            params={
                "bzn": "DE-LU",
                "start": "2025-09-01",
                "end": "2025-09-30",
            },
        )
    )
    assert not list(partition.glob("*.tmp"))


def test_rerun_overwrites_instead_of_appending(tmp_path: Path) -> None:
    bodies = iter(
        [
            b'{"unix_seconds":[1],"price":[10]}',
            b'{"unix_seconds":[1],"price":[11]}',
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return make_response(request, next(bodies))

    transport = httpx.MockTransport(handler)
    for _ in range(2):
        invoke_backfill(tmp_path, transport, current_month=date(2025, 9, 1))

    data_path = tmp_path / "zone=DE-LU" / "year=2025" / "month=09" / "data.json"
    assert data_path.read_bytes() == b'{"unix_seconds":[1],"price":[11]}'
    assert json.loads(data_path.read_text())["price"] == [11]


def test_existing_past_month_is_skipped(tmp_path: Path) -> None:
    partition = tmp_path / "zone=DE-LU" / "year=2025" / "month=09"
    partition.mkdir(parents=True)
    existing = b'{"unix_seconds":[1],"price":[10]}'
    (partition / "data.json").write_bytes(existing)

    def unexpected_request(request: httpx.Request) -> httpx.Response:
        raise AssertionError("past month should not be requested")

    invoke_backfill(tmp_path, httpx.MockTransport(unexpected_request))

    assert (partition / "data.json").read_bytes() == existing


def test_http_429_honors_retry_after_and_retries(tmp_path: Path) -> None:
    statuses = iter([429, 200])
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        status_code = next(statuses)
        if status_code == 429:
            return make_response(
                request,
                status_code=429,
                headers={"Retry-After": "42"},
            )
        return make_response(request)

    invoke_backfill(
        tmp_path,
        httpx.MockTransport(handler),
        sleep=waits.append,
    )

    assert waits == [42]


def test_waits_between_separate_month_requests(tmp_path: Path) -> None:
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return make_response(request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        backfill_prices(
            zones=["DE-LU"],
            start=date(2025, 9, 1),
            end=date(2025, 10, 1),
            output_dir=tmp_path,
            client=client,
            sleep=waits.append,
            monotonic=lambda: 0.0,
            current_month=date(2026, 11, 1),
        )

    assert waits == [31]
