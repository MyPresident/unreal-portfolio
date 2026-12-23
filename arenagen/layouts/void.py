"""VOID - surreal floating islands. Platforms at different heights over nothing,
joined by catwalk bridges and paired jump pads. Non-linear; movement and
survival."""
from .common import Builder


def _dist(a, b):
    return abs(a.center()[0] - b.center()[0]) + abs(a.center()[1] - b.center()[1])


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H, m = b.W, b.H, b.margin
    big = W >= 38
    n = 6 + int(round(s.complexity * 4)) + (2 if big else 0)
    islands = []
    for _ in range(n * 50):
        if len(islands) >= n:
            break
        w = rng.randint(4, 8)
        h = rng.randint(4, 8)
        x0 = rng.randint(m, W - m - w)
        y0 = rng.randint(m, H - m - h)
        buf = [c for c in b.rect_cells(x0 - 2, y0 - 2, w + 4, h + 4) if b.in_bounds(c)]
        if any(c in b.owner for c in buf):
            continue
        mp = b.max_planes
        plane = rng.weighted([(0, 3), (1, 2 * s.verticality + 0.2), (2, s.verticality)][:mp])
        kind = "arena" if (w >= 5 and h >= 5) else "yard"
        z = b.add_rect(kind, x0, y0, w, h, plane, walled=False, support="none", name="Island %d" % (len(islands) + 1))
        if z:
            islands.append(z)
    if len(islands) < 3:
        return {}
    # spanning tree: bridges when close + level, jump pads otherwise
    connected = [islands[0]]
    rest = islands[1:]
    while rest:
        _, a, c = min(((_dist(a, c), a, c) for a in connected for c in rest), key=lambda t: t[0])
        made = None
        if a.plane != c.plane or rng.chance(0.35 + 0.3 * s.verticality):
            made = b.jump_link(a, c, max_gap=7)
        if made is None:
            made = b.carve_corridor(a, c, width=1, walled=False)
            if not made:
                made = b.jump_link(a, c, max_gap=9)
        connected.append(c)
        rest.remove(c)
    # extra pads for loops
    extra = int(round(s.complexity * 3)) + 1
    pairs = []
    for i, a in enumerate(islands):
        for c in islands[i + 1:]:
            if not b.has_link(a.id, c.id):
                pairs.append((_dist(a, c), a, c))
    pairs.sort(key=lambda t: t[0])
    for _, a, c in pairs[: extra * 3]:
        if extra <= 0:
            break
        if b.jump_link(a, c, max_gap=7):
            extra -= 1
    sp_host, ex_host = b.far_pair(islands)
    b.attach_room(sp_host, "spawn", 3, 3, walled=False, support="none", name="Spawn")
    b.attach_room(ex_host, "extraction", 3, 3, walled=False, support="none", name="Extraction")
    hosts = rng.shuffle([z for z in islands if z not in (sp_host, ex_host)]) or islands
    for i in range(s.upgrade_rooms):
        b.attach_room(hosts[i % len(hosts)], "upgrade", 3, 3, walled=False, support="none", name="Upgrade %d" % (i + 1))
    b.ensure_connected()
    b.add_loops(s.target_loops())
    return {"islands": [z.id for z in islands]}
