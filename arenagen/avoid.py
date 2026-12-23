"""Cells that must stay free of props, posts, signs and spawn points: link openings and the cell
behind them, stairs / ramp runs and their approach cells, ladders, jump pads, and (once placed)
the spawn / extraction / boss / upgrade markers and enemy spawn points.

Shared by markers.py (enemy spawn points)."""
from typing import Set, Tuple

from .model import DIRS, OPP, step

State = Tuple[Tuple[int, int], int]


def cell_of(pos, cs):
    return (int(pos[0] // cs), int(pos[1] // cs))


def plane_of(pos, fh):
    return int(round(pos[2] / fh))


def avoid_cells(gen, include_markers: bool = True) -> Set[State]:
    cs, fh = gen.s.cell_size, gen.s.floor_height
    zones = {z.id: z for z in gen.b.zones}
    av: Set[State] = set()

    def add(cell, *planes):
        for p in planes:
            av.add((cell, p))

    for l in gen.b.links:
        c, side = l.edge
        za, zb = zones[l.a], zones[l.b]
        nb = l.target if l.target is not None else step(c, side)
        add(c, za.plane, zb.plane)
        add(nb, za.plane, zb.plane)
        add(step(c, OPP[side]), za.plane)          # the cell behind the opening on each side
        add(step(nb, side), zb.plane)
        for r in l.cells:                           # stairs / ramp run + the cell at its foot
            add(r, za.plane, zb.plane)
            add(step(r, OPP[side]), za.plane)
    for (c, p) in gen.slope_cells:
        add(c, p, p + 1)
    # stairs / ramps placed by templates: the cell at the foot and the landing stay free as well
    for pl in gen.placements:
        if pl.module in ("stairs", "ramp"):
            a = __import__("math").radians(pl.rot)
            dxu, dyu = -__import__("math").sin(a), __import__("math").cos(a)      # local +Y (up direction) in world
            half = pl.size[1] / 2.0 + cs / 2.0
            foot = (pl.pos[0] - dxu * half, pl.pos[1] - dyu * half)
            top = (pl.pos[0] + dxu * half, pl.pos[1] + dyu * half)
            add(cell_of(foot, cs), pl.plane)
            add(cell_of(top, cs), pl.plane + 1)
    for (n, q, side) in getattr(gen, "ladder_edges", ()):
        add(n, q)
    for pl in gen.placements:
        if pl.module in ("ladder", "jump_pad"):
            add(cell_of(pl.pos, cs), pl.plane)
            if pl.module == "ladder":
                d = DIRS.get({0.0: "N", -90.0: "E", 180.0: "S", 90.0: "W"}.get(pl.rot % 360.0 if pl.rot >= 0 else pl.rot, "N"), (0, 0))
                add((cell_of(pl.pos, cs)[0] + d[0], cell_of(pl.pos, cs)[1] + d[1]), pl.plane + 1, pl.plane + 2)
    if include_markers:
        for m in gen.markers:
            if m.kind in ("spawn", "extraction", "boss", "upgrade"):
                add(cell_of(m.pos, cs), plane_of(m.pos, fh))
            elif m.kind == "enemy_zone":
                for sp in m.data.get("spawn_points", []):
                    add(cell_of(sp, cs), plane_of(sp, fh))
    return av
