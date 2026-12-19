# Generating Quarry records from signal definitions

Design proposal for [Quarry #136](https://github.com/ip332/quarry/issues/136).
The executable example tests a small input contract. No compiler, BRF or runtime
change is proposed.

## Decision

Use one host-side model for resolved signal definitions. Keep stable application
keys in a reviewed manifest. Compile the entire selected configuration and
compare its actual layout with the previous release before accepting a change.

Three questions need separate answers.

| Question | Authority |
| --- | --- |
| Which observation does the application mean? | The manifest binds a logical message and signal key to each source reference. |
| Which bytes does this configuration encode? | Quarry assigns record IDs and field indexes. Use the complete QBS schema ID and compiled layout. |
| How should a consumer interpret those bytes? | A versioned mapping binds each field to its route, extraction, conversion and quality rules. |

For example, changing speed from 0.125 to 0.25 rpm per count doubles the
interpreted speed of the same payload. The BRD and schema ID stay identical.
A consumer must check the mapping as well as the schema before interpreting
records. Store both identifiers with the stream or session and retain released
mappings for replay. A digest alone cannot authenticate a sender.

## Boundary and first subset

The host importer owns parsing and reference resolution. J1939 can adapt its
[frozen DBC model](https://github.com/ip332/j1939/blob/main/schema/dbc_model_v1.proto)
without changing that format. For [AUTOSAR ARXML](https://github.com/ip332/j1939/issues/20)
resolve frame, PDU, signal, type, unit and computation references first. Reject
unresolved references and ambiguous overlays with source locations. Additional
importers can supply the same contract. Quarry never needs the original files.

The proposed version 1 input includes the following information.

* Preserve format, version, source digest, document and object references in a
  provenance sidecar. A file move changes provenance only.
* Resolve one selected message to one record. Use a tagged route, initially
  a CAN bus, identifier kind, identifier and payload length. A J1939 route
  also needs explicit PGN and source matching rules. Never collapse distinct
  sources solely because PGNs match. Reject overlapping routes without a policy.
* Resolve each signal to a logical key, ordered payload bits, signedness,
  exact conversion, unit and any enum, activation and quality rules. Bit zero
  is the least significant bit of byte zero. For the example, little-endian
  bit i maps to start + i. Importers for other layouts must resolve bit positions
  explicitly before claiming equivalence. Distinguish missing and explicit zero.
* Store the raw integer in the smallest signed or unsigned Quarry type that
  covers its width (8, 16, 32 or 64). The mapper sign-extends signed values.
  Keep scale and offset as exact decimals. Compute engineering values on read.
  Do not infer validity from all-ones patterns. Preserve raw codes, with quality
  unknown unless the source defines a rule. Reject short frames before decoding.
* Bind source address, bus and optional timestamp with its unit and clock to
  each observation in the adapter context. Preserve absent time. The fixture
  tests schema generation only. Context delivery belongs to #137 and #110.

The first example accepts disjoint, unconditional little-endian integers with
linear conversions. Reject unsupported conversion tables, enum or multiplex
semantics and uncertain bit numbering before generation. Grouping across
messages, multiplexed records and variable-length payloads need separate
selection, presence and timing policies. No transport reassembly is implied.

## Reproducible projection

1. Select a versioned manifest and resolve each source against its bindings.
   Use durable application keys independently of source spelling and file
   location. Fail on missing, duplicate or many-to-one matches within a message.
   Never infer a rename from position or a matching type.
2. Pin the namespace, record name and ordered list of key/name pairs in the
   manifest. Use explicit Quarry identifiers. Reject collisions, including
   backend naming conflicts, and request an explicit alias. Avoid suffixes
   derived from input traversal. Review new keys in sorted order and append
   approved fields. Never sort existing slots again.
3. Write one YAML BRD per record and a configuration root with sorted relative
   imports. Use UTF-8, LF, fixed property order and no source paths or timestamps.
   Validate with the existing [schema compiler](../../../tools/README.md).
4. Retain provenance separately. The example hashes compact, sorted-key JSON
   with SHA-256 over the version, route, message, record, ordered fields and
   normalized signals. It assumes canonical decimal strings from the importer.
   Production importers should normalize exact equivalent decimals to one
   spelling, reject duplicate keys and preserve original literals separately.
5. Build a candidate release snapshot containing the mapping digest, QBS
   schema ID, FQN-to-record-ID table and per-key index, type and layout from
   the compiled configuration. Compare against the last accepted snapshot.
   Report changes in logical key order. Publish the reviewed artifacts together
   only after checks pass. The example exercises the cases below without
   implementing a release registry or automatic migration.

## Evolution decisions

[Quarry layout](../../layout-algorithm.md) recomputes IDs from sorted namespaces
and local names, and indexes from field order. BRD has no author-supplied IDs.
The manifest controls generated names and order. It cannot reserve a binary ID.

| Change | Required decision |
| --- | --- |
| Reorder declarations, move files or switch equivalent formats | Require identical BRD, mapping digest, compiled IDs and reflective QBS under the same configuration. Keep provenance distinct. |
| Rename a source signal | Require an explicit alias to the existing key. Preserve the generated name and slot. |
| Rename a generated field | Review generated API and mapping changes even if the schema ID is unchanged. |
| Append a field | Preserve existing order, compile, and review the new schema ID and layout. Test readers before accepting a migration. |
| Remove a signal | Block implicit deletion. Keep its slot and historical metadata reserved in the manifest. A new layout requires a reviewed migration. |
| Change type, signedness, extraction, scale, unit, enum or quality | Block automatic replacement. Report wire and interpretation changes independently. Retain the old mapping for historical data. |
| Add, remove or rename records or namespaces | Recompile the complete import closure. Block stable-ID publication on any renumbering. Use a new configuration with explicit migration if necessary. |

For example, adding vehicle.Brakes ahead of vehicle.Engine moves Engine from
0x00010001 to 0x00010002. Applications needing stable IDs across different
selections can compile one fixed configuration and select observations at
runtime. Reserving IDs across arbitrary configurations would require separate
compiler work. See [schema identity](../schema-identity.md) and
[configuration identity](../configuration-identity.md).

## Run the example

From the repository root with Python 3 and a built Quarry compiler, run

    python3 docs/design/signal-model/check.py build/debug/tools/quarry-schema-compiler -v

The two JSON models are hand-authored expected importer outputs. In the
synthetic DBC example, EngineData carries RPM and Torque. In the ARXML example,
frame 0x123 carries a four-byte PDU at bit zero. Its ActualTorque signal
occupies bits 16–27 and CrankSpeed occupies bits 0–15. Both use the same bus
and conversions. Payload 80 25 ec 0f yields 9600 and -20 raw, or 1200 rpm
and -10 Nm. These are illustrative values, not an importer or decoder test.

The test compares both projections against [engine.brd](engine.brd), invokes
the C backend, compares reflective QBS bytes and checks compiler-reported IDs.
It also exercises renames, collisions, ambiguity, unsupported conversions,
removal, field addition, unit and scale changes, and record renumbering.
Generated files stay in temporary directories. Replace the model-only comparison
with an additional importer round trip when both frontends are available.
