"""CORE - mega structure. Four-fold symmetric cross: a big central core, four
wide spokes to four wing arenas, an outer ring joining the wings, and corner
rooms in the diagonals. Symmetrical, high intensity."""
from .common import Builder


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H = b.W, b.H
    big = W >= 38
    cx, cy = W // 2, H // 2
    small = W < 30
    hub_sz = 11 if big else (9 if W >= 30 else 6)
    hub = b.add_rect("hub", cx - hub_sz // 2, cy - hub_sz // 2, hub_sz, hub_sz, 0, walled=False, name="Core")
    L = 4 if big else (2 if small else 3)
    A = 7 if big else (6 if W >= 30 else 5)
    cw = 2
    hx0, hy0, hx1, hy1 = hub.bbox()
    if b.max_planes >= 2 and s.verticality > 0.3:
        planes = [1, 0, 1, 0] if rng.chance(0.5) else [0, 1, 0, 1]
    else:
        planes = [0, 0, 0, 0]
    arms = {}
    order = ["N", "E", "S", "W"]
    for i, side in enumerate(order):
        if side == "N":
            corr, arena = (cx - cw // 2, hy1 + 1, cw, L), (cx - A // 2, hy1 + 1 + L, A, A)
        elif side == "S":
            corr, arena = (cx - cw // 2, hy0 - L, cw, L), (cx - A // 2, hy0 - L - A, A, A)
        elif side == "E":
            corr, arena = (hx1 + 1, cy - cw // 2, L, cw), (hx1 + 1 + L, cy - A // 2, A, A)
        else:
            corr, arena = (hx0 - L, cy - cw // 2, L, cw), (hx0 - L - A, cy - A // 2, A, A)
        zc = b.add_rect("corridor", *corr, plane=0, walled=True)
        za = b.add_rect("arena", *arena, plane=planes[i], walled=(s.openness < 0.5), name="%s Wing" % side)
        if zc and za:
            b.link_zones(hub, zc, width=2)
            b.link_zones(zc, za)
        arms[side] = za
    if not any(arms.values()):
        # the cross does not fit: fall back to a plain ring of rooms around the hub
        for i, (dx, dy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            z = b.add_rect_near("arena", cx + dx * (hub_sz // 2 + 4), cy + dy * (hub_sz // 2 + 4), 5, 5, planes[i], spread=3, name="Wing %d" % i)
            if z:
                b.carve_corridor(hub, z, width=1)
                arms[order[i]] = z
    # corner rooms in the diagonals (spawn SW, extraction NE, upgrades NW/SE)
    r = 3 if small else 4
    off = hub_sz // 2 + (2 if small else 3)
    corners = {"NE": (cx + off, cy + off), "SW": (cx - off, cy - off), "NW": (cx - off, cy + off), "SE": (cx + off, cy - off)}
    roles = {"SW": ("spawn", "Spawn"), "NE": ("extraction", "Extraction"), "NW": ("upgrade", "Upgrade 1"), "SE": ("upgrade", "Upgrade 2")}
    rooms = {}
    for key, (px, py) in corners.items():
        kind, name = roles[key]
        if kind == "upgrade" and sum(1 for k in rooms.values() if k.kind == "upgrade") >= s.upgrade_rooms:
            kind, name = "arena", "%s Room" % key
        z = b.add_rect_near(kind, px, py, r, r, 0, spread=3, walled=True, name=name)
        if z:
            rooms[key] = z
    # outer ring between consecutive wings
    for i in range(4):
        a, c = arms[order[i]], arms[order[(i + 1) % 4]]
        if a and c:
            b.carve_corridor(a, c, width=1)
    # corner rooms hook into the nearest wing / ring corridor
    for key, z in rooms.items():
        linked = False
        for nid in b.neighbors_of(z):
            if b.link_zones(z, b.zones[nid]):
                linked = True
                break
        if not linked:
            targets = [a for a in arms.values() if a] or [hub]
            near = min(targets, key=lambda a: abs(a.center()[0] - z.center()[0]) + abs(a.center()[1] - z.center()[1]))
            b.carve_corridor(z, near, width=1)
    b.ensure_connected()
    b.add_loops(s.target_loops())
    return {"hub": hub.id, "arms": {k: (v.id if v else -1) for k, v in arms.items()}}
