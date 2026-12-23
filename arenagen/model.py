"""Data model shared by layouts, templates, validation and the renderers."""
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Set, Optional

Cell = Tuple[int, int]
DIRS = {"N": (0, 1), "E": (1, 0), "S": (0, -1), "W": (-1, 0)}
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}
SIDE_ROT = {"N": 0.0, "E": -90.0, "S": 180.0, "W": 90.0}   # Z rotation (deg) so a piece's +Y faces 'side'
ORDER = ["N", "E", "S", "W"]
PERP = {"N": ("E", "W"), "S": ("E", "W"), "E": ("N", "S"), "W": ("N", "S")}


def step(c: Cell, side: str, n: int = 1) -> Cell:
    dx, dy = DIRS[side]
    return (c[0] + dx * n, c[1] + dy * n)


def side_between(a: Cell, b: Cell) -> Optional[str]:
    for s, (dx, dy) in DIRS.items():
        if (a[0] + dx, a[1] + dy) == b:
            return s
    return None


ZONE_KINDS = ["arena", "hub", "corridor", "yard", "vantage", "bridge", "spawn", "boss", "upgrade", "extraction", "shop", "side", "office"]
COMBAT_KINDS = {"arena", "hub", "yard", "boss"}


@dataclass
class Zone:
    id: int
    kind: str
    cells: Set[Cell]
    plane: int = 0
    template: str = ""
    walled: bool = True        # boundary = walls (True) or railings / low walls (False)
    support: str = "solid"     # under an elevated floor: solid | pillars | none
    roofed: bool = False
    name: str = ""
    tags: Set[str] = field(default_factory=set)
    sub_planes: Dict[Cell, int] = field(default_factory=dict)   # cells raised above zone.plane by a template

    def bbox(self):
        xs = [c[0] for c in self.cells]
        ys = [c[1] for c in self.cells]
        return min(xs), min(ys), max(xs), max(ys)

    def center(self):
        x0, y0, x1, y1 = self.bbox()
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)

    def size(self):
        x0, y0, x1, y1 = self.bbox()
        return (x1 - x0 + 1, y1 - y0 + 1)

    def plane_at(self, c: Cell):
        return self.sub_planes.get(c, self.plane)

    def is_combat(self):
        return self.kind in COMBAT_KINDS

    def sorted_cells(self):
        return sorted(self.cells)


@dataclass
class Link:
    a: int                    # lower-or-equal plane zone
    b: int
    kind: str                 # door | open | stairs | ramp | ladder | jump_pad | drop | bridge
    edge: Tuple[Cell, str]    # (cell in zone a, side facing zone b) = the opening
    cells: List[Cell] = field(default_factory=list)   # cells in zone a used by stairs / ramp / jump pad
    width: int = 1
    target: Optional[Cell] = None    # jump pads only: landing cell in zone b when b is not adjacent

    def other(self, z):
        return self.b if z == self.a else self.a


@dataclass
class Placement:
    module: str
    pos: Tuple[float, float, float]
    size: Tuple[float, float, float]
    rot: float = 0.0
    zone: int = -1
    plane: int = 0
    kit: str = ""
    variant: str = ""


@dataclass
class Marker:
    kind: str
    pos: Tuple[float, float, float]
    zone: int = -1
    data: dict = field(default_factory=dict)


class World:
    """Walkability + sight model on (cell, plane) states. Templates write into it,
    validate.py reads it."""

    def __init__(self, settings):
        self.s = settings
        self.floor: Dict[Cell, Set[int]] = {}                 # cell -> planes that have walkable floor
        self.blocked: Set[Tuple[int, int, int]] = set()       # (cx,cy,plane) movement blocked
        self.sight_block: Set[Tuple[int, int, int]] = set()   # (cx,cy,plane) blocks line of sight
        self.walls: Set[Tuple[int, int, int, str]] = set()    # (cx,cy,plane,side) movement blocked across side
        self.sight_walls: Set[Tuple[int, int, int, str]] = set()
        self.vertical: Dict[Tuple[int, int, int], Set[Tuple[int, int, int]]] = {}
        self.no_drop: Set[Tuple[int, int, int, str]] = set()  # railing: cannot drop across this side

    # --- writers -------------------------------------------------------
    def add_floor(self, c, plane):
        self.floor.setdefault(c, set()).add(plane)

    def remove_floor(self, c, plane):
        if c in self.floor:
            self.floor[c].discard(plane)

    def block(self, c, plane, sight=True):
        self.blocked.add((c[0], c[1], plane))
        if sight:
            self.sight_block.add((c[0], c[1], plane))

    def unblock(self, c, plane):
        self.blocked.discard((c[0], c[1], plane))
        self.sight_block.discard((c[0], c[1], plane))

    def wall(self, c, plane, side, sight=True, both=True):
        self.walls.add((c[0], c[1], plane, side))
        if sight:
            self.sight_walls.add((c[0], c[1], plane, side))
        if both:
            n = step(c, side)
            self.walls.add((n[0], n[1], plane, OPP[side]))
            if sight:
                self.sight_walls.add((n[0], n[1], plane, OPP[side]))

    def railing(self, c, plane, side):
        self.no_drop.add((c[0], c[1], plane, side))
        self.walls.add((c[0], c[1], plane, side))

    def connect(self, a, b, both=True):
        self.vertical.setdefault(a, set()).add(b)
        if both:
            self.vertical.setdefault(b, set()).add(a)

    # --- readers -------------------------------------------------------
    def has_floor(self, c, plane):
        return plane in self.floor.get(c, ())

    def is_blocked(self, c, plane):
        return (c[0], c[1], plane) in self.blocked

    def walkable(self, c, plane):
        return self.has_floor(c, plane) and not self.is_blocked(c, plane)

    def wall_at(self, c, plane, side):
        return (c[0], c[1], plane, side) in self.walls

    def sight_wall_at(self, c, plane, side):
        return (c[0], c[1], plane, side) in self.sight_walls

    def neighbors(self, state):
        """All states reachable in one move from (cx,cy,plane)."""
        cx, cy, p = state
        c = (cx, cy)
        out = []
        for side in ORDER:
            dx, dy = DIRS[side]
            if self.wall_at(c, p, side):
                continue
            n = (cx + dx, cy + dy)
            if self.walkable(n, p):
                out.append((n[0], n[1], p))
            elif (cx, cy, p, side) not in self.no_drop:
                for q in sorted(self.floor.get(n, ()), reverse=True):
                    if q < p and self.walkable(n, q):
                        out.append((n[0], n[1], q))
                        break
        for v in sorted(self.vertical.get(state, ())):
            out.append(v)
        return out
