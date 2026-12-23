"""UNDERBELLY - industrial sewers. Sump chambers scattered through the map,
joined by a spanning tree of tunnels (a wide trunk, narrow branches), then
extra tunnels for flanking loops. Dark, claustrophobic, layered."""
from .common import Builder


def _dist(a, b):
    return abs(a.center()[0] - b.center()[0]) + abs(a.center()[1] - b.center()[1])


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H, m = b.W, b.H, b.margin
    big = W >= 38
    n = 5 + int(round(s.complexity * 3)) + (2 if big else 0)
    chambers = []
    for _ in range(n * 40):
        if len(chambers) >= n:
            break
        w = rng.randint(5, 9 if big else 8)
        h = rng.randint(5, 8)
        x0 = rng.randint(m, W - m - w)
        y0 = rng.randint(m, H - m - h)
        buf = [c for c in b.rect_cells(x0 - 2, y0 - 2, w + 4, h + 4) if b.in_bounds(c)]
        if any(c in b.owner for c in buf):
            continue
        plane = 1 if (b.max_planes >= 2 and rng.chance(0.45 * s.verticality + 0.1)) else 0
        z = b.add_rect("arena", x0, y0, w, h, plane, walled=True, name="Sump %d" % (len(chambers) + 1))
        if z:
            chambers.append(z)
    if len(chambers) < 3:
        return {}
    # spanning tree (Prim) of tunnels
    connected = [chambers[0]]
    rest = chambers[1:]
    k = 0
    while rest:
        _, a, c = min(((_dist(a, c), a, c) for a in connected for c in rest), key=lambda t: t[0])
        width = 2 if (k < 3 and s.openness > 0.3) else 1
        b.carve_corridor(a, c, width=width)
        connected.append(c)
        rest.remove(c)
        k += 1
    sp_host, ex_host = b.far_pair(chambers)
    b.attach_room(sp_host, "spawn", 3, 3, name="Spawn")
    b.attach_room(ex_host, "extraction", 3, 3, name="Extraction")
    hosts = rng.shuffle([z for z in chambers if z not in (sp_host, ex_host)]) or chambers
    for i in range(s.upgrade_rooms):
        b.attach_room(hosts[i % len(hosts)], "upgrade", 3, 3, name="Upgrade %d" % (i + 1))
    b.ensure_connected()
    b.add_loops(s.target_loops() + 1)
    return {"chambers": [z.id for z in chambers]}
