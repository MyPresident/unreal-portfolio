import {CLASSES} from './abilities.js';
const el = (tag, text, props = {}) => Object.assign(document.createElement(tag), text === undefined ? {} : {textContent: text}, props);

for (const [name, list] of Object.entries(CLASSES)) {
  const box = el('div'), dl = el('dl'); box.append(el('h3', name), dl);
  for (const [ability, line] of list) dl.append(el('dt', ability), el('dd', line));
  document.getElementById('classes').append(box);
}

// Code viewer: file tabs, light colouring, copy.
const TOKENS = /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|("(?:[^"\\\n]|\\.)*")|\b(const|constexpr|static|auto|if|else|for|while|return|break|continue|switch|case|default|struct|class|true|false|nullptr|void|bool|int32|float|double|mutable|public|private)\b/g;
function paint(pre, source) {
  let at = 0; const out = document.createDocumentFragment();
  for (const m of source.matchAll(TOKENS)) { out.append(source.slice(at, m.index), el(m[1] ? 'i' : m[2] ? 'u' : 'b', m[0])); at = m.index + m[0].length; }
  out.append(source.slice(at)); pre.replaceChildren(out); pre.scrollTop = 0;
}
const files = fetch(new URL('../excerpts.json', import.meta.url)).then(r => r.json());
for (const box of document.querySelectorAll('.code')) {
  const names = box.dataset.files.split(','), head = el('header'), pre = el('pre', 'Loading…', {tabIndex: 0}), copy = el('button', 'Copy', {type: 'button', className: 'copy'}); let now;
  const tabs = names.map(n => el('button', n.split('/').pop(), {type: 'button', onclick: () => open(n)}));
  const open = async n => { now = n; tabs.forEach((t, i) => t.setAttribute('aria-pressed', names[i] === n)); try { paint(pre, (await files)[n]); } catch { pre.textContent = 'The code did not load. Reload the page to try again.'; } };
  copy.onclick = async () => { try { await navigator.clipboard.writeText((await files)[now]); copy.textContent = 'Copied'; } catch { copy.textContent = 'Could not copy'; } setTimeout(() => { copy.textContent = 'Copy'; }, 1500); };
  head.append(...tabs, copy); box.append(head, pre); open(names[0]);
}

import('./ai-demo.js'); import('./recoil-demo.js');

// The two bigger tools load when they come near the screen. What someone made survives a page update.
const kept = {}, live = {};
function near(id, load) {
  const seen = new IntersectionObserver(x => { if (!x[0].isIntersecting) return; seen.disconnect(); load().catch(e => { console.error(e); const s = document.querySelector(`#${id} [aria-live]`); if (s) s.textContent = 'This part did not load. Reload the page to try again.'; }); }, {rootMargin: '600px'});
  seen.observe(document.getElementById(id));
}
const hot = window.claude?.hot;
function start(saved) {
  Object.assign(kept, saved);
  near('arenas', async () => { const m = await import('./generator.js'); await m.start(kept.gen); live.gen = m.settings; });
  near('designer-section', async () => { const m = await import('./designer.js'); await m.start(kept.map); live.map = m.state; });
}
hot?.snapshot?.(() => ({gen: live.gen?.() ?? kept.gen, map: live.map?.() ?? kept.map}));
hot?.ready ? hot.ready(d => start(d || {})) : start(hot?.data ?? {});
