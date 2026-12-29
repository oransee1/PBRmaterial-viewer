"""Headless Blender thumbnail renderer:
blender --background --python preview_material.py -- <mat_dir> <out_png> [sphere|plane|corner]
"""

import sys
from pathlib import Path

import bpy  # type: ignore

# Allow importing pbr_viewer when invoked from workspace root
WORKSPACE_ROOT = Path(__file__).resolve().parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from pbr_viewer.blender_bridge import build_blender_pbr_script
from pbr_viewer.scanner import scan_material_folder


def main() -> None:
    if "--" not in sys.argv:
        raise SystemExit("Usage: blender --background --python preview_material.py -- <mat_dir> <out_png> [mesh_type]")

    argv = sys.argv[sys.argv.index("--") + 1 :]
    if len(argv) < 2:
        raise SystemExit("Expected <mat_dir> <out_png>")

    mat_dir = Path(argv[0])
    out_png = Path(argv[1])
    mesh_type = argv[2] if len(argv) > 2 else "sphere"

    mat_set = scan_material_folder(mat_dir)
    if mat_set is None:
        raise SystemExit(f"No valid PBR maps found in: {mat_dir}")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.render.resolution_x = 512
    scene.render.resolution_y = 512
    scene.render.image_settings.file_format = "PNG"

    if mesh_type == "plane":
        bpy.ops.mesh.primitive_plane_add(size=2.2, location=(0, 0, 0))
    elif mesh_type == "corner":
        bpy.ops.mesh.primitive_plane_add(size=2.4, location=(0, 0, -0.8))
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=1.0, location=(0, 0, 0))
        bpy.ops.object.shade_smooth()

    obj = bpy.context.active_object
    bpy.context.view_layer.objects.active = obj

    script = build_blender_pbr_script(mat_set)
    exec(compile(script, "generated_pbr_script.py", "exec"), {"__name__": "__main__"})

    cam_data = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.location = (0, -3.2, 0.9)
    direction = (obj.location - cam.location).normalized()
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    light_data = bpy.data.lights.new("Key", type="AREA")
    light_data.energy = 180
    light = bpy.data.objects.new("Key", light_data)
    scene.collection.objects.link(light)
    light.location = (2.2, -2.0, 2.6)
    light.rotation_euler = (obj.location - light.location).normalized().to_track_quat("-Z", "Y").to_euler()

    out_png.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
