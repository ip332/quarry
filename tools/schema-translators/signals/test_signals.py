"""Exercise the public CLI, generated artifacts and review exit codes."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
COMPILER = os.environ.get("QUARRY_COMPILER", "quarry-schema-compiler")
EXPORTER = os.environ.get("DBC_COMPILER")
PROTO = os.environ.get("DBC_PROTO")


def load(path):
    return json.loads(path.read_text())


class SignalsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.spec = load(HERE / "selection.json")
        self.model = load(HERE / "arxml.model.json")

    def run_tool(self, name, status=0, previous=None, inputs=None, specs=None):
        output = self.tmp / name
        manifest = self.tmp / "input.json"
        manifest.write_text(json.dumps(specs or self.spec))
        args = [sys.executable, "-B", str(HERE / "signals.py"), "--compiler", COMPILER,
                "--manifest", str(manifest), "--out", str(output)]
        if previous:
            args += ["--previous", str(previous / "mapping.json")]
        if inputs is None:
            model = self.tmp / "model.json"
            model.write_text(json.dumps(self.model))
            inputs = ["--model", str(model)]
        proc = subprocess.run(args + inputs, capture_output=True, text=True)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if status == 1:
            self.assertTrue(proc.stderr)
        return output

    def test_order_decimal_and_provenance(self):
        base = self.run_tool("base")
        self.model["signals"].reverse()
        self.model["signals"][0]["scale"] = "125e-3"
        self.model["source"]["path"] = "new.arxml"
        candidate = self.run_tool("next", previous=base, specs=load(base / "manifest.json"))
        for path in ("schema.qbs", "mapping.json", "configuration.brd", "vehicle.Engine.brd"):
            self.assertEqual((base / path).read_bytes(), (candidate / path).read_bytes())
        self.assertNotEqual(load(base / "provenance.json"), load(candidate / "provenance.json"))
        self.assertEqual(load(candidate / "compatibility.json")["status"], "unchanged")

    def test_semantic(self):
        base = self.run_tool("base")
        for attr, value in (("scale", "0.25"), ("unit", "Hz"), ("signed", False)):
            self.model = load(HERE / "arxml.model.json")
            self.model["signals"][0][attr] = value
            out = self.run_tool(attr, 2, base)
            changes = load(out / "compatibility.json")["changes"]
            self.assertIn(("semantic", attr), [(x["area"], x["path"][-1]) for x in changes])
            if attr != "signed":
                self.assertEqual((base / "schema.qbs").read_bytes(), (out / "schema.qbs").read_bytes())

    def test_field_api_and_reorder(self):
        base = self.run_tool("base")
        self.spec["fields"][0]["name"] = "rpm_raw"
        out = self.run_tool("rename", 2, base)
        self.assertEqual([x["area"] for x in load(out / "compatibility.json")["changes"]], ["api"])
        self.spec["fields"].reverse()
        out = self.run_tool("reorder", 2, base)
        changes = load(out / "compatibility.json")["changes"]
        self.assertTrue(any(x["path"][-1] == "layout" for x in changes))

    def test_field_removal_and_addition(self):
        base = self.run_tool("base")
        self.spec["fields"].pop()
        for bindings in self.spec["bindings"].values():
            bindings.pop(next(ref for ref in bindings if bindings[ref] == "torque"))
        out = self.run_tool("remove", 2, base)
        self.spec = load(HERE / "selection.json")
        added = self.run_tool("add", 2, out)
        for path, missing in ((out, "after"), (added, "before")):
            changes = load(path / "compatibility.json")["changes"]
            self.assertTrue(any(c["area"] == "field" and c[missing] is None for c in changes))

    def test_record_renumbering(self):
        base = self.run_tool("base")
        extra = dict(self.spec, record="vehicle.Brakes", message="brakes")
        other = copy.deepcopy(self.model)
        other["message"] = "brakes"
        other["route"]["id"] += 1
        (self.tmp / "brakes.json").write_text(json.dumps(other))
        out = self.run_tool("two", 2, base, ["--model", str(self.tmp / "brakes.json"),
                                            "--model", str(self.tmp / "model.json")],
                            [self.spec, extra])
        changes = load(out / "compatibility.json")["changes"]
        self.assertIn(dict(area="binary", path=["engine", "record_id"],
                           before=65537, after=65538), changes)

    def test_invalid_inputs(self):
        for attr, value in (("scale", "NaN"), ("multiplex", True), ("width", 70),
                            ("start", 0), ("signed", 1), ("order", "unspecified")):
            self.model = load(HERE / "arxml.model.json")
            self.model["signals"][0][attr] = value
            self.assertFalse(self.run_tool(attr, 1).exists())
        self.model = load(HERE / "arxml.model.json")
        self.spec["fields"][1]["name"] = "speed_raw"
        self.assertFalse(self.run_tool("collision", 1).exists())

    def test_no_overwrite_or_corrupt_history(self):
        base = self.run_tool("base")
        self.run_tool("base", 1)
        mapping = load(base / "mapping.json")
        mapping["records"].clear()
        (base / "mapping.json").write_text(json.dumps(mapping))
        self.assertFalse(self.run_tool("candidate", 1, base).exists())

    @unittest.skipUnless(EXPORTER and PROTO, "set DBC_COMPILER and DBC_PROTO")
    def test_real_export_and_equivalent_model(self):
        dbc = str(HERE / "engine.dbc")
        base = self.run_tool("dbc", inputs=["--dbc", dbc, "--exporter", EXPORTER, "--proto", PROTO])
        self.run_tool("equivalent", previous=base)
        text = str(self.tmp / "export.textproto")
        subprocess.run([EXPORTER, "-in", dbc, "-model_path", text], check=True)
        self.run_tool("export", previous=base, inputs=["--textproto", text, "--proto", PROTO])

    @unittest.skipUnless(EXPORTER and PROTO, "set DBC_COMPILER and DBC_PROTO")
    def test_motorola_and_enum(self):
        path = self.tmp / "motorola.dbc"
        path.write_text((HERE / "engine.dbc").read_text().replace("16|12@1-", "23|12@0-")
                        + '\nVAL_ 291 RPM 0 "Stopped" 65535 "Unknown" ;\n')
        out = self.run_tool("motorola", inputs=["--dbc", str(path), "--exporter", EXPORTER,
                                                "--proto", PROTO])
        fields = load(out / "mapping.json")["records"]["engine"]["fields"]
        self.assertEqual(fields["torque"]["signal"]["bits"], [28, 29, 30, 31, *range(16, 24)])
        self.assertEqual(fields["speed"]["signal"]["enums"], [[0, "Stopped"], [65535, "Unknown"]])


if __name__ == "__main__":
    unittest.main()
