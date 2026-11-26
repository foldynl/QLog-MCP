"""Partitioned QSO comparisons through the public MCP contract."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

import qlog_mcp.qso as qso_module
from qlog_mcp.server import create_server


@pytest.fixture
def partition_database(tmp_path: Path) -> Path:
    path = tmp_path / "partitions.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE contacts (
                id INTEGER PRIMARY KEY, start_time TEXT, callsign TEXT, band TEXT,
                mode TEXT, dxcc INTEGER, station_callsign TEXT, pota_ref TEXT,
                my_pota_ref TEXT, band_rx TEXT, fields JSON, submode TEXT
            );
            INSERT INTO contacts (id, start_time, callsign, band, mode, dxcc,
                                  station_callsign, pota_ref, my_pota_ref) VALUES
                (1, '2026-01-01T10:00:00Z', 'A', '20m', 'FT8', 291,
                 'OP_LEFT_SECRET', 'K-0001,K-0001,K-0002', NULL),
                (2, '2026-01-02T10:00:00Z', 'B', '20m', 'CW', 291,
                 'OP_RIGHT_SECRET', NULL, 'K-0001'),
                (3, '2026-01-03T10:00:00Z', 'C', '20m', 'FT8', 339,
                 'OP_LEFT_SECRET', 'JA-0001,JA-0001', NULL),
                (4, '2026-01-04T10:00:00Z', 'D', '20m', 'FT8', 339,
                 'OP_LEFT_SECRET', 'JA-0001', NULL),
                (5, '2026-01-05T10:00:00Z', 'E', '15m', 'FT8', 291,
                 'OP_LEFT_SECRET', NULL, NULL),
                (6, '2026-01-06T10:00:00Z', 'F', '15m', 'CW', 339,
                 'OP_RIGHT_SECRET', NULL, NULL),
                (7, '2026-01-07T10:00:00Z', 'G', '40m', 'SSB', 110,
                 'OP_LEFT_SECRET', NULL, NULL),
                (8, '2026-01-08T10:00:00Z', 'H', NULL, 'FT8', 291,
                 'OP_LEFT_SECRET', NULL, NULL),
                (9, '2026-01-09T10:00:00Z', 'I', '', 'CW', 291,
                 'OP_RIGHT_SECRET', NULL, NULL),
                (10, '2026-01-10T10:00:00Z', 'J', '10m', 'FT8', NULL,
                 'OP_LEFT_SECRET', NULL, NULL),
                (11, '2026-01-11T10:00:00Z', 'K', '6m', 'FT8', 150,
                 'OTHER_SECRET', NULL, NULL),
                (12, '2026-01-12T10:00:00Z', 'L', '80m', 'CW', 160,
                 'OP_RIGHT_SECRET', NULL, NULL);
        """)
    return path


def comparison(**overrides: Any) -> dict[str, Any]:
    return {
        "left": {
            "scope": {
                "station_scope": "callsign",
                "station_callsigns": [{"callsign": "OP_LEFT_SECRET"}],
            },
            "key": "dxcc",
            "filters": {"conditions": [{"field": "mode", "op": "eq", "value": "FT8"}]},
        },
        "right": {
            "scope": {
                "station_scope": "callsign",
                "station_callsigns": [{"callsign": "OP_RIGHT_SECRET"}],
            },
            "key": "dxcc",
            "filters": {"conditions": [{"field": "mode", "op": "eq", "value": "CW"}]},
        },
        "relation": "left_only",
        "partition_by": ["band"],
        **overrides,
    }


@pytest.mark.parametrize(
    "relation,keys",
    [
        ("both", [(None, 291), ("20m", 291)]),
        ("left_only", [("15m", 291), ("20m", 339)]),
        ("right_only", [("15m", 339), ("80m", 160)]),
        (
            "either",
            [(None, 291), ("15m", 291), ("15m", 339), ("20m", 291), ("20m", 339), ("80m", 160)],
        ),
    ],
)
async def test_membership_is_compared_within_each_band(
    partition_database: Path, relation: str, keys: list[tuple[str | None, int]]
) -> None:
    async with Client(create_server(partition_database)) as client:
        result = (await client.call_tool("qso.compare_sets", comparison(relation=relation))).data
    assert "summary" not in result
    assert result["partition_by"] == ["band"]
    assert [(item["partition"]["band"], item["key"]) for item in result["items"]] == keys
    assert result["summaries"] == [
        {
            "partition": {"band": None},
            "summary": {
                "left_values": 1,
                "right_values": 1,
                "both_values": 1,
                "left_only_values": 0,
                "right_only_values": 0,
                "either_values": 1,
            },
        },
        {
            "partition": {"band": "10m"},
            "summary": {
                "left_values": 0,
                "right_values": 0,
                "both_values": 0,
                "left_only_values": 0,
                "right_only_values": 0,
                "either_values": 0,
            },
        },
        {
            "partition": {"band": "15m"},
            "summary": {
                "left_values": 1,
                "right_values": 1,
                "both_values": 0,
                "left_only_values": 1,
                "right_only_values": 1,
                "either_values": 2,
            },
        },
        {
            "partition": {"band": "20m"},
            "summary": {
                "left_values": 2,
                "right_values": 1,
                "both_values": 1,
                "left_only_values": 1,
                "right_only_values": 0,
                "either_values": 2,
            },
        },
        {
            "partition": {"band": "40m"},
            "summary": {
                "left_values": 0,
                "right_values": 0,
                "both_values": 0,
                "left_only_values": 0,
                "right_only_values": 0,
                "either_values": 0,
            },
        },
        {
            "partition": {"band": "80m"},
            "summary": {
                "left_values": 0,
                "right_values": 1,
                "both_values": 0,
                "left_only_values": 0,
                "right_only_values": 1,
                "either_values": 1,
            },
        },
    ]


async def test_evidence_stays_in_its_partition_and_summaries_survive_pagination(
    partition_database: Path,
) -> None:
    arguments = comparison(relation="either", limit=2, sort=[{"field": "key", "direction": "desc"}])
    async with Client(create_server(partition_database)) as client:
        first = (await client.call_tool("qso.compare_sets", arguments)).data
        second = (await client.call_tool("qso.compare_sets", {**arguments, "offset": 2})).data
        beyond = (await client.call_tool("qso.compare_sets", {**arguments, "offset": 999})).data
    assert first["summaries"] == second["summaries"] == beyond["summaries"]
    assert [(item["partition"]["band"], item["key"]) for item in first["items"]] == [
        (None, 291),
        ("15m", 339),
    ]
    assert first["page"] == {
        "limit": 2,
        "offset": 0,
        "returned": 2,
        "has_more": True,
        "next_offset": 2,
    }
    assert second["items"][1] == {
        "partition": {"band": "20m"},
        "key": 339,
        "left_qso_count": 2,
        "right_qso_count": 0,
        "left_first_qso": "2026-01-03T10:00:00Z",
        "left_last_qso": "2026-01-04T10:00:00Z",
        "right_first_qso": None,
        "right_last_qso": None,
    }
    assert beyond["items"] == []
    assert beyond["page"]["has_more"] is False


async def test_paired_list_keys_deduplicate_items_inside_each_partition(
    partition_database: Path,
) -> None:
    arguments = comparison(relation="either")
    arguments["left"]["key"] = "pota_ref"
    arguments["right"]["key"] = "my_pota_ref"
    async with Client(create_server(partition_database)) as client:
        result = (await client.call_tool("qso.compare_sets", arguments)).data
    assert [
        (item["partition"], item["key"], item["left_qso_count"], item["right_qso_count"])
        for item in result["items"]
    ] == [
        ({"band": "20m"}, "JA-0001", 2, 0),
        ({"band": "20m"}, "K-0001", 1, 1),
        ({"band": "20m"}, "K-0002", 1, 0),
    ]


@pytest.mark.parametrize("tool", ["qso.compare_sets", "catalog.match_qso"])
async def test_only_matching_qsos_have_list_keys_normalized(
    catalog_match_database: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
) -> None:
    matching_refs = "K-0001,K-0001,OK-0001"
    excluded_refs = ",".join(f"K-{number:04}" for number in range(9000, 9020))
    with sqlite3.connect(catalog_match_database) as db:
        db.execute("UPDATE contacts SET pota_ref = ? WHERE id = 1", (matching_refs,))
        db.executemany(
            "INSERT INTO contacts (id, callsign, band, pota_ref) VALUES (?, 'TEST', '40m', ?)",
            [(number, excluded_refs) for number in range(1000, 1100)],
        )
    normalized: list[Any] = []
    normalize = qso_module._list_values

    def record_normalization(field: str, value: Any) -> str:
        normalized.append(value)
        return normalize(field, value)

    monkeypatch.setattr(qso_module, "_list_values", record_normalization)
    scope = {"station_scope": "all"}
    filters = {"conditions": [{"field": "id", "op": "eq", "value": 1}]}
    if tool == "qso.compare_sets":
        side = {"scope": scope, "key": "pota_ref", "filters": filters}
        arguments = {"left": side, "right": side, "relation": "both", "partition_by": ["band"]}
    else:
        arguments = {
            "catalog": "pota",
            "qso_field": "pota_ref",
            "scope": scope,
            "qso_filters": filters,
            "relation": "matched",
            "partition_by": ["band"],
            "fields": ["reference", "qso_count"],
        }
    async with Client(create_server(catalog_match_database)) as client:
        result = (await client.call_tool(tool, arguments)).data
    assert normalized and all(value == matching_refs for value in normalized)
    assert len(normalized) <= (2 if tool == "qso.compare_sets" else 1)
    key = "key" if tool == "qso.compare_sets" else "reference"
    assert [item[key] for item in result["items"]] == ["K-0001", "OK-0001"]
    count_fields = (
        ("left_qso_count", "right_qso_count") if tool == "qso.compare_sets" else ("qso_count",)
    )
    assert all(item[field] == 1 for item in result["items"] for field in count_fields)
    empty_group = next(
        group for group in result["summaries"] if group["partition"] == {"band": "40m"}
    )
    count = "both_values" if tool == "qso.compare_sets" else "matched_values"
    assert empty_group["summary"][count] == 0


async def test_text_partitions_compare_ignoring_case_across_scopes(
    partition_database: Path,
) -> None:
    with sqlite3.connect(partition_database) as db:
        db.execute("UPDATE contacts SET band = '20M' WHERE id = 2")
    async with Client(create_server(partition_database)) as client:
        result = (await client.call_tool("qso.compare_sets", comparison(relation="both"))).data
    assert len(result["summaries"]) == 6
    assert [
        (item["partition"]["band"].lower(), item["key"])
        for item in result["items"]
        if item["partition"]["band"]
    ] == [("20m", 291)]


async def test_boolean_and_utc_calendar_dimensions_keep_types(partition_database: Path) -> None:
    with sqlite3.connect(partition_database) as db:
        db.execute("UPDATE contacts SET band_rx = '40m' WHERE id IN (5, 6)")
    async with Client(create_server(partition_database)) as client:
        result = (
            await client.call_tool(
                "qso.compare_sets", comparison(partition_by=["is_cross_band", "year"])
            )
        ).data
    assert [entry["partition"] for entry in result["summaries"]] == [
        {"is_cross_band": False, "year": "2026"},
        {"is_cross_band": True, "year": "2026"},
    ]


async def test_empty_scope_returns_empty_summaries(partition_database: Path) -> None:
    arguments = comparison()
    for side in ("left", "right"):
        arguments[side]["scope"]["date_from"] = "2030-01-01"
    async with Client(create_server(partition_database)) as client:
        result = (await client.call_tool("qso.compare_sets", arguments)).data
    assert result["summaries"] == result["items"] == []
    assert result["page"]["has_more"] is False


@pytest.mark.parametrize("count", [100, 101])
async def test_partition_limit_counts_the_union_before_filters(
    partition_database: Path,
    count: int,
) -> None:
    with sqlite3.connect(partition_database) as db:
        db.execute("DELETE FROM contacts")
        db.executemany(
            "INSERT INTO contacts (id, callsign, band, mode, station_callsign) "
            "VALUES (?, 'A', ?, 'SSB', ?)",
            [
                (index, f"B{index:03}", "OP_LEFT_SECRET" if index % 2 else "OP_RIGHT_SECRET")
                for index in range(count)
            ],
        )
    async with Client(create_server(partition_database)) as client:
        if count == 101:
            with pytest.raises(ToolError, match="more than 100 partitions"):
                await client.call_tool("qso.compare_sets", comparison())
        else:
            result = (await client.call_tool("qso.compare_sets", comparison())).data
            assert len(result["summaries"]) == 100
            assert result["items"] == []


@pytest.mark.parametrize(
    "fields,message",
    [
        ([], "at least 1"),
        (["band", "mode", "year", "month"], "at most 3"),
        (["band", "band"], "Duplicate"),
        (["missing"], "Unknown QSO partition"),
        (["tx_power"], "unavailable"),
        (["pota_ref"], "cannot be used"),
        (["extra_fields"], "cannot be used"),
    ],
)
async def test_invalid_dimensions_are_rejected(
    partition_database: Path,
    fields: list[str],
    message: str,
) -> None:
    async with Client(create_server(partition_database)) as client:
        with pytest.raises(ToolError, match=message):
            await client.call_tool("qso.compare_sets", comparison(partition_by=fields))


async def test_public_partition_schema_and_usage_privacy(
    partition_database: Path,
    tmp_path: Path,
) -> None:
    log = tmp_path / "usage.jsonl"
    server = create_server(partition_database, log)
    tool = next(tool for tool in await server.list_tools() if tool.name == "qso.compare_sets")
    parameter = tool.parameters["properties"]["partition_by"]
    array = next(item for item in parameter["anyOf"] if item.get("type") == "array")
    assert array["minItems"] == 1 and array["maxItems"] == 3
    assert "before" in parameter["description"] and "filters" in parameter["description"]
    assert "summaries" in tool.output_schema["description"]
    async with Client(server) as client:
        await client.call_tool("qso.compare_sets", comparison())
    content = log.read_text()
    assert "OP_LEFT_SECRET" not in content and "OP_RIGHT_SECRET" not in content
    assert "FT8" not in content and "K-0001" not in content
    event = json.loads(content)
    assert event["arguments"]["partition_by"] == ["band"]
    assert event["result"]["partitions"] == 6
    assert len(event["sql"]) == 1
