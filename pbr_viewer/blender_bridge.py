"""Blender PBR node-graph script generator and MCP socket bridge (127.0.0.1:9877)."""

from __future__ import annotations

import json
import socket
from typing import Any, Dict

from .scanner import PROTECTED_MATERIALS, PBRMaterialSet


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
