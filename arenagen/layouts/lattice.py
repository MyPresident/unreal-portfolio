"""LATTICE - corporate complex. BSP-split rooms on a lattice of corridors, the
largest room is an atrium hub, a share of rooms sit on a mezzanine plane.
Tight, intense, multi-route."""
from .common import Builder


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H, m = b.W, b.H, b.margin
    big = W >= 38
    cw = 2 if s.openness > 0.55 else 1
    max_leaf = 9 if big else (8 if W >= 30 else 7)
    min_leaf = 4
    leaves, strips = [], []

    def split(x0, y0, w, h, depth):
        can_x = w >= 2 * min_leaf + cw
        can_y = h >= 2 * min_leaf + cw
        small = w <= max_leaf and h <= max_leaf
        if (not can_x and not can_y) or depth > 7 or (small and not rng.chance(0.3 * s.complexity)):
            leaves.append((x0, y0, w, h))
            return
        if can_x and (not can_y or w > h or (w == h and rng.chance(0.5))):
            k = rng.randint(min_leaf, w - min_leaf - cw)
            strips.append((x0 + k, y0, cw, h))
            split(x0, y0, k, h, depth + 1)
            split(x0 + k + cw, y0, w - k - cw, h, depth + 1)
        else:
            k = rng.randint(min_leaf, h - min_leaf - cw)
            strips.append((x0, y0 + k, w, cw))
            split(x0, y0, w, k, depth + 1)
            split(x0, y0 + k + cw, w, h - k - cw, depth + 1)

    split(m, m, W - 2 * m, H - 2 * m, 0)
    corridors = []
    for (x0, y0, w, h) in strips:
        corridors += b.add_zone_components("corridor", b.rect_cells(x0, y0, w, h), 0, walled=True)
    leaves.sort(key=lambda r: -(r[2] * r[3]))
    rooms = []
    for i, (x0, y0, w, h) in enumerate(leaves):
        if i == 0:
            z = b.add_rect("hub", x0, y0, w, h, 0, walled=(s.openness < 0.6), name="Atrium")
        else:
            plane = 0
            if b.max_planes >= 2 and w >= 5 and h >= 5 and rng.chance(0.55 * s.verticality):
                plane = 1
            kind = "yard" if (s.openness > 0.7 and rng.chance(0.4)) else "arena"
            z = b.add_rect(kind, x0, y0, w, h, plane, walled=(kind != "yard"), name="Room %d" % i)
        if z:
            rooms.append(z)
    # roles: spawn / extraction = far pair among the smaller rooms, upgrades = smallest
    small = sorted([z for z in rooms if z.kind != "hub"], key=lambda z: len(z.cells))[: max(4, len(rooms) // 2)]
    if len(small) >= 2:
        sp, ex = b.far_pair(small)
        sp.kind, sp.name, sp.plane, sp.walled = "spawn", "Spawn", 0, True
        ex.kind, ex.name, ex.walled = "extraction", "Extraction", True
        rest = [z for z in small if z not in (sp, ex)]
        combat_left = sum(1 for z in rooms if z.kind in ("arena", "hub", "yard"))
        n_up = max(0, min(s.upgrade_rooms, combat_left - 3))
        for i, z in enumerate(rest[:n_up]):
            z.kind, z.name, z.walled = "upgrade", "Upgrade %d" % (i + 1), True
    # links: rooms to every adjacent corridor, corridors to corridors, some room-room doors
    for z in rooms:
        for nid in b.neighbors_of(z):
            n = b.zones[nid]
            if n.kind == "corridor":
                b.link_zones(z, n)
    for c in corridors:
        for nid in b.neighbors_of(c):
            n = b.zones[nid]
            if n.kind == "corridor":
                b.link_zones(c, n, kind="open")
    p_door = 0.25 + 0.4 * s.complexity
    for z in rooms:
        if z.kind in ("spawn", "extraction", "upgrade"):
            continue
        for nid in b.neighbors_of(z):
            n = b.zones[nid]
            if n.kind in ("arena", "hub", "yard") and rng.chance(p_door):
                b.link_zones(z, n)
    b.ensure_connected()
    b.add_loops(s.target_loops(), allow_corridors=False)
    return {"rooms": [z.id for z in rooms]}
