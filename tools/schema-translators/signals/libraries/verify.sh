#!/bin/sh
set -eu
umask 077
fixtures=$(cd "$(dirname "$0")" && pwd)
: "${J1939:?Set J1939 to the signal_model checkout}"
: "${EXPORTER:?Set EXPORTER to the absolute dbc_compiler path}"
cd "$J1939"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
model() {
    "${PYTHON:-python3}" -B -m signal_model "$@"
}
for run in first second; do
    mkdir "$tmp/$run"
    model build --manifest "$fixtures/engine.manifest.json" --dbc "$fixtures/../engine.dbc" \
        --proto schema/dbc_model_v1.proto --exporter "$EXPORTER" --out "$tmp/$run/engine.json"
    model build --manifest "$fixtures/sensor.manifest.json" --arxml "$fixtures/sensor.arxml" \
        --profile "$fixtures/sensor.profile.json" --out "$tmp/$run/sensor.json"
done
for lib in engine sensor; do
    cmp "$tmp/first/$lib.json" "$tmp/second/$lib.json"
done
model validate "$tmp/first/"*.json
model select "$tmp/first/"*.json --select engine:EngineData.RPM --select sensor:Sensor.Temperature
