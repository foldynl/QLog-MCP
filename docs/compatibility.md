# Compatibility

QLog MCP negotiates compatibility from the database that is actually opened. It does
not assume that a particular QLog application version implies a fixed set of columns.
This matters for long-lived logs: a newer server can still serve an older database,
while fields introduced later should disappear cleanly instead of producing misleading
empty results.

## Optional runtime IPC

Live state requires a running QLog with the `qlog-runtime` endpoint and IPC protocol 1.
The client uses Unix sockets on Linux/macOS and a named pipe on Windows
(requiring the standard `asyncio` Proactor event loop). Fixed endpoint paths and access
restrictions are described in [tools.md](tools.md). This is independent of database compatibility:
runtime tools work without a database, and database tools work without a running QLog.

Provider fields are discovered through `qlog.get_schema(domain="runtime")`; new providers
do not require a QLog MCP update when the protocol and result envelopes remain compatible.
Unavailable fields are `null`, with collection failures reported in `issues`.

## What is required

The core QSO path needs the `contacts` table with at least `id`, `start_time`, and
`callsign`. The current package line is intentionally described broadly:

| QLog MCP | Database requirement |
| --- | --- |
| 0.1.x | Adaptive `contacts` schema; core access requires `id`, `start_time`, and `callsign` |

The database is inspected lazily. A missing database, unreadable file, or missing core
schema is an opening/configuration failure; an optional field that is absent is a
capability difference.

## Capability rules

`qlog.get_schema` is the authoritative capability snapshot for the current connection.
It lists only semantic fields backed by the selected database and publishes each field's
operators, aggregate functions, cardinality, and any catalog mapping.

| Feature | Additional capability | Behavior when absent |
| --- | --- | --- |
| Default QSO fields | Columns in `contacts` | The default projection is reduced where possible |
| Explicit projection/filter/sort/group/metric | The requested source column(s) | The request fails with a clear compatibility error |
| `qso.operating_patterns` | Optional semantic evidence fields | Available/unavailable fields are listed; unsupported contexts disappear, and explicit filters on unavailable fields fail |
| `qso.compare_sets` key | Both requested semantic fields and their required columns | The request fails with a clear compatibility error; other QSO operations remain available |
| `qso.compare_sets partition_by` | Requested scalar QSO dimensions and their source columns | Unavailable fields produce a compatibility error; list/object dimensions and more than 100 groups are rejected |
| `grid4`, `my_grid4` | `gridsquare`, `my_gridsquare` | Each derived field disappears independently |
| UTC and local calendar fields | Required `start_time`; local fields use packaged `tzdata` when system IANA data is absent | No additional QLog columns or database changes; unknown timezone names are rejected |
| Profile scope | `station_profiles(profile_name, callsign, locator)` plus matching station fields | Profile scope is unavailable; callsign scope can still work |
| `base_callsign`, Wavelog fields | Matching columns in `contacts_autovalue` | Fields are omitted or return `null` when no matching row exists |
| Membership QSO fields | Base callsign and membership data | Omitted without a base callsign |
| Frequency-based band fallback | `bands(name, start_freq, end_freq)` | Stored `band` values work; frequency-only QSOs cannot be assigned a band |

Optional-column support is per field. A missing optional column does not disable the
whole QSO API, and a QSO without a corresponding `contacts_autovalue` row does not make
the rest of that QSO unavailable.

`qso.compare_sets` advertises all available non-object fields as possible keys. A request
may compare the same field on both sides, a declared contacted/logging counterpart, or two
list fields with the same semantic item type. Compatibility is semantic as well as
structural: two unrelated fields are rejected even when both happen to be stored as text.

## Catalog compatibility

Catalog support is discovered independently from QSO support. The initial semantic
catalog families are POTA, SOTA, WWFF, IOTA, DXCC, satellite, membership, and membership
clubs. A catalog is advertised only when
its recognizable source is available; missing optional columns remove only the affected
catalog fields and may change `source_capability` from `full` to `reduced`.

Geographic `near` searches require both semantic `latitude` and `longitude` fields in
POTA, SOTA or WWFF. Only qualifying catalogs advertise `supports_near: true`; explicit
use without the required coordinates produces a compatibility error. Other directory
fields and ordinary catalog queries remain available. `distance_km` is computed per
request and available only with `near`; no database migration or spatial extension is
required. Missing/invalid row coordinates are excluded from geographic searches.

`qlog.get_schema(domain="catalog")` also publishes the only legal mappings for
`catalog.match_qso`:

| Catalog | Contacted/logging QSO fields |
| --- | --- |
| POTA | `pota_ref`, `my_pota_ref` |
| SOTA | `sota_ref`, `my_sota_ref` |
| WWFF | `wwff_ref`, `my_wwff_ref` |
| IOTA | `iota`, `my_iota` |
| DXCC | `dxcc`, `my_dxcc` |
| Satellite | `satellite_name` |

Optional `catalog.match_qso partition_by` dimensions are validated against the same QSO
capability snapshot. An unavailable field produces a compatibility error; list-valued and
object fields are rejected because partitioning accepts scalar dimensions only.

Membership catalogs have no `catalog.match_qso` mapping. They expose only lists downloaded into
QLog, not a global club directory. Their relationship to a QSO is time-aware and uses the
contacted base callsign, so the server advertises QSO fields only when
`contacts_autovalue.base_callsign` and the required `membership` columns exist. For
`member_clubs_at_qso_date`, empty start or end values are unbounded; malformed non-empty dates
do not match. `member_clubs_in_directory` intentionally ignores the stored dates. A club missing
from `membership_clubs` is unavailable, not evidence that a callsign is not a member.

`membership.match_qso` additionally requires membership-list metadata, both membership date
columns, and `contacts_autovalue.base_callsign`. For a selected database missing these inputs it
returns a compatibility error.

DXCC prefers QLog's complete directory capability, including deletion and validity
information. If that source is unavailable, the server uses a simpler reduced directory;
it never merges rows from two sources. Catalog dates are normalized to ISO
`YYYY-MM-DD`; blank, invalid, and `0000-00-00` sentinel values become `null`.
The satellite catalog requires only a recognizable satellite-name column; its other directory
fields are independently optional and disappear from a reduced capability.

## Error categories and client workflow

These cases have different meanings:

- **Configuration/opening error:** no database was selected, the file does not exist, or
  the required core schema cannot be opened.
- **Compatibility error:** a known semantic field or mapping is not available in this
  database.
- **Validation error:** the name does not belong to the selected semantic registry, the
  operator is not allowed for that field, or the request shape is invalid.

A robust client should therefore:

1. call `qlog.get_context` and choose the station scope;
2. call `qlog.get_schema` once for each needed domain;
3. build requests only from advertised fields and operations;
4. treat a missing field as “not available in this database,” not as evidence that the
   stored value is empty;
5. refresh the snapshot after a server/database change or a compatibility error.
