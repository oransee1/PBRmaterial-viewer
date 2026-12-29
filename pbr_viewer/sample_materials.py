"""Generate lightweight procedural PBR sample material sets for instant testing."""

from __future__ import annotations

import math
from pathlib import Path
from typing import List

from PIL import Image, ImageDraw


def _clamp_u8(val: float) -> int:
    return max(0, min(255, int(val)))


def _create_noise_height(size: int, seed_freq: float, pattern: str) -> list[list[float]]:
    grid = [[0.0] * size for _ in range(size)]
    for y in range(size):
        ny = y / size
        for x in range(size):
            nx = x / size
            if pattern == "rock":
                v = (
                    0.5
                    + 0.25 * math.sin(nx * seed_freq * math.pi * 2) * math.cos(ny * seed_freq * math.pi * 2)
                    + 0.15 * math.sin((nx * 2.3 + ny * 1.7) * seed_freq * math.pi)
                    + 0.10 * math.cos((nx * 5.1 - ny * 4.3) * seed_freq * math.pi)
                )
            elif pattern == "planks":
                plank_row = int(ny * 6)
                plank_edge = abs((ny * 6) - round(ny * 6))
                joint_x = ((nx + (plank_row % 2) * 0.5) * 2.0) % 1.0
                grain = 0.08 * math.sin(nx * 14.0 + math.sin(ny * 30.0) * 1.5) + 0.05 * math.sin(ny * 80.0)
                seam = -0.38 if (plank_edge < 0.035 or joint_x < 0.015) else 0.0
                v = 0.62 + grain + seam
            else:  # brick
                row = int(ny * 8)
                offset = 0.5 if row % 2 else 0.0
                by = (ny * 8) % 1.0
                bx = (nx * 4 + offset) % 1.0
                mortar = by < 0.10 or bx < 0.06
                tex = 0.08 * math.sin(nx * 35.0) * math.cos(ny * 35.0)
                v = 0.22 + tex * 0.3 if mortar else 0.72 + tex
            grid[y][x] = max(0.0, min(1.0, v))
    return grid


def _save_pbr_set(
    folder: Path,
    prefix: str,
    pattern: str,
    base_rgb: tuple[int, int, int],
    alt_rgb: tuple[int, int, int],
    include_maps: set[str],
    size: int = 256,
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    height = _create_noise_height(size, 4.0, pattern)

    if "basecolor" in include_maps:
        img = Image.new("RGB", (size, size))
        px = img.load()
        for y in range(size):
            for x in range(size):
                t = height[y][x]
                r = _clamp_u8(alt_rgb[0] * (1 - t) + base_rgb[0] * t)
                g = _clamp_u8(alt_rgb[1] * (1 - t) + base_rgb[1] * t)
                b = _clamp_u8(alt_rgb[2] * (1 - t) + base_rgb[2] * t)
                px[x, y] = (r, g, b)
        img.save(folder / f"{prefix}_BaseColor.png")

    if "ao" in include_maps:
        img = Image.new("L", (size, size))
        px = img.load()
        for y in range(size):
            for x in range(size):
                px[x, y] = _clamp_u8(90 + height[y][x] * 165)
        img.save(folder / f"{prefix}_AO.png")

    if "roughness" in include_maps:
        img = Image.new("L", (size, size))
        px = img.load()
        for y in range(size):
            for x in range(size):
                val = 225 - height[y][x] * 110 if pattern == "planks" else 140 + (1.0 - height[y][x]) * 100
                px[x, y] = _clamp_u8(val)
        img.save(folder / f"{prefix}_Roughness.png")

    if "gloss" in include_maps:
        img = Image.new("L", (size, size))
        px = img.load()
        for y in range(size):
            for x in range(size):
                px[x, y] = _clamp_u8(60 + height[y][x] * 140)
        img.save(folder / f"{prefix}_Gloss.png")

    if "normal" in include_maps:
        img = Image.new("RGB", (size, size))
        px = img.load()
        strength = 3.2
        for y in range(size):
            ym = (y - 1) % size
            yp = (y + 1) % size
            for x in range(size):
                xm = (x - 1) % size
                xp = (x + 1) % size
                dx = (height[y][xp] - height[y][xm]) * strength
                dy = (height[yp][x] - height[ym][x]) * strength
                nx, ny, nz = -dx, -dy, 1.0
                length = math.sqrt(nx * nx + ny * ny + nz * nz)
                nx, ny, nz = nx / length, ny / length, nz / length
                px[x, y] = (
                    _clamp_u8((nx * 0.5 + 0.5) * 255),
                    _clamp_u8((ny * 0.5 + 0.5) * 255),
                    _clamp_u8((nz * 0.5 + 0.5) * 255),
                )
        img.save(folder / f"{prefix}_Normal.png")

    if "bump" in include_maps:
        img = Image.new("L", (size, size))
        px = img.load()
        for y in range(size):
            for x in range(size):
                px[x, y] = _clamp_u8(height[y][x] * 255)
        img.save(folder / f"{prefix}_Bump.png")

    if "cavity" in include_maps:
        img = Image.new("L", (size, size))
        px = img.load()
        for y in range(size):
            for x in range(size):
                px[x, y] = _clamp_u8(120 + height[y][x] * 135)
        img.save(folder / f"{prefix}_Cavity.png")


def ensure_sample_materials(samples_root: Path) -> List[Path]:
    """Create 4 sample PBR material folders under samples_root if not already present."""
    specs = [
        (
            "forest_mediterranean_roc",
            "rock",
            (116, 120, 108),
            (64, 72, 56),
            {"basecolor", "ao", "roughness", "normal", "bump", "cavity"},
        ),
        (
            "MAT_Floor_Oak_Planks",
            "planks",
            (168, 118, 76),
            (92, 62, 38),
            {"basecolor", "ao", "roughness", "normal", "bump"},
        ),
        (
            "Old_Brick_Wall_2K",
            "brick",
            (158, 78, 58),
            (175, 168, 156),
            {"basecolor", "ao", "normal", "gloss", "bump"},
        ),
        (
            "xdjrbag_2K_Partial",
            "rock",
            (196, 178, 138),
            (132, 116, 86),
            {"basecolor", "bump"},
        ),
    ]

    created: List[Path] = []
    for name, pattern, base_rgb, alt_rgb, maps in specs:
        target = samples_root / name
        if not target.exists() or not any(target.iterdir()):
            _save_pbr_set(target, name, pattern, base_rgb, alt_rgb, maps)
        created.append(target)
    return created
