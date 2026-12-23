# Third-party files in this folder

| Files | What | Licence |
|---|---|---|
| `vendor/three.*.js`, `vendor/OrbitControls.js` | three.js 0.188.0, unmodified, https://github.com/mrdoob/three.js | MIT: `licences/three.txt` |
| `py/pyodide*` | Pyodide 314.0.8, unmodified. Source: https://github.com/pyodide/pyodide/tree/314.0.8 | MPL 2.0: `licences/pyodide.txt` |
| `py/stdlib.json` | Python 3.14 standard library modules from Pyodide's build, stored as text. The `pyodide/` and `_pyodide/` modules in it are Pyodide's own. | PSF: `licences/python.txt`; Pyodide's modules MPL 2.0 |

`pyodide.asm.wasm` also contains CPython and the libraries it is built with. Their notices are in `licences/python-bundled-software.rst`, `licences/python.txt`, `licences/zstd.txt`, `licences/bzip2.txt`, `licences/emscripten.txt` and `licences/libffi.txt`. SQLite and liblzma are in the public domain.

The Archivo typeface loads from Google Fonts (SIL Open Font License).
