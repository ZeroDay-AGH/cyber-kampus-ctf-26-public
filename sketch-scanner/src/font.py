"""The ship's "handwriting scanner".

A sketch is a set of ink strokes drawn across a row of fixed-width cells.
Each non-empty cell is rasterised onto a 5x7 grid and matched (nearest
neighbour, Hamming distance) against a built-in 5x7 glyph font. Empty cells
become spaces. That is all the "OCR" is: template matching on a coarse grid.

The exact same font is handed to the browser (GET /font) and drawn as the
on-screen reference chart, so whatever a player traces is what the scanner
reads back.
"""

GRID_W = 5
GRID_H = 7

# 5x7 glyphs. '#' = ink. Letters use blocky uppercase shapes but map to the
# lowercase character the scanner emits. Space is the absence of any ink in a
# cell, so it has no template here.
_RAW = {
    "a": ".###.|#...#|#...#|#####|#...#|#...#|#...#",
    "b": "####.|#...#|#...#|####.|#...#|#...#|####.",
    "c": ".####|#....|#....|#....|#....|#....|.####",
    "d": "####.|#...#|#...#|#...#|#...#|#...#|####.",
    "e": "#####|#....|#....|####.|#....|#....|#####",
    "f": "#####|#....|#....|####.|#....|#....|#....",
    "g": ".####|#....|#....|#..##|#...#|#...#|.####",
    "h": "#...#|#...#|#...#|#####|#...#|#...#|#...#",
    "i": "#####|..#..|..#..|..#..|..#..|..#..|#####",
    "j": "..###|...#.|...#.|...#.|#..#.|#..#.|.##..",
    "k": "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#",
    "l": "#....|#....|#....|#....|#....|#....|#####",
    "m": "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#",
    "n": "#...#|##..#|#.#.#|#.#.#|#..##|#...#|#...#",
    "o": ".###.|#...#|#...#|#...#|#...#|#...#|.###.",
    "p": "####.|#...#|#...#|####.|#....|#....|#....",
    "q": ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#",
    "r": "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
    "s": ".####|#....|#....|.###.|....#|....#|####.",
    "t": "#####|..#..|..#..|..#..|..#..|..#..|..#..",
    "u": "#...#|#...#|#...#|#...#|#...#|#...#|.###.",
    "v": "#...#|#...#|.#.#.|.#.#.|.#.#.|..#..|..#..",
    "w": "#...#|#...#|#.#.#|#.#.#|#.#.#|##.##|.#.#.",
    "x": "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#",
    "y": "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..",
    "z": "#####|....#|...#.|..#..|.#...|#....|#####",
    "0": ".###.|#...#|#..##|#.#.#|##..#|#...#|.###.",
    "1": "..#..|.##..|..#..|..#..|..#..|..#..|.###.",
    "2": ".###.|#...#|....#|..##.|.#...|#....|#####",
    "3": "####.|....#|....#|.###.|....#|....#|####.",
    "4": "...#.|..##.|.#.#.|#..#.|#####|...#.|...#.",
    "5": "#####|#....|#....|####.|....#|....#|####.",
    "6": ".###.|#....|#....|####.|#...#|#...#|.###.",
    "7": "#####|....#|...#.|..#..|.#...|.#...|.#...",
    "8": ".###.|#...#|#...#|.###.|#...#|#...#|.###.",
    "9": ".###.|#...#|#...#|.####|....#|....#|.###.",
    # Punctuation kept deliberately small: just what HTML/JS payloads need.
    # Rare look-alikes ("{} ; , - _ & ! etc.) are left out so the scanner does
    # not misread a drawn "(" as "{" or ">" as ";".
    "<": "...#.|..#..|.#...|#....|.#...|..#..|...#.",
    ">": ".#...|..#..|...#.|....#|...#.|..#..|.#...",
    "/": "....#|....#|...#.|..#..|.#...|#....|#....",
    "=": ".....|.....|#####|.....|#####|.....|.....",
    "'": "..#..|..#..|..#..|.....|.....|.....|.....",
    "(": "..##.|.#...|#....|#....|#....|.#...|..##.",
    ")": ".##..|...#.|....#|....#|....#|...#.|.##..",
    "+": ".....|..#..|..#..|#####|..#..|..#..|.....",
    "?": ".###.|#...#|....#|..##.|..#..|.....|..#..",
    ".": ".....|.....|.....|.....|.....|.##..|.##..",
    ":": ".....|.##..|.##..|.....|.##..|.##..|.....",
}


def _bits(pattern):
    rows = pattern.split("|")
    out = []
    for r in rows:
        for c in r:
            out.append(1 if c == "#" else 0)
    return tuple(out)


FONT = {ch: _bits(p) for ch, p in _RAW.items()}


def font_json():
    """Serialisable copy of the font for the browser reference chart."""
    return {ch: _RAW[ch].split("|") for ch in _RAW}


# --- recognition tuning -------------------------------------------------
# Each cell is rasterised on a supersampled buffer, the pen is given real
# thickness and its gaps are filled in, then the buffer is shrunk to the 5x7
# grid as per-cell ink *coverage* (0..1). Characters are matched by how much
# that coverage overlaps a glyph (Dice overlap), which tolerates thin, rough
# or slightly misplaced strokes far better than exact pixel matching.
SS = 4                      # supersampling factor per grid cell
HRW, HRH = GRID_W * SS, GRID_H * SS
PEN = 2.3                   # pen radius, in supersampled pixels
INK_MIN = 0.45             # below this much total ink a cell is a space
MAX_STEPS = 80              # cap on interpolation samples per segment

_TNORM = {ch: sum(tmpl) ** 0.5 for ch, tmpl in FONT.items()}


def _match(coverage):
    """coverage: 35 floats in 0..1 (ink per grid cell). Returns best char.

    Cosine similarity between the drawn ink coverage and each glyph. Cosine
    rewards covering the whole glyph, so a fully traced character beats its
    subset look-alikes (a complete 'e' outscores 'c'), while staying tolerant
    of thin or slightly misplaced strokes.
    """
    total = sum(coverage)
    if total < INK_MIN:
        return " "
    norm = sum(v * v for v in coverage) ** 0.5
    if norm == 0.0:
        return " "
    best, best_s = "?", -1.0
    for ch, tmpl in FONT.items():
        inter = 0.0
        for i, t in enumerate(tmpl):
            if t:
                inter += coverage[i]
        cos = inter / (norm * _TNORM[ch])
        if cos > best_s:
            best_s, best = cos, ch
    return best


def recognize(strokes, cols, cell_w, height):
    """Rasterise ink strokes into a string.

    strokes: list of strokes; each stroke is a list of [x, y] points in canvas
    pixels. cols: number of cells. cell_w: cell width in px. height: canvas
    height in px.
    """
    try:
        cols = int(cols)
        cell_w = float(cell_w)
        height = float(height)
    except (TypeError, ValueError):
        return ""
    if cols <= 0 or cols > 256 or cell_w <= 0 or height <= 0:
        return ""

    # Supersampled ink buffer per cell (bytes: 0/1).
    hr = [bytearray(HRW * HRH) for _ in range(cols)]

    def stamp(x, y):
        """Paint a filled disc of radius PEN at canvas point (x, y)."""
        cell = int(x // cell_w)
        if cell < 0 or cell >= cols:
            return
        hx = (x - cell * cell_w) / cell_w * HRW
        hy = y / height * HRH
        buf = hr[cell]
        x0 = max(0, int(hx - PEN)); x1 = min(HRW - 1, int(hx + PEN))
        y0 = max(0, int(hy - PEN)); y1 = min(HRH - 1, int(hy + PEN))
        r2 = PEN * PEN
        for yy in range(y0, y1 + 1):
            dy = yy + 0.5 - hy
            for xx in range(x0, x1 + 1):
                dx = xx + 0.5 - hx
                if dx * dx + dy * dy <= r2:
                    buf[yy * HRW + xx] = 1

    for stroke in strokes or []:
        if not isinstance(stroke, list):
            continue
        prev = None
        for pt in stroke:
            try:
                x = float(pt[0]); y = float(pt[1])
            except (TypeError, ValueError, IndexError):
                prev = None
                continue
            if prev is not None:
                # Fill the gap between consecutive samples so the pen draws a
                # continuous line, not a dotted trail.
                px, py = prev
                dist = ((x - px) ** 2 + (y - py) ** 2) ** 0.5
                steps = int(min(MAX_STEPS, max(1, dist)))
                for s in range(1, steps):
                    t = s / steps
                    stamp(px + (x - px) * t, py + (y - py) * t)
            stamp(x, y)
            prev = (x, y)

    chars = []
    for buf in hr:
        # Shrink the supersampled buffer to 5x7 ink-coverage fractions.
        coverage = [0.0] * (GRID_W * GRID_H)
        if any(buf):
            inv = 1.0 / (SS * SS)
            for gy in range(GRID_H):
                for gx in range(GRID_W):
                    c = 0
                    for yy in range(gy * SS, gy * SS + SS):
                        base = yy * HRW + gx * SS
                        for xx in range(SS):
                            c += buf[base + xx]
                    coverage[gy * GRID_W + gx] = c * inv
        chars.append(_match(coverage))
    return "".join(chars).rstrip()
