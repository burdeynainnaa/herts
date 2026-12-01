#!/usr/bin/env python3
"""Extract skeletal animations from Mixamo-style binary FBX files and retarget
them onto the Herts Cossack rig as Godot ``Animation`` resources (.tres).

No Blender needed: the FBX is parsed directly, every animation stack is sampled
at a fixed frame rate, and each clip is retargeted onto the target skeleton read
from a glTF/GLB rig (default: the main character's rig).

Retargeting works in skeleton space. For each mapped bone the source motion is
taken as a world-space delta from the source rest pose and applied to the target
rest pose, after first swinging the target rest bone onto the source rest bone
direction (so a T-pose source and an A-pose target still line up). Hip
translation is scaled by the ratio of hip heights.

Output tracks use the same layout as ``walk_stoic.tres``:
``Armature/Skeleton3D:<Bone>`` rotation_3d tracks plus a Hips position_3d track.

Usage:
    python3 tools/extract_fbx_anims.py /path/to/anim_dir
    python3 tools/extract_fbx_anims.py clip.fbx -o assets/animations/x --fps 30
    python3 tools/extract_fbx_anims.py /path/to/anim_dir --dump   # inspect only

Requires numpy.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FBX_TICKS_PER_SECOND = 46186158000

DEFAULT_TARGET = "assets/models/herts_cossack_reference/rig.glb"
DEFAULT_OUT = "assets/animations/cossack_sword"
DEFAULT_TRACK_PREFIX = "Armature/Skeleton3D"

# Mixamo bone (prefix stripped) -> Herts Cossack rig bone. Note the target spine
# names run in reverse: Hips -> Spine02 -> Spine01 -> Spine -> neck.
DEFAULT_BONE_MAP = {
    "Hips": "Hips",
    "Spine": "Spine02",
    "Spine1": "Spine01",
    "Spine2": "Spine",
    "Neck": "neck",
    "Head": "Head",
    "LeftShoulder": "LeftShoulder",
    "LeftArm": "LeftArm",
    "LeftForeArm": "LeftForeArm",
    "LeftHand": "LeftHand",
    "RightShoulder": "RightShoulder",
    "RightArm": "RightArm",
    "RightForeArm": "RightForeArm",
    "RightHand": "RightHand",
    "LeftUpLeg": "LeftUpLeg",
    "LeftLeg": "LeftLeg",
    "LeftFoot": "LeftFoot",
    "LeftToeBase": "LeftToeBase",
    "RightUpLeg": "RightUpLeg",
    "RightLeg": "RightLeg",
    "RightFoot": "RightFoot",
    "RightToeBase": "RightToeBase",
}

# Child used to measure each target bone's direction for rest-pose alignment.
# Bones not listed (hands, head, toes) reuse their parent's alignment.
DIRECTION_CHILD = {
    "Hips": "Spine02",
    "Spine02": "Spine01",
    "Spine01": "Spine",
    "Spine": "neck",
    "neck": "Head",
    "LeftShoulder": "LeftArm",
    "LeftArm": "LeftForeArm",
    "LeftForeArm": "LeftHand",
    "RightShoulder": "RightArm",
    "RightArm": "RightForeArm",
    "RightForeArm": "RightHand",
    "LeftUpLeg": "LeftLeg",
    "LeftLeg": "LeftFoot",
    "LeftFoot": "LeftToeBase",
    "RightUpLeg": "RightLeg",
    "RightLeg": "RightFoot",
    "RightFoot": "RightToeBase",
}


# --------------------------------------------------------------------------
# Binary FBX reader
# --------------------------------------------------------------------------

@dataclass
class FbxNode:
    name: str
    props: list
    children: list = field(default_factory=list)

    def find(self, name):
        for c in self.children:
            if c.name == name:
                return c
        return None

    def find_all(self, name):
        return [c for c in self.children if c.name == name]


_ARRAY_TYPES = {"f": ("f", 4), "d": ("d", 8), "l": ("q", 8), "i": ("i", 4), "b": ("?", 1)}


def _read_prop(buf, pos):
    t = chr(buf[pos])
    pos += 1
    if t == "Y":
        return struct.unpack_from("<h", buf, pos)[0], pos + 2
    if t == "C":
        return bool(buf[pos]), pos + 1
    if t == "I":
        return struct.unpack_from("<i", buf, pos)[0], pos + 4
    if t == "F":
        return struct.unpack_from("<f", buf, pos)[0], pos + 4
    if t == "D":
        return struct.unpack_from("<d", buf, pos)[0], pos + 8
    if t == "L":
        return struct.unpack_from("<q", buf, pos)[0], pos + 8
    if t in _ARRAY_TYPES:
        count, encoding, clen = struct.unpack_from("<III", buf, pos)
        pos += 12
        raw = buf[pos:pos + clen]
        pos += clen
        if encoding == 1:
            raw = zlib.decompress(raw)
        fmt, _ = _ARRAY_TYPES[t]
        return np.frombuffer(raw, dtype="<" + fmt, count=count), pos
    if t in ("S", "R"):
        n = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        data = bytes(buf[pos:pos + n])
        return (data.decode("utf-8", "replace") if t == "S" else data), pos + n
    raise ValueError(f"unknown FBX property type {t!r} at {pos - 1}")


def _read_node(buf, pos, wide):
    if wide:
        end, nprops, _plen = struct.unpack_from("<QQQ", buf, pos)
        pos += 24
    else:
        end, nprops, _plen = struct.unpack_from("<III", buf, pos)
        pos += 12
    name_len = buf[pos]
    pos += 1
    if end == 0:
        return None, pos + name_len
    name = bytes(buf[pos:pos + name_len]).decode("ascii", "replace")
    pos += name_len
    props = []
    for _ in range(nprops):
        value, pos = _read_prop(buf, pos)
        props.append(value)
    node = FbxNode(name, props)
    while pos < end:
        child, pos = _read_node(buf, pos, wide)
        if child is None:
            break
        node.children.append(child)
    return node, end


def read_fbx(path: Path) -> FbxNode:
    buf = path.read_bytes()
    if not buf.startswith(b"Kaydara FBX Binary"):
        raise ValueError(f"{path.name}: not a binary FBX (ASCII FBX is not supported)")
    version = struct.unpack_from("<I", buf, 23)[0]
    wide = version >= 7500
    root = FbxNode("root", [])
    pos = 27
    while pos < len(buf):
        node, pos = _read_node(buf, pos, wide)
        if node is None:
            break
        root.children.append(node)
    return root


def properties70(node: FbxNode) -> dict:
    out = {}
    p70 = node.find("Properties70")
    if p70 is None:
        return out
    for p in p70.find_all("P"):
        out[p.props[0]] = p.props[4:]
    return out


def clean_name(fbx_name: str) -> str:
    name = fbx_name.split("\x00")[0]
    return name.split(":")[-1]  # drop "mixamorig:" style namespaces


# --------------------------------------------------------------------------
# Math
# --------------------------------------------------------------------------

def rot_x(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


# FBX EOrder -> matrix composition (column vectors, first-applied rightmost).
_EULER_ORDERS = {
    0: lambda x, y, z: rot_z(z) @ rot_y(y) @ rot_x(x),  # XYZ
    1: lambda x, y, z: rot_y(y) @ rot_z(z) @ rot_x(x),  # XZY
    2: lambda x, y, z: rot_x(x) @ rot_z(z) @ rot_y(y),  # YZX
    3: lambda x, y, z: rot_z(z) @ rot_x(x) @ rot_y(y),  # YXZ
    4: lambda x, y, z: rot_y(y) @ rot_x(x) @ rot_z(z),  # ZXY
    5: lambda x, y, z: rot_x(x) @ rot_y(y) @ rot_z(z),  # ZYX
}


def euler_deg(v, order=0):
    x, y, z = np.radians(np.asarray(v, dtype=float))
    return _EULER_ORDERS[order](x, y, z)


def quat_to_mat(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def mat_to_quat(m):
    """Rotation matrix (may carry uniform/axis scale) -> unit quaternion (x, y, z, w)."""
    m = np.array(m[:3, :3], dtype=float)
    m /= np.linalg.norm(m, axis=0)
    u, _, vt = np.linalg.svd(m)
    m = u @ vt
    t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s]
    q = np.array(q)
    return q / np.linalg.norm(q)


def pure_rotation(m):
    return quat_to_mat(mat_to_quat(m))


def swing_between(a, b):
    """Smallest rotation taking direction a onto direction b."""
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -0.999999:
        axis = np.cross(a, [1, 0, 0])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, [0, 1, 0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def trs(t, r):
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = t
    return m


# --------------------------------------------------------------------------
# FBX scene -> sampled source skeleton
# --------------------------------------------------------------------------

@dataclass
class Model:
    id: int
    name: str
    kind: str
    props: dict
    parent: int | None = None
    # property name ("Lcl Rotation"/"Lcl Translation") -> {"X": (times, values), ...}
    curves: dict = field(default_factory=dict)


class FbxScene:
    def __init__(self, path: Path):
        self.path = path
        root = read_fbx(path)
        objects = root.find("Objects")
        conns = root.find("Connections")
        gs = root.find("GlobalSettings")
        self.settings = properties70(gs) if gs is not None else {}

        self.models: dict[int, Model] = {}
        curve_nodes, curves, layers, stacks = {}, {}, {}, {}
        bind_pose = {}
        for obj in objects.children:
            oid = obj.props[0] if obj.props else None
            if obj.name == "Model":
                self.models[oid] = Model(oid, clean_name(obj.props[1]), obj.props[2], properties70(obj))
            elif obj.name == "AnimationCurveNode":
                curve_nodes[oid] = {"name": clean_name(obj.props[1]), "curves": {}, "model": None, "prop": None,
                                    "layer": None}
            elif obj.name == "AnimationCurve":
                t = obj.find("KeyTime").props[0]
                v = obj.find("KeyValueFloat").props[0]
                curves[oid] = (np.asarray(t, dtype=np.int64), np.asarray(v, dtype=float))
            elif obj.name == "AnimationLayer":
                layers[oid] = {"stack": None}
            elif obj.name == "AnimationStack":
                stacks[oid] = {"name": clean_name(obj.props[1]), "layers": []}
            elif obj.name == "Pose" and len(obj.props) > 2 and obj.props[2] == "BindPose":
                for pn in obj.find_all("PoseNode"):
                    node_id = pn.find("Node").props[0]
                    bind_pose[node_id] = np.asarray(pn.find("Matrix").props[0], dtype=float).reshape(4, 4).T

        curve_links = []
        for c in conns.find_all("C"):
            kind, child, parent = c.props[0], c.props[1], c.props[2]
            prop = c.props[3] if len(c.props) > 3 else None
            if child in self.models and parent in self.models and kind == "OO":
                self.models[child].parent = parent
            elif child in curves and parent in curve_nodes:
                curve_links.append((child, parent, prop))
            elif child in curve_nodes and parent in self.models:
                curve_nodes[child]["model"] = parent
                curve_nodes[child]["prop"] = prop
            elif child in curve_nodes and parent in layers:
                curve_nodes[child]["layer"] = parent
            elif child in layers and parent in stacks:
                layers[child]["stack"] = parent
                stacks[parent]["layers"].append(child)
        for curve_id, node_id, prop in curve_links:
            axis = (prop or "").split("|")[-1]  # "d|X" -> "X"
            curve_nodes[node_id]["curves"][axis] = curves[curve_id]

        self.bind_pose = bind_pose
        self.curve_nodes = curve_nodes
        self.stacks = stacks
        self.layers = layers
        self.by_name = {m.name: m for m in self.models.values()}

    # -- per-stack sampling ------------------------------------------------

    def stack_curves(self, stack_id):
        """{model_id: {prop: {axis: (times, values)}}} for one animation stack."""
        layer_ids = set(self.stacks[stack_id]["layers"])
        out = {}
        for cn in self.curve_nodes.values():
            if cn["model"] is None or cn["prop"] is None:
                continue
            if layer_ids and cn["layer"] not in layer_ids:
                continue
            out.setdefault(cn["model"], {})[cn["prop"]] = cn["curves"]
        return out

    def local_matrix(self, model: Model, anim: dict | None, t_ticks):
        p = model.props
        order = int(p.get("RotationOrder", [0])[0]) if "RotationOrder" in p else 0

        def channel(prop, default):
            base = np.array(p.get(prop, default)[:3], dtype=float) if prop in p else np.array(default, dtype=float)
            if anim and prop in anim:
                for i, ax in enumerate("XYZ"):
                    if ax in anim[prop]:
                        times, vals = anim[prop][ax]
                        base[i] = np.interp(t_ticks, times, vals)
            return base

        translation = channel("Lcl Translation", [0, 0, 0])
        rotation = channel("Lcl Rotation", [0, 0, 0])
        scaling = channel("Lcl Scaling", [1, 1, 1])
        pre = euler_deg(p["PreRotation"][:3]) if "PreRotation" in p else np.eye(3)
        post = euler_deg(p["PostRotation"][:3]) if "PostRotation" in p else np.eye(3)
        r = pre @ euler_deg(rotation, order) @ post.T
        m = trs(translation, r)
        m[:3, :3] = m[:3, :3] @ np.diag(scaling)
        return m

    def global_matrices(self, anim, t_ticks):
        cache = {}

        def g(mid):
            if mid in cache:
                return cache[mid]
            model = self.models[mid]
            local = self.local_matrix(model, anim.get(mid) if anim else None, t_ticks)
            res = g(model.parent) @ local if model.parent in self.models else local
            cache[mid] = res
            return res

        return {mid: g(mid) for mid in self.models}

    def stack_time_range(self, curves_by_model):
        lo, hi = None, None
        for props in curves_by_model.values():
            for axes in props.values():
                for times, _ in axes.values():
                    if len(times):
                        lo = times[0] if lo is None else min(lo, times[0])
                        hi = times[-1] if hi is None else max(hi, times[-1])
        return (lo or 0), (hi or 0)


# --------------------------------------------------------------------------
# Target skeleton (glTF / GLB)
# --------------------------------------------------------------------------

def load_gltf_json(path: Path) -> dict:
    data = path.read_bytes()
    if data[:4] == b"glTF":
        length = struct.unpack_from("<I", data, 12)[0]
        return json.loads(data[20:20 + length])
    return json.loads(data)


@dataclass
class TargetSkeleton:
    names: list
    parent: dict           # name -> parent name or None
    local_rest_t: dict     # name -> (3,)
    global_rot: dict       # name -> (3,3) rest rotation in skeleton space
    global_pos: dict       # name -> (3,) rest position in skeleton space


def load_target(path: Path) -> TargetSkeleton:
    j = load_gltf_json(path)
    nodes = j["nodes"]
    joints = j["skins"][0]["joints"]
    joint_set = set(joints)
    parent_of = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent_of[c] = i

    def local(i):
        n = nodes[i]
        r = quat_to_mat(n["rotation"]) if "rotation" in n else np.eye(3)
        t = np.array(n.get("translation", [0, 0, 0]), dtype=float)
        return t, r

    names, parent, local_t, grot, gpos = [], {}, {}, {}, {}

    def visit(i):
        name = nodes[i]["name"]
        if name in grot:
            return
        p = parent_of.get(i)
        t, r = local(i)
        if p is not None and p in joint_set:
            visit(p)
            pname = nodes[p]["name"]
            grot[name] = grot[pname] @ r
            gpos[name] = gpos[pname] + grot[pname] @ t
            parent[name] = pname
        else:  # skeleton root: skeleton space == this joint's parent space
            grot[name], gpos[name], parent[name] = r, t, None
        local_t[name] = t
        names.append(name)

    for i in joints:
        visit(i)
    return TargetSkeleton(names, parent, local_t, grot, gpos)


# --------------------------------------------------------------------------
# Retargeting
# --------------------------------------------------------------------------

@dataclass
class Clip:
    name: str
    fps: float
    rotations: dict      # target bone -> (N, 4) quats (x, y, z, w), local
    hips_positions: np.ndarray  # (N, 3)

    @property
    def length(self):
        return (len(self.hips_positions) - 1) / self.fps


def retarget_stack(scene: FbxScene, stack_id, target: TargetSkeleton, bone_map: dict, fps: float,
                   in_place: bool) -> Clip:
    curves = scene.stack_curves(stack_id)
    t0, t1 = scene.stack_time_range(curves)
    frames = max(1, int(round((t1 - t0) / FBX_TICKS_PER_SECOND * fps)) + 1)
    times = t0 + np.arange(frames) * (FBX_TICKS_PER_SECOND / fps)
    times[-1] = min(times[-1], t1)

    src_ids = {}
    for src_name, tgt_name in bone_map.items():
        if src_name in scene.by_name and tgt_name in target.global_rot:
            src_ids[tgt_name] = scene.by_name[src_name].id
    if "Hips" not in src_ids:
        raise ValueError("source has no bone mapped to target Hips")
    missing = [b for b in target.names if b in DIRECTION_CHILD and b not in src_ids]
    if missing:
        print(f"    warning: target bones without source: {', '.join(missing)}")

    # Source rest: bind pose if present, else the models' default transforms.
    rest_globals = scene.global_matrices(None, 0)
    src_rest_rot, src_rest_pos = {}, {}
    for tgt, sid in src_ids.items():
        m = scene.bind_pose.get(sid, rest_globals[sid])
        src_rest_rot[tgt] = pure_rotation(m[:3, :3])
        src_rest_pos[tgt] = m[:3, 3].copy()

    # Facing: the target's left leg is on +X. Turn the source 180 degrees if not.
    facing = np.eye(3)
    if "LeftUpLeg" in src_rest_pos and "RightUpLeg" in src_rest_pos:
        src_side = src_rest_pos["LeftUpLeg"][0] - src_rest_pos["RightUpLeg"][0]
        tgt_side = target.global_pos["LeftUpLeg"][0] - target.global_pos["RightUpLeg"][0]
        if np.sign(src_side) != np.sign(tgt_side):
            facing = rot_y(np.pi)
    for tgt in src_rest_rot:
        src_rest_rot[tgt] = facing @ src_rest_rot[tgt]
        src_rest_pos[tgt] = facing @ src_rest_pos[tgt]

    # Per-bone swing that lays the target rest bone along the source rest bone.
    align = {}
    for bone in target.names:
        if bone not in src_ids:
            continue
        child = DIRECTION_CHILD.get(bone)
        if child and child in src_ids:
            d_src = src_rest_pos[child] - src_rest_pos[bone]
            d_tgt = target.global_pos[child] - target.global_pos[bone]
            if np.linalg.norm(d_src) > 1e-6 and np.linalg.norm(d_tgt) > 1e-6:
                align[bone] = swing_between(d_tgt, d_src)
                continue
        p = target.parent.get(bone)
        align[bone] = align.get(p, np.eye(3))

    src_hip_h = src_rest_pos["Hips"][1]
    tgt_hip_h = target.global_pos["Hips"][1]
    scale = tgt_hip_h / src_hip_h if abs(src_hip_h) > 1e-6 else 1.0

    rotations = {b: np.zeros((frames, 4)) for b in target.names if b in src_ids}
    hips_pos = np.zeros((frames, 3))
    for f, t in enumerate(times):
        g = scene.global_matrices(curves, t)
        tgt_global = {}
        for bone in target.names:
            if bone not in src_ids:
                continue
            m = g[src_ids[bone]]
            src_rot = facing @ pure_rotation(m[:3, :3])
            tgt_global[bone] = src_rot @ src_rest_rot[bone].T @ align[bone] @ target.global_rot[bone]
            p = target.parent.get(bone)
            while p is not None and p not in tgt_global:
                p = target.parent.get(p)
            local = tgt_global[bone] if p is None else tgt_global[p].T @ tgt_global[bone]
            rotations[bone][f] = mat_to_quat(local)
            if bone == "Hips":
                hips_pos[f] = target.global_pos["Hips"] + (facing @ m[:3, 3] - src_rest_pos["Hips"]) * scale

    if in_place:
        hips_pos[:, 0] = target.global_pos["Hips"][0]
        hips_pos[:, 2] = target.global_pos["Hips"][2]

    for q in rotations.values():  # keep quaternions on one hemisphere for clean interpolation
        for f in range(1, frames):
            if np.dot(q[f], q[f - 1]) < 0:
                q[f] = -q[f]
    return Clip("", fps, rotations, hips_pos)


# --------------------------------------------------------------------------
# Godot .tres writer
# --------------------------------------------------------------------------

def _fmt(v):
    s = f"{float(v):.7g}"
    return "0" if s in ("-0", "0") else s


def write_tres(clip: Clip, path: Path, track_prefix: str, loop: bool):
    lines = ['[gd_resource type="Animation" format=3]', "", "[resource]",
             f'resource_name = "{clip.name}"', f"length = {_fmt(clip.length)}"]
    if loop:
        lines.append("loop_mode = 1")
    times = np.arange(len(clip.hips_positions)) / clip.fps
    idx = 0

    def track(kind, bone, values):
        nonlocal idx
        keys = []
        for t, v in zip(times, values):
            keys.append(_fmt(t))
            keys.append("1")
            keys.extend(_fmt(x) for x in v)
        lines.extend([
            f'tracks/{idx}/type = "{kind}"',
            f"tracks/{idx}/imported = false",
            f"tracks/{idx}/enabled = true",
            f'tracks/{idx}/path = NodePath("{track_prefix}:{bone}")',
            f"tracks/{idx}/interp = 1",
            f"tracks/{idx}/loop_wrap = true",
            f"tracks/{idx}/keys = PackedFloat32Array({', '.join(keys)})",
        ])
        idx += 1

    track("position_3d", "Hips", clip.hips_positions)
    for bone, quats in clip.rotations.items():
        track("rotation_3d", bone, quats)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def snake(s):
    s = re.sub(r"[^0-9A-Za-z]+", "_", s).strip("_")
    return re.sub(r"_+", "_", s).lower()


def pascal(s):
    return "".join(w.capitalize() for w in re.split(r"[^0-9A-Za-z]+", s) if w)


def dump(scene: FbxScene):
    s = scene.settings
    print(f"  UpAxis={s.get('UpAxis')} FrontAxis={s.get('FrontAxis')} "
          f"UnitScaleFactor={s.get('UnitScaleFactor')} bind-pose nodes={len(scene.bind_pose)}")
    for sid, st in scene.stacks.items():
        t0, t1 = scene.stack_time_range(scene.stack_curves(sid))
        print(f"  stack {st['name']!r}: {(t1 - t0) / FBX_TICKS_PER_SECOND:.3f}s")
    bones = [m for m in scene.models.values() if m.kind == "LimbNode"]
    print(f"  {len(bones)} bones:")

    def walk(mid, depth):
        m = scene.models[mid]
        if m.kind == "LimbNode":
            print("    " + "  " * depth + m.name)
        for c in scene.models.values():
            if c.parent == mid:
                walk(c.id, depth + (m.kind == "LimbNode"))

    for m in scene.models.values():
        if m.parent not in scene.models:
            walk(m.id, 0)


def main(argv=None):
    project = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", type=Path, help="FBX files or folders of FBX files")
    ap.add_argument("-o", "--out", type=Path, default=project / DEFAULT_OUT, help="output folder for .tres")
    ap.add_argument("--target", type=Path, default=project / DEFAULT_TARGET, help="target rig .glb/.gltf")
    ap.add_argument("--fps", type=float, default=30.0, help="sample rate (default 30)")
    ap.add_argument("--track-prefix", default=DEFAULT_TRACK_PREFIX, help="NodePath before ':Bone'")
    ap.add_argument("--map", type=Path, help="JSON {source_bone: target_bone} replacing the default map")
    ap.add_argument("--root-motion", action="store_true", help="keep horizontal hip travel (default: in place)")
    ap.add_argument("--loop", action="store_true", help="mark clips as looping")
    ap.add_argument("--dump", action="store_true", help="print skeleton and stacks, write nothing")
    args = ap.parse_args(argv)

    files = []
    for p in args.inputs:
        files += sorted(p.glob("*.fbx")) + sorted(p.glob("*.FBX")) if p.is_dir() else [p]
    if not files:
        sys.exit("no FBX files found")

    bone_map = json.loads(args.map.read_text()) if args.map else DEFAULT_BONE_MAP
    target = None if args.dump else load_target(args.target)

    failures = 0
    for fbx in files:
        print(f"{fbx.name}")
        try:
            scene = FbxScene(fbx)
            if args.dump:
                dump(scene)
                continue
            if not scene.stacks:
                print("  no animation stacks, skipped")
                continue
            multi = len(scene.stacks) > 1
            for sid, st in scene.stacks.items():
                base = fbx.stem + (f" {st['name']}" if multi else "")
                clip = retarget_stack(scene, sid, target, bone_map, args.fps, not args.root_motion)
                clip.name = pascal(base)
                out = args.out / f"{snake(base)}.tres"
                write_tres(clip, out, args.track_prefix, args.loop)
                print(f"  -> {out}  ({clip.length:.2f}s, {len(clip.hips_positions)} frames, "
                      f"{len(clip.rotations)} bones)")
        except Exception as exc:  # keep going through the batch
            failures += 1
            print(f"  FAILED: {exc}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
