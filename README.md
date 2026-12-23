# Unreal gameplay systems and tools

Work by Hunter Preston (hunternpreston@gmail.com): enemy AI, player abilities and first-person feel for Unreal Engine 5, plus two level tools that run in the browser.

## See it

The page is in `docs/` and needs no build step, only a web server:

```bash
python -m http.server 8000 --directory docs
```

Open http://localhost:8000. Fonts come from Google; everything else is in this repository.

## What is here

| Folder | What it is |
|---|---|
| `excerpts/` | C++ from the Unreal project: enemy AI, abilities, first-person player, editor panels. It shows the logic; it does not build on its own. |
| `arenagen/` | The arena generator. Python standard library only; the same settings and seed always give the same map. |
| `designer/design.py` | Checks a hand-drawn floor plan: overlaps, wall joints, stairs, and a walkable route from start to exit. |
| `docs/` | The portfolio page. `docs/js/tactics.js` is a JavaScript port of the enemy positioning and attack limits. `docs/media/` holds the videos; the art in them comes partly from licensed asset packs and is not part of this repository. |
| `tools/`, `tests/` | Packing scripts and tests. |

## Use the generator

```python
from arenagen import GenSettings, generate

layout = generate(GenSettings(theme="street", archetype="spire", size="small", seed=7))
print(layout["stats"]["reach_worst_pct"], len(layout["placements"]))
```

## Test

Python 3.10 or newer, and Node 20 or newer for the last two:

```bash
python -m unittest discover -s tests
```

```bash
node tests/test_tactics.mjs
```

```bash
node tests/test_stairs.mjs
```

After changing `arenagen/`, `designer/` or `excerpts/`, refresh the page's copies with `python tools/build.py` and `python tools/samples.py`.

## Notes

AI coding tools were used in making this. The enemy AI builds on the animation base in Epic's Lyra sample; no Epic code or assets are included. Third-party files are listed in `docs/THIRD_PARTY.md`.

The code here is © Hunter Preston, all rights reserved. It is published to be read and tried.
