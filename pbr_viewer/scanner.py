"""PBR map scanner, classifier, and validation rules for Megascans / local folders."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".webp", ".bmp", ".exr"}

MODEL_EXTENSIONS = {".glb", ".gltf", ".fbx", ".obj", ".usd", ".usda", ".usdc", ".usdz", ".blend"}

USD_EXTENSIONS = {".usd", ".usda", ".usdc", ".usdz"}

PROTECTED_MATERIALS = frozenset({
    "Translucent_Glass_Blue",
})

PROTECTED_OBJECTS = frozenset({
    "Lighting_Rig",
    "Architecture_Wall",
    "ModelHouse_Floor",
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


@dataclass
class ModelAsset:
    """Represents a scanned 3D model asset for preview and Blender import."""

    id: str
    name: str
    filename: str
    ext: str
    format_group: str
    file_path: str
    folder_path: str
    size_bytes: int
    mtime_ns: int
    has_mtl: bool = False
    mtl_filename: str = ""
    has_textures: bool = False
    texture_count: int = 0
    preview_mode: str = "direct"
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def classify_model_format(ext: str) -> tuple[str, str]:
    """Return (format_group, preview_mode) for a model extension."""
    low = ext.lower()
    if low in {".glb", ".gltf"}:
        return "glb", "direct"
    if low == ".fbx":
        return "fbx", "direct"
    if low == ".obj":
        return "obj", "direct"
    if low in USD_EXTENSIONS:
        return "usd", "blender_only"
    if low == ".blend":
        return "blend", "blend_cache"
    return "unknown", "unsupported"


def _find_companion_assets(model_path: Path) -> tuple[bool, str, int]:
    """Check for companion .mtl and texture files near a 3D model."""
    folder = model_path.parent
    has_mtl = False
    mtl_filename = ""
    if model_path.suffix.lower() == ".obj":
        exact_mtl = folder / f"{model_path.stem}.mtl"
        if exact_mtl.is_file():
            has_mtl = True
            mtl_filename = exact_mtl.name
        else:
            any_mtl = next((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".mtl"), None)
            if any_mtl is not None:
                has_mtl = True
                mtl_filename = any_mtl.name

    tex_count = 0
    search_dirs = [folder]
    for sub_name in ("textures", "Textures", "tex", "maps"):
        sub = folder / sub_name
        if sub.is_dir():
            search_dirs.append(sub)

    for d in search_dirs:
        try:
            tex_count += sum(1 for p in d.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS)
        except PermissionError:
            pass

    return has_mtl, mtl_filename, tex_count


def scan_model_file(file_path: Path) -> Optional[ModelAsset]:
    """Inspect a single 3D model file and return a ModelAsset if supported."""
    if not file_path.is_file():
        return None
    ext = file_path.suffix.lower()
    if ext not in MODEL_EXTENSIONS:
        return None

    resolved = file_path.resolve()
    stat = resolved.stat()
    format_group, preview_mode = classify_model_format(ext)
    has_mtl, mtl_filename, tex_count = _find_companion_assets(resolved)

    warnings: List[str] = []
    if ext == ".obj" and not has_mtl:
        warnings.append(".mtl 파일 없음 — 기본 MeshStandardMaterial 폴백 적용")
    if ext in {".obj", ".fbx", ".gltf"} and tex_count == 0:
        warnings.append("동반 텍스처 미감지 — 내장/폴백 재질 사용")
    if format_group == "usd":
        warnings.append("USD 포맷은 웹 뷰어 직접 미리보기 대신 Blender 직접 반입을 지원합니다.")

    asset_id = hashlib.sha1(str(resolved).lower().encode("utf-8")).hexdigest()[:16]
    return ModelAsset(
        id=asset_id,
        name=resolved.stem,
        filename=resolved.name,
        ext=ext,
        format_group=format_group,
        file_path=str(resolved),
        folder_path=str(resolved.parent),
        size_bytes=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        has_mtl=has_mtl,
        mtl_filename=mtl_filename,
        has_textures=tex_count > 0,
        texture_count=tex_count,
        preview_mode=preview_mode,
        warnings=warnings,
    )


def scan_model_tree(root_path: Path, ext_filter: str = "all", max_depth: int = 4) -> List[ModelAsset]:
    """Scan a file or directory tree for supported 3D model assets."""
    if not root_path.exists():
        return []

    norm_filter = (ext_filter or "all").strip().lower()
    if norm_filter != "all" and not norm_filter.startswith("."):
        norm_filter = f".{norm_filter}"

    def _matches_filter(asset: ModelAsset) -> bool:
        if norm_filter == "all":
            return True
        if norm_filter == ".usd":
            return asset.ext in USD_EXTENSIONS
        if norm_filter == ".glb":
            return asset.ext in {".glb", ".gltf"}
        return asset.ext == norm_filter

    if root_path.is_file():
        asset = scan_model_file(root_path)
        if asset and _matches_filter(asset):
            return [asset]
        return []

    results: List[ModelAsset] = []
    seen_dirs: set[Path] = set()

    def _walk(current: Path, depth: int) -> None:
        if depth > max_depth:
            return
        resolved = current.resolve()
        if resolved in seen_dirs:
            return
        seen_dirs.add(resolved)

        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
        except PermissionError:
            return

        for entry in entries:
            if entry.is_file() and entry.suffix.lower() in MODEL_EXTENSIONS:
                asset = scan_model_file(entry)
                if asset and _matches_filter(asset):
                    results.append(asset)

        for entry in entries:
            if entry.is_dir() and not entry.name.startswith("."):
                _walk(entry, depth + 1)

    _walk(root_path, 0)
    return results
