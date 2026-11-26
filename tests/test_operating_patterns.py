"""Public operating-history evidence for opportunity selection."""

import json
import sqlite3

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from qlog_mcp.server import create_server


@pytest.fixture
def operating_database(tmp_path):
    path = tmp_path / "operating.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE contacts (
                id INTEGER PRIMARY KEY, start_time TEXT, callsign TEXT,
                station_callsign TEXT, operator TEXT, my_gridsquare TEXT,
                band TEXT, freq REAL, mode TEXT, submode TEXT, contest_id TEXT,
                prop_mode TEXT, sat_name TEXT, my_pota_ref TEXT, pota_ref TEXT,
                my_sig TEXT, my_sig_info TEXT, sig TEXT, sig_info TEXT,
                my_sota_ref TEXT, sota_ref TEXT, my_wwff_ref TEXT, wwff_ref TEXT,
                my_iota TEXT, iota TEXT, swl TEXT, qso_complete TEXT
            );
            CREATE TABLE bands (name TEXT, start_freq REAL, end_freq REAL);
            INSERT INTO bands VALUES ('20m', 14, 14.35);
        """)
        rows = [
            # A mixed day, with the real opener missing a band.
            (1, "2025-01-01T08:00:00Z", None, "SSB", None, None),
            (2, "2025-01-01T09:00:00Z", "2m", "Q65", "EME", "TEST"),
            (3, "2025-01-01T10:00:00Z", "70cm", "FM", "SAT", "TEST"),
            (4, "2025-01-02T10:00:00Z", "70cm", "FM", "SAT", None),
            (5, "2025-06-02T10:00:00Z", "70cm", "FM", "SAT", None),
            (6, "invalid", "2m", "Q65", None, None),
            (7, "2025-06-03T10:00:00Z", None, "MFSK", "unexpected", "  "),
        ]
        db.executemany(
            """
            INSERT INTO contacts
              (id,start_time,callsign,station_callsign,operator,my_gridsquare,
               band,mode,prop_mode,contest_id)
            VALUES (?,?,'DX-PRIVATE','LOCAL-PRIVATE','OP-PRIVATE','JO70AA',?,?,?,?)
        """,
            rows,
        )
        db.execute(
            "UPDATE contacts SET my_pota_ref='US-0001,US-0002',"
            "pota_ref='CA-0001',my_sig='POTA',my_sig_info='US-0001' WHERE id=3"
        )
        db.execute("UPDATE contacts SET my_sig=' pota ',my_sig_info='US-0001' WHERE id=4")
        db.execute("UPDATE contacts SET sat_name='AO-7' WHERE id=6")
        db.execute("UPDATE contacts SET submode='FT8',freq=14.074 WHERE id=7")
        db.executemany(
            """
            INSERT INTO contacts
              (id,start_time,callsign,station_callsign,operator,band,mode,contest_id)
            VALUES (?,'2025-01-01T12:00:00Z','DX-PRIVATE','LOCAL-PRIVATE',
                    'OP-PRIVATE','40m','CW','TEST')
        """,
            [(i,) for i in range(10, 210)],
        )
        for i, fields in [
            (210, {"swl": "Y"}),
            (211, {"qso_complete": "N"}),
            (212, {"swl": "Y", "qso_complete": "NIL"}),
            (213, {"operator": "OTHER", "prop_mode": "EME"}),
        ]:
            db.execute(
                """
                INSERT INTO contacts
                  (id,start_time,callsign,station_callsign,operator,band,mode)
                VALUES (?,'2025-07-01T12:00:00Z','DX-PRIVATE','LOCAL-PRIVATE',
                        'OP-PRIVATE','20m','CW')
            """,
                (i,),
            )
            for name, value in fields.items():
                db.execute(f'UPDATE contacts SET "{name}"=? WHERE id=?', (value, i))
    return path


SCOPE = {
    "station_scope": "callsign",
    "station_callsigns": [{"callsign": "LOCAL-PRIVATE"}],
    "operator_callsigns": ["OP-PRIVATE"],
}


def context(data, dimension, value, side=None):
    return next(
        item
        for item in data["contexts"]
        if (item["dimension"], item["value"], item["side"]) == (dimension, value, side)
    )


async def test_patterns_count_days_contexts_and_true_openers(operating_database):
    async with Client(create_server(operating_database)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE})
        ).structured_content

    assert data["scoped_qsos"] == 210
    assert data["excluded_qsos"] == 3
    assert data["subject"] == "operator"
    overall = context(data, "overall", "all")
    assert overall["evidence"]["qso_count"] == 207
    assert overall["evidence"]["active_days"] == 4
    assert overall["evidence"]["active_months"] == 2
    assert overall["evidence"]["missing_datetime"] == 1
    assert data["calendar_months"] == 6
    assert data["contest_days"] == {"tagged_only": 0, "untagged_only": 3, "mixed": 1}
    assert overall["band_modes"][0]["band"] == "70cm"
    assert overall["band_modes"][0]["active_days"] == 3
    assert overall["band_modes"][0]["opening_days"] == 2
    assert overall["band_modes"][0]["last_qso"] == "2025-06-02T10:00:00Z"
    assert overall["classified_band_mode_qsos"] == 206
    contest = context(data, "contest", "tagged")
    assert contest["evidence"]["qso_count"] == 202
    assert contest["band_modes"][0]["band"] == "40m"
    assert next(row for row in contest["band_modes"] if row["band"] == "2m")["opening_days"] == 1
    assert context(data, "propagation", "EME")["evidence"]["qso_count"] == 1
    assert context(data, "propagation", "SAT")["evidence"]["active_days"] == 3
    assert context(data, "propagation", "unknown")["evidence"]["qso_count"] == 202
    assert context(data, "propagation", "unrecognized")["band_modes"][0]["mode"] == "FT8"
    assert context(data, "program", "POTA", "logging")["evidence"]["qso_count"] == 2
    assert context(data, "program", "POTA", "contacted")["evidence"]["qso_count"] == 1


async def test_scope_and_filters_apply_before_opening_selection(operating_database):
    args = {
        "scope": SCOPE,
        "filters": {"conditions": [{"field": "band", "op": "eq", "value": "70cm"}]},
    }
    async with Client(create_server(operating_database)) as client:
        data = (await client.call_tool("qso.operating_patterns", args)).structured_content
    item = context(data, "overall", "all")
    assert item["evidence"]["qso_count"] == 3
    assert item["band_modes"][0]["opening_days"] == 3
    assert item["evidence"]["active_days"] == 3


async def test_empty_and_reduced_schema(tmp_path):
    path = tmp_path / "minimal.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE contacts (id INTEGER PRIMARY KEY, start_time TEXT, callsign TEXT)")
    async with Client(create_server(path)) as client:
        data = (
            await client.call_tool(
                "qso.operating_patterns",
                {
                    "scope": {
                        "station_scope": "all",
                        "date_from": "2025-01-01",
                        "date_to": "2025-12-31",
                    }
                },
            )
        ).structured_content
        assert data["scoped_qsos"] == 0
        assert data["calendar_months"] == 12
        assert data["contest_days"] is None
        assert data["contexts"] == []
        assert "propagation_mode" in data["unavailable_fields"]
        with pytest.raises(ToolError, match="unavailable"):
            await client.call_tool(
                "qso.operating_patterns",
                {
                    "scope": {"station_scope": "all"},
                    "filters": {
                        "conditions": [{"field": "propagation_mode", "op": "eq", "value": "SAT"}]
                    },
                },
            )


async def test_schema_lazy_start_and_privacy(operating_database, tmp_path):
    server = create_server(tmp_path / "absent.sqlite")
    tool = next(t for t in await server.list_tools() if t.name == "qso.operating_patterns")
    assert tool.parameters["required"] == ["scope"]
    assert tool.parameters["additionalProperties"] is False
    assert tool.output_schema["description"]
    assert not (tmp_path / "absent.sqlite").exists()

    log = tmp_path / "usage.jsonl"
    async with Client(create_server(operating_database, log)) as client:
        await client.call_tool(
            "qso.operating_patterns",
            {
                "scope": SCOPE,
                "filters": {
                    "conditions": [{"field": "callsign", "op": "eq", "value": "DX-PRIVATE"}]
                },
            },
        )
    raw = log.read_text()
    for private in ["DX-PRIVATE", "LOCAL-PRIVATE", "OP-PRIVATE", "JO70AA", "US-0001"]:
        assert private not in raw
    event = json.loads(raw.splitlines()[0])
    assert event["arguments"]["scope"]["operator_callsign_count"] == 1


async def test_program_sides_and_explicit_exclusions(operating_database):
    with sqlite3.connect(operating_database) as db:
        db.execute("""UPDATE contacts SET my_sota_ref='OK/ST-001', sota_ref='G/LD-001',
                      my_wwff_ref='OKFF-0001', wwff_ref='GFF-0001',
                      my_iota='EU-001', iota='EU-002' WHERE id=2""")
    async with Client(create_server(operating_database)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE})
        ).structured_content
    for program in ["SOTA", "WWFF", "IOTA"]:
        for side in ["logging", "contacted"]:
            assert context(data, "program", program, side)["evidence"]["qso_count"] == 1
    sat = context(data, "propagation", "SAT")
    assert sat["evidence"]["active_months"] == 2
    assert sat["utc_blocks"] == [{"start_hour": 6, "qso_count": 3, "active_days": 3}]


async def test_minimal_populated_log_and_unknown_dates(tmp_path):
    path = tmp_path / "minimal.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE contacts (id INTEGER PRIMARY KEY, start_time TEXT, callsign TEXT);
            INSERT INTO contacts VALUES (1,'2025-02-02T01:00:00Z','A'),(2,NULL,'B');
        """)
    async with Client(create_server(path)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": {"station_scope": "all"}})
        ).structured_content
    assert data["calendar_months"] == 1
    assert data["subject"] == "station_selection"
    overall = context(data, "overall", "all")
    assert overall["evidence"]["missing_datetime"] == 1
    assert overall["classified_band_mode_qsos"] == 0
    assert overall["band_modes"] == []
    assert len(data["contexts"]) == 1


async def test_first_contact_ties_and_bounded_choices(operating_database):
    with sqlite3.connect(operating_database) as db:
        db.executemany(
            """INSERT INTO contacts
            (id,start_time,callsign,station_callsign,operator,band,mode)
            VALUES (?,?,'DX','LOCAL-PRIVATE','OP-PRIVATE',?,'CW')""",
            [
                (220, "2025-01-02T10:00:00Z", "6m"),
                (221, "2025-01-03T01:00:00Z", "80m"),
                (222, "2025-01-04T01:00:00Z", "160m"),
            ],
        )
    async with Client(create_server(operating_database)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE})
        ).structured_content
    overall = context(data, "overall", "all")
    assert len(overall["band_modes"]) == 3
    assert overall["omitted_band_modes"] == 4
    # Contact 4 is earlier in the stable tie order than contact 220.
    assert overall["band_modes"][0]["opening_days"] == 2


async def test_legacy_pota_without_dedicated_columns(tmp_path):
    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE contacts (
                id INTEGER PRIMARY KEY, start_time TEXT, callsign TEXT,
                my_sig TEXT, my_sig_info TEXT, sig TEXT, sig_info TEXT
            );
            INSERT INTO contacts VALUES
                (1,'2025-01-01','A','POTA','US-0001','POTA','CA-0001'),
                (2,'2025-01-02','A','POTA','   ','POTA',NULL);
        """)
    async with Client(create_server(path)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": {"station_scope": "all"}})
        ).structured_content
    assert context(data, "program", "POTA", "logging")["evidence"]["qso_count"] == 1
    assert context(data, "program", "POTA", "contacted")["evidence"]["qso_count"] == 1
    assert "my_pota_ref" in data["unavailable_fields"]


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"scope": {"station_scope": "callsign"}},
        {"scope": {"station_scope": "all", "date_from": "2025-02-01", "date_to": "2025-01-01"}},
        {"scope": {"station_scope": "all"}, "limit": 100},
    ],
)
async def test_invalid_contract(operating_database, args):
    async with Client(create_server(operating_database)) as client:
        with pytest.raises(ToolError):
            await client.call_tool("qso.operating_patterns", args)


async def test_counts_share_a_read_snapshot(operating_database, monkeypatch):
    from qlog_mcp.qso import QsoQuery

    with sqlite3.connect(operating_database) as db:
        db.execute("PRAGMA journal_mode=WAL")
    original = QsoQuery._execute_sql
    changed = False

    async def execute(connection, sql, parameters):
        nonlocal changed
        rows = await original(connection, sql, parameters)
        if not changed:
            with sqlite3.connect(operating_database) as writer:
                writer.execute("DELETE FROM contacts")
            changed = True
        return rows

    monkeypatch.setattr(QsoQuery, "_execute_sql", staticmethod(execute))
    async with Client(create_server(operating_database)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE})
        ).structured_content
    assert data["scoped_qsos"] == 210
    assert context(data, "overall", "all")["evidence"]["qso_count"] == 207


async def test_usage_error_text_is_private(operating_database, tmp_path, monkeypatch):
    from qlog_mcp.qso import QsoQuery

    async def fail(connection, sql, parameters):
        raise sqlite3.OperationalError("PRIVATE-UNTRUSTED-ERROR")

    monkeypatch.setattr(QsoQuery, "_execute_sql", staticmethod(fail))
    log = tmp_path / "errors.jsonl"
    async with Client(create_server(operating_database, log)) as client:
        with pytest.raises(ToolError, match="PRIVATE-UNTRUSTED-ERROR"):
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE})
    raw = log.read_text()
    assert "PRIVATE-UNTRUSTED-ERROR" not in raw
    assert "OP-PRIVATE" not in raw
    assert json.loads(raw)["outcome"] == "error"


async def test_missing_operator_identity_remains_station_selection(operating_database):
    with sqlite3.connect(operating_database) as db:
        db.execute("UPDATE contacts SET operator=' ' WHERE id=4")
    scope = {**SCOPE, "operator_callsigns": [" "]}
    async with Client(create_server(operating_database)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": scope})
        ).structured_content
    assert data["subject"] == "station_selection"
    assert context(data, "overall", "all")["evidence"]["qso_count"] == 1


async def test_sqlite_interpretable_year_zero_keeps_evidence(operating_database):
    with sqlite3.connect(operating_database) as db:
        db.execute("UPDATE contacts SET start_time='0000-01-01T12:00:00Z' WHERE id=4")
    async with Client(create_server(operating_database)) as client:
        data = (
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE})
        ).structured_content
    assert data["calendar_months"] == 2025 * 12 + 6
    assert context(data, "overall", "all")["evidence"]["first_qso"] == "0000-01-01T12:00:00Z"


async def test_llm_contract_explains_counts_missing_values_and_selection():
    tools = {tool.name: tool for tool in await create_server().list_tools()}
    tool = tools["qso.operating_patterns"]
    assert tool.parameters["properties"]["scope"]["description"]
    assert tool.parameters["properties"]["filters"]["description"]
    context_schema = tool.output_schema["properties"]["contexts"]["items"]
    props = context_schema["properties"]
    evidence = props["evidence"]
    pair = props["band_modes"]["items"]
    block = props["utc_blocks"]["items"]
    contest = next(
        schema
        for schema in tool.output_schema["properties"]["contest_days"]["anyOf"]
        if schema.get("type") == "object"
    )
    for definition in [tool.output_schema, context_schema, evidence, pair, block, contest]:
        assert definition["additionalProperties"] is False
        assert definition["description"]
        assert all(field.get("description") for field in definition["properties"].values())
    assert props["band_modes"]["maxItems"] == 3
    assert props["utc_blocks"]["maxItems"] == 4
    assert "qso.operating_patterns" in props["omitted_band_modes"]["description"]
    assert "same scope" in props["omitted_band_modes"]["description"]
    assert "AND" in props["omitted_band_modes"]["description"]
    assert "same context" in props["omitted_band_modes"]["description"]
    assert "overlap" in props["band_modes"]["description"]
    assert "denominator" in evidence["properties"]["active_days"]["description"]
    assert "unclassified" in pair["properties"]["opening_days"]["description"]
    assert "date bounds" in tool.description
    assert "current objective" in tool.description
    assert "unknown" in tool.description
    assert "omitted_band_modes" in tool.description
    assert "overall evidence.active_days" in tool.description
    assert "original" in tool.description
    assert "opening_days" in props["omitted_band_modes"]["description"]
    assert "local station" in props["side"]["description"]
    assert "remote" in props["side"]["description"]


async def test_discovered_counts_can_be_checked_with_aggregate(operating_database):
    filters = {"conditions": [{"field": "band", "op": "eq", "value": "70cm"}]}
    async with Client(create_server(operating_database)) as client:
        patterns = (
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE, "filters": filters})
        ).structured_content
        days = (
            await client.call_tool(
                "qso.aggregate",
                {
                    "scope": SCOPE,
                    "filters": filters,
                    "one_per_group": {"fields": ["day"], "keep": "first"},
                    "group_by": [],
                    "metrics": [{"function": "count", "as": "active_days"}],
                },
            )
        ).data
    assert (
        context(patterns, "propagation", "SAT")["evidence"]["active_days"]
        == days["rows"][0]["active_days"]
    )


@pytest.mark.parametrize("include_valid_sat", [False, True])
async def test_omitted_pair_lookup_preserves_population_and_context(
    operating_database, include_valid_sat
):
    with sqlite3.connect(operating_database) as db:
        # Excluded contacts on another date must not supply satellite/park evidence.
        db.execute("""UPDATE contacts SET prop_mode='SAT', my_pota_ref='US-0001'
                      WHERE id IN (210, 211, 212)""")
        db.executemany(
            """INSERT INTO contacts
            (id,start_time,callsign,station_callsign,operator,band,mode,prop_mode)
            VALUES (?,? ,?,'LOCAL-PRIVATE','OP-PRIVATE',?,?,?)""",
            [
                (220, None, "DX-PRIVATE", "2m", "Q65", None),
                (221, "2025-01-01T10:45:00Z", "DX-PRIVATE", "20m", "CW", "EME"),
                (222, "2025-01-01T11:00:00Z", "OUTSIDE-FILTER", "20m", "CW", "SAT"),
            ],
        )
        if include_valid_sat:
            db.execute("""INSERT INTO contacts
                (id,start_time,callsign,station_callsign,operator,band,mode,
                 prop_mode,my_sig,my_sig_info)
                VALUES (223,'2025-01-01T10:30:00Z','DX-PRIVATE','LOCAL-PRIVATE',
                        'OP-PRIVATE','20m','CW','SAT',' pota ','US-0001')""")
    base_filters = {
        "logic": "or",
        "conditions": [
            {"field": "callsign", "op": "eq", "value": "DX-PRIVATE"},
            {"field": "callsign", "op": "eq", "value": "ANOTHER-CALL"},
        ],
    }
    lookup_filters = {
        "logic": "and",
        "groups": [base_filters],
        "conditions": [
            {"field": "band", "op": "eq", "value": "20m"},
            {"field": "mode", "op": "eq", "value": "CW"},
        ],
    }
    async with Client(create_server(operating_database)) as client:
        original = (
            await client.call_tool(
                "qso.operating_patterns", {"scope": SCOPE, "filters": base_filters}
            )
        ).structured_content
        lookup = (
            await client.call_tool(
                "qso.operating_patterns", {"scope": SCOPE, "filters": lookup_filters}
            )
        ).structured_content
    overall = context(original, "overall", "all")
    assert overall["omitted_band_modes"] > 0
    assert not any(row["band"] == "20m" and row["mode"] == "CW" for row in overall["band_modes"])
    assert lookup["excluded_qsos"] == 3
    assert context(lookup, "overall", "all")["evidence"]["qso_count"] == 1 + include_valid_sat
    assert context(original, "propagation", "SAT")["evidence"]["active_days"] == 3
    if include_valid_sat:
        for dimension, value, side in [
            ("propagation", "SAT", None),
            ("program", "POTA", "logging"),
        ]:
            target = context(lookup, dimension, value, side)
            assert target["evidence"]["qso_count"] == 1
            assert target["evidence"]["active_days"] == 1
            assert target["band_modes"][0]["last_qso"] == "2025-01-01T10:30:00Z"
        original_pair = next(
            row
            for row in context(original, "propagation", "SAT")["band_modes"]
            if row["band"] == "20m"
        )
        # Lookup measures presence; the daily opener changes after filtering to a pair.
        assert original_pair["opening_days"] == 0
        assert context(lookup, "propagation", "SAT")["band_modes"][0]["opening_days"] == 1
    else:
        assert not any(
            row["dimension"] in {"propagation", "program"} and row["value"] in {"SAT", "POTA"}
            for row in lookup["contexts"]
        )


async def test_omitted_pair_with_only_excluded_contacts_has_no_evidence(operating_database):
    async with Client(create_server(operating_database)) as client:
        original = (
            await client.call_tool("qso.operating_patterns", {"scope": SCOPE})
        ).structured_content
        lookup = (
            await client.call_tool(
                "qso.operating_patterns",
                {
                    "scope": SCOPE,
                    "filters": {
                        "conditions": [
                            {"field": "band", "op": "eq", "value": "20m"},
                            {"field": "mode", "op": "eq", "value": "CW"},
                        ]
                    },
                },
            )
        ).structured_content
    assert context(original, "overall", "all")["omitted_band_modes"] > 0
    assert lookup["scoped_qsos"] == 3
    assert lookup["excluded_qsos"] == 3
    assert lookup["contexts"] == []
