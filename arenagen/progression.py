"""Run progression for gauntlet stages: the encounter order and everything the game logic and an
external prop system (UE5 PCG) need, emitted as layout["progression"].

Gameplay (read by the Unreal run manager):
  rooms[]      in walk order: start, combat x N (round numbers are global: round0 ..), [boss], shop, exit.
               Each: zone id, type, round, bbox / center (m), entry door + exit door (placement indices
               of the "door" placements = gate positions), approach (hallway cells before the room),
               prespawn points (pre-spawned before entry, away from the entry door), reinforcement
               points, side rooms (dead ends opened after the room is cleared).
  shop         item slots: mystery box, pack-a-punch, wall weapons (pos on the wall face, yaw facing in).
  side_rooms[] zone, parent order, door, optional enemy points, reward point.
Prop layer (PCG):
  exclusion[]  boxes (min/max, m) that props must stay out of: doors, the main path, enemy spawns,
               shop items, gates.
  path         polyline through door centres and room centres (the main movement path).
Everything is in Blender-space metres like the rest of the layout (Unreal mirrors Y)."""
from collections import deque
from typing import Dict, List, Optional, Tuple

from .model import DIRS, OPP, ORDER, step
from . import markers as MK

TYPE_OF = {"spawn": "start", "arena": "combat", "boss": "boss", "shop": "shop", "extraction": "exit"}


def _door_index(gen) -> Dict[Tuple[Tuple[int, int], str], int]:
    """(cell in link.a, side) -> placement index of its door frame."""
    cs = gen.s.cell_size
    out = {}
    for i, p in enumerate(gen.placements):
        if p.module != "door":
            continue
        # door pos = centre of the opening: cell centre + half a cell towards the side
        for side, (dx, dy) in DIRS.items():
            cx = p.pos[0] / cs - 0.5 - dx * 0.5
            cy = p.pos[1] / cs - 0.5 - dy * 0.5
            c = (int(round(cx)), int(round(cy)))
            if abs(cx - c[0]) < 0.01 and abs(cy - c[1]) < 0.01 and abs(((p.rot - _yaw(side)) + 180) % 360 - 180) < 1:
                out[(c, side)] = i
    return out


def _yaw(side):
    return {"N": 0.0, "E": -90.0, "S": 180.0, "W": 90.0}[side]


def _door_between(gen, doors, za: int, zb: int) -> Optional[Dict]:
    """The door link between two zones: its placement index, the cell inside each zone, centre."""
    cs = gen.s.cell_size
    for l in gen.b.links:
        if {l.a, l.b} != {za, zb} or l.kind not in ("door", "open"):
            continue
        cell, side = l.edge
        other = step(cell, side)
        idx = doors.get((cell, side), -1)
        dx, dy = DIRS[side]
        centre = ((cell[0] + 0.5 + dx * 0.5) * cs, (cell[1] + 0.5 + dy * 0.5) * cs, gen.b.zones[l.a].plane * gen.s.floor_height)
        inside = {l.a: cell, l.b: other}
        return {"placement": idx, "center": [round(v, 3) for v in centre], "yaw": _yaw(side),
                "cell": {str(k): list(v) for k, v in inside.items()}, "inside": inside, "side": side, "link_a": l.a}
    return None


def _hall_between(gen, za: int, zb: int) -> Optional[int]:
    for z in gen.b.zones:
        if z.kind != "corridor":
            continue
        nb = {l.other(z.id) for l in gen.b.links_of(z.id)}
        if za in nb and zb in nb:
            return z.id
    return None


def _box(c0, c1, z0, z1):
    return {"min": [round(min(c0[0], c1[0]), 3), round(min(c0[1], c1[1]), 3), round(z0, 3)],
            "max": [round(max(c0[0], c1[0]), 3), round(max(c0[1], c1[1]), 3), round(z1, 3)]}


def _cell_box(gen, c, plane, pad=0.0, h=4.0):
    cs, fh = gen.s.cell_size, gen.s.floor_height
    return _box((c[0] * cs - pad, c[1] * cs - pad), ((c[0] + 1) * cs + pad, (c[1] + 1) * cs + pad), plane * fh, plane * fh + h)


def _room_path(gen, zone, a: Tuple[int, int], b: Tuple[int, int]) -> List[Tuple[int, int]]:
    """Shortest walk inside a zone between two of its cells (the lane the player crosses)."""
    w = gen.world
    p = zone.plane
    prev = {a: None}
    q = deque([a])
    while q:
        c = q.popleft()
        if c == b:
            break
        for side in ORDER:
            if w.wall_at(c, p, side):
                continue
            n = step(c, side)
            if n in zone.cells and n not in prev and w.walkable(n, p):
                prev[n] = c
                q.append(n)
    if b not in prev:
        return [a, b]
    out = []
    c = b
    while c is not None:
        out.append(c)
        c = prev[c]
    return out[::-1]


def _shop_slots(gen, zone, entry_cell, exit_cell) -> List[Dict]:
    """Item slots on the shop walls: mystery box opposite the entrance, pack-a-punch on another wall,
    wall weapons spread over the remaining wall cells (never next to a door)."""
    cs, fh = gen.s.cell_size, gen.s.floor_height
    p = zone.plane
    walls = []
    for c in sorted(zone.cells):
        for side in ORDER:
            n = step(c, side)
            if n in zone.cells:
                continue
            if c in (entry_cell, exit_cell) or any(abs(c[0] - d[0]) + abs(c[1] - d[1]) <= 1 for d in (entry_cell, exit_cell) if d):
                continue
            walls.append((c, side))
    if not walls:
        return []
    ex, ey = entry_cell if entry_cell else sorted(zone.cells)[0]

    def far(e):
        return abs(e[0][0] - ex) + abs(e[0][1] - ey)

    def slot(e, kind, inset):
        c, side = e
        dx, dy = DIRS[side]
        pos = ((c[0] + 0.5) * cs + dx * (cs / 2 - inset), (c[1] + 0.5) * cs + dy * (cs / 2 - inset), p * fh)
        # yaw (Blender space, deg about Z) of the direction pointing INTO the room, away from the wall
        into = {"N": -90.0, "S": 90.0, "E": 180.0, "W": 0.0}[side]
        return {"kind": kind, "pos": [round(v, 3) for v in pos], "wall_side": side, "yaw_in": into, "cell": list(c)}

    walls.sort(key=lambda e: -far(e))
    out = [slot(walls[0], "mystery_box", 0.9)]
    taken = {walls[0][0]}
    rest = [e for e in walls if e[0] not in taken]
    if rest:
        # pack-a-punch on a different wall side than the box, as far from it as possible
        bx, by = walls[0][0]
        pap = max(rest, key=lambda e: (e[1] != walls[0][1], abs(e[0][0] - bx) + abs(e[0][1] - by)))
        out.append(slot(pap, "pack_a_punch", 1.0))
        taken.add(pap[0])
    for e in walls:
        if e[0] in taken:
            continue
        if len([o for o in out if o["kind"] == "weapon"]) >= 6:
            break
        out.append(slot(e, "weapon", 0.35))
        taken.add(e[0])
    return out


def _lane_view(gen, zone, c, p):
    """(length, side) of the longest straight run of free cells seen from c that is itself a narrow lane
    (blocked on both flanks for at least 2 cells): a turret there holds the whole lane."""
    w = gen.world
    best = (0, None)

    def shut(x, sd):
        n = step(x, sd)
        return n not in zone.cells or w.wall_at(x, p, sd) or not w.walkable(n, p)
    for sd in ORDER:
        run, lane = 0, 0
        x = c
        while not w.wall_at(x, p, sd):
            n = step(x, sd)
            if n not in zone.cells or not w.walkable(n, p):
                break
            run += 1
            a, b = {"N": ("E", "W"), "S": ("E", "W"), "E": ("N", "S"), "W": ("N", "S")}[sd]
            if shut(n, a) and shut(n, b):
                lane += 1
            x = n
        if lane >= 2 and run > best[0]:
            best = (run, sd)
    return best


def _los(w, cells, p, a, b) -> bool:
    """Grid line of sight at plane p between the centres of cells a and b (eye height: low cover and waist-high
    walls do not block, walls, high cover, buildings and anything outside `cells` do). Walks every cell the segment
    crosses; through an exact corner either way round is enough."""
    def open_cell(c):
        return c in cells and w.has_floor(c, p) and (c[0], c[1], p) not in w.sight_block

    def cross(c, sd):
        if w.sight_wall_at(c, p, sd):
            return None
        n = step(c, sd)
        return n if open_cell(n) else None

    if not open_cell(a) or not open_cell(b):
        return False
    dx, dy = b[0] - a[0], b[1] - a[1]
    sx, sy = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    hx, hy = ("E" if dx > 0 else "W"), ("N" if dy > 0 else "S")
    tdx = abs(1.0 / dx) if dx else float("inf")
    tdy = abs(1.0 / dy) if dy else float("inf")
    tmx, tmy = 0.5 * tdx, 0.5 * tdy
    c = a
    for _ in range(abs(dx) + abs(dy) + 2):
        if c == b:
            return True
        if abs(tmx - tmy) < 1e-9:
            via_x = cross(c, hx)
            via_y = cross(c, hy)
            nxt = None
            if via_x is not None:
                nxt = cross(via_x, hy)
            if nxt is None and via_y is not None:
                nxt = cross(via_y, hx)
            if nxt is None:
                return False
            c = nxt
            tmx += tdx
            tmy += tdy
        elif tmx < tmy:
            c = cross(c, hx)
            if c is None:
                return False
            tmx += tdx
        else:
            c = cross(c, hy)
            if c is None:
                return False
            tmy += tdy
    return c == b


def _turret_spots(gen, zone, ent, exi=None, n=4) -> List[Dict]:
    """Spots for STATIONARY enemies (turrets), chosen by what they can SEE: the cells the player has to cross
    (the lane from the entry door to the exit door) count most, then the area just inside the entry door, then
    the rest of the room. A spot is backed by a wall or a building (never standing free in the open), at least
    4 cells from the entry door, not in a doorway lane; spots that see almost none of the player's route are
    dropped (turrets hidden in corners did nothing). The second spot is picked for the route cells the first
    one cannot see. Facing: the entry door when it is in sight, else the middle of the route it covers."""
    import math
    from .avoid import avoid_cells
    w = gen.world
    p = zone.plane
    av = avoid_cells(gen, include_markers=False)
    cells = set(zone.cells)
    route = list(_room_path(gen, zone, ent, exi)) if (ent and exi) else []
    route = [c for c in route if c in cells]
    near = {c for c in cells if ent and abs(c[0] - ent[0]) + abs(c[1] - ent[1]) <= 2}
    floor = [c for c in sorted(cells) if w.walkable(c, p)]
    cands = []
    for c in floor:
        if (c, p) in av or c in route:
            continue
        if ent and abs(c[0] - ent[0]) + abs(c[1] - ent[1]) < 4:
            continue
        backs = [sd for sd in ORDER if w.wall_at(c, p, sd) or step(c, sd) not in cells]
        if not backs:
            continue
        vis = {q for q in floor if q != c and _los(w, cells, p, c, q)}
        rv = vis & set(route)
        if route and len(rv) < max(2, int(0.25 * len(route))):
            continue
        lane, _ = _lane_view(gen, zone, c, p)
        cands.append({"cell": c, "vis": vis, "route": rv, "near": vis & near, "lane": lane})
    chosen = []
    covered = set()
    while cands and len(chosen) < n:
        def score(k):
            return (1.0 * len(k["route"] - covered) + 0.35 * len(k["route"] & covered) + 0.6 * len(k["near"])
                    + 0.12 * len(k["vis"]) + (2.0 if k["lane"] >= 3 else 0.0))
        cands.sort(key=lambda k: (-score(k), k["cell"]))
        best = cands.pop(0)
        if any(abs(best["cell"][0] - q["cell"][0]) + abs(best["cell"][1] - q["cell"][1]) < 3 for q in chosen):
            continue
        chosen.append(best)
        covered |= best["route"]
    out = []
    for k in chosen:
        c = k["cell"]
        if ent and ent in k["vis"]:
            tx, ty = ent
        elif k["route"]:
            tx = sum(q[0] for q in k["route"]) / float(len(k["route"]))
            ty = sum(q[1] for q in k["route"]) / float(len(k["route"]))
        else:
            tx, ty = zone.center()
        yaw = math.degrees(math.atan2(ty - c[1], tx - c[0]))
        out.append({"pos": list(MK._pos(gen, c, p)), "yaw": round(yaw, 1), "cell": list(c), "lane": k["lane"],
                    "sees_route": len(k["route"]), "route_len": len(route), "sees_entry": bool(ent and ent in k["vis"])})
    return out


def _boss_spot(gen, zone, ent) -> Dict:
    """Where the boss waits: the far half of the boss room, away from the walls (it is big), facing the door."""
    import math
    w = gen.world
    p = zone.plane
    best = None
    for c in sorted(zone.cells):
        if not w.walkable(c, p):
            continue
        clear = min(min([k for k in range(1, 6) if step(c, sd, k) not in zone.cells or not w.walkable(step(c, sd, k), p)] or [6])
                    for sd in ORDER)
        far = abs(c[0] - ent[0]) + abs(c[1] - ent[1]) if ent else 0
        score = far + 2.0 * min(clear, 3)
        if best is None or score > best[0]:
            best = (score, c)
    c = best[1] if best else sorted(zone.cells)[0]
    yaw = math.degrees(math.atan2(ent[1] - c[1], ent[0] - c[0])) if ent else 0.0
    return {"pos": list(MK._pos(gen, c, p)), "yaw": round(yaw, 1), "cell": list(c)}


def build(gen) -> Dict:
    info = getattr(gen.b, "gauntlet", None)
    if not info:
        return {}
    s = gen.s
    cs, fh = s.cell_size, s.floor_height
    zones = gen.b.zones
    doors = _door_index(gen)
    chain = info["chain"]
    rooms = []
    exclusion = []
    path = []
    rnd = int(getattr(s, "round0", 1))
    side_of_parent = {}
    for sid in info.get("sides", []):
        z = zones[sid]
        par = next((int(t.split("_")[1]) for t in z.tags if t.startswith("parent_")), None)
        if par is not None:
            side_of_parent.setdefault(par, []).append(sid)
    prev_room = None
    for order, zid in enumerate(chain):
        z = zones[zid]
        typ = TYPE_OF.get(z.kind, z.kind)
        x0, y0, x1, y1 = z.bbox()
        cx, cy = z.center()
        room = {"order": order, "zone": zid, "type": typ, "name": z.name, "round": 0,
                "bbox": [x0 * cs, y0 * cs, (x1 + 1) * cs, (y1 + 1) * cs], "z": z.plane * fh,
                "center": [round((cx + 0.5) * cs, 3), round((cy + 0.5) * cs, 3), z.plane * fh],
                "cells": [list(c) for c in sorted(z.cells)], "template": z.template,
                "entry": None, "exit": None, "hall_in": None, "approach": [], "prespawn": [], "reinforce": [], "turrets": [],
                "side_rooms": []}
        if typ in ("combat", "boss"):
            room["round"] = rnd
            rnd += 1
        if prev_room is not None:
            hid = _hall_between(gen, prev_room["zone"], zid)
            room["hall_in"] = hid
            if hid is not None:
                d_in = _door_between(gen, doors, hid, zid)
                d_out = _door_between(gen, doors, prev_room["zone"], hid)
                if d_in:
                    room["entry"] = {k: v for k, v in d_in.items() if k not in ("inside",)}
                    room["_entry_cell"] = d_in["inside"][zid]
                if d_out:
                    prev_room["exit"] = {k: v for k, v in d_out.items() if k not in ("inside",)}
                    prev_room["_exit_cell"] = d_out["inside"][prev_room["zone"]]
                hz = zones[hid]
                room["approach"] = [list(c) for c in sorted(hz.cells)]
                hx0, hy0, hx1, hy1 = hz.bbox()
                room["approach_bbox"] = [hx0 * cs, hy0 * cs, (hx1 + 1) * cs, (hy1 + 1) * cs]
                for c in sorted(hz.cells):           # the whole hallway is movement path
                    exclusion.append(dict(_cell_box(gen, c, hz.plane, 0.0, 4.0), kind="path", room=order))
        rooms.append(room)
        prev_room = room
    # spawn points, side rooms, shop slots, in-room path lanes
    for room in rooms:
        z = zones[room["zone"]]
        ent = room.get("_entry_cell")
        exi = room.get("_exit_cell")
        if room["type"] in ("combat", "boss"):
            n = max(6, min(14, len(z.cells) // 4))
            pts = MK.enemy_spawn_points(gen, z, n + 4)
            far = [st for st in pts if not ent or abs(st[0] - ent[0]) + abs(st[1] - ent[1]) >= 3]
            pre = far[:n] if len(far) >= 3 else pts[:n]
            room["prespawn"] = [list(MK._pos(gen, (st[0], st[1]), st[2])) for st in pre]
            rein = [st for st in pts if (not ent or abs(st[0] - ent[0]) + abs(st[1] - ent[1]) >= 4)]
            room["reinforce"] = [list(MK._pos(gen, (st[0], st[1]), st[2])) for st in (rein or pts)]
            for st in pre:
                exclusion.append(dict(_cell_box(gen, (st[0], st[1]), st[2], -1.0, 2.5), kind="spawn", room=room["order"]))
            # enemies waiting inside the room's offices / garages (one each, before the room's own points)
            offices = [zz for zz in zones if zz.kind == "office" and "parent_%d" % z.id in zz.tags]
            for oz in offices:
                for st in MK.enemy_spawn_points(gen, oz, 1):
                    room["prespawn"].insert(0, list(MK._pos(gen, (st[0], st[1]), st[2])))
            room["turrets"] = _turret_spots(gen, z, ent, exi)
            if room["type"] == "boss":
                room["boss_spot"] = _boss_spot(gen, z, ent)
            for t in room["turrets"]:
                exclusion.append(dict(_cell_box(gen, tuple(t["cell"]), z.plane, -0.6, 2.5), kind="spawn", room=room["order"]))
        built = (info.get("structures") or {}).get(z.id)
        if built:
            room["structures"] = {
                "pattern": built["pattern"],
                "offices": [{"zone": oid, "kind": "garage" if "garage" in zones[oid].tags else "office",
                             "bbox": [zones[oid].bbox()[0] * cs, zones[oid].bbox()[1] * cs,
                                      (zones[oid].bbox()[2] + 1) * cs, (zones[oid].bbox()[3] + 1) * cs],
                             "cells": [list(c) for c in sorted(zones[oid].cells)]} for oid in built["offices"]],
                "blocks": [{"bbox": [x0 * cs, y0 * cs, (x0 + w) * cs, (y0 + h) * cs], "height": hm}
                           for (x0, y0, w, h, hm) in built["blocks"]]}
        if room["type"] == "shop":
            room["items"] = _shop_slots(gen, z, ent, exi)
            for it in room["items"]:
                px, py, pz = it["pos"]
                r = 1.6 if it["kind"] != "weapon" else 0.9
                exclusion.append(dict(_box((px - r, py - r), (px + r, py + r), pz, pz + 2.5), kind="shop", room=room["order"]))
        if ent and exi:
            for c in _room_path(gen, z, ent, exi):
                exclusion.append(dict(_cell_box(gen, c, z.plane, -0.8, 3.0), kind="path", room=room["order"]))
        # main path polyline: entry door -> room centre -> exit door
        if room.get("entry"):
            path.append(room["entry"]["center"])
        path.append(room["center"])
        if room.get("exit"):
            path.append(room["exit"]["center"])
        for sid in side_of_parent.get(room["zone"], []):
            sz = zones[sid]
            hid = _hall_between(gen, room["zone"], sid)
            d = _door_between(gen, doors, room["zone"], hid) if hid is not None else None
            sp = MK.enemy_spawn_points(gen, sz, 3)
            sx0, sy0, sx1, sy1 = sz.bbox()
            scx, scy = sz.center()
            side = {"zone": sid, "parent_order": room["order"], "hall": hid,
                    "door": {k: v for k, v in d.items() if k != "inside"} if d else None,
                    "bbox": [sx0 * cs, sy0 * cs, (sx1 + 1) * cs, (sy1 + 1) * cs], "z": sz.plane * fh,
                    "spawn": [list(MK._pos(gen, (st[0], st[1]), st[2])) for st in sp],
                    "reward": [round((scx + 0.5) * cs, 3), round((scy + 0.5) * cs, 3), sz.plane * fh]}
            room["side_rooms"].append(side)
            if hid is not None:
                for c in sorted(zones[hid].cells):
                    exclusion.append(dict(_cell_box(gen, c, 0, 0.0, 4.0), kind="path", room=room["order"]))
    # every door / gate keeps a lane clear on both sides
    for i, p in enumerate(gen.placements):
        if p.module != "door":
            continue
        import math
        a = math.radians(p.rot)
        ux, uy = -math.sin(a), math.cos(a)          # the door's through-direction (its local +Y)
        hx, hy = abs(math.cos(a)) * cs / 2 + abs(ux) * cs * 1.5, abs(math.sin(a)) * cs / 2 + abs(uy) * cs * 1.5
        exclusion.append(dict(_box((p.pos[0] - hx, p.pos[1] - hy), (p.pos[0] + hx, p.pos[1] + hy), p.pos[2], p.pos[2] + 4.0),
                              kind="door", placement=i))
    for r in rooms:
        r.pop("_entry_cell", None)
        r.pop("_exit_cell", None)
    end = rooms[-1] if rooms else None
    return {
        "version": 1,
        "stage": {"round0": int(getattr(s, "round0", 1)), "rounds": int(getattr(s, "rounds", 5)),
                  "end": getattr(s, "stage_end", "shop")},
        "rooms": rooms,
        "exit": end["center"] if end and end["type"] == "exit" else None,
        "exclusion": exclusion,
        "path": path,
    }
