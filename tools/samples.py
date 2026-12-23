"""Writes the ready-made layouts the page shows before Python has loaded:  python tools/samples.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "designer")]
from arenagen import GenSettings, generate  # noqa: E402
import design  # noqa: E402

OUT = ROOT / "docs/samples"
SAMPLES = {
    "street": dict(theme="street", archetype="slums", size="small", seed=12, verticality=0.8),
    "corporate": dict(theme="corporate", archetype="lattice", size="medium", seed=4),
    "industrial": dict(theme="industrial", archetype="core", size="medium", seed=9, verticality=0.9),
    "void": dict(theme="void", archetype="void", size="medium", seed=3, verticality=0.8),
}


def write(name, value):
    path = OUT / (name + ".json")
    path.write_text(json.dumps(value, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print("%-18s %4d KB" % (path.name, path.stat().st_size // 1024))


OUT.mkdir(exist_ok=True)
for name, settings in SAMPLES.items():
    write(name, generate(GenSettings(**settings)))
write("design", design.validate(design.example()))
