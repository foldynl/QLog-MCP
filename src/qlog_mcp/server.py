"""FastMCP server and its public tools."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .catalog import (
    MAX_MATCH_PARTITION_FIELDS,
    CatalogMatchName,
    CatalogMatchSort,
    CatalogName,
    CatalogQuery,
    CatalogSort,
    MatchRelation,
    MembershipMatchBasis,
    MembershipMatchRelation,
    MembershipMatchSort,
)
from .database import Database
from .discovery import discover_database
from .errors import InvalidQueryError
from .geography import NearSearch
from .operating_patterns import OperatingPatterns
from .qso import (
    MAX_AGGREGATE_CALCULATIONS,
    MAX_SET_PARTITION_FIELDS,
    AggregateCalculation,
    AggregateHaving,
    AggregateMetric,
    AggregateSort,
    AggregateTopPerGroup,
    FilterGroup,
    GroupBySpec,
    LogScope,
    OnePerGroup,
    QsoQuery,
    QsoSchemaFormat,
    QsoSchemaOperation,
    QsoSetSpec,
    QsoTimezone,
    SetComparisonSort,
    SortSpec,
)
from .runtime import (
    BandmapSelection,
    HeardMeSelection,
    LiveContext,
    LiveSources,
    RuntimeClient,
    SourceSelection,
)
from .setops import SetRelation
from .usage_log import UsageLoggingMiddleware

READ_ONLY_TOOL = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def create_server(
    database_path: Path | None = None,
    usage_log_path: Path | None = None,
) -> FastMCP:
    """Create a configured QLog MCP server without opening the database."""
    database = Database(discover_database(database_path))
    qso = QsoQuery(database)
    catalogs = CatalogQuery(database, qso)
    runtime = RuntimeClient()

    # LLM clients otherwise tend to call qlog.get_schema before every operation even
    # though its capability snapshot normally stays valid for the server connection.
    server = FastMCP(
        name="QLog MCP",
        instructions=(
            "For factual questions about the current state of QLog or its connected devices, "
            "call qlog.get_live_context before answering. If this tool is available, try it "
            "before claiming that live state cannot be checked. Questions about recorded "
            "contacts, including the most recent QSO, use the historical QSO tools. "
            "Explain live connection failures in the user's language. Report current state "
            "as unknown after a failed read. Say QLog is closed only when this is known "
            "independently. Provide a previous reading only when the user asks for the last "
            "known state. "
            "Before the first live read, call qlog.list_live_sources to learn which sources "
            "are available and what each covers. Select only sources needed for the question "
            "and pass their names as sources to qlog.get_schema(domain='runtime') and "
            "qlog.get_live_context. Reuse the source list and schema for sources already "
            "known; fetch schema for a newly needed source and refresh metadata when QLog "
            "restarts, providers change or a source is rejected. Do not request all sources "
            "merely to answer a question about one subsystem. Read the selected field schema "
            "for meanings, types and units. "
            "Live context reads the latest state held by QLog, without new hardware polling; "
            "live values can change at any time, including between consecutive user messages. "
            "For each new question about current state, call qlog.get_live_context again "
            "for the relevant sources. Never assume a previous reading is still current. "
            "Source lists and field schemas may be reused; live values must be read again. "
            "Interpret null as unavailable "
            "or unknown and check per-field issues; null alone does not mean disconnected. "
            "Live state and radio-control profiles do not choose or change historical QSO scope. "
            "Before the first qso.query, qso.aggregate, qso.compare_sets or "
            "qso.operating_patterns call, use "
            "qlog.get_context and ask "
            "the user to choose "
            "a station callsign (optionally a grid), a station profile, or all QSOs. Reuse the "
            "chosen scope until the user changes it. Use station_scope='all' only when the user "
            "explicitly chooses all QSOs. Use catalog.match_qso when catalog metadata together "
            "with per-reference qso_count, first_qso, or last_qso answers the question. Prefer "
            "qso.aggregate for other statistical questions and qso.compare_sets when a question "
            "compares keys from two QSO populations, so individual QSOs are not transferred. "
            "Use qso.operating_patterns for compact historical evidence when personalizing "
            "opportunities. Match its activity context to live candidate attributes and "
            "prefer the operator's explicit objective over inferred interests. "
            "Choose an explicit recent date interval when recent habits matter. Activity counts "
            "are observations, not preference scores or future success probabilities. "
            "For an omitted band/mode pair, repeat qso.operating_patterns with the same scope "
            "and original filters AND band/mode equalities. Use presence counts and last_qso "
            "from the same context dimension/value/side with the original denominator. "
            "Lookup opening_days are recomputed after filtering. Blank activity tags remain unknown. "
            "For questions phrased 'for each X, return the top N Y', use qso.aggregate "
            "top_per_group; do not use one_per_group, which deduplicates individual QSOs before "
            "metrics are calculated. "
            "For generic stored-confirmation totals, use in ['Y', 'V'] on the selected "
            "received-status field; V is a legacy verified confirmation, not proof of "
            "current award credit. Use only Y when the user explicitly requests that raw "
            "status. For DXCC entity statistics and set comparisons, filter dxcc > 0 "
            "(my_dxcc > 0 for the logging side). Put the filter on the entity metric when "
            "other metrics count all QSOs. For DXCC catalog complements, filter code > 0 "
            "as well. Use the raw code 0 when inspecting records with no DXCC entity. "
            "For first/last known QSO start or end time, filter datetime or "
            "datetime_off with is_not_null before sorting; unknown times are not evidence "
            "that the scope has no QSOs. "
            "Call qlog.get_schema once for each QSO/catalog domain and each needed runtime "
            "source, and reuse that capability snapshot throughout the conversation. "
            "For QSO schema, prefer format='compact': all available fields and their full "
            "descriptions remain present, with shared field_types, enums and list_formats. "
            "Resolve type_ref, enum_ref and list_format_ref before choosing operators or "
            "interpreting values; field attributes override shared type defaults. Pass "
            "operations for only the query, aggregate, compare_sets or operating_patterns "
            "documentation needed. "
            "Fetch additional operation documentation when first needed; omitted sections "
            "do not mean those tools are unsupported. Query arguments remain unchanged. "
            "Do not call it before every operation; refresh it only after the MCP server or "
            "database changes, when QLog restarts or its providers change for the runtime "
            "domain, or after a compatibility error suggests that capabilities "
            "changed. Use the QSO schema to select group_by dimensions and functions supported "
            "by each metric field. For a "
            "list-valued field, use has/has_any/has_all for semantic item matching and "
            "explode=true when grouping or distinct-counting individual items. Use contains "
            "only to inspect malformed legacy list text. For a "
            "whole band or an approximate reference such as 14 MHz, filter by band; use "
            "frequency only for an exact frequency or subrange. Use "
            "local_day/local_hour/local_weekday with an explicit operator IANA timezone in "
            "qso.query or qso.aggregate for local routines; scope dates and other time fields "
            "stay UTC. Do not infer the operator's timezone from the server or client. Use "
            "the cached catalog schema before catalog.query or catalog.match_qso to discover "
            "which QLog reference directories, semantic fields, and QSO mappings are "
            "available. When a catalog has contacted- and logging-station mappings, use "
            "the QSO schema's side and paired_field metadata to choose the intended one. Use "
            "catalog.match_qso for present/absent set comparisons and fixed per-reference QSO "
            "statistics with catalog facts. "
            "For catalog questions phrased 'for each X', use catalog.match_qso partition_by "
            "so the server compares every observed QSO partition in one call. "
            "For two QSO populations compared 'for each X', use qso.compare_sets partition_by "
            "to compare keys inside each group rather than across the whole log. "
            "Catalog data supplies facts for analysis; apply award or contest rules outside "
            "this server. Membership data "
            "covers only club lists the user downloaded into QLog, not all clubs. Before "
            "analyzing a named club, verify it in membership_clubs; if absent, do not infer "
            "non-membership or use membership fields for that club. Membership catalogs do not "
            "support catalog.match_qso. Use membership.match_qso for worked or not-worked "
            "roster callsigns during recorded membership, member_clubs_at_qso_date only when "
            "the external rule uses the stored membership interval, and "
            "member_clubs_in_directory only for the local snapshot."
        ),
    )
    if usage_log_path is not None:
        server.add_middleware(UsageLoggingMiddleware(usage_log_path))

    @server.tool(
        name="qlog.get_context",
        description=(
            "Return historical logbook context from the database: log date range, available "
            "station callsign/grid pairs, operators and logging station profiles. Call this "
            "before the first QSO operation to choose a station scope; use qlog.get_live_context "
            "for current radio or application state."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def get_context() -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object containing database_schema, qso_count, first_qso and last_qso UTC "
                "timestamps, station_callsigns with optional grids, operators, and "
                "station_profiles for choosing a QSO scope. Time bounds use SQLite's UTC "
                "interpretation; missing or invalid timestamps that it cannot parse are ignored. "
                "Both bounds are null if no interpretable times exist. qso_count counts all QSOs."
            )
        ),
    ]:
        return await qso.context()

    @server.tool(
        name="qlog.list_live_sources",
        description=(
            "Discover the live data sources registered in a running QLog instance before "
            "the first live-state question. Returns source names and English descriptions "
            "of what state each exposes, when to use it and its limitations. It does not "
            "collect values or poll hardware: a listed source does not prove a device is "
            "connected. Choose only sources relevant to the question, get their field "
            "definitions using qlog.get_schema(domain='runtime', sources=[...]), then "
            "read them with qlog.get_live_context(sources=[...]). Reuse this list until "
            "QLog restarts, providers change or a requested source is rejected. Requires "
            "running QLog; no database or station scope is needed."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def list_live_sources() -> Annotated[
        LiveSources,
        Field(
            description=(
                "Available source names and QLog-owned descriptions in sources. Metadata "
                "only: use selected-source schema for field meanings and live context for "
                "current values. The list is not evidence of a ready device connection."
            )
        ),
    ]:
        return await runtime.sources()

    @server.tool(
        name="qlog.get_live_context",
        description=(
            "Use this tool before answering factual questions about the current state of "
            "QLog or its connected devices. Try it before claiming that live state cannot "
            "be checked. Live values can change at any time, including between consecutive "
            "user messages. For each new question about current state, call this tool again "
            "for the relevant sources. Never assume a previous reading is still current. "
            "Source lists and field schemas may be reused; live values must be read again. "
            "It reads the latest state held by QLog, such as its radio "
            "connection, VFO frequency and operating mode. Returns values and per-field "
            "collection issues, not historical QSOs. Discover sources with qlog.list_live_sources "
            "and request only those relevant to the question. First use "
            "qlog.get_schema(domain='runtime', sources=[...]) for their meanings and units. "
            "For example, select ['rig'] for the currently tuned amateur band, then derive "
            "the band from the advertised main VFO frequency in Hz. This reads only selected "
            "in-memory provider snapshots without "
            "new hardware polling or changing QLog. Unavailable or unknown values are null; "
            "partial collection failures preserve other providers' values. Requires running "
            "QLog. This tool is independent of the database and station scope. A failed "
            "connection leaves the current state unknown. Provide a previous reading only "
            "when the user asks for the last known state."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def get_live_context(
        sources: SourceSelection = None,
        heard_me: Annotated[
            HeardMeSelection | None,
            Field(
                description=(
                    "For questions such as who heard me on 20 m, use "
                    "{'band': '20m', 'limit': 5} to get the five latest matching reports. "
                    "QLog applies the band before the limit. This selects heard_me when "
                    "sources is omitted. An explicit sources list must include heard_me."
                )
            ),
        ] = None,
        bandmap: Annotated[
            BandmapSelection | None,
            Field(
                description=(
                    "Get brief, recent cluster spots on the band displayed in QLog's main "
                    "Band Map. Supply dxcc_status, limit, or both. QLog filters before the limit. "
                    "Check values.bandmap_snapshot.band for any band requested by the user. "
                    "This selects bandmap when sources is omitted. Include bandmap if sources "
                    "is explicit."
                )
            ),
        ] = None,
    ) -> Annotated[
        LiveContext,
        Field(
            description=(
                "Latest snapshots from requested QLog sources in values, with collection failures "
                "in issues keyed by the affected field names. No cross-provider atomicity "
                "or hardware refresh is implied."
            )
        ),
    ]:
        return await runtime.context(sources, heard_me, bandmap)

    @server.tool(
        name="qlog.get_capabilities",
        description="Return capabilities supported by this QLog MCP server.",
        annotations=READ_ONLY_TOOL,
    )
    def get_capabilities() -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object containing server, stage, database_configured, QSO support flags and "
                "semantic field names, supported catalog operations and names, and membership "
                "roster matching, and runtime tool support (not QLog availability). "
                "Membership data remains limited to lists downloaded into QLog; "
                "use qlog.get_schema to verify database fields and catalogs."
            )
        ),
    ]:
        return {
            "server": "qlog-mcp",
            "stage": "qso-query",
            "database_configured": database.path is not None,
            "qso": {
                "query": True,
                "aggregate": True,
                "compare_sets": True,
                "operating_patterns": True,
                "fields": qso.supported_field_names(),
            },
            "catalog": {
                "query": True,
                "match_qso": True,
                "names": catalogs.supported_catalog_names(),
            },
            "membership": {"match_qso": True},
            "runtime": {
                "get_live_context": True,
                "schema": True,
                "list_live_sources": True,
                "source_selection": True,
            },
        }

    @server.tool(
        name="qlog.get_schema",
        description=(
            "Describe available semantic fields and operations for QSO, catalog or runtime "
            "data. Call "
            "once per needed domain for the current server connection and reuse the result; "
            "repeat after the server or database changes, after a compatibility error, or "
            "when QLog restarts or its runtime providers change. For runtime, request only "
            "needed sources advertised by qlog.list_live_sources; reuse schema for known "
            "sources and fetch definitions for a newly needed source. For QSO, prefer compact "
            "format to share repeated metadata while retaining all fields and descriptions. "
            "Use operations to limit operation documentation, and fetch another operation's "
            "documentation when first needed."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def get_schema(
        domain: Annotated[
            Literal["qso", "catalog", "runtime"],
            Field(
                description=(
                    "Use 'qso' for recorded contacts and their query operations, "
                    "'catalog' for stored reference directories, or 'runtime' for fields "
                    "exposed by providers in a running QLog instance. Default: 'qso'."
                )
            ),
        ] = "qso",
        sources: SourceSelection = None,
        format: Annotated[
            QsoSchemaFormat,
            Field(
                description=(
                    "QSO schema representation: 'full' preserves the original inline "
                    "definitions (default); 'compact' retains every available field and full "
                    "description with type_ref, enum_ref and list_format_ref pointing to "
                    "shared definitions. Compact is supported only for domain='qso'. "
                    "This changes metadata representation, not query arguments or values."
                )
            ),
        ] = "full",
        operations: Annotated[
            list[QsoSchemaOperation] | None,
            Field(
                min_length=1,
                description=(
                    "QSO-only operation documentation to include: 'query', 'aggregate', "
                    "'compare_sets', 'operating_patterns'. Omit or use null for all. "
                    "A non-empty selection retains "
                    "all fields and common filtering metadata, but includes aggregation, "
                    "set_comparison and operating_patterns sections only when requested. "
                    "This does not disable "
                    "tools; fetch additional operation documentation when first needed."
                ),
            ),
        ] = None,
    ) -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object keyed by domain. The qso schema describes QSO fields, filtering, and "
                "aggregation, with optional unit and enum metadata including status meanings. "
                "These metadata do not convert values or restrict historical status codes. "
                "In compact QSO schemas, type_ref points to field_types: merge the shared "
                "definition with field attributes, which override shared defaults. enum_ref "
                "points to enums; list_format_ref points to list_formats and supplies "
                "list_semantics. reference_rules explains these references. All available "
                "fields and their complete descriptions remain present. "
                "The catalog schema lists available reference directories, "
                "their semantic fields, operators, defaults, source capability, and compatible "
                "QSO fields. The runtime schema contains fields keyed by their names, with "
                "type, English description, nullable, source and optional unit metadata from a "
                "running QLog instance. It returns metadata, not current values; use "
                "qlog.get_live_context for values. Runtime schema needs no database. "
                "Treat this as a reusable capability snapshot for the current "
                "server connection."
            )
        ),
    ]:
        if domain != "qso":
            if format != "full":
                raise InvalidQueryError("format='compact' is supported only for domain='qso'")
            if operations is not None:
                raise InvalidQueryError("operations is supported only for domain='qso'")
        if domain == "runtime":
            return {domain: await runtime.schema(sources)}
        if sources is not None:
            raise InvalidQueryError("sources is supported only for domain='runtime'")
        if domain == "catalog":
            return {domain: await catalogs.schema()}
        return {domain: await qso.schema(format=format, operations=operations)}

    @server.tool(
        name="catalog.query",
        description=(
            "Search a QLog reference directory through semantic fields. This returns catalog "
            "facts and does not apply award, activity, or contest rules."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def catalog_query(
        catalog: Annotated[
            CatalogName,
            Field(
                description=(
                    "Semantic catalog name advertised by qlog.get_schema(domain='catalog')."
                )
            ),
        ],
        filters: Annotated[
            FilterGroup | None,
            Field(
                description=(
                    "Optional nested filters using operators advertised for fields of the "
                    "selected catalog."
                )
            ),
        ] = None,
        fields: Annotated[
            list[str] | None,
            Field(
                description=(
                    "Semantic catalog fields to return, in order. Omit to use that catalog's "
                    "default_fields from qlog.get_schema."
                )
            ),
        ] = None,
        sort: Annotated[
            list[CatalogSort] | None,
            Field(
                description=(
                    "Semantic catalog sort fields and directions. Omit to use that catalog's "
                    "default_order, or distance_km ascending when near is supplied."
                )
            ),
        ] = None,
        limit: Annotated[
            int,
            Field(
                ge=1,
                le=1000,
                description="Maximum number of catalog entries to return, from 1 to 1000.",
            ),
        ] = 100,
        offset: Annotated[
            int,
            Field(
                ge=0,
                description="Zero-based row offset; use page.next_offset for the next page.",
            ),
        ] = 0,
        near: Annotated[
            NearSearch | None,
            Field(description=(
                "Optional radius search for POTA/SOTA/WWFF; adds distance_km, nearest first. "
                "Distances are to directory points, not park boundaries or routes."
            )),
        ] = None,
    ) -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object with catalog, items, fields, and page. Page contains limit, offset, "
                "returned, has_more, and next_offset; use next_offset only when has_more is "
                "true. With near, effective_near records the resolved origin and radius."
            )
        ),
    ]:
        return await catalogs.query(catalog, filters, fields, sort, limit, offset, near)

    @server.tool(
        name="catalog.match_qso",
        description=(
            "Compare a filtered reference catalog with distinct values from a scoped, "
            "filtered QSO population without returning individual QSOs. Call qlog.get_schema "
            "for both catalog and QSO domains first. Relations describe only set membership; "
            "this tool does not apply award, activity, or contest rules. Use "
            "membership.match_qso for downloaded club roster comparisons."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def catalog_match_qso(
        catalog: Annotated[
            CatalogMatchName,
            Field(
                description=(
                    "Matchable catalog advertised by qlog.get_schema(domain='catalog') "
                    "with compatible_qso_fields. For club rosters, verify membership_clubs "
                    "with catalog.query, then use membership.match_qso."
                )
            ),
        ],
        qso_field: Annotated[
            str,
            Field(
                description=(
                    "Semantic QSO field listed in compatible_qso_fields for the selected "
                    "catalog. Use side and paired_field in the QSO schema to choose the "
                    "contacted- or logging-station field intended by the question. List-valued "
                    "fields are compared as normalized individual items."
                )
            ),
        ],
        scope: Annotated[
            LogScope,
            Field(
                description=(
                    "Required station selection and optional date/operator limits applied "
                    "before QSO keys are compared."
                )
            ),
        ],
        qso_filters: Annotated[
            FilterGroup | None,
            Field(
                description=(
                    "Optional nested QSO filters using fields and operators from the QSO "
                    "schema. Use these to define the QSO population being compared."
                )
            ),
        ] = None,
        catalog_filters: Annotated[
            FilterGroup | None,
            Field(
                description=(
                    "Optional nested filters using fields and operators advertised for the "
                    "selected catalog. These define the catalog population being compared."
                )
            ),
        ] = None,
        partition_by: Annotated[
            list[str] | None,
            Field(
                min_length=1,
                max_length=MAX_MATCH_PARTITION_FIELDS,
                description=(
                    "Optional scalar QSO fields or derived QSO group dimensions used to compare "
                    "the catalog separately for each distinct combination observed after scope "
                    "but before qso_filters. Use this for questions such as 'for each band and "
                    "mode'. Omit for one unpartitioned comparison."
                ),
            ),
        ] = None,
        relation: Annotated[
            MatchRelation,
            Field(
                description=(
                    "Set relation to return: matched catalog keys present in QSOs, "
                    "not_matched catalog keys absent from QSOs, or qso_only QSO keys absent "
                    "from the filtered catalog. Choose from the question's intended set; these "
                    "relations do not by themselves mean worked, confirmed, needed, or valid."
                )
            ),
        ] = MatchRelation.MATCHED,
        fields: Annotated[
            list[str] | None,
            Field(
                description=(
                    "Catalog fields returned for matched and not_matched; add qso_count, "
                    "first_qso, or last_qso for filtered QSO statistics. Omit for catalog "
                    "defaults. For qso_only omit this parameter or provide both key and "
                    "qso_count; no QSO content is returned."
                )
            ),
        ] = None,
        sort: Annotated[
            list[CatalogMatchSort] | None,
            Field(
                description=(
                    "Catalog fields or qso_count/first_qso/last_qso and their directions for "
                    "matched or not_matched. For qso_only only key and qso_count are sortable. "
                    "Omit for key ascending, or distance_km ascending with near."
                )
            ),
        ] = None,
        limit: Annotated[
            int,
            Field(
                ge=1,
                le=1000,
                description="Maximum number of comparison details to return, from 1 to 1000.",
            ),
        ] = 100,
        offset: Annotated[
            int,
            Field(
                ge=0,
                description="Zero-based detail offset; use page.next_offset for the next page.",
            ),
        ] = 0,
        near: Annotated[
            NearSearch | None,
            Field(description=(
                "Optional catalog radius search, as in catalog.query; matched/not_matched only. "
                "No logged operation from a POTA park: my_pota_ref + not_matched; "
                "this does not establish successful activation."
            )),
        ] = None,
    ) -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object with relation, fields, effective_scope, page, and items. For matched "
                "and not_matched, items are projected catalog rows with optionally requested "
                "QSO statistics; for qso_only, each item has only key and qso_count. Summary "
                "counts distinct non-empty keys in the complete filtered sets, not QSO rows, "
                "and is unaffected by detail pagination. It always contains catalog_values, "
                "matched_values, not_matched_values, and qso_only_values. Only qso_count is a "
                "QSO occurrence count. With partition_by, summary is replaced by ordered "
                "summaries containing one complete summary per observed partition, every item "
                "contains that partition, and pagination remains global across detail items."
                " With near, effective_near records the resolved origin and radius."
            )
        ),
    ]:
        return await catalogs.match_qso(
            catalog,
            qso_field,
            scope,
            qso_filters,
            catalog_filters,
            partition_by,
            relation,
            fields,
            sort,
            limit,
            offset,
            near,
        )

    @server.tool(
        name="membership.match_qso",
        description=(
            "Compare one club list downloaded into QLog, not a global club directory, with a "
            "scoped QSO population. By default a QSO matches when the contacted base callsign is "
            "covered by the stored membership interval on that QSO date. This is evidence, not "
            "award-credit determination. Callsign matching is case-insensitive; case variants "
            "count as one member, and each matching QSO is counted once."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def membership_match_qso(
        club: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "Club identifier from membership_clubs. The tool rejects a club whose list "
                    "is not downloaded into QLog rather than inferring non-membership. "
                    "Comparisons ignore surrounding spaces and ASCII letter case."
                ),
            ),
        ],
        scope: Annotated[
            LogScope,
            Field(description="Required station selection and optional QSO date/operator limits."),
        ],
        qso_filters: Annotated[
            FilterGroup | None,
            Field(description="Optional semantic filters defining the QSO population."),
        ] = None,
        member_as_of: Annotated[
            date | None,
            Field(
                description=(
                    "Optional date selecting roster records valid on that day. It does not "
                    "replace the per-QSO membership-date test, and malformed non-empty date "
                    "boundaries remain excluded."
                )
            ),
        ] = None,
        membership_basis: Annotated[
            MembershipMatchBasis,
            Field(
                description=(
                    "qso_date requires membership on each QSO date; directory_snapshot matches "
                    "any QSO against the locally stored roster and intentionally ignores dates."
                )
            ),
        ] = MembershipMatchBasis.QSO_DATE,
        relation: Annotated[
            MembershipMatchRelation,
            Field(
                description=(
                    "Return roster callsigns with at least one matching QSO, or roster callsigns "
                    "with none, under membership_basis."
                )
            ),
        ] = MembershipMatchRelation.WORKED,
        sort: Annotated[
            list[MembershipMatchSort] | None,
            Field(description="Optional ordering of returned callsign summaries."),
        ] = None,
        limit: Annotated[
            int,
            Field(ge=1, le=1000, description="Maximum detail rows to return, from 1 to 1000."),
        ] = 100,
        offset: Annotated[
            int,
            Field(description="Zero-based detail offset; use page.next_offset for the next page."),
        ] = 0,
    ) -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object with complete member/QSO summary, paginated callsign rows, and the "
                "effective QSO scope. summary.member_callsigns is the unique roster; "
                "worked_callsigns and not_worked_callsigns cover that complete roster, not just "
                "this page; matching_qsos counts distinct QSO rows; invalid_membership_records "
                "counts malformed dates; and excluded_invalid_membership_records is nonzero only "
                "when qso_date excludes them."
            )
        ),
    ]:
        return await catalogs.match_membership_qso(
            club,
            scope,
            qso_filters,
            member_as_of,
            membership_basis,
            relation,
            sort,
            limit,
            offset,
        )

    @server.tool(
        name="qso.query",
        description=(
            "Search individual QSOs with a required station scope and optional semantic "
            "filters, projection, sorting, and pagination. List fields support exact semantic "
            "item operators; contains remains a raw-text diagnostic fallback. Calendar fields "
            "can be filtered; use local_* with timezone for the operator's local routines."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def query(
        scope: Annotated[
            LogScope,
            Field(description="Required station selection and optional date/operator limits."),
        ],
        filters: Annotated[
            FilterGroup | None,
            Field(description="Optional nested filters using fields from qlog.get_schema."),
        ] = None,
        fields: Annotated[
            list[str] | None,
            Field(
                description=(
                    "Semantic fields to return, in order. Omit to use the default projection "
                    "reported by qlog.get_schema."
                )
            ),
        ] = None,
        one_per_group: Annotated[
            OnePerGroup | None,
            Field(
                description=(
                    "Optionally keep the first or last matching QSO in each group before "
                    "sorting and pagination."
                )
            ),
        ] = None,
        sort: Annotated[
            list[SortSpec] | None,
            Field(
                description=(
                    "Semantic sort fields and directions. Omit for newest QSO first."
                )
            ),
        ] = None,
        limit: Annotated[
            int,
            Field(
                ge=1,
                le=1000,
                description="Maximum number of QSOs to return, from 1 to 1000.",
            ),
        ] = 100,
        offset: Annotated[
            int,
            Field(
                ge=0,
                description="Zero-based row offset; use page.next_offset for the next page.",
            ),
        ] = 0,
        timezone: QsoTimezone = "UTC",
    ) -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object with items (projected QSO objects), fields (their semantic field "
                "order), effective_scope, and page. Page contains limit, offset, returned, "
                "has_more, and next_offset; use next_offset only when has_more is true. "
                "Missing or unparseable date/time values project as null. For first/last "
                "known time, filter its field with is_not_null before sorting. An empty "
                "known-time result does not imply that the scope contains no QSOs. A "
                "non-default timezone is echoed at the root and applies only to local_* fields."
            )
        ),
    ]:
        return await qso.query(
            scope, filters, fields, one_per_group, sort, limit, offset, timezone
        )

    @server.tool(
        name="qso.compare_sets",
        description=(
            "Compare distinct semantic keys from two independently scoped and filtered QSO "
            "populations. Use this for set questions such as QSOs on one band but not another, "
            "stations in both periods, or contacted versus logging-station references. It "
            "returns aggregate evidence and never individual QSOs or contest/award decisions. "
            "Use partition_by for comparisons such as FT8 versus CW DXCC separately per band. "
            "Read set_comparison in the QSO schema for compatible keys and result semantics."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def compare_sets(
        left: Annotated[
            QsoSetSpec,
            Field(
                description=(
                    "Left QSO population: its required station scope, semantic key, and "
                    "optional filters."
                )
            ),
        ],
        right: Annotated[
            QsoSetSpec,
            Field(
                description=(
                    "Right QSO population: its required station scope, semantic key, and "
                    "optional filters."
                )
            ),
        ],
        relation: Annotated[
            SetRelation,
            Field(
                description=(
                    "Set relation to return: both is the intersection, left_only is left minus "
                    "right, right_only is right minus left, and either is the union including "
                    "keys present in both. It describes set membership only."
                )
            ),
        ],
        sort: Annotated[
            list[SetComparisonSort] | None,
            Field(
                description=(
                    "Returned key, per-side QSO counts, or per-side first/last QSO timestamps "
                    "used for deterministic ordering. Omit for key ascending."
                )
            ),
        ] = None,
        limit: Annotated[
            int,
            Field(
                ge=1,
                le=1000,
                description="Maximum number of comparison items to return, from 1 to 1000.",
            ),
        ] = 100,
        offset: Annotated[
            int,
            Field(
                ge=0,
                description="Zero-based item offset; use page.next_offset for the next page.",
            ),
        ] = 0,
        partition_by: Annotated[
            list[str] | None,
            Field(
                min_length=1,
                max_length=MAX_SET_PARTITION_FIELDS,
                description=(
                    "Compare keys separately inside each combination of 1 to 3 scalar QSO "
                    "fields, e.g. ['band']. Groups come from the union of both scopes before "
                    "their side filters; empty groups retain zero summaries. At most 100 "
                    "groups. Text dimensions ignore case and null dimensions form a group. "
                    "All date/time dimensions use UTC. Omit for one comparison."
                ),
            ),
        ] = None,
    ) -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object with relation; left and right key/effective_scope metadata; summary "
                "counts named left_values, right_values, both_values, left_only_values, "
                "right_only_values, and either_values; paginated items; and page metadata. "
                "Summary values count distinct non-empty keys in the complete sets and are "
                "unaffected by relation or pagination. Each item contains key, left_qso_count, "
                "right_qso_count, and left/right first/last valid UTC QSO-start timestamps. "
                "QSO counts count filtered QSOs containing the key, with a list item counted at "
                "most once per QSO. A missing side has count zero and null timestamps. Page "
                "contains limit, offset, returned, has_more, and next_offset. With partition_by, "
                "summary is replaced by complete ordered summaries, each containing partition "
                "and summary, and every item includes partition. Item pagination is global: "
                "partition dimensions ascending, then sort and key; summaries remain complete "
                "even for groups with no selected items or an offset beyond the last item."
            )
        ),
    ]:
        return await qso.compare_sets(left, right, relation, sort, limit, offset, partition_by)

    @server.tool(
        name="qso.operating_patterns",
        description=(
            "Return compact operating-history evidence to help choose opportunities. "
            "Counts distinct active UTC days as well as QSOs, with recent evidence, "
            "band/mode choices and UTC time blocks in overall, contest, propagation "
            "and logging/contacted program contexts. Missing activity tags remain unknown. "
            "Use a single explicit operator scope for personal interpretation and date bounds "
            "when recent history matters. Contexts overlap. Divide a band/mode pair's active_days "
            "or opening_days by that same context's evidence.active_days. For activity "
            "participation divide activity active_days by overall evidence.active_days. "
            "When omitted_band_modes > 0, repeat qso.operating_patterns for an absent pair "
            "with the same scope and "
            "original filters AND band/mode equalities. Read qso_count, active_days and last_qso "
            "from the same context dimension/value/side; keep the original denominator. "
            "Lookup opening_days are recomputed after filtering. "
            "Match historical context to actual opportunity metadata and honor the "
            "operator's current objective; absent history does not disqualify new interests."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def operating_patterns(
        scope: Annotated[
            LogScope, Field(description="Required station selection and optional operator/date bounds.")
        ],
        filters: Annotated[
            FilterGroup | None,
            Field(description="Semantic filters applied before all counts and first-QSO selection."),
        ] = None,
    ) -> OperatingPatterns:
        return await qso.operating_patterns(scope, filters)

    @server.tool(
        name="qso.aggregate",
        description=(
            "Calculate server-side QSO statistics without returning individual QSOs. "
            "It supports caller-defined first/last deduplication, composite distinct values, "
            "fixed-size UTC time buckets, and safe arithmetic over numeric metric aliases. "
            "It can select a separate deterministic Top-N inside each aggregate partition. "
            "Calculated values can be filtered, ranked, and ordered before the result limit. "
            "Use local_* fields with timezone for local calendar filters and grouping. "
            "All returned field aliases must be unique regardless of letter case. "
            "Use qlog.get_schema for field-specific functions and exact processing semantics."
        ),
        annotations=READ_ONLY_TOOL,
    )
    async def aggregate(
        scope: Annotated[
            LogScope,
            Field(description="Required station selection and optional date/operator limits."),
        ],
        group_by: Annotated[
            list[str | GroupBySpec],
            Field(
                description=(
                    "Group dimensions. A string groups by a semantic field's complete value "
                    "or by a derived time dimension. An object applies exactly one interval, "
                    "numeric bucket_size, or list explode=true and requires a unique as name. "
                    "Use an empty list for one overall row."
                ),
            ),
        ],
        metrics: Annotated[
            list[AggregateMetric],
            Field(
                min_length=1,
                description=(
                    "Metrics calculated for every group. Each requires a unique as name; "
                    "qlog.get_schema lists functions supported by each field."
                ),
            ),
        ],
        calculations: Annotated[
            list[AggregateCalculation] | None,
            Field(
                max_length=MAX_AGGREGATE_CALCULATIONS,
                description=(
                    "Optional ordered arithmetic over numeric metric aliases and finite numeric "
                    "literals. Each item may reference metrics or earlier calculations by their "
                    "exact as names and returns its own as field in every row. Supported "
                    "operations are add, subtract, multiply, divide, and percentage. divide "
                    "returns a ratio; percentage returns that ratio times 100. Division by zero "
                    "or a null input returns null. Calculation aliases may be used by having, "
                    "top_per_group.rank_by, and order_by."
                ),
            ),
        ] = None,
        filters: Annotated[
            FilterGroup | None,
            Field(
                description="Optional nested filters applied to all aggregate metrics."
            ),
        ] = None,
        one_per_group: Annotated[
            OnePerGroup | None,
            Field(
                description=(
                    "Optionally retain the deterministic first or last QSO for each supplied "
                    "key after scope, top-level filtering, and requested list expansion, but "
                    "before metrics are calculated."
                )
            ),
        ] = None,
        having: Annotated[
            list[AggregateHaving] | None,
            Field(
                description=(
                    "Optional metric- or calculation-alias comparisons applied after all "
                    "requested values are calculated and before top_per_group, final ordering, "
                    "and the overall limit; multiple conditions are combined with AND."
                )
            ),
        ] = None,
        top_per_group: Annotated[
            AggregateTopPerGroup | None,
            Field(
                description=(
                    "Optional post-aggregation Top-N for questions phrased 'for each X, return "
                    "the top N Y'. partition_by names group_by outputs for X; rank_by explicitly "
                    "selects rows inside each partition, and its directions are required. This "
                    "does not deduplicate QSOs: one_per_group is the pre-metric deduplication "
                    "feature. When root order_by is omitted, rows are returned by partition "
                    "ascending and rank ascending."
                )
            ),
        ] = None,
        order_by: Annotated[
            list[AggregateSort] | None,
            Field(
                description=(
                    "Optional ordering by group dimensions, metric aliases, or calculation "
                    "aliases after any top_per_group selection and before the overall limit. "
                    "This controls final presentation, not Top-N selection. Undefined "
                    "calculation values sort last. With top_per_group, selected rank remains "
                    "the fallback before unspecified group dimensions. Without top_per_group, "
                    "omit to sort by the first metric descending and then by group dimensions."
                ),
            ),
        ] = None,
        limit: Annotated[
            int,
            Field(
                ge=1,
                le=1000,
                description="Maximum number of aggregate groups to return, from 1 to 1000.",
            ),
        ] = 100,
        timezone: QsoTimezone = "UTC",
    ) -> Annotated[
        dict[str, Any],
        Field(
            description=(
                "Object with rows, group_by and metrics output-name lists, effective_scope, "
                "limit, returned, and truncated. When calculations are requested, it also "
                "contains their ordered output-name list and every row contains those numeric "
                "or null values after the metric fields. With top_per_group, rows excluded by "
                "its per-partition limit are intentional; truncated=true only means the root "
                "limit omitted additional selected rows after final ordering. A non-default "
                "timezone is echoed at the root and applies only to local_* fields."
            )
        ),
    ]:
        return await qso.aggregate(
            scope,
            filters,
            one_per_group,
            group_by,
            metrics,
            calculations,
            having,
            top_per_group,
            order_by,
            limit,
            timezone,
        )

    return server


mcp = create_server()
