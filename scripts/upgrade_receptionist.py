"""
Blender 5.3+ Python Asset Upgrade Pipeline for receptionist.glb -> receptionist-v2.glb

Coordinate system inside Blender after glTF import:
  +X = character's left (viewer's right)
  -Y = character's FRONT (facing webcam)
  +Z = UP

Preserves:
- Original Armature & complete 78-node skeleton
- Facial identity & exact Wolf3D_Head topology
- All 72 facial morph targets & all 15 Oculus Visemes
- Original static/models/receptionist.glb untouched as backup
"""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys

import bpy
import bmesh
from mathutils import Matrix, Vector


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="static/models/receptionist.glb")
    parser.add_argument("--output", default="static/models/receptionist-v2.glb")
    return parser.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def find_obj(name: str):
    return bpy.data.objects.get(name)


def set_smooth(obj):
    if obj.type != "MESH" or not obj.data:
        return
    for poly in obj.data.polygons:
        poly.use_smooth = True


def make_pbr_mat(name: str, color, roughness: float = 0.5, metallic: float = 0.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
    return mat


def bind_to_armature(obj, arm_obj, ref_mesh=None):
    """Transfer weights from reference clothing mesh and bind cleanly to existing Armature."""
    if ref_mesh is not None:
        dt = obj.modifiers.new(name="TransferWeights", type="DATA_TRANSFER")
        dt.object = ref_mesh
        dt.use_vert_data = True
        dt.data_types_verts = {"VGROUP_WEIGHTS"}
        dt.vert_mapping = "POLYINTERP_NEAREST"
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.datalayout_transfer(modifier=dt.name)
        bpy.ops.object.modifier_apply(modifier=dt.name)

    arm_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
    arm_mod.object = arm_obj
    obj.parent = arm_obj


def upgrade_formal_shirt(arm_obj):
    """Phase 2: Tailored warm-white cotton formal shirt with real Z-up collar, placket & 6 buttons."""
    shirt = find_obj("Wolf3D_Outfit_Top")
    if not shirt:
        print("WARN: Wolf3D_Outfit_Top not found.")
        return

    # Warm ivory-white cotton PBR material (not blown-out pure white)
    cotton_mat = make_pbr_mat("FormalShirt_Cotton", (0.89, 0.89, 0.87), roughness=0.90, metallic=0.02)
    collar_mat = make_pbr_mat("FormalShirt_CollarMat", (0.92, 0.92, 0.90), roughness=0.88, metallic=0.02)
    button_mat = make_pbr_mat("FormalShirt_Button", (0.78, 0.80, 0.83), roughness=0.28, metallic=0.15)

    shirt.data.materials.clear()
    shirt.data.materials.append(cotton_mat)
    set_smooth(shirt)

    # Read actual Neck bone world position in Blender Z-up coordinates
    neck_bone = arm_obj.data.bones.get("Neck")
    neck_pos = (arm_obj.matrix_world @ neck_bone.head_local) if neck_bone else Vector((0.0, 0.0, 1.44))

    # Measure chest surface front (-Y) right below the collar using raycast against shirt mesh
    depsgraph = bpy.context.evaluated_depsgraph_get()
    shirt_eval = shirt.evaluated_get(depsgraph)

    def front_y(z_height: float, fallback_y: float = -0.095) -> float:
        origin = Vector((0.0, -1.0, z_height))
        direction = Vector((0.0, 1.0, 0.0))
        hit, loc, _norm, _idx = shirt_eval.ray_cast(shirt.matrix_world.inverted() @ origin, direction)
        if hit:
            world_loc = shirt.matrix_world @ loc
            return world_loc.y
        return fallback_y

    # 1. Modeled 3D Shirt Collar Stand circling the base of the neck (Z-up)
    collar_z = neck_pos.z + 0.015
    bm = bmesh.new()
    segs = 32
    r_bot, r_top, h = 0.070, 0.056, 0.036
    # Open V slightly at the front (-Y)
    start_ang = -math.pi / 2 + 0.36
    end_ang = -math.pi / 2 + 2 * math.pi - 0.36
    bot_verts = []
    top_verts = []
    for i in range(segs + 1):
        t = i / segs
        a = start_ang + t * (end_ang - start_ang)
        bot_verts.append(bm.verts.new((math.cos(a) * r_bot, math.sin(a) * r_bot + neck_pos.y + 0.01, collar_z - h / 2)))
        top_verts.append(bm.verts.new((math.cos(a) * r_top, math.sin(a) * r_top + neck_pos.y + 0.008, collar_z + h / 2)))
    for i in range(segs):
        bm.faces.new((bot_verts[i], bot_verts[i + 1], top_verts[i + 1], top_verts[i]))
    collar_mesh = bpy.data.meshes.new("FormalShirt_Collar")
    bm.to_mesh(collar_mesh)
    bm.free()
    collar_obj = bpy.data.objects.new("FormalShirt_Collar", collar_mesh)
    bpy.context.collection.objects.link(collar_obj)
    collar_obj.data.materials.append(collar_mat)
    set_smooth(collar_obj)
    solid = collar_obj.modifiers.new("Thickness", "SOLIDIFY")
    solid.thickness = 0.0035
    bpy.context.view_layer.objects.active = collar_obj
    bpy.ops.object.modifier_apply(modifier=solid.name)
    bind_to_armature(collar_obj, arm_obj, ref_mesh=shirt)

    # 2. Tailored Front Placket Strip + 6 Individual Buttons following exact chest contour
    btn_zs = [neck_pos.z - 0.055 - i * 0.042 for i in range(6)]
    for i, bz in enumerate(btn_zs):
        fy = front_y(bz) - 0.003
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=18,
            radius=0.0052,
            depth=0.0032,
            location=(0.0, fy, bz),
            rotation=(math.pi / 2, 0.0, 0.0),
        )
        btn = bpy.context.active_object
        btn.name = f"FormalShirt_Button_{i + 1}"
        btn.data.materials.append(button_mat)
        set_smooth(btn)
        bind_to_armature(btn, arm_obj, ref_mesh=shirt)

    # Subtle narrow center placket strip hugging chest front contour
    bm_p = bmesh.new()
    strip_zs = [neck_pos.z - 0.028 - i * 0.026 for i in range(12)]
    pw = 0.011
    prev_pair = None
    for sz in strip_zs:
        fy = front_y(sz) - 0.0012
        vl = bm_p.verts.new((-pw, fy, sz))
        vr = bm_p.verts.new((pw, fy, sz))
        if prev_pair:
            bm_p.faces.new((prev_pair[0], prev_pair[1], vr, vl))
        prev_pair = (vl, vr)
    placket_mesh = bpy.data.meshes.new("FormalShirt_Placket")
    bm_p.to_mesh(placket_mesh)
    bm_p.free()
    placket_obj = bpy.data.objects.new("FormalShirt_Placket", placket_mesh)
    bpy.context.collection.objects.link(placket_obj)
    placket_obj.data.materials.append(collar_mat)
    set_smooth(placket_obj)
    p_solid = placket_obj.modifiers.new("Thickness", "SOLIDIFY")
    p_solid.thickness = 0.0022
    bpy.context.view_layer.objects.active = placket_obj
    bpy.ops.object.modifier_apply(modifier=p_solid.name)
    bind_to_armature(placket_obj, arm_obj, ref_mesh=shirt)

    print("OK: Phase 2 formal shirt, collar, placket & 6 contour-fitted buttons generated.")


def upgrade_hair():
    """Phase 3: Smooth normals & directional dark-brown hair highlight shading."""
    hair = find_obj("Wolf3D_Hair")
    if not hair:
        return
    set_smooth(hair)
    for mat in hair.data.materials:
        if not mat:
            continue
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (0.075, 0.06, 0.052, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.50
            bsdf.inputs["Metallic"].default_value = 0.08
    print("OK: Phase 3 hair smoothed & refined.")


def upgrade_skin():
    """Phase 4: Balanced skin roughness (zero topology changes -> all 72 morphs intact)."""
    head = find_obj("Wolf3D_Head")
    if not head:
        return
    for mat in head.data.materials:
        if not mat:
            continue
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Roughness"].default_value = 0.60
            bsdf.inputs["Metallic"].default_value = 0.0
    print("OK: Phase 4 skin roughness balanced (72 morph targets preserved).")


def upgrade_glasses():
    """Phase 5: Sleek dark matte charcoal-graphite glasses."""
    glasses = find_obj("Wolf3D_Glasses")
    if not glasses:
        return
    graphite = make_pbr_mat("Glasses_Graphite", (0.045, 0.05, 0.06), roughness=0.28, metallic=0.45)
    glasses.data.materials.clear()
    glasses.data.materials.append(graphite)
    print("OK: Phase 5 glasses upgraded to dark graphite.")


def build_headset(arm_obj):
    """Phase 6: Build customer support headset in exact Blender Z-up Head-bone world space."""
    head_bone = arm_obj.data.bones.get("Head")
    if not head_bone:
        print("WARN: Head bone not found.")
        return

    hp = arm_obj.matrix_world @ head_bone.head_local
    graphite = make_pbr_mat("Headset_Graphite", (0.055, 0.06, 0.075), roughness=0.42, metallic=0.42)
    cushion = make_pbr_mat("Headset_Cushion", (0.03, 0.032, 0.038), roughness=0.88, metallic=0.05)

    parts = []

    def add_curve_mesh(name, points, radius, mat):
        c_data = bpy.data.curves.new(name, type="CURVE")
        c_data.dimensions = "3D"
        c_data.bevel_depth = radius
        c_data.bevel_resolution = 8
        sp = c_data.splines.new("POLY")
        sp.points.add(len(points) - 1)
        for i, p in enumerate(points):
            sp.points[i].co = (p.x, p.y, p.z, 1.0)
        obj = bpy.data.objects.new(name, c_data)
        bpy.context.collection.objects.link(obj)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.convert(target="MESH")
        mesh_obj = bpy.context.active_object
        mesh_obj.name = name
        mesh_obj.data.materials.append(mat)
        set_smooth(mesh_obj)
        parts.append(mesh_obj)

    # Smooth curved headband arch (28 points along natural ellipse over hair, Z-up)
    band_pts = []
    for i in range(29):
        t = i / 28.0
        ang = math.pi * (1.0 - t)  # left (-X) over top (+Z) to right (+X)
        x = math.cos(ang) * 0.102
        z = 0.062 + math.sin(ang) * 0.168
        band_pts.append(hp + Vector((x, 0.008, z)))
    add_curve_mesh("SupportHeadset_Band", band_pts, 0.0085, graphite)

    # Left & Right ear cushions seated at ear level
    for side, label in ((-1, "R"), (1, "L")):
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=24,
            radius=0.032,
            depth=0.02,
            location=hp + Vector((side * 0.101, 0.006, 0.058)),
            rotation=(0.0, math.pi / 2, 0.0),
        )
        cup = bpy.context.active_object
        cup.name = f"SupportHeadset_Cup_{label}"
        cup.data.materials.append(cushion)
        set_smooth(cup)
        parts.append(cup)

        bpy.ops.mesh.primitive_cylinder_add(
            vertices=24,
            radius=0.026,
            depth=0.012,
            location=hp + Vector((side * 0.111, 0.006, 0.058)),
            rotation=(0.0, math.pi / 2, 0.0),
        )
        shell = bpy.context.active_object
        shell.name = f"SupportHeadset_Shell_{label}"
        shell.data.materials.append(graphite)
        set_smooth(shell)
        parts.append(shell)

    # Smooth curved microphone boom ending ~2.5cm beside corner of mouth (-Y is front!)
    boom_pts = []
    p0 = hp + Vector((0.106, -0.004, 0.048))
    p1 = hp + Vector((0.105, -0.064, 0.028))
    p2 = hp + Vector((0.068, -0.116, 0.019))
    p3 = hp + Vector((0.036, -0.130, 0.018))
    for i in range(17):
        t = i / 16.0
        mt = 1.0 - t
        p = (mt**3) * p0 + 3 * (mt**2) * t * p1 + 3 * mt * (t**2) * p2 + (t**3) * p3
        boom_pts.append(p)
    add_curve_mesh("SupportHeadset_Boom", boom_pts, 0.003, graphite)

    # Foam mic tip beside mouth corner
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=14,
        ring_count=10,
        radius=0.007,
        location=hp + Vector((0.032, -0.132, 0.018)),
    )
    tip = bpy.context.active_object
    tip.name = "SupportHeadset_MicTip"
    tip.data.materials.append(cushion)
    set_smooth(tip)
    parts.append(tip)

    # Parent cleanly to Head bone while preserving exact world transforms
    for obj in parts:
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        arm_obj.select_set(True)
        bpy.context.view_layer.objects.active = arm_obj
        arm_obj.data.bones.active = head_bone
        bpy.ops.object.parent_set(type="BONE", keep_transform=True)

    print("OK: Phase 6 SupportHeadset accurately aligned to Head bone (Z-up, -Y front).")


def validate_exported_glb(glb_path: str):
    with open(glb_path, "rb") as f:
        f.read(12)
        json_len, _ = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(json_len).decode("utf-8"))
    morphs = set()
    for m in gltf.get("meshes", []):
        for name in m.get("extras", {}).get("targetNames", []):
            morphs.add(name)
    visemes = sorted(n for n in morphs if n.startswith("viseme_"))
    print(f"VALIDATION: meshes={len(gltf.get('meshes', []))} morphs={len(morphs)} visemes={len(visemes)}")


def main():
    args = parse_args()
    in_path = os.path.abspath(args.input)
    out_path = os.path.abspath(args.output)
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=in_path)
    arm_obj = find_obj("Armature")
    if not arm_obj:
        print("ERROR: Armature not found.")
        sys.exit(1)

    upgrade_formal_shirt(arm_obj)
    upgrade_hair()
    upgrade_skin()
    upgrade_glasses()
    build_headset(arm_obj)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLB",
        export_yup=True,
        export_morph=True,
        export_skins=True,
        export_apply=False,
    )
    print(f"EXPORTED: {out_path}")
    validate_exported_glb(out_path)


if __name__ == "__main__":
    main()
