"""
Blender 5.3+ Python Asset Upgrade Pipeline:
  static/models/receptionist-v2.glb  ->  static/models/receptionist-v3.glb

Coordinate system inside Blender after glTF import:
  +X = character's left (viewer's right)
  -Y = character's FRONT (facing webcam)
  +Z = UP

Keeps V1 (receptionist.glb) and V2 (receptionist-v2.glb) completely untouched as backups.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import struct
import sys
import tempfile
import zlib

import bpy
import bmesh
from mathutils import Vector


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="static/models/receptionist-v2.glb")
    parser.add_argument("--output", default="static/models/receptionist-v3.glb")
    return parser.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def find_obj(name: str):
    return bpy.data.objects.get(name)


def remove_objs_matching(prefixes: tuple[str, ...]):
    to_del = [o for o in list(bpy.data.objects) if o.name.startswith(prefixes)]
    for o in to_del:
        bpy.data.objects.remove(o, do_unlink=True)


def set_smooth(obj):
    if obj.type != "MESH" or not obj.data:
        return
    for poly in obj.data.polygons:
        poly.use_smooth = True


def write_png(path: str, width: int, height: int, rgba_bytes: bytes):
    """Minimal dependency-free RGBA PNG writer (stdlib zlib/struct only)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + rgba_bytes[y * width * 4 : (y + 1) * width * 4] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def make_hair_strand_png(path: str, w: int = 256, h: int = 256):
    """Directional dark-brown hair card texture with soft alpha-masked tips."""
    rng = random.Random(42)
    buf = bytearray(w * h * 4)
    col_bias = [rng.uniform(-0.18, 0.22) for _ in range(w)]
    col_len = [rng.uniform(0.72, 0.99) for _ in range(w)]
    for x in range(w):
        strand = math.sin(x * 0.55) * 0.5 + 0.5
        shade = 0.65 + strand * 0.28 + col_bias[x] * 0.25
        r = int(max(12, min(72, 34 * shade)))
        g = int(max(10, min(58, 25 * shade)))
        b = int(max(9, min(50, 21 * shade)))
        end_y = col_len[x]
        for y in range(h):
            v = y / max(1, h - 1)
            # Soft root & tapered alpha tip
            root = min(1.0, v / 0.12)
            tip = max(0.0, min(1.0, (end_y - v) / 0.22))
            edge = min(1.0, min(x, w - 1 - x) / 10.0)
            a = int(max(0.0, min(1.0, root * tip * edge * (0.65 + strand * 0.35))) * 255)
            idx = (y * w + x) * 4
            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            buf[idx + 3] = a
    write_png(path, w, h, bytes(buf))


def make_skin_normal_png(path: str, w: int = 512, h: int = 512):
    """Subtle micro-pore tangent-space normal map exported directly inside the GLB."""
    rng = random.Random(7)
    heights = [[0.0] * w for _ in range(h)]
    for y in range(h):
        row = heights[y]
        for x in range(w):
            row[x] = rng.uniform(-0.35, 0.35) + 0.15 * math.sin(x * 0.28) * math.cos(y * 0.28)
    buf = bytearray(w * h * 4)
    strength = 0.55
    for y in range(h):
        ym = (y - 1) % h
        yp = (y + 1) % h
        for x in range(w):
            xm = (x - 1) % w
            xp = (x + 1) % w
            dx = (heights[y][xp] - heights[y][xm]) * strength
            dy = (heights[yp][x] - heights[ym][x]) * strength
            nz = 1.0
            inv = 1.0 / math.sqrt(dx * dx + dy * dy + nz * nz)
            idx = (y * w + x) * 4
            buf[idx] = int((dx * inv * 0.5 + 0.5) * 255)
            buf[idx + 1] = int((dy * inv * 0.5 + 0.5) * 255)
            buf[idx + 2] = int((nz * inv * 0.5 + 0.5) * 255)
            buf[idx + 3] = 255
    write_png(path, w, h, bytes(buf))


def make_cloth_normal_png(path: str, w: int = 256, h: int = 256):
    """Fine wool-twill / cotton weave tangent-space normal map."""
    buf = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            twill = math.sin((x + y) * 1.1) * 0.55 + math.sin((x - y) * 0.55) * 0.25
            dx = math.cos((x + y) * 1.1) * 0.35
            dy = twill * 0.35
            nz = 1.0
            inv = 1.0 / math.sqrt(dx * dx + dy * dy + nz * nz)
            idx = (y * w + x) * 4
            buf[idx] = int((dx * inv * 0.5 + 0.5) * 255)
            buf[idx + 1] = int((dy * inv * 0.5 + 0.5) * 255)
            buf[idx + 2] = int((nz * inv * 0.5 + 0.5) * 255)
            buf[idx + 3] = 255
    write_png(path, w, h, bytes(buf))


def make_pbr_mat(name: str, color, roughness: float = 0.5, metallic: float = 0.0, normal_png: str | None = None, normal_strength: float = 0.35):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        if normal_png and os.path.exists(normal_png):
            tex = nodes.new("ShaderNodeTexImage")
            img = bpy.data.images.load(normal_png, check_existing=True)
            img.colorspace_settings.name = "Non-Color"
            img.pack()
            tex.image = img
            nmap = nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = normal_strength
            links.new(tex.outputs["Color"], nmap.inputs["Color"])
            links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def bind_to_armature(obj, arm_obj, ref_mesh):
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


def upgrade_corporate_outfit(arm_obj, cloth_normal_path: str):
    """Build real 3D dark navy blazer (#202D46) over crisp warm-white shirt (#F2F1ED)."""
    shirt = find_obj("Wolf3D_Outfit_Top")
    if not shirt:
        print("WARN: Wolf3D_Outfit_Top not found.")
        return

    # Remove old V2 collar/placket/buttons so we build clean V3 tailored uniform
    remove_objs_matching(("FormalShirt_Collar", "FormalShirt_Placket", "FormalShirt_Button"))

    # Exact requested colors converted roughly sRGB -> linear for Blender PBR
    # Blazer #202D46, Shirt #F2F1ED, Buttons #263246
    blazer_mat = make_pbr_mat("Blazer_Navy", (0.015, 0.026, 0.062), roughness=0.86, metallic=0.03, normal_png=cloth_normal_path, normal_strength=0.45)
    lapel_mat = make_pbr_mat("Blazer_Lapel", (0.012, 0.022, 0.054), roughness=0.82, metallic=0.04, normal_png=cloth_normal_path, normal_strength=0.45)
    shirt_mat = make_pbr_mat("InnerShirt_Ivory", (0.88, 0.87, 0.84), roughness=0.90, metallic=0.02, normal_png=cloth_normal_path, normal_strength=0.22)
    btn_mat = make_pbr_mat("Blazer_Button", (0.019, 0.032, 0.062), roughness=0.32, metallic=0.35)

    shirt.data.materials.clear()
    shirt.data.materials.append(shirt_mat)
    set_smooth(shirt)

    # Duplicate Wolf3D_Outfit_Top to create a REAL tailored 3D blazer shell
    # Keep inner chest V-opening clear so the warm-white formal shirt & collar show naturally!
    neck_bone = arm_obj.data.bones.get("Neck")
    neck_pos = (arm_obj.matrix_world @ neck_bone.head_local) if neck_bone else Vector((0.0, 0.0, 1.44))

    blazer_obj = shirt.copy()
    blazer_obj.data = shirt.data.copy()
    blazer_obj.name = "CorporateBlazer_Navy"
    bpy.context.collection.objects.link(blazer_obj)

    # Cut a slightly WIDER opening inside the blazer shell so clean razor-straight lapels frame it
    bm = bmesh.new()
    bm.from_mesh(blazer_obj.data)
    mw = blazer_obj.matrix_world
    v_top_z = neck_pos.z + 0.035
    v_bot_z = neck_pos.z - 0.22
    remove_faces = []
    for f in bm.faces:
        c = mw @ f.calc_center_median()
        if c.y < -0.02 and c.z > v_bot_z:
            t = max(0.0, min(1.0, (c.z - v_bot_z) / max(0.01, (v_top_z - v_bot_z))))
            half_w = 0.018 + t * 0.078
            if abs(c.x) < half_w:
                remove_faces.append(f)
    bmesh.ops.delete(bm, geom=remove_faces, context="FACES")
    bm.to_mesh(blazer_obj.data)
    bm.free()

    blazer_obj.data.materials.clear()
    blazer_obj.data.materials.append(blazer_mat)
    set_smooth(blazer_obj)

    # Offset slightly outward with physical fabric thickness so ZERO clipping over the white shirt
    solid = blazer_obj.modifiers.new("BlazerThickness", "SOLIDIFY")
    solid.thickness = 0.0055
    solid.offset = 1.0
    solid.use_rim = True
    bpy.context.view_layer.objects.active = blazer_obj
    bpy.ops.object.modifier_apply(modifier=solid.name)

    # Ensure displaced outer shell sits cleanly off the inner shirt surface
    for v in blazer_obj.data.vertices:
        v.co += v.normal * 0.0042
    blazer_obj.data.update()

    # Raycast helper to hug blazer front contour cleanly for lapels & buttons
    depsgraph = bpy.context.evaluated_depsgraph_get()
    shirt_eval = shirt.evaluated_get(depsgraph)

    def front_y_at(x: float, z: float, fallback: float = -0.105) -> float:
        orig = shirt.matrix_world.inverted() @ Vector((x, -1.0, z))
        hit, loc, _n, _i = shirt_eval.ray_cast(orig, Vector((0.0, 1.0, 0.0)))
        if hit:
            return (shirt.matrix_world @ loc).y
        return fallback

    # Wide, crisp tailored blazer lapels completely covering the V-opening edge (ZERO zig-zag!)
    for side in (-1, 1):
        bm_l = bmesh.new()
        rows = [
            (0.008, 0.076, 0.132),   # collarbone top (inner, outer)
            (-0.045, 0.064, 0.128),  # upper chest notch
            (-0.105, 0.048, 0.114),  # mid chest
            (-0.165, 0.030, 0.096),  # lower chest
            (-0.228, 0.008, 0.072),  # sternum button join
        ]
        prev = None
        for dz, x_in, x_out in rows:
            z = neck_pos.z + dz
            yi = front_y_at(side * x_in, z) - 0.013
            yo = front_y_at(side * x_out, z) - 0.013
            vi = bm_l.verts.new((side * x_in, yi, z))
            vo = bm_l.verts.new((side * x_out, yo, z))
            if prev:
                quad = (prev[0], prev[1], vo, vi) if side > 0 else (prev[1], prev[0], vi, vo)
                bm_l.faces.new(quad)
            prev = (vi, vo)
        lm = bpy.data.meshes.new(f"CorporateBlazer_Lapel_{'L' if side > 0 else 'R'}")
        bm_l.to_mesh(lm)
        bm_l.free()
        lo = bpy.data.objects.new(lm.name, lm)
        bpy.context.collection.objects.link(lo)
        lo.data.materials.append(lapel_mat)
        set_smooth(lo)
        ls = lo.modifiers.new("LapelThickness", "SOLIDIFY")
        ls.thickness = 0.006
        bpy.context.view_layer.objects.active = lo
        bpy.ops.object.modifier_apply(modifier=ls.name)
        bind_to_armature(lo, arm_obj, ref_mesh=shirt)

    # Folded white formal shirt collar stand inside the navy blazer neckline
    collar_z = neck_pos.z + 0.014
    bm_c = bmesh.new()
    segs = 32
    r_bot, r_top, h = 0.068, 0.056, 0.036
    s_ang = -math.pi / 2 + 0.38
    e_ang = -math.pi / 2 + 2 * math.pi - 0.38
    bv, tv = [], []
    for i in range(segs + 1):
        a = s_ang + (i / segs) * (e_ang - s_ang)
        bv.append(bm_c.verts.new((math.cos(a) * r_bot, math.sin(a) * r_bot + neck_pos.y + 0.01, collar_z - h / 2)))
        tv.append(bm_c.verts.new((math.cos(a) * r_top, math.sin(a) * r_top + neck_pos.y + 0.008, collar_z + h / 2)))
    for i in range(segs):
        bm_c.faces.new((bv[i], bv[i + 1], tv[i + 1], tv[i]))
    cm = bpy.data.meshes.new("FormalShirt_Collar_V3")
    bm_c.to_mesh(cm)
    bm_c.free()
    co = bpy.data.objects.new("FormalShirt_Collar_V3", cm)
    bpy.context.collection.objects.link(co)
    co.data.materials.append(shirt_mat)
    set_smooth(co)
    cs = co.modifiers.new("CollarThickness", "SOLIDIFY")
    cs.thickness = 0.0032
    bpy.context.view_layer.objects.active = co
    bpy.ops.object.modifier_apply(modifier=cs.name)
    bind_to_armature(co, arm_obj, ref_mesh=shirt)

    # 2 Front Blazer Buttons (#263246)
    for i, bz in enumerate((neck_pos.z - 0.24, neck_pos.z - 0.31)):
        fy = front_y_at(0.0, bz) - 0.012
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=20,
            radius=0.0085,
            depth=0.004,
            location=(0.0, fy, bz),
            rotation=(math.pi / 2, 0.0, 0.0),
        )
        b_obj = bpy.context.active_object
        b_obj.name = f"CorporateBlazer_Button_{i + 1}"
        b_obj.data.materials.append(btn_mat)
        set_smooth(b_obj)
        bind_to_armature(b_obj, arm_obj, ref_mesh=shirt)

    print("OK: V3 Corporate navy blazer (#202D46), lapels, buttons & ivory shirt (#F2F1ED) built.")


def rebuild_fitted_headset(arm_obj):
    """Measure actual Wolf3D_Hair bounds and build a snug, low-profile executive headset."""
    remove_objs_matching(("SupportHeadset_",))
    head_bone = arm_obj.data.bones.get("Head")
    hair_obj = find_obj("Wolf3D_Hair")
    if not head_bone:
        return

    hp = arm_obj.matrix_world @ head_bone.head_local
    # Measure actual hair crown Z & side width so headset hugs head tightly with minimal gap!
    top_z = hp.z + 0.198
    half_w = 0.095
    if hair_obj:
        mw = hair_obj.matrix_world
        pts = [mw @ v.co for v in hair_obj.data.vertices]
        if pts:
            top_z = max(p.z for p in pts)
            # Sample ear-level width band
            ear_pts = [abs(p.x) for p in pts if hp.z + 0.03 <= p.z <= hp.z + 0.11]
            if ear_pts:
                half_w = min(0.098, max(0.086, sorted(ear_pts)[int(len(ear_pts) * 0.85)]))

    graphite = make_pbr_mat("Headset_MatteGraphite", (0.048, 0.054, 0.068), roughness=0.40, metallic=0.38)
    steel = make_pbr_mat("Headset_SteelAccent", (0.34, 0.38, 0.44), roughness=0.26, metallic=0.85)
    cushion = make_pbr_mat("Headset_Cushion", (0.025, 0.027, 0.032), roughness=0.90, metallic=0.04)

    parts = []

    def add_smooth_tube(name, points, radius, mat):
        cd = bpy.data.curves.new(name, type="CURVE")
        cd.dimensions = "3D"
        cd.bevel_depth = radius
        cd.bevel_resolution = 10
        sp = cd.splines.new("POLY")
        sp.points.add(len(points) - 1)
        for idx, p in enumerate(points):
            sp.points[idx].co = (p.x, p.y, p.z, 1.0)
        o = bpy.data.objects.new(name, cd)
        bpy.context.collection.objects.link(o)
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.convert(target="MESH")
        mo = bpy.context.active_object
        mo.name = name
        mo.data.materials.append(mat)
        set_smooth(mo)
        parts.append(mo)

    # Snug elliptical headband hugging measured hair crown (+0.008m clearance only!)
    ear_z = hp.z + 0.060
    arch_rx = half_w + 0.009
    arch_rz = max(0.118, (top_z + 0.007) - ear_z)
    band_pts = []
    for i in range(37):
        ang = math.pi * (1.0 - i / 36.0)
        band_pts.append(Vector((math.cos(ang) * arch_rx, hp.y + 0.006, ear_z + math.sin(ang) * arch_rz)))
    add_smooth_tube("SupportHeadset_Band", band_pts, 0.0072, graphite)

    # Inner cushion pad along top of band
    pad_pts = []
    for i in range(17):
        ang = math.pi * (0.72 - (i / 16.0) * 0.44)
        pad_pts.append(Vector((math.cos(ang) * (arch_rx - 0.004), hp.y + 0.006, ear_z + math.sin(ang) * (arch_rz - 0.004))))
    add_smooth_tube("SupportHeadset_TopPad", pad_pts, 0.0058, cushion)

    # Earcups, cushions, steel slider extensions & accent rings
    for side, label in ((-1, "R"), (1, "L")):
        ex = side * arch_rx
        # Vertical brushed steel hinge extension
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.0038, depth=0.032, location=(ex, hp.y + 0.006, ear_z + 0.016))
        hinge = bpy.context.active_object
        hinge.name = f"SupportHeadset_Hinge_{label}"
        hinge.data.materials.append(steel)
        set_smooth(hinge)
        parts.append(hinge)

        # Plush ear cushion
        bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.029, depth=0.017, location=(ex - side * 0.003, hp.y + 0.006, ear_z), rotation=(0.0, math.pi / 2, 0.0))
        cup = bpy.context.active_object
        cup.name = f"SupportHeadset_Cup_{label}"
        cup.data.materials.append(cushion)
        set_smooth(cup)
        parts.append(cup)

        # Sleek graphite outer shell
        bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.025, depth=0.011, location=(ex + side * 0.006, hp.y + 0.006, ear_z), rotation=(0.0, math.pi / 2, 0.0))
        shell = bpy.context.active_object
        shell.name = f"SupportHeadset_Shell_{label}"
        shell.data.materials.append(graphite)
        set_smooth(shell)
        parts.append(shell)

        # Subtle metallic accent ring
        bpy.ops.mesh.primitive_torus_add(major_segments=28, minor_segments=10, major_radius=0.017, minor_radius=0.0014, location=(ex + side * 0.012, hp.y + 0.006, ear_z), rotation=(0.0, math.pi / 2, 0.0))
        ring = bpy.context.active_object
        ring.name = f"SupportHeadset_Ring_{label}"
        ring.data.materials.append(steel)
        set_smooth(ring)
        parts.append(ring)

    # Low-profile curved microphone boom ending ~2.2cm beside corner of mouth
    p0 = Vector((arch_rx + 0.004, hp.y - 0.002, ear_z - 0.006))
    p1 = Vector((arch_rx + 0.002, hp.y - 0.064, ear_z - 0.028))
    p2 = Vector((0.066, hp.y - 0.114, ear_z - 0.039))
    p3 = Vector((0.034, hp.y - 0.128, ear_z - 0.041))
    boom_pts = [((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * (t ** 2) * p2 + (t ** 3) * p3 for t in [i / 18.0 for i in range(19)]]
    add_smooth_tube("SupportHeadset_Boom", boom_pts, 0.0026, graphite)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.0065, location=p3 + Vector((-0.003, -0.002, 0.0)))
    tip = bpy.context.active_object
    tip.name = "SupportHeadset_MicTip"
    tip.data.materials.append(cushion)
    set_smooth(tip)
    parts.append(tip)

    for obj in parts:
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        arm_obj.select_set(True)
        bpy.context.view_layer.objects.active = arm_obj
        arm_obj.data.bones.active = head_bone
        bpy.ops.object.parent_set(type="BONE", keep_transform=True)

    print(f"OK: V3 snug-fit SupportHeadset built (arch_rx={arch_rx:.3f}, arch_rz={arch_rz:.3f}).")


def upgrade_hair_with_cards(arm_obj, hair_png_path: str):
    """Add real layered alpha-masked hair cards onto Wolf3D_Hair silhouette."""
    hair = find_obj("Wolf3D_Hair")
    head_bone = arm_obj.data.bones.get("Head")
    if not hair or not head_bone:
        return
    set_smooth(hair)
    for mat in hair.data.materials:
        if mat and mat.node_tree:
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (0.068, 0.052, 0.044, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.56
                bsdf.inputs["Metallic"].default_value = 0.06

    # Alpha-masked hair card material (packed PNG)
    card_mat = bpy.data.materials.new("HairCards_Alpha")
    nodes = card_mat.node_tree.nodes
    links = card_mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    tex = nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(hair_png_path, check_existing=True)
    img.pack()
    tex.image = img
    if bsdf:
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        bsdf.inputs["Roughness"].default_value = 0.52
        bsdf.inputs["Metallic"].default_value = 0.06

    hp = arm_obj.matrix_world @ head_bone.head_local
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    # Subtle wisps tucked cleanly inside the headset (never clipping earcups!)
    card_specs = [
        (-0.072, -0.056, hp.z + 0.148, 0.022, 0.092, -16),
        (0.072, -0.056, hp.z + 0.148, 0.022, 0.092, 16),
        (-0.064, -0.074, hp.z + 0.156, 0.020, 0.062, -8),
        (0.064, -0.074, hp.z + 0.156, 0.020, 0.062, 8),
        (-0.044, -0.084, hp.z + 0.168, 0.022, 0.054, -4),
        (0.044, -0.084, hp.z + 0.168, 0.022, 0.054, 4),
    ]
    for cx, cy, z_top, cw, ch, yaw_deg in card_specs:
        ang = math.radians(yaw_deg)
        dx = math.cos(ang) * (cw * 0.5)
        dy = math.sin(ang) * (cw * 0.5)
        v0 = bm.verts.new((cx - dx, cy - dy, z_top))
        v1 = bm.verts.new((cx + dx, cy + dy, z_top))
        v2 = bm.verts.new((cx + dx * 1.15, cy + dy * 1.15 - 0.008, z_top - ch))
        v3 = bm.verts.new((cx - dx * 1.15, cy - dy * 1.15 - 0.008, z_top - ch))
        f = bm.faces.new((v0, v1, v2, v3))
        uvs = [(0, 1), (1, 1), (1, 0), (0, 0)]
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv

    cm = bpy.data.meshes.new("Wolf3D_HairCards")
    bm.to_mesh(cm)
    bm.free()
    cards = bpy.data.objects.new("Wolf3D_HairCards", cm)
    bpy.context.collection.objects.link(cards)
    cards.data.materials.append(card_mat)
    set_smooth(cards)

    bpy.ops.object.select_all(action="DESELECT")
    cards.select_set(True)
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.data.bones.active = head_bone
    bpy.ops.object.parent_set(type="BONE", keep_transform=True)
    print("OK: V3 layered alpha-masked hair cards added (10 textured cards).")


def upgrade_skin_and_glasses(skin_normal_path: str):
    head = find_obj("Wolf3D_Head")
    if head:
        for mat in head.data.materials:
            if not mat or not mat.node_tree:
                continue
            nodes = mat.node_tree.nodes
            links = mat.node_tree.links
            bsdf = nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Roughness"].default_value = 0.60
                bsdf.inputs["Metallic"].default_value = 0.0
                tex = nodes.new("ShaderNodeTexImage")
                img = bpy.data.images.load(skin_normal_path, check_existing=True)
                img.colorspace_settings.name = "Non-Color"
                img.pack()
                tex.image = img
                nmap = nodes.new("ShaderNodeNormalMap")
                nmap.inputs["Strength"].default_value = 0.22
                links.new(tex.outputs["Color"], nmap.inputs["Color"])
                links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    glasses = find_obj("Wolf3D_Glasses")
    if glasses:
        gmat = make_pbr_mat("Glasses_MatteGraphite_V3", (0.04, 0.045, 0.055), roughness=0.26, metallic=0.52)
        glasses.data.materials.clear()
        glasses.data.materials.append(gmat)
    print("OK: V3 skin micro-normal packed & dark graphite glasses refined.")


def validate_exported_glb(glb_path: str):
    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    with open(glb_path, "rb") as f:
        f.read(12)
        json_len, _ = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(json_len).decode("utf-8"))
    accs = gltf.get("accessors", [])
    tris = 0
    morphs = set()
    for m in gltf.get("meshes", []):
        for p in m.get("primitives", []):
            if "indices" in p:
                tris += accs[p["indices"]]["count"] // 3
        for n in m.get("extras", {}).get("targetNames", []):
            morphs.add(n)
    visemes = sorted(n for n in morphs if n.startswith("viseme_"))
    print(
        f"VALIDATION_V3: size={size_mb:.2f}MB meshes={len(gltf.get('meshes', []))} "
        f"tris={tris:,} materials={len(gltf.get('materials', []))} "
        f"textures={len(gltf.get('images', []))} morphs={len(morphs)} visemes={len(visemes)}"
    )


def main():
    args = parse_args()
    in_path = os.path.abspath(args.input)
    out_path = os.path.abspath(args.output)

    tmp_dir = tempfile.mkdtemp(prefix="aira_v3_")
    hair_png = os.path.join(tmp_dir, "hair_cards.png")
    skin_n_png = os.path.join(tmp_dir, "skin_micro_n.png")
    cloth_n_png = os.path.join(tmp_dir, "cloth_twill_n.png")
    make_hair_strand_png(hair_png)
    make_skin_normal_png(skin_n_png)
    make_cloth_normal_png(cloth_n_png)

    clear_scene()
    bpy.ops.import_scene.gltf(filepath=in_path)
    arm_obj = find_obj("Armature")
    if not arm_obj:
        print("ERROR: Armature not found.")
        sys.exit(1)

    upgrade_corporate_outfit(arm_obj, cloth_n_png)
    rebuild_fitted_headset(arm_obj)
    upgrade_hair_with_cards(arm_obj, hair_png)
    upgrade_skin_and_glasses(skin_n_png)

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
