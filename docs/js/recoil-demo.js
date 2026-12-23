// The recoil spring from excerpts/fps-player, with the C++ fallback values: x(t) = v0 * t * e^(-w t), peak at t = 1/w.
import {colourOf, onTheme} from './colours.js';
let ink = {}; const css = n => ink[n] ??= colourOf(n); onTheme(() => { ink = {}; });
const $ = id => document.getElementById(id), canvas = $('rcCanvas'), ctx = canvas.getContext('2d');
export class Spring { x = 0; v = 0;
  stepImpulse(omega, dt) { for (let left = dt; left > 0;) { const h = Math.min(left, 1 / 240), a = -omega * omega * this.x - 2 * omega * this.v; this.v += a * h; this.x += this.v * h; left -= h; } } }
const KICK = {back: 2.4, pitch: 3.5, up: .4}, MAX_STACK = 2.5;
const s = {back: new Spring(), pitch: new Spring(), up: new Spring()}; let log = [], t = 0, held = false, nextShot = 0, before = 0, live = true, flash = -9;
const omega = () => 1 / (+$('rcPeak').value / 1000), amount = () => +$('rcKick').value;
export function shot() { const w = omega(), k = w * Math.E * amount(); for (const n in KICK) if (Math.abs(s[n].x) < KICK[n] * amount() * MAX_STACK) s[n].v += KICK[n] * k; flash = t; }
function draw() {
  const box = canvas.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(box.width * d)) { canvas.width = Math.round(box.width * d); canvas.height = Math.round(box.height * d); }
  const W = box.width, H = box.height, c = ctx, split = W * .46, u = Math.min(split / 30, H / 20); c.setTransform(d, 0, 0, d, 0, 0); c.clearRect(0, 0, W, H);
  c.save(); c.translate(split * .3 - s.back.x * u * .9, H * .62 - s.up.x * u); c.rotate(-s.pitch.x * Math.PI / 180);      // a plain block-out pistol
  c.fillStyle = css('--d-text'); c.beginPath(); for (const [x, y] of [[-3, -5], [15, -5], [15, -1.4], [4, -1.4], [2.2, 7], [-2.8, 7], [-1.6, -1.4], [-3, -1.4]]) c.lineTo(x * u, y * u); c.fill();
  c.fillStyle = css('--d-player'); c.fillRect(-3 * u, -5 * u, 18 * u, 1.5 * u); c.strokeStyle = css('--d-text'); c.lineWidth = u * .7; c.beginPath(); c.arc(5.2 * u, .2 * u, 1.9 * u, 0, Math.PI); c.stroke();
  if (t - flash < .05) { c.fillStyle = css('--d-player'); c.beginPath(); for (let i = 0; i < 10; i++) { const r = (i % 2 ? 1.2 : 4) * u, a = i * Math.PI / 5; c.lineTo(17.5 * u + Math.cos(a) * r, -3.4 * u + Math.sin(a) * r); } c.fill(); } c.restore();
  const x0 = split + 8, x1 = W - 8, base = H - 34, top = 26, max = KICK.pitch * amount() * 2.6 + .1, span = 1.6; c.strokeStyle = css('--d-line'); c.lineWidth = 1; c.beginPath(); c.moveTo(x0, base); c.lineTo(x1, base); c.stroke();
  for (const [k, col] of [['pitch', '--d-ranged'], ['back', '--d-player']]) { c.strokeStyle = css(col); c.lineWidth = 3; c.lineJoin = 'round'; c.beginPath(); for (const p of log) c.lineTo(x1 - (t - p.t) / span * (x1 - x0), base - p[k] / max * (base - top)); c.stroke(); }
  c.font = '600 14px Archivo,system-ui,sans-serif'; c.textBaseline = 'alphabetic'; c.fillStyle = css('--d-ranged'); c.fillText(`Muzzle up ${Math.abs(s.pitch.x).toFixed(1)}°`, x0, H - 12); c.fillStyle = css('--d-back'); c.textAlign = 'right'; c.fillText(`Back ${Math.abs(s.back.x).toFixed(1)} cm`, x1, H - 12); c.textAlign = 'left';
}
function frame(now) { const dt = Math.min(.05, (now - before) / 1000 || 0); before = now;
  if (live) { t += dt; if (held && t >= nextShot) { shot(); nextShot += 60 / +$('rcRate').value; } const w = omega(); for (const n in s) s[n].stepImpulse(w, dt); log.push({t, pitch: s.pitch.x, back: s.back.x}); while (log.length && t - log[0].t > 1.6) log.shift(); draw(); } requestAnimationFrame(frame); }
const press = e => { e.preventDefault?.(); if (!held) { held = true; nextShot = Math.max(nextShot, t); } }, release = () => { held = false; };
const b = $('rcFire'); b.addEventListener('pointerdown', press); for (const k of ['pointerup', 'pointercancel', 'blur']) addEventListener(k, release);
b.addEventListener('contextmenu', e => e.preventDefault()); b.addEventListener('keydown', e => { if ([' ', 'Enter'].includes(e.key) && !e.repeat) press(e); }); b.addEventListener('keyup', release);
for (const [id, f] of [['rcKick', v => (+v).toFixed(1) + '×'], ['rcPeak', v => v + ' ms'], ['rcRate', v => v + ' rpm']]) { const o = () => { $(id + 'Out').textContent = f($(id).value); }; $(id).addEventListener('input', o); o(); }
const seen = new IntersectionObserver(x => { live = x[0].isIntersecting; }); seen.observe(canvas); requestAnimationFrame(frame);
