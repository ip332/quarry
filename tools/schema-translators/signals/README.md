# Signal definitions to Quarry

This host tool turns selected CAN signals into reviewable BRD records. It runs
the existing Quarry compiler over the whole configuration and checks the
result against a previous mapping. It does not implement a CAN decoder.
See the [design and evolution policy](../../../docs/design/signal-model/README.md).

## Run

Use Python 3.8+ and a Quarry compiler with QBS v1 support. JSON input needs
only the Python standard library. DBC and textproto modes also require
`protoc`, Python `protobuf`, and the [J1939 v1 schema](https://github.com/ip332/j1939/blob/main/schema/dbc_model_v1.proto).
For raw DBC input build the upstream exporter using
[J1939's model contract script](https://github.com/ip332/j1939/blob/main/scripts/dbc_model_tests.sh).
The exporter and schema used for verification came from J1939 1f7f14f.

Run from this directory. Set HOST to a directory containing the two executables
and dbc_model_v1.proto or substitute their individual paths. Both executables
also default to lookup on PATH.

```sh
PYTHON=/usr/bin/python3  # choose the interpreter with protobuf installed
HOST=../../../build/signal-host
"$PYTHON" signals.py --manifest selection.json --dbc engine.dbc \
  --exporter "$HOST/dbc_compiler" --proto "$HOST/dbc_model_v1.proto" \
  --compiler "$HOST/quarry-schema-compiler" --out /tmp/engine-v1

"$PYTHON" signals.py --manifest /tmp/engine-v1/manifest.json \
  --model arxml.model.json --previous /tmp/engine-v1/mapping.json \
  --compiler "$HOST/quarry-schema-compiler" --out /tmp/engine-v2
```

The second run should print `unchanged`. The ARXML example is a hand-authored
normalized model, not an XML parser. Use `--textproto export.textproto --proto
/path/to/dbc_model_v1.proto` for an existing J1939 export. Repeat `--dbc` or
`--model` for multiple files in the same input mode.

## Selection and input

Use [selection.json](selection.json) or a list of such objects. Give each
message a stable application key, exact bus, namespace-qualified record name,
and an ordered array of stable keys and generated field names. Each format's
bindings map source references to keys. Only explicitly selected signals are
projected. Keep the same keys and order on source rename. Append new fields.
Use the optional `source` property to disambiguate files by source path
(the logical basename in a J1939 export). Each selection must match exactly
one input message. Full identifiers, including source and priority, are matched
exactly. This tool does not implement PGN wildcard routing.

For another importer, emit one version-1 JSON object per message following
[arxml.model.json](arxml.model.json). The message key must match the selection.
Use a unique source format string and corresponding bindings. Specify the bus
in the route or manifest. Payloads are 1–8 bytes. Bit zero is the LSB of byte
zero. Use `little` with an LSB start or `motorola` with the DBC sawtooth MSB
start. The resulting bits array is always least-significant bit first. Signals
are non-overlapping integers of 1–64 bits. Supply exact decimal strings for
scale and offset and a unit string. Optional minimum, maximum, SPN and enum
pairs (unsigned raw pattern, label) participate in comparison. Values are
stored raw. Quality is unknown, including for enum labels. Multiplexing,
nonlinear conversion and other unsupported selected signal attributes fail.
Importers must resolve references and preserve semantics before projection.

## Reviewing a candidate

Each run requires a new output directory. Keep the output private when working
with proprietary signal definitions. A successful compilation writes the following files.

* `configuration.brd`, one BRD per record and `schema.qbs` for the whole selection.
* `manifest.json` with the reusable selection, and `provenance.json` with source
  information and the original selected definitions.
* `mapping.json` with the compiler's schema ID, record IDs and field layouts,
  normalized signal metadata and a SHA-256 digest of the records object. File
  paths, source references and declaration order do not enter this digest.
* `compatibility.json` with status and ordered before/after changes. Binary
  changes cover schema ID, record IDs, types and layouts. API changes cover
  names. Semantic changes cover routing and interpretation. Additions and
  removals include the complete affected record or field.

Exit 0 means initial generation (no baseline) or unchanged. Exit 2 writes a
candidate requiring review, including for additions. Exit 1 indicates an
input or tool failure. Review the report before promoting a candidate. Always
pass the last approved mapping as `--previous` after initial generation.
Keep historical directories for replay. The tool never promotes a candidate,
allocates persistent wire IDs, or infers renames. Removing an input while
retaining its binding fails. Explicitly removing its binding and field reports
the removal. Digests are consistency checks, not authentication.

## Tests

```sh
QUARRY_COMPILER="$HOST/quarry-schema-compiler" \
DBC_COMPILER="$HOST/dbc_compiler" DBC_PROTO="$HOST/dbc_model_v1.proto" \
"$PYTHON" -B test_signals.py -v
```

Omitting either DBC variable skips the two exporter integration tests.

See [Building private signal libraries](libraries/README.md) for offline DBC and ARXML import and selection.
