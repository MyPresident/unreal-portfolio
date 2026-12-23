// The arena generator: settings go to the project's Python, and the layout it returns is drawn in 3D or as a plan.
import {run, onState} from './engine.js';
import {colourOf, onTheme} from './colours.js';
const $ = id => document.getElementById('gen-' + id), box = $('view'), canvas3 = $('three'), canvas2 = $('plan'), ctx = canvas2.getContext('2d');
const fields = ['theme', 'archetype', 'size', 'seed', 'complexity', 'verticality', 'openness', 'cover_density'];
const MARKERS = {spawn: ['Start', '#18a558'], extraction: ['Exit', '#1f5fd6'], boss: ['Boss', '#e4002b'], upgrade: ['Upgrade', '#ffc400']};
let layout = null, mode = '3d', three = null, dirty = true, visible = false, busy = false, no3d = '';

export const settings = () => Object.fromEntries(fields.map(f => [f, isNaN($(f).value) || $(f).value === '' ? $(f).value : +$(f).value]));
const shown = p => $('floors').value === 'all' || p.plane === 0;
const css = p => `rgb(${p.map(v => Math.round(Math.min(1, v) * 255)).join()})`;
const colour = p => layout.palette[p.module] || (p.module === 'post' ? layout.palette.railing : layout.palette.wall);

async function setup() {
  const THREE = await import('three'), {OrbitControls} = await import('../vendor/OrbitControls.js');
  const renderer = new THREE.WebGLRenderer({canvas: canvas3, antialias: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene(), ground = () => { scene.background = new THREE.Color(colourOf('--d-floor')); dirty = true; }; ground(); onTheme(ground);
  const camera = new THREE.PerspectiveCamera(42, 1, 1, 2000); camera.up.set(0, 0, 1);
  scene.add(new THREE.HemisphereLight('#ffffff', '#8c8780', 2.1)); const sun = new THREE.DirectionalLight('#fff4e0', 2.4); sun.position.set(-60, -110, 160); scene.add(sun);
  const controls = new OrbitControls(camera, canvas3); controls.maxPolarAngle = 1.5; controls.enableZoom = false; canvas3.style.touchAction = 'pan-y';
  canvas3.addEventListener('pointerdown', () => { controls.enableZoom = true; }); document.addEventListener('pointerdown', e => { if (e.target !== canvas3) controls.enableZoom = false; });
  controls.addEventListener('change', () => { dirty = true; });
  return {THREE, renderer, scene, camera, controls, group: null};
}
function label(THREE, text, fill) {
  const c = document.createElement('canvas'); c.width = 320; c.height = 96; const g = c.getContext('2d');
  g.fillStyle = fill; g.fillRect(0, 0, 320, 96); g.fillStyle = fill === '#ffc400' ? '#111' : '#fff'; g.font = '700 58px Archivo,system-ui,sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 160, 51);
  const map = new THREE.CanvasTexture(c); map.colorSpace = THREE.SRGBColorSpace; return new THREE.Sprite(new THREE.SpriteMaterial({map, depthTest: false}));
}
function build(keepCamera) {
  const {THREE, scene, camera, controls} = three, W = layout.grid.w * layout.grid.cell, H = layout.grid.h * layout.grid.cell, parts = new Map();
  if (three.group) { three.group.traverse(o => { o.geometry?.dispose(); o.material?.map?.dispose(); o.material?.dispose(); o.dispose?.(); }); scene.remove(three.group); }
  const group = three.group = new THREE.Group(); scene.add(group);
  const M = new THREE.Matrix4(), turn = new THREE.Matrix4(), size = new THREE.Matrix4(), add = (m, matrix) => { if (!parts.has(m)) parts.set(m, []); parts.get(m).push(matrix); };
  const cube = (m, p, dy, sx, sy, sz, tilt = 0) => add(m, new THREE.Matrix4().makeTranslation(...p.pos).multiply(turn.makeRotationZ(p.rot * Math.PI / 180)).multiply(M.makeTranslation(0, dy, sz)).multiply(M.makeRotationX(tilt)).multiply(size.makeScale(sx, sy, tilt ? .3 : sz * 2)));
  for (const p of layout.placements) {
    if (p.module === 'ceiling' || !shown(p)) continue; const [sx, sy, sz] = p.size;
    if (p.module === 'stairs') for (let i = 0; i < 8; i++) { const h = sz * (i + 1) / 8, d = sy - sy * i / 8; cube('stairs', p, sy * i / 16, sx, d, h / 2); }       // solid steps, rising along local +Y
    else if (p.module === 'ramp') cube('ramp', p, 0, sx, Math.hypot(sy, sz), sz / 2, Math.atan2(sz, sy));
    else cube(p.module, p, 0, sx, sy, sz / 2);
  }
  for (const [m, list] of parts) {
    const c = colour({module: m}), mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshLambertMaterial({color: new THREE.Color().setRGB(...c.map(v => Math.min(1, v * .75 + .2)), THREE.SRGBColorSpace)}), list.length);
    list.forEach((x, i) => mesh.setMatrixAt(i, x)); mesh.computeBoundingSphere(); group.add(mesh);
  }
  for (const k of layout.markers) { const s = MARKERS[k.kind]; if (!s) continue; const o = label(THREE, ...s); o.position.set(k.pos[0], k.pos[1], k.pos[2] + 9); o.scale.set(W * .085, W * .0255, 1); group.add(o);
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(.25, .25, 8), new THREE.MeshBasicMaterial({color: s[1]})); pole.rotation.x = Math.PI / 2; pole.position.set(k.pos[0], k.pos[1], k.pos[2] + 4); group.add(pole); }
  if (!keepCamera) {                                           // frame the map itself, not the empty grid around it
    const xs = layout.placements.map(p => p.pos[0]), ys = layout.placements.map(p => p.pos[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const far = Math.hypot(x1 - x0, y1 - y0) * Math.max(1.12, 1.62 / camera.aspect); controls.target.set((x0 + x1) / 2, (y0 + y1) / 2, 0); camera.position.set((x0 + x1) / 2 + far * .33, (y0 + y1) / 2 - far * .68, far * .72); controls.update();
  }
  dirty = true;
}
function drawPlan() {
  const dpr = Math.min(devicePixelRatio || 1, 2), w = box.clientWidth, h = box.clientHeight; canvas2.width = w * dpr; canvas2.height = h * dpr;
  const W = layout.grid.w * layout.grid.cell, H = layout.grid.h * layout.grid.cell, s = Math.min((w - 20) / W, (h - 20) / H), c = ctx;
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.fillStyle = colourOf('--d-floor'); c.fillRect(0, 0, w, h); c.translate((w - W * s) / 2, (h + H * s) / 2); c.scale(s, -s);
  const order = ['support', 'floor', 'catwalk', 'ramp', 'stairs', 'low_wall', 'cover_low', 'cover_high', 'pillar', 'wall', 'railing', 'post', 'door'];
  for (const p of layout.placements.filter(p => order.includes(p.module) && shown(p)).sort((a, b) => a.plane - b.plane || order.indexOf(a.module) - order.indexOf(b.module))) {
    c.save(); c.translate(p.pos[0], p.pos[1]); c.rotate(p.rot * Math.PI / 180); c.fillStyle = css(colour(p).map(v => p.module === 'floor' ? v * .7 + .12 + p.plane * .13 : v * .75 + .2)); c.fillRect(-p.size[0] / 2, -Math.max(p.size[1], .5) / 2, p.size[0], Math.max(p.size[1], .5));
    if (p.module === 'stairs' || p.module === 'ramp') { c.strokeStyle = '#0008'; c.lineWidth = .25; c.beginPath(); for (let i = 1; i < 6; i++) { const y = -p.size[1] / 2 + p.size[1] * i / 6; c.moveTo(-p.size[0] / 2, y); c.lineTo(p.size[0] / 2, y); } c.stroke(); } c.restore();
  }
  c.scale(1 / s, -1 / s); c.font = '700 13px Archivo,system-ui,sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle';
  for (const k of layout.markers) { const m = MARKERS[k.kind]; if (!m) continue; const x = k.pos[0] * s, y = -k.pos[1] * s, n = c.measureText(m[0]).width + 12; c.fillStyle = m[1]; c.fillRect(x - n / 2, y - 11, n, 22); c.fillStyle = m[1] === '#ffc400' ? '#111' : '#fff'; c.fillText(m[0], x, y + 1); }
}
async function show(keepCamera) {
  if (!layout) return;
  if (mode === '3d' && !three) try { three = await setup(); size3(); } catch { mode = 'plan'; $('mode3d').disabled = true; no3d = ' 3D is not available in this browser, so this is the plan.'; }
  canvas3.hidden = mode !== '3d'; canvas2.hidden = mode === '3d'; $('mode3d').setAttribute('aria-pressed', mode === '3d'); $('modeplan').setAttribute('aria-pressed', mode !== '3d');
  mode === '3d' ? build(keepCamera) : drawPlan();
}
function size3() { if (!three) return; const w = box.clientWidth, h = box.clientHeight; three.renderer.setSize(w, h, false); three.camera.aspect = w / h; three.camera.updateProjectionMatrix(); dirty = true; }
function facts(ms) {
  const s = layout.stats, rows = [[s.reach_worst_pct + '%', 'reachable, even in the worst area'], [s.combat_zones, 'combat areas'], [s.loops, 'loops between areas'], [Math.round(s.longest_sightline_m) + ' m', 'longest line of sight']];
  $('facts').replaceChildren(...rows.map(([n, t]) => { const d = document.createElement('div'), b = document.createElement('b'), p = document.createElement('span'); b.textContent = n; p.textContent = t; d.append(b, p); return d; }));
  $('status').textContent = `${layout.archetype} layout, ${layout.placements.length} parts` + (ms ? `, made in ${(ms / 1000).toFixed(1)} s in your browser.` : '. Change a setting and press Generate to make your own.') + no3d;
}
async function make() {
  if (busy) return;
  const seed = Number($('seed').value); $('seed').value = Number.isFinite(seed) ? Math.min(999999, Math.max(1, Math.round(seed))) || 1 : 1;
  if (innerWidth <= 900) box.scrollIntoView({block: 'center'});                     // on a phone the map is above the button
  busy = true; $('go').disabled = $('next').disabled = true; $('status').textContent = 'Generating…';
  try { const r = await run('generate', settings()); layout = r.value; await show(); facts(r.ms); }
  catch (e) { $('status').textContent = (/could not generate/.test(e.message) ? 'No valid map for these settings and seed. Try a new seed.' : e.message) + (layout ? ' The last layout is still shown.' : ''); }
  busy = false; $('go').disabled = $('next').disabled = false;
}
async function sample(name) {
  const r = await fetch(new URL(`../samples/${name}.json`, import.meta.url)); layout = await r.json(); for (const f of fields) $(f).value = layout.settings[f]; outs(); await show(); facts();
}
const outs = () => { for (const f of ['size', 'complexity', 'verticality']) $(f).disabled = $('archetype').value === 'gauntlet';   // the gauntlet sets these itself
  for (const o of document.querySelectorAll('[data-for^=gen-]')) o.textContent = Math.round(document.getElementById(o.dataset.for).value * 100) + '%'; };
$('go').onclick = make; $('next').onclick = () => { $('seed').value = Math.floor(Math.random() * 99999) + 1; make(); };
$('mode3d').onclick = () => { mode = '3d'; show(); }; $('modeplan').onclick = () => { mode = 'plan'; show(); }; $('floors').onchange = () => show(true);
for (const f of fields) $(f).addEventListener('input', outs);
$('copy').onclick = async () => { try { await navigator.clipboard.writeText(JSON.stringify(layout)); $('status').textContent = 'Layout copied as JSON.'; } catch { $('status').textContent = 'This browser did not allow copying.'; } };
for (const b of document.querySelectorAll('[data-sample]')) b.onclick = () => sample(b.dataset.sample).catch(() => { $('status').textContent = 'That layout did not load.'; });
onTheme(() => { if (layout && mode !== '3d') drawPlan(); });
onState(s => { if (s.text && busy) $('status').textContent = s.text; });
const resized = new ResizeObserver(() => { if (!layout) return; if (mode === '3d') size3(); else drawPlan(); }); resized.observe(box);
const seen = new IntersectionObserver(x => { visible = x[0].isIntersecting; }); seen.observe(box);
(function loop() { if (visible && dirty && three && mode === '3d') { dirty = false; three.renderer.render(three.scene, three.camera); } requestAnimationFrame(loop); })();
export async function start(saved) { await sample('street'); if (saved) { for (const f of fields) if (saved[f] !== undefined) $(f).value = saved[f]; outs(); } }
