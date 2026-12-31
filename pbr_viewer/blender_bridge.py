"""Blender PBR node-graph script generator and MCP socket bridge (127.0.0.1:9877)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .scanner import PROTECTED_MATERIALS, PROTECTED_OBJECTS, USD_EXTENSIONS, PBRMaterialSet


def build_blender_pbr_script(
    mat_set: PBRMaterialSet,
    ao_factor: float = 0.30,
    use_cavity: bool = False,
    flip_normal_y: bool = False,
    use_bump_with_normal: bool = False,
    use_specular: bool = False,
) -> str:
    """Generate a self-contained bpy script that creates and assigns the PBR material."""
    maps_payload = {
        k: {
            "path": v.path,
            "colorspace": v.colorspace,
            "filename": v.filename,
        }
        for k, v in mat_set.maps.items()
    }

    protected_list = sorted(PROTECTED_MATERIALS)

    return f'''import bpy
from pathlib import Path

PROTECTED_MATERIALS = set({protected_list!r})
MAT_PREFIX = {mat_set.prefix!r}
MAT_NAME = f"{{MAT_PREFIX}}_PBR_Mat"
MAPS = {maps_payload!r}
AO_FACTOR = {float(ao_factor):.3f}
USE_CAVITY = {bool(use_cavity)!r}
FLIP_NORMAL_Y = {bool(flip_normal_y)!r}
USE_BUMP_WITH_NORMAL = {bool(use_bump_with_normal)!r}
USE_SPECULAR = {bool(use_specular)!r}


def load_image(map_key: str):
    info = MAPS.get(map_key)
    if not info:
        return None
    img_name = f"{{MAT_PREFIX}}_{{info['filename']}}"
    img = bpy.data.images.get(img_name)
    if img is None:
        img = bpy.data.images.load(info["path"], check_existing=True)
        img.name = img_name
    try:
        img.colorspace_settings.name = info["colorspace"]
    except Exception as exc:
        print(f"[WARN] colorspace set failed for {{img_name}}: {{exc}}")
    return img


def run():
    obj = bpy.context.active_object
    if obj is None or obj.type != "MESH":
        print("[WARN] 활성 메쉬 오브젝트가 없습니다. 머티리얼만 생성합니다.")
    elif obj.active_material and obj.active_material.name in PROTECTED_MATERIALS:
        raise RuntimeError(f"보호된 머티리얼({{obj.active_material.name}})은 수정할 수 없습니다.")

    mat = bpy.data.materials.get(MAT_NAME)
    if mat is None:
        mat = bpy.data.materials.new(name=MAT_NAME)
    if mat.name in PROTECTED_MATERIALS:
        raise RuntimeError(f"보호된 머티리얼({{mat.name}})은 수정할 수 없습니다.")

    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-920, 0)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-720, 0)
    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])

    def make_tex(map_key: str, y_pos: int):
        img = load_image(map_key)
        if img is None:
            return None
        node = nt.nodes.new("ShaderNodeTexImage")
        node.location = (-440, y_pos)
        node.image = img
        nt.links.new(mapping.outputs["Vector"], node.inputs["Vector"])
        return node

    base_node = make_tex("basecolor", 320)
    ao_node = make_tex("ao", 100)
    cavity_node = make_tex("cavity", -120) if USE_CAVITY else None

    if base_node and ao_node:
        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = AO_FACTOR
        mix_ao.location = (-120, 260)
        nt.links.new(base_node.outputs["Color"], mix_ao.inputs[6])
        nt.links.new(ao_node.outputs["Color"], mix_ao.inputs[7])
        color_socket = mix_ao.outputs[2]
    elif base_node:
        color_socket = base_node.outputs["Color"]
    else:
        color_socket = None

    if color_socket and cavity_node:
        mix_cav = nt.nodes.new("ShaderNodeMix")
        mix_cav.data_type = "RGBA"
        mix_cav.blend_type = "MULTIPLY"
        mix_cav.inputs["Factor"].default_value = 0.25
        mix_cav.location = (50, 260)
        nt.links.new(color_socket, mix_cav.inputs[6])
        nt.links.new(cavity_node.outputs["Color"], mix_cav.inputs[7])
        color_socket = mix_cav.outputs[2]

    if color_socket:
        nt.links.new(color_socket, bsdf.inputs["Base Color"])

    rough_node = make_tex("roughness", -340)
    if rough_node:
        nt.links.new(rough_node.outputs["Color"], bsdf.inputs["Roughness"])
    else:
        gloss_node = make_tex("gloss", -340)
        if gloss_node:
            inv = nt.nodes.new("ShaderNodeInvert")
            inv.location = (-120, -340)
            nt.links.new(gloss_node.outputs["Color"], inv.inputs["Color"])
            nt.links.new(inv.outputs["Color"], bsdf.inputs["Roughness"])

    metallic_node = make_tex("metallic", -520)
    if metallic_node:
        nt.links.new(metallic_node.outputs["Color"], bsdf.inputs["Metallic"])

    if USE_SPECULAR:
        spec_node = make_tex("specular", -700)
        if spec_node and "Specular IOR Level" in bsdf.inputs:
            nt.links.new(spec_node.outputs["Color"], bsdf.inputs["Specular IOR Level"])

    normal_node = make_tex("normal", -880)
    bump_node = make_tex("bump", -1100)

    normal_out = None
    if normal_node:
        nrm_map = nt.nodes.new("ShaderNodeNormalMap")
        nrm_map.location = (-40, -880)
        if FLIP_NORMAL_Y:
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            sep.location = (-220, -880)
            inv_g = nt.nodes.new("ShaderNodeMath")
            inv_g.operation = "SUBTRACT"
            inv_g.inputs[0].default_value = 1.0
            inv_g.location = (-220, -1010)
            comb = nt.nodes.new("ShaderNodeCombineColor")
            comb.location = (-120, -880)
            nt.links.new(normal_node.outputs["Color"], sep.inputs["Color"])
            nt.links.new(sep.outputs["Red"], comb.inputs["Red"])
            nt.links.new(sep.outputs["Green"], inv_g.inputs[1])
            nt.links.new(inv_g.outputs["Value"], comb.inputs["Green"])
            nt.links.new(sep.outputs["Blue"], comb.inputs["Blue"])
            nt.links.new(comb.outputs["Color"], nrm_map.inputs["Color"])
        else:
            nt.links.new(normal_node.outputs["Color"], nrm_map.inputs["Color"])
        normal_out = nrm_map.outputs["Normal"]

    if bump_node and (normal_out is None or USE_BUMP_WITH_NORMAL):
        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (80, -1020)
        bump.inputs["Strength"].default_value = 0.25 if normal_out else 0.6
        nt.links.new(bump_node.outputs["Color"], bump.inputs["Height"])
        if normal_out:
            nt.links.new(normal_out, bump.inputs["Normal"])
        normal_out = bump.outputs["Normal"]

    if normal_out:
        nt.links.new(normal_out, bsdf.inputs["Normal"])

    if obj is not None and obj.type == "MESH":
        if not obj.data.materials:
            obj.data.materials.append(mat)
        else:
            idx = obj.active_material_index
            obj.data.materials[idx] = mat

    print(f"[OK] PBR 머티리얼 생성/연결 완료: {{MAT_NAME}}")


run()
'''


def send_to_blender_mcp(
    code: str,
    host: str = "127.0.0.1",
    port: int = 9877,
    timeout: float = 5.0,
) -> Dict[str, Any]:
    """Send execute_blender_code command to a running BlenderMCP socket server."""
    payload = json.dumps({
        "type": "execute_blender_code",
        "params": {"code": code},
    }).encode("utf-8")

    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall(payload)
            sock.settimeout(timeout)
            chunks = []
            while True:
                try:
                    data = sock.recv(65536)
                except socket.timeout:
                    break
                if not data:
                    break
                chunks.append(data)
                if len(data) < 65536:
                    break
        raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
        if not raw:
            return {"ok": True, "response": "Sent to BlenderMCP (empty response)."}
        try:
            parsed = json.loads(raw)
            return {"ok": parsed.get("status") != "error", "response": parsed}
        except json.JSONDecodeError:
            return {"ok": True, "response": raw}
    except OSError as exc:
        return {
            "ok": False,
            "error": f"BlenderMCP({host}:{port}) 연결 실패: {exc}. Blender가 실행 중인지 확인하거나 생성된 bpy 스크립트를 복사해 사용하세요.",
        }


def build_blender_object_import_script(
    file_path: str,
    ext: str = "",
    collection_name: str = "Imported_Assets",
    place_at_cursor: bool = True,
    scale_mode: str = "m_normalized_1to1",
    deduplicate_materials: bool = True,
    skip_glass_normal_fix: bool = True,
    offset_xyz: Optional[List[float]] = None,
) -> str:
    """Generate a self-contained Blender 5.2.1 LTS bpy script to import a 3D model."""
    resolved_ext = (ext or Path(file_path).suffix).lower()
    if resolved_ext and not resolved_ext.startswith("."):
        resolved_ext = f".{resolved_ext}"

    protected_objs = sorted(PROTECTED_OBJECTS)
    protected_mats = sorted(PROTECTED_MATERIALS)
    usd_exts = sorted(USD_EXTENSIONS)

    return f'''import json
import re
from pathlib import Path
import bpy
from mathutils import Vector

FILE_PATH = {str(file_path)!r}
EXT = {resolved_ext!r}
COLLECTION_NAME = {str(collection_name or "Imported_Assets")!r}
PLACE_AT_CURSOR = {bool(place_at_cursor)!r}
SCALE_MODE = {str(scale_mode or "m_normalized_1to1")!r}
DEDUPLICATE_MATERIALS = {bool(deduplicate_materials)!r}
SKIP_GLASS_NORMAL_FIX = {bool(skip_glass_normal_fix)!r}
OFFSET_XYZ = {[float(v) for v in offset_xyz] if offset_xyz and len(offset_xyz) == 3 else [0.0, 0.0, 0.0]!r}

PROTECTED_OBJECTS = set({protected_objs!r})
PROTECTED_MATERIALS = set({protected_mats!r})
USD_EXTENSIONS = set({usd_exts!r})


def _ensure_collection(name: str):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    elif col.name not in bpy.context.scene.collection.children:
        try:
            bpy.context.scene.collection.children.link(col)
        except RuntimeError:
            pass
    return col


def _isolate_to_collection(objs, target_col):
    for obj in objs:
        for col in list(obj.users_collection):
            if col != target_col:
                col.objects.unlink(obj)
        if obj.name not in target_col.objects:
            target_col.objects.link(obj)


def _is_glass_material(mat) -> bool:
    if mat is None:
        return False
    if mat.name in PROTECTED_MATERIALS:
        return True
    low = mat.name.lower()
    return "glass" in low or "translucent" in low


def _deduplicate_materials(objs):
    suffix_re = re.compile(r"^(.+)\\.\\d{{3}}$")
    for obj in objs:
        if obj.type != "MESH" or not obj.data:
            continue
        for idx, mat in enumerate(list(obj.data.materials)):
            if mat is None or mat.name in PROTECTED_MATERIALS:
                continue
            m = suffix_re.match(mat.name)
            if not m:
                continue
            base_mat = bpy.data.materials.get(m.group(1))
            if base_mat is not None and base_mat.name not in PROTECTED_MATERIALS:
                obj.data.materials[idx] = base_mat


def _collect_missing_textures(objs):
    missing = []
    seen = set()
    for obj in objs:
        if obj.type != "MESH" or not obj.data:
            continue
        for mat in obj.data.materials:
            if mat is None or not mat.use_nodes or not mat.node_tree:
                continue
            if SKIP_GLASS_NORMAL_FIX and _is_glass_material(mat):
                continue
            for node in mat.node_tree.nodes:
                if node.type == "TEX_IMAGE" and node.image is not None:
                    img = node.image
                    if img.packed_file is None and img.filepath:
                        abs_p = Path(bpy.path.abspath(img.filepath))
                        if not abs_p.exists() and img.filepath not in seen:
                            seen.add(img.filepath)
                            missing.append(img.filepath)
    return missing


def _import_by_extension(warnings):
    if EXT in {{".glb", ".gltf"}}:
        bpy.ops.import_scene.gltf(filepath=FILE_PATH)
    elif EXT == ".fbx":
        bpy.ops.import_scene.fbx(filepath=FILE_PATH)
    elif EXT == ".obj":
        bpy.ops.wm.obj_import(filepath=FILE_PATH)
    elif EXT in USD_EXTENSIONS:
        bpy.ops.wm.usd_import(filepath=FILE_PATH)
    elif EXT == ".blend":
        target_col = _ensure_collection(COLLECTION_NAME)
        with bpy.data.libraries.load(FILE_PATH, link=False) as (data_from, data_to):
            data_to.objects = [
                name for name in data_from.objects
                if name not in PROTECTED_OBJECTS and not name.startswith("FrontColor")
            ]
        for obj in data_to.objects:
            if obj is not None:
                if obj.name in PROTECTED_OBJECTS:
                    warnings.append(f"보호 오브젝트 충돌 건너뜀: {{obj.name}}")
                    continue
                target_col.objects.link(obj)
    else:
        raise ValueError(f"지원하지 않는 3D 모델 확장자입니다: {{EXT}}")


def run():
    warnings = []
    if not Path(FILE_PATH).exists():
        raise FileNotFoundError(f"모델 파일을 찾을 수 없습니다: {{FILE_PATH}}")

    before_objs = set(bpy.data.objects)
    _import_by_extension(warnings)
    new_objs = [o for o in bpy.data.objects if o not in before_objs]

    # Filter out any accidental protected name collisions
    safe_objs = []
    for obj in new_objs:
        if obj.name in PROTECTED_OBJECTS:
            warnings.append(f"보호 오브젝트 이름 충돌 감지: {{obj.name}}")
            continue
        safe_objs.append(obj)

    target_col = _ensure_collection(COLLECTION_NAME)
    _isolate_to_collection(safe_objs, target_col)

    if SCALE_MODE == "m_normalized_1to1" and safe_objs:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in safe_objs:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = safe_objs[0]
        try:
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        except Exception as exc:
            warnings.append(f"Apply Scale 경고: {{exc}}")

    if PLACE_AT_CURSOR and safe_objs:
        cursor_loc = bpy.context.scene.cursor.location.copy()
        roots = [o for o in safe_objs if o.parent not in safe_objs]
        if roots:
            # Offset root objects so their group center aligns to 3D cursor
            avg = sum((r.location for r in roots), Vector((0.0, 0.0, 0.0))) / len(roots)
            delta = cursor_loc - avg
            for r in roots:
                r.location = r.location + delta

    if any(abs(v) > 1e-6 for v in OFFSET_XYZ) and safe_objs:
        roots = [o for o in safe_objs if o.parent not in safe_objs]
        off_vec = Vector((OFFSET_XYZ[0], OFFSET_XYZ[1], OFFSET_XYZ[2]))
        for r in roots:
            r.location = r.location + off_vec

    if DEDUPLICATE_MATERIALS and safe_objs:
        _deduplicate_materials(safe_objs)

    missing_textures = _collect_missing_textures(safe_objs)
    if missing_textures:
        warnings.append(f"누락 텍스처 {{len(missing_textures)}}건 감지")

    result = {{
        "imported_objects": [o.name for o in safe_objs],
        "missing_textures": missing_textures,
        "warnings": warnings,
        "bridge_reload_status": "ok",
        "collection_name": COLLECTION_NAME,
        "scale_mode": SCALE_MODE,
    }}
    print("__IMPORT_RESULT__:" + json.dumps(result, ensure_ascii=False))
    return result


run()
'''


def _parse_import_result(raw_response: Any) -> Dict[str, Any]:
    """Extract structured import result from BlenderMCP response if present."""
    text = raw_response if isinstance(raw_response, str) else json.dumps(raw_response, ensure_ascii=False)
    marker = "__IMPORT_RESULT__:"
    idx = text.rfind(marker)
    if idx != -1:
        tail = text[idx + len(marker):].strip()
        first_line = tail.splitlines()[0].strip()
        try:
            parsed = json.loads(first_line)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


def import_object_to_blender(
    file_path: str,
    ext: str = "",
    collection_name: str = "Imported_Assets",
    place_at_cursor: bool = True,
    scale_mode: str = "m_normalized_1to1",
    deduplicate_materials: bool = True,
    skip_glass_normal_fix: bool = True,
    offset_xyz: Optional[List[float]] = None,
    host: str = "127.0.0.1",
    port: int = 9877,
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """Import a local 3D model into the running Blender scene via BlenderMCP."""
    resolved_ext = (ext or Path(file_path).suffix).lower()
    payload: Dict[str, Any] = {
        "file_path": str(file_path),
        "ext": resolved_ext,
        "collection_name": collection_name or "Imported_Assets",
        "place_at_cursor": bool(place_at_cursor),
        "scale_mode": scale_mode or "m_normalized_1to1",
        "deduplicate_materials": bool(deduplicate_materials),
        "skip_glass_normal_fix": bool(skip_glass_normal_fix),
    }
    if offset_xyz is not None and len(offset_xyz) == 3:
        payload["offset_xyz"] = [float(v) for v in offset_xyz]
    script = build_blender_object_import_script(**payload)
    mcp_res = send_to_blender_mcp(script, host=host, port=port, timeout=timeout)

    if not mcp_res.get("ok"):
        err_msg = mcp_res.get("error", "BlenderMCP 연결 실패")
        return {
            "ok": False,
            "payload": payload,
            "imported_objects": [],
            "missing_textures": [],
            "warnings": [f"[WARN] {err_msg}"],
            "bridge_reload_status": "disconnected",
            "error": err_msg,
            "script": script,
        }

    parsed = _parse_import_result(mcp_res.get("response", ""))
    return {
        "ok": True,
        "payload": payload,
        "imported_objects": parsed.get("imported_objects", []),
        "missing_textures": parsed.get("missing_textures", []),
        "warnings": parsed.get("warnings", []),
        "bridge_reload_status": parsed.get("bridge_reload_status", "ok"),
        "response": mcp_res.get("response"),
        "script": script,
    }


def _parse_blender_version_key(path: Path) -> tuple:
    """Extract numeric version tuple from folder name like 'Blender 5.2' for descending sort."""
    nums = [int(n) for n in re.findall(r"\d+", path.parent.name)]
    return tuple(nums) if nums else (0,)


def resolve_blender_executable(
    custom_path: Optional[str] = None,
    search_roots: Optional[List[Path]] = None,
) -> Optional[str]:
    """Resolve blender.exe in priority: BLENDER_PATH env -> custom/QSettings -> PATH -> Program Files."""
    env_path = os.environ.get("BLENDER_PATH", "").strip()
    if env_path and Path(env_path).is_file():
        return str(Path(env_path).resolve())

    if custom_path:
        cp = Path(custom_path.strip())
        if cp.is_file():
            return str(cp.resolve())

    on_path = shutil.which("blender")
    if on_path:
        return on_path

    roots = search_roots if search_roots is not None else [
        Path(r"C:\Program Files\Blender Foundation"),
        Path(r"C:\Program Files (x86)\Blender Foundation"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Blender Foundation",
    ]
    candidates: List[Path] = []
    for base_dir in roots:
        if base_dir.is_dir():
            candidates.extend(base_dir.glob("Blender*/blender.exe"))
    if search_roots is None:
        steam_exe = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
        if steam_exe.is_file():
            candidates.append(steam_exe)
    if candidates:
        candidates.sort(key=_parse_blender_version_key, reverse=True)
        return str(candidates[0].resolve())
    return None


def find_blender_executable() -> Optional[str]:
    """Locate a Blender executable using resolve_blender_executable."""
    return resolve_blender_executable()


def get_blender_version(blender_exe: str, timeout: float = 5.0) -> str:
    """Return the first line of `blender --version` or empty string."""
    if not blender_exe or not Path(blender_exe).is_file():
        return ""
    try:
        proc = subprocess.run(
            [blender_exe, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.strip().splitlines()[0].strip()
    except Exception:
        pass
    return ""


def build_export_preview_glb_script() -> str:
    """Return official Blender glTF exporter script for headless .blend -> .glb preview."""
    return '''import sys
from pathlib import Path
import bpy

argv = sys.argv
out_path = argv[argv.index("--") + 1] if "--" in argv else ""
if not out_path:
    raise RuntimeError("Missing output .glb path after '--'")

bpy.ops.object.select_all(action="DESELECT")
for obj in bpy.data.objects:
    if obj.type in {"MESH", "EMPTY"} and not obj.hide_viewport:
        obj.select_set(True)

Path(out_path).parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_texcoords=True,
    export_normals=True,
    export_materials="EXPORT",
    export_yup=True,
)
'''


def extract_blend_preview_png(blend_path: Path) -> Optional[bytes]:
    """Extract embedded preview thumbnail from an uncompressed .blend TEST block if present."""
    try:
        if not blend_path.is_file():
            return None
        with blend_path.open("rb") as f:
            header = f.read(12)
            if not header.startswith(b"BLENDER"):
                return None
            ptr_size = 8 if header[7:8] == b"-" else 4
            endian = "<" if header[8:9] == b"v" else ">"
            block_hdr_size = 16 + ptr_size
            import io
            import struct
            from PIL import Image

            while True:
                raw_hdr = f.read(block_hdr_size)
                if len(raw_hdr) < block_hdr_size:
                    break
                code = raw_hdr[:4]
                size = struct.unpack(f"{endian}I", raw_hdr[4:8])[0]
                if code == b"ENDB":
                    break
                if code == b"TEST" and size >= 8:
                    data = f.read(size)
                    w, h = struct.unpack(f"{endian}II", data[:8])
                    expected = 8 + w * h * 4
                    if 0 < w <= 512 and 0 < h <= 512 and len(data) >= expected:
                        img = Image.frombytes("RGBA", (w, h), data[8:expected]).transpose(Image.FLIP_TOP_BOTTOM)
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        return buf.getvalue()
                    return None
                f.seek(size, 1)
    except Exception:
        return None
    return None


def convert_blend_to_glb_cached(
    blend_path: Path,
    cache_dir: Path,
    custom_blender_path: Optional[str] = None,
    timeout: float = 180.0,
) -> Dict[str, Any]:
    """Convert a .blend file to a cached .glb keyed by (abs_path, size, mtime_ns)."""
    resolved = blend_path.resolve()
    if not resolved.is_file() or resolved.suffix.lower() != ".blend":
        return {"ok": False, "error": f"유효한 .blend 파일이 아닙니다: {blend_path}"}

    stat = resolved.stat()
    size_bytes = stat.st_size
    mtime_ns = stat.st_mtime_ns
    path_hash = hashlib.sha1(str(resolved).lower().encode("utf-8")).hexdigest()[:16]
    models_cache = cache_dir / "models"
    models_cache.mkdir(parents=True, exist_ok=True)
    cached_glb = models_cache / f"{path_hash}_{size_bytes}_{mtime_ns}.glb"

    if cached_glb.is_file():
        return {"ok": True, "glb_path": str(cached_glb), "cached": True}

    blender_exe = resolve_blender_executable(custom_path=custom_blender_path)
    if not blender_exe:
        return {
            "ok": False,
            "missing_blender": True,
            "error": "[WARN] Blender 실행 파일을 찾을 수 없어 .blend 미리보기 변환을 수행할 수 없습니다. [blender.exe 경로 지정] 또는 [오브젝트 추가]를 사용하세요.",
        }

    export_script_path = models_cache / "export_preview_glb.py"
    export_script_path.write_text(build_export_preview_glb_script(), encoding="utf-8")

    try:
        proc = subprocess.run(
            [
                blender_exe,
                "--background",
                str(resolved),
                "--factory-startup",
                "--python",
                str(export_script_path),
                "--",
                str(cached_glb),
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except Exception as exc:
        return {"ok": False, "error": f".blend → .glb 변환 실행 실패: {exc}"}

    if proc.returncode != 0 or not cached_glb.is_file():
        stderr_lines = (proc.stderr or proc.stdout or "").strip().splitlines()
        stderr_tail = "\n".join(stderr_lines[-10:])
        return {
            "ok": False,
            "error": f".blend → .glb 변환 실패 (code={proc.returncode})",
            "stderr_tail": stderr_tail,
        }

    return {"ok": True, "glb_path": str(cached_glb), "cached": False, "blender_exe": blender_exe}


def convert_fbx_to_glb_cached(fbx_path: Path, cache_dir: Path) -> Dict[str, Any]:
    """Fast native C++ (assimp_py + trimesh) .fbx -> .glb converter with mtime_ns cache."""
    resolved = fbx_path.resolve()
    if not resolved.is_file() or resolved.suffix.lower() != ".fbx":
        return {"ok": False, "error": f"유효한 .fbx 파일이 아닙니다: {fbx_path}"}

    stat = resolved.stat()
    size_bytes = stat.st_size
    mtime_ns = stat.st_mtime_ns
    path_hash = hashlib.sha1(str(resolved).lower().encode("utf-8")).hexdigest()[:16]
    models_cache = cache_dir / "models"
    models_cache.mkdir(parents=True, exist_ok=True)
    cached_glb = models_cache / f"{path_hash}_{size_bytes}_{mtime_ns}_fbx.glb"

    if cached_glb.is_file():
        return {"ok": True, "glb_path": str(cached_glb), "cached": True}

    try:
        import assimp_py
        import numpy as np
        import trimesh
    except ImportError as exc:
        return {"ok": False, "error": f"assimp-py/trimesh 미설치: {exc}"}

    try:
        flags = (
            assimp_py.Process_Triangulate
            | assimp_py.Process_PreTransformVertices
            | assimp_py.Process_GenNormals
            | assimp_py.Process_JoinIdenticalVertices
        )
        ai_scene = assimp_py.import_file(str(resolved), flags)
        t_scene = trimesh.Scene()
        for idx, m in enumerate(ai_scene.meshes):
            verts = np.asarray(m.vertices, dtype=np.float32)
            if verts.ndim != 2 or len(verts) == 0:
                continue
            raw_idx = np.asarray(m.indices, dtype=np.uint32).reshape(-1, 3)
            if len(raw_idx) == 0:
                continue
            normals = np.asarray(m.normals, dtype=np.float32) if m.normals else None
            if normals is not None and len(normals) != len(verts):
                normals = None
            mesh = trimesh.Trimesh(
                vertices=verts,
                faces=raw_idx,
                vertex_normals=normals,
                process=False,
            )
            node_name = (m.name or f"mesh_{idx}").strip() or f"mesh_{idx}"
            t_scene.add_geometry(mesh, node_name=f"{node_name}_{idx}")

        if len(t_scene.geometry) == 0:
            return {"ok": False, "error": "FBX 내 유효한 삼각형 메시가 없습니다."}

        glb_bytes = t_scene.export(file_type="glb")
        cached_glb.write_bytes(glb_bytes)
        return {"ok": True, "glb_path": str(cached_glb), "cached": False}
    except Exception as exc:
        return {"ok": False, "error": f"Assimp FBX → GLB 변환 실패: {exc}"}
