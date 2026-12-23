"""Global validation: reachability from spawn over the World, loop count,
sightline analysis. Pure functions over the generator state."""
from typing import Dict, List, Tuple, Set

from .model import ORDER, DIRS, step


def reachable_from(world, start) -> Set[Tuple[int, int, int]]:
    seen = {start}
    stack = [start]
    while stack:
        st = stack.pop()
        for nb in world.neighbors(st):
            if nb not in seen:
                seen.add(nb)
                stack.append(nb)
    return seen


def zone_states(world, zone) -> Set[Tuple[int, int, int]]:
    out = set()
    for c in zone.cells:
        for p in world.floor.get(c, ()):
            if world.walkable(c, p):
                out.add((c[0], c[1], p))
    return out


def reach_report(gen, start) -> Dict:
    seen = reachable_from(gen.world, start)
    per_zone = {}
    worst = 1.0
    for z in gen.b.zones:
        st = zone_states(gen.world, z)
        if not st:
            per_zone[z.id] = 1.0
            continue
        f = len(st & seen) / float(len(st))
        per_zone[z.id] = f
        if z.kind != "corridor" or f < 0.5:
            worst = min(worst, f)
    return {"seen": seen, "per_zone": per_zone, "worst": worst}


def solid_above(gen, c, p) -> bool:
    for q in gen.world.floor.get(c, ()):
        if q > p and gen.cell_support.get((c, q), "solid") == "solid":
            return True
    return False


def sight_runs(gen, zone, plane) -> List[List[Tuple[int, int]]]:
    """Maximal straight runs of mutually visible cells (rows and columns) at a plane."""
    w = gen.world
    x0, y0, x1, y1 = zone.bbox()
    runs = []

    def open_cell(c):
        return (c in zone.cells and w.has_floor(c, plane) and (c[0], c[1], plane) not in w.sight_block
                and not solid_above(gen, c, plane))

    for y in range(y0, y1 + 1):
        run = []
        for x in range(x0, x1 + 1):
            c = (x, y)
            if open_cell(c) and (not run or not w.sight_wall_at(run[-1], plane, "E")):
                run.append(c)
            else:
                if run:
                    runs.append(run)
                run = [c] if open_cell(c) else []
        if run:
            runs.append(run)
    for x in range(x0, x1 + 1):
        run = []
        for y in range(y0, y1 + 1):
            c = (x, y)
            if open_cell(c) and (not run or not w.sight_wall_at(run[-1], plane, "N")):
                run.append(c)
            else:
                if run:
                    runs.append(run)
                run = [c] if open_cell(c) else []
        if run:
            runs.append(run)
    return runs


def longest_sightline(gen, combat_only: bool = True) -> float:
    best = 0
    for z in gen.b.zones:
        if combat_only and not z.is_combat():
            continue
        if not combat_only and z.kind != "corridor":
            continue
        planes = set()
        for c in z.cells:
            planes |= set(gen.world.floor.get(c, ()))
        for p in sorted(planes):
            for r in sight_runs(gen, z, p):
                best = max(best, len(r))
    return best * gen.s.cell_size
