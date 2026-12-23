"""SPIRE - vertical ring arena. A central hub with a tower, a ring of arenas
around it on alternating floor planes, ring corridors between neighbours and
radial spokes to the hub. Fast, open, vertical."""
import math
from .common import Builder


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H = b.W, b.H
    cx, cy = W / 2.0, H / 2.0
    big = W >= 38
    hub_sz = 9 if big else (8 if W >= 30 else 7)
    hub = b.add_rect_near("hub", cx, cy, hub_sz, hub_sz, plane=0, template="spire_tower",
                          walled=False, name="Hub")
    n = 4 + int(round(s.complexity * 2)) + (1 if big else 0)
    arena_sz = 7 if W >= 30 else 6
    if big:
        arena_sz = 8
    R = min(W, H) / 2.0 - arena_sz / 2.0 - 1.5
    mp = b.max_planes
    if mp == 1:
        planes = [0] * n
    elif mp == 2:
        planes = [(i % 2) for i in range(n)]
    else:
        planes = [[0, 1, 2, 1][i % 4] for i in range(n)]
    off = rng.uniform(0, 2 * math.pi)
    arenas = []
    for i in range(n):
        a = off + 2 * math.pi * i / n
        px, py = cx + R * math.cos(a), cy + R * math.sin(a)
        w = arena_sz + rng.randint(-1, 1)
        h = arena_sz + rng.randint(-1, 1)
        z = b.add_rect_near("arena", px, py, w, h, plane=planes[i], spread=5,
                            walled=(s.openness < 0.5), name="Ring %d" % (i + 1))
        if z:
            arenas.append(z)
    # ring corridors between consecutive arenas
    for i in range(len(arenas)):
        a, c = arenas[i], arenas[(i + 1) % len(arenas)]
        if not b.shared_edges(a, c) or not b.link_zones(a, c):
            b.carve_corridor(a, c, width=2 if s.openness > 0.5 else 1)
    # spokes to the hub
    spoke_every = 1 if s.complexity > 0.6 else 2
    for i, a in enumerate(arenas):
        if i % spoke_every == 0 or rng.chance(s.complexity):
            if b.shared_edges(a, hub):
                b.link_zones(a, hub)
            else:
                b.carve_corridor(a, hub, width=1)
    # spawn / extraction / upgrade rooms
    if arenas:
        spawn_host = arenas[0]
        ext_host = arenas[len(arenas) // 2]
        b.attach_room(spawn_host, "spawn", 3, 3, name="Spawn")
        b.attach_room(ext_host, "extraction", 3, 3, name="Extraction")
        hosts = rng.shuffle([a for a in arenas if a not in (spawn_host, ext_host)]) or arenas
        for i in range(s.upgrade_rooms):
            b.attach_room(hosts[i % len(hosts)], "upgrade", 3, 3, name="Upgrade %d" % (i + 1))
    b.ensure_connected()
    b.add_loops(s.target_loops())
    return {"hub": hub.id if hub else -1, "ring": [a.id for a in arenas]}
