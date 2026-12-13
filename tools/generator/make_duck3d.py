#!/usr/bin/env python3
"""Export Pollen's Microduck model for the app's 3D duck (tools/generator/duck3d/).

    ~/microduck_rl/.venv/bin/python tools/generator/make_duck3d.py [path/to/scene_walk.xml]

MuJoCo loads Pollen's own robot description (microduck_rl, robot/microduck/scene_walk.xml) exactly as the
simulator does. This writes every visible part: the body tree, each joint's axis, the STAND and SIT poses, and
each mesh at full detail. model.json holds the layout, model.bin the meshes: positions as int16 within each mesh's
box (`lo` + (q + 32768) / 65535 * `size`, finer than 2 microns), and uint16 triangle indices.

The meshes are Pollen Robotics' (CC BY-NC-SA 4.0); these are repacked copies, under the same license.
"""
import json, pathlib, sys
import numpy as np
import mujoco

SRC = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
                   pathlib.Path.home() / 'microduck_rl/src/mjlab_microduck/robot/microduck/scene_walk.xml')
OUT = pathlib.Path(__file__).resolve().parent / 'duck3d'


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
            v = m.mesh_vert[a:a + nv].astype(np.float64)
            f = m.mesh_face[b:b + nf]
            assert nv < 65536, 'a mesh too big for uint16 indices'
            lo, size = v.min(0), np.maximum(v.max(0) - v.min(0), 1e-9)
            q = np.round((v - lo) / size * 65535) - 32768
            pv, pf = q.astype('<i2').tobytes(), f.astype('<u2').tobytes()
            meshes[mid] = {'v': [off, int(nv)], 'f': [off + len(pv), int(nf)], 'lo': lo.round(7).tolist(), 'size': size.round(7).tolist()}
            blobs += [pv, pf]
            off += len(pv) + len(pf)
        mat = m.geom_matid[g]
        rgba = (m.mat_rgba[mat] if mat >= 0 else m.geom_rgba[g]).round(3).tolist()
        geoms.append({'body': int(m.geom_bodyid[g]), 'mesh': mid, 'pos': m.geom_pos[g].round(6).tolist(),
                      'quat': m.geom_quat[g].round(6).tolist(), 'rgba': rgba})
    OUT.mkdir(exist_ok=True)
    (OUT / 'model.bin').write_bytes(b''.join(blobs))
    (OUT / 'model.json').write_text(json.dumps({
        'source': 'Pollen Robotics microduck_rl, robot/microduck/scene_walk.xml (meshes CC BY-NC-SA 4.0, repacked)',
        'bodies': bodies, 'joints': joints, 'poses': poses, 'geoms': geoms,
        'meshes': {str(k): v for k, v in meshes.items()}}, separators=(',', ':')))
    tris = sum(v['f'][1] for v in meshes.values())
    print(f'{len(geoms)} parts, {len(meshes)} meshes, {tris} triangles, {off / 1e6:.1f} MB -> {OUT}')


if __name__ == '__main__':
    main()
