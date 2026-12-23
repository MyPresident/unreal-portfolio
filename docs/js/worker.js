// Runs the project's own Python (arenagen + the designer's checker) in the browser with Pyodide.
// The standard library modules it needs are plain source text in py/stdlib.json; Python wants them as one zip,
// so they are packed here in memory (stored, not compressed).
import {loadPyodide} from '../py/pyodide.mjs';

const text = new TextEncoder();
const table = Array.from({length: 256}, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
const crc = b => { let c = ~0; for (const x of b) c = table[(c ^ x) & 255] ^ (c >>> 8); return ~c >>> 0; };

function zip(files) {
  const parts = [], central = []; let at = 0;
  const head = (sig, fields) => { const v = new DataView(new ArrayBuffer(4 + fields.reduce((n, f) => n + f[0], 0))); v.setUint32(0, sig, true); let o = 4;
    for (const [size, value] of fields) { size === 2 ? v.setUint16(o, value, true) : v.setUint32(o, value, true); o += size; } return new Uint8Array(v.buffer); };
  for (const [name, source] of Object.entries(files)) {
    const n = text.encode(name), b = text.encode(source), c = crc(b);
    const common = [[2, 20], [2, 0x800], [2, 0], [2, 0], [2, 0x5c21], [4, c], [4, b.length], [4, b.length], [2, n.length], [2, 0]];
    central.push(head(0x02014b50, [[2, 20], ...common, [2, 0], [2, 0], [2, 0], [4, 0], [4, at]]), n);
    const h = head(0x04034b50, common); parts.push(h, n, b); at += h.length + n.length + b.length;
  }
  const size = central.reduce((s, x) => s + x.length, 0), count = central.length / 2;
  return new Blob([...parts, ...central, head(0x06054b50, [[2, 0], [2, 0], [2, count], [2, count], [4, size], [4, at], [2, 0]])]);
}

const base = new URL('../py/', import.meta.url).href;
const json = async name => { const r = await fetch(base + name); if (!r.ok) throw new Error(name + ' did not load'); return r.json(); };

const ready = (async () => {
  postMessage({progress: 'Loading Python…'});
  const [stdlib, app] = await Promise.all([json('stdlib.json'), json('app.json')]);
  const packed = zip(stdlib), real = self.fetch.bind(self);
  self.fetch = (url, options) => String(url?.url || url).endsWith('python_stdlib.zip') ? Promise.resolve(new Response(packed)) : real(url, options);
  const py = await loadPyodide({indexURL: base});
  self.fetch = real;
  postMessage({progress: 'Loading the generator…'});
  for (const [name, source] of Object.entries(app)) {
    const path = '/app/' + name; py.FS.mkdirTree(path.slice(0, path.lastIndexOf('/'))); py.FS.writeFile(path, source);
  }
  py.runPython(`
import sys, json
sys.path[:0] = ['/app', '/app/designer']
from arenagen import GenSettings, generate
import design

def call(name, raw):
    arg = json.loads(raw)
    try:
        if name == 'generate': value = generate(GenSettings(**arg))
        elif name == 'example': value = design.example()
        elif name == 'validate': value = design.validate(arg)
        else: raise ValueError('Unknown call')
        return json.dumps({'value': value})
    except (ValueError, KeyError, TypeError, RuntimeError) as e:
        return json.dumps({'error': str(e)})
`);
  return py.globals.get('call');
})();
ready.then(() => postMessage({ready: true}), e => postMessage({failed: e.message}));

onmessage = async ({data: {id, name, arg}}) => {
  try { const call = await ready; const t = performance.now(); postMessage({id, reply: call(name, JSON.stringify(arg ?? null)), ms: performance.now() - t}); }
  catch (e) { postMessage({id, reply: JSON.stringify({error: 'Python could not start here: ' + e.message})}); }
};
