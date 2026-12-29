"""PBR map scanner, classifier, and validation rules for Megascans / local folders."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".webp", ".bmp", ".exr"}

PROTECTED_MATERIALS = frozenset({
    "Translucent_Glass_Blue",
})

# Ordered priority of map types and their matching filename tokens.
MAP_RULES: List[tuple[str, tuple[str, ...], str, str]] = [
    (
        "basecolor",
        ("basecolor", "base_color", "albedo", "diffuse", "diff", "col", "color"),
        "sRGB",
        "Principled BSDF.Base Color",
    ),
    (
        "ao",
        ("ambientocclusion", "ambient_occlusion", "ao", "occlusion", "occ"),
        "Non-Color",
        "ShaderNodeMix (MULTIPLY, Factor=0.30)",
    ),
    (
        "cavity",
        ("cavity", "cav"),
        "Non-Color",
        "Cavity (Optional Multiply)",
    ),
    (
        "roughness",
        ("roughness", "rough", "rgh"),
        "Non-Color",
        "Principled BSDF.Roughness",
    ),
    (
        "gloss",
        ("glossiness", "gloss", "gls"),
        "Non-Color",
        "Invert -> Principled BSDF.Roughness (when Roughness absent)",
    ),
    (
        "normal",
        ("normal", "nrm", "nor", "norm"),
        "Non-Color",
        "ShaderNodeNormalMap -> Principled BSDF.Normal",
    ),
    (
        "bump",
        ("bump", "height", "displacement", "disp", "bmp"),
        "Non-Color",
        "ShaderNodeBump (Primary if no Normal, else auxiliary)",
    ),
    (
        "specular",
        ("specular", "spec", "spc"),
        "Non-Color",
        "Detected (Unconnected by default; optional)",
    ),
    (
        "metallic",
        ("metallic", "metalness", "metal", "mtl"),
        "Non-Color",
        "Principled BSDF.Metallic",
    ),
]


@dataclass
class PBRMapEntry:
    """Represents a single classified PBR texture file."""

    map_type: str
    filename: str
    path: str
    colorspace: str
    target_socket: str
    size_bytes: int


@dataclass
class PBRMaterialSet:
    """Represents a scanned material folder and its classified PBR maps."""

    id: str
    name: str
    prefix: str
    folder_path: str
    maps: Dict[str, PBRMapEntry] = field(default_factory=dict)
    unmatched_files: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    logs: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["map_count"] = len(self.maps)
        data["has_basecolor"] = "basecolor" in self.maps
        data["has_normal"] = "normal" in self.maps
        data["has_roughness"] = "roughness" in self.maps or "gloss" in self.maps
        return data


def sanitize_prefix(name: str) -> str:
    """Create a Blender-safe prefix from a folder name to avoid naming collisions."""
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "PBR_Mat"


def compute_folder_hash(folder_path: Path) -> str:
    """Compute a deterministic short hash for thumbnail caching."""
    normalized = str(folder_path.resolve()).lower()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:16]


def classify_filename(filename: str) -> Optional[tuple[str, str, str]]:
    """Classify a texture filename into (map_type, colorspace, target_socket)."""
    stem = Path(filename).stem.lower()
    tokens = [t for t in re.split(r"[^a-z0-9]+", stem) if t]

    for map_type, keywords, colorspace, target_socket in MAP_RULES:
        for kw in keywords:
            if kw in tokens or stem.endswith(f"_{kw}") or stem.endswith(f"-{kw}") or stem == kw:
                return map_type, colorspace, target_socket
            if len(kw) >= 4 and kw in stem:
                return map_type, colorspace, target_socket
    return None


def scan_material_folder(folder_path: Path) -> Optional[PBRMaterialSet]:
    """Scan a single folder for PBR texture maps and classify them."""
    if not folder_path.is_dir():
        return None

    image_files = sorted(
        [
            p
            for p in folder_path.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        ],
        key=lambda p: p.name.lower(),
    )
    if not image_files:
        return None

    folder_hash = compute_folder_hash(folder_path)
    prefix = sanitize_prefix(folder_path.name)
    mat_set = PBRMaterialSet(
        id=folder_hash,
        name=folder_path.name,
        prefix=prefix,
        folder_path=str(folder_path.resolve()),
    )

    for img_path in image_files:
        classified = classify_filename(img_path.name)
        if classified is None:
            mat_set.unmatched_files.append(img_path.name)
            mat_set.warnings.append(f"미매칭 이미지 무시됨: {img_path.name}")
            continue

        map_type, colorspace, target_socket = classified
        if map_type in mat_set.maps:
            mat_set.warnings.append(
                f"중복 '{map_type}' 맵 감지 ({img_path.name}) — 기존 '{mat_set.maps[map_type].filename}' 유지"
            )
            continue

        mat_set.maps[map_type] = PBRMapEntry(
            map_type=map_type,
            filename=img_path.name,
            path=str(img_path.resolve()),
            colorspace=colorspace,
            target_socket=target_socket,
            size_bytes=img_path.stat().st_size,
        )

    if not mat_set.maps:
        return None

    # Diagnostic logs & missing-map warnings (non-fatal)
    if "basecolor" not in mat_set.maps:
        mat_set.warnings.append("BaseColor 맵 누락 — 기본 Principled BSDF Base Color 사용")
    if "roughness" not in mat_set.maps and "gloss" in mat_set.maps:
        mat_set.logs.append("Roughness 없음 -> Gloss 반전(1 - Gloss) 연결 예정")
    elif "roughness" not in mat_set.maps:
        mat_set.warnings.append("Roughness/Gloss 맵 누락 — 기본 Roughness(0.5) 사용")
    if "normal" not in mat_set.maps and "bump" in mat_set.maps:
        mat_set.logs.append("Normal 없음 -> Bump/Height를 주 범프 노드로 연결")
    if "specular" in mat_set.maps:
        mat_set.logs.append(f"Specular 감지됨 ({mat_set.maps['specular'].filename}) — 기본 미연결(옵션)")

    return mat_set


def scan_directory_tree(root_path: Path, max_depth: int = 4) -> List[PBRMaterialSet]:
    """Scan root_path and its subdirectories for PBR material sets."""
    if not root_path.exists() or not root_path.is_dir():
        return []

    results: List[PBRMaterialSet] = []
    seen_dirs: set[Path] = set()

    def _walk(current: Path, depth: int) -> None:
        if depth > max_depth:
            return
        resolved = current.resolve()
        if resolved in seen_dirs:
            return
        seen_dirs.add(resolved)

        mat_set = scan_material_folder(current)
        if mat_set is not None:
            results.append(mat_set)

        try:
            subdirs = sorted([d for d in current.iterdir() if d.is_dir() and not d.name.startswith(".")])
        except PermissionError:
            return

        for sub in subdirs:
            _walk(sub, depth + 1)

    _walk(root_path, 0)
    return results
