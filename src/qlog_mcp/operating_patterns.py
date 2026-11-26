"""Bounded descriptive evidence for matching operating history to opportunities."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# ADIF 3.1.8 PROP_MODE. Unknown stored values remain visible as a coverage category.
PROPAGATION_MODES = (
    "AS",
    "AUE",
    "AUR",
    "BS",
    "ECH",
    "EME",
    "ES",
    "F2",
    "FAI",
    "GWAVE",
    "INTERNET",
    "ION",
    "IRL",
    "LOS",
    "MS",
    "RPT",
    "RS",
    "SAT",
    "TEP",
    "TR",
)
PATTERN_FIELDS = (
    "band",
    "mode",
    "contest_id",
    "propagation_mode",
    "swl",
    "qso_complete",
    "my_pota_ref",
    "pota_ref",
    "my_sota_ref",
    "sota_ref",
    "my_wwff_ref",
    "wwff_ref",
    "my_iota",
    "iota",
    "my_sig",
    "my_sig_info",
    "sig",
    "sig_info",
)


class Evidence(BaseModel):
    """Counts of recorded activity, conditional on scope and filters."""

    model_config = ConfigDict(extra="forbid")

    qso_count: int = Field(description="Eligible QSO rows, including undated rows.")
    active_days: int = Field(
        description=(
            "Distinct UTC dates with interpretable start times. Within-context band/mode daily "
            "shares use this denominator. An activity's overall participation share uses "
            "the overall context's active_days. Empty dates add no observations."
        )
    )
    active_months: int = Field(description="Distinct occupied UTC calendar months.")
    active_years: int = Field(description="Distinct occupied UTC calendar years.")
    missing_datetime: int = Field(description="QSOs without an interpretable start time.")
    first_qso: str | None = Field(description="First interpretable start time in UTC.")
    last_qso: str | None = Field(description="Last interpretable start time in UTC.")


class BandModeEvidence(BaseModel):
    """A band/mode choice within one recorded activity context."""

    model_config = ConfigDict(extra="forbid")

    band: str = Field(description="Semantic transmit band, including frequency-derived bands.")
    mode: str = Field(description="Operator-facing mode, using the stored submode when present.")
    qso_count: int = Field(description="Eligible QSO rows for this pair within the context.")
    active_days: int = Field(description="Distinct UTC dates containing this pair in the context.")
    opening_days: int = Field(
        description=(
            "Days whose first dated context QSO used this pair; ties use contact identity. "
            "Divide by context.evidence.active_days for its observed daily opening share. "
            "An unclassified first QSO is retained in that denominator."
        )
    )
    last_qso: str | None = Field(description="Most recent dated QSO for the pair in UTC.")


class UtcBlockEvidence(BaseModel):
    """Observed activity in a six-hour UTC block."""

    model_config = ConfigDict(extra="forbid")

    start_hour: int = Field(description="Inclusive UTC hour; the block ends six hours later.")
    qso_count: int = Field(description="Dated QSOs in this block within the context.")
    active_days: int = Field(description="Distinct UTC dates with activity in this block.")


class OperatingContext(BaseModel):
    """Activity evidence. Contexts overlap and their counts cannot be added."""

    model_config = ConfigDict(extra="forbid")

    dimension: Literal["overall", "contest", "propagation", "program"] = Field(
        description="Independent aspect of the recorded operation."
    )
    value: str = Field(
        description="all; tagged/untagged; ADIF propagation or unknown/unrecognized; program name."
    )
    side: Literal["logging", "contacted"] | None = Field(
        description=(
            "logging is the local station's program reference; contacted is the remote "
            "station's reference. Null for other dimensions. References describe recorded "
            "locations and establish neither a qualified activation nor award-chasing intent."
        )
    )
    evidence: Evidence = Field(
        description="Complete counts for this context before choice limiting."
    )
    classified_band_mode_qsos: int = Field(
        description="Context QSOs with both a nonblank band and mode."
    )
    omitted_band_modes: int = Field(
        description=(
            "Additional band/mode pairs beyond the top three. When positive, a pair "
            "absent from band_modes can still occur. Repeat qso.operating_patterns with the "
            "same scope and original filters AND band/mode equalities. Use qso_count, active_days "
            "and last_qso from the same context dimension/value/side, with the original "
            "denominator. Lookup opening_days are recomputed after filtering."
        )
    )
    band_modes: list[BandModeEvidence] = Field(
        max_length=3,
        description=(
            "Top three pairs by active days, QSO count, then band/mode ascending. "
            "Pair daily counts can overlap on a day and their sum can exceed context active_days."
        ),
    )
    utc_blocks: list[UtcBlockEvidence] = Field(
        max_length=4,
        description=(
            "Occupied six-hour UTC blocks, ordered by start hour; undated rows are omitted. "
            "A date may occur in multiple blocks. These are observations, not operating duration."
        ),
    )


class ContestDays(BaseModel):
    """Mutually exclusive daily participation in the eligible selection."""

    model_config = ConfigDict(extra="forbid")

    tagged_only: int = Field(description="Dated active days with only contest-tagged QSOs.")
    untagged_only: int = Field(description="Dated active days with only untagged QSOs.")
    mixed: int = Field(description="Dated active days with both kinds of QSO.")


class OperatingPatterns(BaseModel):
    """Descriptive operating evidence for opportunity selection under one explicit scope.

    Use date bounds for recent history. Counts describe logged activity, not time on air,
    intrinsic preferences, propagation forecasts or success probabilities. Contexts overlap.
    Match context to verified opportunity attributes and honor the current operator objective.
    """

    model_config = ConfigDict(extra="forbid")

    subject: Literal["operator", "station_selection"] = Field(
        description="operator requires one explicitly selected operating callsign."
    )
    scoped_qsos: int = Field(description="All rows matching the scope and caller filters.")
    excluded_qsos: int = Field(
        description="Rows excluded once for explicit SWL=Y or QSO_COMPLETE=N, NIL or ?."
    )
    calendar_months: int | None = Field(
        description="Months intersecting explicit date bounds, falling back to actual dated bounds."
    )
    available_fields: list[str] = Field(description="Available semantic evidence fields.")
    unavailable_fields: list[str] = Field(description="Unavailable semantic evidence fields.")
    contest_days: ContestDays | None = Field(
        description="Eligible daily counts; null when contest tagging is unavailable."
    )
    contexts: list[OperatingContext] = Field(
        max_length=33,
        description=(
            "Overall and observed standard contexts; empty for an empty eligible selection. "
            "Blank propagation yields unknown, unsupported stored codes yield unrecognized; "
            "an unavailable source field removes the dimension. No context implies no "
            "recorded evidence in this selection, not disinterest or inability."
        ),
    )


def operating_patterns_sql(source: str, where: str, expressions: dict[str, str]) -> tuple[str, str]:
    """Compose fixed summaries from trusted registry expressions and a shared scoped source."""
    projection = ", ".join(f'{expression} AS "{name}"' for name, expression in expressions.items())
    prefix = f"""
        WITH scoped AS MATERIALIZED (
            SELECT {projection} FROM {source} WHERE {where}
        ), eligible AS MATERIALIZED (
            SELECT * FROM scoped
            WHERE COALESCE(swl, '') <> 'Y'
              AND COALESCE(qso_complete, '') NOT IN ('N', 'NIL', '?')
        )
    """
    totals = f"""
        SELECT COUNT(*) AS scoped_qsos, COUNT(*) FILTER (
            WHERE COALESCE({expressions["swl"]}, '') = 'Y'
               OR COALESCE({expressions["qso_complete"]}, '') IN ('N', 'NIL', '?')
        ) AS excluded_qsos FROM {source} WHERE {where}
    """
    members = [
        (
            "SELECT id, datetime, band, mode, 'overall' AS dimension, 'all' AS value, "
            "NULL AS side FROM eligible"
        )
    ]
    if expressions["contest_id"] != "NULL":
        members.append("""
            SELECT id, datetime, band, mode, 'contest', CASE WHEN contest_id IS NULL THEN 'untagged'
                      ELSE 'tagged' END, NULL FROM eligible
        """)
    if expressions["propagation_mode"] != "NULL":
        codes = ", ".join(f"'{code}'" for code in PROPAGATION_MODES)
        members.append(f"""
            SELECT id, datetime, band, mode, 'propagation',
                   CASE WHEN propagation_mode IS NULL THEN 'unknown'
                        WHEN propagation_mode IN ({codes}) THEN propagation_mode
                        ELSE 'unrecognized' END, NULL FROM eligible
        """)
    for side, own in (("logging", "my_"), ("contacted", "")):
        for program, field in (
            ("POTA", "pota_ref"),
            ("SOTA", "sota_ref"),
            ("WWFF", "wwff_ref"),
            ("IOTA", "iota"),
        ):
            name = own + field
            legacy_pota = (
                program == "POTA"
                and expressions[own + "sig"] != "NULL"
                and expressions[own + "sig_info"] != "NULL"
            )
            if expressions[name] == "NULL" and not legacy_pota:
                continue
            condition = f'"{name}" IS NOT NULL'
            if program == "POTA":
                condition = (
                    f"qlog_list_values('{name}', \"{name}\") <> ''"
                    f" OR (\"{own}sig\" = 'POTA' AND "
                    f"qlog_list_values('{name}', \"{own}sig_info\") <> '')"
                )
            members.append(
                f"SELECT id, datetime, band, mode, 'program', '{program}', '{side}' "
                f"FROM eligible WHERE {condition}"
            )
    sql = (
        prefix
        + ", members AS MATERIALIZED ("
        + " UNION ALL ".join(members)
        + """),
        opened AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY dimension, value, side, date(datetime)
                ORDER BY datetime, id
            ) AS opening_rank FROM members
        ),
        contexts AS (
            SELECT dimension, value, side, COUNT(*) AS qso_count,
                   COUNT(DISTINCT date(datetime)) AS active_days,
                   COUNT(DISTINCT substr(datetime, 1, 7)) AS active_months,
                   COUNT(DISTINCT substr(datetime, 1, 4)) AS active_years,
                   COUNT(*) FILTER (WHERE datetime IS NULL) AS missing_datetime,
                   MIN(datetime) AS first_qso, MAX(datetime) AS last_qso,
                   COUNT(*) FILTER (WHERE band IS NOT NULL AND mode IS NOT NULL)
                       AS classified_band_mode_qsos
            FROM opened GROUP BY dimension, value, side
        ),
        pairs AS (
            SELECT dimension, value, side, band, mode, COUNT(*) AS qso_count,
                   COUNT(DISTINCT date(datetime)) AS active_days,
                   COUNT(*) FILTER (WHERE opening_rank = 1 AND datetime IS NOT NULL)
                       AS opening_days,
                   MAX(datetime) AS last_qso
            FROM opened WHERE band IS NOT NULL AND mode IS NOT NULL
            GROUP BY dimension, value, side, band, mode
        ),
        ranked AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY dimension, value, side
                ORDER BY active_days DESC, qso_count DESC, band, mode
            ) AS choice_rank FROM pairs
        ),
        blocks AS (
            SELECT dimension, value, side,
                   (CAST(strftime('%H', datetime) AS INTEGER) / 6) * 6 AS start_hour,
                   COUNT(*) AS qso_count, COUNT(DISTINCT date(datetime)) AS active_days
            FROM opened WHERE datetime IS NOT NULL GROUP BY dimension, value, side, start_hour
        )
        SELECT contexts.*,
            (SELECT COUNT(*) FROM pairs AS p
             WHERE p.dimension = contexts.dimension AND p.value = contexts.value
               AND p.side IS contexts.side) AS band_mode_count,
            (SELECT json_group_array(json_object(
                'band', band, 'mode', mode, 'qso_count', qso_count,
                'active_days', active_days, 'opening_days', opening_days, 'last_qso', last_qso
             )) FROM (
                SELECT * FROM ranked AS p
                WHERE p.dimension = contexts.dimension AND p.value = contexts.value
                  AND p.side IS contexts.side AND choice_rank <= 3 ORDER BY choice_rank
             )) AS band_modes,
            (SELECT json_group_array(json_object(
                'start_hour', start_hour, 'qso_count', qso_count, 'active_days', active_days
             )) FROM (
                SELECT * FROM blocks AS b
                WHERE b.dimension = contexts.dimension AND b.value = contexts.value
                  AND b.side IS contexts.side ORDER BY start_hour
             )) AS utc_blocks
        FROM contexts ORDER BY dimension, value, side
    """
    )
    return totals, sql
