"""The control panel. Every field of GenSettings is a user-facing generation control."""
from dataclasses import dataclass, asdict

SIZES = {
    # name: (grid cells W, H). cell_size (4 m) * W = playable width in metres.
    "small":  (22, 22),   #  88 m  - 3-4 arenas, quick run
    "medium": (30, 30),   # 120 m  - 5-7 arenas
    "large":  (38, 38),   # 152 m  - 8-10 arenas
    "huge":   (46, 46),   # 184 m  - 11+ arenas
}
THEME_IDS = ["corporate", "industrial", "street", "ruins", "biotech", "void"]
ARCHETYPE_IDS = ["auto", "spire", "lattice", "underbelly", "shattered", "core", "slums", "lab", "void", "gauntlet"]

CONTROL_DOCS = {
    "connectors":    "Comma list of vertical connectors the generator may use: stairs, ramp, ladder, jump_pad. Default "
                     "stairs,ramp.",
    "theme":         "Visual/architectural theme of the whole map (one theme per map).",
    "archetype":     "Macro layout. auto = pick one that suits the theme. spire = ring of arenas around a tower, "
                     "lattice = corporate rooms + corridors, underbelly = branching tunnels, shattered = open rubble field, "
                     "core = symmetric cross, slums = street blocks + rooftops, lab = concentric rings, void = floating islands.",
    "size":          "Playable footprint: small 88 m, medium 120 m, large 152 m, huge 184 m square.",
    "complexity":    "0..1  More zones, more corridors, more loops and richer interiors.",
    "verticality":   "0..1  How many floor planes (1..3) are used and how often zones sit on upper planes.",
    "openness":      "0..1  0 = jungle gym (walled, multi-floor, broken sightlines). 1 = canyon (open yards, long sightlines, railings).",
    "cover_density": "0..1  Amount of low/high cover inside arenas. Cover gaps always stay within one sprint.",
    "min_loops":     "Minimum number of loops (cycles) in the zone graph. -1 = derive from complexity.",
    "seed":          "Random seed. Same settings + seed = identical map.",
    "boss_arena":    "Reserve the largest arena for the boss / mini-boss.",
    "upgrade_rooms": "Number of upgrade / perk rooms placed off the critical path.",
    "cell_size":     "Grid cell size in metres.",
    "floor_height":  "Height of one floor plane in metres.",
}


@dataclass
class GenSettings:
    theme: str = "street"
    archetype: str = "auto"
    size: str = "medium"
    complexity: float = 0.5
    verticality: float = 0.5
    openness: float = 0.5
    cover_density: float = 0.5
    min_loops: int = -1
    seed: int = 1
    boss_arena: bool = True
    upgrade_rooms: int = 2
    cell_size: float = 4.0
    floor_height: float = 4.0
    name: str = ""
    connectors: str = "stairs,ramp"      # vertical links the generator may use
    # gauntlet (roguelike run stage) only
    rounds: int = 5                      # combat rooms in this stage (one wave each)
    round0: int = 1                      # global round number of the first combat room
    stage_end: str = "shop"              # shop | boss (boss room as the last round, then the shop)
    side_rooms: float = 0.35             # chance per combat room of an optional dead-end side room
    structures: float = 0.8              # chance per combat room of buildings inside it (lanes between them)
    structure_mix: str = "cross:1.4,pocket:0.7,offices:0.4,blocks:1"   # pattern weights (structures.py)
    combat_cells: str = "6-8,9"          # combat room side in cells: "min-max,big" (big = max when the openness roll hits)

    def allowed_connectors(self):
        return {c.strip() for c in (self.connectors or "").split(",") if c.strip()} or {"stairs", "ramp"}

    def grid_dims(self):
        if self.archetype == "gauntlet":
            from .layouts.gauntlet import grid_dims as gauntlet_dims
            return gauntlet_dims(int(self.rounds), self.stage_end)
        return SIZES.get(self.size, SIZES["medium"])

    def max_planes(self):
        """How many floor planes verticality allows (1..3)."""
        if self.verticality < 0.2:
            return 1
        if self.verticality < 0.6:
            return 2
        return 3

    def target_loops(self):
        if self.min_loops >= 0:
            return self.min_loops
        w, _ = self.grid_dims()
        base = {22: 1, 30: 2, 38: 3, 46: 4}.get(w, 2)
        return base + int(round(self.complexity * 3))

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        s = GenSettings()
        for k, v in d.items():
            if hasattr(s, k):
                setattr(s, k, v)
        return s
