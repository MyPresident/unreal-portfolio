"""Themes: one per map. A theme fixes the palette, which kit modules fill each
role, wall heights, which vertical connectors it prefers and which archetypes
suit it. Sizes are metres. Kit names are plain module names: the renderer
decides which mesh to use for each one."""
from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass
class CoverKind:
    variant: str
    size: Tuple[float, float, float]   # x, y, z metres (x = long axis)
    high: bool                         # blocks sight (>= 2 m) or not
    kit: str
    weight: float = 1.0
    cells: int = 1                     # footprint in cells along the long axis (1 or 2)


@dataclass
class Theme:
    id: str
    label: str
    palette: Dict[str, Tuple[float, float, float]]
    wall_h: float = 4.0            # inner wall height (one plane)
    outer_wall_h: float = 8.0      # map boundary wall height
    walled: bool = True            # combat zones get walls (True) or railings (False)
    roofed: bool = False
    support: str = "solid"         # default support under elevated floors
    sight_limit: float = 30.0      # longest allowed unbroken sightline in metres
    archetypes: Dict[str, float] = field(default_factory=dict)
    vertical: Dict[str, float] = field(default_factory=dict)   # stairs/ramp/ladder/jump_pad weights
    covers: List[CoverKind] = field(default_factory=list)
    kit: Dict[str, str] = field(default_factory=dict)
    ground: bool = True            # draw a ground plane under everything
    notes: str = ""


def _c(r, g, b):
    return (r / 255.0, g / 255.0, b / 255.0)


THEMES: Dict[str, Theme] = {}


def _add(t: Theme):
    THEMES[t.id] = t


_add(Theme(
    id="corporate", label="Corporate / High-Tech",
    palette={
        "bg": _c(10, 12, 20), "ground": _c(24, 27, 36),
        "floor": _c(150, 160, 178), "wall": _c(205, 212, 224), "railing": _c(70, 160, 240),
        "pillar": _c(180, 184, 196), "cover_low": _c(70, 130, 210), "cover_high": _c(40, 80, 150),
        "ramp": _c(140, 150, 170), "stairs": _c(130, 140, 160), "catwalk": _c(120, 135, 160),
        "jump_pad": _c(20, 230, 230), "ladder": _c(230, 230, 240), "support": _c(60, 66, 84),
        "accent": _c(30, 150, 255), "low_wall": _c(110, 120, 140), "door": _c(40, 200, 255),
    },
    wall_h=4.0, outer_wall_h=8.0, walled=True, roofed=True, sight_limit=28.0,
    archetypes={"lattice": 3, "core": 2, "lab": 2, "spire": 1},
    vertical={"stairs": 3, "ramp": 2, "ladder": 0.5, "jump_pad": 1},
    covers=[
        CoverKind("desk_bank", (3.0, 1.2, 1.1), False, "desk_bank", 2),
        CoverKind("planter", (2.0, 1.0, 1.1), False, "planter", 2),
        CoverKind("server_rack", (2.4, 1.0, 2.4), True, "server_rack", 1.5),
        CoverKind("half_wall", (3.0, 0.3, 1.1), False, "half_wall", 2),
        CoverKind("kiosk", (2.0, 2.0, 2.6), True, "kiosk", 1),
    ],
    kit={"floor": "floor", "wall": "wall", "inner": "inner", "facade": "facade",
         "pillar": "pillar", "railing": "railing", "ladder": "ladder",
         "lamp": "lamp", "door": "door"},
    notes="Glass-and-steel interiors, atriums, mezzanines. Jungle-gym leaning.",
))

_add(Theme(
    id="industrial", label="Industrial",
    palette={
        "bg": _c(14, 12, 10), "ground": _c(30, 28, 26),
        "floor": _c(84, 82, 78), "wall": _c(120, 96, 76), "railing": _c(235, 180, 30),
        "pillar": _c(90, 84, 78), "cover_low": _c(150, 110, 70), "cover_high": _c(110, 80, 60),
        "ramp": _c(96, 92, 86), "stairs": _c(96, 92, 86), "catwalk": _c(110, 100, 90),
        "jump_pad": _c(255, 140, 0), "ladder": _c(220, 200, 60), "support": _c(56, 50, 46),
        "accent": _c(255, 150, 30), "low_wall": _c(100, 90, 80), "door": _c(255, 170, 40),
    },
    wall_h=4.0, outer_wall_h=8.0, walled=True, roofed=False, sight_limit=32.0,
    archetypes={"underbelly": 3, "core": 2, "lattice": 1, "spire": 1},
    vertical={"stairs": 2, "ramp": 3, "ladder": 2, "jump_pad": 0.3},
    covers=[
        CoverKind("crate", (1.5, 1.5, 1.1), False, "crate", 2),
        CoverKind("barrels", (2.0, 1.0, 1.1), False, "barrels", 2),
        CoverKind("container", (6.0, 2.4, 2.6), True, "container", 1.5, cells=2),
        CoverKind("tank", (4.2, 3.4, 4.0), True, "tank", 1),
        CoverKind("exhaust", (1.8, 0.8, 1.6), False, "exhaust", 1),
        CoverKind("pipe_stack", (3.4, 0.9, 1.9), False, "pipe_stack", 1),
    ],
    kit={"floor": "floor", "wall": "wall", "inner": "inner", "facade": "facade",
         "pillar": "pillar", "railing": "railing", "ladder": "ladder",
         "lamp": "lamp", "door": "door"},
    notes="Catwalks, pipes, tanks, containers. Ramps and ladders.",
))

_add(Theme(
    id="street", label="Street / Undercity",
    palette={
        "bg": _c(8, 6, 14), "ground": _c(22, 20, 30),
        "floor": _c(52, 52, 62), "wall": _c(96, 90, 112), "railing": _c(240, 50, 160),
        "pillar": _c(80, 78, 92), "cover_low": _c(40, 180, 230), "cover_high": _c(190, 50, 170),
        "ramp": _c(70, 70, 84), "stairs": _c(70, 70, 84), "catwalk": _c(86, 80, 100),
        "jump_pad": _c(255, 80, 30), "ladder": _c(255, 210, 60), "support": _c(44, 40, 56),
        "accent": _c(255, 40, 160), "low_wall": _c(80, 76, 96), "door": _c(60, 220, 255),
    },
    wall_h=4.0, outer_wall_h=8.0, walled=True, roofed=False, sight_limit=36.0,
    archetypes={"slums": 3, "spire": 2, "shattered": 1, "lattice": 1},
    vertical={"stairs": 2, "ramp": 1, "ladder": 3, "jump_pad": 1},
    covers=[
        CoverKind("car", (6.3, 3.5, 1.5), False, "car", 2, cells=2),
        CoverKind("trash_box", (2.7, 1.6, 2.0), False, "trash_box", 2),
        CoverKind("food_stand", (4.5, 2.0, 3.4), True, "food_stand", 1.5),
        CoverKind("garbage_pile", (1.6, 1.6, 0.9), False, "garbage_pile", 1),
        CoverKind("big_screen", (3.0, 1.2, 2.6), True, "big_screen", 1),
        CoverKind("barrier", (3.0, 0.5, 1.1), False, "barrier", 1.5),
    ],
    kit={"floor": "floor", "wall": "wall", "inner": "inner", "facade": "facade",
         "pillar": "pillar", "railing": "railing", "ladder": "ladder",
         "lamp": "lamp", "roof": "roof", "door": "door"},
    notes="Neon alleys, rooftops with parapets, fire escapes, cars and stands as cover.",
))

_add(Theme(
    id="ruins", label="Ruins / Apocalyptic",
    palette={
        "bg": _c(26, 20, 16), "ground": _c(60, 52, 44),
        "floor": _c(120, 110, 96), "wall": _c(150, 136, 118), "railing": _c(170, 120, 70),
        "pillar": _c(140, 128, 112), "cover_low": _c(130, 112, 92), "cover_high": _c(105, 90, 74),
        "ramp": _c(118, 108, 96), "stairs": _c(118, 108, 96), "catwalk": _c(130, 118, 104),
        "jump_pad": _c(255, 120, 30), "ladder": _c(190, 160, 90), "support": _c(84, 76, 66),
        "accent": _c(255, 150, 40), "low_wall": _c(140, 126, 110), "door": _c(200, 160, 80),
    },
    wall_h=3.0, outer_wall_h=6.0, walled=False, roofed=False, sight_limit=40.0,
    archetypes={"shattered": 4, "underbelly": 1, "slums": 1},
    vertical={"stairs": 1, "ramp": 3, "ladder": 1, "jump_pad": 0.2},
    covers=[
        CoverKind("rubble", (2.4, 1.8, 1.0), False, "rubble", 3),
        CoverKind("broken_wall", (3.5, 0.6, 2.2), True, "broken_wall", 2),
        CoverKind("slab", (3.0, 2.0, 0.9), False, "slab", 2),
        CoverKind("column_stump", (1.2, 1.2, 2.6), True, "column_stump", 1),
        CoverKind("wreck", (5.5, 3.0, 1.6), False, "wreck", 1, cells=2),
    ],
    kit={"floor": "floor", "wall": "wall", "inner": "inner", "facade": "facade",
         "pillar": "pillar", "railing": "railing", "ladder": "ladder",
         "lamp": "", "door": ""},
    notes="Open rubble fields, elevated remnants, few true walls. Canyon leaning.",
))

_add(Theme(
    id="biotech", label="Bio-Tech / Experimental",
    palette={
        "bg": _c(6, 14, 12), "ground": _c(18, 30, 26),
        "floor": _c(190, 204, 198), "wall": _c(215, 228, 222), "railing": _c(50, 230, 130),
        "pillar": _c(200, 210, 206), "cover_low": _c(90, 180, 140), "cover_high": _c(50, 150, 100),
        "ramp": _c(180, 192, 186), "stairs": _c(170, 184, 178), "catwalk": _c(160, 180, 172),
        "jump_pad": _c(80, 255, 140), "ladder": _c(240, 250, 245), "support": _c(70, 90, 84),
        "accent": _c(80, 255, 130), "low_wall": _c(160, 176, 170), "door": _c(80, 255, 160),
    },
    wall_h=4.0, outer_wall_h=8.0, walled=True, roofed=True, sight_limit=26.0,
    archetypes={"lab": 4, "core": 1, "lattice": 1},
    vertical={"stairs": 2, "ramp": 2, "ladder": 0.3, "jump_pad": 1},
    covers=[
        CoverKind("vat", (2.2, 2.2, 2.8), True, "vat", 2),
        CoverKind("bench", (3.0, 1.2, 1.0), False, "bench", 2),
        CoverKind("pod", (1.6, 1.6, 1.2), False, "pod", 2),
        CoverKind("console", (2.4, 1.0, 1.1), False, "console", 1.5),
        CoverKind("tank_pair", (4.0, 1.6, 2.6), True, "tank_pair", 1),
    ],
    kit={"floor": "floor", "wall": "wall", "inner": "inner", "facade": "facade",
         "pillar": "pillar", "railing": "railing", "ladder": "ladder",
         "lamp": "lamp", "door": "door"},
    notes="White labs with green glow, concentric galleries, vats as high cover.",
))

_add(Theme(
    id="void", label="Surreal / Abstract Void",
    palette={
        "bg": _c(14, 4, 26), "ground": _c(14, 4, 26),
        "floor": _c(96, 70, 150), "wall": _c(130, 90, 200), "railing": _c(210, 110, 255),
        "pillar": _c(120, 90, 180), "cover_low": _c(120, 80, 190), "cover_high": _c(80, 50, 140),
        "ramp": _c(110, 80, 170), "stairs": _c(110, 80, 170), "catwalk": _c(130, 100, 190),
        "jump_pad": _c(60, 230, 255), "ladder": _c(230, 180, 255), "support": _c(40, 24, 70),
        "accent": _c(190, 80, 255), "low_wall": _c(110, 80, 170), "door": _c(200, 120, 255),
    },
    wall_h=3.0, outer_wall_h=0.0, walled=False, roofed=False, support="none", sight_limit=48.0,
    archetypes={"void": 5, "spire": 1},
    vertical={"stairs": 1, "ramp": 1, "ladder": 0, "jump_pad": 4},
    covers=[
        CoverKind("monolith", (1.6, 1.6, 3.0), True, "monolith", 2),
        CoverKind("shard", (2.6, 1.0, 1.2), False, "shard", 2),
        CoverKind("cube", (1.8, 1.8, 1.1), False, "cube", 2),
        CoverKind("spire_frag", (1.2, 1.2, 4.0), True, "spire_frag", 1),
    ],
    kit={"floor": "floor", "wall": "wall", "facade": "", "pillar": "pillar",
         "railing": "railing", "ladder": "", "lamp": "", "door": ""},
    ground=False,
    notes="Floating platforms, bridges and jump pads over nothing. Movement and survival.",
))


def get_theme(theme_id: str) -> Theme:
    return THEMES.get(theme_id, THEMES["street"])
