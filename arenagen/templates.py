"""Zone interior templates: the hand-authored combat patterns the macro layout
picks from. Each template is a function(ctx) -> bool (False = could not apply
here, try the next candidate). Templates write geometry (Placements) and the
walkability model (World) through the Ctx helpers, and never touch cells that
links need (ctx.protected)."""
from typing import Dict, List, Optional, Set, Tuple

from .footprint import footprint_cells
from .model import Cell, DIRS, OPP, ORDER, PERP, SIDE_ROT, step, Placement

ROOF_COVERS = [  # (variant, size, high, kit, weight)
    ("roof_tank", (4.2, 3.4, 4.0), True, "roof_tank", 1.5),
    ("roof_dome", (3.5, 3.5, 3.0), True, "roof_dome", 1.0),
    ("roof_exhaust", (1.8, 0.8, 1.6), False, "roof_exhaust", 2.0),
    ("ac_unit", (1.6, 1.2, 1.1), False, "ac_unit", 2.0),
    ("stairhead", (2.6, 2.6, 2.8), True, "stairhead", 1.0),
    ("antenna_base", (1.2, 1.2, 1.0), False, "antenna_base", 1.0),
]


class Ctx:
    def __init__(self, gen, zone, rng):
        self.g = gen
        self.z = zone
        self.rng = rng
        self.s = gen.s
        self.th = gen.theme
        self.w = gen.world
        self.cs = gen.s.cell_size
        self.fh = gen.s.floor_height
        self.protected: Set[Cell] = set()
        self.slope: Set[Cell] = set()          # cells carrying stairs / ramps (no cover, no raising)
        self.entry_states: List[Tuple[int, int, int]] = []
        self.covers: List[Tuple[Placement, List[Tuple[Cell, int]]]] = []
        self.raised: Dict[Cell, Tuple[int, str]] = {}
        z = zone
        for l in gen.b.links_of(z.id):
            cell, side = l.edge
            if l.a == z.id:
                self.protected.add(cell)
                inward = step(cell, OPP[side])
                if inward in z.cells:
                    self.protected.add(inward)
                for r in l.cells:
                    self.protected.add(r)
                    self.slope.add(r)
                    behind = step(r, OPP[side])
                    if behind in z.cells:
                        self.protected.add(behind)
                base = z.plane + (0 if not l.cells else (len(l.cells) // (2 if l.kind == "ramp" else 1) - 1 if l.kind in ("stairs", "ramp") else 0))
                self.entry_states.append((cell[0], cell[1], z.plane if l.kind in ("door", "open", "ladder", "jump_pad") else base))
            else:
                mine = l.target if l.target is not None else step(cell, side)
                if l.kind == "stairs_in":
                    for r in l.cells:                       # the sunken stairs cell inside this zone
                        self.protected.add(r)
                        self.slope.add(r)
                self.protected.add(mine)
                inward = step(mine, side)
                if inward in z.cells:
                    self.protected.add(inward)
                self.entry_states.append((mine[0], mine[1], z.plane))
        if not self.entry_states:
            c = sorted(z.cells)[0]
            self.entry_states.append((c[0], c[1], z.plane))

    # ---------------------------------------------------------------- queries
    def cells(self) -> List[Cell]:
        return sorted(self.z.cells)

    def interior(self) -> List[Cell]:
        return [c for c in self.cells() if all(step(c, s) in self.z.cells for s in ORDER)]

    def bbox(self):
        return self.z.bbox()

    def size(self):
        return self.z.size()

    def plane_of(self, c: Cell) -> int:
        return self.z.plane_at(c)

    def pos(self, c: Cell, plane: int, dz: float = 0.0):
        return ((c[0] + 0.5) * self.cs, (c[1] + 0.5) * self.cs, plane * self.fh + dz)

    def free(self, c: Cell, plane: Optional[int] = None) -> bool:
        if c not in self.z.cells or c in self.protected or c in self.slope:
            return False
        p = self.plane_of(c) if plane is None else plane
        return self.w.walkable(c, p)

    def free_group(self, cells, plane=None) -> bool:
        return all(self.free(c, plane) for c in cells)

    def is_lane(self, c: Cell, plane: Optional[int] = None) -> bool:
        """A 1-cell-wide lane (between buildings / along a wall): blocked on two opposite sides.
        Cover there would close the lane instead of covering it."""
        p = self.plane_of(c) if plane is None else plane

        def shut(sd):
            n = step(c, sd)
            return n not in self.z.cells or self.w.wall_at(c, p, sd) or not self.w.walkable(n, p)
        return (shut("N") and shut("S")) or (shut("E") and shut("W"))

    def near_protected(self, c: Cell, r: int = 1) -> bool:
        """Within Manhattan distance r of a cell that a link needs (door cell, stairs run...)."""
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if abs(dx) + abs(dy) <= r and (c[0] + dx, c[1] + dy) in self.protected:
                    return True
        return False

    # ---------------------------------------------------------------- geometry
    def place(self, module, c: Optional[Cell] = None, plane: int = 0, size=None, rot: float = 0.0,
              pos=None, kit: str = "", variant: str = "", dz: float = 0.0) -> Placement:
        if pos is None:
            pos = self.pos(c, plane, dz)
        if size is None:
            size = (self.cs, self.cs, 0.3)
        p = Placement(module, tuple(pos), tuple(size), rot, self.z.id, plane, kit, variant)
        self.g.placements.append(p)
        return p

    def cover(self, c: Cell, plane: Optional[int] = None, high: Optional[bool] = None,
              rot: Optional[float] = None, kinds=None) -> bool:
        p = self.plane_of(c) if plane is None else plane
        if not self.free(c, p):
            return False
        if any(step(c, sd) in self.slope or step(c, sd) in self.protected for sd in ORDER):
            return False            # big cover meshes overhang their cell: never next to stairs or an entrance
        kinds = kinds if kinds is not None else self.th.covers
        pool = [k for k in kinds if (high is None or k.high == high)]
        if not pool:
            pool = list(kinds)
        k = self.rng.weighted([(x, x.weight) for x in pool])
        rot = (self.rng.choice([0.0, 90.0]) if rot is None else rot)
        # Anchor on a tile centre; reserve every tile touched by the actual rotated
        # mesh, including long-axis Y meshes (vans), rather than k.cells hints.
        cx, cy = (c[0] + 0.5) * self.cs, (c[1] + 0.5) * self.cs
        cells = sorted(footprint_cells((cx, cy), k.size, rot, self.cs, margin=0.25))
        if not all(self.free(x, p) and self.plane_of(x) == p
                   and not self.near_protected(x, 1) for x in cells):
            return False
        if any(self.w.has_floor(x, p + 1) and k.size[2] > self.fh - 0.4 for x in cells):
            return False
        sx, sy, sz = k.size
        pl = self.place("cover_high" if k.high else "cover_low", pos=(cx, cy, p * self.fh), plane=p,
                        size=(sx, sy, sz), rot=rot, kit=k.kit, variant=k.variant)
        for x in cells:
            self.w.block(x, p, sight=k.high)
        self.covers.append((pl, [(x, p) for x in cells]))
        return True

    def remove_last_cover(self) -> bool:
        if not self.covers:
            return False
        pl, cells = self.covers.pop()
        if pl in self.g.placements:
            self.g.placements.remove(pl)
        for c, p in cells:
            self.w.unblock(c, p)
        return True

    def pillar(self, c: Cell, plane: Optional[int] = None, h: Optional[float] = None, size: float = 1.0) -> bool:
        p = self.plane_of(c) if plane is None else plane
        if not self.free(c, p):
            return False
        h = h or (self.fh if not self.z.roofed else self.fh)
        self.place("pillar", c, p, size=(size, size, h), kit=self.th.kit.get("pillar", ""))
        self.w.block(c, p, sight=True)
        return True

    def raise_cells(self, cells, dplane: int = 1, support: str = "solid", allow_protected: bool = False):
        """Raise cells by dplane planes. 'solid' removes the floor below (a block); 'catwalk'
        keeps it, so with allow_protected a catwalk may pass over link/door cells."""
        z = self.z
        for c in cells:
            if c in self.slope:
                continue
            if c in self.protected and not (allow_protected and support == "catwalk"):
                continue
            np_ = z.plane + dplane
            if support == "solid":
                for q in list(self.w.floor.get(c, ())):
                    if q < np_:
                        self.w.remove_floor(c, q)
            self.w.add_floor(c, np_)
            z.sub_planes[c] = np_
            self.raised[c] = (dplane, support)
            self.g.cell_support[(c, np_)] = support

    def _run_clear(self, cells, side, p, top) -> bool:
        """Space rules for a stairs/ramp run (cells bottom->top, ascending toward `side`):
        two open floor cells in front of the foot, no door/opening within one cell of the run,
        its foot or its landing, and a landing that leads somewhere (not straight into a wall)."""
        foot = step(cells[0], OPP[side])
        foot2 = step(foot, OPP[side])
        for f in (foot, foot2):
            if f not in self.z.cells or f in self.slope or not self.w.walkable(f, p):
                return False
        if self.w.wall_at(foot, p, side) or self.w.wall_at(foot2, p, side):
            return False
        for x in list(cells) + [foot]:
            if x in self.protected or self.near_protected(x, 1):
                return False
        if top in self.protected:
            return False
        # landing: the cell after it (straight on) or one of its sides must be walkable at p+1
        onward = 0
        for sd in (side,) + PERP[side]:
            q = step(top, sd)
            if self.w.walkable(q, p + 1) and not self.w.wall_at(top, p + 1, sd):
                onward += 1
        return onward >= 1

    def stairs(self, c: Cell, side: str, p: int) -> bool:
        """Stairs occupying cell c at plane p, ascending toward `side` into step(c, side) at p+1."""
        n = step(c, side)
        if c in self.protected or c in self.slope or c not in self.z.cells:
            return False
        if not self.w.has_floor(n, p + 1):
            return False
        if not self._run_clear([c], side, p, n):
            return False
        self.w.add_floor(c, p)
        self.w.remove_floor(c, p + 1)
        self.w.unblock(c, p)
        self.w.connect((c[0], c[1], p), (n[0], n[1], p + 1))
        self.place("stairs", c, p, size=(self.cs - 1.0, self.cs, self.fh), rot=SIDE_ROT[side], kit="stairs_4m")
        self.slope.add(c)
        self.g.slope_cells.add((c, p))
        # keep the foot of the stairs and the landing clear of cover and props
        self.protected.add(step(c, OPP[side]))
        self.protected.add(n)
        return True

    def ramp(self, c0: Cell, side: str, p: int) -> bool:
        """Two-cell ramp c0 -> c1 ascending toward `side`; lands on step(c0, side, 2) at p+1."""
        c1 = step(c0, side)
        top = step(c0, side, 2)
        for c in (c0, c1):
            if c in self.protected or c in self.slope or c not in self.z.cells:
                return False
        if not self.w.has_floor(top, p + 1):
            return False
        if not self._run_clear([c0, c1], side, p, top):
            return False
        for c in (c0, c1):
            self.w.add_floor(c, p)
            self.w.remove_floor(c, p + 1)
            self.w.unblock(c, p)
            self.slope.add(c)
            self.g.slope_cells.add((c, p))
        self.w.connect((c1[0], c1[1], p), (top[0], top[1], p + 1))
        x = (c0[0] + c1[0] + 1) / 2.0 * self.cs
        y = (c0[1] + c1[1] + 1) / 2.0 * self.cs
        self.place("ramp", pos=(x, y, p * self.fh), plane=p, size=(self.cs - 1.0, 2 * self.cs, self.fh),
                   rot=SIDE_ROT[side], kit="ramp_8m")
        self.protected.add(step(c0, OPP[side]))
        self.protected.add(top)
        return True

    def jump_pad(self, c: Cell, target: Cell, p: int, q: int) -> bool:
        if "jump_pad" not in self.s.allowed_connectors():
            return False
        if not self.free(c, p) or not self.w.walkable(target, q):
            return False
        self.w.connect((c[0], c[1], p), (target[0], target[1], q), both=False)
        self.place("jump_pad", c, p, size=(2.0, 2.0, 0.3), kit="jump_pad")
        self.protected.add(c)
        self.g.markers_extra.append(("jump", self.pos(c, p), self.pos(target, q)))
        return True

    def ladder(self, c: Cell, side: str, p: int, q: int) -> bool:
        if "ladder" not in self.s.allowed_connectors():
            return False
        n = step(c, side)
        if not self.w.has_floor(c, p) or not self.w.has_floor(n, q):
            return False
        self.w.connect((c[0], c[1], p), (n[0], n[1], q))
        self.w.walls.discard((n[0], n[1], q, OPP[side]))
        self.w.no_drop.discard((n[0], n[1], q, OPP[side]))
        dx, dy = DIRS[side]
        x = (c[0] + 0.5) * self.cs + dx * (self.cs / 2 - 0.25)
        y = (c[1] + 0.5) * self.cs + dy * (self.cs / 2 - 0.25)
        self.place("ladder", pos=(x, y, p * self.fh), plane=p, size=(0.8, 0.3, (q - p) * self.fh),
                   rot=SIDE_ROT[side], kit=self.th.kit.get("ladder", ""))
        self.protected.add(c)
        self.g.ladder_edges.add((n, q, OPP[side]))
        return True

    def railing(self, c: Cell, p: int, side: str):
        if (c[0], c[1], p, side) in self.w.no_drop:
            return
        self.w.railing(c, p, side)
        dx, dy = DIRS[side]
        x = (c[0] + 0.5) * self.cs + dx * (self.cs / 2 - 0.08)
        y = (c[1] + 0.5) * self.cs + dy * (self.cs / 2 - 0.08)
        self.place("railing", pos=(x, y, p * self.fh), plane=p, size=(self.cs, 0.15, 1.1),
                   rot=SIDE_ROT[side], kit=self.th.kit.get("railing", ""))
        self.g.rail_edges.add((c, p, side))

    def rail_raised(self, cells, gaps: int = 1, skip_edges=()):
        """Railings around a raised area wherever the neighbour is lower; leaves `gaps` drop gaps."""
        edges = []
        cs = set(cells)
        for c in sorted(cs):
            p = self.plane_of(c)
            for side in ORDER:
                n = step(c, side)
                if n in cs or (c, side) in skip_edges:
                    continue
                if n not in self.z.cells:
                    continue   # zone boundary: handled by the boundary builder
                if self.plane_of(n) < p and not self.w.has_floor(n, p):
                    edges.append((c, p, side))
        edges = self.rng.shuffle(edges)
        for i, (c, p, side) in enumerate(edges):
            if i < gaps:
                self.g.drop_edges.add((c, p, side))
                continue
            self.railing(c, p, side)

    # ---------------------------------------------------------------- validation
    def local_ok(self, min_frac: float = 1.0) -> bool:
        """BFS inside this zone from its entrances; every protected cell and >= min_frac of
        walkable states must be reachable."""
        zc = self.z.cells
        states = set()
        for c in zc:
            for p in self.w.floor.get(c, ()):
                if self.w.walkable(c, p):
                    states.add((c[0], c[1], p))
        if not states:
            return True
        entries = [s for s in self.entry_states if s in states]
        if not entries:
            # entrance at a different plane (stairs cells): fall back to any entry cell state
            entries = [s for s in states if (s[0], s[1]) in self.protected] or [sorted(states)[0]]
        # BFS from ONE entrance: every other entrance must be reachable from it, so the zone
        # never splits into parts that only connect through the outside.
        start = entries[0]
        seen = {start}
        stack = [start]
        while stack:
            st = stack.pop()
            for nb in self.w.neighbors(st):
                if nb in states and nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        for e in entries:
            if e not in seen:
                return False
        for c in self.protected:
            if c in zc:
                ok = any((c[0], c[1], p) in seen for p in self.w.floor.get(c, ()))
                if not ok and any(self.w.walkable(c, p) for p in self.w.floor.get(c, ())):
                    return False
        return len(seen) >= min_frac * len(states)

    def scatter_cover(self, density: Optional[float] = None, high_ratio: float = 0.3, cells=None,
                      kinds=None, spacing: int = 1) -> int:
        d = self.s.cover_density if density is None else density
        prob = 0.2 + 0.7 * d
        cand = cells if cells is not None else [c for c in self.cells() if not self.near_protected(c, 1)]
        cand = [c for c in cand if self.free(c) and not ("gauntlet" in self.z.tags and self.is_lane(c))]
        cand = self.rng.shuffle(cand)
        placed: List[Cell] = []
        n = 0
        for c in cand:
            if (c[0] + c[1]) % 2 == 1 and self.rng.chance(0.7):
                continue
            if any(abs(c[0] - q[0]) <= spacing and abs(c[1] - q[1]) <= spacing for q in placed):
                continue
            if not self.rng.chance(prob):
                continue
            high = self.rng.chance(high_ratio)
            if self.cover(c, high=high, kinds=kinds):
                placed.append(c)
                n += 1
                if not self.local_ok():
                    self.remove_last_cover()
                    placed.pop()
                    n -= 1
        return n


# ======================================================================= templates

def t_simple_room(ctx: Ctx) -> bool:
    cells = [c for c in ctx.cells() if not ctx.near_protected(c, 1)]
    cells = ctx.rng.shuffle(cells)
    n = 0
    for c in cells:
        if n >= 2:
            break
        if ctx.cover(c, high=False):
            n += 1
            if not ctx.local_ok():
                ctx.remove_last_cover()
                n -= 1
    return True


def t_corridor(ctx: Ctx) -> bool:
    z = ctx.z
    if len(z.cells) < 4:
        return True
    # alcove cover only where the corridor is 2 wide; a few high pieces break long sightlines
    wide = [c for c in ctx.cells() if sum(1 for s in ORDER if step(c, s) in z.cells) >= 3]
    if len(wide) >= 4:
        ctx.scatter_cover(density=ctx.s.cover_density * 0.45, high_ratio=0.3, cells=wide, spacing=2)
    return True


def t_pillar_hall(ctx: Ctx) -> bool:
    x0, y0, x1, y1 = ctx.bbox()
    w, h = ctx.size()
    if min(w, h) < 4 or max(w, h) < 5:
        return False
    stride = 3
    ox = 1 + ctx.rng.randint(0, 1)
    oy = 1 + ctx.rng.randint(0, 1)
    n = 0
    for c in ctx.interior():
        if (c[0] - x0) % stride == ox % stride and (c[1] - y0) % stride == oy % stride:
            if not ctx.near_protected(c, 1) and ctx.pillar(c, size=1.2):
                n += 1
                if not ctx.local_ok():
                    ctx.w.unblock(c, ctx.plane_of(c))
                    ctx.g.placements.pop()
                    n -= 1
    ctx.scatter_cover(high_ratio=0.15, spacing=1)
    return n > 0


def t_open_canyon(ctx: Ctx) -> bool:
    w, h = ctx.size()
    if min(w, h) < 4 or max(w, h) < 5:
        return False
    # optional raised slab with a ramp
    if ctx.z.plane + 1 < ctx.g.b.max_planes and w >= 7 and h >= 7 and ctx.rng.chance(0.7):
        _raised_slab(ctx, 2, 3)
    ctx.scatter_cover(high_ratio=0.35, spacing=1)
    return True


def _raised_slab(ctx: Ctx, sw: int, sh: int) -> bool:
    """A sw x sh raised block somewhere in the interior with a ramp (2 cells) leading up."""
    inter = ctx.interior()
    cand = []
    for c in inter:
        cells = [(c[0] + i, c[1] + j) for i in range(sw) for j in range(sh)]
        if all(x in inter and not ctx.near_protected(x, 1) and ctx.free(x) for x in cells):
            cand.append(cells)
    cand = ctx.rng.shuffle(cand)
    for cells in cand[:12]:
        # ramp: 2 cells outside one side, straight, free
        for side in ctx.rng.shuffle(ORDER):
            edge_cells = [c for c in cells if step(c, side) not in cells]
            for ec in ctx.rng.shuffle(edge_cells):
                r1 = step(ec, side)
                r0 = step(ec, side, 2)
                if ctx.free(r0) and ctx.free(r1) and not ctx.near_protected(r0, 1) and not ctx.near_protected(r1, 1):
                    ctx.raise_cells(cells, 1, "solid")
                    if ctx.ramp(r0, OPP[side], ctx.z.plane):
                        ctx.rail_raised(cells, gaps=1, skip_edges={(ec, side)})
                        if ctx.local_ok():
                            return True
                    return False
    return False


def t_split_level(ctx: Ctx) -> bool:
    z = ctx.z
    if z.plane + 1 >= ctx.g.b.max_planes:
        return False
    x0, y0, x1, y1 = ctx.bbox()
    w, h = ctx.size()
    if w < 6 or h < 6:
        return False
    options = []
    for axis in ("x", "y"):
        L = w if axis == "x" else h
        for frac in (0.5, 0.4, 0.33):
            k = max(2, int(round(L * frac)))
            for lo_side in (True, False):
                if axis == "x":
                    cells = [c for c in ctx.cells() if (c[0] - x0 < k) == lo_side]
                else:
                    cells = [c for c in ctx.cells() if (c[1] - y0 < k) == lo_side]
                if cells and not any(c in ctx.protected or c in ctx.slope for c in cells):
                    options.append((len(cells), axis, cells))
    if not options:
        return False
    options.sort(key=lambda t: -t[0])
    _, axis, raised = options[0] if ctx.rng.chance(0.6) else ctx.rng.choice(options[:3])
    rs = set(raised)
    ctx.raise_cells(raised, 1, "solid")
    # connectors along the divide
    lower_edge = []
    for c in sorted(rs):
        for side in ORDER:
            n = step(c, side)
            if n in z.cells and n not in rs:
                lower_edge.append((n, OPP[side]))   # lower cell, side pointing to raised
    lower_edge = sorted(set(lower_edge))
    made = 0
    skip = set()
    # ramp in the middle
    mid = lower_edge[len(lower_edge) // 2:] + lower_edge[: len(lower_edge) // 2]
    for n, side in mid:
        r1 = n
        r0 = step(n, OPP[side])
        if ctx.free(r0) and ctx.free(r1) and not ctx.near_protected(r0) and not ctx.near_protected(r1):
            if ctx.ramp(r0, side, z.plane):
                skip.add((step(n, side), OPP[side]))
                made += 1
                break
    # stairs near an end
    for n, side in ctx.rng.shuffle(lower_edge):
        if ctx.free(n) and not ctx.near_protected(n):
            if ctx.stairs(n, side, z.plane):
                skip.add((step(n, side), OPP[side]))
                made += 1
                break
    if ctx.th.vertical.get("jump_pad", 0) > 0 and ctx.rng.chance(0.6):
        for n, side in ctx.rng.shuffle(lower_edge):
            t = step(n, side)
            if ctx.free(n) and not ctx.near_protected(n) and t in rs and ctx.w.walkable(t, z.plane + 1):
                if ctx.jump_pad(n, t, z.plane, z.plane + 1):
                    break
    if made == 0:
        return False
    ctx.rail_raised(raised, gaps=2, skip_edges=skip)
    ctx.scatter_cover(high_ratio=0.25)
    return ctx.local_ok()


def t_pit_catwalk(ctx: Ctx) -> bool:
    z = ctx.z
    if z.plane + 1 >= ctx.g.b.max_planes:
        return False
    x0, y0, x1, y1 = ctx.bbox()
    w, h = ctx.size()
    if w < 6 or h < 6:
        return False
    ring = [c for c in ctx.cells() if c[0] in (x0, x1) or c[1] in (y0, y1)]
    inner_ring = [c for c in ctx.cells() if c not in ring and (c[0] in (x0 + 1, x1 - 1) or c[1] in (y0 + 1, y1 - 1))]
    ctx.raise_cells([c for c in ring if c not in ctx.slope], 1, "catwalk", allow_protected=True)
    rs = set(c for c in ring if c in ctx.raised)
    # stairs from the pit up onto the catwalk (2-3), on different sides
    made = 0
    skip = set()
    sides_used = set()
    for c in ctx.rng.shuffle(inner_ring):
        if made >= (3 if w >= 8 else 2):
            break
        for side in ORDER:
            n = step(c, side)
            if n in rs and side not in sides_used and ctx.free(c) and not ctx.near_protected(c):
                if ctx.stairs(c, side, z.plane):
                    skip.add((n, OPP[side]))
                    sides_used.add(side)
                    made += 1
                    break
    if made == 0:
        return False
    # railings on the inner edge of the catwalk, with drop gaps
    ctx.rail_raised(sorted(rs), gaps=2 + (1 if w >= 8 else 0), skip_edges=skip)
    ctx.scatter_cover(high_ratio=0.3, cells=[c for c in ctx.interior() if c not in rs and not ctx.near_protected(c)])
    return ctx.local_ok()


def t_overlook_tower(ctx: Ctx) -> bool:
    z = ctx.z
    if z.plane + 1 >= ctx.g.b.max_planes:
        return False
    x0, y0, x1, y1 = ctx.bbox()
    w, h = ctx.size()
    if w < 6 or h < 6:
        return False
    t = 3 if (w >= 8 and h >= 8) else 2
    corners = [(x0 + 1, y0 + 1), (x1 - t, y0 + 1), (x0 + 1, y1 - t), (x1 - t, y1 - t)]
    for cx, cy in ctx.rng.shuffle(corners):
        cells = [(cx + i, cy + j) for i in range(t) for j in range(t)]
        if not all(c in z.cells and ctx.free(c) and not ctx.near_protected(c, 1) for c in cells):
            continue
        ctx.raise_cells(cells, 1, "solid")
        skip = set()
        made = 0
        # stairs on one side, ladder on another
        for side in ctx.rng.shuffle(ORDER):
            edge = [c for c in cells if step(c, side) not in cells and step(c, side) in z.cells]
            for ec in ctx.rng.shuffle(edge):
                n = step(ec, side)
                if made == 0 and ctx.free(n) and not ctx.near_protected(n):
                    if ctx.stairs(n, OPP[side], z.plane):
                        skip.add((ec, side))
                        made += 1
                        break
                elif made == 1 and ctx.free(n) and ctx.th.vertical.get("ladder", 0) > 0:
                    if ctx.ladder(n, OPP[side], z.plane, z.plane + 1):
                        skip.add((ec, side))
                        made += 1
                        break
            if made >= 2:
                break
        if made == 0:
            return False
        ctx.rail_raised(cells, gaps=1, skip_edges=skip)
        ctx.scatter_cover(high_ratio=0.2)
        return ctx.local_ok()
    return False


def t_cross_platform(ctx: Ctx) -> bool:
    z = ctx.z
    if z.plane + 1 >= ctx.g.b.max_planes:
        return False
    x0, y0, x1, y1 = ctx.bbox()
    w, h = ctx.size()
    if w < 7 or h < 7:
        return False
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    L = 2 if (w >= 9 and h >= 9) else 1
    plus = [(cx, cy)]
    for i in range(1, L + 1):
        plus += [(cx + i, cy), (cx - i, cy), (cx, cy + i), (cx, cy - i)]
    if not all(c in z.cells and ctx.free(c) and not ctx.near_protected(c, 1) for c in plus):
        return False
    ctx.raise_cells(plus, 1, "solid")
    ends = {"E": (cx + L, cy), "W": (cx - L, cy), "N": (cx, cy + L), "S": (cx, cy - L)}
    skip = set()
    made = 0
    sides = ctx.rng.shuffle(ORDER)
    for i, side in enumerate(sides):
        end = ends[side]
        a = step(end, side)        # first lower cell beyond the arm
        b = step(end, side, 2)
        if i < 2 and ctx.free(a) and ctx.free(b) and not ctx.near_protected(a) and not ctx.near_protected(b):
            if ctx.ramp(b, OPP[side], z.plane):
                skip.add((end, side))
                made += 1
                continue
        if ctx.free(a) and not ctx.near_protected(a):
            if ctx.stairs(a, OPP[side], z.plane):
                skip.add((end, side))
                made += 1
    if made < 2:
        return False
    ctx.rail_raised(plus, gaps=1, skip_edges=skip)
    ctx.scatter_cover(high_ratio=0.25)
    return ctx.local_ok()


def t_bridge_sump(ctx: Ctx) -> bool:
    z = ctx.z
    if z.plane + 1 >= ctx.g.b.max_planes:
        return False
    x0, y0, x1, y1 = ctx.bbox()
    w, h = ctx.size()
    if max(w, h) < 7 or min(w, h) < 5:
        return False
    along_x = w >= h
    if along_x:
        y = (y0 + y1) // 2 + ctx.rng.randint(-1, 1)
        strip = [(x, y) for x in range(x0 + 2, x1 - 1) if (x, y) in z.cells]
        ends = [((x0 + 1, y), "E"), ((x1 - 1, y), "W")]
    else:
        x = (x0 + x1) // 2 + ctx.rng.randint(-1, 1)
        strip = [(x, yy) for yy in range(y0 + 2, y1 - 1) if (x, yy) in z.cells]
        ends = [((x, y0 + 1), "N"), ((x, y1 - 1), "S")]
    if len(strip) < 3 or any(c in ctx.protected or c in ctx.slope for c in strip):
        return False
    ctx.raise_cells(strip, 1, "catwalk")
    made = 0
    skip = set()
    for c, side in ends:
        if ctx.free(c) and not ctx.near_protected(c) and ctx.stairs(c, side, z.plane):
            skip.add((step(c, side), OPP[side]))
            made += 1
    if made == 0:
        return False
    ctx.rail_raised(strip, gaps=2, skip_edges=skip)
    ctx.scatter_cover(high_ratio=0.2, cells=[c for c in ctx.cells() if c not in set(strip) and not ctx.near_protected(c)])
    return ctx.local_ok()


def t_rooftop(ctx: Ctx) -> bool:
    z = ctx.z
    if z.plane < 1:
        return False
    from .themes import CoverKind
    kinds = [CoverKind(v, s, hgh, k, wt) for v, s, hgh, k, wt in ROOF_COVERS]
    ctx.scatter_cover(high_ratio=0.3, kinds=kinds)
    return True


def t_ring_gallery(ctx: Ctx) -> bool:
    z = ctx.z
    w, h = ctx.size()
    if w < 8 or h < 8 or z.plane + 1 >= ctx.g.b.max_planes:
        return False
    if not t_pit_catwalk(ctx):
        return False
    # central monument block (high cover 2x2) to circle around
    x0, y0, x1, y1 = ctx.bbox()
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    blk = [(cx, cy), (cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1)]
    if all(ctx.free(c) and not ctx.near_protected(c) for c in blk):
        for c in blk:
            ctx.w.block(c, z.plane, sight=True)
        ctx.place("cover_high", pos=((cx + 1) * ctx.cs, (cy + 1) * ctx.cs, z.plane * ctx.fh), plane=z.plane,
                  size=(2 * ctx.cs - 0.6, 2 * ctx.cs - 0.6, 3.0), kit="monument", variant="monument")
        if not ctx.local_ok():
            for c in blk:
                ctx.w.unblock(c, z.plane)
            ctx.g.placements.pop()
    return ctx.local_ok()


def t_spire_tower(ctx: Ctx) -> bool:
    z = ctx.z
    w, h = ctx.size()
    if w < 7 or h < 7:
        return t_pillar_hall(ctx)
    mp = ctx.g.b.max_planes
    if z.plane + 1 >= mp:
        return t_pillar_hall(ctx)
    x0, y0, x1, y1 = ctx.bbox()
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    tw = 3 if w >= 8 else 2
    tower = [(cx - tw // 2 + i, cy - tw // 2 + j) for i in range(tw) for j in range(tw)]
    ring = []
    for c in ctx.cells():
        if c in tower:
            continue
        if any(abs(c[0] - t[0]) <= 1 and abs(c[1] - t[1]) <= 1 for t in tower):
            ring.append(c)
    if any(c in ctx.protected or c in ctx.slope for c in tower + ring):
        return t_pillar_hall(ctx)
    two_up = (z.plane + 2 < mp)
    ctx.raise_cells(ring, 1, "catwalk")
    ctx.raise_cells(tower, 2 if two_up else 1, "solid")
    rs = set(ring)
    ts = set(tower)
    skip = set()
    made = 0
    # stairs base -> ring (2-3)
    outer = [c for c in ctx.cells() if c not in rs and c not in ts and any(step(c, s) in rs for s in ORDER)]
    used = set()
    for c in ctx.rng.shuffle(outer):
        if made >= 3:
            break
        for side in ORDER:
            n = step(c, side)
            if n in rs and side not in used and ctx.free(c) and not ctx.near_protected(c):
                if ctx.stairs(c, side, z.plane):
                    skip.add((n, OPP[side]))
                    used.add(side)
                    made += 1
                    break
    if made == 0:
        return t_pillar_hall(ctx)
    # ring -> tower top
    tp = z.plane + (2 if two_up else 1)
    if two_up:
        # stairs on the ring ascend to tower top only if one plane apart; use ladder + jump pad for 2 planes
        got = False
        for c in ctx.rng.shuffle(sorted(rs)):
            for side in ORDER:
                n = step(c, side)
                if n in ts and c not in ctx.slope and ctx.ladder(c, side, z.plane + 1, tp):
                    skip.add((n, OPP[side]))
                    got = True
                    break
            if got:
                break
        # jump pad from the base straight to the top
        for c in ctx.rng.shuffle(outer):
            if c in ctx.slope or c in ctx.protected:
                continue
            tgt = min(sorted(ts), key=lambda t: abs(t[0] - c[0]) + abs(t[1] - c[1]))
            if ctx.jump_pad(c, tgt, z.plane, tp):
                break
    else:
        got = False
        for c in ctx.rng.shuffle(sorted(rs)):
            for side in ORDER:
                n = step(c, side)
                if n in ts and c not in ctx.slope and ctx.stairs(c, side, z.plane + 1):
                    skip.add((n, OPP[side]))
                    got = True
                    break
            if got:
                break
    ctx.rail_raised(sorted(rs), gaps=2, skip_edges=skip)
    ctx.rail_raised(sorted(ts), gaps=1, skip_edges=skip)
    ctx.scatter_cover(high_ratio=0.25, cells=[c for c in outer if not ctx.near_protected(c)])
    return ctx.local_ok()


def t_gallery(ctx: Ctx) -> bool:
    """A corridor raised to a catwalk gallery (+1) with stairs notches at base level and
    railings on the edges that look down into neighbouring zones (drop gaps included)."""
    z = ctx.z
    cells = ctx.cells()
    zc = z.cells
    if len(cells) < 8 or z.plane + 1 >= ctx.g.b.max_planes:
        return False
    deg = {c: sum(1 for s in ORDER if step(c, s) in zc) for c in cells}
    narrow = all(d <= 2 for d in deg.values())
    cand = [c for c in cells if c not in ctx.protected and c not in ctx.slope and not ctx.near_protected(c, 1)]
    cand = ctx.rng.shuffle(cand)
    plan = []          # (stairs cell, side it ascends toward)
    used = set()
    if narrow:
        # one-cell-wide ring: a notch cuts the catwalk, so stairs come in back-to-back PAIRS,
        # one climbing each way, and every catwalk segment gets its own way up.
        want = max(1, len(cells) // 12)
        for c1 in cand:
            if len(plan) >= 2 * want:
                break
            if c1 in used or any(abs(c1[0] - u[0]) + abs(c1[1] - u[1]) < 4 for u in used):
                continue
            for s in ORDER:
                c2 = step(c1, s)
                if c2 not in zc or c2 in used or c2 in ctx.protected or c2 in ctx.slope:
                    continue
                back = [t for t in ORDER if t != s and step(c1, t) in zc and step(c1, t) != c2]
                fwd = [t for t in ORDER if t != OPP[s] and step(c2, t) in zc and step(c2, t) != c1]
                if back and fwd:
                    plan += [(c1, back[0]), (c2, fwd[0])]
                    used |= {c1, c2}
                    break
    else:
        want = max(2, len(cells) // 7)
        for c in cand:
            if len(plan) >= want:
                break
            if all(abs(c[0] - u[0]) + abs(c[1] - u[1]) >= 4 for u in used):
                plan.append((c, None))
                used.add(c)
    if not plan:
        return False
    raised = [c for c in cells if c not in used and c not in ctx.slope]
    ctx.raise_cells(raised, 1, "catwalk", allow_protected=True)
    raised = [c for c in raised if c in ctx.raised]
    made = 0
    for c, side in plan:
        sides = [side] if side else ctx.rng.shuffle(ORDER)
        for sd in sides:
            n = step(c, sd)
            if n in ctx.raised and ctx.stairs(c, sd, z.plane):
                made += 1
                break
    if made == 0:
        return False
    # railings: inner edges toward other zones are handled by the boundary builder (it railings
    # every edge of a higher floor); internal step-downs (notches) get railings here.
    ctx.rail_raised(raised, gaps=0)
    return ctx.local_ok()


# ---------------------------------------------------------------- free-standing cover walls (gauntlet rooms)
# Wall shapes as point polylines on the cell-corner lattice (1 unit = 1 cell), from the room mockups:
# bars, L corners, U pockets, T splits and double bars that make lanes to flank through.
def _cw_shapes(rng, big=True):
    n, m = rng.randint(2, 4 if big else 3), rng.randint(1, 3 if big else 2)
    k = rng.randint(1, max(1, n - 1))
    kinds = [("bar", 2.0), ("L", 2.5), ("U", 1.2), ("T", 1.2), ("double", 1.0)]
    kind = rng.weighted(kinds)
    if kind == "bar":
        return [[(0, 0), (n, 0)]]
    if kind == "L":
        return [[(0, 0), (n, 0), (n, m)]]
    if kind == "U":
        return [[(0, m), (0, 0), (n, 0), (n, m)]]
    if kind == "T":
        return [[(0, 0), (n, 0)], [(k, 0), (k, -m)]]
    return [[(0, 0), (n, 0)], [(0, 3), (n, 3)]]


def _cw_edges(polys, rot, ax, ay):
    """Unit wall segments -> (cell, side) edges, rotated by rot*90 deg and moved to (ax, ay)."""
    def rp(x, y):
        for _ in range(rot % 4):
            x, y = -y, x
        return (x + ax, y + ay)
    out = []
    for poly in polys:
        pts = [rp(x, y) for (x, y) in poly]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if y0 == y1:
                for x in range(min(x0, x1), max(x0, x1)):
                    out.append(((x, y0 - 1), "N"))          # wall between cell (x, y0-1) and (x, y0)
            else:
                for y in range(min(y0, y1), max(y0, y1)):
                    out.append(((x0 - 1, y), "E"))          # wall between cell (x0-1, y) and (x0, y)
    return out


def t_cover_walls(ctx: Ctx) -> bool:
    """Free-standing wall segments inside a room, a 4 m lane kept free all around each one and along
    the room walls, nothing next to a door. Full-height walls break sight lines; some are
    waist-high to shoot over."""
    z = ctx.z
    w, h = ctx.size()
    if min(w, h) < 5:
        return False
    x0, y0, x1, y1 = ctx.bbox()
    p = z.plane
    cells = set(z.cells)
    cs, fh = ctx.cs, ctx.fh

    def ring(c):
        return any(step(c, sd) not in cells for sd in ORDER)

    def ok_cell(c):
        if c not in cells or not ctx.w.walkable(c, p) or c in ctx.slope:
            return False
        if not full_ok and ctx.is_lane(c):
            return False
        return not ctx.near_protected(c, 1)

    used: Set[Cell] = set()
    target = max(3, min(7, int(round(len(cells) / 9.0 * (0.7 + 0.6 * ctx.s.cover_density)))))
    # run rooms: walls in the middle of a room must belong to a building (structures.py), so only
    # waist-high barriers stand free here; rooms that already have buildings get fewer of them
    full_ok = "gauntlet" not in z.tags
    if any(t.startswith("structures_") for t in z.tags):
        target = max(1, target // 2)
    placed = 0
    for _ in range(target * 25):
        if placed >= target:
            break
        polys = _cw_shapes(ctx.rng, big=min(w, h) >= 8)
        edges = _cw_edges(polys, ctx.rng.randint(0, 3), ctx.rng.randint(x0 + 1, x1), ctx.rng.randint(y0 + 1, y1))
        if not edges:
            continue
        touch = set()
        bad = False
        for c, sd in edges:
            n = step(c, sd)
            # both cells on the ring = a wall cutting across the lane along the room walls
            if not ok_cell(c) or not ok_cell(n) or ctx.w.wall_at(c, p, sd) or (ring(c) and ring(n)):
                bad = True
                break
            touch.update((c, n))
        if bad:
            continue
        # keep at least one free cell between this shape and the previous ones (lanes to run through)
        if any((t[0] + dx, t[1] + dy) in used for t in touch for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            continue
        full = full_ok and ctx.rng.chance(0.72)
        hgt = ctx.th.wall_h if full else 1.1
        module = "wall" if full else "low_wall"
        kit = (ctx.th.kit.get("inner") or ctx.th.kit.get("wall", "")) if full else (ctx.th.kit.get("low_wall") or ctx.th.kit.get("railing", ""))
        before = len(ctx.g.placements)
        for c, sd in edges:
            dx, dy = DIRS[sd]
            pos = ((c[0] + 0.5) * cs + dx * (cs / 2 - 0.15), (c[1] + 0.5) * cs + dy * (cs / 2 - 0.15), p * fh)
            ctx.g.placements.append(Placement(module, pos, (cs, 0.3, hgt), SIDE_ROT[sd], z.id, p, kit,
                                              "shared" if full else "low"))
            ctx.w.wall(c, p, sd, sight=full, both=True)
        if ctx.local_ok(0.97):
            used |= touch
            placed += 1
            continue
        del ctx.g.placements[before:]
        for c, sd in edges:
            n = step(c, sd)
            for key in ((c[0], c[1], p, sd), (n[0], n[1], p, OPP[sd])):
                ctx.w.walls.discard(key)
                ctx.w.sight_walls.discard(key)
    if placed < (2 if len(cells) >= 50 and full_ok else 1):
        return False
    ctx.scatter_cover(density=ctx.s.cover_density * 0.45, high_ratio=0.15, spacing=2,
                      cells=[c for c in ctx.cells() if not ctx.near_protected(c, 2) and c not in used])
    return True


def t_empty(ctx: Ctx) -> bool:
    return True


def t_office(ctx: Ctx) -> bool:
    """Inside a room-in-the-room (office / garage): a couple of props against the back walls, the
    doorway lane kept clear, so it reads as a used space and still gives cover."""
    cells = [c for c in ctx.cells() if not ctx.near_protected(c, 1)]
    n = 0
    for c in ctx.rng.shuffle(cells):
        if n >= (2 if len(ctx.z.cells) >= 6 else 1):
            break
        if ctx.cover(c, high=ctx.rng.chance(0.4)):
            n += 1
            if not ctx.local_ok(0.95):
                ctx.remove_last_cover()
                n -= 1
    return True


def t_loading_bay(ctx):
    from .composition import apply
    return apply(ctx, "loading_bay")


def t_staggered_cover(ctx):
    from .composition import apply
    return apply(ctx, "staggered_cover")


def t_perimeter_bays(ctx):
    from .composition import apply
    return apply(ctx, "perimeter_bays")


TEMPLATES = {
    "loading_bay": t_loading_bay,
    "staggered_cover": t_staggered_cover,
    "perimeter_bays": t_perimeter_bays,
    "cover_walls": t_cover_walls,
    "empty": t_empty,
    "office": t_office,
    "simple_room": t_simple_room,
    "gallery": t_gallery,
    "corridor": t_corridor,
    "pillar_hall": t_pillar_hall,
    "open_canyon": t_open_canyon,
    "split_level": t_split_level,
    "pit_catwalk": t_pit_catwalk,
    "overlook_tower": t_overlook_tower,
    "cross_platform": t_cross_platform,
    "bridge_sump": t_bridge_sump,
    "rooftop": t_rooftop,
    "ring_gallery": t_ring_gallery,
    "spire_tower": t_spire_tower,
}


def candidates(gen, zone, rng) -> List[str]:
    """Ordered template candidates for a zone (first that applies wins)."""
    s = gen.s
    th = gen.theme
    if zone.template and zone.template in TEMPLATES:
        return [zone.template, "pillar_hall", "open_canyon", "simple_room"]
    if zone.kind == "corridor":
        if "gallery" in zone.tags and zone.plane + 1 < gen.b.max_planes:
            return ["gallery", "corridor"]
        return ["corridor"]
    if zone.kind in ("shop", "extraction"):
        return ["empty"]                    # shop items / the stage exit go here: keep the floor clear
    if zone.kind in ("spawn", "upgrade", "side"):
        return ["simple_room"]
    if zone.kind == "office":
        return ["office", "empty"]
    if "gauntlet" in zone.tags:
        if zone.kind == "boss":
            return ["simple_room", "empty"]
        # Arrange themed props around the entry axis. Seeded variety gives each
        # encounter a distinct read, with existing patterns as safe fallbacks.
        choices = [("loading_bay", 1.0), ("staggered_cover", 1.2),
                   ("perimeter_bays", 0.8), ("cover_walls", 0.45)]
        previous = next((z.template for z in reversed(gen.b.zones[:zone.id]) if z.kind == "arena"), "")
        first = rng.weighted([(name, weight) for name, weight in choices if name != previous])
        return [first] + rng.shuffle([n for n, _ in choices if n != first]) + ["open_canyon", "simple_room"]
    w, h = zone.size()
    mp = gen.b.max_planes
    up = zone.plane + 1 < mp
    o = s.openness
    weights = []
    weights.append(("pillar_hall", 1.0 + 2.0 * (1 - o)))
    weights.append(("open_canyon", 0.5 + 2.5 * o))
    if up:
        weights.append(("split_level", 1.6 + 1.2 * s.verticality))
        weights.append(("pit_catwalk", 1.0 + 2.0 * (1 - o) + s.verticality))
        weights.append(("overlook_tower", 1.6 + s.verticality))
        weights.append(("cross_platform", 1.6 + 1.2 * s.verticality))
        weights.append(("bridge_sump", 1.2 + 1.5 * (1 - abs(o - 0.5) * 2)))
        if zone.kind == "hub":
            weights.append(("ring_gallery", 3.0))
    if zone.plane >= 1 and th.id in ("street", "ruins", "industrial"):
        weights.append(("rooftop", 2.5))
    order = []
    pool = list(weights)
    while pool:
        pick = rng.weighted(pool)
        order.append(pick)
        pool = [p for p in pool if p[0] != pick]
    order += ["pillar_hall", "open_canyon", "simple_room"]
    return order
