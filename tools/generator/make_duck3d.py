#!/usr/bin/env python3
"""Export Pollen's Microduck model for the app's 3D duck (tools/generator/duck3d/).

    ~/microduck_rl/.venv/bin/python tools/generator/make_duck3d.py [path/to/scene_walk.xml]

MuJoCo loads Pollen's own robot description (microduck_rl, robot/microduck/scene_walk.xml) exactly as the
simulator does. This writes every visible part: the body tree, each joint's axis, the STAND and SIT poses, and
each mesh, simplified by vertex clustering so the page loads quickly. model.json holds the layout, model.bin the
meshes (float32 positions, uint32 indices).

The meshes are Pollen Robotics' (CC BY-NC-SA 4.0); these are simplified copies, under the same license.
"""
import json, pathlib, sys
import numpy as np
import mujoco

SRC = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
                   pathlib.Path.home() / 'microduck_rl/src/mjlab_microduck/robot/microduck/scene_walk.xml')
OUT = pathlib.Path(__file__).resolve().parent / 'duck3d'
CELL = 0.0016          # metres: vertices closer than this merge (the duck stands about 0.25 m tall)


def cluster(v, f, cell):
    """Vertex clustering: snap to a grid, merge each cell's vertices into their mean, drop collapsed faces."""
    if len(f) < 60:
        return v, f
    key = np.floor(v / cell).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    n = inv.max() + 1
    nv = np.zeros((n, 3))
    np.add.at(nv, inv, v)
    nv /= np.bincount(inv, minlength=n)[:, None]
    nf = inv[f]
    keep = (nf[:, 0] != nf[:, 1]) & (nf[:, 1] != nf[:, 2]) & (nf[:, 0] != nf[:, 2])
    nf = nf[keep]
    _, first = np.unique(np.sort(nf, axis=1), axis=0, return_index=True)
    nf = nf[np.sort(first)]
    used = np.unique(nf)
    remap = -np.ones(n, np.int64)
    remap[used] = np.arange(len(used))
    return nv[used], remap[nf]


def main():
    m = mujoco.MjModel.from_xml_path(str(SRC))
    name = lambda t, i: mujoco.mj_id2name(m, t, i)
    keys = {name(mujoco.mjtObj.mjOBJ_KEY, k): k for k in range(m.nkey)}
    bodies = [{'name': name(mujoco.mjtObj.mjOBJ_BODY, b), 'parent': int(m.body_parentid[b]),
               'pos': m.body_pos[b].round(6).tolist(), 'quat': m.body_quat[b].round(6).tolist()} for b in range(m.nbody)]
    joints = []
    for j in range(m.njnt):
        if m.jnt_type[j] != mujoco.mjtJoint.mjJNT_HINGE:
            continue
        joints.append({'name': name(mujoco.mjtObj.mjOBJ_JOINT, j), 'body': int(m.jnt_bodyid[j]),
                       'pos': m.jnt_pos[j].round(6).tolist(), 'axis': m.jnt_axis[j].round(6).tolist(),
                       'qpos': int(m.jnt_qposadr[j])})
    poses = {}
    for k in ('STAND', 'SIT'):
        q = m.key_qpos[keys[k]]
        poses[k] = {'root': q[:3].round(5).tolist(), 'joints': {jt['name']: round(float(q[jt['qpos']]), 5) for jt in joints}}
    # The SIT key is the simulator's start pose (head folded down). Seated and singing, as the sit policy holds it
    # in the Isaac Sim renders, the duck keeps its head up: the SIT legs and the STAND head.
    for jn in ('neck_pitch', 'head_pitch', 'head_yaw', 'head_roll', 'mouth'):
        poses['SIT']['joints'][jn] = poses['STAND']['joints'][jn]
    meshes, geoms, blobs, off = {}, [], [], 0
    for g in range(m.ngeom):
        if m.geom_group[g] != 2 or m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        mid = int(m.geom_dataid[g])
        if mid not in meshes:
            a, nv = m.mesh_vertadr[mid], m.mesh_vertnum[mid]
            b, nf = m.mesh_faceadr[mid], m.mesh_facenum[mid]
            v, f = cluster(m.mesh_vert[a:a + nv].astype(np.float64), m.mesh_face[b:b + nf].astype(np.int64), CELL)
            pv, pf = v.astype('<f4').tobytes(), f.astype('<u4').tobytes()
            meshes[mid] = {'v': [off, len(v)], 'f': [off + len(pv), len(f)]}
            blobs += [pv, pf]
            off += len(pv) + len(pf)
        mat = m.geom_matid[g]
        rgba = (m.mat_rgba[mat] if mat >= 0 else m.geom_rgba[g]).round(3).tolist()
        geoms.append({'body': int(m.geom_bodyid[g]), 'mesh': mid, 'pos': m.geom_pos[g].round(6).tolist(),
                      'quat': m.geom_quat[g].round(6).tolist(), 'rgba': rgba})
    OUT.mkdir(exist_ok=True)
    (OUT / 'model.bin').write_bytes(b''.join(blobs))
    (OUT / 'model.json').write_text(json.dumps({
        'source': 'Pollen Robotics microduck_rl, robot/microduck/scene_walk.xml (meshes CC BY-NC-SA 4.0, simplified)',
        'bodies': bodies, 'joints': joints, 'poses': poses, 'geoms': geoms,
        'meshes': {str(k): v for k, v in meshes.items()}}, separators=(',', ':')))
    tris = sum(v['f'][1] for v in meshes.values())
    print(f'{len(geoms)} parts, {len(meshes)} meshes, {tris} triangles, {off / 1e6:.1f} MB -> {OUT}')


if __name__ == '__main__':
    main()
