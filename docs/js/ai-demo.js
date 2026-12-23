import {colourOf, onTheme} from './colours.js';
import {Group, PROFILE, blocked, inside, route, CLAIM_RADIUS, BUDGET} from './tactics.js';
const $ = id => document.getElementById(id), canvas = $('aiCanvas'), ctx = canvas.getContext('2d');
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
let world, group, player, scale = 1, picked = null, dragging = false, touched = false, t = 0, visible = true, tour = 0;

let ink = {};
const readInk = () => { ink = Object.fromEntries(['floor', 'line', 'block', 'low', 'ranged', 'melee', 'player', 'text', 'good', 'bad'].map(k => [k, colourOf('--d-' + k)])); };

function build() {
  const box = canvas.parentElement.getBoundingClientRect(), tall = box.width < 620, dpr = Math.min(devicePixelRatio || 1, 2);
  const w = tall ? 2600 : 4200, h = tall ? 2900 : 2300;
  canvas.style.height = box.width * h / w + 'px'; canvas.width = box.width * dpr; canvas.height = box.width * h / w * dpr; scale = canvas.width / w;
  const F = (x, y, a, b) => tall ? {x: y * w - (b * w) / 2, y: x * h - (a * h) / 2, w: b * w, h: a * h} : {x: x * w - (a * w) / 2, y: y * h - (b * h) / 2, w: a * w, h: b * h};
  const blocks = [F(.24, .28, .07, .2), F(.27, .76, .16, .1), F(.5, .5, .06, .22), F(.74, .24, .16, .1), F(.77, .72, .07, .2)];
  const low = [F(.42, .18, .08, .035), F(.6, .84, .08, .035), F(.9, .48, .025, .14), F(.1, .5, .025, .14)];
  const old = group; world = {w, h, blocks, low};
  player = {x: tall ? w * .3 : w * .4, y: tall ? h * .4 : h * .55, vx: 0, vy: 0, fx: 1, fy: 0};
  group = new Group(world, player); if (old) { group.exclusive = old.exclusive; group.budget = old.budget; }
  setCount(+$('aiCount').value);
}
function setCount(n) {
  while (group.enemies.length > n) { const e = group.enemies.pop(); group.slots.delete(e); group.grants = group.grants.filter(g => g.self !== e); if (picked === e) picked = null; }
  while (group.enemies.length < n) {
    const i = group.enemies.length, kind = i % 3 === 2 ? 'melee' : 'ranged'; let p;
    do p = {x: Math.random() * world.w, y: Math.random() * world.h}; while (!inside(world, p, 60) || Math.hypot(p.x - player.x, p.y - player.y) < 700);
    group.enemies.push({...p, id: i + 1, kind, goal: null, path: [], plan: null, think: i * .22, ready: 1 + Math.random() * 2, attack: 0, note: ''});
  }
  picked ??= group.enemies[0];
}
function step(dt) {
  t += dt; group.now = t;
  const px = player.x, py = player.y;
  if (!touched && !still) {                               // until someone drags the player, it runs a loop by itself
    const stops = [[.36, .5], [.4, .86], [.62, .66], [.9, .82], [.64, .38], [.88, .12], [.5, .14], [.12, .16]].map(([a, b]) => world.w > world.h ? {x: a * world.w, y: b * world.h} : {x: b * world.w, y: a * world.h});
    const goal = stops[tour % stops.length]; player.path ??= route(world, player, goal) || [goal];
    walk(player, player.path, 420, dt); if (!player.path.length) { tour++; player.path = null; }
  }
  const vx = (player.x - (player.lx ?? px)) / dt, vy = (player.y - (player.ly ?? py)) / dt, k = Math.min(1, dt * 6);
  player.vx += (vx - player.vx) * k; player.vy += (vy - player.vy) * k; player.lx = player.x; player.ly = player.y;
  const near = group.enemies.reduce((a, e) => Math.hypot(e.x - player.x, e.y - player.y) < Math.hypot(a.x - player.x, a.y - player.y) ? e : a, group.enemies[0]);
  if (near) { const a = Math.atan2(near.y - player.y, near.x - player.x), c = Math.atan2(player.fy, player.fx), d = Math.atan2(Math.sin(a - c), Math.cos(a - c)), n = c + Math.max(-4 * dt, Math.min(4 * dt, d)); player.fx = Math.cos(n); player.fy = Math.sin(n); }
  for (const e of group.enemies) {
    if (e.stun > 0) { e.stun -= dt; e.path = []; e.goal = null; e.attack = 0; e.note = 'stunned by Swap'; e.think = 0; continue; }
    e.think -= dt;
    if (e.think <= 0) { const r = group.findPosition(e); e.plan = r; if (r.spot) { e.goal = r.spot; e.path = r.path.slice(); } e.think = (e.kind === 'melee' ? .7 : 1.3) + Math.random() * .5; }
    const B = PROFILE[e.kind], d = Math.hypot(e.x - player.x, e.y - player.y), sees = !blocked(world.blocks, e, player);
    if (e.attack > 0) { e.attack -= dt; if (!sees) { e.attack = 0; group.grants = group.grants.filter(g => g.self !== e); } if (e.attack <= 0) e.ready = t + BUDGET.cooldown * (.6 + Math.random() * .5); }
    else if (t < e.ready) e.note = 'cooldown';
    else if (!sees) e.note = 'no line of sight';
    else if (d > (e.kind === 'melee' ? 520 : B.max * 1.15)) e.note = 'out of range';
    else { const why = group.request(e); if (why) e.note = 'waits: ' + why; else { e.attack = BUDGET.duration; e.note = 'attacking'; } }
    walk(e, e.path, B.speed * (e.attack > 0 && e.kind === 'ranged' ? .45 : 1), dt);
  }
}
function walk(o, path, speed, dt) {
  let left = speed * dt;
  while (path.length && left > 0) { const q = path[0], d = Math.hypot(q.x - o.x, q.y - o.y); if (d <= left) { o.x = q.x; o.y = q.y; left -= d; path.shift(); } else { o.x += (q.x - o.x) / d * left; o.y += (q.y - o.y) / d * left; left = 0; } }
}
function draw() {
  const c = ctx, r = (b, f) => { c.fillStyle = f; c.fillRect(b.x, b.y, b.w, b.h); }, dot = (p, n, f) => { c.fillStyle = f; c.beginPath(); c.arc(p.x, p.y, n, 0, 7); c.fill(); };
  c.setTransform(scale, 0, 0, scale, 0, 0); r({x: 0, y: 0, w: world.w, h: world.h}, ink.floor);
  c.strokeStyle = ink.line; c.lineWidth = 4; c.beginPath(); for (let x = 200; x < world.w; x += 200) { c.moveTo(x, 0); c.lineTo(x, world.h); } for (let y = 200; y < world.h; y += 200) { c.moveTo(0, y); c.lineTo(world.w, y); } c.stroke();
  for (const b of world.low) r(b, ink.low); for (const b of world.blocks) r(b, ink.block);
  const plan = picked?.plan;
  if (plan && $('aiPoints').checked) {
    const s = plan.candidates.map(x => x.score), lo = Math.min(...s), hi = Math.max(...s);
    for (const p of plan.candidates) { const v = (p.score - lo) / (hi - lo || 1); c.globalAlpha = .35 + v * .65; if (p.claimed && group.exclusive) { c.strokeStyle = ink.bad; c.lineWidth = 9; c.beginPath(); c.moveTo(p.x - 20, p.y - 20); c.lineTo(p.x + 20, p.y + 20); c.moveTo(p.x + 20, p.y - 20); c.lineTo(p.x - 20, p.y + 20); c.stroke(); } else dot(p, 12 + v * 24, ink.good); }
    c.globalAlpha = 1;
  }
  for (const e of group.enemies) {
    const f = ink[e.kind]; c.strokeStyle = f; c.lineWidth = e === picked ? 12 : 7;
    if (e.goal) { c.globalAlpha = .75; c.setLineDash([26, 20]); c.beginPath(); c.moveTo(e.x, e.y); for (const q of e.path) c.lineTo(q.x, q.y); c.stroke(); c.beginPath(); c.arc(e.goal.x, e.goal.y, CLAIM_RADIUS / 2, 0, 7); c.stroke(); c.setLineDash([]); c.globalAlpha = 1; }
    if (e.attack > 0) { c.strokeStyle = ink.bad; c.lineWidth = 12 + 6 * Math.sin(t * 30); c.beginPath(); c.moveTo(e.x, e.y); c.lineTo(player.x, player.y); c.stroke(); }
  }
  const big = world.w > world.h ? 1 : .85;
  for (const e of group.enemies) {
    const f = ink[e.kind]; if (e === picked) { c.strokeStyle = ink.text; c.lineWidth = 12; c.beginPath(); c.arc(e.x, e.y, 78 * big, 0, 7); c.stroke(); }
    if (e.kind === 'melee') { c.save(); c.translate(e.x, e.y); c.rotate(Math.PI / 4); c.fillStyle = f; c.fillRect(-46 * big, -46 * big, 92 * big, 92 * big); c.restore(); } else dot(e, 56 * big, f); if (e.stun > 0) { c.strokeStyle = ink.player; c.lineWidth = 16; c.setLineDash([30, 24]); c.beginPath(); c.arc(e.x, e.y, 100, t * 4, t * 4 + 6.28); c.stroke(); c.setLineDash([]); }
    c.fillStyle = '#fff'; c.font = `700 ${62 * big}px "Archivo",system-ui,sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(e.id, e.x, e.y + 4);
  }
  const a = Math.atan2(player.fy, player.fx); c.fillStyle = ink.player; c.globalAlpha = .28; c.beginPath(); c.moveTo(player.x, player.y); c.arc(player.x, player.y, 330, a - .6, a + .6); c.fill(); c.globalAlpha = 1;
  dot(player, 74 * big, ink.player); c.strokeStyle = ink.text; c.lineWidth = 10; c.beginPath(); c.arc(player.x, player.y, 74 * big, 0, 7); c.stroke();
  c.fillStyle = ink.text; c.font = `700 ${50 * big}px "Archivo",system-ui,sans-serif`; c.fillText('You', player.x, player.y + 3);
}
const WHY = {'keep range': 'keep its distance', 'firing angle': 'get a clear shot', flank: 'flank you', 'spread out': 'spread out', 'cut off escape': 'cut you off', 'use cover': 'use cover'};
let said = 0;
function report() {
  if (t - said < .2 && said) return; said = t; const b = group.budget;
  $('aiBudget').textContent = b.on ? `Attacking now: ranged ${group.count('ranged')} of ${b.ranged}, melee ${group.count('melee')} of ${b.melee}` : `Attacking now: ${group.count('ranged') + group.count('melee')}, no limit`;
  if (picked) $('aiWhy').textContent = `Enemy ${picked.id} (${picked.kind}) wants to ${WHY[picked.plan?.spot?.why] || 'find a spot'}; ${picked.note || 'getting ready'}.`;
}
let before = 0;
function frame(now) { const dt = Math.min(.05, (now - before) / 1000 || .016); before = now; if (visible && !document.hidden) { step(dt); draw(); report(); } requestAnimationFrame(frame); }

const at = e => { const b = canvas.getBoundingClientRect(); return {x: (e.clientX - b.left) / b.width * world.w, y: (e.clientY - b.top) / b.height * world.h}; };
// Drag the player. A swipe that starts anywhere else still scrolls the page; a tap picks an enemy or moves the player there.
const onPlayer = (p, touch) => Math.hypot(player.x - p.x, player.y - p.y) < (touch ? 260 : 110);
canvas.addEventListener('touchstart', e => { if (onPlayer(at(e.touches[0]), true)) e.preventDefault(); }, {passive: false});
canvas.addEventListener('pointerdown', e => { if (onPlayer(at(e), e.pointerType === 'touch')) { dragging = true; touched = true; canvas.setPointerCapture(e.pointerId); } });
canvas.addEventListener('click', e => {
  const p = at(e); if (onPlayer(p, false)) return;
  const hit = group.enemies.map(n => [Math.hypot(n.x - p.x, n.y - p.y), n]).sort((a, b) => a[0] - b[0])[0];
  if (hit && hit[0] < 170) { picked = hit[1]; said = 0; } else if (inside(world, p, 60)) { touched = true; player.x = player.lx = p.x; player.y = player.ly = p.y; }
});
canvas.addEventListener('pointermove', e => { if (!dragging) return; const p = at(e); if (inside(world, p, 60)) { player.x = p.x; player.y = p.y; } });
for (const k of ['pointerup', 'pointercancel']) canvas.addEventListener(k, () => { dragging = false; });
canvas.addEventListener('keydown', e => { const d = {ArrowLeft: [-60, 0], ArrowRight: [60, 0], ArrowUp: [0, -60], ArrowDown: [0, 60]}[e.key]; if (!d) return; e.preventDefault(); touched = true; const p = {x: player.x + d[0], y: player.y + d[1]}; if (inside(world, p, 60)) Object.assign(player, p); });
// The Swap ability: trade places with the picked enemy and stun it for two seconds.
$('aiSwap').onclick = () => { if (!picked) return; touched = true; const {x, y} = picked; Object.assign(picked, {x: player.x, y: player.y, stun: 2}); group.grants = group.grants.filter(g => g.self !== picked); Object.assign(player, {x, y, lx: x, ly: y, vx: 0, vy: 0}); said = 0; };
$('aiCount').oninput = () => { $('aiCountOut').textContent = $('aiCount').value; setCount(+$('aiCount').value); };
$('aiExclusive').onchange = () => { group.exclusive = $('aiExclusive').checked; };
$('aiLimit').onchange = () => { group.budget.on = $('aiLimit').checked; };
let width = 0; const sized = new ResizeObserver(() => { const w = canvas.parentElement.clientWidth; if (w && w !== width) { width = w; readInk(); build(); } }); sized.observe(canvas.parentElement);
const seen = new IntersectionObserver(x => { visible = x[0].isIntersecting; }); seen.observe(canvas);
onTheme(readInk);
readInk(); build(); width = canvas.parentElement.clientWidth; requestAnimationFrame(frame);
export const debug = {get group() { return group; }, get player() { return player; }};
