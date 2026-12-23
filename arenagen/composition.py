"""Readable prop arrangements in room space, with the entry as their forward axis."""
from .model import ORDER, step


ANCHORS = {
    "loading_bay": ((0.40, 0.58, True), (0.68, 0.40, False), (0.65, 0.78, False)),
    "staggered_cover": ((0.28, 0.36, False), (0.68, 0.57, True), (0.30, 0.78, False),
                        (0.70, 0.86, False)),
    "perimeter_bays": ((0.22, 0.60, True), (0.78, 0.74, True), (0.24, 0.32, False),
                       (0.76, 0.40, False)),
}


def apply(ctx, style):
    if ctx.s.cover_density <= 0 or len(ctx.z.cells) < 25:
        return False
    x0, y0, x1, y1 = ctx.bbox()
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    ent = ctx.entry_states[0]
    dx, dy = cx - ent[0], cy - ent[1]
    # Cardinal frame points into the room from its first entrance.
    forward = ((1 if dx >= 0 else -1), 0) if abs(dx) > abs(dy) else (0, (1 if dy >= 0 else -1))
    right = (forward[1], -forward[0])
    width = (x1 - x0) if right[0] else (y1 - y0)
    depth = (x1 - x0) if forward[0] else (y1 - y0)
    count = 0
    taken = []
    # A coherent subset of the theme's prop palette, rather than a different
    # prop at every cell. Large cars/containers remain available to other templates.
    high = [k for k in ctx.th.covers if k.high and k.size[2] >= 1.8
            and max(k.size[:2]) <= ctx.cs - 0.6]
    low = [k for k in ctx.th.covers if not k.high and k.size[2] <= 1.4
           and max(k.size[:2]) <= ctx.cs - 0.6]
    if not high or not low:
        return False
    hero = ctx.rng.weighted([(k, k.weight) for k in high])
    support = ctx.rng.weighted([(k, k.weight) for k in low])
    budget = min(len(ANCHORS[style]), max(2, int(2 + ctx.s.cover_density * 3)))
    for u, v, tall in ANCHORS[style][:budget]:
        target = (cx + (u - 0.5) * width * right[0] + (v - 0.5) * depth * forward[0],
                  cy + (u - 0.5) * width * right[1] + (v - 0.5) * depth * forward[1])
        candidates = sorted(ctx.cells(), key=lambda c: ((c[0] - target[0]) ** 2 + (c[1] - target[1]) ** 2, c))
        for c in candidates:
            if not ctx.free(c) or ctx.near_protected(c, 1) or ctx.is_lane(c):
                continue
            if any(max(abs(c[0] - q[0]), abs(c[1] - q[1])) < 2 for q in taken):
                continue
            if tall and not all(step(c, sd) in ctx.z.cells
                                and ctx.w.walkable(step(c, sd), ctx.plane_of(c))
                                and not ctx.w.wall_at(c, ctx.plane_of(c), sd) for sd in ORDER):
                continue
            # Turn the long side across the player's advance to provide cover
            # with two visible ends, rather than a wall pointing down the lane.
            kind = hero if tall else support
            long_x = kind.size[0] >= kind.size[1]
            rot = 0.0 if long_x == bool(right[0]) else 90.0
            if not ctx.cover(c, high=tall, kinds=[kind], rot=rot):
                continue
            if not ctx.local_ok():
                ctx.remove_last_cover()
                continue
            taken.append(c)
            count += 1
            break
    return count >= 2
