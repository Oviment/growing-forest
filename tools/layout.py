"""Deterministic layout engine for growing-forest.

All parameters derive from a 64-bit FNV-1a hash of the submission sentence.
No randomness, no wall-clock time. The JavaScript front end mirrors these
constants and formulas exactly.
"""

from __future__ import annotations

CANVAS_W = 1600
CANVAS_H = 940
MARGIN_X = 40
COLS = 20
SLOT_W = (CANVAS_W - 2 * MARGIN_X) // COLS  # 76
BANDS = 5
BAND_STEP = 160
HORIZON_Y = 80
CAPACITY = BANDS * COLS  # 100 trees per page
PERSPECTIVE = (0.62, 0.72, 0.83, 0.92, 1.00)
HAZE = (0.60, 0.46, 0.32, 0.17, 0.03)
PAPER = (246, 244, 238)
LAYER_GAP = 14
TIP_H = 18

ALLOWED_COLORS = {
    "松绿": "#3f6b4f",
    "苔绿": "#6d8b5b",
    "枫红": "#b5523c",
    "琥珀": "#c98a3c",
    "靛蓝": "#405b7a",
    "雾蓝": "#7b9aae",
    "墨灰": "#4b4e52",
    "樱粉": "#c9878f",
}

MASK64 = (1 << 64) - 1
FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3


def fnv64(text: str) -> int:
    h = FNV_OFFSET
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * FNV_PRIME) & MASK64
    return h


def channel(text: str, salt: str) -> int:
    return fnv64(salt + "\x1f" + text)


def shade(hex_color: str, band: int) -> str:
    """Mix a submitted color toward paper so far trees fade into the haze."""
    h = HAZE[band]
    r = int((int(hex_color[1:3], 16) * (1 - h) + PAPER[0] * h) + 0.5)
    g = int((int(hex_color[3:5], 16) * (1 - h) + PAPER[1] * h) + 0.5)
    b = int((int(hex_color[5:7], 16) * (1 - h) + PAPER[2] * h) + 0.5)
    return "#{:02x}{:02x}{:02x}".format(r, g, b)


def shape(text: str) -> dict:
    """Map a sentence to bounded, tree-like shape parameters."""
    trunk = 34 + channel(text, "trunk") % 19          # 34..52
    layers = 2 + channel(text, "layers") % 3          # 2..4
    angle = 18 + channel(text, "angle") % 17          # 18..34 deg
    half_crown = 16 + channel(text, "width") % 9      # 16..24 px
    x_jitter = (channel(text, "jx") % 11) - 5         # -5..5 px
    lean = (channel(text, "lean") % 7) - 3            # -3..3 px
    variant = channel(text, "variant") % 2            # 0 tiered, 1 rounded
    total_h = trunk + (layers - 1) * LAYER_GAP + TIP_H
    return {
        "trunk": trunk,
        "layers": layers,
        "angle": angle,
        "halfCrown": half_crown,
        "xJitter": x_jitter,
        "lean": lean,
        "variant": variant,
        "totalHeight": total_h,
    }


def preferred_cell(text: str) -> tuple[int, int]:
    band = channel(text, "band") % BANDS
    col = channel(text, "col") % COLS
    return band, col


def place_all(trees: list[dict]) -> list[dict]:
    """Assign each tree a collision-free cell using deterministic linear probing.

    Slot order is linear over (page, band, col): cell = page*CAPACITY +
    band*COLS + col. A tree starts at its hash-preferred cell on page 0 and
    takes the first free cell at or after that index in the global sequence.
    Canonical submission order is the append order in submissions.json.
    """
    occupied: set[int] = set()
    placed = []
    for item in trees:
        text = item["text"]
        band0, col0 = preferred_cell(text)
        start = band0 * COLS + col0
        step = 0
        while start + step in occupied:
            step += 1
        cell = start + step
        occupied.add(cell)
        page = cell // CAPACITY
        local = cell % CAPACITY
        band = local // COLS
        col = local % COLS
        sh = shape(text)
        scale = PERSPECTIVE[band]
        baseline = HORIZON_Y + (band + 1) * BAND_STEP
        x = MARGIN_X + col * SLOT_W + SLOT_W / 2 + sh["xJitter"]
        placed.append({
            **item,
            "page": page,
            "band": band,
            "col": col,
            "cell": cell,
            "x": x,
            "y": baseline,
            "scale": scale,
            "colorHex": shade(ALLOWED_COLORS[item["color"]], band),
            **sh,
        })
    return placed


def bbox(tree: dict) -> tuple[float, float, float, float]:
    s = tree["scale"]
    half = tree["halfCrown"] * s
    x = tree["x"]
    y = tree["y"]
    return (x - half, y - tree["totalHeight"] * s, x + half, y)
