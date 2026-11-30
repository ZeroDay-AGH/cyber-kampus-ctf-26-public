#!/usr/bin/env python3
"""Generuje golden vectors protokolu LTCP/1 dla AERO-02.

Wyjscie:
  dev/golden-vectors/golden_vectors.json  — wektory dla testow Python
  dev/golden-vectors/golden_vectors.h    — wektory dla natywnych testow C

Wektory sa budowane wprost ze specyfikacji LTCP/1 (CRC-32/ISO-HDLC).
Ten generator NIE importuje kodu testowanego (groundstation, firmware):
golden vectors sa neutralnym punktem odniesienia.

Uzycie: python3 src/tools/generate_golden_vectors.py
"""
import json
import os
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
GV_DIR = os.path.normpath(os.path.join(HERE, "..", "..", "dev", "golden-vectors"))

LTCP_REQUEST = 0x01
LTCP_RESPONSE = 0x02


def crc32(data):
    return zlib.crc32(data) & 0xFFFFFFFF


def build_frame(frame_type, sequence, command_id, payload):
    body = (bytes([0x01, frame_type])
            + struct.pack("<H", sequence)
            + struct.pack("<I", command_id)
            + struct.pack("<H", len(payload))
            + payload)
    return b"\x4c\x54" + body + struct.pack("<I", crc32(body))


# expect: "accept" -> 1, "silent_drop" -> 0, "garbage_then_ping" -> 2,
#         "resync_after_bad_crc" -> 3
EXPECT_C = {"accept": 1, "silent_drop": 0,
            "garbage_then_ping": 2, "resync_after_bad_crc": 3}

VECTORS = []


def add(name, frame_type, sequence, command_id, payload,
         frame=None, expect="accept"):
    if frame is None:
        frame = build_frame(frame_type, sequence, command_id, payload)
    VECTORS.append({
        "name": name,
        "frame_type": frame_type,
        "sequence": sequence,
        "command_id": command_id,
        "payload_hex": payload.hex(),
        "frame_hex": frame.hex(),
        "expect": expect,
    })


def c_bytes(name, data):
    lines = []
    per = 16
    for off in range(0, len(data), per):
        chunk = data[off:off + per]
        lines.append("    " + ", ".join("0x%02x" % b for b in chunk) + ",")
    body = "\n".join(lines)
    return "static const uint8_t %s[%d] = {\n%s\n};\n" % (name, len(data), body)


def main():
    ping_frame = build_frame(LTCP_REQUEST, 1, 1, b"")

    bad_crc = bytearray(build_frame(LTCP_REQUEST, 2, 1, b""))
    bad_crc[-1] ^= 0xFF  # uszkodzony ostatni bajt CRC

    # naglowek z polem dlugosci 257 (> 256) — parser musi odrzucic
    oversize = (bytes([0x4C, 0x54, 0x01, LTCP_REQUEST])
                + struct.pack("<H", 3)
                + struct.pack("<I", 1)
                + struct.pack("<H", 257))

    add("ping_request", LTCP_REQUEST, 1, 1, b"")
    add("get_info_request", LTCP_REQUEST, 2, 2, b"")
    add("get_telemetry_request", LTCP_REQUEST, 3, 3, b"")
    add("session_open_request", LTCP_REQUEST, 4, 4, b"")
    add("session_status_request", LTCP_REQUEST, 5, 5, b"")
    add("session_close_request", LTCP_REQUEST, 6, 6, b"")
    add("auth_begin_request", LTCP_REQUEST, 7, 7, b"\x02")
    add("auth_confirm_request", LTCP_REQUEST, 8, 8, b"\xde\xad\xbe\xef")
    add("session_suspend_request", LTCP_REQUEST, 9, 9, b"")
    add("session_resume_request", LTCP_REQUEST, 10, 10, struct.pack("<I", 1))
    add("archive_export_request", LTCP_REQUEST, 11, 11, b"")
    add("response_ping", LTCP_RESPONSE, 12, 1, b"\x00PONG")
    add("response_get_info", LTCP_RESPONSE, 13, 2, b"\x00AERO-RELAY-02 2.0.0")
    add("response_session_open_ok", LTCP_RESPONSE, 14, 4,
        b"\x00\x01\x00\x00\x00\x01")
    add("response_session_status_active", LTCP_RESPONSE, 15, 5,
        b"\x00\x01\x01\x00\x00\x00\x02\x01\x00")
    add("response_auth_confirm_reject", LTCP_RESPONSE, 16, 8,
        b"\x03GROUND SEGMENT COUNTERSIGN REQUIRED")
    add("response_archive_forbidden", LTCP_RESPONSE, 17, 11, b"\x05")
    add("max_payload_request", LTCP_REQUEST, 18, 1, bytes(range(256)))
    add("bad_crc_ping_request", LTCP_REQUEST, 19, 1, b"",
        frame=bytes(bad_crc), expect="silent_drop")
    add("oversize_len_request", LTCP_REQUEST, 20, 1, b"",
        frame=oversize, expect="silent_drop")
    add("garbage_then_ping", LTCP_REQUEST, 1, 1, b"",
        frame=b"\x12\x34\x56" + ping_frame, expect="garbage_then_ping")
    add("resync_after_bad_crc", LTCP_REQUEST, 1, 1, b"",
        frame=bytes(bad_crc) + ping_frame, expect="resync_after_bad_crc")

    os.makedirs(GV_DIR, exist_ok=True)

    json_path = os.path.join(GV_DIR, "golden_vectors.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(VECTORS, fh, indent=2)
        fh.write("\n")
    print("zapisano:", json_path)

    hdr_path = os.path.join(GV_DIR, "golden_vectors.h")
    parts = [
        "/* Golden vectors LTCP/1 — WYGENEROWANE AUTOMATYCZNIE. NIE EDYTOWAC.",
        " * Generator: src/tools/generate_golden_vectors.py",
        " */",
        "#ifndef AERO_GOLDEN_VECTORS_H",
        "#define AERO_GOLDEN_VECTORS_H",
        "",
        "#include <stdint.h>",
        "#include <stddef.h>",
        "",
        "typedef struct {",
        "    const char *name;",
        "    uint16_t frame_type;",
        "    uint16_t sequence;",
        "    uint32_t command_id;",
        "    const uint8_t *payload;",
        "    uint16_t payload_len;",
        "    const uint8_t *frame;",
        "    uint16_t frame_len;",
        "    int expect;",
        "} golden_vector_t;",
        "",
    ]
    entries = []
    for v in VECTORS:
        pay_name = "gv_payload_%s" % v["name"]
        frm_name = "gv_frame_%s" % v["name"]
        parts.append(c_bytes(pay_name, bytes.fromhex(v["payload_hex"])))
        parts.append(c_bytes(frm_name, bytes.fromhex(v["frame_hex"])))
        entries.append('    { "%s", %d, %d, 0x%08xu, %s, %du, %s, %du, %d },'
                       % (v["name"], v["frame_type"], v["sequence"],
                          v["command_id"], pay_name,
                          len(v["payload_hex"]) // 2, frm_name,
                          len(v["frame_hex"]) // 2, EXPECT_C[v["expect"]]))
    parts.append("static const golden_vector_t golden_vectors[] = {")
    parts.extend(entries)
    parts.append("};")
    parts.append("")
    parts.append("#define GOLDEN_VECTOR_COUNT %du" % len(VECTORS))
    parts.append("")
    parts.append("#endif /* AERO_GOLDEN_VECTORS_H */")
    with open(hdr_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts) + "\n")
    print("zapisano:", hdr_path)


if __name__ == "__main__":
    main()
