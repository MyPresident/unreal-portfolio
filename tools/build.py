"""Packs the Python sources for the web page. Run it after changing arenagen/, designer/ or excerpts/:

    python tools/build.py

It writes docs/py/app.json (this repo's Python) and docs/excerpts.json (the code shown on the page).
Give it Pyodide's python_stdlib.zip to refresh docs/py/stdlib.json as well (only needed for a new Pyodide version):

    python tools/build.py path/to/python_stdlib.zip
"""
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    print("%-24s %5d KB" % (path.relative_to(ROOT), path.stat().st_size // 1024))


files = sorted((ROOT / "arenagen").rglob("*.py")) + [ROOT / "designer/design.py"]
dump(DOCS / "py/app.json", {f.relative_to(ROOT).as_posix(): f.read_text(encoding="utf-8") for f in files})
dump(DOCS / "excerpts.json", {f.relative_to(ROOT / "excerpts").as_posix(): f.read_text(encoding="utf-8")
                              for f in sorted((ROOT / "excerpts").rglob("*.cpp"))})
if len(sys.argv) > 1:
    names = (ROOT / "tools/stdlib_modules.txt").read_text().split()
    with zipfile.ZipFile(sys.argv[1]) as z:
        dump(DOCS / "py/stdlib.json", {n: z.read(n).decode("utf-8") for n in names})
