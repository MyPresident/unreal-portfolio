// A JavaScript port of two parts of the C++ enemy AI (see excerpts/humanoid-ai): FindPosition's scoring with the
// default profile weights, and the attack budget. Units are centimetres. Not ported: height, herding, stuck handling
// and far-target path points. Movement and shooting are simplified for the demo.
export const PROFILE = {
  ranged: {ideal: 1100, min: 650, max: 1650, slots: false, speed: 430},
  melee: {ideal: 260, min: 150, max: 420, slots: true, speed: 560},
};
export const W = {range: 1, los: 1.4, flank: .8, cut: .7, separation: 1, cover: .35, slot: 1.2};
const MIN_MOVE = 280, MAX_MOVE = 1300, CROWD = 380, SLOTS = 6;
export const CLAIM_RADIUS = Math.min(260, Math.max(150, CROWD * .55));
export const BUDGET = {duration: 2.2, cooldown: 3.5, minGap: .6, crossGap: .25};

const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const wrap = a => Math.abs(((a + 540) % 360 + 360) % 360 - 180), deg = r => r * 180 / Math.PI;

/** Does the segment a-b cross any block (grown by pad)? */
export function blocked(blocks, a, b, pad = 0) {
  return blocks.some(r => {
    let t0 = 0, t1 = 1;
    for (const [p, d, lo, hi] of [[a.x, b.x - a.x, r.x - pad, r.x + r.w + pad], [a.y, b.y - a.y, r.y - pad, r.y + r.h + pad]]) {
      if (Math.abs(d) < 1e-9) { if (p < lo || p > hi) return false; continue; }
      const u = (lo - p) / d, v = (hi - p) / d; t0 = Math.max(t0, Math.min(u, v)); t1 = Math.min(t1, Math.max(u, v));
      if (t0 > t1) return false;
    }
    return true;
  });
}
export const inside = (world, p, pad = 45) => p.x > pad && p.y > pad && p.x < world.w - pad && p.y < world.h - pad
  && !world.blocks.some(r => p.x > r.x - pad && p.x < r.x + r.w + pad && p.y > r.y - pad && p.y < r.y + r.h + pad);

/** Shortest walkable route on a 60 cm grid (stands in for Unreal's navmesh). Returns points or null. */
export function route(world, from, to) {
  if (!blocked(world.blocks, from, to, 40)) return [to];
  const C = 60, cols = Math.ceil(world.w / C), rows = Math.ceil(world.h / C), at = p => [clamp(p.x / C | 0, 0, cols - 1), clamp(p.y / C | 0, 0, rows - 1)];
  world.grid ??= Array.from({length: cols * rows}, (_, i) => inside(world, {x: (i % cols + .5) * C, y: ((i / cols | 0) + .5) * C}, 40));
  const [sx, sy] = at(from), [gx, gy] = at(to), start = sy * cols + sx, goal = gy * cols + gx;
  const cost = new Float32Array(cols * rows).fill(Infinity), prev = new Int32Array(cols * rows).fill(-1), done = new Uint8Array(cols * rows);
  cost[start] = 0; let open = [start];
  const h = i => Math.hypot(i % cols - gx, (i / cols | 0) - gy);
  while (open.length) {
    let k = 0; for (let i = 1; i < open.length; i++) if (cost[open[i]] + h(open[i]) < cost[open[k]] + h(open[k])) k = i;
    const n = open[k]; open[k] = open.at(-1); open.pop(); if (done[n]) continue; done[n] = 1; if (n === goal) break;
    const x = n % cols, y = n / cols | 0;
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
      const u = x + dx, v = y + dy, m = v * cols + u; if ((!dx && !dy) || u < 0 || v < 0 || u >= cols || v >= rows || done[m] || (!world.grid[m] && m !== goal)) continue;
      if (dx && dy && (!world.grid[y * cols + u] || !world.grid[v * cols + x])) continue;
      const c = cost[n] + (dx && dy ? 1.414 : 1); if (c < cost[m]) { cost[m] = c; prev[m] = n; open.push(m); }
    }
  }
  if (prev[goal] < 0) return null;
  const cells = []; for (let n = goal; n !== start && n >= 0; n = prev[n]) cells.unshift({x: (n % cols + .5) * C, y: ((n / cols | 0) + .5) * C});
  cells[cells.length - 1] = to; const out = []; let here = from;          // pull the string tight
  while (cells.length) { let k = cells.length - 1; while (k > 0 && blocked(world.blocks, here, cells[k], 38)) k--; here = cells[k]; out.push(here); cells.splice(0, k + 1); }
  return out;
}

export class Group {
  constructor(world, player) { Object.assign(this, {world, player, enemies: [], grants: [], last: {ranged: -9, melee: -9}, slots: new Map(), exclusive: true, budget: {on: true, ranged: 2, melee: 1}, now: 0}); }

  crowd(self, p) {
    let n = 0;
    for (const e of this.enemies) { if (e === self) continue;
      if (e.goal) { const d = dist(e.goal, p); if (d < CROWD) n += 1 - d / CROWD; }
      const d = dist(e, p); if (d < CROWD) n += .6 * (1 - d / CROWD); }
    return n;
  }
  claimed(self, p) { return this.enemies.some(e => e !== self && e.goal && dist(e.goal, p) < CLAIM_RADIUS); }

  /** The free spot around the player closest to the side this enemy is already on; it keeps it. */
  slotAngle(self) {
    const step = 360 / SLOTS; if (this.slots.has(self)) return this.slots.get(self) * step;
    const bearing = deg(Math.atan2(self.y - this.player.y, self.x - this.player.x)), taken = new Set(this.slots.values());
    let best = 0, diff = Infinity; for (let i = 0; i < SLOTS; i++) if (!taken.has(i) && wrap(bearing - i * step) < diff) { diff = wrap(bearing - i * step); best = i; }
    this.slots.set(self, best); return best * step;
  }

  /** Port of HCTactics::FindPosition: score a ring of candidate points and take the best one that can be reached. */
  findPosition(self, random = Math.random) {
    const {world, player} = this, B = PROFILE[self.kind], sigma = Math.max((B.max - B.min) / 2, 220), raw = [], phase = random() * 25;
    for (const r of [B.ideal * .78, B.ideal, B.ideal * 1.28]) for (let i = 0; i < 14; i++) { const a = (phase + i * 360 / 14) * Math.PI / 180; raw.push({x: player.x + Math.cos(a) * r, y: player.y + Math.sin(a) * r}); }
    for (let i = 0; i < 8; i++) { const a = (phase + i * 45) * Math.PI / 180; raw.push({x: self.x + Math.cos(a) * 480, y: self.y + Math.sin(a) * 480}); }
    const allies = this.enemies.filter(e => e !== self).map(e => e.goal || e), allyAngles = allies.map(a => deg(Math.atan2(a.y - player.y, a.x - player.x)));
    const speed = Math.hypot(player.vx, player.vy), ahead = {x: player.x + player.vx * 1.1, y: player.y + player.vy * 1.1};
    const slot = B.slots ? this.slotAngle(self) : 0, selfToTarget = dist(self, player), to = {x: (player.x - self.x) / (selfToTarget || 1), y: (player.y - self.y) / (selfToTarget || 1)};
    const list = [];
    for (const c of raw) {
      if (!inside(world, c)) continue;
      const move = dist(c, self); if (move > MAX_MOVE * 1.6 && selfToTarget < MAX_MOVE * 1.6) continue;
      const d = dist(c, player), los = !blocked(world.blocks, c, player), dir = {x: (c.x - player.x) / (d || 1), y: (c.y - player.y) / (d || 1)}, bearing = deg(Math.atan2(dir.y, dir.x));
      const range = Math.exp(-(((d - B.ideal) / sigma) ** 2)), flank = clamp((1 - (player.fx * dir.x + player.fy * dir.y)) / 1.6, 0, 1);
      const spread = allyAngles.length ? clamp(Math.min(...allyAngles.map(a => wrap(bearing - a))) / 70, 0, 1) : 1;
      const cut = speed > 250 ? clamp((d - dist(c, ahead)) / (speed * 1.1), -1, 1) : 0;
      const near = {x: c.x - dir.x * 260, y: c.y - dir.y * 260}, cover = los && world.low.some(r => blocked([r], c, near)) ? 1 : 0;
      let mv = .2 * (1 - Math.min(Math.abs(move - 650) / 650, 1)); if (move < MIN_MOVE) mv -= .6; if (move > MAX_MOVE) mv -= .8 * (move - MAX_MOVE) / MAX_MOVE;
      const tc = {x: (c.x - self.x) / (move || 1), y: (c.y - self.y) / (move || 1)};
      if (tc.x * to.x + tc.y * to.y > .6 && d < selfToTarget && !B.slots) mv -= .35;                 // do not walk through the player
      const slotTerm = B.slots ? 1 - clamp(wrap(bearing - slot) / (360 / SLOTS), 0, 1) : 0;
      const parts = {'keep range': W.range * range, 'firing angle': W.los * (los ? 1 : -1), flank: W.flank * flank, 'spread out': W.flank * .6 * spread, 'cut off escape': W.cut * cut, 'use cover': W.cover * cover};
      const score = Object.values(parts).reduce((a, b) => a + b) - W.separation * this.crowd(self, c) + W.slot * slotTerm + mv
        + (self.goal && dist(c, self.goal) < 200 ? .3 : 0) - (blocked(world.blocks, self, c, 30) ? .15 : 0) + random() * .06;
      const why = Object.entries({...parts, 'firing angle': parts['firing angle'] * .8}).reduce((a, b) => b[1] > a[1] ? b : a)[0];
      list.push({...c, score, why, los, claimed: this.claimed(self, c)});
    }
    list.sort((a, b) => b.score - a.score);
    for (const pass of this.exclusive ? [0, 1] : [1]) {
      let checked = 0;
      for (const c of list) {
        if (!pass && c.claimed) continue; if (checked++ >= 4) break;
        const path = route(world, self, c); if (!path) continue;
        let length = 0, p = self; for (const q of path) { length += dist(p, q); p = q; }
        if (length > dist(self, c) * 2.4 + 300) continue;
        return {spot: c, path, candidates: list};
      }
    }
    return {spot: null, path: null, candidates: list};
  }

  count(kind) { return this.grants.filter(g => g.kind === kind && g.until > this.now).length; }
  /** Port of RequestHighPressure (budget mode): returns '' when granted, or why not. */
  request(self) {
    this.grants = this.grants.filter(g => g.until > this.now); const {budget: b, now} = this, kind = self.kind, other = kind === 'melee' ? 'ranged' : 'melee';
    if (b.on) {
      if (this.count(kind) >= b[kind]) return `${this.count(kind)}/${b[kind]} ${kind} budget`;
      if (now - this.last[kind] < BUDGET.minGap) return 'too soon after the last one';
      if (now - this.last[other] < BUDGET.crossGap) return 'too soon after the last one';
    }
    this.grants.push({self, kind, until: now + BUDGET.duration}); this.last[kind] = now; return '';
  }
}
