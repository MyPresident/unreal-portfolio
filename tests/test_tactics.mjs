// node tests/test_tactics.mjs
import assert from 'node:assert/strict';
import {Group, blocked, inside, route, CLAIM_RADIUS} from '../docs/js/tactics.js';
const world = {w: 4200, h: 2300, blocks: [{x: 1900, y: 800, w: 250, h: 700}, {x: 700, y: 400, w: 300, h: 500}], low: []};
const player = {x: 1400, y: 1200, vx: 0, vy: 0, fx: 1, fy: 0};
const enemy = (id, kind, x, y) => ({id, kind, x, y, goal: null});
const make = () => { const g = new Group(world, player); g.enemies = [enemy(1, 'ranged', 3200, 400), enemy(2, 'ranged', 3300, 500), enemy(3, 'melee', 3000, 1900), enemy(4, 'ranged', 300, 300), enemy(5, 'melee', 2600, 300)]; return g; };

assert.equal(blocked(world.blocks, {x: 1500, y: 1100}, {x: 2600, y: 1100}), true);
assert.equal(blocked(world.blocks, {x: 1500, y: 200}, {x: 2600, y: 200}), false);
const path = route(world, {x: 1500, y: 1100}, {x: 2600, y: 1100}); assert.ok(path.length > 1);
let p = {x: 1500, y: 1100}; for (const q of path) { assert.equal(blocked(world.blocks, p, q, 20), false); p = q; }
console.log('PASS routes go around blocks');

for (let round = 0; round < 40; round++) {
  const g = make(); for (const e of g.enemies) { const r = g.findPosition(e); if (r.spot) { assert.ok(inside(world, r.spot)); e.goal = r.spot; } }
  const goals = g.enemies.filter(e => e.goal); assert.ok(goals.length >= 4);
  for (const a of goals) for (const b of goals) if (a !== b) assert.ok(Math.hypot(a.goal.x - b.goal.x, a.goal.y - b.goal.y) >= CLAIM_RADIUS - 1);
}
console.log('PASS no two enemies claim the same spot (40 rounds)');

const g = make(); g.now = 10; const [a, b, c, d, e] = g.enemies;
assert.equal(g.request(a), ''); assert.match(g.request(b), /too soon/); g.now = 10.7; assert.equal(g.request(b), ''); g.now = 11.4; assert.equal(g.request(d), '2/2 ranged budget');
assert.equal(g.request(c), ''); g.now = 12.1; assert.equal(g.request(e), '1/1 melee budget'); g.now = 14; assert.equal(g.request(d), '');
console.log('PASS the ranged and melee budgets hold, and free up again');
g.budget.on = false; assert.equal(g.request(a), ''); assert.equal(g.request(b), ''); console.log('PASS budget off lets everyone attack');
