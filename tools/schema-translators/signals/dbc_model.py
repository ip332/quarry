"""Adapter for ip332/j1939's frozen v1 textproto. DBC parsing stays upstream."""

from pathlib import Path
import subprocess
import tempfile


def read_export(path, proto):
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory, text_format

    with tempfile.TemporaryDirectory() as tmp:
        descriptor = Path(tmp) / "model.pb"
        subprocess.run(["protoc", "-I", str(proto.parent),
                        f"--descriptor_set_out={descriptor}", str(proto)], check=True)
        files = descriptor_pb2.FileDescriptorSet.FromString(descriptor.read_bytes())
    pool = descriptor_pool.DescriptorPool()
    for file in files.file:
        pool.Add(file)
    desc = pool.FindMessageTypeByName("j1939.dbc.model.v1.Model")
    if hasattr(message_factory, "GetMessageClass"):
        cls = message_factory.GetMessageClass(desc)
    else:
        cls = message_factory.MessageFactory(pool).GetPrototype(desc)
    try:
        model = text_format.Parse(path.read_text(encoding="utf-8"), cls())
    except text_format.ParseError as error:
        raise ValueError(str(error)) from error
    if not model.IsInitialized() or (model.format, model.version) != ("j1939.dbc-model", 1):
        raise ValueError("incomplete or unsupported J1939 model")
    sources = {s.name: s for s in model.sources}
    if len(sources) != len(model.sources):
        raise ValueError("duplicate DBC source")
    result = []
    for m in model.messages:
        src = sources[m.source]
        if m.dbc_id != m.can_id | (0x80000000 if m.extended else 0):
            raise ValueError(f"{m.name}: inconsistent CAN identifier")
        source = dict(format="dbc", path=m.source, line=m.line, fnv1a64=src.fnv1a64,
                      byte_length=src.byte_length, transmitter=m.transmitter)
        if src.HasField("dbc_version"):
            source["version"] = src.dbc_version
        for key in ("spn", "pgn", "source_address", "j1939_default"):
            if m.HasField(key):
                source[key] = getattr(m, key)
        signals = []
        for s in m.signals:
            if s.source != m.source:
                raise ValueError(f"{m.name}.{s.name}: inconsistent source")
            item = dict(ref=m.name + "." + s.name, start=s.start_bit, width=s.width,
                        order="little" if s.byte_order == 0 else "motorola",
                        signed=s.is_signed, scale=s.scale, offset=s.offset, unit=s.unit,
                        minimum=s.minimum, maximum=s.maximum,
                        provenance=dict(line=s.line, receivers=sorted(s.receivers)))
            if s.HasField("spn"):
                item["spn"] = s.spn
            if s.HasField("multiplex"):
                item["multiplex"] = True
            if s.enums:
                item["enums"] = sorted([[e.raw, e.label] for e in s.enums])
            signals.append(item)
        result.append(dict(version=1, message=m.name, source=source, signals=signals,
                           route=dict(extended=m.extended, id=m.can_id, bytes=m.dlc)))
    return result
