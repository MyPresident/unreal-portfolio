"""ArenaGen - procedural FPS-roguelike arena generator (engine-agnostic core).

Pure Python: no bpy, no unreal. Blender and Unreal are renderers of the Layout
this package emits (see generator.py).
"""
from .settings import GenSettings, SIZES, THEME_IDS, ARCHETYPE_IDS, CONTROL_DOCS
from .generator import generate

__all__ = ["GenSettings", "SIZES", "THEME_IDS", "ARCHETYPE_IDS", "CONTROL_DOCS", "generate"]
