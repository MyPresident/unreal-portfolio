"""Hand edits on top of generated layouts (made in the 2D map editor, a separate tool).

Pure Python. An edits file is edits/<layout name>.json:
    {"layout": "street_gauntlet_2", "fingerprint": {...},
     "add":    [placement, ...]                      # same dicts as layout["placements"], plus "user": true
     "remove": [{"module": "cover_low", "pos": [x, y, z]}, ...]   # generated pieces to drop (matched by module + pos)
     "spawns": {"3": {"add": [[x, y, z], ...], "remove": [[x, y, z], ...]}}}   # combat room pre-spawn spots by round
Everything is in layout (Blender) space, metres. The same seed + settings always generate the same layout, so the
edits re-apply on every preview / bake. If the generated layout no longer matches the fingerprint (settings changed),
nothing is applied and a warning says why.
"""
import json
import math
import os

MATCH_EPS = 0.06          # m: a "remove" entry matches a placement whose pos is this close
SPAWN_CLEAR = 0.6         # m: pre-spawn spots this close to a new solid piece are dropped (enemies would spawn inside it)
SOLID = ("wall", "low_wall", "cover_low", "cover_high", "pillar")


def fingerprint(layout):
    g = layout.get("grid") or {}
    zones = layout.get("zones") or []
    fp = {"grid": [g.get("w"), g.get("h"), g.get("cell")], "zones": len(zones),
          "first_zone": (zones[0].get("bbox") if zones else None), "seed": (layout.get("settings") or {}).get("seed")}
    return json.loads(json.dumps(fp))      # tuples -> lists, so a fresh layout compares equal to a saved one


def path_for(edits_dir, layout):
    return os.path.join(edits_dir, "%s.json" % layout.get("name", "layout"))


def _near(a, b, eps=MATCH_EPS):
    return all(abs(float(x) - float(y)) <= eps for x, y in zip(a, b))


def _inside(pt, p, pad):
    """Is the 2D point inside placement p's rotated footprint grown by pad?"""
    r = math.radians(p.get("rot", 0.0))
    dx, dy = pt[0] - p["pos"][0], pt[1] - p["pos"][1]
    lx = dx * math.cos(r) + dy * math.sin(r)
    ly = -dx * math.sin(r) + dy * math.cos(r)
    return abs(lx) <= p["size"][0] / 2.0 + pad and abs(ly) <= p["size"][1] / 2.0 + pad


def apply(layout, edits_dir):
    """Applies the layout's edits file (if any) in place and returns the layout."""
    path = path_for(edits_dir, layout)
    if not os.path.exists(path):
        return layout
    try:
        ed = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        layout.setdefault("warnings", []).append("user edits unreadable (%s): %s" % (path, e))
        return layout
    fp = ed.get("fingerprint")
    if fp and json.loads(json.dumps(fp)) != fingerprint(layout):
        layout.setdefault("warnings", []).append("user edits for %s skipped: the generated layout changed (settings?)" % layout.get("name"))
        return layout
    pl = layout.get("placements") or []
    removed = []
    for rm in ed.get("remove") or []:
        for i, p in enumerate(pl):
            if p is not None and p.get("module") == rm.get("module") and _near(p["pos"], rm["pos"]):
                removed.append(p)
                pl[i] = None
                break
    pl = [p for p in pl if p is not None]
    added = []
    for a in ed.get("add") or []:
        p = {"module": a["module"], "pos": [float(v) for v in a["pos"]], "size": [float(v) for v in a["size"]],
             "rot": float(a.get("rot", 0.0)), "zone": int(a.get("zone", -1)), "plane": int(a.get("plane", 0)),
             "kit": a.get("kit", ""), "variant": a.get("variant", "user"), "user": True}
        if a.get("joined"):
            p["joined"] = list(a["joined"])
        added.append(p)
    # safety net for hand-drawn walls (the map editor already runs this on save): join near-miss ends, close corners,
    # drop overlaps, so what is built has no slits or z-fighting
    added, wall_rep = clean_walls(added, pl)
    pl.extend(added)
    if wall_rep["warnings"]:
        layout.setdefault("warnings", []).extend("user edits: %s at %.1f, %.1f" % (w["text"], w["pos"][0], w["pos"][1]) for w in wall_rep["warnings"])
    layout["placements"] = pl
    # combat rooms: pre-spawn / reinforcement / turret spots (the generated spots are kept for the map editor)
    rooms = ((layout.get("progression") or {}).get("rooms")) or []
    layout["user_pristine_spots"] = {str(r.get("round")): {"prespawn": list(r.get("prespawn") or []), "reinforce": list(r.get("reinforce") or [])}
                                     for r in rooms if r.get("round") is not None}
    sp = ed.get("spawns") or {}
    dropped = 0
    for r in rooms:
        e = sp.get(str(r.get("round"))) or {}
        for key in ("prespawn", "reinforce"):
            spots = list(r.get(key) or [])
            for rm in e.get("remove") or []:
                spots = [s for s in spots if not _near(s, rm, 0.3)]
            if key == "prespawn":
                for ad in e.get("add") or []:
                    spots.append([float(v) for v in ad])
            keep = []
            for s in spots:
                if any(abs(s[2] - p["pos"][2]) < 1.0 and p["module"] in SOLID and _inside(s, p, SPAWN_CLEAR) for p in added):
                    dropped += 1
                    continue
                keep.append(s)
            r[key] = keep
        if r.get("turrets"):
            r["turrets"] = [t for t in r["turrets"] if not any(p["module"] in SOLID and _inside(t["pos"], p, SPAWN_CLEAR) for p in added)]
    # kept so the map editor can show the generated layout underneath the edits
    layout["user_removed"] = removed
    layout["user_edits"] = {"file": path, "added": len(added), "removed": len(removed), "spawns_dropped": dropped,
                            "walls": {k: v for k, v in wall_rep.items() if k not in ("notes", "warnings")}}
    return layout


# ---------------------------------------------------------------------------------------------------------------------
# Wall cleanup for hand-drawn walls. Shared by the map editor (on every wall change and on save) and by apply() above,
# so the editor shows exactly what gets built. Only YOUR walls are changed; generated pieces are never moved.
#   - walls drawn a few degrees off a 45 deg step are squared up
#   - your walls on the same line that overlap or nearly touch are merged into one (no z-fighting, no seam)
#   - the part of your wall that runs inside an existing generated wall is cut away (or the wall dropped)
#   - wall ends that stop near another wall's end are joined into a closed corner (no slit, no overlap)
#   - wall ends that stop short of, or poke through, another wall are ended just inside its near face (T-junction)
# Joined ends are flagged ("joined") so running it again changes nothing. What it cannot fix is reported as a warning:
# gaps too narrow to walk through, walls clipping side by side, walls or cover blocking a doorway.

WALL_MODULES = ("wall", "low_wall")
LINE_MODULES = ("wall", "low_wall", "railing")
JOIN = 0.35          # m: ends this close to another wall's end / face are joined
ANGLE_SNAP = 3.0     # deg: your walls this close to a multiple of 45 deg are squared up
MIN_LEN = 0.3        # m: shorter leftovers of a cut wall are dropped
EMBED = 0.02         # m: a T-joined end sits this far inside the other wall's face
NARROW = 1.0         # m: open gaps narrower than this can't be walked through (player capsule ~0.9 m)


def _axis(p):
    r = math.radians(float(p.get("rot", 0.0)))
    return math.cos(r), math.sin(r)


def _ends(p):
    ux, uy = _axis(p)
    h = float(p["size"][0]) / 2.0
    x, y = float(p["pos"][0]), float(p["pos"][1])
    return [x - h * ux, y - h * uy], [x + h * ux, y + h * uy]


def _set_ends(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    z = float(p["pos"][2]) if len(p["pos"]) > 2 else 0.0
    p["pos"] = [round((a[0] + b[0]) / 2.0, 4), round((a[1] + b[1]) / 2.0, 4), z]
    p["size"] = [round(length, 4), p["size"][1], p["size"][2]]
    if length > 1e-6:
        p["rot"] = round(math.degrees(math.atan2(dy, dx)), 3)


def _move_end(p, k, pt):
    a, b = _ends(p)
    _set_ends(p, pt if k == 0 else a, pt if k == 1 else b)


def _out(p, k):
    ux, uy = _axis(p)
    return (-ux, -uy) if k == 0 else (ux, uy)


def _level(p):
    return float(p["pos"][2]) if len(p["pos"]) > 2 else 0.0


def _same_level(p, q):
    return abs(_level(p) - _level(q)) < 1.0


def _angle_gap(p, q):
    d = abs((float(p.get("rot", 0.0)) - float(q.get("rot", 0.0))) % 180.0)
    return min(d, 180.0 - d)


def _thick(p):
    return max(float(p["size"][1]), 0.05)


def _coord(p, pt):
    """pt's position along p's axis (0 = p's centre) and its distance off the axis."""
    ux, uy = _axis(p)
    dx, dy = pt[0] - p["pos"][0], pt[1] - p["pos"][1]
    return dx * ux + dy * uy, abs(-dx * uy + dy * ux)


def _joined(p, k):
    return bool((p.get("joined") or [False, False])[k])


def _mark(p, k):
    j = list(p.get("joined") or [False, False])
    j[k] = True
    p["joined"] = j


def _note(rep, kind, pos, text):
    bucket = rep["notes" if kind == "fixed" else "warnings"]
    if kind != "fixed" and any(w["text"].split(":")[0][-12:] == text.split(":")[0][-12:] and math.hypot(w["pos"][0] - pos[0], w["pos"][1] - pos[1]) < 1.2 for w in bucket):
        return          # the same problem seen from its other wall end
    bucket.append({"kind": kind, "pos": [round(pos[0], 2), round(pos[1], 2)], "text": text})


def _merge(walls, rep):
    changed = True
    while changed:
        changed = False
        for i, p in enumerate(walls):
            for q in walls[i + 1:]:
                if p["module"] != q["module"] or not _same_level(p, q) or _angle_gap(p, q) > ANGLE_SNAP:
                    continue
                if _coord(p, q["pos"])[1] > (_thick(p) + _thick(q)) / 2.0 + 0.05:
                    continue
                base, other = (p, q) if p["size"][0] >= q["size"][0] else (q, p)
                h = base["size"][0] / 2.0
                s = sorted(_coord(base, e)[0] for e in _ends(other))
                if s[0] > h + JOIN or s[1] < -h - JOIN:
                    continue
                lo, hi = min(-h, s[0]), max(h, s[1])
                ux, uy = _axis(base)
                cx, cy = base["pos"][0], base["pos"][1]
                _set_ends(base, [cx + lo * ux, cy + lo * uy], [cx + hi * ux, cy + hi * uy])
                base["size"] = [base["size"][0], max(_thick(base), _thick(other)), max(base["size"][2], other["size"][2])]
                base.pop("joined", None)
                walls.remove(other)
                rep["merged"] += 1
                _note(rep, "fixed", base["pos"], "merged two overlapping walls into one")
                changed = True
                break
            if changed:
                break
    return walls


def _trim(walls, gen, rep):
    out = []
    for p in walls:
        h = p["size"][0] / 2.0
        parts = [(-h, h)]
        for g in gen:
            if g.get("module") not in LINE_MODULES or not _same_level(p, g) or _angle_gap(p, g) > ANGLE_SNAP:
                continue
            if _coord(p, g["pos"])[1] >= (_thick(p) + _thick(g)) / 2.0 - 0.01:
                continue
            s = sorted(_coord(p, e)[0] for e in _ends(g))
            nxt = []
            for lo, hi in parts:
                if s[1] <= lo + 0.01 or s[0] >= hi - 0.01:
                    nxt.append((lo, hi))
                    continue
                if s[0] - lo >= MIN_LEN:
                    nxt.append((lo, s[0]))
                if hi - s[1] >= MIN_LEN:
                    nxt.append((s[1], hi))
            parts = nxt
        if parts == [(-h, h)]:
            out.append(p)
            continue
        ux, uy = _axis(p)
        cx, cy = p["pos"][0], p["pos"][1]
        if not parts:
            rep["dropped"] += 1
            _note(rep, "fixed", p["pos"], "removed a wall drawn on top of an existing wall")
            continue
        rep["trimmed"] += 1
        _note(rep, "fixed", p["pos"], "cut the part of your wall that ran inside an existing wall")
        for lo, hi in parts:
            q = json.loads(json.dumps(p))
            q.pop("joined", None)
            _set_ends(q, [cx + lo * ux, cy + lo * uy], [cx + hi * ux, cy + hi * uy])
            out.append(q)
    return out


def _cross(p, k, q):
    """Where p's centre line meets q's centre line, if that is close to p's end k: (gap, point, sin of the angle)."""
    e = _ends(p)[k]
    qa, qb = _ends(q)
    ux, uy = _axis(p)
    vx, vy = qb[0] - qa[0], qb[1] - qa[1]
    den = ux * vy - uy * vx
    if abs(den) < 1e-6:
        return None
    wx, wy = qa[0] - e[0], qa[1] - e[1]
    t = (wx * vy - wy * vx) / den              # along p's axis from the end to the crossing
    s = (wx * uy - wy * ux) / den              # 0..1 along q
    if s < -0.02 or s > 1.02:
        return None
    sin = abs(den) / max(math.hypot(vx, vy), 1e-6)
    face = _thick(q) / 2.0 / max(sin, 0.3)
    ahead = t * (1 if k == 1 else -1)          # > 0: the crossing lies beyond the end (a gap)
    gap = ahead - face if ahead >= 0 else -ahead - face   # gap to the near face, or poke-out past the far face
    if gap > JOIN or -ahead > face + JOIN:
        return None
    return max(gap, 0.0), [e[0] + t * ux, e[1] + t * uy], sin


def _line_x(p, q):
    """Crossing point of p's and q's (infinite) centre lines, or None when they are parallel."""
    (ax, ay), (ux, uy) = p["pos"][:2], _axis(p)
    (bx, by), (vx, vy) = q["pos"][:2], _axis(q)
    den = ux * vy - uy * vx
    if abs(den) < 1e-6:
        return None
    t = ((bx - ax) * vy - (by - ay) * vx) / den
    return [ax + t * ux, ay + t * uy]


def _join(walls, gen, rep):
    lines = [g for g in gen if g.get("module") in LINE_MODULES]
    for p in walls:
        for k in (0, 1):
            if _joined(p, k):
                continue
            e = _ends(p)[k]
            others = [q for q in walls if q is not p] + lines
            best = None
            for q in others:
                if not _same_level(p, q) or _angle_gap(p, q) < 10.0:
                    continue
                for kq, f in enumerate(_ends(q)):
                    d = math.hypot(e[0] - f[0], e[1] - f[1])
                    if d <= JOIN and (best is None or d < best[0]):
                        best = (d, "corner", q, kq, f, 1.0)
            if best is None:
                for q in others:
                    if not _same_level(p, q) or _angle_gap(p, q) < 10.0:
                        continue
                    hit = _cross(p, k, q)
                    if hit is not None and (best is None or hit[0] < best[0]):
                        best = (hit[0], "tee", q, None, hit[1], hit[2])
            if best is None:
                continue
            _, kind, q, kq, f, sin = best
            mine = any(q is w for w in walls)
            if kind == "corner":
                # weld where the two centre lines cross, so neither wall is turned off its line
                w = _line_x(p, q)
                if w is None or math.hypot(w[0] - e[0], w[1] - e[1]) > 2 * JOIN or math.hypot(w[0] - f[0], w[1] - f[1]) > 2 * JOIN:
                    w = [(e[0] + f[0]) / 2.0, (e[1] + f[1]) / 2.0] if mine and not _joined(q, kq) else f
                _move_end(p, k, w)
                o = _out(p, k)
                # closed corner without overlap: p runs on across q's half-thickness, your q stops at p's face
                _move_end(p, k, [w[0] + o[0] * _thick(q) / 2.0, w[1] + o[1] * _thick(q) / 2.0])
                _mark(p, k)
                if mine and not _joined(q, kq):
                    _move_end(q, kq, w)
                    oq = _out(q, kq)
                    _move_end(q, kq, [w[0] - oq[0] * _thick(p) / 2.0, w[1] - oq[1] * _thick(p) / 2.0])
                    _mark(q, kq)
                rep["corners"] += 1
                _note(rep, "fixed", w, "closed a corner")
            else:
                o = _out(p, k)
                d = (_thick(q) / 2.0 - EMBED) / max(sin, 0.3)
                _move_end(p, k, [f[0] - o[0] * d, f[1] - o[1] * d])
                _mark(p, k)
                rep["joined"] += 1
                _note(rep, "fixed", f, "joined a wall end to the wall it meets")
    return walls


def _obb(p, pad=0.0):
    ux, uy = _axis(p)
    return (p["pos"][0], p["pos"][1]), (ux, uy), (-uy, ux), p["size"][0] / 2.0 + pad, max(float(p["size"][1]), 0.05) / 2.0 + pad


def _obb_overlap(p, q, pad=0.0):
    """Separating-axis test of two rotated rectangles (2D footprints)."""
    (cp, ap, bp, hp, wp), (cq, aq, bq, hq, wq) = _obb(p, pad), _obb(q, pad)
    d = (cq[0] - cp[0], cq[1] - cp[1])
    for ax in (ap, bp, aq, bq):
        rp = hp * abs(ap[0] * ax[0] + ap[1] * ax[1]) + wp * abs(bp[0] * ax[0] + bp[1] * ax[1])
        rq = hq * abs(aq[0] * ax[0] + aq[1] * ax[1]) + wq * abs(bq[0] * ax[0] + bq[1] * ax[1])
        if abs(d[0] * ax[0] + d[1] * ax[1]) > rp + rq:
            return False
    return True


def _clear_gap(pt, q):
    """Open distance from a wall end at pt to wall q: to q's face, or to q's end when pt lies beyond it."""
    a, b = _ends(q)
    vx, vy = b[0] - a[0], b[1] - a[1]
    t = ((pt[0] - a[0]) * vx + (pt[1] - a[1]) * vy) / max(vx * vx + vy * vy, 1e-9)
    d = math.hypot(pt[0] - (a[0] + max(0.0, min(1.0, t)) * vx), pt[1] - (a[1] + max(0.0, min(1.0, t)) * vy))
    return d if t <= 0.0 or t >= 1.0 else d - _thick(q) / 2.0


def _warn(walls, solids, gen, rep):
    lines = [g for g in gen if g.get("module") in LINE_MODULES]
    doors = [g for g in gen if g.get("module") == "door"]
    for i, p in enumerate(walls):
        for k in (0, 1):
            if _joined(p, k):
                continue
            e = _ends(p)[k]
            for q in [w for w in walls if w is not p] + lines:
                if not _same_level(p, q):
                    continue
                gap = _clear_gap(e, q)
                if JOIN < gap < NARROW:
                    _note(rep, "warn", e, "%.2f m gap: too narrow to walk through (needs ~1 m), close it or widen it" % gap)
                    break
        for q in walls[i + 1:] + lines:
            if not _same_level(p, q) or _angle_gap(p, q) > ANGLE_SNAP:
                continue
            off = _coord(p, q["pos"])[1]
            if off >= (_thick(p) + _thick(q)) / 2.0 or off < 0.01:
                continue
            h = p["size"][0] / 2.0
            s = sorted(_coord(p, x)[0] for x in _ends(q))
            if min(h, s[1]) - max(-h, s[0]) > 0.05:
                _note(rep, "warn", p["pos"], "walls overlap side by side (they will clip): move one or line them up")
    for p in solids:
        for d in doors:
            if _same_level(p, d) and _obb_overlap(p, d, -0.05):
                _note(rep, "warn", p["pos"], "%s blocks a doorway" % p["module"].replace("_", " "))
                break


def clean_walls(added, generated):
    """Cleans your walls (module wall / low_wall in `added`) against each other and the generated pieces still in the
    layout (`generated`, removed ones excluded). Returns (new added list, report). Pure; inputs are not modified."""
    rep = {"squared": 0, "merged": 0, "trimmed": 0, "dropped": 0, "corners": 0, "joined": 0, "notes": [], "warnings": []}
    added = json.loads(json.dumps(added))
    walls = [p for p in added if p.get("module") in WALL_MODULES]
    rest = [p for p in added if p.get("module") not in WALL_MODULES]
    gen = [g for g in generated if not g.get("user")]
    for p in walls:
        r = float(p.get("rot", 0.0))
        q = round(r / 45.0) * 45.0
        if 1e-3 < abs(r - q) <= ANGLE_SNAP:
            p["rot"] = q
            p.pop("joined", None)
            rep["squared"] += 1
            _note(rep, "fixed", p["pos"], "squared up a wall drawn %.1f deg off" % abs(r - q))
    walls = _merge(walls, rep)
    walls = _trim(walls, gen, rep)
    walls = _join(walls, gen, rep)
    _warn(walls, walls + [p for p in rest if p.get("module") in ("cover_low", "cover_high", "pillar", "support")], gen, rep)
    return rest + walls, rep
