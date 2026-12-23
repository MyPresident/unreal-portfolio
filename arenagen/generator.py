"""Orchestrator: settings -> layout dict.

Pipeline: pick archetype -> macro layout (zones + links on the cell grid) ->
floors -> vertical link runs -> zone templates (interiors) -> sightline fixes ->
boundary walls / railings -> support blocks -> global validation (reroll on
failure) -> markers -> stats -> JSON-able dict."""
import copy
from collections import Counter
from typing import Dict, List, Optional, Set, Tuple

from .settings import GenSettings
from .rng import Rng
from .themes import get_theme
from .model import World, Placement, Marker, DIRS, OPP, ORDER, SIDE_ROT, step

STAIR_MARGIN = 0.5      # stairs and ramps are this much narrower than a cell on each side (no clipping into side walls)
from .layouts.common import Builder
from . import layouts as layout_registry
from . import templates as T
from . import validate as V
from . import markers as MK
from . import progression as PG
from . import tactical as TP


class RegenNeeded(Exception):
    pass


class Generator:
    def __init__(self, settings: GenSettings, attempt: int = 0):
        self.s = settings
        self.attempt = attempt
        self.rng = Rng(settings.seed + attempt * 7919)
        self.theme = get_theme(settings.theme)
        self.world = World(settings)
        self.placements: List[Placement] = []
        self.markers: List[Marker] = []
        self.cell_support: Dict[Tuple[Tuple[int, int], int], str] = {}
        self.slope_cells: Set[Tuple[Tuple[int, int], int]] = set()
        self.ladder_edges = set()
        self.rail_edges = set()
        self.drop_edges = set()
        self.open_edges = set()
        self.markers_extra = []
        self.warnings: List[str] = []
        self.spawn_state = None
        self.archetype = ""
        self.b: Optional[Builder] = None

    # ------------------------------------------------------------------ pipeline
    def run(self) -> Dict:
        self.archetype = self.pick_archetype()
        self.b = Builder(self.s, self.rng.sub("layout"), self.theme)
        layout_registry.get(self.archetype).build(self.b)
        if len(self.b.zones) < 3:
            raise RegenNeeded("layout produced too few zones")
        if not self.b.ensure_connected():
            raise RegenNeeded("zone graph not connected")
        self.apply_floors()
        self.apply_links()
        self.apply_templates()
        TP.apply(self)
        self.fix_sightlines()
        self.build_boundaries()
        self.build_floor_geometry()
        self.build_ceilings()
        spawn, ext, boss = MK.choose_roles(self)
        MK.place_markers(self, spawn, ext, boss)
        report = self.validate()
        path = MK.main_path(self, spawn, ext)
        stats = self.stats(report, path)
        out = self.emit(path, stats)
        if self.archetype == "gauntlet":
            out["progression"] = PG.build(self)
            if not out["progression"]:
                raise RegenNeeded("no progression")
        return out

    def pick_archetype(self) -> str:
        avail = list(layout_registry.REGISTRY.keys())
        if self.s.archetype != "auto":
            if self.s.archetype in avail:
                return self.s.archetype
            self.warnings.append("archetype %s not available, using auto" % self.s.archetype)
        pairs = [(k, w) for k, w in self.theme.archetypes.items() if k in avail]
        if not pairs:
            pairs = [(k, 1.0) for k in avail]
        return self.rng.sub("archetype").weighted(pairs)

    # ------------------------------------------------------------------ floors + links
    def apply_floors(self):
        for z in self.b.zones:
            for c in sorted(z.cells):
                self.world.add_floor(c, z.plane)
                if z.plane > 0:
                    self.cell_support[(c, z.plane)] = z.support

    def apply_links(self):
        w = self.world
        cs, fh = self.s.cell_size, self.s.floor_height
        for l in self.b.links:
            za, zb = self.b.zones[l.a], self.b.zones[l.b]
            cell, side = l.edge
            other = step(cell, side)
            d = zb.plane - za.plane
            if l.kind in ("door", "open"):
                edges = [(cell, side)]
                if l.width > 1:
                    same = [e for e in self.b.shared_edges(za, zb) if e[1] == side]
                    same.sort(key=lambda e: (e[0][0], e[0][1]))
                    if (cell, side) in same:
                        i = same.index((cell, side))
                        lo = max(0, i - (l.width - 1) // 2)
                        edges = same[lo:lo + l.width]
                for (c2, s2) in edges:
                    self.open_edges.add((c2, za.plane, s2))
                    self.open_edges.add((step(c2, s2), zb.plane, OPP[s2]))
                if l.kind == "door" and (za.walled or zb.walled):
                    dx, dy = DIRS[side]
                    self.placements.append(Placement(
                        "door", ((cell[0] + 0.5 + dx * 0.5) * cs, (cell[1] + 0.5 + dy * 0.5) * cs, za.plane * fh),
                        (cs, 0.5, fh), SIDE_ROT[side], za.id, za.plane, self.theme.kit.get("door", ""), "frame"))
                continue
            if l.kind == "stairs_in":
                run_b, landing = l.cells, l.target
                prev = cell
                for i, cb in enumerate(run_b):
                    p = za.plane + i
                    for q in list(w.floor.get(cb, ())):
                        w.remove_floor(cb, q)
                    w.add_floor(cb, p)
                    w.unblock(cb, p)
                    self.slope_cells.add((cb, p))
                    if p > 0:
                        self.cell_support[(cb, p)] = "solid"
                    nxt = run_b[i + 1] if i + 1 < len(run_b) else landing
                    w.connect((cb[0], cb[1], p), (nxt[0], nxt[1], p + 1))
                    self.placements.append(Placement("stairs", ((cb[0] + 0.5) * cs, (cb[1] + 0.5) * cs, p * fh),
                                                     (cs - 2 * STAIR_MARGIN, cs, fh), SIDE_ROT[side], zb.id, p,
                                                     self.theme.kit.get("stairs") or "stairs_4m"))
                    for key in ((prev, p, side), (cb, p, OPP[side]), (cb, p, side), (nxt, p + 1, OPP[side])):
                        self.open_edges.add(key)
                    prev = cb
                continue
            if l.kind in ("stairs", "ramp"):
                k = 1 if l.kind == "stairs" else 2
                for g in range(d):
                    p = za.plane + (d - 1 - g)
                    group = l.cells[g * k:(g + 1) * k]       # top -> bottom
                    top = group[0]
                    landing = step(top, side)
                    for c in group:
                        for q in list(w.floor.get(c, ())):
                            w.remove_floor(c, q)
                        w.add_floor(c, p)
                        w.unblock(c, p)
                        self.slope_cells.add((c, p))
                        if p > 0:
                            self.cell_support[(c, p)] = "solid"
                    w.connect((top[0], top[1], p), (landing[0], landing[1], p + 1))
                    if l.kind == "stairs":
                        self.placements.append(Placement("stairs", ((top[0] + 0.5) * cs, (top[1] + 0.5) * cs, p * fh),
                                                         (cs - 2 * STAIR_MARGIN, cs, fh), SIDE_ROT[side], za.id, p, self.theme.kit.get("stairs") or "stairs_4m"))
                    else:
                        c0, c1 = group[1], group[0]
                        self.placements.append(Placement("ramp", ((c0[0] + c1[0] + 1) / 2.0 * cs, (c0[1] + c1[1] + 1) / 2.0 * cs, p * fh),
                                                         (cs - 2 * STAIR_MARGIN, 2 * cs, fh), SIDE_ROT[side], za.id, p, "ramp_8m"))
                    # the edge between the top cell and its landing is an opening
                    self.open_edges.add((top, p, side))
                    self.open_edges.add((landing, p + 1, OPP[side]))
                continue
            if l.kind == "jump_pad":
                landing = l.target or other
                w.connect((cell[0], cell[1], za.plane), (landing[0], landing[1], zb.plane), both=False)
                self.placements.append(Placement("jump_pad", ((cell[0] + 0.5) * cs, (cell[1] + 0.5) * cs, za.plane * fh),
                                                 (2.0, 2.0, 0.3), 0.0, za.id, za.plane, "jump_pad"))
                self.markers_extra.append(("jump", ((cell[0] + 0.5) * cs, (cell[1] + 0.5) * cs, za.plane * fh),
                                           ((landing[0] + 0.5) * cs, (landing[1] + 0.5) * cs, zb.plane * fh)))
                if l.target is None:
                    self.open_edges.add((other, zb.plane, OPP[side]))   # landing edge stays open = drop back down
                    self.open_edges.add((cell, za.plane, side))
                continue
            if l.kind == "ladder":
                w.connect((cell[0], cell[1], za.plane), (other[0], other[1], zb.plane))
                dx, dy = DIRS[side]
                self.placements.append(Placement("ladder", ((cell[0] + 0.5 + dx * 0.44) * cs, (cell[1] + 0.5 + dy * 0.44) * cs, za.plane * fh),
                                                 (0.8, 0.3, d * fh), SIDE_ROT[side], za.id, za.plane, self.theme.kit.get("ladder", "")))
                self.open_edges.add((other, zb.plane, OPP[side]))
                self.open_edges.add((cell, za.plane, side))
                continue

    # ------------------------------------------------------------------ templates
    def _snapshot(self):
        w = self.world
        return copy.deepcopy((w.floor, w.blocked, w.sight_block, w.walls, w.sight_walls, w.vertical, w.no_drop,
                              self.placements, self.cell_support, self.slope_cells, self.ladder_edges,
                              self.rail_edges, self.drop_edges, self.markers_extra))

    def _restore(self, snap, zone):
        w = self.world
        (w.floor, w.blocked, w.sight_block, w.walls, w.sight_walls, w.vertical, w.no_drop,
         self.placements, self.cell_support, self.slope_cells, self.ladder_edges,
         self.rail_edges, self.drop_edges, self.markers_extra) = copy.deepcopy(snap)
        zone.sub_planes = {}

    def apply_templates(self):
        for z in self.b.zones:
            cands = T.candidates(self, z, self.rng.sub("cand%d" % z.id))
            applied = ""
            for i, name in enumerate(cands):
                snap = self._snapshot()
                ctx = T.Ctx(self, z, self.rng.sub("tpl%d_%s" % (z.id, name)))
                ok = False
                try:
                    ok = T.TEMPLATES[name](ctx) and ctx.local_ok()
                except Exception as e:  # a template bug must not kill the map
                    self.warnings.append("template %s on zone %d failed: %r" % (name, z.id, e))
                    ok = False
                if ok:
                    applied = name
                    break
                self._restore(snap, z)
            z.template = applied or "bare"

    # ------------------------------------------------------------------ sightlines
    def fix_sightlines(self):
        limit_m = self.theme.sight_limit * (1.0 + 0.6 * self.s.openness)
        limit = max(4, int(limit_m / self.s.cell_size))
        for z in self.b.zones:
            if not z.is_combat():
                continue
            ctx = T.Ctx(self, z, self.rng.sub("sight%d" % z.id))
            for _ in range(6):
                planes = set()
                for c in z.cells:
                    planes |= set(self.world.floor.get(c, ()))
                worst = None
                for p in sorted(planes):
                    for r in V.sight_runs(self, z, p):
                        if len(r) > limit and (worst is None or len(r) > len(worst[0])):
                            worst = (r, p)
                if worst is None:
                    break
                run, p = worst
                mid = len(run) // 2
                fixed = False
                for off in (0, 1, -1, 2, -2, 3, -3):
                    i = mid + off
                    if 0 <= i < len(run):
                        c = run[i]
                        if ctx.near_protected(c, 1) or not ctx.free(c, p):
                            continue
                        # Use themed props and undo their ENTIRE footprint on failure.
                        if ctx.is_lane(c, p):
                            continue
                        if ctx.cover(c, p, high=True):
                            if ctx.local_ok():
                                fixed = True
                                break
                            ctx.remove_last_cover()
                if not fixed:
                    break

    # ------------------------------------------------------------------ boundaries
    def build_boundaries(self):
        w = self.world
        th = self.theme
        cs, fh = self.s.cell_size, self.s.floor_height
        owner = self.b.owner
        zones = self.b.zones

        def edge_pos(c, p, side, inset):
            dx, dy = DIRS[side]
            return ((c[0] + 0.5) * cs + dx * (cs / 2 - inset), (c[1] + 0.5) * cs + dy * (cs / 2 - inset), p * fh)

        def add_wall(z, c, p, side, h, module="wall", variant="shared"):
            kit_key = "facade" if variant == "outer" else ("inner" if variant in ("shared", "edge") else "low_wall")
            kit_id = th.kit.get(kit_key) or th.kit.get("railing" if kit_key == "low_wall" else "wall", "")
            self.placements.append(Placement(module, edge_pos(c, p, side, 0.15), (cs, 0.3, h), SIDE_ROT[side],
                                             z.id, p, kit_id, variant))
            w.wall(c, p, side, sight=(module != "low_wall"), both=True)

        def add_rail(z, c, p, side):
            if (c, p, side) in self.rail_edges:
                return
            self.placements.append(Placement("railing", edge_pos(c, p, side, 0.08), (cs, 0.15, 1.1), SIDE_ROT[side],
                                             z.id, p, th.kit.get("railing", "")))
            w.railing(c, p, side)
            self.rail_edges.add((c, p, side))

        # solid filler blocks outside the zones: their faces get facades of their own (placer support()),
        # so a zone edge that borders one must not add a second facade on the same line
        filler_h: Dict[Tuple[int, int], float] = {}
        for (fx0, fy0, fw, fhh, fheight) in getattr(self.b, "fillers", []):
            for x in range(fx0, fx0 + fw):
                for y in range(fy0, fy0 + fhh):
                    filler_h[(x, y)] = max(filler_h.get((x, y), 0.0), float(fheight))

        for z in zones:
            for c in sorted(z.cells):
                planes_here = sorted(w.floor.get(c, ()))
                for p in planes_here:
                    for side in ORDER:
                        key = (c, p, side)
                        if key in self.open_edges or key in self.ladder_edges or key in self.drop_edges or key in self.rail_edges:
                            continue
                        n = step(c, side)
                        nid = owner.get(n)
                        if nid == z.id:
                            continue
                        if nid is None or nid < 0:
                            if th.outer_wall_h > 0 and (z.walled or th.id != "void"):
                                h = max(th.wall_h, th.outer_wall_h - p * fh) if p * fh < th.outer_wall_h else th.wall_h
                                above = [q for q in planes_here if q > p]
                                if above:
                                    h = min(h, (above[0] - p) * fh)      # the floor above adds its own wall
                                if filler_h.get(n, 0.0) >= (p + 1) * fh - 0.01:
                                    w.wall(c, p, side, sight=True, both=True)   # the block's facade is the wall
                                    continue
                                add_wall(z, c, p, side, h, variant="outer")
                            else:
                                add_rail(z, c, p, side)
                            continue
                        nz = zones[nid]
                        nplanes = w.floor.get(n, set())
                        if p in nplanes:
                            if z.id < nid:
                                if z.walled or nz.walled:
                                    add_wall(z, c, p, side, th.wall_h, variant="shared")
                                else:
                                    add_wall(z, c, p, side, 1.1, module="low_wall", variant="low")
                            continue
                        higher = [q for q in nplanes if q > p]
                        lower = [q for q in nplanes if q < p]
                        if higher:
                            q = min(higher)
                            sup = self.cell_support.get((n, q), nz.support)
                            if sup == "solid":
                                w.wall(c, p, side, sight=True, both=False)   # the neighbour's block face
                            elif not lower:
                                add_rail(z, c, p, side)
                        elif lower:
                            if z.walled:
                                add_wall(z, c, p, side, th.wall_h, variant="edge")
                            else:
                                add_rail(z, c, p, side)
                        else:
                            add_rail(z, c, p, side)

    # ------------------------------------------------------------------ floor geometry
    def build_floor_geometry(self):
        w = self.world
        cs, fh = self.s.cell_size, self.s.floor_height
        th = self.theme
        posts = set()
        for z in self.b.zones:
            for c in sorted(z.cells):
                planes = sorted(w.floor.get(c, ()))
                for p in planes:
                    x, y = (c[0] + 0.5) * cs, (c[1] + 0.5) * cs
                    if (c, p) not in self.slope_cells:
                        sup = self.cell_support.get((c, p), z.support if p > 0 else "ground")
                        module = "catwalk" if sup == "catwalk" else "floor"
                        self.placements.append(Placement(module, (x, y, p * fh - 0.3), (cs, cs, 0.3), 0.0, z.id, p,
                                                         (th.kit.get("floor_upper") if p > 0 and th.kit.get("floor_upper") else th.kit.get("floor", ""))))
                    if p > 0:
                        sup = self.cell_support.get((c, p), z.support)
                        below = [q for q in planes if q < p]
                        if sup == "solid" and not below and th.ground:
                            self.placements.append(Placement("support", (x, y, 0.0), (cs, cs, p * fh - 0.3), 0.0, z.id, p,
                                                             th.kit.get("facade", "")))
                        elif sup in ("catwalk", "solid") and (below or sup == "catwalk"):
                            base = (max(below) * fh) if below else 0.0
                            if th.ground or below:
                                for dx in (0, 1):
                                    for dy in (0, 1):
                                        posts.add((c[0] + dx, c[1] + dy, base, p * fh - 0.3, z.id))
        for (gx, gy, z0, z1, zid) in sorted(posts):
            self.placements.append(Placement("post", (gx * cs, gy * cs, z0), (0.3, 0.3, z1 - z0), 0.0, zid, 0, ""))
        # solid building masses (slums etc.)
        for (x0, y0, fw, fhh, hm) in self.b.fillers:
            self.placements.append(Placement("support", ((x0 + fw / 2.0) * cs, (y0 + fhh / 2.0) * cs, 0.0),
                                             (fw * cs, fhh * cs, hm), 0.0, -1, 0, th.kit.get("facade", ""), "filler"))

    def build_ceilings(self):
        """Roofed zones (gauntlet hallways) get a ceiling slab: nothing outside or ahead is visible from
        inside a hallway. The slab hangs 10 cm below the wall tops so no face is coplanar with them."""
        cs = self.s.cell_size
        h = self.theme.wall_h
        for z in self.b.zones:
            if not z.roofed:
                continue
            for c in sorted(z.cells):
                for p in sorted(self.world.floor.get(c, ())):
                    self.placements.append(Placement("ceiling", ((c[0] + 0.5) * cs, (c[1] + 0.5) * cs, p * self.s.floor_height + h - 0.1),
                                                     (cs, cs, 0.3), 0.0, z.id, p, ""))

    # ------------------------------------------------------------------ validation
    def validate(self) -> Dict:
        if self.spawn_state is None:
            raise RegenNeeded("no spawn")
        rep = V.reach_report(self, self.spawn_state)
        bad = [z.id for z in self.b.zones if rep["per_zone"].get(z.id, 1.0) < 0.85 and z.kind != "corridor"]
        bad_corr = [z.id for z in self.b.zones if rep["per_zone"].get(z.id, 1.0) < 0.5 and z.kind == "corridor"]
        if bad or bad_corr:
            raise RegenNeeded("unreachable zones: %s corridors: %s" % (bad, bad_corr))
        ext = next((m for m in self.markers if m.kind == "extraction"), None)
        if ext is not None:
            cs, fh = self.s.cell_size, self.s.floor_height
            st = (int(ext.pos[0] // cs), int(ext.pos[1] // cs), int(round(ext.pos[2] / fh)))
            if st not in rep["seen"]:
                raise RegenNeeded("extraction unreachable")
        return rep

    # ------------------------------------------------------------------ stats + emit
    def stats(self, rep, path) -> Dict:
        zones = self.b.zones
        kinds = Counter(z.kind for z in zones)
        tpl = Counter(z.template for z in zones if z.is_combat())
        all_cells = set()
        upper = set()
        planes_used = set()
        for c, ps in self.world.floor.items():
            if ps:
                all_cells.add(c)
                planes_used |= ps
                if max(ps) > 0:
                    upper.add(c)
        mods = Counter(p.module for p in self.placements)
        vert = Counter(l.kind for l in self.b.links if l.kind in ("stairs", "ramp", "ladder", "jump_pad"))
        vert["stairs"] += sum(1 for p in self.placements if p.module == "stairs") - vert["stairs"]
        W, H = self.b.W, self.b.H
        return {
            "zones": len(zones), "combat_zones": sum(1 for z in zones if z.is_combat()),
            "zone_kinds": dict(kinds), "templates": dict(tpl),
            "loops": self.b.loops(), "links": len(self.b.links),
            "planes_used": len(planes_used), "upper_plane_cells_pct": round(100.0 * len(upper) / max(1, len(all_cells)), 1),
            "fill_pct": round(100.0 * len(all_cells) / float(W * H), 1),
            "tactical_props": getattr(self, "tactical_props", 0),
            "decor_pieces": mods.get("sign", 0) + mods.get("lamp", 0),
            "cover_pieces": mods.get("cover_low", 0) + mods.get("cover_high", 0), "pillars": mods.get("pillar", 0),
            "vertical_connectors": dict(vert) | {"stairs_total": mods.get("stairs", 0), "ramps_total": mods.get("ramp", 0),
                                                 "jump_pads_total": mods.get("jump_pad", 0), "ladders_total": mods.get("ladder", 0)},
            "drops": len(self.drop_edges),
            "longest_sightline_m": V.longest_sightline(self, combat_only=True),
            "longest_corridor_m": V.longest_sightline(self, combat_only=False),
            "main_path_zones": len(path), "reach_worst_pct": round(100.0 * rep["worst"], 1),
            "attempt": self.attempt, "placements": len(self.placements),
            "footprint_m": [W * self.s.cell_size, H * self.s.cell_size],
        }

    def emit(self, path, stats) -> Dict:
        s = self.s
        cs, fh = s.cell_size, s.floor_height
        zones_out = []
        for z in self.b.zones:
            cx, cy = z.center()
            zones_out.append({
                "id": z.id, "kind": z.kind, "name": z.name, "plane": z.plane, "template": z.template,
                "walled": z.walled, "support": z.support, "cells": sorted(z.cells), "bbox": list(z.bbox()),
                "center": [(cx + 0.5) * cs, (cy + 0.5) * cs, z.plane * fh], "tags": sorted(z.tags),
                "sub_planes": [[list(c), p] for c, p in sorted(z.sub_planes.items())],
            })
        links_out = [{"a": l.a, "b": l.b, "kind": l.kind, "edge": [list(l.edge[0]), l.edge[1]], "cells": [list(c) for c in l.cells]}
                     for l in self.b.links]
        pl_out = [{"module": p.module, "pos": [round(v, 3) for v in p.pos], "size": [round(v, 3) for v in p.size],
                   "rot": p.rot, "zone": p.zone, "plane": p.plane, "kit": p.kit, "variant": p.variant} for p in self.placements]
        mk_out = [{"kind": m.kind, "pos": [round(v, 3) for v in m.pos], "zone": m.zone, "data": m.data} for m in self.markers]
        name = s.name or "%s_%s_%d" % (self.theme.id, self.archetype, s.seed)
        return {
            "version": 1, "name": name, "settings": s.to_dict(), "theme": self.theme.id, "theme_label": self.theme.label,
            "archetype": self.archetype, "grid": {"w": self.b.W, "h": self.b.H, "cell": cs, "floor_h": fh},
            "palette": {k: list(v) for k, v in self.theme.palette.items()}, "theme_ground": self.theme.ground,
            "zones": zones_out, "links": links_out, "placements": pl_out, "markers": mk_out,
            "main_path": path, "stats": stats, "warnings": self.warnings,
        }


def generate(settings: GenSettings, max_attempts: int = 8) -> Dict:
    last = None
    for attempt in range(max_attempts):
        g = Generator(settings, attempt)
        try:
            out = g.run()
            if attempt:
                out["warnings"].append("rerolled %d time(s): %s" % (attempt, last))
            return out
        except RegenNeeded as e:
            last = str(e)
            continue
    raise RuntimeError("could not generate a valid map after %d attempts (%s)" % (max_attempts, last))
