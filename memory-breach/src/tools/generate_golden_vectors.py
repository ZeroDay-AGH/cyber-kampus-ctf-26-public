#!/usr/bin/env python3
"""Generuje golden vectors protokolu LTCP/1 dla AERO-03.

Wyjscie:
  dev/golden-vectors/golden_vectors.json  — wektory dla testow Python
  dev/golden-vectors/golden_vectors.h    — wektory dla natywnych testow C

Wektory sa budowane wprost ze specyfikacji LTCP/1 (CRC-32/ISO-HDLC).
Ten generator NIE importuje kodu testowanego (groundstation, firmware):
golden vectors sa neutralnym punktem odniesienia.

Pole "device" opisuje oczekiwane zachowanie FIRMWARE dla ramki request
wyslanej do SWIEZEJ instancji (liczniki: rx=1, tx=0, err=0, profiles=0):
  response_hex — pelna ramka odpowiedzi (wariant z clampingiem oraz —
                 gdy vuln=="exact" — takze wariant podatny),
  vuln         — zachowanie wariantu podatnego (po usunieciu checku):
                 "exact" → odpowiedz == response_hex,
                 "hijack_or_silence" → brak odpowiedzi OK, zywe QEMU
                     (payload nadpisuje LR smieciami),
                 "indeterminate_alive" → moze byc odpowiedz albo nie,
                     zywe QEMU (czesciowe nadpisanie locals, bez LR),
                 "silence" → brak odpowiedzi (parser drop).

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

CMD_PING = 1
CMD_SYSTEM_STATUS = 2
CMD_READ_CONFIGURATION = 3
CMD_UPLOAD_MISSION_PROFILE = 4
CMD_SCUTTLE = 5

# deterministyczne wartosci telemetryczne (zgodne z firmware/config.h)
SYS_MODE_NOMINAL = 0x02
SYS_POWER_PCT = 88
SYS_TEMP_C = 21

CONFIG_BLOB = (b"AERO-CORE-03 OBC|FW 1.3.7|ORBIT LEO 547KM 97.6DEG"
               b"|PERIOD 95.6MIN|ADCS 3-AXIS RW+MAG|COMMS UHF 437.5MHZ"
               b"|LINK LTCP/1 115200 8N1")

SCUTTLE_TEXT = b"ED25519 GROUND SEGMENT AUTH REQUIRED"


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
        frame=None, expect="accept", response_hex=None, vuln="exact"):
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
        "device": {
            "response_hex": response_hex,
            "vuln": vuln,
        },
    })


def resp(sequence, command_id, payload):
    return build_frame(LTCP_RESPONSE, sequence, command_id, payload)


def c_bytes(name, data):
    lines = []
    per = 16
    for off in range(0, len(data), per):
        chunk = data[off:off + per]
        lines.append("    " + ", ".join("0x%02x" % b for b in chunk) + ",")
    body = "\n".join(lines)
    return "static const uint8_t %s[%d] = {\n%s\n};\n" % (name, len(data), body)


def system_status_payload(rx, tx, err, profiles):
    return (b"\x00" + bytes([SYS_MODE_NOMINAL])
            + struct.pack("<H", SYS_POWER_PCT)
            + struct.pack("<h", SYS_TEMP_C)
            + struct.pack("<I", rx) + struct.pack("<I", tx)
            + struct.pack("<I", err) + struct.pack("<I", profiles))


def main():
    ping_frame = build_frame(LTCP_REQUEST, 1, CMD_PING, b"")

    bad_crc = bytearray(build_frame(LTCP_REQUEST, 2, CMD_PING, b""))
    bad_crc[-1] ^= 0xFF  # uszkodzony ostatni bajt CRC

    # naglowek z polem dlugosci 257 (> 256) — parser musi odrzucic
    oversize = (bytes([0x4C, 0x54, 0x01, LTCP_REQUEST])
                + struct.pack("<H", 3)
                + struct.pack("<I", CMD_PING)
                + struct.pack("<H", 257))

    # scuttle: nonce 16 B + podpis 64 B
    scuttle_ok = bytes(range(16)) + bytes([0xA0 + (i % 16) for i in range(64)])

    # fresh device: rx=1 (ta ramka), tx=0, err=0, profiles=0
    status_payload = system_status_payload(1, 0, 0, 0)

    add("ping_request", LTCP_REQUEST, 1, CMD_PING, b"",
        response_hex=resp(1, CMD_PING, b"\x00PONG").hex())
    add("status_request", LTCP_REQUEST, 2, CMD_SYSTEM_STATUS, b"",
        response_hex=resp(2, CMD_SYSTEM_STATUS, status_payload).hex())
    add("config_request", LTCP_REQUEST, 3, CMD_READ_CONFIGURATION, b"",
        response_hex=resp(3, CMD_READ_CONFIGURATION,
                          b"\x00" + struct.pack("<H", len(CONFIG_BLOB))
                          + CONFIG_BLOB).hex())
    add("ping_with_payload", LTCP_REQUEST, 4, CMD_PING, b"\x01\x02",
        response_hex=resp(4, CMD_PING, b"\x02").hex())
    add("unknown_command", LTCP_REQUEST, 5, 0x00000099, b"",
        response_hex=resp(5, 0x00000099, b"\x01").hex())

    # upload: graniczne dlugosci profilu
    for seq, n in ((6, 0), (7, 1), (8, 32), (9, 64)):
        payload = bytes([0x41 + (i % 26) for i in range(n)])
        add("upload_%d" % n, LTCP_REQUEST, seq, CMD_UPLOAD_MISSION_PROFILE,
            payload,
            response_hex=resp(seq, CMD_UPLOAD_MISSION_PROFILE,
                              b"\x00" + struct.pack("<I", n)).hex())
    # upload N > 64: wariant z clampingiem -> 0x02; wariant podatny ->
    # nadpisanie stosu (odpowiedz tylko, gdy wykonanie nie zostalo przejete)
    for seq, n, vuln in ((10, 65, "indeterminate_alive"),
                         (11, 256, "hijack_or_silence")):
        payload = b"A" * n
        add("upload_%d" % n, LTCP_REQUEST, seq, CMD_UPLOAD_MISSION_PROFILE,
            payload,
            response_hex=resp(seq, CMD_UPLOAD_MISSION_PROFILE, b"\x02").hex(),
            vuln=vuln)

    add("scuttle_valid_format", LTCP_REQUEST, 12, CMD_SCUTTLE, scuttle_ok,
        response_hex=resp(12, CMD_SCUTTLE,
                          b"\x05" + SCUTTLE_TEXT).hex())
    add("scuttle_bad_length", LTCP_REQUEST, 13, CMD_SCUTTLE, b"\x00" * 16,
        response_hex=resp(13, CMD_SCUTTLE, b"\x02").hex())

    add("max_payload_ping", LTCP_REQUEST, 14, CMD_PING, bytes(range(256)),
        response_hex=resp(14, CMD_PING, b"\x02").hex())
    add("bad_crc_ping_request", LTCP_REQUEST, 15, CMD_PING, b"",
        frame=bytes(bad_crc), expect="silent_drop", vuln="silence")
    add("oversize_len_request", LTCP_REQUEST, 16, CMD_PING, b"",
        frame=oversize, expect="silent_drop", vuln="silence")
    add("garbage_then_ping", LTCP_REQUEST, 1, CMD_PING, b"",
        frame=b"\x12\x34\x56" + ping_frame, expect="garbage_then_ping",
        response_hex=resp(1, CMD_PING, b"\x00PONG").hex())
    add("resync_after_bad_crc", LTCP_REQUEST, 1, CMD_PING, b"",
        frame=bytes(bad_crc) + ping_frame, expect="resync_after_bad_crc",
        response_hex=resp(1, CMD_PING, b"\x00PONG").hex())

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
        "    /* payload oczekiwanej odpowiedzi urzadzenia (bez ramki LTCP);",
        "     * NULL gdy urzadzenie milczy */",
        "    const uint8_t *response;",
        "    uint16_t response_len;",
        "    /* zachowanie wariantu podatnego: 0=exact, 1=hijack_or_silence,",
        "     * 2=indeterminate_alive, 3=silence */",
        "    int vuln;",
        "} golden_vector_t;",
        "",
    ]
    entries = []
    for v in VECTORS:
        pay_name = "gv_payload_%s" % v["name"]
        frm_name = "gv_frame_%s" % v["name"]
        parts.append(c_bytes(pay_name, bytes.fromhex(v["payload_hex"])))
        parts.append(c_bytes(frm_name, bytes.fromhex(v["frame_hex"])))
        resp_hex = (v.get("device") or {}).get("response_hex")
        if resp_hex:
            resp_frame = bytes.fromhex(resp_hex)
            n = struct.unpack("<H", resp_frame[10:12])[0]
            resp_payload = resp_frame[12:12 + n]
            rsp_name = "gv_resp_%s" % v["name"]
            parts.append(c_bytes(rsp_name, resp_payload))
            resp_field = rsp_name
            resp_len = len(resp_payload)
        else:
            resp_field = "NULL"
            resp_len = 0
        VULN_C = {"exact": 0, "hijack_or_silence": 1,
                  "indeterminate_alive": 2, "silence": 3}
        entries.append('    { "%s", %d, %d, 0x%08xu, %s, %du, %s, %du, %d, %s, %du, %d },'
                       % (v["name"], v["frame_type"], v["sequence"],
                          v["command_id"], pay_name,
                          len(v["payload_hex"]) // 2, frm_name,
                          len(v["frame_hex"]) // 2, EXPECT_C[v["expect"]],
                          resp_field, resp_len,
                          VULN_C[(v.get("device") or {}).get("vuln", "exact")]))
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
