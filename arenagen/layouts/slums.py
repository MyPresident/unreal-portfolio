"""SLUMS - street city. A grid of avenues and alleys between city blocks. Blocks
become rooftop arenas (fire escapes / stairs up from the street), fenced
courtyards, warehouses, or solid building masses. Dense, vertical, multi-level."""
from .common import Builder


def _positions(b, total):
    s, rng = b.s, b.rng
    m = b.margin
    big = b.W >= 38
    pos = m
    items = []
    while pos < total - m:
        block = rng.randint(5, 9 if big else 8)
        if pos + block > total - m:
            block = total - m - pos
        if block < 3:
            # fold a sliver into the previous street
            if items and items[-1][0] == "street":
                items[-1] = ("street", items[-1][1], items[-1][2] + block)
            break
        items.append(("block", pos, block))
        pos += block
        if pos >= total - m - 3:
            break
        sw = 2 if rng.chance(0.5 + 0.3 * s.openness) else 1
        items.append(("street", pos, sw))
        pos += sw
    return items


def build(b: Builder):
    s, rng = b.s, b.rng
    W, H, m = b.W, b.H, b.margin
    fh = s.floor_height
    xs = _positions(b, W)
    ys = _positions(b, H)
    streets = []
    for kind, x, w in xs:
        if kind == "street":
            streets += b.add_zone_components("corridor", b.rect_cells(x, m, w, H - 2 * m), 0, walled=True, name="Street")
    for kind, y, h in ys:
        if kind == "street":
            streets += b.add_zone_components("corridor", b.rect_cells(m, y, W - 2 * m, h), 0, walled=True, name="Alley")
    blocks = []
    p_roof = (0.25 + 0.45 * s.verticality) if b.max_planes >= 2 else 0.0
    for kx, x, w in xs:
        if kx != "block":
            continue
        for ky, y, h in ys:
            if ky != "block":
                continue
            r = rng.random()
            if w < 4 or h < 4:
                if rng.chance(0.5):
                    z = b.add_rect("arena", x, y, w, h, 0, walled=True, roofed=True, name="Shop")
                    if z:
                        blocks.append(z)
                else:
                    b.add_filler(x, y, w, h, fh * rng.choice([2, 3]))
                continue
            if r < p_roof:
                plane = 1 if (b.max_planes == 2 or rng.chance(0.55)) else 2
                z = b.add_rect("arena", x, y, w, h, plane, walled=False, support="solid", template="rooftop", name="Rooftop")
            elif r < p_roof + 0.28:
                z = b.add_rect("yard", x, y, w, h, 0, walled=True, name="Courtyard")
            elif r < p_roof + 0.52:
                z = b.add_rect("arena", x, y, w, h, 0, walled=True, roofed=True, name="Warehouse")
            else:
                b.add_filler(x, y, w, h, fh * rng.choice([2, 3, 3]))
                continue
            if z:
                blocks.append(z)
    if len(blocks) < 3:
        return {}
    # roles
    ground = [z for z in blocks if z.plane == 0] or blocks
    small = sorted(ground, key=lambda z: len(z.cells))[: max(3, len(ground) // 2)]
    sp, ex = b.far_pair(small if len(small) >= 2 else blocks)
    sp.kind, sp.name, sp.walled, sp.template = "spawn", "Spawn", True, ""
    ex.kind, ex.name, ex.walled, ex.template = "extraction", "Extraction", True, ""
    rest = [z for z in small if z not in (sp, ex)]
    combat_left = sum(1 for z in blocks if z.kind in ("arena", "hub", "yard"))
    n_up = max(0, min(s.upgrade_rooms, combat_left - 3))
    for i, z in enumerate(rest[:n_up]):
        z.kind, z.name, z.walled, z.template = "upgrade", "Upgrade %d" % (i + 1), True, ""
    # links: blocks to adjacent streets (ladders/stairs for rooftops), streets to streets
    for z in blocks:
        n_links = 0
        for nid in b.neighbors_of(z):
            n = b.zones[nid]
            if n.kind == "corridor" and b.link_zones(z, n):
                n_links += 1
        # a second way up onto big rooftops
        if z.plane > 0 and len(z.cells) >= 30:
            for nid in b.neighbors_of(z):
                n = b.zones[nid]
                if n.kind == "corridor":
                    b.link_zones(z, n, allow_multiple=True)
                    break
    for st in streets:
        for nid in b.neighbors_of(st):
            n = b.zones[nid]
            if n.kind == "corridor":
                b.link_zones(st, n, kind="open")
    b.ensure_connected()
    b.add_loops(s.target_loops(), allow_corridors=False)
    return {"blocks": [z.id for z in blocks], "streets": [z.id for z in streets]}
