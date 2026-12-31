"""Step 5 (LookDev) -> Step 6 (Cycles + OpenImageDenoise Bake) -> modelHouse.glb export pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .blender_bridge import send_to_blender_mcp

FLAGGED_WINDOW_SLOTS = (
    "Mesh81 Win_Living_Leaf",
    "Mesh87 Win_Living_Leaf1",
    "Mesh89 Win_Living_Leaf2",
    "Mesh90 Win_Living_Frame",
)

FRONTCOLOR_SPLITS = (
    "FrontColor_Floor",
    "FrontColor_Ceiling",
    "FrontColor_Frame_Leaf",
    "FrontColor_Railing",
)


def build_step5_lookdev_script(
    step4_blend: str = "step4_uv.blend",
    step5_blend: str = "step5_lookdev.blend",
) -> str:
    """Generate a bpy script that validates locks, flags misclassified slots, and saves step5_lookdev.blend."""
    return f'''import json
from pathlib import Path
import bpy

STEP4_BLEND = {str(step4_blend)!r}
STEP5_BLEND = {str(step5_blend)!r}
FLAGGED_SLOTS = {list(FLAGGED_WINDOW_SLOTS)!r}
REQUIRED_LIGHTS = ("천정조명", "천정조명_01")


def _check_glass(report):
    glass_mat = bpy.data.materials.get("Translucent_Glass_Blue")
    if glass_mat is None:
        report["warnings"].append("Translucent_Glass_Blue 머티리얼 미발견")
        return
    roughness_ok = False
    if glass_mat.use_nodes and glass_mat.node_tree:
        for node in glass_mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                val = float(node.inputs["Roughness"].default_value)
                roughness_ok = val <= 0.03
                report["glass_roughness"] = val
            if "MCP_GLASS_SHADOW_CLEAN" in node.name or "MCP_GLASS_SHADOW_CLEAN" in node.label:
                report["glass_shadow_clean"] = True
    report["glass_roughness_ok"] = roughness_ok
    report["skip_glass"] = True


def _check_lighting_and_world(report):
    rig = bpy.data.collections.get("Lighting_Rig")
    report["lighting_rig_present"] = rig is not None
    found_lights = [name for name in REQUIRED_LIGHTS if bpy.data.objects.get(name) is not None]
    report["lighting_objects"] = found_lights

    scene = bpy.context.scene
    report["unit_system"] = scene.unit_settings.system
    report["scale_length"] = float(scene.unit_settings.scale_length)
    report["exposure"] = float(scene.view_settings.exposure)

    world = scene.world
    strength = None
    if world and world.use_nodes and world.node_tree:
        for node in world.node_tree.nodes:
            if node.type == "BACKGROUND":
                strength = float(node.inputs["Strength"].default_value)
                break
    report["world_strength"] = strength


def _check_flagged_window_slots(report):
    flagged = []
    for obj_name in FLAGGED_SLOTS:
        obj = bpy.data.objects.get(obj_name)
        if obj is None or obj.type != "MESH" or not obj.data:
            continue
        mat_names = [m.name for m in obj.data.materials if m is not None]
        if "FrontColor_Floor" in mat_names:
            flagged.append({{
                "object": obj_name,
                "current_material": "FrontColor_Floor",
                "suggested_material": "FrontColor_Frame_Leaf",
                "auto_changed": False,
            }})
    report["flagged_window_slots"] = flagged


def run():
    if Path(STEP4_BLEND).is_file():
        bpy.ops.wm.open_mainfile(filepath=STEP4_BLEND)

    report = {{
        "step": "step5_lookdev",
        "glass_shadow_clean": False,
        "warnings": [],
    }}
    _check_glass(report)
    _check_lighting_and_world(report)
    _check_flagged_window_slots(report)

    bpy.ops.wm.save_as_mainfile(filepath=str(Path(STEP5_BLEND).resolve()))
    report["saved_path"] = str(Path(STEP5_BLEND).resolve())
    print("__STEP5_REPORT__:" + json.dumps(report, ensure_ascii=False))
    return report


run()
'''


def build_step6_bake_script(
    step5_blend: str = "step5_lookdev.blend",
    step6_blend: str = "step6_baked.blend",
    bake_size: int = 2048,
    bake_margin: int = 16,
    samples: int = 128,
) -> str:
    """Generate a bpy script that runs Cycles + OpenImageDenoise baking and saves step6_baked.blend."""
    return f'''import json
from pathlib import Path
import bpy

STEP5_BLEND = {str(step5_blend)!r}
STEP6_BLEND = {str(step6_blend)!r}
BAKE_SIZE = {int(bake_size)}
BAKE_MARGIN = {int(bake_margin)}
SAMPLES = {int(samples)}
EXCLUDED_COLLECTIONS = {{"Imported_Assets"}}
PROTECTED_GLASS = {{"Translucent_Glass_Blue"}}


def _is_excluded(obj) -> bool:
    for col in obj.users_collection:
        if col.name in EXCLUDED_COLLECTIONS:
            return True
    if obj.type == "MESH" and obj.data:
        for mat in obj.data.materials:
            if mat and mat.name in PROTECTED_GLASS:
                return True
    return False


def run():
    if Path(STEP5_BLEND).is_file():
        bpy.ops.wm.open_mainfile(filepath=STEP5_BLEND)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    scene.render.bake.margin = BAKE_MARGIN
    scene.render.bake.use_clear = True

    baked_objects = []
    for obj in list(bpy.data.objects):
        if obj.type != "MESH" or _is_excluded(obj):
            continue
        if not obj.data.uv_layers:
            continue

        img_name = f"{{obj.name}}_Bake_OIDN"
        bake_img = bpy.data.images.get(img_name) or bpy.data.images.new(
            img_name, width=BAKE_SIZE, height=BAKE_SIZE, alpha=False
        )

        # Ensure a non-destructive target Image Texture node is active for baking
        for mat in obj.data.materials:
            if mat and mat.use_nodes and mat.node_tree:
                tex_node = mat.node_tree.nodes.get("MCP_Bake_Target")
                if tex_node is None:
                    tex_node = mat.node_tree.nodes.new("ShaderNodeTexImage")
                    tex_node.name = "MCP_Bake_Target"
                    tex_node.location = (-700, -500)
                tex_node.image = bake_img
                mat.node_tree.nodes.active = tex_node

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.bake(type="COMBINED")
        baked_objects.append(obj.name)

    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(STEP6_BLEND).resolve()))

    report = {{
        "step": "step6_baked",
        "engine": scene.render.engine,
        "denoiser": scene.cycles.denoiser,
        "denoising_input_passes": scene.cycles.denoising_input_passes,
        "bake_size": BAKE_SIZE,
        "bake_margin": BAKE_MARGIN,
        "baked_count": len(baked_objects),
        "baked_objects": baked_objects,
        "saved_path": str(Path(STEP6_BLEND).resolve()),
    }}
    print("__STEP6_REPORT__:" + json.dumps(report, ensure_ascii=False))
    return report


run()
'''


def build_export_glb_script(
    source_blend: str = "step6_baked.blend",
    glb_path: str = "modelHouse.glb",
) -> str:
    """Generate a bpy script that exports architectural meshes + Imported_Assets to modelHouse.glb."""
    return f'''import json
from pathlib import Path
import bpy

SOURCE_BLEND = {str(source_blend)!r}
GLB_PATH = {str(glb_path)!r}


def run():
    if Path(SOURCE_BLEND).is_file():
        bpy.ops.wm.open_mainfile(filepath=SOURCE_BLEND)

    bpy.ops.object.select_all(action="DESELECT")
    exported_names = []
    for obj in bpy.data.objects:
        if obj.type in {{"MESH", "EMPTY"}} and not obj.hide_viewport:
            obj.select_set(True)
            exported_names.append(obj.name)

    out_file = Path(GLB_PATH).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_file),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_yup=True,
    )

    report = {{
        "step": "export_glb",
        "glb_path": str(out_file),
        "file_size": out_file.stat().st_size if out_file.is_file() else 0,
        "exported_count": len(exported_names),
        "scale_length": float(bpy.context.scene.unit_settings.scale_length),
    }}
    print("__GLB_REPORT__:" + json.dumps(report, ensure_ascii=False))
    return report


run()
'''


def send_pipeline_step_to_blender(
    script: str,
    host: str = "127.0.0.1",
    port: int = 9877,
    timeout: float = 120.0,
) -> Dict[str, Any]:
    """Execute a lookdev/bake/export bpy script on the running BlenderMCP server."""
    return send_to_blender_mcp(script, host=host, port=port, timeout=timeout)
