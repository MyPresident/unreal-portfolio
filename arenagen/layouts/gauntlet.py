"""GAUNTLET - a stage of a roguelike run: start room -> N combat rooms -> shop (or boss) -> exit,
joined by short ENCLOSED hallways that always bend (Z or L), so no hallway shows the next room
before you walk in. Optional dead-end side rooms hang off some combat rooms (they open only
after that room is cleared, so they never bypass an encounter).

Rooms sit in slots of a macro grid (one room per slot, a self-avoiding walk through the slots);
the grid is sized from settings.rounds (see GenSettings.grid_dims). Each combat room is one
encounter / wave; the order is the walk order (progression.py turns it into the run data)."""
from typing import List, Optional, Tuple

from ..model import Zone, Cell, OPP, step
from .common import Builder

SLOT = 13              # cells per macro slot (room <= 9 cells + >= 4 cells of hallway space)


def _combat_cells(s):
    """Combat room side range from settings.combat_cells ("min-max,big", cells of 4 m). Default "6-8,9" = 24-32 m,
    36 m when the openness roll hits. Clamped to 4..9 so a room always fits its macro slot with hallway space."""
    try:
        rng_part, _, big = str(getattr(s, "combat_cells", "6-8,9")).partition(",")
        lo, _, hi = rng_part.partition("-")
        lo, hi = int(lo), int(hi or lo)
        hb = int(big) if big.strip() else hi
    except ValueError:
        lo, hi, hb = 6, 8, 9
    lo = max(4, min(lo, 9))
    hi = max(lo, min(hi, 9))
    return lo, hi, max(hi, min(hb, 9))
MDIR = {"E": (1, 0), "W": (-1, 0), "N": (0, 1), "S": (0, -1)}


def macro_dims(rounds: int, end: str = "shop") -> Tuple[int, int]:
    slots = rounds + 2 + (1 if end == "boss" else 0)          # start + rounds + shop/boss (+ shop after boss)
    cols = 3 if slots <= 9 else 4
    rows = max(2, -(-(slots + 2) // cols))                      # 2 spare slots for side rooms / turns
    return cols, rows


def grid_dims(rounds: int, end: str = "shop") -> Tuple[int, int]:
    cols, rows = macro_dims(rounds, end)
    return cols * SLOT + 2, rows * SLOT + 2


def _walk(rng, cols, rows, n) -> Optional[List[Tuple[int, int]]]:
    """Random self-avoiding walk of n macro cells (prefers turns, so the chain snakes)."""
    starts = [(x, y) for x in range(cols) for y in range(rows) if x in (0, cols - 1) or y in (0, rows - 1)]
    for _ in range(200):
        path = [rng.choice(starts)]
        seen = {path[0]}
        ok = True
        while len(path) < n:
            x, y = path[-1]
            opts = []
            for d, (dx, dy) in MDIR.items():
                q = (x + dx, y + dy)
                if 0 <= q[0] < cols and 0 <= q[1] < rows and q not in seen:
                    # keep going straight sometimes, turn more often
                    straight = len(path) >= 2 and (q[0] - x, q[1] - y) == (x - path[-2][0], y - path[-2][1])
                    free_after = sum(1 for (ex, ey) in MDIR.values()
                                     if 0 <= q[0] + ex < cols and 0 <= q[1] + ey < rows and (q[0] + ex, q[1] + ey) not in seen)
                    opts.append((q, (0.8 if straight else 1.4) * (0.2 + free_after)))
            if not opts:
                ok = False
                break
            q = rng.weighted(opts)
            path.append(q)
            seen.add(q)
        if ok:
            return path
    return None


def _room_rect(b: Builder, slot, w, h, toward=()):
    """Room position inside its slot, pushed against the slot sides that face its chain neighbours
    (2 cells of margin), so the hallways between rooms stay short (about 4 cells + the bend)."""
    m = b.margin
    sx0, sy0 = m + slot[0] * SLOT, m + slot[1] * SLOT
    lo_x, hi_x = sx0 + 2, sx0 + SLOT - w - 2
    lo_y, hi_y = sy0 + 2, sy0 + SLOT - h - 2
    if "E" in toward and "W" not in toward:
        lo_x = hi_x
    elif "W" in toward and "E" not in toward:
        hi_x = lo_x
    if "N" in toward and "S" not in toward:
        lo_y = hi_y
    elif "S" in toward and "N" not in toward:
        hi_y = lo_y
    return b.rng.randint(lo_x, hi_x), b.rng.randint(lo_y, hi_y)


def _add_room(b: Builder, kind, slot, w, h, name, notch=False, toward=()) -> Optional[Zone]:
    for _ in range(12):
        x0, y0 = _room_rect(b, slot, w, h, toward)
        cells = set(b.rect_cells(x0, y0, w, h))
        if notch and w >= 7 and h >= 7:
            # L-shaped room: cut a corner block (never the whole side)
            nw, nh = b.rng.randint(2, 3), b.rng.randint(2, 3)
            cx = x0 if b.rng.chance(0.5) else x0 + w - nw
            cy = y0 if b.rng.chance(0.5) else y0 + h - nh
            cells -= set(b.rect_cells(cx, cy, nw, nh))
        if b.free(cells):
            return b.add_zone(kind, cells, 0, walled=True, roofed=False, name=name)
    return None


def _side_span(z: Zone, side: str):
    """Cells along one side of a zone: (door cell, coordinate along the side)."""
    x0, y0, x1, y1 = z.bbox()
    out = []
    for c in sorted(z.cells):
        n = step(c, side)
        if n in z.cells:
            continue
        if side in ("E", "W") and (c[0] == (x1 if side == "E" else x0)):
            out.append(c)
        if side in ("N", "S") and (c[1] == (y1 if side == "N" else y0)):
            out.append(c)
    return out


def _door_options(z: Zone, side: str, used: List[Cell]) -> List[Cell]:
    """Door cells on a side: not in the corners, not next to another door."""
    span = _side_span(z, side)
    if len(span) <= 2:
        return span
    inner = span[1:-1]
    return [c for c in inner if all(abs(c[0] - u[0]) + abs(c[1] - u[1]) > 2 for u in used)] or inner


def _hall_cells(a_cell: Cell, b_cell: Cell, side: str, rng) -> Optional[List[Cell]]:
    """Cells of a bent hallway from the cell outside a_cell (towards `side`) to the cell
    outside b_cell (towards OPP[side]). Z bend in the middle; the two door rows differ."""
    out_a = step(a_cell, side)
    out_b = step(b_cell, OPP[side])
    horiz = side in ("E", "W")
    ax, ay = out_a
    bx, by = out_b
    if horiz:
        lo, hi = sorted((ax, bx))
        if hi - lo < 2:
            return None
        xm = rng.randint(lo + 1, hi - 1)
        cells = []
        rng_x = range(ax, xm + 1) if ax <= xm else range(ax, xm - 1, -1)
        cells += [(x, ay) for x in rng_x]
        ystep = 1 if by >= ay else -1
        cells += [(xm, y) for y in range(ay + ystep, by + ystep, ystep)] if by != ay else []
        rng_x2 = range(xm, bx + 1) if xm <= bx else range(xm, bx - 1, -1)
        cells += [(x, by) for x in rng_x2]
    else:
        lo, hi = sorted((ay, by))
        if hi - lo < 2:
            return None
        ym = rng.randint(lo + 1, hi - 1)
        cells = []
        rng_y = range(ay, ym + 1) if ay <= ym else range(ay, ym - 1, -1)
        cells += [(ax, y) for y in rng_y]
        xstep = 1 if bx >= ax else -1
        cells += [(x, ym) for x in range(ax + xstep, bx + xstep, xstep)] if bx != ax else []
        rng_y2 = range(ym, by + 1) if ym <= by else range(ym, by - 1, -1)
        cells += [(bx, y) for y in rng_y2]
    seen = []
    for c in cells:
        if c not in seen:
            seen.append(c)
    return seen


def _connect(b: Builder, za: Zone, zb: Zone, side: str, used, name) -> Optional[Zone]:
    """Hallway from za (door on `side`) to zb (door on the opposite side), always with a bend."""
    opts_a = _door_options(za, side, used.setdefault(za.id, []))
    opts_b = _door_options(zb, OPP[side], used.setdefault(zb.id, []))
    pairs = []
    for ca in opts_a:
        for cb in opts_b:
            off = abs(ca[1] - cb[1]) if side in ("E", "W") else abs(ca[0] - cb[0])
            if off >= 2:                      # the bend hides one door from the other
                pairs.append(((ca, cb), 3.0 if off <= 3 else 0.6))     # a short dogleg, not a long detour
    for _ in range(min(30, len(pairs))):
        (ca, cb) = b.rng.weighted(pairs)
        cells = _hall_cells(ca, cb, side, b.rng)
        if not cells or not b.free(cells):
            continue
        snap = (len(b.links), set(b.link_cells), dict(b.reserved))
        hall = b.add_zone("corridor", cells, 0, walled=True, roofed=True, name=name)
        hall.tags.add("hall")
        la = b.link_zones(za, hall, kind="door", edge=(ca, side))
        lb = b.link_zones(hall, zb, kind="door", edge=(step(cb, OPP[side]), side))
        if la is None or lb is None or la.edge != (ca, side) or lb.edge != (step(cb, OPP[side]), side):
            del b.links[snap[0]:]                 # roll the hallway back completely
            b.link_cells, b.reserved = snap[1], snap[2]
            b.remove_zone(hall)
            continue
        used[za.id].append(ca)
        used[zb.id].append(cb)
        b.entries = getattr(b, "entries", {})
        b.entries.setdefault(zb.id, (cb, OPP[side]))      # the door zb is entered through (cell, side out of zb)
        return hall
    return None


def _attach_side(b: Builder, host: Zone, used, k) -> Optional[Zone]:
    """A small dead-end room off a free side of `host`, joined by a short bent hallway."""
    x0, y0, x1, y1 = host.bbox()
    for side in b.rng.shuffle(["N", "E", "S", "W"]):
        w, h = b.rng.randint(3, 4), b.rng.randint(3, 4)
        gap = 3
        for _ in range(8):
            if side == "E":
                rx, ry = x1 + 1 + gap, b.rng.randint(y0 - 1, y1 - h + 1)
            elif side == "W":
                rx, ry = x0 - gap - w, b.rng.randint(y0 - 1, y1 - h + 1)
            elif side == "N":
                rx, ry = b.rng.randint(x0 - 1, x1 - w + 1), y1 + 1 + gap
            else:
                rx, ry = b.rng.randint(x0 - 1, x1 - w + 1), y0 - gap - h
            cells = b.rect_cells(rx, ry, w, h)
            # keep a 1-cell ring free around the side room (no wall sharing with other rooms)
            ring = [c for c in b.rect_cells(rx - 1, ry - 1, w + 2, h + 2) if c not in cells]
            if not b.free(cells) or any(c in b.owner for c in ring if b.in_bounds(c)):
                continue
            z = b.add_zone("side", cells, 0, walled=True, roofed=False, name="Side room %d" % k)
            z.tags.add("side")
            hall = _connect(b, host, z, side, used, "Side hall %d" % k)
            if hall is None:
                b.remove_zone(z)
                continue
            hall.tags.add("side_hall")
            return z
    return None


def build(b: Builder):
    s, rng = b.s, b.rng
    rounds = max(1, int(getattr(s, "rounds", 5)))
    end = getattr(s, "stage_end", "shop")
    cols, rows = macro_dims(rounds, end)
    order = ["start"] + ["combat"] * rounds + (["boss", "shop"] if end == "boss" else ["shop"])
    walk = _walk(rng, cols, rows, len(order))
    if walk is None:
        return {}
    zones: List[Zone] = []
    r = 0
    dname = {(1, 0): "E", (-1, 0): "W", (0, 1): "N", (0, -1): "S"}
    for i, (kind, slot) in enumerate(zip(order, walk)):
        toward = []
        for j in (i - 1, i + 1):
            if 0 <= j < len(walk):
                toward.append(dname[(walk[j][0] - slot[0], walk[j][1] - slot[1])])
        if kind == "start":
            z = _add_room(b, "spawn", slot, 4, 4, "Start", toward=toward)
        elif kind == "combat":
            r += 1
            big = 0.35 + 0.5 * s.openness
            lo, hi, hi_big = _combat_cells(s)
            w = rng.randint(lo, hi_big if rng.chance(big) else hi)
            h = rng.randint(lo, hi_big if rng.chance(big) else hi)
            z = _add_room(b, "arena", slot, w, h, "Room %d" % r, notch=rng.chance(0.3), toward=toward)
            if z is not None:
                z.tags.add("gauntlet")
        elif kind == "boss":
            z = _add_room(b, "boss", slot, 9, 9, "Boss", toward=toward)
            if z is not None:
                z.tags.update({"gauntlet", "boss"})
        else:
            z = _add_room(b, "shop", slot, 6, 5, "Shop", toward=toward)
        if z is None:
            return {}
        zones.append(z)
    used = {}
    halls = []
    for i in range(len(zones) - 1):
        a, c = walk[i], walk[i + 1]
        dx, dy = c[0] - a[0], c[1] - a[1]
        side = {(1, 0): "E", (-1, 0): "W", (0, 1): "N", (0, -1): "S"}[(dx, dy)]
        hall = _connect(b, zones[i], zones[i + 1], side, used, "Hall %d" % (i + 1))
        if hall is None:
            return {}
        halls.append(hall.id)
    # stage exit: a small room behind the shop (the transition to the next stage / section)
    shop = zones[-1]
    ext = None
    x0, y0, x1, y1 = shop.bbox()
    for side in rng.shuffle(["N", "E", "S", "W"]):
        for _ in range(10):
            w, h = 3, 3
            if side == "E":
                rx, ry = x1 + 4, rng.randint(y0 - 1, y1 - 1)
            elif side == "W":
                rx, ry = x0 - 4 - w, rng.randint(y0 - 1, y1 - 1)
            elif side == "N":
                rx, ry = rng.randint(x0 - 1, x1 - 1), y1 + 4
            else:
                rx, ry = rng.randint(x0 - 1, x1 - 1), y0 - 4 - h
            cells = b.rect_cells(rx, ry, w, h)
            if not b.free(cells):
                continue
            ext = b.add_zone("extraction", cells, 0, walled=True, roofed=False, name="Exit")
            if _connect(b, shop, ext, side, used, "Exit hall") is None:
                b.remove_zone(ext)
                ext = None
                continue
            break
        if ext is not None:
            break
    if ext is None:
        return {}
    # optional side rooms (dead ends, opened after their room is cleared)
    sides = []
    chance = float(getattr(s, "side_rooms", 0.35))
    k = 0
    for z in zones:
        if z.kind not in ("arena",) or not rng.chance(chance):
            continue
        k += 1
        sz = _attach_side(b, z, used, k)
        if sz is not None:
            sz.tags.add("parent_%d" % z.id)
            sides.append(sz.id)
    # buildings inside the combat rooms (never the boss room: the boss needs the floor), lanes between them
    from .. import structures as ST
    built = ST.carve(b, [z for z in zones if z.kind == "arena"], getattr(b, "entries", {}), rng.sub("structures"),
                     float(getattr(s, "structures", 0.8)), str(getattr(s, "structure_mix", "")))
    info = {"chain": [z.id for z in zones] + [ext.id], "halls": halls, "sides": sides, "walk": walk, "structures": built}
    b.gauntlet = info
    return info
