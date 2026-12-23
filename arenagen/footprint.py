"""Conservative rotated footprints, used when placing gameplay props."""
import math


def footprint_cells(pos, size, rot, cell_size, margin=0.0):
    a = math.radians(rot)
    co, si = abs(math.cos(a)), abs(math.sin(a))
    hx = (size[0] * co + size[1] * si) * 0.5 + margin
    hy = (size[0] * si + size[1] * co) * 0.5 + margin
    # A face exactly on a tile boundary does not occupy the next tile.
    x0, x1 = math.floor((pos[0] - hx + 1e-7) / cell_size), math.floor((pos[0] + hx - 1e-7) / cell_size)
    y0, y1 = math.floor((pos[1] - hy + 1e-7) / cell_size), math.floor((pos[1] + hy - 1e-7) / cell_size)
    return {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
