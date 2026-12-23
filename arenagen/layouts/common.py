"""Shared layout machinery: the Builder owns the cell grid, zones and links.
Archetype modules (spire.py, lattice.py, ...) use it to lay out zones; the
Builder guarantees links only exist between adjacent zones and that vertical
links reserve the cells their stairs/ramps need."""
import heapq
from typing import Dict, List, Optional, Set, Tuple

from ..model import Zone, Link, Cell, DIRS, OPP, ORDER, PERP, step


class Builder:
    def __init__(self, settings, rng, theme):
        self.s = settings
        self.rng = rng
        self.theme = theme
        self.W, self.H = settings.grid_dims()
        self.margin = 1
        self.owner: Dict[Cell, int] = {}
        self.zones: List[Zone] = []
        self.links: List[Link] = []
        self.reserved: Dict[Cell, int] = {}      # cells used by vertical links (index into links)
        self.link_cells = set()                  # every cell an opening or a run touches (no two links share one)
        self.max_planes = settings.max_planes()
        self.fillers: List[Tuple[int, int, int, int, float]] = []   # solid building masses (x0, y0, w, h, height m)

    # ------------------------------------------------------------ blobs / fillers
    def grow_blob(self, seed: Cell, target: int, buffer: int = 0) -> Set[Cell]:
        """Grow an irregular blob of free cells from `seed` until `target` cells."""
        cells = {seed}
        if not self.free([seed]):
            return set()
        for _ in range(target * 6):
            if len(cells) >= target:
                break
            frontier = {}
            for c in cells:
                for side in ORDER:
                    n = step(c, side)
                    if n in cells or not self.in_bounds(n) or n in self.owner:
                        continue
                    if buffer and any((n[0] + dx, n[1] + dy) in self.owner
                                      for dx in range(-buffer, buffer + 1) for dy in range(-buffer, buffer + 1)):
                        continue
                    frontier[n] = frontier.get(n, 0) + 1
            if not frontier:
                break
            # prefer cells touching the blob on 2+ sides (rounder shapes)
            pairs = [(c, (k * k + 0.3)) for c, k in sorted(frontier.items())]
            cells.add(self.rng.weighted(pairs))
        return cells

    def add_filler(self, x0, y0, w, h, height_m):
        cells = self.rect_cells(x0, y0, w, h)
        if not all(self.in_bounds(c) and c not in self.owner for c in cells):
            return False
        for c in cells:
            self.owner[c] = -1          # owned by nobody: solid mass
        self.fillers.append((x0, y0, w, h, height_m))
        return True

    def jump_link(self, za: Zone, zb: Zone, max_gap: int = 6, both: bool = True) -> Optional[Link]:
        """Jump pad between NON-adjacent zones across a gap (void islands). With both=True a
        second pad on the far side jumps back, so the pair stays two-way."""
        if self.has_link(za.id, zb.id):
            return None
        best = None
        for ca in sorted(za.cells):
            for cb in sorted(zb.cells):
                dx, dy = cb[0] - ca[0], cb[1] - ca[1]
                if dx != 0 and dy != 0:
                    continue
                d = abs(dx) + abs(dy)
                if d < 2 or d > max_gap:
                    continue
                side = "E" if dx > 0 else "W" if dx < 0 else "N" if dy > 0 else "S"
                # the gap must be empty
                if any(step(ca, side, i) in self.owner for i in range(1, d)):
                    continue
                if ca in self.reserved or cb in self.reserved:
                    continue
                if best is None or d < best[0]:
                    best = (d, ca, cb, side)
        if best is None or "jump_pad" not in self.allowed_kinds():
            return None
        d, ca, cb, side = best
        l = Link(za.id, zb.id, "jump_pad", (ca, side), [ca], 1, cb)
        self.links.append(l)
        self.reserved[ca] = len(self.links) - 1
        self.reserved[cb] = len(self.links) - 1
        if both:
            l2 = Link(zb.id, za.id, "jump_pad", (cb, OPP[side]), [cb], 1, ca)
            self.links.append(l2)
        return l

    # ------------------------------------------------------------ grid
    def in_bounds(self, c: Cell) -> bool:
        return self.margin <= c[0] < self.W - self.margin and self.margin <= c[1] < self.H - self.margin

    def free(self, cells) -> bool:
        return all(self.in_bounds(c) and c not in self.owner for c in cells)

    @staticmethod
    def rect_cells(x0, y0, w, h) -> List[Cell]:
        return [(x, y) for x in range(x0, x0 + w) for y in range(y0, y0 + h)]

    def zone(self, zid: int) -> Zone:
        return self.zones[zid]

    # ------------------------------------------------------------ zones
    def add_zone(self, kind, cells, plane=0, **kw) -> Zone:
        cells = set(cells)
        z = Zone(id=len(self.zones), kind=kind, cells=cells, plane=plane)
        for k, v in kw.items():
            setattr(z, k, v)
        if "walled" not in kw:
            z.walled = self.theme.walled if kind != "corridor" else True
        if "support" not in kw:
            z.support = self.theme.support
        if "roofed" not in kw:
            z.roofed = self.theme.roofed and kind != "yard"
        self.zones.append(z)
        for c in cells:
            self.owner[c] = z.id
        return z

    def add_zone_components(self, kind, cells, plane=0, **kw) -> List[Zone]:
        """Split a cell set into 4-connected components and make one zone per component."""
        cells = set(c for c in cells if self.in_bounds(c) and c not in self.owner)
        out = []
        while cells:
            seed = sorted(cells)[0]
            comp = {seed}
            stack = [seed]
            while stack:
                c = stack.pop()
                for side in ORDER:
                    n = step(c, side)
                    if n in cells and n not in comp:
                        comp.add(n)
                        stack.append(n)
            cells -= comp
            out.append(self.add_zone(kind, comp, plane, **kw))
        return out

    def add_rect(self, kind, x0, y0, w, h, plane=0, **kw) -> Optional[Zone]:
        cells = self.rect_cells(x0, y0, w, h)
        if not self.free(cells):
            return None
        return self.add_zone(kind, cells, plane, **kw)

    def add_rect_near(self, kind, cx, cy, w, h, plane=0, tries=12, spread=4, **kw) -> Optional[Zone]:
        """Place a w x h rect centred near (cx, cy); nudge around if blocked."""
        x0 = int(round(cx - w / 2.0))
        y0 = int(round(cy - h / 2.0))
        cands = [(0, 0)]
        for r in range(1, spread + 1):
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    if max(abs(dx), abs(dy)) == r:
                        cands.append((dx, dy))
        for dx, dy in cands[: 1 + tries * 8]:
            z = self.add_rect(kind, x0 + dx, y0 + dy, w, h, plane, **kw)
            if z:
                return z
        return None

    def attach_room(self, host: Zone, kind, w, h, plane=None, sides=None, **kw) -> Optional[Zone]:
        """Add a w x h room touching `host` on one of its sides (dead-end rooms:
        spawn, extraction, upgrade). Links it with a door."""
        plane = host.plane if plane is None else plane
        x0, y0, x1, y1 = host.bbox()
        sides = sides or self.rng.shuffle(ORDER)
        for side in sides:
            # candidate rect positions along that side, shuffled
            if side == "N":
                opts = [(x, y1 + 1) for x in range(x0, x1 - w + 2)]
            elif side == "S":
                opts = [(x, y0 - h) for x in range(x0, x1 - w + 2)]
            elif side == "E":
                opts = [(x1 + 1, y) for y in range(y0, y1 - h + 2)]
            else:
                opts = [(x0 - w, y) for y in range(y0, y1 - h + 2)]
            for ox, oy in self.rng.shuffle(opts):
                z = self.add_rect(kind, ox, oy, w, h, plane, **kw)
                if z:
                    if self.link_zones(host, z):
                        return z
                    # could not link (no straight run for stairs) -> undo
                    self.remove_zone(z)
        return None

    def remove_zone(self, z: Zone):
        """Only valid for the most recently added zone with no links."""
        assert z.id == len(self.zones) - 1
        for c in z.cells:
            self.owner.pop(c, None)
        self.zones.pop()

    # ------------------------------------------------------------ adjacency
    def shared_edges(self, za: Zone, zb: Zone) -> List[Tuple[Cell, str]]:
        out = []
        for c in sorted(za.cells):
            for side in ORDER:
                n = step(c, side)
                if n in zb.cells:
                    out.append((c, side))
        return out

    def neighbors_of(self, z: Zone) -> List[int]:
        ids = set()
        for c in z.cells:
            for side in ORDER:
                o = self.owner.get(step(c, side))
                if o is not None and o >= 0 and o != z.id:
                    ids.add(o)
        return sorted(ids)

    def far_pair(self, zones: List[Zone]) -> Tuple[Zone, Zone]:
        """The two zones farthest apart in space."""
        best = None
        for i, a in enumerate(zones):
            for b in zones[i + 1:]:
                d = abs(a.center()[0] - b.center()[0]) + abs(a.center()[1] - b.center()[1])
                if best is None or d > best[0]:
                    best = (d, a, b)
        return (best[1], best[2]) if best else (zones[0], zones[-1])

    # ------------------------------------------------------------ links
    def has_link(self, a: int, b: int) -> bool:
        return any((l.a == a and l.b == b) or (l.a == b and l.b == a) for l in self.links)

    def links_of(self, zid: int) -> List[Link]:
        return [l for l in self.links if l.a == zid or l.b == zid]

    def allowed_kinds(self):
        return self.s.allowed_connectors() if hasattr(self.s, "allowed_connectors") else {"stairs", "ramp", "ladder", "jump_pad"}

    def pick_vertical_kind(self, diff: int) -> str:
        w = dict(self.theme.vertical)
        if diff > 1:
            w["jump_pad"] = w.get("jump_pad", 0) * 1.5
        ok = self.allowed_kinds()
        pairs = [(k, v) for k, v in w.items() if v > 0 and k in ok]
        return self.rng.weighted(pairs) if pairs else ("stairs" if "stairs" in ok else sorted(ok)[0])

    def link_zones(self, za: Zone, zb: Zone, kind: Optional[str] = None, width: int = 1,
                   edge: Optional[Tuple[Cell, str]] = None, allow_multiple: bool = False) -> Optional[Link]:
        """Link two ADJACENT zones. Lower (or equal) plane zone becomes link.a."""
        if za.plane > zb.plane:
            za, zb = zb, za
        if self.has_link(za.id, zb.id) and not allow_multiple:
            return None
        edges = self.shared_edges(za, zb)
        if not edges:
            return None
        diff = zb.plane - za.plane
        # prefer edges whose inward run (for stairs/ramps) is free
        order = self._edges_by_centre(edges)
        if edge is not None and edge in edges:
            order = [edge] + [e for e in order if e != edge]
        if diff == 0:
            k = kind or ("open" if (not za.walled and not zb.walled) else "door")
            e = order[0]
            for cand in order:          # an opening must not sit on a stairs run or another opening
                c0, s0 = cand
                if c0 in self.reserved or c0 in self.link_cells or step(c0, s0) in self.reserved or step(c0, s0) in self.link_cells:
                    continue
                e = cand
                break
            l = Link(za.id, zb.id, k, e, [], width)
            self.links.append(l)
            self.link_cells.update({e[0], step(e[0], e[1])})
            return l
        kinds = [kind] if kind else [self.pick_vertical_kind(diff)]
        ok = self.allowed_kinds()
        for fallback in ("stairs", "ramp", "jump_pad", "ladder"):
            if fallback not in kinds and fallback in ok:
                kinds.append(fallback)
        kinds = [k for k in kinds if k in ok or k == kind]
        for k in kinds:
            need = {"stairs": diff, "ramp": 2 * diff, "jump_pad": 1, "ladder": 0, "drop": 0}.get(k, 0)
            if k == "jump_pad" and diff > 2:
                continue
            for e in order:
                cell, side = e
                # run[0] is the opening cell itself, run[i] the cells behind it (away from zb)
                run = [step(cell, OPP[side], i) for i in range(need)]
                if cell in self.reserved or cell in self.link_cells or step(cell, side) in self.link_cells:
                    continue
                if not all(r in za.cells and r not in self.reserved and r not in self.link_cells for r in run):
                    continue
                if k in ("stairs", "ramp") and run:
                    # the foot of the run (and the cell before it) must be open floor of za, not another link
                    foot = step(run[-1], OPP[side])
                    foot2 = step(foot, OPP[side])
                    if foot not in za.cells or foot in self.reserved or foot in self.link_cells:
                        continue
                    if foot2 not in za.cells or foot2 in self.reserved:
                        continue
                    if any(step(foot, s2) in self.link_cells for s2 in ("N", "E", "S", "W") if step(foot, s2) not in run):
                        continue
                l = Link(za.id, zb.id, k, e, run, width)
                self.links.append(l)
                self.link_cells.update(run)
                self.link_cells.update({cell, step(cell, side)})
                if k in ("stairs", "ramp") and run:
                    self.link_cells.add(step(run[-1], OPP[side]))      # keep doors away from the foot
                idx = len(self.links) - 1
                for r in run:
                    self.reserved[r] = idx
                self.reserved.setdefault(cell, idx)
                return l
        # last resort for a one-plane step: the lower zone has no room for an approach (a 1-wide
        # corridor), so sink the stairs into the UPPER zone's edge cell: walk straight in from za,
        # climb inside zb, land on the next zb cell. The pit gets walls/rails from build_boundaries.
        if 1 <= diff <= 2 and "stairs" in ok:
            for e in order:
                cell, side = e
                run_b = [step(cell, side, i + 1) for i in range(diff)]       # bottom -> top, inside zb
                landing = step(cell, side, diff + 1)
                if cell in self.reserved or cell in self.link_cells:
                    continue
                if not all(r in zb.cells and r not in self.reserved and r not in self.link_cells for r in run_b):
                    continue
                if landing not in zb.cells or landing in self.reserved or landing in self.link_cells:
                    continue
                l = Link(za.id, zb.id, "stairs_in", e, run_b, width, landing)
                self.links.append(l)
                idx = len(self.links) - 1
                self.link_cells.update({cell, landing})
                self.link_cells.update(run_b)
                for r in run_b:
                    self.reserved[r] = idx
                self.reserved[landing] = idx
                self.reserved.setdefault(cell, idx)
                return l
        return None

    def _edges_by_centre(self, edges):
        n = len(edges)
        mid = (n - 1) / 2.0
        return [e for _, e in sorted(((abs(i - mid), e) for i, e in enumerate(edges)), key=lambda t: t[0])]

    # ------------------------------------------------------------ corridors
    def carve_corridor(self, za: Zone, zb: Zone, width: int = 1, plane: Optional[int] = None,
                       kind: str = "corridor", max_len: int = 400, walled: Optional[bool] = None) -> List[Zone]:
        """A* a path of free cells from za to zb, turn it into corridor zone(s), and link
        everything along the way. Passing through existing corridors is allowed (junctions)."""
        plane = za.plane if plane is None else plane
        start = self._boundary_free_cells(za)
        goal = set(self._boundary_free_cells(zb)) | set(zb.cells)
        if not start:
            return []
        path = self._astar(start, goal, zb, width)
        if not path:
            return []
        if len(path) > max_len:
            return []
        # split path into segments of new cells vs. existing corridor cells
        new_zones: List[Zone] = []
        chain: List[int] = [za.id]
        seg: List[Cell] = []

        def flush():
            if seg:
                cells = set(seg)
                if width >= 2:
                    for c in list(seg):
                        for side in ORDER:
                            n = step(c, side)
                            if self.in_bounds(n) and n not in self.owner:
                                cells.add(n)
                        if len(cells) > 3 * len(seg):
                            break
                z = self.add_zone(kind, cells, plane, walled=(True if walled is None else walled))
                new_zones.append(z)
                chain.append(z.id)
                seg.clear()

        for c in path:
            o = self.owner.get(c)
            if o is None:
                seg.append(c)
            elif o >= 0:
                flush()
                if chain[-1] != o:
                    chain.append(o)
        flush()
        if chain[-1] != zb.id:
            chain.append(zb.id)
        for i in range(len(chain) - 1):
            a, b = self.zones[chain[i]], self.zones[chain[i + 1]]
            if not self.has_link(a.id, b.id):
                self.link_zones(a, b)
        return new_zones

    def _boundary_free_cells(self, z: Zone) -> List[Cell]:
        out = []
        for c in sorted(z.cells):
            for side in ORDER:
                n = step(c, side)
                if self.in_bounds(n) and n not in self.owner:
                    out.append(n)
        return out

    def _astar(self, starts: List[Cell], goal: Set[Cell], zb: Zone, width: int) -> Optional[List[Cell]]:
        gx, gy = zb.center()
        def h(c):
            return abs(c[0] - gx) + abs(c[1] - gy)
        pq = []
        best = {}
        for i, s0 in enumerate(starts):
            heapq.heappush(pq, (h(s0), i, s0, None, 0))
            best[(s0, None)] = 0
        came = {}
        corridor_ids = {z.id for z in self.zones if z.kind == "corridor"}
        while pq:
            f, _, c, d, g = heapq.heappop(pq)
            if c in zb.cells:
                # reconstruct (exclude the zb cell itself)
                path = []
                cur = (c, d)
                while cur in came:
                    cur = came[cur]
                    path.append(cur[0])
                path.reverse()
                return path
            for side in ORDER:
                n = step(c, side)
                if not self.in_bounds(n):
                    continue
                o = self.owner.get(n)
                if o is not None and (o < 0 or (o != zb.id and o not in corridor_ids)):
                    continue
                cost = 1.0
                if o in corridor_ids:
                    cost = 0.6          # reuse existing corridors
                if d is not None and side != d:
                    cost += 1.4         # turn penalty -> straighter corridors
                # keep a 1-cell gap from other zones for width-1 corridors (less wall sharing)
                ng = g + cost
                key = (n, side)
                if ng < best.get(key, 1e9):
                    best[key] = ng
                    came[key] = (c, d)
                    heapq.heappush(pq, (ng + h(n), len(came), n, side, ng))
        return None

    # ------------------------------------------------------------ graph
    def adjacency(self) -> Dict[int, Set[int]]:
        adj = {z.id: set() for z in self.zones}
        for l in self.links:
            adj[l.a].add(l.b)
            adj[l.b].add(l.a)
        return adj

    def components(self) -> List[Set[int]]:
        adj = self.adjacency()
        seen = set()
        comps = []
        for z in self.zones:
            if z.id in seen:
                continue
            stack = [z.id]
            comp = set()
            while stack:
                x = stack.pop()
                if x in comp:
                    continue
                comp.add(x)
                stack.extend(adj[x] - comp)
            seen |= comp
            comps.append(comp)
        return comps

    def loops(self) -> int:
        return len(self.links) - len(self.zones) + len(self.components())

    def ensure_connected(self):
        """Join graph components by linking adjacent zones first, then carving corridors."""
        for _ in range(40):
            comps = self.components()
            if len(comps) <= 1:
                return True
            comps.sort(key=len, reverse=True)
            main = comps[0]
            done = False
            for other in comps[1:]:
                # adjacent pairs first
                for zid in sorted(other):
                    for nid in self.neighbors_of(self.zones[zid]):
                        if nid in main and self.link_zones(self.zones[zid], self.zones[nid]):
                            done = True
                            break
                    if done:
                        break
                if done:
                    break
                # else carve a corridor between the closest pair
                best = None
                for a in sorted(other):
                    for b in sorted(main):
                        za, zb = self.zones[a], self.zones[b]
                        if za.kind == "corridor" or zb.kind == "corridor":
                            continue
                        d = abs(za.center()[0] - zb.center()[0]) + abs(za.center()[1] - zb.center()[1])
                        if best is None or d < best[0]:
                            best = (d, a, b)
                if best and self.carve_corridor(self.zones[best[1]], self.zones[best[2]]):
                    done = True
                    break
            if not done:
                return False
        return len(self.components()) <= 1

    def graph_distance(self, src: int) -> Dict[int, int]:
        adj = self.adjacency()
        dist = {src: 0}
        q = [src]
        while q:
            x = q.pop(0)
            for y in sorted(adj[x]):
                if y not in dist:
                    dist[y] = dist[x] + 1
                    q.append(y)
        return dist

    def add_loops(self, target: int, allow_corridors: bool = True) -> int:
        """Add links (adjacent zones) or short corridors between zones that are far apart in
        the graph but close in space until the loop count reaches target."""
        tries = 0
        while self.loops() < target and tries < 60:
            tries += 1
            candidates = []
            combat = [z for z in self.zones if z.kind != "corridor"]
            for i, za in enumerate(combat):
                dist = self.graph_distance(za.id)
                for zb in combat[i + 1:]:
                    if self.has_link(za.id, zb.id):
                        continue
                    gd = dist.get(zb.id, 99)
                    sd = abs(za.center()[0] - zb.center()[0]) + abs(za.center()[1] - zb.center()[1])
                    if gd >= 3:
                        candidates.append((sd - gd * 2, za.id, zb.id))
            candidates.sort()
            if not candidates:
                return self.loops()
            progressed = False
            for _, a, b in candidates[:6]:
                za, zb = self.zones[a], self.zones[b]
                if self.shared_edges(za, zb):
                    if self.link_zones(za, zb):
                        progressed = True
                        break
                elif allow_corridors:
                    w = 2 if (self.s.openness > 0.6 and self.rng.chance(0.4)) else 1
                    if self.carve_corridor(za, zb, width=w, max_len=int(self.W * 1.2)):
                        progressed = True
                        break
            if not progressed:
                # also allow corridor-to-zone adjacency links
                for z in self.zones:
                    for nid in self.neighbors_of(z):
                        if not self.has_link(z.id, nid) and self.link_zones(z, self.zones[nid]):
                            progressed = True
                            break
                    if progressed:
                        break
            if not progressed:
                break
        return self.loops()

    def link_all_adjacent(self, prob: float = 1.0, kinds=("arena", "hub", "yard", "bridge", "boss")):
        """Open doors between adjacent combat zones (makes dense, loopy layouts)."""
        for z in self.zones:
            if z.kind not in kinds:
                continue
            for nid in self.neighbors_of(z):
                n = self.zones[nid]
                if n.kind in kinds and not self.has_link(z.id, nid) and self.rng.chance(prob):
                    self.link_zones(z, n)
