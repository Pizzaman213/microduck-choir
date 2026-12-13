"""Turn a recorded run (body_rec.py's traj, run_all.sh's starts) into what isaac_render.py needs, so Isaac
Sim shows exactly what Pollen's simulator did: the duck's own meshes and colours, and every body's pose.

Isaac does no physics here. The physics already happened in Pollen's body_server, with robotd and the
official policies driving it; Isaac only renders the recorded bodies. The duck is the simulator's model
(microduck_rl), not the older Onshape export the music-video scene imports.

usage: isaac_export.py RUN_DIR OUT_DIR   (RUN_DIR holds traj_all.npz and starts_all.json; run from RL)
writes OUT_DIR/duck.npz (meshes, materials, which body each part rides on) and OUT_DIR/<id>.npz per carol
(body positions and quaternions at FPS, from 1 s before the pack starts to 0.5 s after it ends).
env: FPS (default 30); HEAD_XML: another export's robot_walk.xml whose head to show (see below); SCENE: the
body_server scene the run used (default scene.xml; a dance uses scene_backlash.xml, where velstand walks)"""
import json, os, sys
import numpy as np, mujoco
from mjlab_microduck.sim import body_server as bs

run, out = sys.argv[1], sys.argv[2]
FPS = int(os.environ.get("FPS", 30))
os.makedirs(out, exist_ok=True)
tr = np.load(f"{run}/traj_all.npz"); T, Q = tr["t"], tr["q"]
starts = json.load(open(f"{run}/starts_all.json"))
SCENE = os.environ.get("SCENE") or str(bs.DEFAULT_SCENE)       # the scene the run was recorded in
NQ = mujoco.MjModel.from_xml_path(SCENE).nq             # one duck: free joint (7) + 15 joints (+ 15 with backlash)
assert Q.shape[1] % NQ == 0, Q.shape
N = Q.shape[1] // NQ
m = bs.World(type(bs.DEFAULT_SCENE)(SCENE), N).model
assert m.nq == Q.shape[1], (m.nq, Q.shape)
d = mujoco.MjData(m)
pre = [bs.duck_prefix(i) for i in range(N)]

# ---- the duck: duck 0's bodies and visual parts (group 2; group 3 is the collision hulls) ----
name = lambda kind, i: mujoco.mj_id2name(m, kind, i) or ""
bodies = [i for i in range(1, m.nbody) if not any(name(1, i).startswith(p) for p in pre[1:] if p)]
bnames = [name(1, i) for i in bodies]
geoms = [g for g in range(m.ngeom) if m.geom_group[g] == 2 and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH
         and m.geom_bodyid[g] in bodies]
# parts: (model, geom, body index in `bodies`, local pos, local quat): Pollen's current duck as it is ...
parts = [(m, g, bodies.index(m.geom_bodyid[g]), m.geom_pos[g].copy(), m.geom_quat[g].copy()) for g in geoms]

HEAD_XML = os.environ.get("HEAD_XML")
if HEAD_XML:
    # ... or with the head of another export of the same robot (HEAD_XML: its robot_walk.xml). That export's head
    # is one rigid body (the link head_roll moves); its lower beak (jaw, jaw_soft) is hinged here on this model's
    # mouth joint instead, so it still sings. Placed by matching the two models at the same joint angles, where
    # they agree to a few millimetres (same robot, two CAD exports).
    mo = mujoco.MjModel.from_xml_path(HEAD_XML)
    do, dn = mujoco.MjData(mo), mujoco.MjData(m)
    for mm, dd in ((mo, do), (m, dn)):
        dd.qpos[:] = 0; dd.qpos[3] = 1; mujoco.mj_kinematics(mm, dd)
    head_o = mo.jnt_bodyid[mujoco.mj_name2id(mo, 3, "head_roll")]
    head_n = m.jnt_bodyid[mujoco.mj_name2id(m, 3, "head_roll")]
    beak_n = m.jnt_bodyid[mujoco.mj_name2id(m, 3, "mouth")]
    parts = [pt for pt in parts if m.geom_bodyid[pt[1]] not in (head_n, beak_n)]

    def pose(xpos, xmat):
        T = np.eye(4); T[:3, :3] = np.asarray(xmat).reshape(3, 3); T[:3, 3] = xpos; return T

    def quat(R):
        q = np.zeros(4); mujoco.mju_mat2Quat(q, np.ascontiguousarray(R).reshape(-1)); return q

    for g in range(mo.ngeom):
        if mo.geom_bodyid[g] != head_o or mo.geom_group[g] != 2 or mo.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        mesh = mujoco.mj_id2name(mo, mujoco.mjtObj.mjOBJ_MESH, mo.geom_dataid[g]) or ""
        on = beak_n if mesh in ("jaw", "jaw_soft") else head_n
        L = np.linalg.inv(pose(dn.xpos[on], dn.xmat[on])) @ pose(do.geom_xpos[g], do.geom_xmat[g])
        parts.append((mo, g, bodies.index(on), L[:3, 3], quat(L[:3, :3])))

meshes = []                                                # (model, mesh id), each once
for mm, g, *_ in parts:
    if (mm, int(mm.geom_dataid[g])) not in meshes:
        meshes.append((mm, int(mm.geom_dataid[g])))
V, F, NRM, off = [], [], [], [0]
for mm, k in meshes:
    va, vn = mm.mesh_vertadr[k], mm.mesh_vertnum[k]
    fa, fn = mm.mesh_faceadr[k], mm.mesh_facenum[k]
    na = mm.mesh_normaladr[k]
    V.append(mm.mesh_vert[va:va + vn]); f = mm.mesh_face[fa:fa + fn]; F.append(f)
    NRM.append(mm.mesh_normal[na + mm.mesh_facenormal[fa:fa + fn]].reshape(-1, 3))   # one normal per face corner
    off.append(off[-1] + fn)
rgba, spec, shin, mats = [], [], [], {}
part_mat = []
for mm, g, *_ in parts:
    mid = int(mm.geom_matid[g])
    key = (id(mm), mid) if mid >= 0 else ("rgba",) + tuple(np.round(mm.geom_rgba[g], 4))
    if key not in mats:
        mats[key] = len(mats)
        rgba.append(mm.mat_rgba[mid] if mid >= 0 else mm.geom_rgba[g])
        spec.append(mm.mat_specular[mid] if mid >= 0 else 0.5); shin.append(mm.mat_shininess[mid] if mid >= 0 else 0.5)
    part_mat.append(mats[key])
geoms = parts
np.savez_compressed(
    f"{out}/duck.npz", bodies=np.array(bnames), ducks=np.array(pre),
    part_body=np.array([pt[2] for pt in parts]),
    part_mesh=np.array([meshes.index((pt[0], int(pt[0].geom_dataid[pt[1]]))) for pt in parts]),
    part_pos=np.array([pt[3] for pt in parts]), part_quat=np.array([pt[4] for pt in parts]), part_mat=np.array(part_mat),
    mesh_vert=np.concatenate(V).astype(np.float32), mesh_vert_n=np.array([len(v) for v in V]),
    mesh_face=np.concatenate(F).astype(np.int32), mesh_face_off=np.array(off),
    mesh_normal=np.concatenate(NRM).astype(np.float32),
    mat_rgba=np.array(rgba, np.float32), mat_specular=np.array(spec, np.float32), mat_shininess=np.array(shin, np.float32))
print(f"duck: {len(bodies)} bodies, {len(geoms)} parts, {len(meshes)} meshes, {len(mats)} materials, {N} ducks")

# ---- each carol: every duck's bodies at FPS ----
bid = np.array([[mujoco.mj_name2id(m, 1, p + n) for n in bnames] for p in pre])   # [duck, body]
assert (bid >= 0).all()
for o in starts:
    t0, dur = o["start"] - 1.0, o["dur"] + 1.5
    n = int(dur * FPS)
    pos = np.zeros((n, N, len(bnames), 3), np.float32); quat = np.zeros((n, N, len(bnames), 4), np.float32)
    for i in range(n):
        t = t0 + i / FPS
        j = int(np.clip(np.searchsorted(T, t), 1, len(T) - 1))
        a = float(np.clip((t - T[j - 1]) / max(1e-6, T[j] - T[j - 1]), 0, 1))
        q = Q[j - 1] * (1 - a) + Q[j] * a
        for k in range(N):                              # free joints' quaternions: the nearer sample
            q[NQ * k + 3:NQ * k + 7] = (Q[j] if a > 0.5 else Q[j - 1])[NQ * k + 3:NQ * k + 7]
        d.qpos[:] = q
        mujoco.mj_kinematics(m, d)
        pos[i] = d.xpos[bid]; quat[i] = d.xquat[bid]
    np.savez_compressed(f"{out}/{o['id']}.npz", pos=pos, quat=quat, fps=FPS, t0=t0, dur=dur)
    print(" ", o["id"], n, "frames")
json.dump([{"id": o["id"], "dur": o["dur"] + 1.5, "pose": o.get("pose")} for o in starts], open(f"{out}/carols.json", "w"))
