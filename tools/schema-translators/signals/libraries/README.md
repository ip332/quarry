# Building private signal libraries

Use the J1939 Common Signal Model v1 CLI to import whole databases once.
Select signals separately for each application. For manual selection, stop at the
selection JSON. For Quarry generation, use the original libraries directly.
See the final section for the Quarry #138 workflow.

## Check the offline toolchain

From this directory, point to a J1939 checkout containing signal_model with
ARXML and select support, and its DBC v1 exporter. Check that
`python3 -m signal_model build --help` from that checkout lists --arxml.
Install protoc on PATH and a compatible Python protobuf runtime before
going offline. Set PYTHON to the interpreter containing protobuf if needed.

```sh
export J1939=/absolute/path/to/j1939
export EXPORTER=/absolute/path/to/dbc_compiler
sh verify.sh
```

The script builds the synthetic DBC and ARXML fixtures twice in temporary
storage, compares bytes, validates both together and prints the selected
RPM and temperature. The XML is a minimal importer fixture, without AUTOSAR
schema certification.

## Build a customer release

Keep source files, manifests, profiles, logs, temporary storage and outputs
in a restricted directory outside both repositories. Use absolute paths.
Copy the manifest examples there and replace **all** example metadata.
Choose distinct stable library names, record actual rights and attribution,
set status to unverified pending review and bump revision on changes.
For the commands below use library names fleet and sensors. Run in a fresh
shell with the tool paths above and a new output directory.

```sh
set -eu
umask 077
private=/absolute/path/to/private/project
cd "$J1939"
export TMPDIR="$private/tmp"
mkdir -p "$TMPDIR"
out="$private/release-1"
mkdir "$out"
model() { "${PYTHON:-python3}" -B -m signal_model "$@"; }
model build --manifest "$private/fleet.manifest.json" --bus can0 \
  --dbc "$private/fleet.dbc" --exporter "$EXPORTER" \
  --proto schema/dbc_model_v1.proto --out "$out/fleet.csm.json"
model build --manifest "$private/sensors.manifest.json" --bus can0 \
  --arxml "$private/sensors.arxml" --profile "$private/sensors.profile.json" \
  --out "$out/sensors.csm.json"
model validate "$out/"*.csm.json
```

Run only the builds you need. Repeat --dbc for additional files in one
database. Strict export can fail on unsupported constructs before selection.
Resolve the reported input problem and review coverage before release.
For other sources supply --definitions with a JSON messages map and optional
diagnostics as described in J1939 docs/common-signal-model.md, in place of
the source-specific flags.

ARXML requires a self-contained AUTOSAR 4 file with one unswapped, full-length
I-SIGNAL-I-PDU per frame at bit zero and little-endian signals. Use
sensor.profile.json as a template. Key every mapped signal by its absolute
I-SIGNAL reference and review signedness, decimal scale, offset and unit
against the customer specification. The example maps raw 65 to 25 degC.
Check known payloads independently. A valid digest cannot verify conversions.

## Combine and select

Add approved libraries by explicit path to both commands. Replace the example
selectors with actual keys. For a private-only build omit the approved path.

```sh
approved="$private/approved/standard.csm.json"
model validate "$approved" "$out/"*.csm.json
model select "$approved" "$out/"*.csm.json \
  --select fleet:EngineData.RPM --select sensors:Sensor.Temperature \
  --out "$out/selection.json"
```

Resolve duplicate library keys and overlapping CAN routes at the source.
Use different bus names only for physically separate networks. Keep dependent
multiplex switches in the selected view.

Pin each approved release by library, revision and digest from a trusted
release record. Compare validate output with that record before use. Retain
license and attribution with any authorized copies. Record input checksums,
tool revisions including local patches, exporter checksum, protobuf versions,
bus names and selectors privately. Rebuild into a fresh directory and compare
each file with cmp. On updates review changed routes, units, scales and
selected keys before promoting the new release. Keep the previous set for
rollback. Publish only artifacts explicitly cleared for redistribution.

## Generate Quarry artifacts directly from installed libraries

Run from the signals directory with the J1939 feature/25-common-signal-model
checkout (tested with 84b05e3) and the QBS v1 schema compiler. This path
uses the shared Python selector and requires no DBC, XML, exporter or protobuf.
Use a new output directory.

```sh
export PYTHONPATH="$J1939"
export CSM_EXAMPLES="$J1939/examples/signal_libraries"
python3 -B signals.py --manifest libraries/selection.json \
  --library 3840b428875a3782d9963a62c5a49271e57f0710f1ffb4acc743c434e7bd6c67 "$CSM_EXAMPLES/engine.csm.json" \
  --compiler "$HOST/quarry-schema-compiler" --out /tmp/quarry-csm-engine
QUARRY_COMPILER="$HOST/quarry-schema-compiler" python3 -B test_signals.py
```

Repeat --library with the trusted CSM envelope digest and path for each
approved or private library. Use the original library files. The translator
invokes selection itself. Each bindings.csm object maps library:Message.Signal
to a stable application field key. Omit the library only for unique messages.
Bind one message per record. Overlapping projected fields remain unsupported.

Inspect provenance.json for selected names, release metadata, digest and
switch dependencies. Only requested signals become BRD fields. The mapping
includes switch layout and match value for conditional signals. Pass
--previous pointing to an approved mapping.json on upgrade. Unselected
changes can update provenance without triggering migration. Selected changes
or changed compiled IDs require review (exit 2). The generated C adapter
demonstration is pending Quarry #137.
