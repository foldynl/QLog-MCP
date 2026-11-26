# Public tools

This page is the precise tool contract. For the user-oriented view, start with the
[README](../README.md); for composed award and contest analyses, see
[analysis examples](analysis-examples.md).

## Which tool answers which question?

| Need | Tool | Why |
| --- | --- | --- |
| Choose a callsign/profile and see the log bounds | `qlog.get_context` | Returns dates, station callsign/grid pairs, operators, and profiles |
| Discover available live subsystems | `qlog.list_live_sources` | Returns source names and descriptions without collecting state |
| Read the current radio state | `qlog.get_live_context(sources=["rig"])` | Reads only selected providers from a running QLog instance |
| See who recently heard me on 20 m | `qlog.get_live_context(heard_me={"band": "20m", "limit": 5})` | Selects only the latest matching Heard Me reports |
| Find a few recent cluster spots with a selected DXCC status | `qlog.get_live_context(bandmap={"dxcc_status": ["new_entity"], "limit": 5})` | Filters the displayed Band Map band in QLog before limiting the result |
| Learn what this server/database can support | `qlog.get_capabilities`, `qlog.get_schema` | Separates server features from fields available in this database |
| Inspect one or a small page of actual QSOs | `qso.query` | Returns selected semantic fields with filters, sorting, and pagination |
| Describe operating history for opportunity selection | `qso.operating_patterns` | Summarizes repeated choices and recorded activities with distinct-day counts |
| Count or compare many QSOs | `qso.aggregate` | Calculates metrics in SQLite and returns aggregate rows only |
| Compare keys from two QSO populations | `qso.compare_sets` | Performs set algebra and per-side QSO summaries in SQLite |
| Look up a directory entry | `catalog.query` | Returns directory facts, not award decisions |
| Find catalog entries present or absent in the log | `catalog.match_qso` | Compares distinct semantic keys without returning QSO content |
| Compare a downloaded club roster with QSOs | `membership.match_qso` | Uses each QSO date |

The twelve public tools are:

- `qlog.get_context`
- `qlog.get_live_context`
- `qlog.list_live_sources`
- `qlog.get_capabilities`
- `qlog.get_schema`
- `catalog.query`
- `catalog.match_qso`
- `membership.match_qso`
- `qso.operating_patterns`
- `qso.aggregate`
- `qso.compare_sets`
- `qso.query`

## The contract in one minute

Tool arguments and all nested request objects reject unknown properties. Misspelled
scope limits, filters, sort options, and aggregate definitions produce a validation error
instead of being silently ignored. Dynamic runtime metadata and provider values remain
extensible.

Every QSO operation requires an explicit station scope. A safe client first calls
`qlog.get_context`, asks the user to choose a callsign/profile or all QSOs, then reuses
that choice. It calls `qlog.get_schema` once per needed domain, constructs requests only
from the advertised semantic fields and operators, and refreshes the snapshot after a
database/server change or compatibility error.

`qlog.get_context` derives its first/last QSO bounds after interpreting timestamps as UTC.
Missing timestamps and values SQLite cannot interpret do not contribute to the bounds;
both bounds are `null` if no interpretable timestamps exist. Its QSO count still includes
every contact row.

Use `qso.aggregate` by default for statistics and `qso.compare_sets` when the question
compares distinct keys from two QSO populations. Use `qso.query` when the user needs the
actual contact rows, a last/first record, or evidence for a summary. Catalog results are
reference facts. They do not mean “worked”, “confirmed”, “needed”, “valid”, or “award
credit” until the caller applies the relevant external rules.

`qlog.get_schema` accepts `qso`, `catalog` or `runtime` as its domain. It describes semantic
fields and operations without exposing the physical SQLite schema. Call each needed domain
once per server connection and reuse the result. Refresh it only after the server or database
changes, or when a compatibility error indicates that the stored capability snapshot may be
stale.

For QSO metadata, prefer the compact representation:

```json
{
  "domain": "qso",
  "format": "compact",
  "operations": ["query"]
}
```

Both formats include **every available field and its complete description**. The default
`format="full"` preserves the original inline definitions. `format="compact"` shares
repeated definitions through these references, explained by `reference_rules` in the response:

| Field attribute | Shared definition | How to resolve it |
| --- | --- | --- |
| `type_ref` | `field_types` | Merge the named definition with the field's attributes; field-specific attributes override shared defaults. |
| `enum_ref` | `enums` | Use the named definition as the field's `enum`, including its name and value meanings. |
| `list_format_ref` | `list_formats` | Use the named definition as the field's `list_semantics`. |

Shared field types have readable names such as `string`, `number`, `datetime`, and
`string_list`. A `string_list` field still projects a stored string; its shared definition
declares `type="string"`, `cardinality="many"`, and semantic list operators. Units, sides,
paired fields, and other field-specific attributes remain attached to the field. Distinct
definitions are preserved as field-specific overrides or inline metadata. Resolve references
before selecting operators, aggregate functions, or interpreting enum values. References are
schema metadata; query arguments continue to use semantic field names and actual values.

Optional `operations` selects documentation for `query`, `aggregate`, `compare_sets`,
or `operating_patterns` in
either format. All fields, actual `default_fields`, and common filtering metadata remain
present. The `aggregation` section is included when `aggregate` is selected; `set_comparison`
is included when `compare_sets` is selected. The `operating_patterns` section is
included when its operation is selected. Omitted or null `operations` includes all
sections; an empty list or unknown operation is invalid. Selecting documentation does not
disable tools or indicate that an omitted operation is unsupported. Reuse known definitions
and request additional operation documentation when first needed.

Compact format and operation selection apply only to `domain="qso"`; other domains reject
these options. They change metadata representation and volume, not QSO querying, validation,
values, scope, or database availability requirements.

For the runtime domain, request schema for selected sources and reuse each source's definitions.
Fetch definitions when another source is first needed. Refresh the source list and schema when
QLog restarts, its providers change, or a source selection is rejected.

QSO field definitions include optional `unit` and `enum` metadata. `unit` describes the
numeric values returned by queries and expected in filters; reading the schema does not
convert those values. Fields without a specified unit omit the attribute. Current units are:

| QSO fields | `unit` |
| --- | --- |
| `frequency`, `frequency_rx` | `MHz` |
| `frequency_offset_khz` | `kHz` |
| `distance` | `km` |
| `tx_power`, `rx_power` | `W` |
| `duration_seconds` | `s` |
| `altitude`, `my_altitude` | `m` |

Historical QSO frequencies remain in MHz; runtime `rig_frequency` uses Hz. Consult the
metadata for the selected domain before combining values. Metadata is advertised only for
fields available in the selected database.

## Live runtime context

First call `qlog.list_live_sources()` to discover available source names and their English
QLog-owned descriptions. These explain the included state, useful questions and limitations;
the list does not collect values or prove that a device is connected. For example:

```json
{
  "sources": {
    "rig": {
      "description": "Latest state of the transceiver controlled by QLog: ready radio-driver connection, active radio-control profile, main VFO frequency in Hz and operating mode. Use for current connection, tuned frequency, band or mode. Reads state already held by QLog without polling hardware. Does not report PTT, split transmit frequency, power, antenna or historical QSOs."
    }
  }
}
```

Reuse this metadata and choose only sources needed for the question. For example, to answer
which amateur band the radio is tuned to, call
`qlog.get_schema(domain="runtime", sources=["rig"])`, then
`qlog.get_live_context(sources=["rig"])`. Interpret frequency in the advertised units;
`rig_frequency` is in Hz, and 14074000 Hz is 14.074 MHz.

Both schema and live context accept an optional non-empty list `sources`. Names come from
QLog, not a fixed MCP enum; several names can be selected together. Unknown names are rejected
by QLog, and invalid shapes are rejected before collecting state. Omitted or null selection
preserves all-source behavior for ordinary reads. An empty list is invalid.
On `qlog.get_schema`, `sources` is supported only with `domain="runtime"`.
QLog requests snapshots only from selected providers in their owning threads; other providers
are not read or awaited. This is not output filtering in MCP.

The selected live context retains the existing envelope:

```json
{
  "values": {
    "rig_connected": true,
    "rig_profile": "Home",
    "rig_frequency": 14074000,
    "rig_mode": "FT8"
  },
  "issues": {}
}
```

For recent Heard Me reports, pass `heard_me` to `qlog.get_live_context`.
For example, ask for the five most recently received reports on 20 m.

```json
{"heard_me": {"band": "20m", "limit": 5}}
```

Supply a band, a limit from 1 to 100, or both. Band names such as `20m` and `70cm`
match the `band` reported by QLog, ignoring letter case and surrounding spaces. QLog applies
the selection to retained reports before ordering and limiting the result. The limit
defaults to 100. In `heard_me_snapshot`, `truncated` means more matching reports were
retained than returned. An empty `reports` list means QLog holds no matching retained
reports. `map_band` continues to describe the current map display.

Options select their corresponding sources when `sources` is omitted or null. To read
additional sources in the same call, list them together with each source that has options.
Older QLog versions may reject source options. Update QLog to use an unsupported selection.

Use `bandmap` for a short list of cluster spots on the band shown in QLog's main Band Map.
For example, find the five latest spots for an entity or band that is new according to QLog.

```json
{"bandmap": {"dxcc_status": ["new_entity", "new_band", "new_band_and_mode"], "limit": 5}}
```

Supply `dxcc_status`, `limit`, or both. `dxcc_status` matches any listed QLog status and
omitting it includes all cluster spots. Use only `new_entity` to select entirely new entities
in QLog's DXCC context. `limit` is 1–100 and defaults to five. QLog filters before taking the
newest matching spots. For a question about a specific band, check `values.bandmap_snapshot.band`
against the requested band. `bandmap_snapshot` includes the displayed band,
capture time, and compact spot entries with callsign, frequency in MHz, spot time, origin,
DXCC status and its satellite flag. `truncated` refers to matching cluster spots only.
An empty list means no matching cluster spots are held. A spot is a report of activity.
An ordinary `sources=["bandmap"]` read returns the detailed Band Map snapshot in frequency order.

`qlog.get_schema(domain="runtime")` returns `{"runtime": {"fields": {...}}}`. Each field
must include `type` and `description` as strings and `nullable` as a boolean. Optional `unit`
must be a string when present. QLog also supplies `source` as a string identifying the field's
provider; older schemas without this metadata remain accepted. Invalid metadata produces a protocol error; additional metadata
is preserved. Read the advertised units: `rig_frequency` is in Hz. New QLog providers appear
through the same tools and source list without adding MCP tools or field declarations.

Unavailable values are `null`. The `issues` object is keyed by affected field and may contain
`provider_timeout`, `provider_busy`, `context_busy` or `provider_unavailable`. An issue affecting one
provider does not discard values from other providers.

On Linux, the client connects directly to the Unix socket
`$XDG_RUNTIME_DIR/app/io.github.foldynl.QLog/qlog-runtime`. This fixed path is shared by native,
AppImage and Flatpak QLog; no discovery or endpoint configuration is needed. QLog creates the
app directory with mode `0700` and the socket with mode `0600`, owned by the current user.
The client checks ownership and permissions and never creates directories. If the MCP host
does not pass `XDG_RUNTIME_DIR`, the client uses `/run/user/<current UID>` as the fixed runtime
directory; it does not search other locations or fall back to `/tmp`. An explicitly empty or
relative `XDG_RUNTIME_DIR` remains invalid. Flatpak may use a symlink for the intermediate `app`
directory; the final app directory must be a real directory.

On macOS, the endpoint is
`~/Library/Application Support/io.github.foldynl.QLog/qlog-runtime`, matching Qt's
`QStandardPaths::RuntimeLocation`. The private app directory and socket have the same ownership
and permission checks as on Linux. This path is independent of different `TMPDIR` values in
GUI and terminal sessions. The app directory remains after QLog exits; the socket is removed
on normal shutdown. Other Unix systems retain `qlog-runtime` in the system temporary directory.

On Windows, Qt serves the named pipe `\\.\pipe\qlog-runtime`. QLog uses
`QLocalServer::UserAccessOption` to restrict access to the current user. The Python client uses
`asyncio`'s Windows Proactor event loop for named pipes; no Unix socket, filesystem permission
check or extra package is used on Windows. A host using an incompatible event loop receives a
connection error; database tools remain independent. The pipe disappears when its handles close.

Each call opens a connection, verifies `system.get_info` protocol 1, requests the
source list, selected schema or selected context and closes the connection. The total request timeout is two seconds; the
response limit is 1 MiB. No database is opened by any runtime tool.

When the live connection is unavailable, the client asks the user to check that QLog is
running in the current desktop session. QLog may already be running with live access
unavailable. A timeout reports that QLog did not respond in time. Explain these errors
plainly in the user's language. After a failed live read, the current state is unknown.
Provide an older reading only when the user asks for the last known state. Invalid replies
and unsupported protocol versions report protocol errors. QSO and catalog operations remain
independent.
If a selected source has disappeared, the call reports that QLog rejected the source selection
and directs the caller to refresh `qlog.list_live_sources`. It does not silently broaden the
request to all sources. A source's presence in the list does not imply connection or readiness.
Live values do not choose or change the station scope for historical QSO operations.
The `runtime` flags in `qlog.get_capabilities` describe tool support, not QLog availability.

## Operating history for opportunity selection

Call `qso.operating_patterns` with a required `scope` and optional semantic `filters`.
Reuse the selection from `qlog.get_context`. Select a single `operator_callsigns` entry
to describe a person. A broader selection describes the station population.
Use scope dates to choose a recent interval or a historical period. Every filter applies
before the evidence counts and the first contact of each day are selected.

```json
{
  "scope": {
    "station_scope": "callsign",
    "station_callsigns": [{"callsign": "OK1ABC"}],
    "operator_callsigns": ["OK1ABC"],
    "date_from": "2025-12-01",
    "date_to": "2026-11-30"
  }
}
```

The response supplies `subject`, `scoped_qsos`, `excluded_qsos`, `calendar_months`,
`available_fields`, `unavailable_fields`, `contest_days` and `contexts`.
Explicit SWL reports and explicitly incomplete or uncertain contacts
(`swl=Y` or `qso_complete=N,NIL,?`) are excluded once. Otherwise unmarked rows remain
eligible. Missing exclusion fields appear in `unavailable_fields`.

Each observed context supplies complete QSO counts, distinct active days, months and
years, first/last dated evidence and the count of missing timestamps.
Contexts cover the overall selection, tagged/untagged contest QSOs, each recognized
ADIF propagation code, and logging/contacted POTA, SOTA, WWFF and IOTA references.
Propagation with an available but blank field is `unknown`; an unsupported stored code
is `unrecognized`. Missing fields remove the corresponding contexts. POTA supports
dedicated references and legacy SIG/INFO representation, counting a QSO once per side.
Only explicitly recorded propagation establishes SAT or EME. Q65, a satellite name
alone, a callsign suffix, or an island reference carries no extra inferred intent.

A context also has `band_modes`, at most three pairs ordered by active days descending,
QSO count descending, then band and mode ascending. Each pair supplies its QSO count,
active days, opening days and last dated evidence. An opening is the first dated QSO
**within the context** on a UTC day, with contact identity breaking time ties. Missing
band/mode on that first QSO stays unclassified. `classified_band_mode_qsos` and
`omitted_band_modes` expose missing data and additional pairs. `utc_blocks` gives
QSO and active-day counts for each occupied six-hour UTC block (start hours 0, 6, 12, 18).

To look up a band/mode pair omitted from TOP 3, call `qso.operating_patterns` again
with the same scope. Combine the original filters with the band's and mode's `eq`
conditions using `logic="and"`. Preserve an existing filter unchanged inside `groups`,
especially when it uses `or` or negation. This applies the same SWL/incomplete exclusions
and activity recognition, including legacy program references.

Read `qso_count`, `active_days` and `last_qso` from the lookup's context with the same
`dimension`, `value` and `side` as the original context. If that context has no eligible
matching contacts, it is absent from the lookup. Use the original context's
`evidence.active_days` for the presence-share denominator. For example, two SAT-active
days with the pair out of fourteen originally observed SAT-active days give 2/14.
The lookup's `opening_days` describe first contacts after filtering to that pair.
Original day-opening shares use the original result.

Empty months add no observations. `calendar_months` uses explicit scope bounds,
falling back to the first/last eligible dated contact for a missing bound. It is null
when a bound cannot be determined. A fully bounded empty selection still has a calendar
span. Empty eligible selections have no contexts. Undated contacts contribute to QSO
counts and missing-time coverage only. `contest_days` separates tagged-only,
untagged-only and mixed UTC days; it is null if tagging is unavailable.

For daily band/mode shares use the containing context's `evidence.active_days`.
For an activity's participation share use the overall context's active days as denominator.
Counts from overlapping contexts are non-additive. A satellite contest contact from a
park can appear in all three contexts. A logging-side park reference describes the local
station's recorded location; a contacted-side reference describes the other station.
An absent contest or program tag gives no evidence about participation. An IOTA
reference can belong to a permanent island resident.

Match a context to actual opportunity metadata, honor the operator's current objective
and show the supporting active-day count and last occurrence. A recorded activity
can be useful even when it appears infrequently. The returned counts describe the
selected log. They supply neither a calibrated preference score nor a change date.
For dated changes or customized comparisons use `qso.aggregate` on explicit periods.
The QSO schema's `operating_patterns` section advertises available evidence fields
and fixed result limits.

## QSO set comparison

`qso.compare_sets` reduces two independently scoped and filtered QSO populations to
distinct semantic keys and compares them in one SQLite statement. Each `left` and `right`
object contains its own required `scope`, one `key`, and optional nested `filters`. Use
`both`, `left_only`, `right_only`, or `either` as the relation.

For example, this returns every DXCC worked on 20 m but never on 15 m in the selected log:

```json
{
  "left": {
    "scope": {"station_scope": "all"},
    "key": "dxcc",
    "filters": {"conditions": [
      {"field": "band", "op": "eq", "value": "20m"},
      {"field": "dxcc", "op": "gt", "value": 0}
    ]}
  },
  "right": {
    "scope": {"station_scope": "all"},
    "key": "dxcc",
    "filters": {"conditions": [
      {"field": "band", "op": "eq", "value": "15m"},
      {"field": "dxcc", "op": "gt", "value": 0}
    ]}
  },
  "relation": "left_only"
}
```

The keys must be the same semantic field, a declared contacted/logging counterpart such
as `pota_ref` and `my_pota_ref`, or list fields with the same semantic item type. This
prevents accidental comparisons between unrelated strings while allowing hunter versus
activator and other side-aware questions. List keys are normalized and exploded into
individual items; duplicate equal items in one QSO count once. Null, empty, and
whitespace-only keys are ignored, and text keys compare case-insensitively.

Every item contains `key`, `left_qso_count`, `right_qso_count`, and the first/last QSO UTC
timestamp for each side. A missing side has count zero and null timestamps. The complete
summary always reports `left_values`, `right_values`, `both_values`, `left_only_values`,
`right_only_values`, and `either_values`, regardless of `limit`/`offset` pagination.
Items may be sorted by the key or any returned count/timestamp field. The default order is
key ascending; the default limit is 100 and the maximum is 1000.

Optional `partition_by` compares the two sets independently inside each group, such as
DXCC worked on FT8 but absent on CW **for each band**:

```json
{
  "left": {
    "scope": {"station_scope": "all"},
    "key": "dxcc",
    "filters": {"conditions": [
      {"field": "mode", "op": "eq", "value": "FT8"},
      {"field": "dxcc", "op": "gt", "value": 0}
    ]}
  },
  "right": {
    "scope": {"station_scope": "all"},
    "key": "dxcc",
    "filters": {"conditions": [
      {"field": "mode", "op": "eq", "value": "CW"},
      {"field": "dxcc", "op": "gt", "value": 0}
    ]}
  },
  "relation": "left_only",
  "partition_by": ["band"]
}
```

Membership is tested inside the same group: a CW QSO on 15 m cannot remove a key from
the FT8-only result on 20 m. Each side retains its independent scope and filters.
Choose a narrower station/operator scope for personal results.

Groups are the union of dimension combinations observed in either scope **before**
that side's filters. A group remains even when both filtered key sets are empty.
Only observed combinations are returned; missing months are not filled. When neither
scope contains QSOs, `summaries` and `items` are empty. If only one scope is empty, groups
from the other scope remain. One to three scalar semantic QSO fields are accepted.
List and object dimensions are rejected; list-valued comparison keys still
use normalized individual items. Text dimensions ignore case and surrounding whitespace;
null, empty and whitespace-only dimension values share a group. Boolean dimensions retain
their JSON type. Calendar dimensions, including `local_*` here, use UTC; this tool has no
`timezone` argument.

The union may contain at most 100 groups, including groups removed by side filters or
without non-empty keys. Exceeding this limit is an error, not a truncated comparison;
narrow the scopes or use fewer dimensions.

Without `partition_by`, the existing `summary` response is unchanged. With it, the root
contains `partition_by` and ordered `summaries` instead of `summary`. Each summary entry
contains `partition` (dimension names and values) and the six complete set counts above.
Every item also contains `partition`; its QSO counts and first/last times describe that
key in that group only. A key occurring in two groups counts separately in each, so
summing group counts is not a distinct-key count across the whole log.

Item pagination is global: partition dimensions ascending, then requested `sort`, then
key as a tie-breaker. Text dimensions sort case-insensitively and null dimensions sort
first. All group summaries remain complete and ordered on every detail page, even when
the chosen relation returns no item for a group or `offset` is beyond the last item.

The tool reports neutral set membership. Contest duplicate selection and scoring remain in
`qso.aggregate` after the caller chooses the external rule; award or activity meaning also
remains outside the server.

## Reference catalogs

`qlog.get_schema(domain="catalog")` discovers which of the semantic `pota`, `sota`,
`wwff`, `iota`, `dxcc`, `satellite`, `membership`, and `membership_clubs` catalogs are
available in the selected database. Each
available catalog publishes its fields, types, per-field operators, default projection,
deterministic default order, page limit, source capability, and QSO fields that can later
be matched to its references. A missing catalog is omitted; missing optional columns remove
only their semantic fields. `source_capability` is `full` or `reduced` and never reveals a
physical table name.

`catalog.query` uses the same nested filter shape and scalar operators as QSO queries. It
supports semantic projection and sorting plus `limit`/`offset` pagination with
`has_more` and `next_offset`. Text comparisons are case-insensitive, filter values are
bound parameters, and a catalog's reference or numeric code is appended as a stable
tie-breaker when needed.

Both `catalog.query` and `catalog.match_qso` accept optional `near` on POTA, SOTA and
WWFF catalogs advertising `supports_near: true`. Supply a positive finite `radius_km`
and either a 4–12 character Maidenhead `grid` or both `latitude` and `longitude` in
decimal degrees. Mixed/incomplete origins, booleans and numeric strings are rejected.
Locators are case-insensitive and resolve to the centre of their cell.

With `near`, `distance_km` becomes a selectable, filterable and sortable numeric catalog
field. Default fields include it and default ordering is nearest first with the usual
reference tie-breaker; explicit fields/sort override those defaults. Radius selection
uses unrounded distances and precedes set comparison, summary counts, ordering and
pagination, including partitioned comparisons. Responses add only `effective_near`
(resolved latitude, longitude, radius_km and input grid when used). Without `near`,
existing projections, ordering and response shapes are unchanged.
Returned distances use two decimal places; filtering and sorting use full precision.

Distances are approximate great-circle distances to directory coordinates, **not** park
boundaries, entrances, or driving routes. Entries with missing, nonnumeric, nonfinite or
out-of-range coordinates are excluded; zero coordinates are valid. Catalog locators are
not substituted for missing coordinates. The server uses the locally stored directory;
it does not fetch maps or verify access, current activity, or award eligibility.

For example, `catalog.match_qso` can find nearby parks with no logging-station reference
in the explicitly selected QSO population:

```json
{
  "catalog": "pota",
  "near": {"grid": "JO70AA", "radius_km": 30},
  "qso_field": "my_pota_ref",
  "scope": {"station_scope": "all"},
  "relation": "not_matched",
  "fields": ["reference", "name", "distance_km"]
}
```

This means no corresponding QSO is recorded in the selected log population, **not**
that an official successful activation is absent. Use `pota_ref` instead for contacted
parks. Scope, dates and QSO filters define the evidence considered; do not silently
narrow them for a question about all history. `near` is rejected with `qso_only`, whose
QSO references may have no catalog coordinates. No active/validity filter is implicit;
request any required catalog status filters explicitly.

For example, this returns currently dated Czech SOTA summits ordered by points. The
server returns directory facts; the LLM remains responsible for interpreting any award,
activity, or contest rules:

```json
{
  "catalog": "sota",
  "filters": {
    "conditions": [
      {"field": "association", "op": "eq", "value": "Czech Republic"},
      {"field": "valid_from", "op": "lte", "value": "2026-09-09"},
      {"field": "valid_to", "op": "gte", "value": "2026-09-09"}
    ]
  },
  "fields": ["reference", "name", "points", "valid_from", "valid_to"],
  "sort": [{"field": "points", "direction": "desc"}],
  "limit": 100
}
```

Catalog dates are returned as ISO `YYYY-MM-DD` values. Blank dates, invalid dates, and
`0000-00-00` sentinels become `null`; source values in `DD/MM/YYYY` and ISO timestamp form
are normalized. DXCC uses QLog's source with deleted-entity and validity information when
that complete source is present. It otherwise falls back to the simpler directory and
advertises a reduced capability; rows from the two sources are never merged.

`catalog.match_qso` compares the catalog key with distinct values from one compatible
QSO field. It applies the required station `scope` and `qso_filters` to the QSO set, and
applies `catalog_filters` independently to the catalog set. Use only a `qso_field` listed
in the catalog's `compatible_qso_fields`:

| Catalog | Compatible QSO fields |
| --- | --- |
| `pota` | `pota_ref`, `my_pota_ref` |
| `sota` | `sota_ref`, `my_sota_ref` |
| `wwff` | `wwff_ref`, `my_wwff_ref` |
| `iota` | `iota`, `my_iota` |
| `dxcc` | `dxcc`, `my_dxcc` |
| `satellite` | `satellite_name` |

The `catalog.match_qso` input enum accepts only the six catalogs above. `membership`
and `membership_clubs` remain available to `catalog.query` and are rejected as matching
catalogs before database access.
They contain only membership lists the user downloaded into QLog, not every club in the world.
Before analyzing a named club, search `membership_clubs`; if the club is absent, the server has
no data for it and absence must not be treated as non-membership. Membership needs a QSO date
and club-specific policy. Use `membership.match_qso` for the time-aware roster complement, the
QSO membership fields below for QSO evidence, and apply the award rule outside the server.

The relation names describe set membership only:

- `matched` returns catalog keys occurring in the filtered QSO set;
- `not_matched` returns catalog keys absent from that QSO set;
- `qso_only` returns non-empty QSO keys absent from the filtered catalog.

Optional `partition_by` compares the same filtered catalog separately for every distinct
combination of scalar QSO dimensions observed after `scope` but before `qso_filters`. For
example, `partition_by: ["band", "mode"]` includes a band/mode combination even when its
QSOs are all removed by a confirmation filter. It accepts up to three scalar QSO fields or
derived QSO group dimensions. A request producing more than 100 combinations is rejected;
narrow the scope or use fewer dimensions. List-valued and object fields are not accepted.

For `matched` and `not_matched`, `fields` may contain catalog semantic fields and the
optional QSO statistics `qso_count`, `first_qso`, and `last_qso`. The same three names are
valid in `sort`, so a request such as `sort: [{"field": "qso_count", "direction": "desc"}]`
returns the most frequent matched references first. `qso_count` counts filtered QSOs
containing the key; `first_qso` and `last_qso` are the first and last valid UTC QSO-start
timestamps. A `not_matched` row has `qso_count: 0` and null timestamps. For `qso_only`, the
result always contains `key` and `qso_count`, and sorting accepts only those two names.
A duplicate list item within one QSO counts once. List-valued QSO fields use the same
normalized item semantics as `qso.aggregate` explosion. Null, empty, and whitespace-only
keys are ignored, and text keys compare case-insensitively.

Every response includes complete counts for `catalog_values`, `matched_values`,
`not_matched_values`, and `qso_only_values`, even when `items` are paginated. Detail rows
use deterministic `limit`/`offset` pagination. These four summary values count distinct
non-empty keys, not QSO rows. An item `qso_count` always counts QSO occurrences;
`qso_only` includes it by default. `qso_only` deliberately returns no QSO content; use
`qso.query` with the returned key and `one_per_group` when evidence is needed.

Without `partition_by`, the response has the single `summary` object above. With
`partition_by`, it instead has an ordered `summaries` array. Each entry contains
`partition` and its complete `summary`; every detail item contains the same nested
`partition`. Detail pagination is global and deterministic: partition dimensions ascending,
then `sort`, then the comparison key. Summaries remain complete on every detail page.

For example, after the LLM has selected acceptable confirmation states from external
DXCC rules, it can ask for the filtered catalog complement without transferring QSOs:

```json
{
  "catalog": "dxcc",
  "qso_field": "dxcc",
  "scope": {"station_scope": "all"},
  "qso_filters": {
    "conditions": [{"field": "dxcc", "op": "gt", "value": 0}],
    "groups": [
      {
        "logic": "or",
        "conditions": [
          {"field": "lotw_received", "op": "eq", "value": "Y"},
          {"field": "qsl_received", "op": "eq", "value": "Y"}
        ]
      }
    ]
  },
  "catalog_filters": {
    "conditions": [
      {"field": "code", "op": "gt", "value": 0},
      {"field": "deleted", "op": "eq", "value": false}
    ]
  },
  "partition_by": ["band", "mode"],
  "relation": "not_matched",
  "fields": ["code", "name", "prefix", "continent"],
  "sort": [{"field": "name", "direction": "asc"}]
}
```

This returns the current catalog complement separately for every band/mode combination in
the selected station scope. Because the compared QSO population contains confirmations,
QSO statistics on `not_matched` rows would be zero and null; omit them unless the question
instead compares an unfiltered worked population.

The server does not decide that `matched` means worked or confirmed, or that
`not_matched` means needed for an award. See [analysis examples](analysis-examples.md) for
compositions in which the LLM supplies external rules.

The initial semantic fields are:

- POTA: `reference`, `name`, `active`, `dxcc`, `location`, `latitude`, `longitude`, `grid`;
- SOTA: `reference`, `association`, `region`, `name`, `altitude_m`, `altitude_ft`,
  `longitude`, `latitude`, `points`, `bonus_points`, `valid_from`, `valid_to`;
- WWFF: `reference`, `status`, `name`, `program`, `dxcc`, `state`, `county`, `continent`,
  `iota`, `grid`, `latitude`, `longitude`, `iucn_category`, `valid_from`, `valid_to`;
- IOTA: `reference`, `name`;
- DXCC: `code`, `name`, `prefix`, `deleted`, `continent`, `cq_zone`, `itu_zone`,
  `latitude`, `longitude`, `valid_from`, `valid_to`.
- Satellite: `name`, `number`, `uplink`, `downlink`, `beacon`, `mode`, `callsign`, `status`.
- Membership: `club`, `callsign`, `member_id`, `valid_from`, `valid_to`,
  `valid_from_state`, `valid_to_state`.
- Membership clubs: `club`, `name`, `source_file`, `source_updated`, `member_count`.

The satellite catalog is QLog's stored directory snapshot. Its `name` is the only
comparison key and can be matched only with QSO `satellite_name`. `number`, frequency-like
text, mode, callsign, and status are directory facts, not parsed operating parameters or
evidence that a QSO used a satellite.

The membership catalog contains only member base callsigns from lists downloaded into QLog. Its
compact `YYYYMMDD` boundaries are returned as ISO dates; blank boundaries are open and malformed
non-empty values become `null`. `membership_clubs` contains metadata for those downloaded lists.
If a club is not present there, the server has no membership data for it; this does not mean a
callsign is not a member. Neither catalog determines a diploma credit or resolves club-specific
list rules. `valid_*_state` distinguishes blank open boundaries from malformed non-empty data.

## Membership roster/QSO matching

`membership.match_qso` requires a club identifier from `membership_clubs` and an explicit QSO
scope. It returns one row per member base callsign, with QSO count and first/last matching QSO.
Club identifiers ignore surrounding spaces and ASCII letter case. Callsigns compare without
regard to ASCII letter case in both membership fields and this tool. Case variants count as
one member; duplicate or overlapping member records do not count the same QSO more than once.
`membership_basis=qso_date` requires the member record to cover the date of each QSO; empty
dates are open and malformed non-empty dates are excluded. `directory_snapshot` instead compares
every callsign in QLog's locally stored club roster with any scoped QSO and intentionally ignores
membership dates. Use `worked` or `not_worked` for either basis.

`member_as_of` optionally limits the roster to records valid on that date. It never replaces the
per-QSO date test. A missing club list is an error, not an empty roster or evidence of
non-membership.

The complete `summary` counts the unique roster (`member_callsigns`), its worked and not-worked
callsigns, and distinct matching QSOs; it is unaffected by pagination. It always reports
`invalid_membership_records`; `excluded_invalid_membership_records` is nonzero only for
`qso_date`.

## QSO data

The QSO schema describes semantic fields such as `callsign`, `dxcc`, `band`, `distance`,
or `pota_ref`.

### Field choices that affect the answer

Several pairs look similar but answer different questions:

| Question | Use | Not |
| --- | --- | --- |
| Which station did I contact? | `callsign` | `station_callsign` (your logging identity) |
| Which callsign did I log from? | `station_callsign` | `callsign` |
| Which operator-facing mode was used? | `mode` | `adif_mode` when an FT8/FT4 submode matters |
| Which ADIF parent mode was stored? | `adif_mode` | `mode` if the parent category is the question |
| Which whole amateur band? | `band` | `frequency` for approximate values such as 14 MHz |
| Which exact transmit frequency or range? | `frequency` | `band`, which intentionally includes frequency-only records |
| Which DXCC entity? | numeric `dxcc` | free-form `country` when stable entity identity matters |

The QSO schema marks contacted-side and logging-side fields with `side` and
`paired_field`. Use that metadata for award questions: `dxcc` and `callsign` describe the
other station, while `my_dxcc` and `station_callsign` describe the logging side.

DXCC code `0` means no DXCC entity. The original code is available for inspecting
records. For entity counts and comparisons, use `dxcc > 0` or `my_dxcc > 0` for the
logging side. Use a metric-local filter when the same request also counts all QSOs.
For a DXCC catalog complement, filter the catalog's `code > 0` as well.

Every advertised QSO field has `cardinality` equal to `one` or `many`. Structured list fields also publish an `item_type` and `list_semantics` describing exact matching and the value returned by explosion. Relevant station fields publish `side` (`contacted`, `logging`, `operator`, or `qso`) and, when the opposite field is
available, `paired_field`. This lets a client distinguish `pota_ref` from `my_pota_ref`, or `callsign` from `station_callsign`, without knowing QLog's physical column names.

The list fields currently advertised with `cardinality=many` are:

- `pota_ref` and `my_pota_ref`: comma-delimited POTA references;
- `vucc_grids` and `my_vucc_grids`: comma-delimited Maidenhead grids;
- `usaca_counties` and `my_usaca_counties`: colon-delimited `STATE,County` items;
- `county_alt` and `my_county_alt`: semicolon-delimited alternate subdivision
  entries, which may contain slash-delimited localities;
- `credit_submitted` and `credit_granted`: comma-delimited ADIF credits with
  optional colon and ampersand-delimited QSL media;
- `award_submitted` and `award_granted`: comma-delimited sponsored awards.
- `member_clubs_at_qso_date`: club identifiers for the contacted base callsign from lists the
  user downloaded into QLog, whose stored membership interval includes the QSO date; an empty
  start or end is unbounded, while a malformed non-empty boundary excludes that record;
- `member_clubs_in_directory`: club identifiers for the contacted base callsign from every
  stored record in the downloaded lists, without testing membership dates or current validity.

These fields return a string representation in query results. Membership club values are derived
and comma-delimited; the other fields retain their stored representation. Their additional `has`,
`has_any`, and `has_all` operators compare complete semantic items case-insensitively. They ignore
outer whitespace and whitespace around separators defined by the field's list syntax. Empty
requested lists are invalid, and null, empty, or whitespace-only stored values contain no items.
For example, this finds a QSO containing both parks even if the stored list uses different case or
includes an optional location on the first reference:

```json
{
  "conditions": [
    {
      "field": "pota_ref",
      "op": "has_all",
      "value": ["K-4562", "K-0001"]
    }
  ]
}
```

An unqualified POTA item such as `K-4562` matches `K-4562@US-CA`; a qualified item requires that location. A bare credit such as `DXCC` matches the credit with any recorded media, while `DXCC:LOTW` also matches
`DXCC:LOTW&CARD`. To require both media, use `has_all` with `["DXCC:LOTW", "DXCC:CARD"]`; one requested item has the form `CREDIT` or `CREDIT:MEDIUM`:

```json
{"conditions":[{"field":"credit_granted","op":"has","value":"DXCC:LOTW"}]}
```

Malformed safely delimited items are kept as trimmed exact items instead of being dropped or guessed. Use the ordinary raw-string `contains` operator only as a deliberate diagnostic fallback for inconsistent legacy data; `has` never silently becomes a substring search.

`qso.query` is implemented. It supports field projection, nested `and`/`or` groups with optional `negate`, sorting, station/date/operator scope, and offset pagination. All filter values are bound SQLite parameters; clients cannot supply table names, column names, or SQL expressions.

Every QSO operation requires `scope.station_scope`. Its value is `callsign`, `profile`, or `all`. For `callsign`, pass one or more entries in `station_callsigns`; each entry contains a callsign and may contain a grid. For `profile`, pass one or more `station_profile_names`. `qlog.get_context` returns the available callsign/grid pairs and station profiles.

Station callsign, locator and operator-callsign selection ignores surrounding spaces and
ASCII letter case in both stored and requested identifiers. Profile matching uses the same
normalization for its callsign, locator and operator callsign. A supplied grid matches the
complete locator; omitting it includes all locations for the selected callsign.

`qlog.get_schema` publishes the supported `operators` separately for every semantic field, and `filter_operator_semantics` describes each operator. Text fields additionally support `contains`, `starts_with`, and `ends_with`; text matching is case-insensitive. `between` includes both boundaries. `is_null` and `is_not_null` check SQL `NULL` specifically. `is_empty` treats `NULL`, an empty
string, and a string containing only whitespace as empty; `is_not_empty` is its inverse. `limit` is restricted to 1–1000 and the response reports `has_more` plus `next_offset`.

Filter values must match the semantic field type returned by `qlog.get_schema`:

- Numeric fields accept finite JSON numbers, including fractional thresholds for integer
  fields. Booleans and numeric strings are rejected; integer parameters must fit signed
  64 bits. No automatic string-to-number conversion is performed.
- Boolean fields accept JSON `true` and `false`; text fields accept strings. ADIF status
  and RST fields advertised as strings retain their text values, such as `"Y"` and `"599"`.
  `extra_fields` comparisons accept raw stored JSON text as a string, including malformed
  legacy text; they do not query inside JSON objects.
- Date fields require a real calendar date in `YYYY-MM-DD` form. Datetime fields accept
  that date as UTC midnight, or `YYYY-MM-DDTHH:MM[:SS[.fraction]]` with `T` or a space.
  A timestamp may end in `Z` or an offset `±HH:MM` with hours from 00 to 14 and minutes
  from 00 to 59; no offset means UTC. Relative expressions such as `now`, compact dates,
  and invalid calendar dates are rejected. QSO datetime filters retain their existing
  second precision.
- Every item in `in` and `not_in`, and both bounds of `between`, must match the field's
  type. Existing non-empty list and two-bound requirements still apply.
- For `is_null`, `is_not_null`, `is_empty`, and `is_not_empty`, omit `value` or use `null`;
  any other supplied value is rejected. `eq` and `neq` with `null` retain their SQL NULL
  matching semantics.

Filter type errors identify the field, operator, and expected value type without echoing
the supplied value. Correct the request using the field metadata from `qlog.get_schema`.

Missing or unparseable date/time values project as `null`. Individual-QSO sorting puts
nulls first in ascending order and last in descending order. To find the first or last
**known** QSO start, add `{"field": "datetime", "op": "is_not_null"}` before sorting.
For the first or last known end, filter and sort `datetime_off` instead. If no known
timestamp remains, report that the time is unknown; an empty known-time result does
not establish that the selected scope contains no QSOs.

`one_per_group` can keep the `first` or `last` matching QSO for every combination of its fields. Scope and filters are applied first; selection uses QSO datetime and contact ID as a deterministic tie-breaker. For first/last known starts within each group, apply a top-level `datetime` `is_not_null` filter before this selection. The ordinary `sort`, `limit`, and `offset` are then applied to the selected complete QSO rows. A list-valued field groups by its complete stored string here; per-item explosion belongs to `qso.aggregate`.

Calendar fields `year`, `month`, `day`, `hour` and `weekday` describe the UTC QSO start
and support projection, filtering, sorting and aggregation. For the operator's local
routine, `qso.query` and `qso.aggregate` accept `timezone`, an IANA name such as
`Europe/Prague`, with default `UTC`. It affects only `local_day` (`YYYY-MM-DD` date),
`local_hour` (0–23) and `local_weekday` (ISO 1 Monday through 7 Sunday), everywhere those
fields are used: filters, projection, sorting, grouping, metrics and `one_per_group`.
Other QSO tools use these fields in UTC and do not accept `timezone`.

Choose the operator's timezone explicitly from the question or known operator settings.
The server, client and LLM locations do not select it. This is one chosen timezone for
the whole request, not a reconstruction of the operator's location for each historical QSO.
An unknown timezone is rejected before opening the database. Non-default `timezone` is
echoed at the response root; the key is omitted for UTC. It is never written to usage logs.
System selectors such as `localtime` and `posixrules`, and `posix/` or `right/` names,
are rejected; choose an explicit IANA zone.

Conversion applies the timezone's historical UTC offsets and daylight-saving rules at
each QSO instant. A skipped spring hour has no group; the two occurrences of a repeated
autumn hour share the same `local_hour` group because this is an hour-of-day dimension.
Missing or unparseable starts produce null local fields. No empty days or hours are filled.
Original datetime fields, `scope.date_from`/`date_to`, existing UTC calendar fields and
minute/hour buckets stay UTC even when `timezone` is supplied. To select a local date
range, filter `local_day` instead of using UTC scope dates for that range.

For example, count the first matching QSO per local day during weekend evenings:

```json
{
  "scope": {"station_scope": "all"},
  "timezone": "Europe/Prague",
  "filters": {"conditions": [
    {"field": "local_weekday", "op": "in", "value": [6, 7]},
    {"field": "local_hour", "op": "between", "value": [18, 21]}
  ]},
  "one_per_group": {"fields": ["local_day"], "keep": "first"},
  "group_by": ["local_weekday"],
  "metrics": [{"function": "count", "as": "active_evenings"}]
}
```

The inclusive hour bounds select 18:00 up to, but excluding, 22:00 local time. Scope
and filters run before `one_per_group`, so this counts evenings with a matching QSO,
not the hours when the operator first switched on the radio. For personal results,
select that operator through the scope.

Use the semantic `band` field for a whole amateur band such as `20m`, including an approximate frequency reference such as “14 MHz”. A missing band is derived from the stored frequency and QLog's `bands` table, so band operations include band-only, frequency-only, and combined records. `qlog.get_schema` publishes the available band names and MHz ranges.

Use `frequency` for an exact transmit frequency such as `14.145` MHz or for a subrange. A band-only QSO cannot match because it has no exact frequency. The same distinction applies to `band_rx` and `frequency_rx`.

The QSO schema also publishes technical fields derived from the logged ADIF values. They can be selected, filtered, sorted, grouped, and aggregated like stored fields:

- `grid4` and `my_grid4` return the uppercase four-character Maidenhead square
  for the contacted and logging station. They are null unless the corresponding
  stored locator is valid and has 4, 6, or 8 characters.
- `is_split` is true when exact RX and TX frequencies differ by at least 1 Hz,
  or when the resolved RX and TX bands differ. It is false when the log contains
  no evidence of split operation; it does not infer unrecorded radio state.
- `is_cross_band` is true only when both resolved bands are known and differ.
  Band resolution uses stored `BAND`/`BAND_RX` first and exact-frequency lookup
  second, so it also recognizes frequency-only cross-band records.
- `frequency_offset_khz` is the signed value `(FREQ_RX - FREQ) * 1000` in kHz.
  A positive value means RX above TX and a negative value means RX below TX. It
  is null unless both exact frequencies are logged; bands alone cannot provide
  an exact offset.
- `duration_seconds` is UTC end time minus UTC start time in seconds. It is null
  for a missing or invalid timestamp and when the recorded end precedes start.
- `rst_sent_numeric` and `rst_received_numeric` expose a report only when its
  complete text is a signed or unsigned integer. Values such as `5NN` become
  null instead of being partly or incorrectly converted. Use these fields for
  numeric statistics only after restricting QSOs to compatible modes or report
  conventions: phone `59`, CW `599`, and digital `-12` are different scales.

`qso.aggregate` calculates statistics in SQLite and returns aggregate rows, not individual QSOs. It uses the same required `scope` and optional nested `filters` as `qso.query`. Every semantic field available in `qlog.get_schema` may be used in `group_by`, including fields that commonly have many distinct values. The
response is therefore limited to 100 groups by default and 1000 at most, and reports `truncated` when more groups matched. Aggregate results are not offset paginated.

Aggregation applies operations in this order: scope and top-level filters, requested list expansion, `one_per_group`, grouping and metrics, calculations, `having`, `top_per_group`, then final ordering and the overall limit. `one_per_group` uses the same deterministic QSO datetime and contact-ID ordering as `qso.query`. When its key names a list field also exploded by `group_by`, the individual exploded item is used in that key. Metric-local filters see only the retained rows.

All group, metric, and calculation output names must be unique regardless of letter case. References from calculations, `having`, and `order_by` use the exact declared name.

For example, after an LLM reads external contest rules and selects the appropriate duplicate key, it can count the retained rows without transferring individual QSOs:

```json
{
  "one_per_group": {
    "fields": ["callsign", "band", "mode"],
    "keep": "first"
  },
  "group_by": ["band"],
  "metrics": [{"function": "count", "as": "deduplicated_qsos"}]
}
```

The result is a neutral count for the caller-supplied key, not an official duplicate or score decision.

The UTC calendar fields can also be used directly as group dimensions:

- `year`: `YYYY`
- `month`: `YYYY-MM`
- `day`: `YYYY-MM-DD`
- `hour`: 0 through 23
- `weekday`: ISO weekday 1 (Monday) through 7 (Sunday)

For a local month, quarter, year or week, bucket `local_day`, for example
`{"field":"local_day","interval":"month","as":"local_month"}`, with the desired
`timezone`. This groups by the converted local date; ordinary date/datetime buckets
retain their UTC semantics.

`group_by` also accepts bucket objects. Set `interval` to `minute`, `hour`, `day`, `week`, `month`, `quarter`, or `year` for a date/datetime field; `minute` and `hour` require a datetime. A minute bucket also requires integer `size` from 1 through 60 and creates fixed-size UTC intervals aligned to the Unix epoch. Weekly buckets return the Monday date and hourly buckets return a UTC timestamp. `qlog.get_schema` publishes every
exact returned format under `interval_semantics`. Set `bucket_size` for a numeric field; its result is the
lower bucket boundary. Each group object requires an `as` output name and exactly one of `interval`, `bucket_size`, or `explode=true`.

`explode=true` groups by individual items of a list-valued field. Duplicate equal items in one QSO contribute once. POTA explosion returns the park without its optional `@` location, CreditList explosion returns the credit name, and alternate subdivisions return one `enumeration-name:locality` per locality.
Exploded identities use uppercase for stable case-insensitive grouping. Malformed items remain visible as their trimmed value. For example:

```json
{"field":"pota_ref","explode":true,"as":"park"}
```

A plain string list field in `group_by`, such as `"pota_ref"`, continues to group by the complete stored string. Use the object form above when the question is about individual list items.

Metrics support `count`, `distinct_count`, `sum`, `avg`, `min`, and `max`. `count` has no field and counts QSO rows. Other functions require a semantic field. `distinct_count` is available for every field and ignores SQL `NULL`, empty strings, and whitespace-only values. `sum` and `avg` are available for numeric fields; `min` and `max` are available for numeric, date, and datetime fields. `qlog.get_schema` publishes the supported `aggregate_functions` for every available field.

`distinct_count` may use `fields` with 1 to 10 scalar semantic fields to count composite units as typed tuples. It excludes a QSO when any tuple component is null or empty and compares text components case-insensitively. For example, after an LLM selects `dxcc` plus `band` as the unit required by an external analysis:

```json
{
  "function": "distinct_count",
  "fields": ["dxcc", "band"],
  "as": "band_entities",
  "filters": {"conditions": [{"field": "dxcc", "op": "gt", "value": 0}]}
}
```

Use exactly one of singular `field` or composite `fields`. List fields are intentionally rejected in `fields`; explode a list field as a group dimension so the item relationship remains explicit.

For `distinct_count` only, set `explode=true` to count distinct semantic items inside a list-valued field instead of distinct complete stored strings:

```json
{"function":"distinct_count","field":"pota_ref","explode":true,"as":"parks"}
```

`having` filters completed aggregate groups by metric or calculation alias. It supports `eq`, `neq`, `gt`, `gte`, `lt`, and `lte`; multiple conditions are combined with `and`. Values are passed to SQLite as bound parameters.
Thresholds must match the result type: count, distinct count, sum, average, and calculations
require finite JSON numbers; `min` and `max` use the source field's type. Fractional numeric
thresholds are valid even for counts. Booleans and numeric strings are rejected for numeric
results. Date/time thresholds use the filter formats above. Timestamp thresholds compare
as UTC instants using SQLite's millisecond date/time resolution, so equivalent offsets
and `T`/space separators give the same result. `having` does not accept null thresholds.

Missing group values (`NULL`, empty strings, or whitespace-only strings) are returned in one `null` group. Text grouping and distinct counting are case-insensitive, matching the existing filter behavior.

Each metric requires an `as` name used in returned rows and may have its own optional `filters`. Metric filters are combined with the query scope and top-level filters. This permits conditional metrics such as all QSOs and European QSOs in the same yearly groups.

Optional `calculations` derive numeric values from metric results without returning QSO rows to the caller. Each calculation names `left` and `right` inputs, an operation, and its returned `as` field. An input may exactly name a numeric metric or an earlier calculation in the same ordered list, or it may be a finite JSON number. Numeric literals are bound as SQLite parameters; booleans, numeric strings, non-finite numbers, group dimensions, forward references, arbitrary SQL, and general expressions are not accepted. Up to 20 calculations may use `add`, `subtract`, `multiply`, `divide`, or `percentage`. `divide` returns a floating-point ratio such as `0.75`; `percentage` returns that ratio multiplied by 100, such as `75.0`. A null input or zero denominator returns `null`, and no automatic rounding is applied.

For example, this keeps only bands with at least 50 QSOs and orders the complete qualifying result by LoTW confirmation percentage before applying `limit`:

```json
{
  "scope": {"station_scope": "all"},
  "group_by": ["band"],
  "metrics": [
    {"function": "count", "as": "total"},
    {
      "function": "count",
      "as": "confirmed",
      "filters": {
        "conditions": [{"field": "lotw_received", "op": "eq", "value": "Y"}]
      }
    }
  ],
  "calculations": [
    {
      "op": "percentage",
      "left": "confirmed",
      "right": "total",
      "as": "confirmation_rate"
    }
  ],
  "having": [{"field": "total", "op": "gte", "value": 50}],
  "order_by": [{"field": "confirmation_rate", "direction": "desc"}]
}
```

Later calculations may use earlier ones, so separate old and new confirmation percentages can feed a `subtract` calculation such as `new_rate - old_rate`. Subtracting percentages yields percentage-point change. Calculation aliases may also be used by `having`. They are returned after metric fields in each row, and the response adds their ordered names under `calculations`; requests without calculations retain the previous response shape. Undefined calculation values always sort last. `order_by` may otherwise refer to a group dimension or metric alias. Without `top_per_group` or `order_by`, results retain the existing order: first metric descending, then group dimensions ascending.

Use `top_per_group` for post-aggregation questions phrased as “for each X, return the top N Y.” This is different from `one_per_group`: `one_per_group` deduplicates individual QSOs before metrics, while `top_per_group` selects completed aggregate rows after calculations and `having`.

```json
{
  "scope": {"station_scope": "all"},
  "group_by": ["band", "dxcc"],
  "metrics": [{"function": "count", "as": "qsos"}],
  "top_per_group": {
    "partition_by": ["band"],
    "rank_by": [{"field": "qsos", "direction": "desc"}],
    "limit": 3
  }
}
```

`partition_by` contains exact `group_by` output names corresponding to X, and at least one other group dimension must remain to rank within each partition. `rank_by` may use group dimensions, metric aliases, or calculation aliases; every direction is required because the server does not guess whether “top” means the largest or smallest values. `ROW_NUMBER` retains at most the requested number of rows per partition. Remaining group dimensions are appended as deterministic ascending tie-breakers, and undefined calculations sort last.

The nested `rank_by` controls which rows are retained. The root `order_by` is independent and controls only the final presentation of the selected rows. When root `order_by` is omitted, Top-N results are ordered by `partition_by` ascending and then by their internal rank. When it is present, its fields are applied first, followed by the internal rank and then unspecified group dimensions as deterministic tie-breakers. This keeps each partition's selected rows in ranked order when `order_by` only rearranges partitions. The nested `limit` applies to each partition; the root `limit` still caps the total returned rows. With `top_per_group`, `truncated=true` means the root limit omitted additional selected rows, not that rows intentionally excluded by the per-partition limit were truncated.

The semantic `mode` field follows QLog's operator-facing display: it returns `submode` when present and otherwise `mode`. Thus an FT8 record stored as `mode=MFSK, submode=FT8` matches `mode = FT8`. The physical ADIF category remains available as `adif_mode`, and `submode` can also be requested directly.

The semantic `base_callsign` field is QLog's computed contacted callsign without portable prefixes or suffixes. `wavelog_upload_status` and `wavelog_upload_date` expose the per-QSO Wavelog integration state. These fields are available when the selected database contains `contacts_autovalue`.

All `*_upload_status` fields use the [ADIF QSO Upload Status](https://www.adif.org/318/ADIF_318.htm#QSOUploadStatus_Enumeration) enumeration. `Y` means uploaded and accepted by the service, `N` means the QSO must not be uploaded, and `M` means it was modified after an earlier upload. `qlog.get_schema` exposes these values and meanings with every available upload
status field.

Paper QSL, LoTW, eQSL and DCL received/sent status fields expose the ADIF 3.1.8
[QSL Rcvd](https://www.adif.org/318/ADIF_318.htm#QSLRcvd_Enumeration) and
[QSL Sent](https://www.adif.org/318/ADIF_318.htm#QSLSent_Enumeration) enumerations through
`enum.name` and `enum.values`. Their meanings are directional: received `R` records a
request by the logging station; sent `R` records a request by the contacted station.
Received `Y` means confirmation, while sent `Y` means sending/upload acceptance. Received
`V` is an import-only historical verified confirmation recording DXCC credit for a QSL
card or LoTW confirmation. For generic counts of stored confirmations, use
`{"op": "in", "value": ["Y", "V"]}` in the selected received-status condition; use
`{"op": "eq", "value": "Y"}` only when the user explicitly requests that exact raw
status. This convention applies equally to counts and percentage numerators. It does not
establish current award eligibility or credit. `I`, null, empty and unrecognized codes
are not positive confirmations and must
not be silently treated as `N`.

`qsl_received_via` and `qsl_sent_via` expose the ADIF 3.1.8
[QSL Via](https://www.adif.org/318/ADIF_318.htm#QSLVia_Enumeration) enumeration:
`B` bureau, `D` direct, `E` electronic, and legacy import-only `M` manager.
The received route is actual only when `qsl_received` is `Y` or legacy `V`; otherwise
it describes the requested or intended request route. The sent route is actual only
when `qsl_sent` is `Y`; otherwise it describes the intended route. If the respective
status is unavailable or unknown, actual versus intended is unknown. A route alone
does not prove receipt or sending. Route fields remain available independently of
the status fields. Free-text `qsl_via` is a separate field and does not use this enum.

`eqsl_authenticity_guaranteed` exposes ADIF 3.1.8
[EQSL_AG](https://www.adif.org/318/ADIF_318.htm#EQSL_AG_Enumeration): `Y` records that
the contacted callsign holds AG status, `N` records that it does not, and `U` means
unspecified or unknown (the ADIF default). This is stored information, not a live
verification or confirmation of this QSO. Use `eqsl_received` for QSO confirmation;
AG status and QSO confirmation are independent.

Enums document standard values. Queries still accept historical or undocumented string
codes, and return the stored values. Null, empty and unrecognized values are not replaced
with `N` or `U`.

`scope.station_profile_names` follows QLog's own profile matching concept. QLog stores profile names as the primary key; QSO rows do not contain a profile ID.
Names use SQLite's `NOCASE` comparison. Every requested profile must exist; an unknown
name rejects the entire operation with an error pointing to `qlog.get_context` for available
profiles. An existing profile with no matching QSOs remains valid and returns an empty
result or zero-count aggregates, as appropriate.
