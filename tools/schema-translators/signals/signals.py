#!/usr/bin/env python3
"""Project selected CAN signals to Quarry and compare a candidate with a release."""

import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key}")
        result[key] = value
    return result


def read(path):
    def reject(token):
        raise ValueError(f"invalid JSON number {token}")

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=reject)


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf-8")


def digest(value):
    raw = json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def decimal(value):
    require(isinstance(value, str) and len(value) <= 128 and re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,4})?", value),
        "expected exact linear decimal")
    number = Decimal(value)
    if not number:
        return "0"
    plain = format(number, "f")
    return plain.rstrip("0").rstrip(".") if "." in plain else plain


def identifier(name):
    require(isinstance(name, str) and re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", name),
            f"invalid identifier {name!r}")
    require(name.lower() not in {"true", "false", "on", "off", "yes", "no", "null"},
            f"ambiguous YAML identifier {name}")
    return name


def normalize(signal, length):
    required = {"ref", "start", "width", "order", "signed", "scale", "offset", "unit"}
    extra = set(signal) - required - {"minimum", "maximum", "spn", "enums", "provenance"}
    require(not extra, f"{signal['ref']}: unsupported attributes {sorted(extra)}")
    require(required <= set(signal), f"{signal['ref']}: missing signal attributes")
    start, width = signal["start"], signal["width"]
    require(type(start) is int and type(width) is int and 1 <= width <= 64, "invalid layout")
    require(type(signal["signed"]) is bool and isinstance(signal["unit"], str),
            "invalid signedness or unit")
    if signal["order"] == "little":
        bits = list(range(start, start + width))
    elif signal["order"] == "motorola":
        bits = []
        for _ in range(width):
            bits.append(start)
            start = start + 15 if start % 8 == 0 else start - 1
        bits.reverse()
    else:
        raise ValueError("unsupported bit order")
    require(min(bits) >= 0 and max(bits) < length * 8, "signal outside payload")
    result = dict(bits=bits, signed=signal["signed"], unit=signal["unit"])
    for key in ("scale", "offset", "minimum", "maximum"):
        if key in signal:
            result[key] = decimal(signal[key])
    if "spn" in signal:
        require(type(signal["spn"]) is int and 0 <= signal["spn"] < 2**32, "invalid SPN")
        result["spn"] = signal["spn"]
    if "enums" in signal:
        require(isinstance(signal["enums"], list) and
                all(isinstance(e, list) and len(e) == 2 for e in signal["enums"]),
                "invalid enum entries")
        values = unique(signal["enums"])
        for raw, label in values.items():
            require(type(raw) is int and 0 <= raw < 2**width and isinstance(label, str),
                    "invalid enum")
        result["enums"] = [[n, values[n]] for n in sorted(values)]
    return result


def project(spec, models, from_export):
    require(type(spec["version"]) is int and spec["version"] == 1 and not set(spec) - {
        "version", "record", "message", "bindings", "fields", "bus", "source"},
        "unsupported selection")
    parts = spec["record"].split(".")
    require(len(parts) >= 2, "expected namespace.record")
    for part in parts:
        identifier(part)
    matches = []
    require(isinstance(spec["bindings"], dict), "expected format bindings")
    for model in models:
        source = model["source"]
        fmt = source["format"]
        if fmt not in spec["bindings"] or spec.get("source", source["path"]) != source["path"]:
            continue
        refs = spec["bindings"][fmt]
        require(isinstance(refs, dict), "expected source-to-key bindings")
        if from_export:
            if not any(ref.startswith(model["message"] + ".") for ref in refs):
                continue
        elif model["message"] != spec["message"]:
            continue
        matches.append((model, refs))
    require(len(matches) == 1, f"{spec['record']}: expected one source, found {len(matches)}")
    model, refs = matches[0]
    require(type(model["version"]) is int and model["version"] == 1 and set(model) == {
        "version", "message", "source", "route", "signals"}, "unsupported model")
    route = model["route"].copy()
    if "bus" in spec:
        require(route.get("bus", spec["bus"]) == spec["bus"], "bus conflict")
        route["bus"] = spec["bus"]
    require(set(route) == {"id", "extended", "bytes", "bus"} and
            isinstance(route["bus"], str) and route["bus"] and
            type(route["extended"]) is bool and type(route["id"]) is int and
            0 <= route["id"] < (1 << (29 if route["extended"] else 11)) and
            type(route["bytes"]) is int and 1 <= route["bytes"] <= 8,
            "expected exact classical CAN route including bus")
    signals = unique((s["ref"], s) for s in model["signals"])
    by_key = unique((key, signals[ref]) for ref, key in sorted(refs.items()))
    fields, occupied, names, origins = {}, set(), set(), {}
    lines = ["namespace: " + ".".join(parts[:-1]), "record: " + parts[-1],
             "version: 1", "type: data", "fields:"]
    for entry in spec["fields"]:
        require(set(entry) == {"key", "name"}, "invalid field selection")
        key, name = entry["key"], identifier(entry["name"])
        require(isinstance(key, str) and key and key not in fields and name not in names,
                "duplicate or empty field key/name")
        names.add(name)
        raw = by_key[key]
        signal = normalize(raw, route["bytes"])
        require(not occupied.intersection(signal["bits"]), f"overlapping signal {key}")
        occupied.update(signal["bits"])
        size = next(n for n in (8, 16, 32, 64) if n >= len(signal["bits"]))
        kind = ("int" if signal["signed"] else "uint") + str(size)
        fields[key] = dict(name=name, type=kind, signal=signal)
        origins[key] = raw
        lines.extend([f"  {name}:", f"    type: {kind}"])
    require(fields and fields.keys() == by_key.keys(), "selection does not match bindings")
    return (dict(record=spec["record"], route=route, fields=fields),
            dict(source=model["source"], signals=origins), "\n".join(lines) + "\n")


def compile_layout(root, compiler, records):
    # Read only the compiler's just-generated QBS v1. Never accept external QBS.
    subprocess.run([compiler, "--language", "c", "-o", str(root.parent / "generated"),
                    "configuration.brd"], cwd=root, check=True)
    subprocess.run([compiler, "--emit-qbs", "schema.qbs",
                    "configuration.brd"], cwd=root, check=True)
    qbs = (root / "schema.qbs").read_bytes()
    require(qbs[:5] == b"QBS\x00\x01" and qbs[8] == 1 and qbs[9] in (1, 2, 4),
            "unsupported QBS version")
    count, directory = struct.unpack_from(">H2xI", qbs, 28)
    tables = {}
    for i in range(count):
        kind, offset, size = struct.unpack_from(">H2xII", qbs, directory + 12*i)
        tables[kind] = qbs[offset:offset+size]
    pending = {r["record"]: r for r in records.values()}
    width = qbs[9]
    for at in range(0, len(tables[1]), 28 + width):
        record_id, first, length = struct.unpack_from(">IIH", tables[1], at)
        pos = int.from_bytes(tables[1][at+24:at+24+width], "big")
        record = pending.pop(tables[6][pos:].split(b"\0", 1)[0].decode())
        record["record_id"] = record_id
        require(length == len(record["fields"]), "unexpected field count")
        for i, field in enumerate(record["fields"].values()):
            index, offset, presence, size = struct.unpack_from(
                ">H2xI8xH2xI", tables[2], 28*(first+i))
            require(index == i, "unexpected field index")
            field["layout"] = dict(index=index, offset=offset, presence=presence, size=size)
    require(not pending, "missing compiled record")
    return qbs[12:28].hex()


def compare(old, new):
    if old is None:
        return dict(status="initial", changes=[])
    require(old["version"] == 1 and re.fullmatch("[0-9a-f]{32}", old["schema_id"]) and
            old["mapping_id"] == digest(old["records"]),
            "unsupported or damaged baseline")
    changes = []

    def note(area, path, before, after):
        if before != after:
            changes.append(dict(area=area, path=path, before=before, after=after))

    note("binary", ["schema_id"], old["schema_id"], new["schema_id"])
    for key in sorted(old["records"].keys() | new["records"].keys()):
        a, b = old["records"].get(key), new["records"].get(key)
        if a is None or b is None:
            note("record", [key], a, b)
            continue
        for attr, area in [("record", "api"), ("record_id", "binary"), ("route", "semantic")]:
            note(area, [key, attr], a[attr], b[attr])
        for k in sorted(a["fields"].keys() | b["fields"].keys()):
            x, y = a["fields"].get(k), b["fields"].get(k)
            path = [key, "fields", k]
            if x is None or y is None:
                note("field", path, x, y)
                continue
            for attr, area in [("name", "api"), ("type", "binary"), ("layout", "binary")]:
                note(area, path + [attr], x[attr], y[attr])
            for attr in sorted(x["signal"].keys() | y["signal"].keys()):
                note("semantic", path + [attr], x["signal"].get(attr), y["signal"].get(attr))
    require(changes or old["mapping_id"] == new["mapping_id"], "unclassified mapping change")
    return dict(status="review" if changes else "unchanged", changes=changes)


def project_library(spec, libraries):
    from signal_model import select

    refs = spec["bindings"]["csm"]
    require(isinstance(refs, dict) and refs and all(
        ref.count(".") == 1 for ref in refs), "expected CSM Message.Signal bindings")
    views = select(libraries, list(refs))
    require(len(views) == 1, "bind one library message per record")
    qualified, view = next(iter(views.items()))
    message = view["message"]
    signals = message["signals"]
    source = dict(format="csm", path=qualified, library=view["library"],
                  sha256=view["sha256"], requested=view["requested"],
                  provenance=message.get("provenance", {}))
    normalized, extras = [], {}
    for ref, key in refs.items():
        raw = signals[ref.split(".")[1]]
        signal = dict(raw, ref=ref)
        metadata = {k: signal.pop(k) for k in ("ddi", "quality", "when") if k in signal}
        if "when" in metadata:
            condition = metadata["when"]
            switch = dict(signals[condition["key"]], ref=condition["key"])
            attributes = {k: switch.pop(k) for k in ("ddi", "quality") if k in switch}
            dependency = normalize(switch, message["route"]["bytes"])
            dependency.update(attributes)
            metadata["when"] = dict(value=condition["value"], switch=dependency)
        extras[key] = metadata
        normalized.append(signal)
    model = dict(version=1, message=spec["message"], route=message["route"],
                 source=source, signals=normalized)
    record, origin, brd = project(spec, [model], False)
    for key, metadata in extras.items():
        record["fields"][key]["signal"].update(metadata)
    origin["signals"] = signals
    return record, origin, brd


def generate(args, work):
    manifest = read(args.manifest)
    specs = manifest if isinstance(manifest, list) else [manifest]
    require(specs, "empty manifest")
    if args.library:
        from signal_model import compose, load
        loaded = []
        for expected, path in args.library:
            library = load(Path(path))
            require(library["sha256"] == expected, f"{path}: library digest mismatch")
            loaded.append(library)
        libraries = compose(loaded)
    elif args.model:
        models = [read(path) for path in args.model]
    else:
        from dbc_model import read_export
        require(args.proto, "provide --proto pointing to J1939 schema/dbc_model_v1.proto")
        path = args.textproto
        if args.dbc:
            path = work / "input.textproto"
            command = [args.exporter]
            for dbc in args.dbc:
                command.extend(["-in", str(dbc)])
            subprocess.run(command + ["-model_path", str(path)], check=True)
        models = read_export(path, args.proto.resolve())

    root = work.resolve() / "candidate"
    root.mkdir()
    records, provenance, imports, routes = {}, {}, [], set()
    for spec in sorted(specs, key=lambda s: s["record"]):
        key = spec["message"]
        require(isinstance(key, str) and key and key not in records, "duplicate or empty message")
        if args.library:
            record, origin, brd = project_library(spec, libraries)
        else:
            record, origin, brd = project(spec, models, not args.model)
        route = record["route"]
        address = (route["bus"], route["extended"], route["id"])
        require(address not in routes, f"duplicate route {address}")
        routes.add(address)
        filename = record["record"] + ".brd"
        require(filename not in imports, f"duplicate record {filename}")
        imports.append(filename)
        (root / filename).write_bytes(brd.encode())
        records[key], provenance[key] = record, origin
    config = "configuration: signals\nimports:\n" + "".join(f"  - {f}\n" for f in imports)
    (root / "configuration.brd").write_bytes(config.encode())
    schema = compile_layout(root, args.compiler, records)
    mapping = dict(version=1, records=records, schema_id=schema, mapping_id=digest(records))
    previous = read(args.previous) if args.previous else None
    require(not args.previous or isinstance(previous, dict), "invalid baseline")
    report = compare(previous, mapping)
    for name, value in [("mapping", mapping), ("provenance", provenance),
                        ("manifest", specs), ("compatibility", report)]:
        write(root / (name + ".json"), value)
    require(not args.out.exists() and not args.out.is_symlink(), "output already exists")
    root.rename(args.out)
    print(f"{report['status']}: {len(report['changes'])} changes, schema {schema}")
    return 2 if report["changes"] else 0


def executable(value):
    return str(Path(value).resolve()) if "/" in value else value


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: {message}\n")


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--previous", type=Path, help="previously approved mapping.json")
    parser.add_argument("--out", type=Path, required=True, help="new candidate directory")
    parser.add_argument("--compiler", type=executable, default="quarry-schema-compiler")
    parser.add_argument("--exporter", type=executable, default="dbc_compiler")
    parser.add_argument("--proto", type=Path, help="J1939 dbc_model_v1.proto")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--library", nargs=2, action="append", metavar=("SHA256", "PATH"),
                        help="pinned Common Signal Model v1 library, repeatable")
    inputs.add_argument("--model", type=Path, action="append", help="normalized JSON, repeatable")
    inputs.add_argument("--textproto", type=Path, help="J1939 v1 export")
    inputs.add_argument("--dbc", type=Path, action="append", help="DBC input, repeatable")
    args = parser.parse_args()
    try:
        require(not args.out.exists() and not args.out.is_symlink(), "output already exists")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
            return generate(args, Path(tmp))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError,
            struct.error, subprocess.CalledProcessError) as error:
        print(f"signals: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
