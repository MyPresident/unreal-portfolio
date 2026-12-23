"""Gameplay markers: spawn, extraction, boss, upgrade rooms, enemy zones with
spawn points, vertical connectors, and the main path."""
from typing import List, Tuple

from .model import Marker, ORDER, DIRS, step, OPP
from .validate import zone_states


def _center_state(gen, zone):
    cx, cy = zone.center()
    best = None
    for c in sorted(zone.cells):
        for p in sorted(gen.world.floor.get(c, ())):
            if not gen.world.walkable(c, p):
                continue
            d = abs(c[0] + 0.5 - cx - 0.5) + abs(c[1] + 0.5 - cy - 0.5) + (0.3 if p != zone.plane else 0)
            if best is None or d < best[0]:
                best = (d, c, p)
    if best is None:
        c = sorted(zone.cells)[0]
        return c, zone.plane
    return best[1], best[2]


def _pos(gen, c, p, dz=0.0):
    cs, fh = gen.s.cell_size, gen.s.floor_height
    return ((c[0] + 0.5) * cs, (c[1] + 0.5) * cs, p * fh + dz)


def choose_roles(gen):
    b = gen.b
    zones = b.zones
    combat = [z for z in zones if z.is_combat()]
    spawn = next((z for z in zones if z.kind == "spawn"), None)
    if spawn is None and combat:
        spawn = min(combat, key=lambda z: len(z.cells))
        spawn.tags.add("spawn")
    ext = next((z for z in zones if z.kind == "extraction"), None)
    if spawn is not None:
        dist = b.graph_distance(spawn.id)
    else:
        dist = {}
    if ext is None and combat:
        far = [z for z in combat if z is not spawn]
        ext = max(far, key=lambda z: dist.get(z.id, 0)) if far else None
        if ext is not None:
            ext.tags.add("extraction")
    boss = None
    if getattr(gen, "archetype", "") == "gauntlet":
        # run stages: the boss is the stage's own boss room (if this stage has one), never a random arena
        boss = next((z for z in zones if z.kind == "boss"), None)
        if boss is not None:
            boss.tags.add("boss")
    elif gen.s.boss_arena and combat:
        cands = [z for z in combat if z not in (spawn, ext)]
        if cands:
            near_spawn = set(b.adjacency().get(spawn.id, set())) if spawn else set()
            pref = [z for z in cands if z.id not in near_spawn] or cands
            boss = max(pref, key=lambda z: (len(z.cells), dist.get(z.id, 0)))
            boss.tags.add("boss")
    return spawn, ext, boss


def main_path(gen, spawn, ext) -> List[int]:
    if spawn is None or ext is None:
        return []
    adj = gen.b.adjacency()
    prev = {spawn.id: None}
    q = [spawn.id]
    while q:
        x = q.pop(0)
        if x == ext.id:
            break
        for y in sorted(adj[x]):
            if y not in prev:
                prev[y] = x
                q.append(y)
    if ext.id not in prev:
        return []
    path = []
    cur = ext.id
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    path.reverse()
    return path


def reachable_states(gen):
    """Every (cx, cy, plane) the player can walk to from the spawn (cached per generator)."""
    cache = getattr(gen, "_reach_cache", None)
    if cache is not None:
        return cache
    start = getattr(gen, "spawn_state", None)
    seen = set()
    if start is not None:
        from collections import deque
        seen.add(start)
        q = deque([start])
        while q:
            x = q.popleft()
            for nb in gen.world.neighbors(x):
                if nb not in seen:
                    seen.add(nb)
                    q.append(nb)
    gen._reach_cache = seen
    return seen


def enemy_spawn_points(gen, zone, n) -> List[Tuple[int, int, int]]:
    from .avoid import avoid_cells
    av = avoid_cells(gen, include_markers=False)
    reach = reachable_states(gen)
    # only spots the player (and so the navmesh) can reach: raised walkways without stairs are scenery
    all_states = [st for st in zone_states(gen.world, zone) if not reach or tuple(st) in reach]
    states = sorted(st for st in all_states if ((st[0], st[1]), st[2]) not in av)
    if not states:
        states = sorted(all_states)
    if not states:
        return []
    x0, y0, x1, y1 = zone.bbox()

    def score(st):
        c = (st[0], st[1])
        edge = min(c[0] - x0, x1 - c[0], c[1] - y0, y1 - c[1])
        return (1.0 if edge <= 1 else 0.0) + (1.5 if st[2] > zone.plane else 0.0)

    chosen = []
    # farthest-point sampling seeded by the best-scoring state
    first = max(states, key=lambda st: (score(st), -st[0], -st[1]))
    chosen.append(first)
    while len(chosen) < n and len(chosen) < len(states):
        def dmin(st):
            return min(abs(st[0] - c[0]) + abs(st[1] - c[1]) + 2 * abs(st[2] - c[2]) for c in chosen)
        nxt = max(states, key=lambda st: (dmin(st) + score(st), -st[0], -st[1]))
        if dmin(nxt) <= 1:
            break
        chosen.append(nxt)
    return chosen


def place_markers(gen, spawn, ext, boss):
    s = gen.s
    cs, fh = s.cell_size, s.floor_height
    M = gen.markers
    if spawn is not None:
        c, p = _center_state(gen, spawn)
        M.append(Marker("spawn", _pos(gen, c, p), spawn.id))
        gen.spawn_state = (c[0], c[1], p)
    if ext is not None:
        c, p = _center_state(gen, ext)
        M.append(Marker("extraction", _pos(gen, c, p), ext.id))
    if boss is not None:
        c, p = _center_state(gen, boss)
        M.append(Marker("boss", _pos(gen, c, p), boss.id))
    for z in gen.b.zones:
        if z.kind == "upgrade":
            c, p = _center_state(gen, z)
            M.append(Marker("upgrade", _pos(gen, c, p), z.id))
    for z in gen.b.zones:
        if not z.is_combat() or z is spawn:
            continue
        w, h = z.size()
        n = max(4, min(10, len(z.cells) // 6))
        pts = enemy_spawn_points(gen, z, n)
        cx, cy = z.center()
        M.append(Marker("enemy_zone", ((cx + 0.5) * cs, (cy + 0.5) * cs, z.plane * fh), z.id,
                        {"radius": max(w, h) * cs / 2.0, "count": len(pts),
                         "spawn_points": [_pos(gen, (st[0], st[1]), st[2]) for st in pts],
                         "boss": "boss" in z.tags}))
    # vertical connectors
    for l in gen.b.links:
        za, zb = gen.b.zones[l.a], gen.b.zones[l.b]
        cell, side = l.edge
        if l.kind in ("stairs", "ramp"):
            bottom = l.cells[-1]
            M.append(Marker("vertical_up", _pos(gen, bottom, za.plane, 0.2), za.id, {"kind": l.kind, "to": zb.plane}))
        elif l.kind == "stairs_in":
            M.append(Marker("vertical_up", _pos(gen, l.cells[0], za.plane, 0.2), zb.id, {"kind": "stairs", "to": zb.plane}))
        elif l.kind == "jump_pad":
            M.append(Marker("vertical_up", _pos(gen, cell, za.plane, 0.2), za.id, {"kind": "jump_pad", "to": zb.plane}))
            if l.target is None:
                M.append(Marker("vertical_down", _pos(gen, step(cell, side), zb.plane, 0.2), zb.id, {"kind": "drop"}))
        elif l.kind == "ladder":
            M.append(Marker("vertical_up", _pos(gen, cell, za.plane, 0.2), za.id, {"kind": "ladder", "to": zb.plane}))
    for (c, p, side) in sorted(gen.drop_edges):
        dx, dy = DIRS[side]
        M.append(Marker("vertical_down", ((c[0] + 0.5 + dx * 0.4) * cs, (c[1] + 0.5 + dy * 0.4) * cs, p * fh + 0.2),
                        gen.b.owner.get(c, -1), {"kind": "drop"}))
    for kind, a, b in gen.markers_extra:
        if kind == "jump":
            M.append(Marker("jump_arc", (a[0], a[1], a[2] + 0.2), -1, {"target": list(b)}))
