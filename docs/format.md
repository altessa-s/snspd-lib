# Supernote Atelier `.spd` format

These notes come from one self-contained export from Atelier 1.1.82, which is
not part of this repository. Synthetic fixtures test parser behavior; they
provide no evidence about the application's semantics. The observations are not
a vendor specification.

## SQLite container

The file begins with `SQLite format 3\0`. Observed schema:

```sql
CREATE TABLE config(name TEXT PRIMARY KEY NOT NULL, value BLOB);
CREATE TABLE surface_1(tid INTEGER PRIMARY KEY NOT NULL, tile BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE surface_9999(tid INTEGER PRIMARY KEY NOT NULL, tile BLOB NOT NULL) WITHOUT ROWID;
```

SQLite's dynamic storage classes matter: despite the BLOB declaration, some
config values (including the JPEG thumbnail) have TEXT storage class. Read
values as bytes, never assume valid Unicode. NULL and empty TEXT/BLOB are
distinct. The sample also has a NULL `frames` config entry.

The reader checks real table objects with positive root pages and exactly the
two expected ordinary columns, declared types (case-insensitive), primary-key
positions and NOT NULL constraints before querying their content. It accepts
rowid or WITHOUT ROWID tables with this column contract. Extra columns and
generated columns on required tables reject the drawing; unrelated tables are
counted and ignored. Views/virtual tables cannot replace required tables.
Returned config keys are independently checked for strict binary ordering and
uniqueness: a corrupt index cannot invalidate the raw-key lookup contract.
Runtime storage classes are checked independently of declared types. Config
values accept TEXT/BLOB/NULL; tile rows require INTEGER tid and BLOB tile.

WAL read/write flags were observed in the exported database header. SQLite's
readonly deserialize interface needs rollback flags, so the reader changes
bytes 18/19 only in its padded private copy and sets `had_wal_header`. It never
opens WAL files, attaches another database or recovers sidecar transactions.
Only the supplied pages are available: callers must provide a complete snapshot.
A missing uncheckpointed transaction cannot be detected from this input alone.

Only fixed SQL or a `surface_` name formatted from an unsigned integer bounded
to INT64_MAX reaches SQL preparation. No table names or SQL fragments taken
from file content are interpolated.

## Config

| Key | Observed interpretation |
|---|---|
| `fmt_ver` | ASCII format version, observed `2` |
| `submit_count` | ASCII counter, semantics not established; raw only |
| `surface.width`, `surface.height` | Canvas/page pixel dimensions |
| `ppi` | Stored pixel density |
| `vp.x`, `vp.y`, `vp.scale` | Stored viewport point and scale; page anchoring unconfirmed |
| `paperMode` | Stored mode code, exposed as text without assigning an enum |
| `template_name`, `templateInfo` | Stored template metadata; info syntax uninterpreted |
| `appVersion` | App version string |
| `ls` | Protobuf layer-list container |
| `thumbnail` | Encoded JPEG in this sample; undecoded bytes |
| `templateData` | Empty in the sample; uninterpreted bytes |
| `frames` | NULL in the sample; semantics unknown |

Known numbers accept locale-independent ASCII decimals (optional sign,
fraction, exponent); whitespace, embedded NULs, nan/inf and hexadecimal spellings
are invalid. Exponent magnitude is at most 308 and spelling at most 128 bytes.
Dimensions, density and scale must be positive when present. Missing/NULL
numbers have false presence flags and zero values. Other absent text fields
have null data pointers; empty stored fields have a non-null pointer and length
zero. Unknown keys and non-numeric text values remain exact bytes.

Unknown or missing fmt_ver is accepted and flagged in default mode. Strict mode
requires exactly one byte `2`; it still accepts unknown config keys, extra tables
and protobuf fields. An unknown version must otherwise satisfy this reader's
required schema and layer-list shape.

## Layer protobuf

The container's field 1 is a repeated length-delimited layer message:

| Layer field | Wire type | Interpretation |
|---|---|---|
| 1 | varint | Layer id; `surface_<id>` names its table |
| 2 | bytes | Layer name |
| 3 | varint if present | Exposed raw, no semantic claim |
| 4 | varint if present | Exposed raw, no semantic claim |

Layers preserve message order, including empty layers. Names preserve all bytes
and are NUL-terminated in the model. Fields 1 and 2 are required; repeated known
scalar/name fields follow protobuf's last-value rule. IDs above INT64_MAX and
duplicate final IDs reject the drawing. Numeric IDs are formatted as canonical
decimal digits in SQL. Every listed layer must have its required table.

In the sample, the bytes `10 02 18 01` after the second layer are top-level
fields 2 and 3, not members of that layer message. Their semantics are unknown,
as are visibility, ordering, active-layer selection and layer type. The original
`ls` config preserves the complete container; each layer also exposes its raw
submessage.
`unknown_layer_field_count` includes both container and child unknown fields.

Unknown wire types 0, 1, 2 and 5 are skipped with bounds checks. Deprecated
protobuf groups (types 3/4) are skipped with matching-field checks and at most
32 nested groups. Invalid tags, impossible lengths, varint overflow, unmatched
groups and wrong wire types for known fields reject the drawing. Non-minimal
but bounded protobuf varints are accepted. Unknown fields are never interpreted.

## Tile grid

Each row contains one undecoded PNG. The observed tiles have 128×128 IHDRs,
8-bit grayscale with alpha (PNG color type 4), not RGBA (type 6).
The library imposes neither color type nor bit depth. The optional check tests
only the PNG signature, first IHDR chunk length/type and 128×128 dimensions,
requiring at least the complete 33-byte signature/IHDR/CRC region. It does not
validate the CRC, other IHDR fields, chunk structure, decompression or pixels.
Default mode retains and counts header mismatches; `require_png_128` rejects
them. This library cannot establish that an image is decodable or nontransparent.

```text
tid = tx * 4096 + ty
tx = tid / 4096
ty = tid % 4096
x = tx * 128 - vp.x
y = ty * 128 - vp.y
```

Only nonnegative signed SQLite INTEGER IDs are accepted. INT64_MAX is supported
without multiplication in signed integer arithmetic. Thus ty is 0…4095; tx may
be much larger (up to 2251799813685247). The model uses uint64_t for tx and
uint32_t for ty. Negative tid semantics are unknown and rejected. Tiles sort by
ascending tid, equivalently (tx, ty): column-major. Geometry uses doubles, which
can round extremely large coordinates; bounds dimensions are calculated from
integer coordinate spans before conversion so a single large tile still spans
128 pixels.

Comparing a render with the sample's embedded 600×800 JPEG thumbnail (mean
absolute error 0.97 on 0–255, correlation 0.981) supports the column-major axes
above. That check does not establish the meaning of the saved viewport.

In the sample, the stored tiles of the one non-empty layer span 13×18 tiles and
`vp` is a point inside them. Treating `vp` as the page top-left leaves most
tiles outside the 1920×2560 canvas; treating it as the page centre contains
them all. Centre is therefore more plausible, but it is an inference: tiles can
be transparent or outside the intended page, and thumbnail framing need not
follow the saved viewport. The reader makes no page-anchor claim. Geometry
helpers subtract `vp.x`/`vp.y` as shown above, accept fractional viewport
coordinates, expose `vp.scale` without applying it, and perform no half-page
offset, clipping or deletion. Extents describe stored tile rectangles,
including potentially transparent tiles, not nontransparent ink.

## Limits and unknowns

See [README](../README.md) and public `parser.h` for configurable file, layer,
tile, config, live-memory and work ceilings. SQLite also has hard build limits
on record length (64 MiB), SQL length (4096), columns (32), expression depth (32)
and parameters (8). Raising caller limits cannot override these engine limits.
Schema parsing, statement preparation and execution share the progress meter;
internal SQLite operations between callbacks are bounded by these size limits.

Open questions require additional independent files: layer flag meanings and
whether fields 3/4 occur inside layer messages; top-level protobuf semantics;
other format versions; negative tile ids; reference layer behavior; template and
frames payloads; viewport page anchoring, scaling and coordinate units across
device/export settings; other image encodings and tile dimensions; transactional
guarantees of exports carrying WAL flags. No UI visibility or compositing order
is inferred.
