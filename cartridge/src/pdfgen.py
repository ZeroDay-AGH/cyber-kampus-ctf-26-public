"""Hand-rolled PDF writer for cartridge.pdf.

Revision 0 = devkit build (commented engine, plain opcode table, dev ROM, no room 3).
Revision 1 = incremental update that replaces the engine, the ROM field and the page art.
The replaced objects of revision 1 live in a compressed object stream; both revisions use
cross-reference streams.
"""
import binascii
import struct
import zlib

import engine

PAGE_W, PAGE_H = 560, 400


class Name(str):
    pass


class Ref:
    def __init__(self, n):
        self.n = n


class HexStr(bytes):
    pass


class Stream:
    def __init__(self, d, data, compress=True):
        self.d = dict(d)
        if compress:
            data = zlib.compress(data, 9)
            self.d["Filter"] = Name("FlateDecode")
        self.data = data
        self.d["Length"] = len(data)


def esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\r", "\\r").replace("\n", "\\n")


def ser(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Name):
        return "/" + v
    if isinstance(v, Ref):
        return f"{v.n} 0 R"
    if isinstance(v, HexStr):
        return "<" + binascii.hexlify(v).decode() + ">"
    if isinstance(v, str):
        return "(" + esc(v) + ")"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return ("%.3f" % v).rstrip("0").rstrip(".")
    if isinstance(v, (list, tuple)):
        return "[" + " ".join(ser(x) for x in v) + "]"
    if isinstance(v, dict):
        return "<<" + "".join(f"/{k} {ser(x)}" for k, x in v.items()) + ">>"
    if v is None:
        return "null"
    raise TypeError(type(v))


def N(s):
    return Name(s)


# ------------------------------------------------------------------ layout
# Landscape handheld: screen on the left, logo + D-pad + buttons on the right.
OBJ = dict(catalog=1, pages=2, page=3, acroform=4, jsnames=5, jsaction=6, openaction=7,
           content=8, cour=9, helv=10, helvb=11, info=12, rom=13, kbd=14, devjs=15,
           zadb=19)
STAT_FIRST = 16          # s0..s2 -> 16..18
BTN_FIRST = 40           # transparent push-button widgets over the drawn buttons
MAP_FIRST = 100          # map layer fields m<k>_<r> -> 100..

CELL = 15                # map cell size (pt), 24 x 13 cells
MAP_X, MAP_TOP = 29, 347
STAT_RECTS = [(354, 14), (131, 14), (116, 14)]   # (y, height) of s0, s1, s2

# map layers, bottom to top: (name, ZapfDingbats glyph colour)
LAYERS = [
    ("floor", "0.12 0.145 0.21"),
    ("wall", "0.34 0.385 0.5"),
    ("target", "0.21 0.78 0.75"),
    ("crate", "0.93 0.6 0.18"),
    ("green", "0.27 0.84 0.49"),
    ("red", "0.95 0.3 0.26"),
    ("gold", "1 0.8 0.22"),
]

BG = "0.055 0.063 0.082"
BODY = "0.105 0.118 0.153"
BEZEL = "0.17 0.19 0.24"
GLASS = "0.035 0.047 0.07"
PORT = "0.07 0.08 0.105"
DIM = "0.45 0.49 0.58"


def rrect(x, y, w, h, r):
    k = 0.5523 * r
    f = lambda v: ("%.2f" % v).rstrip("0").rstrip(".")
    pts = [(x + r, y, "m"), (x + w - r, y, "l"),
           (x + w - r + k, y, x + w, y + r - k, x + w, y + r, "c"),
           (x + w, y + h - r, "l"),
           (x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h, "c"),
           (x + r, y + h, "l"),
           (x + r - k, y + h, x, y + h - r + k, x, y + h - r, "c"),
           (x, y + r, "l"),
           (x, y + r - k, x + r - k, y, x + r, y, "c")]
    return " ".join(" ".join(f(v) for v in p[:-1]) + " " + p[-1] for p in pts) + " h"


def circle(cx, cy, r):
    return rrect(cx - r, cy - r, 2 * r, 2 * r, r)


def text(font, size, color, x, y, s):
    return f"BT /{font} {size} Tf {color} rg {x} {y} Td ({esc(s)}) Tj ET"


def text_field(name, rect, da, value, flags=1, extra=None):
    d = {"Type": N("Annot"), "Subtype": N("Widget"), "FT": N("Tx"), "T": name,
         "Rect": rect, "F": 4, "Ff": flags, "DA": da, "V": value, "Q": 0,
         "BS": {"W": 0}, "MK": {}, "P": Ref(OBJ["page"])}
    if extra:
        d.update(extra)
    return d


ARROWS = {"w": "15 22 m 8 10 l 22 10 l h", "s": "15 8 m 8 20 l 22 20 l h",
          "a": "8 15 m 20 8 l 20 22 l h", "d": "22 15 m 10 8 l 10 22 l h"}


def dpad_draw(key):
    bg, fg = "0.25 0.28 0.35", "0.82 0.85 0.92"
    c = (f"q {bg} rg {rrect(0, 0, 30, 30, 4)} f Q "
         f"q 0.36 0.4 0.49 RG 0.8 w {rrect(0.4, 0.4, 29.2, 29.2, 4)} S Q "
         f"q {fg} rg {ARROWS[key]} f Q")
    return c


def pill_draw(label, hint, w, h, bg, fg):
    tw = 0.62 * 10 * len(label)
    c = (f"q {bg} rg {rrect(0, 0, w, h, h / 2)} f Q "
         f"{text('HB', 10, fg, round((w - tw) / 2 - 6, 1), round(h / 2 - 3.5, 1), label)} "
         f"q {fg} rg {circle(w - 15, h / 2, 7)} f Q "
         f"{text('HB', 8, bg, round(w - 17.7, 1), round(h / 2 - 2.8, 1), hint)}")
    return c


BUTTONS = [  # name, key, rect, kind
    ("bW", "w", [463, 279, 493, 309], "dpad"),
    ("bA", "a", [431, 247, 461, 277], "dpad"),
    ("bS", "s", [463, 215, 493, 245], "dpad"),
    ("bD", "d", [495, 247, 525, 277], "dpad"),
    ("bZ", "z", [422, 158, 534, 186], ("OPEN CHEST", "Z", "0.96 0.72 0.2", "0.16 0.11 0.02")),
    ("bR", "r", [422, 120, 534, 146], ("RESTART", "R", "0.3 0.33 0.41", "0.9 0.92 0.96")),
]

SPLASH = ["C A R T - 8   insert cartridge", "this cartridge needs PDF JavaScript",
          "open it in Chrome / Chromium"]


def page_content(dev):
    t = [f"q {BG} rg 0 0 {PAGE_W} {PAGE_H} re f Q",
         f"q {BODY} rg {rrect(8, 8, 544, 384, 18)} f Q",
         f"q 0.2 0.22 0.28 RG 1 w {rrect(8.5, 8.5, 543, 383, 18)} S Q",
         f"q {BEZEL} rg {rrect(18, 52, 382, 332, 10)} f Q",
         f"q {GLASS} rg {rrect(26, 60, 366, 316, 6)} f Q",
         f"q 0.13 0.42 0.25 RG 0.5 w {rrect(26.5, 60.5, 365, 315, 6)} S Q",
         "q 0.12 0.14 0.2 RG 0.6 w 34 350 m 384 350 l S 34 149 m 384 149 l S Q"]
    # legend
    x = 40
    for glyph, col, label in (("l", LAYERS[5][1], "you"), ("q", LAYERS[3][1], "crate"),
                              ("u", LAYERS[2][1], "drop zone"), ("q", LAYERS[4][1], "stowed"),
                              ("8", LAYERS[5][1], "locked"), ("4", LAYERS[4][1], "exit"),
                              ("H", LAYERS[6][1], "reward chest")):
        if dev and glyph == "H":    # the devkit ROM has no chests
            continue
        t.append(text("Z", 10, col, x, 94, glyph))
        t.append(text("H", 7.5, DIM, x + 13, 95, label))
        x += 24 + 4.1 * len(label)
    if not dev:   # the devkit ROM has no chests
        t.append(text("H", 7, "0.36 0.4 0.48", 40, 74,
                      "clear a level, then Z opens its chest   \xb7   FlagToken drop rate 0.001%   \xb7   not in your first 100"))
    # right panel
    t.append(text("HB", 26, "0.93 0.25 0.24", 418, 346, "CART-8"))
    t.append(f"q 0.27 0.84 0.49 rg {circle(536, 366, 3.2)} f Q")
    sub, col = (("DEVKIT 0.9  -  NOT FOR RELEASE", "0.95 0.6 0.2") if dev
                else ("SKELD ENTERTAINMENT SYSTEM", DIM))
    t.append(text("H", 6.2, col, 419, 334, sub))
    t.append(f"q 0.075 0.085 0.11 rg {rrect(429, 245, 98, 34, 7)} f {rrect(461, 213, 34, 98, 7)} f Q")
    t.append(f"q 0.2 0.22 0.28 rg {circle(478, 262, 6)} f Q")
    # buttons are drawn here; the clickable widgets on top are transparent, because
    # PDFium regenerates push-button appearances when NeedAppearances is set
    for _, key, rect, kind in BUTTONS:
        if dev and key == "z":
            continue
        w, h = rect[2] - rect[0], rect[3] - rect[1]
        draw = dpad_draw(key) if kind == "dpad" else pill_draw(*kind[:2], w, h, *kind[2:])
        t.append(f"q 1 0 0 1 {rect[0]} {rect[1]} cm {draw} Q")
    t.append(text("H", 6.5, DIM, 457, 202, "MOVE   W A S D"))
    t.append(text("H", 6, "0.36 0.4 0.48", 420, 40, "needs a PDF viewer with JavaScript"))
    t.append(text("H", 6, "0.36 0.4 0.48", 420, 31, "tested in Chrome / Chromium"))
    if dev:
        t.append(text("H", 6.5, "0.95 0.6 0.2", 420, 92, "dev note: rooms 1-2 only,"))
        t.append(text("H", 6.5, "0.95 0.6 0.2", 420, 83, "room 3 is still being built"))
    # controller port (the keyboard field on top uses a 1 pt font, so typed keys stay invisible)
    t.append(f"q {PORT} rg {rrect(18, 16, 382, 28, 6)} f Q "
             f"q 0.25 0.28 0.35 RG 0.8 w {rrect(18.4, 16.4, 381.2, 27.2, 6)} S Q")
    t.append(text("HB", 7.5, "0.27 0.84 0.49", 30, 27, "CONTROLLER"))
    keys = "W A S D  move   \xb7   R  restart" + ("" if dev else "   \xb7   Z  chest")
    t.append(text("H", 8, "0.62 0.66 0.75", 84, 27,
                  "click here, then play with your keyboard:   " + keys))
    return Stream({}, "\n".join(t).encode("latin-1"))


def build_objects(rom_hex, js, dev):
    o = {}
    fields = []
    o[OBJ["catalog"]] = {"Type": N("Catalog"), "Pages": Ref(OBJ["pages"]),
                         "AcroForm": Ref(OBJ["acroform"]),
                         "Names": {"JavaScript": Ref(OBJ["jsnames"])},
                         "OpenAction": Ref(OBJ["openaction"]), "PageMode": N("UseNone")}
    o[OBJ["pages"]] = {"Type": N("Pages"), "Kids": [Ref(OBJ["page"])], "Count": 1}
    for key, base in (("cour", "Courier-Bold"), ("helv", "Helvetica"), ("helvb", "Helvetica-Bold")):
        o[OBJ[key]] = {"Type": N("Font"), "Subtype": N("Type1"), "BaseFont": N(base),
                       "Encoding": N("WinAnsiEncoding")}
    o[OBJ["zadb"]] = {"Type": N("Font"), "Subtype": N("Type1"), "BaseFont": N("ZapfDingbats")}
    o[OBJ["jsnames"]] = {"Names": ["cart8", Ref(OBJ["jsaction"])]}
    if dev:
        o[OBJ["devjs"]] = Stream({}, js.encode())
        o[OBJ["jsaction"]] = {"S": N("JavaScript"), "JS": Ref(OBJ["devjs"])}
    else:
        o[OBJ["jsaction"]] = {"S": N("JavaScript"), "JS": HexStr(js.encode())}
    o[OBJ["openaction"]] = {"S": N("JavaScript"), "JS": "cart_boot(this);"}
    o[OBJ["content"]] = page_content(dev)

    # status lines (centred; the engine trims trailing blanks)
    for s, (y, h) in enumerate(STAT_RECTS):
        col = ["1 0.79 0.29", "0.62 0.66 0.75", "0.5 0.85 1"][s]
        o[STAT_FIRST + s] = text_field(f"s{s}", [MAP_X, y, MAP_X + 24 * CELL, y + h],
                                       f"/Cour 11 Tf {col} rg", SPLASH[s], extra={"Q": 1})
        fields.append(STAT_FIRST + s)
    # map: one stacked comb field per layer per row, 24 cells each
    n = MAP_FIRST
    for r in range(13):
        y1 = MAP_TOP - CELL * (r + 1)
        for k, (_, col) in enumerate(LAYERS):
            o[n] = text_field(f"m{k}_{r}", [MAP_X, y1, MAP_X + 24 * CELL, y1 + CELL],
                              f"/ZaDb 17 Tf {col} rg", "", flags=1 | (1 << 24),
                              extra={"MaxLen": 24})
            fields.append(n)
            n += 1

    o[OBJ["rom"]] = text_field("rom", [0, 0, 0, 0], "/Cour 1 Tf 0 g", rom_hex, flags=1,
                               extra={"F": 2})
    fields.append(OBJ["rom"])
    keyjs = ('if(!event.willCommit&&event.change){cart_key(this,event.change);'
             'event.change="";event.rc=false;}')
    o[OBJ["kbd"]] = text_field("kbd", [18, 16, 400, 44], "/Helv 1 Tf 0 g", "", flags=0,
                               extra={"TU": "controller: type W A S D, R, Z",
                                      "AA": {"K": {"S": N("JavaScript"), "JS": keyjs}}})
    fields.append(OBJ["kbd"])

    n = BTN_FIRST
    for name, key, rect, kind in BUTTONS:
        o[n] = {"Type": N("Annot"), "Subtype": N("Widget"), "FT": N("Btn"), "Ff": 65536,
                "T": name, "TU": f"key {key.upper()}", "Rect": rect, "F": 4, "H": N("N"),
                "MK": {}, "BS": {"W": 0}, "DA": "/HB 10 Tf 1 g",
                "A": {"S": N("JavaScript"), "JS": f'cart_key(this,"{key}");'},
                "P": Ref(OBJ["page"])}
        fields.append(n)
        n += 1

    fonts = {"H": Ref(OBJ["helv"]), "HB": Ref(OBJ["helvb"]), "Cour": Ref(OBJ["cour"]),
             "Z": Ref(OBJ["zadb"])}
    o[OBJ["page"]] = {"Type": N("Page"), "Parent": Ref(OBJ["pages"]),
                      "MediaBox": [0, 0, PAGE_W, PAGE_H], "Contents": Ref(OBJ["content"]),
                      "Resources": {"Font": fonts},
                      "Annots": [Ref(f) for f in fields]}
    o[OBJ["acroform"]] = {"Fields": [Ref(f) for f in fields],
                          "DR": {"Font": {"Cour": Ref(OBJ["cour"]), "Helv": Ref(OBJ["helv"]),
                                          "HB": Ref(OBJ["helvb"]), "ZaDb": Ref(OBJ["zadb"])}},
                          "DA": "/Helv 0 Tf 0 g", "NeedAppearances": True}
    if dev:
        o[OBJ["info"]] = {"Title": "CART-8 devkit", "Author": "impostor",
                          "Producer": "cart8-mkpdf 0.9", "CreationDate": "D:20261103224500Z"}
    else:
        o[OBJ["info"]] = {"Title": "CART-8", "Producer": "cart8-mkpdf 1.0",
                          "CreationDate": "D:20261103224500Z", "ModDate": "D:20261114031200Z"}
    return o



def emit_obj(num, v):
    if isinstance(v, Stream):
        return f"{num} 0 obj\n{ser(v.d)}\nstream\n".encode() + v.data + b"\nendstream\nendobj\n"
    return f"{num} 0 obj\n{ser(v)}\nendobj\n".encode()


def xref_stream(num, entries, size, prev, extra):
    """entries: {objnum: (type, f2, f3)}"""
    nums = sorted(entries)
    index, rows = [], b""
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        index += [nums[i], j - i + 1]
        for k in nums[i:j + 1]:
            t, a, b = entries[k]
            rows += struct.pack(">BIH", t, a, b)
        i = j + 1
    d = {"Type": N("XRef"), "Size": size, "W": [1, 4, 2], "Index": index}
    d.update(extra)
    if prev is not None:
        d["Prev"] = prev
    return Stream(d, rows)


def write_pdf(path, dev_rom, rom, opmap):
    from vmspec import opmap_dev

    file_id = HexStr(bytes.fromhex("c47a2b8e19d34f60a5e0b7c13d9f2e41"))
    buf = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")

    # ---- revision 0: devkit
    o0 = build_objects(dev_rom.hex(), engine.render(opmap_dev(), dev=True), dev=True)
    entries = {0: (0, 0, 65535)}
    for num in sorted(o0):
        entries[num] = (1, len(buf), 0)
        buf += emit_obj(num, o0[num])
    x0 = max(o0) + 1
    entries[x0] = (1, len(buf), 0)
    xs = xref_stream(x0, entries, x0 + 1, None,
                     {"Root": Ref(OBJ["catalog"]), "Info": Ref(OBJ["info"]), "ID": [file_id, file_id]})
    off0 = len(buf)
    buf += emit_obj(x0, xs)
    buf += f"startxref\n{off0}\n%%EOF\n".encode()

    # ---- revision 1: release (incremental update)
    o1 = build_objects(rom.hex(), engine.render(opmap, dev=False), dev=False)
    changed = [OBJ["jsaction"], OBJ["rom"], OBJ["content"], OBJ["info"], OBJ["page"]]
    stm_num, x1 = x0 + 1, x0 + 2
    entries = {}
    plain = [n for n in changed if not isinstance(o1[n], Stream)]
    body, header = b"", []
    for idx, n in enumerate(plain):
        header.append(f"{n} {len(body)}")
        body += ser(o1[n]).encode() + b"\n"
        entries[n] = (2, stm_num, idx)
    head = (" ".join(header) + "\n").encode()
    objstm = Stream({"Type": N("ObjStm"), "N": len(plain), "First": len(head)}, head + body)
    buf += b"\n"
    for n in changed:
        if isinstance(o1[n], Stream):
            entries[n] = (1, len(buf), 0)
            buf += emit_obj(n, o1[n])
    entries[stm_num] = (1, len(buf), 0)
    buf += emit_obj(stm_num, objstm)
    entries[x1] = (1, len(buf), 0)
    xs = xref_stream(x1, entries, x1 + 1, off0,
                     {"Root": Ref(OBJ["catalog"]), "Info": Ref(OBJ["info"]),
                      "ID": [file_id, HexStr(bytes.fromhex("9b0e57d2a4c8316fe2d07a95b1c46e08"))]})
    off1 = len(buf)
    buf += emit_obj(x1, xs)
    buf += f"startxref\n{off1}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(buf)
