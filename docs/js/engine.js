// One shared Python worker for the generator and the map designer. It starts the first time something needs it.
let worker, next = 1, failed = null;
const waiting = new Map(), listeners = new Set();
let state = {text: '', ready: false};
const tell = s => { state = s; for (const f of listeners) f(s); };
export const onState = f => { listeners.add(f); f(state); };

function start() {
  if (worker) return;
  tell({text: 'Loading Python (up to 14 MB, once)…', ready: false});
  worker = new Worker(new URL('./worker.js', import.meta.url), {type: 'module'});
  const fail = why => { failed = new Error('Python could not start in this browser. ' + why); tell({text: failed.message, ready: false, failed: true}); for (const w of waiting.values()) w.reject(failed); waiting.clear(); };
  worker.onerror = e => fail(e.message || '');
  worker.onmessage = ({data}) => {
    if (data.progress) return tell({text: data.progress, ready: false});
    if (data.failed) return fail(data.failed);
    if (data.ready) return tell({text: '', ready: true});
    const w = waiting.get(data.id); if (!w) return; waiting.delete(data.id);
    const r = JSON.parse(data.reply); r.error ? w.reject(new Error(r.error)) : w.resolve({value: r.value, ms: data.ms});
  };
}
export function run(name, arg) {
  start(); if (failed) return Promise.reject(failed);
  return new Promise((resolve, reject) => { const id = next++; waiting.set(id, {resolve, reject}); worker.postMessage({id, name, arg}); });
}
