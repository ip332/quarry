"""Executable design fixtures for Quarry #136, not a general signal importer."""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE / name).read_text())


def project(model, manifest):
    """Project one resolved little-endian message with disjoint integer signals."""
    if model["version"] != 1 or manifest["version"] != 1:
        raise ValueError("unsupported version")
    if model["message"] != manifest["message"]:
        raise ValueError("wrong message")
    bindings = manifest["bindings"][model["source"]["format"]]
    fields = manifest["fields"]
    keys = [field["key"] for field in fields]
    names = [field["name"] for field in fields]
    if len(set(keys)) != len(keys) or len(set(names)) != len(names):
        raise ValueError("duplicate key or field name")
    if not all(re.fullmatch("[a-z][a-z0-9_]*", name) for name in names):
        raise ValueError("invalid fixture name")
    signals = {}
    occupied = set()
    for signal in sorted(model["signals"], key=lambda item: item["ref"]):
        key = bindings.get(signal["ref"])
        if key is None or key in signals:
            raise ValueError("unmapped or ambiguous signal")
        if set(signal) != {"ref", "start", "width", "order", "signed", "scale", "offset", "unit"}:
            raise ValueError("unsupported signal attributes")
        if signal["order"] != "little" or type(signal["signed"]) is not bool:
            raise ValueError("unsupported encoding")
        for attr in ("scale", "offset"):
            if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", signal[attr]):
                raise ValueError("unsupported conversion")
        start, width = signal["start"], signal["width"]
        if not 1 <= width <= 64 or start < 0 or start + width > 8 * model["route"]["bytes"]:
            raise ValueError("invalid layout")
        bits = set(range(start, start + width))
        if occupied & bits:
            raise ValueError("overlapping signals")
        occupied.update(bits)
        signals[key] = {k: v for k, v in signal.items() if k != "ref"}
    if set(keys) != set(signals):
        raise ValueError("selection changed")
    namespace, record = manifest["record"].rsplit(".", 1)
    lines = [f"namespace: {namespace}", f"record: {record}", "version: 1", "type: data", "fields:"]
    for key, name in zip(keys, names):
        signal = signals[key]
        size = next(n for n in (8, 16, 32, 64) if signal["width"] <= n)
        kind = "int" if signal["signed"] else "uint"
        lines.extend([f"  {name}:", f"    type: {kind}{size}"])
    semantic = {"version": 1, "record": manifest["record"], "message": model["message"],
                "route": model["route"], "fields": fields, "signals": signals}
    canonical = json.dumps(semantic, sort_keys=True, separators=(",", ":")).encode()
    return "\n".join(lines) + "\n", hashlib.sha256(canonical).hexdigest()


def compile_fixture(brd, extra=None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "engine.brd").write_text(brd)
        config = "configuration: fixture\nimports:\n  - engine.brd\n"
        if extra:
            (root / "extra.brd").write_text(extra)
            config += "  - extra.brd\n"
        (root / "root.brd").write_text(config)
        subprocess.run([COMPILER, "--language", "c", "--emit-qbs", "out.qbs",
                        "--qbs-reflective", "root.brd"], cwd=root, check=True)
        report = subprocess.check_output([COMPILER, "--describe", "root.brd"], cwd=root, text=True)
        ids = dict(re.findall(r"^  (0x[0-9a-fA-F]{8}) (\S+)$", report, re.M))
        return (root / "out.qbs").read_bytes(), ids


class DesignTests(unittest.TestCase):
    def setUp(self):
        self.manifest = load("manifest.json")
        self.model = load("dbc.model.json")
        self.brd, self.mapping = project(self.model, self.manifest)

    def test_equivalence(self):
        other = load("arxml.model.json")
        self.assertNotEqual(self.model["source"], other["source"])
        self.assertEqual(self.brd, (HERE / "engine.brd").read_text())
        base = compile_fixture(self.brd)
        self.assertEqual(base[1], {"0x00010001": "vehicle.Engine"})
        for model in (other, self.model):
            model["source"]["path"] = "relocated"
            brd, mapping = project(model, self.manifest)
            self.assertEqual((brd, mapping), (self.brd, self.mapping))
            self.assertEqual(compile_fixture(brd), base)

    def test_semantic_change(self):
        for attr, value in (("unit", "Hz"), ("scale", "0.25")):
            model = load("dbc.model.json")
            model["signals"][0][attr] = value
            brd, mapping = project(model, self.manifest)
            self.assertEqual(brd, self.brd)
            self.assertNotEqual(mapping, self.mapping)

    def test_source_rename(self):
        self.model["signals"][0]["ref"] = "EngineData.NewSpeed"
        with self.assertRaisesRegex(ValueError, "unmapped"):
            project(self.model, self.manifest)
        bindings = self.manifest["bindings"]["dbc"]
        bindings["EngineData.NewSpeed"] = bindings.pop("EngineData.RPM")
        self.assertEqual(project(self.model, self.manifest), (self.brd, self.mapping))

    def test_field_rename(self):
        self.manifest["fields"][0]["name"] = "rpm_raw"
        brd, mapping = project(self.model, self.manifest)
        before, after = compile_fixture(self.brd), compile_fixture(brd)
        self.assertEqual(before[0][12:28], after[0][12:28])  # QBS v1 schema_id
        self.assertNotEqual(before[0], after[0])  # Reflective names differ
        self.assertNotEqual(mapping, self.mapping)

    def test_collision(self):
        self.manifest["fields"][1]["name"] = "speed_raw"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            project(self.model, self.manifest)
        self.manifest["fields"][1]["name"] = "speed_raw_2"
        compile_fixture(project(self.model, self.manifest)[0])

    def test_ambiguous(self):
        self.manifest["bindings"]["dbc"]["EngineData.Torque"] = "speed"
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            project(self.model, self.manifest)

    def test_unsupported(self):
        self.model["signals"][0]["scale"] = "lookup(x)"
        with self.assertRaisesRegex(ValueError, "unsupported conversion"):
            project(self.model, self.manifest)

    def test_removal(self):
        self.model["signals"].pop(0)
        with self.assertRaisesRegex(ValueError, "selection changed"):
            project(self.model, self.manifest)

    def test_append(self):
        self.manifest["fields"].append({"key": "load", "name": "load_raw"})
        self.manifest["bindings"]["dbc"]["EngineData.Load"] = "load"
        self.model["signals"].insert(0, dict(self.model["signals"][0], ref="EngineData.Load",
                                             start=28, width=4))
        brd, _ = project(self.model, self.manifest)
        self.assertTrue(brd.startswith(self.brd))
        before, after = compile_fixture(self.brd), compile_fixture(brd)
        self.assertEqual(before[1], after[1])
        self.assertNotEqual(before[0][12:28], after[0][12:28])

    def test_record_renumbering(self):
        extra = self.brd.replace("record: Engine", "record: Brakes")
        _, ids = compile_fixture(self.brd, extra)
        self.assertEqual(ids, {"0x00010001": "vehicle.Brakes", "0x00010002": "vehicle.Engine"})


if __name__ == "__main__":
    COMPILER = str(Path(sys.argv.pop(1)).resolve())
    unittest.main()
