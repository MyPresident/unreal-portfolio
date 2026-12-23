"""Macro-layout archetypes. Each module exposes build(builder) -> info dict."""
from . import spire, lattice, underbelly, shattered, core, slums, lab, void, gauntlet

REGISTRY = {
    "spire": spire,
    "lattice": lattice,
    "underbelly": underbelly,
    "shattered": shattered,
    "core": core,
    "slums": slums,
    "lab": lab,
    "void": void,
    "gauntlet": gauntlet,
}

ARCHETYPE_DOCS = {
    "spire": "Ring of arenas on alternating floors around a central tower hub. Vertical combat, fast and open.",
    "lattice": "Corporate complex: BSP rooms on a corridor lattice with mezzanine rooms. Close quarters, multi-route.",
    "underbelly": "Industrial sewers: sump chambers joined by trunk and branch tunnels. Flanking routes, layered.",
    "shattered": "Ruins: big irregular yards with wide openings, elevated remnants, building shells. Open combat.",
    "core": "Mega structure: symmetric cross of a core, four wings, an outer ring and corner rooms. High intensity.",
    "slums": "Street city: avenues and alleys between rooftops, courtyards, warehouses and solid blocks. Dense, vertical.",
    "lab": "Bio-research: core chamber inside a gallery ring, lab chambers around it. Tight + open mix.",
    "void": "Abstract: floating islands over nothing joined by bridges and paired jump pads. Movement and survival.",
    "gauntlet": "Roguelike run stage: start -> N combat rooms (one wave each) -> shop -> exit, joined by short enclosed "
                "hallways that always bend; optional dead-end side rooms. Never picked by auto.",
}


def get(name):
    return REGISTRY[name]
