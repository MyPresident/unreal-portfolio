"""LAB - bio-research. A central core chamber wrapped by a gallery ring (a
catwalk corridor that looks down into the core), with lab chambers around the
ring and doors between neighbouring chambers. Tight + open mix."""
from .common import Builder
from ..model import step, OPP


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H = b.W, b.H
    big = W >= 38
    cx, cy = W // 2, H // 2
    core_sz = 9 if big else (7 if W >= 30 else 6)
    core = b.add_rect_near("hub", cx, cy, core_sz, core_sz, 0, walled=False, name="Core")
    x0, y0, x1, y1 = core.bbox()
    rw = 2 if big else 1
    ring_cells = [c for c in b.rect_cells(x0 - rw, y0 - rw, core_sz + 2 * rw, core_sz + 2 * rw) if c not in core.cells]
    gallery = (b.max_planes >= 2 and s.verticality > 0.35)
    ring = b.add_zone("corridor", ring_cells, 0, walled=False, tags=({"gallery"} if gallery else set()), name="Gallery")
    # core <-> ring: openings on all four sides
    mid = {"N": ((x0 + x1) // 2, y1), "S": ((x0 + x1) // 2, y0), "E": (x1, (y0 + y1) // 2), "W": (x0, (y0 + y1) // 2)}
    for side, cell in mid.items():
        b.link_zones(core, ring, kind="open", width=3, edge=(cell, side), allow_multiple=True)
    # chambers around the ring
    rx0, ry0, rx1, ry1 = ring.bbox()
    chambers = []
    spots = [
        ("N", (cx, ry1 + 1)), ("S", (cx, ry0 - 1)), ("E", (rx1 + 1, cy)), ("W", (rx0 - 1, cy)),
        ("NE", (rx1 + 1, ry1 + 1)), ("NW", (rx0 - 1, ry1 + 1)), ("SE", (rx1 + 1, ry0 - 1)), ("SW", (rx0 - 1, ry0 - 1)),
    ]
    for key, (px, py) in spots:
        w = rng.randint(5, 7 if big else 6)
        h = rng.randint(5, 7 if big else 6)
        if key == "N":
            x, y = px - w // 2, py
        elif key == "S":
            x, y = px - w // 2, py - h + 1
        elif key == "E":
            x, y = px, py - h // 2
        elif key == "W":
            x, y = px - w + 1, py - h // 2
        elif key == "NE":
            x, y = px, py
        elif key == "NW":
            x, y = px - w + 1, py
        elif key == "SE":
            x, y = px, py - h + 1
        else:
            x, y = px - w + 1, py - h + 1
        plane = 1 if (b.max_planes >= 2 and key in ("NE", "SW") and rng.chance(0.6 * s.verticality)) else 0
        z = b.add_rect("arena", x, y, w, h, plane, walled=True, name="Lab %s" % key)
        if z is None:
            z = b.add_rect_near("arena", x + w / 2.0, y + h / 2.0, w - 1, h - 1, plane, spread=2, walled=True, name="Lab %s" % key)
        if z:
            chambers.append(z)
    for z in chambers:
        if b.shared_edges(z, ring):
            b.link_zones(z, ring)
        else:
            b.carve_corridor(z, ring, width=1)
    for i, za in enumerate(chambers):
        for zb in chambers[i + 1:]:
            if b.shared_edges(za, zb) and rng.chance(0.35 + 0.4 * s.complexity):
                b.link_zones(za, zb)
    if len(chambers) >= 2:
        sp_host, ex_host = b.far_pair(chambers)
        b.attach_room(sp_host, "spawn", 3, 3, name="Spawn")
        b.attach_room(ex_host, "extraction", 3, 3, name="Extraction")
        hosts = rng.shuffle([z for z in chambers if z not in (sp_host, ex_host)]) or chambers
        for i in range(s.upgrade_rooms):
            b.attach_room(hosts[i % len(hosts)], "upgrade", 3, 3, name="Upgrade %d" % (i + 1))
    b.ensure_connected()
    b.add_loops(s.target_loops())
    return {"core": core.id, "ring": ring.id, "chambers": [z.id for z in chambers]}
