"""Budgeted encounter polish. Break exposed lanes with themed, flankable props."""
from collections import Counter

from .model import ORDER, step
from .templates import Ctx
from .validate import sight_runs


def apply(gen):
    added = 0
    for zone in gen.b.zones:
        # Keep boss arenas, shops and narrow connecting halls clear.
        if not zone.is_combat() or zone.kind == "boss":
            continue
        ctx = Ctx(gen, zone, gen.rng.sub("tactical%d" % zone.id))
        if not ctx.local_ok(min_frac=1.0):
            continue
        budget = min(3, max(0, int(len(zone.cells) * gen.s.cover_density / 18)))
        target = max(4, int((16.0 + gen.s.openness * 12.0) / ctx.cs))
        # Compact pieces leave a full tile around them for fast movement.
        kinds = [k for k in ctx.th.covers if k.high and max(k.size[:2]) <= ctx.cs - 0.6]
        if not kinds:
            continue
        placed = []
        for _ in range(budget):
            scores = Counter()
            for run in sight_runs(gen, zone, zone.plane):
                if len(run) <= target:
                    continue
                for i, c in enumerate(run[1:-1], 1):
                    scores[c] += (len(run) - target) / (1.0 + abs(i - (len(run) - 1) / 2.0))
            candidates = sorted(scores, key=lambda c: (-scores[c], c))
            accepted = False
            for c in candidates:
                if ctx.near_protected(c, 1) or not ctx.free(c) or ctx.is_lane(c):
                    continue
                if any(max(abs(c[0] - q[0]), abs(c[1] - q[1])) < 3 for q in placed):
                    continue
                # Both axes have room to pass; do not turn a broad lane into a choke.
                if not all(ctx.w.walkable(step(c, sd), zone.plane)
                           and step(c, sd) in zone.cells
                           and not ctx.w.wall_at(c, zone.plane, sd) for sd in ORDER):
                    continue
                if not ctx.cover(c, high=True, kinds=kinds):
                    continue
                if not ctx.local_ok(min_frac=1.0):
                    ctx.remove_last_cover()
                    continue
                placed.append(c)
                added += 1
                accepted = True
                break
            if not accepted:
                break
    gen.tactical_props = added
