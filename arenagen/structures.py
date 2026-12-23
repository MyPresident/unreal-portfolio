"""Interior structures for gauntlet combat rooms: buildings INSIDE a room instead of free-standing walls.

Every wall that stands in the middle of a room belongs to a closed volume, so it reads as something
that was built there:
  block   a solid building (filler mass, clad with the kit's facades + parapet), 4 m or 8 m tall
  office  an enterable room-in-the-room: four walls, a roof, a door, props and a lamp inside
  garage  three walls + roof, one side fully open (a carport / workshop / kiosk): the "U" pocket
The gaps between them are narrow 1-cell (4 m) lanes that branch, so a turret at the end of a lane
can hold it.

Patterns (picked per room, weights from settings.structure_mix):
  cross    the hallway carries on into the room between two buildings, then splits left / right /
           straight on
  pocket   a garage in the middle with its open side facing away from the entrance (the U)
  offices  one or two offices along the walls, doors facing the room
  blocks   two or three solid buildings with 1-cell lanes between them (alleys)

Runs in gauntlet.build after every door is fixed. Structure cells leave the room zone: blocks become
Builder.fillers (owner -1), offices / garages become zones of kind "office" (tag parent_<room id>)
linked to the room by a door (or a wide opening). Validation: door cells and the lane in front of each
door stay free, the rest of the room stays connected, at most ~40 % of the room is built over."""
from collections import deque
from typing import Dict, List, Optional, Set, Tuple

from .model import DIRS, OPP, ORDER, Cell, step

VEC_SIDE = {v: k for k, v in DIRS.items()}
MAX_BUILT = 0.42


def parse_mix(text: str) -> Dict[str, float]:
    out = {"cross": 1.4, "pocket": 0.7, "offices": 0.4, "blocks": 1.0}
    for part in (text or "").split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            try:
                out[k.strip()] = float(v)
            except ValueError:
                pass
    return {k: v for k, v in out.items() if v > 0}


class Frame:
    """Room-local coordinates: v = depth from the entry wall (0 = the door row), u = across."""

    def __init__(self, e: Cell, out_side: str):
        self.e = e
        self.inw = DIRS[OPP[out_side]]
        self.lat = (self.inw[1], -self.inw[0])

    def cell(self, u, v) -> Cell:
        return (self.e[0] + u * self.lat[0] + v * self.inw[0], self.e[1] + u * self.lat[1] + v * self.inw[1])

    def uv(self, c: Cell):
        dx, dy = c[0] - self.e[0], c[1] - self.e[1]
        return dx * self.lat[0] + dy * self.lat[1], dx * self.inw[0] + dy * self.inw[1]

    def rect(self, u0, u1, v0, v1) -> Set[Cell]:
        return {self.cell(u, v) for u in range(min(u0, u1), max(u0, u1) + 1) for v in range(min(v0, v1), max(v0, v1) + 1)}

    def side(self, du, dv) -> str:
        return VEC_SIDE[(du * self.lat[0] + dv * self.inw[0], du * self.lat[1] + dv * self.inw[1])]


def _bbox(cells):
    xs = [c[0] for c in cells]
    ys = [c[1] for c in cells]
    return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def _faces(cells: Set[Cell], side: str) -> List[Tuple[Cell, Cell]]:
    """(outside cell, structure cell) pairs along one face of a rectangle of cells."""
    return [(step(c, side), c) for c in sorted(cells) if step(c, side) not in cells]


class Plan:
    def __init__(self):
        self.items = []          # dicts: kind, cells, height, door (side from the structure toward the room)

    def add(self, kind, cells, height=8.0, door=None):
        self.items.append({"kind": kind, "cells": set(cells), "height": float(height), "door": door})

    def cells(self):
        out = set()
        for it in self.items:
            out |= it["cells"]
        return out


def _doors(b, z) -> List[Tuple[Cell, str]]:
    """(cell inside z, side pointing out of z) for every opening of zone z."""
    out = []
    for l in b.links:
        cell, side = l.edge
        if l.a == z.id:
            out.append((cell, side))
        elif l.b == z.id:
            out.append((step(cell, side), OPP[side]))
    return out


def _protected(b, z, entry) -> Set[Cell]:
    keep = set()
    for c, side in _doors(b, z):
        keep.add(c)
        keep.add(step(c, OPP[side]))
        if entry and c == entry[0]:
            keep.add(step(c, OPP[side], 2))
    keep |= {c for c in z.cells if c in b.reserved}
    return keep


def _connected(cells: Set[Cell], start: Cell) -> bool:
    if start not in cells:
        return False
    seen = {start}
    q = deque([start])
    while q:
        c = q.popleft()
        for sd in ORDER:
            n = step(c, sd)
            if n in cells and n not in seen:
                seen.add(n)
                q.append(n)
    return len(seen) == len(cells)


def _valid(z, plan: Plan, keep: Set[Cell], entry) -> bool:
    room = set(z.cells)
    built = plan.cells()
    if not built or not built <= room or built & keep:
        return False
    if len(built) > MAX_BUILT * len(room):
        return False
    rest = room - built
    if not _connected(rest, entry[0]):
        return False
    # structures never touch each other edge to edge (a lane between, or it would be one building)
    owner = {}
    for i, it in enumerate(plan.items):
        for c in it["cells"]:
            owner[c] = i
    for i, it in enumerate(plan.items):
        for c in it["cells"]:
            for sd in ORDER:
                o = owner.get(step(c, sd))
                if o is not None and o != i:
                    return False
        if it["kind"] in ("office", "garage"):
            face = _faces(it["cells"], it["door"])
            # the whole door face opens onto free room floor
            if not face or any(n not in rest for n, _ in face):
                return False
            # and its door is not one of the room's door lanes (no office door in the entry corridor)
            if any(n in keep for n, _ in face) and it["kind"] == "garage":
                return False
    return True


# ---------------------------------------------------------------------------------------- patterns
def _room_uv(z, F: Frame):
    us, vs = [], []
    for c in z.cells:
        u, v = F.uv(c)
        us.append(u)
        vs.append(v)
    return min(us), max(us), max(vs)


def p_cross(b, z, F, rng) -> Optional[Plan]:
    """The hallway continues into the room between two buildings, then branches (T / +). With the door
    near a corner only one side gets a building (the street runs along the wall, then turns)."""
    umin, umax, dv = _room_uv(z, F)
    if dv < 4:
        return None
    room_l, room_r = -umin - 1, umax - 1          # cells beside the lane that still leave a lane beyond
    if room_l < 1 and room_r < 1:
        return None
    plan = Plan()
    j = rng.randint(2, max(2, min(3, dv - 2)))
    sides = []
    for sgn, room in ((-1, room_l), (1, room_r)):
        if room >= 1:
            sides.append((sgn, rng.randint(1, min(2, room))))
    for sgn, w in sides:
        cells = F.rect(sgn * 1, sgn * w, 0, j - 1)
        if w >= 2 and rng.chance(0.2):
            # an office whose door opens onto the outer lane (away from the entry street)
            plan.add("office", cells, 4.0, door=F.side(sgn, 0))
        else:
            plan.add("block", cells, 8.0)
    hu = rng.randint(1, max(1, min(2, dv - j - 2)))
    if j + hu <= dv - 1:
        for sgn, w in sides:
            if rng.chance(0.8):
                w2 = rng.randint(1, w)
                plan.add("block", F.rect(sgn * 1, sgn * w2, j + 1, j + hu), 4.0 if (hu == 1 or w2 == 1) else 8.0)
    return plan


def p_pocket(b, z, F, rng) -> Optional[Plan]:
    """A garage in the middle, open side facing away from the entrance (the U pocket)."""
    umin, umax, dv = _room_uv(z, F)
    if dv < 5 or umax - umin + 1 < 5:
        return None
    plan = Plan()
    gw = rng.choice([2, 3]) if umax - umin + 1 >= 6 else 2
    lo, hi = max(umin + 1, -gw + 1), min(umax - gw, 0)
    if lo > hi:
        lo, hi = umin + 1, umax - gw
    if lo > hi:
        return None
    u0 = rng.randint(lo, hi)
    v0 = rng.randint(2, max(2, dv - 3))
    plan.add("garage", F.rect(u0, u0 + gw - 1, v0, v0 + 1), 4.0, door=F.side(0, 1))
    # sometimes a small kiosk block beside the garage (one more lane)
    if rng.chance(0.5):
        side = rng.choice([-1, 1])
        ub = u0 - 2 if side < 0 else u0 + gw + 1
        if umin <= ub <= umax:
            plan.add("block", F.rect(ub, ub, v0, v0 + 1), 4.0)
    return plan


def _rand_rect(rng, z, sizes):
    x0, y0, x1, y1 = z.bbox()
    w, h = rng.choice(sizes)
    if rng.chance(0.5):
        w, h = h, w
    if x1 - x0 + 1 < w + 2 or y1 - y0 + 1 < h + 2:
        return None
    x = rng.randint(x0, x1 - w + 1)
    y = rng.randint(y0, y1 - h + 1)
    return {(x + i, y + k) for i in range(w) for k in range(h)}


def _door_side(z, cells, rng) -> Optional[str]:
    """The face of a structure that opens best onto the room: every outside cell in the room,
    facing the room centre."""
    cx, cy = z.center()
    x0, y0, w, h = _bbox(cells)
    mx, my = x0 + (w - 1) / 2.0, y0 + (h - 1) / 2.0
    best = None
    for sd in ORDER:
        face = _faces(cells, sd)
        if not face or any(n not in z.cells for n, _ in face):
            continue
        dx, dy = DIRS[sd]
        score = dx * (cx - mx) + dy * (cy - my) + rng.random() * 0.5
        if best is None or score > best[0]:
            best = (score, sd)
    return best[1] if best else None


def _touches_wall(z, cells) -> bool:
    return any(any(n not in z.cells for n, _ in _faces(cells, sd)) for sd in ORDER)


def p_offices(b, z, F, rng) -> Optional[Plan]:
    plan = Plan()
    want = 2 if len(z.cells) >= 56 and rng.chance(0.5) else 1
    sizes = [(2, 2), (2, 3), (3, 3)] if len(z.cells) >= 60 else [(2, 2), (2, 3)]
    for _ in range(40):
        if len(plan.items) >= want:
            break
        cells = _rand_rect(rng, z, sizes)
        if not cells:
            continue
        taken = plan.cells()
        if any(abs(c[0] - t[0]) <= 1 and abs(c[1] - t[1]) <= 1 for c in cells for t in taken):
            continue
        if not _touches_wall(z, cells):          # offices hug a room wall: a back room, not a box in the void
            continue
        door = _door_side(z, cells, rng)
        if door is None:
            continue
        plan.add("office", cells, 4.0, door=door)
    if not plan.items:
        return None
    if rng.chance(0.5):
        _add_blocks(z, plan, rng, 1)
    return plan


def _add_blocks(z, plan, rng, n):
    for _ in range(30):
        if n <= 0:
            return
        cells = _rand_rect(rng, z, [(1, 2), (2, 2), (1, 3), (2, 3)])
        if not cells:
            continue
        taken = plan.cells()
        if any(abs(c[0] - t[0]) <= 1 and abs(c[1] - t[1]) <= 1 for c in cells for t in taken):
            continue
        plan.add("block", cells, 8.0 if (_touches_wall(z, cells) or len(cells) >= 4) else 4.0)
        n -= 1


def p_blocks(b, z, F, rng) -> Optional[Plan]:
    plan = Plan()
    _add_blocks(z, plan, rng, rng.randint(2, 3))
    return plan if len(plan.items) >= 2 else None


PATTERNS = {"cross": p_cross, "pocket": p_pocket, "offices": p_offices, "blocks": p_blocks}


# ---------------------------------------------------------------------------------------- commit
def _commit(b, z, plan: Plan) -> List[int]:
    made = []
    for it in plan.items:
        cells = it["cells"]
        for c in cells:
            z.cells.discard(c)
            b.owner.pop(c, None)
        if it["kind"] == "block":
            x0, y0, w, h = _bbox(cells)
            if not b.add_filler(x0, y0, w, h, it["height"]):
                raise RuntimeError("filler rejected")
            continue
        label = "garage" if it["kind"] == "garage" else "office"
        oz = b.add_zone("office", cells, z.plane, walled=True, roofed=True, name="%s %s %d" % (z.name, label, len(made) + 1))
        oz.tags.update({"office", it["kind"], "parent_%d" % z.id})
        side = OPP[it["door"]]                       # from the room cell toward the structure
        room_cells = sorted(n for n, _ in _faces(cells, it["door"]))
        mid = room_cells[len(room_cells) // 2]
        if it["kind"] == "garage":
            l = b.link_zones(z, oz, kind="open", width=len(room_cells), edge=(mid, side))
        else:
            l = b.link_zones(z, oz, kind="door", edge=(mid, side))
        if l is None or l.edge != (mid, side):
            raise RuntimeError("office link failed")
        made.append(oz.id)
    return made


def carve(b, rooms, entries: Dict[int, Tuple[Cell, str]], rng, chance: float = 0.8, mix: str = "") -> Dict[int, Dict]:
    """Add interior structures to gauntlet combat rooms. entries: zone id -> (entry door cell, side out of
    the room). Returns {room id: {"pattern", "offices": [zone ids], "blocks": [(x0, y0, w, h, height)]}}."""
    weights = parse_mix(mix)
    out = {}
    for z in rooms:
        if z.id not in entries or not rng.chance(chance):
            continue
        entry = entries[z.id]
        F = Frame(entry[0], entry[1])
        keep = _protected(b, z, entry)
        pool = [(k, w) for k, w in sorted(weights.items()) if k in PATTERNS]
        order = []
        while pool:
            pick = rng.weighted(pool)
            order.append(pick)
            pool = [p for p in pool if p[0] != pick]
        for name in order:
            done = False
            for _ in range(12):
                plan = PATTERNS[name](b, z, F, rng)
                if plan is None:
                    break
                if not _valid(z, plan, keep, entry):
                    continue
                snap = (len(b.zones), len(b.links), len(b.fillers), set(z.cells), dict(b.owner), set(b.link_cells))
                nf = len(b.fillers)
                try:
                    offices = _commit(b, z, plan)
                except RuntimeError:
                    del b.links[snap[1]:]
                    while len(b.zones) > snap[0]:
                        b.zones.pop()
                    del b.fillers[snap[2]:]
                    z.cells = snap[3]
                    b.owner = snap[4]
                    b.link_cells = snap[5]
                    continue
                out[z.id] = {"pattern": name, "offices": offices, "blocks": [list(f) for f in b.fillers[nf:]]}
                z.tags.add("structures_" + name)
                done = True
                break
            if done:
                break
    return out
