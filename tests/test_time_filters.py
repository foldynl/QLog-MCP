"""Calendar filtering and local-day grouping through the public QSO tools."""

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from qlog_mcp.server import create_server


@pytest.fixture
def time_database(tmp_path: Path) -> Path:
    path = tmp_path / "times.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE contacts (
                id INTEGER PRIMARY KEY, start_time TEXT, callsign TEXT
            );
            INSERT INTO contacts VALUES
                (1, '2026-03-28T23:30:00Z', 'A'),
                (2, '2026-03-29T00:30:00Z', 'B'),
                (3, '2026-03-29T01:30:00Z', 'C'),
                (4, '2026-10-25T00:30:00Z', 'D'),
                (5, '2026-10-25T01:30:00Z', 'E'),
                (6, NULL, 'F'),
                (7, 'invalid', 'G'),
                (8, '2026-03-29T03:30:00+02:00', 'H');
        """)
    return path


async def test_utc_calendar_fields_are_filterable(time_database: Path) -> None:
    async with Client(create_server(time_database)) as client:
        result = await client.call_tool(
            "qso.query",
            {
                "scope": {"station_scope": "all"},
                "fields": ["id", "day", "hour", "weekday"],
                "filters": {
                    "conditions": [
                        {"field": "weekday", "op": "eq", "value": 6},
                        {"field": "hour", "op": "between", "value": [22, 23]},
                    ]
                },
            },
        )
    assert result.data["items"] == [{"id": 1, "day": "2026-03-28", "hour": 23, "weekday": 6}]


async def test_local_filters_projection_and_utc_bounds(time_database: Path) -> None:
    async with Client(create_server(time_database)) as client:
        result = await client.call_tool(
            "qso.query",
            {
                "scope": {"station_scope": "all"},
                "timezone": "Europe/Prague",
                "fields": [
                    "id",
                    "datetime",
                    "day",
                    "hour",
                    "local_day",
                    "local_hour",
                    "local_weekday",
                ],
                "filters": {
                    "conditions": [
                        {"field": "local_day", "op": "eq", "value": "2026-03-29"},
                        {"field": "local_weekday", "op": "in", "value": [6, 7]},
                        {"field": "local_hour", "op": "between", "value": [0, 1]},
                    ]
                },
                "sort": [{"field": "id", "direction": "asc"}],
            },
        )
        bounded = await client.call_tool(
            "qso.query",
            {
                "scope": {
                    "station_scope": "all",
                    "date_from": "2026-03-29",
                    "date_to": "2026-03-29",
                },
                "timezone": "Europe/Prague",
                "fields": ["id"],
            },
        )
    assert result.data["timezone"] == "Europe/Prague"
    assert result.data["items"] == [
        {
            "id": 1,
            "datetime": "2026-03-28T23:30:00Z",
            "day": "2026-03-28",
            "hour": 23,
            "local_day": "2026-03-29",
            "local_hour": 0,
            "local_weekday": 7,
        },
        {
            "id": 2,
            "datetime": "2026-03-29T00:30:00Z",
            "day": "2026-03-29",
            "hour": 0,
            "local_day": "2026-03-29",
            "local_hour": 1,
            "local_weekday": 7,
        },
    ]
    assert {row["id"] for row in bounded.data["items"]} == {2, 3, 8}


@pytest.mark.parametrize(
    "day,expected",
    [
        (
            "2026-03-29",
            [
                {"local_hour": 0, "qsos": 1},
                {"local_hour": 1, "qsos": 1},
                {"local_hour": 3, "qsos": 2},
            ],
        ),
        ("2026-10-25", [{"local_hour": 2, "qsos": 2}]),
    ],
)
async def test_dst_hour_of_day_grouping(
    time_database: Path, day: str, expected: list[dict[str, int]]
) -> None:
    async with Client(create_server(time_database)) as client:
        result = await client.call_tool(
            "qso.aggregate",
            {
                "scope": {"station_scope": "all"},
                "timezone": "Europe/Prague",
                "filters": {"conditions": [{"field": "local_day", "op": "eq", "value": day}]},
                "group_by": ["local_hour"],
                "metrics": [{"function": "count", "as": "qsos"}],
                "order_by": [{"field": "local_hour", "direction": "asc"}],
            },
        )
    assert result.data["rows"] == expected


async def test_local_day_deduplication_keeps_first_utc_instant(time_database: Path) -> None:
    async with Client(create_server(time_database)) as client:
        query = await client.call_tool(
            "qso.query",
            {
                "scope": {"station_scope": "all"},
                "timezone": "Europe/Prague",
                "filters": {"conditions": [{"field": "datetime", "op": "is_not_null"}]},
                "one_per_group": {"fields": ["local_day"], "keep": "first"},
                "fields": ["id", "local_day"],
                "sort": [{"field": "id", "direction": "asc"}],
            },
        )
        aggregate = await client.call_tool(
            "qso.aggregate",
            {
                "scope": {"station_scope": "all"},
                "timezone": "Europe/Prague",
                "filters": {"conditions": [{"field": "datetime", "op": "is_not_null"}]},
                "one_per_group": {"fields": ["local_day"], "keep": "first"},
                "group_by": ["local_weekday"],
                "metrics": [{"function": "count", "as": "days"}],
            },
        )
    assert query.data["items"] == [
        {"id": 1, "local_day": "2026-03-29"},
        {"id": 4, "local_day": "2026-10-25"},
    ]
    assert aggregate.data["rows"] == [{"local_weekday": 7, "days": 2}]


async def test_local_date_bucket_and_metric_filters(time_database: Path) -> None:
    async with Client(create_server(time_database)) as client:
        result = await client.call_tool(
            "qso.aggregate",
            {
                "scope": {"station_scope": "all"},
                "timezone": "Europe/Prague",
                "group_by": [{"field": "local_day", "interval": "month", "as": "month"}],
                "metrics": [
                    {
                        "function": "count",
                        "as": "night",
                        "filters": {
                            "conditions": [
                                {"field": "local_hour", "op": "between", "value": [0, 1]}
                            ]
                        },
                    }
                ],
                "order_by": [{"field": "month", "direction": "asc"}],
            },
        )
    assert result.data["rows"] == [
        {"month": None, "night": 0},
        {"month": "2026-03", "night": 2},
        {"month": "2026-10", "night": 0},
    ]


async def test_timezone_is_per_request_and_null_dates_remain_unknown(time_database: Path) -> None:
    async with Client(create_server(time_database)) as client:

        async def read(zone: str) -> list[dict[str, int | None]]:
            return (
                await client.call_tool(
                    "qso.query",
                    {
                        "scope": {"station_scope": "all"},
                        "timezone": zone,
                        "fields": ["id", "local_hour"],
                        "filters": {
                            "conditions": [{"field": "id", "op": "in", "value": [1, 6, 7]}]
                        },
                        "sort": [{"field": "id", "direction": "asc"}],
                    },
                )
            ).data["items"]

        utc, prague = await asyncio.gather(read("UTC"), read("Europe/Prague"))
    assert utc == [
        {"id": 1, "local_hour": 23},
        {"id": 6, "local_hour": None},
        {"id": 7, "local_hour": None},
    ]
    assert prague == [
        {"id": 1, "local_hour": 0},
        {"id": 6, "local_hour": None},
        {"id": 7, "local_hour": None},
    ]


@pytest.mark.parametrize(
    "tool,extra",
    [
        ("qso.query", {}),
        ("qso.aggregate", {"group_by": [], "metrics": [{"function": "count", "as": "n"}]}),
    ],
)
@pytest.mark.parametrize(
    "timezone",
    [
        "PRIVATE-UNKNOWN-ZONE",
        "localtime",
        "posixrules",
        "posix/Europe/Prague",
        "right/Europe/Prague",
        "x" * 5000,
    ],
    ids=["unknown", "machine_local", "machine_rules", "posix", "right", "overlong"],
)
async def test_unknown_timezone_rejected_before_opening_database(
    tmp_path: Path, tool: str, extra: dict[str, Any], timezone: str
) -> None:
    async with Client(create_server(tmp_path / "missing.sqlite")) as client:
        with pytest.raises(ToolError, match="IANA timezone"):
            await client.call_tool(
                tool,
                {"scope": {"station_scope": "all"}, "timezone": timezone, **extra},
            )


async def test_timezone_schema_and_usage_privacy(time_database: Path, tmp_path: Path) -> None:
    log = tmp_path / "usage.jsonl"
    server = create_server(time_database, log)
    tools = {tool.name: tool for tool in await server.list_tools()}
    for name in ["qso.query", "qso.aggregate"]:
        timezone = tools[name].parameters["properties"]["timezone"]
        assert timezone["default"] == "UTC"
        assert "IANA" in timezone["description"]
        assert "local_" in timezone["description"]
    async with Client(server) as client:
        schema = (await client.call_tool("qlog.get_schema", {"format": "compact"})).data["qso"]
        for name in ["hour", "weekday", "local_day", "local_hour", "local_weekday"]:
            field = schema["fields"][name]
            metadata = schema["field_types"][field["type_ref"]] | field
            assert metadata["filterable"] is True
        local = await client.call_tool(
            "qso.query",
            {
                "scope": {"station_scope": "all"},
                "timezone": "Pacific/Chatham",
                "fields": ["local_day", "local_hour"],
                "filters": {"conditions": [{"field": "id", "op": "eq", "value": 1}]},
            },
        )
        await client.call_tool(
            "qso.aggregate",
            {
                "scope": {"station_scope": "all"},
                "timezone": "Pacific/Chatham",
                "group_by": ["local_hour"],
                "metrics": [{"function": "count", "as": "qsos"}],
            },
        )
        with pytest.raises(ToolError, match="IANA timezone"):
            await client.call_tool(
                "qso.query",
                {"scope": {"station_scope": "all"}, "timezone": "PRIVATE-UNKNOWN-ZONE"},
            )
    assert local.data["items"] == [{"local_day": "2026-03-29", "local_hour": 13}]
    content = log.read_text()
    assert "Pacific/Chatham" not in content
    assert "PRIVATE-UNKNOWN-ZONE" not in content
    events = [json.loads(line) for line in content.splitlines()]
    for event in events:
        if event["tool"] in {"qso.query", "qso.aggregate"}:
            assert event["arguments"]["has_timezone"] is True
