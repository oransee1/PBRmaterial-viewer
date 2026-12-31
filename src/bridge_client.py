"""Bridge client wrapping pbr_viewer.blender_bridge for PyQt6 desktop integration."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pbr_viewer.blender_bridge import (
    build_blender_object_import_script,
    import_object_to_blender as _import_object_to_blender,
    send_to_blender_mcp,
)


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
    """Forward 3D object import to BlenderMCP (127.0.0.1:9877) with [WARN] + bpy fallback."""
    return _import_object_to_blender(
        file_path=file_path,
        ext=ext,
        collection_name=collection_name,
        place_at_cursor=place_at_cursor,
        scale_mode=scale_mode,
        deduplicate_materials=deduplicate_materials,
        skip_glass_normal_fix=skip_glass_normal_fix,
        offset_xyz=offset_xyz,
        host=host,
        port=port,
        timeout=timeout,
    )


__all__ = [
    "build_blender_object_import_script",
    "import_object_to_blender",
    "send_to_blender_mcp",
]
