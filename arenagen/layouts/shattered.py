"""SHATTERED - ruins / open combat. Large irregular blob yards grown from seeds,
touching each other through wide openings, a few elevated remnants, and
walled building shells scattered between them. Large, destructed, expansive."""
import math
from .common import Builder


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H, m = b.W, b.H, b.margin
    big = W >= 38
    n = 4 + int(round(s.complexity * 3)) + (1 if big else 0)
    inner = (W - 2 * m) * (H - 2 * m)
    area = int(max(24, min(90, inner * 0.6 / n)))
    # building shells first so blobs grow around them
    shells = []
    for _ in range(int(1 + s.complexity * 3)):
        sw, sh = rng.randint(4, 5), rng.randint(4, 5)
        for _t in range(30):
            x0 = rng.randint(m + 1, W - m - sw - 1)
            y0 = rng.randint(m + 1, H - m - sh - 1)
            if b.free([c for c in b.rect_cells(x0 - 1, y0 - 1, sw + 2, sh + 2) if b.in_bounds(c)]):
                z = b.add_rect("arena", x0, y0, sw, sh, 0, walled=True, name="Shell %d" % (len(shells) + 1))
                if z:
                    shells.append(z)
                break
    # seeds spread out
    seeds = []
    rmin = math.sqrt(area) * 0.9
    for _ in range(400):
        if len(seeds) >= n:
            break
        c = (rng.randint(m, W - m - 1), rng.randint(m, H - m - 1))
        if c in b.owner:
            continue
        if all(abs(c[0] - q[0]) + abs(c[1] - q[1]) >= rmin for q in seeds):
            seeds.append(c)
    blobs = []
    for i, seed in enumerate(seeds):
        cells = b.grow_blob(seed, area + rng.randint(-8, 8))
        if len(cells) < 12:
            for c in cells:
                b.owner.pop(c, None)
            continue
        plane = 0
        if b.max_planes >= 2 and len(blobs) >= 2 and rng.chance(0.5 * s.verticality):
            plane = 1
        z = b.add_zone("yard", cells, plane, walled=False, support="solid", name="Field %d" % (i + 1))
        blobs.append(z)
    if len(blobs) < 2:
        return {}
    # wide openings between touching blobs, doors into shells
    for i, za in enumerate(blobs):
        for zb in blobs[i + 1:]:
            if b.shared_edges(za, zb):
                b.link_zones(za, zb, width=3 if za.plane == zb.plane else 1)
    for sh in shells:
        linked = 0
        for nid in b.neighbors_of(sh):
            if b.zones[nid].kind == "yard" and b.link_zones(sh, b.zones[nid]):
                linked += 1
                if linked >= 2:
                    break
        if linked == 0:
            near = min(blobs, key=lambda z: abs(z.center()[0] - sh.center()[0]) + abs(z.center()[1] - sh.center()[1]))
            b.carve_corridor(sh, near, width=1, walled=False)
    sp_host, ex_host = b.far_pair(blobs)
    b.attach_room(sp_host, "spawn", 3, 3, walled=True, name="Spawn")
    b.attach_room(ex_host, "extraction", 3, 3, walled=True, name="Extraction")
    hosts = rng.shuffle([z for z in blobs if z not in (sp_host, ex_host)]) or blobs
    for i in range(s.upgrade_rooms):
        b.attach_room(hosts[i % len(hosts)], "upgrade", 3, 3, walled=True, name="Upgrade %d" % (i + 1))
    b.ensure_connected()
    b.add_loops(s.target_loops())
    return {"blobs": [z.id for z in blobs], "shells": [z.id for z in shells]}
