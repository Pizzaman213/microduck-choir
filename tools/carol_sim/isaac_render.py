"""Render recorded carols in Isaac Sim (RTX), from isaac_export.py's files. A headless Isaac process of its
own: it builds a plain stage (the ducks in Pollen's own colours on a grey floor, a sky and a sun) and
never touches the Isaac session that runs the music video.

The ducks are the simulator's own meshes, and each body is placed where Pollen's body_server had it at
that instant. There is no physics in Isaac: the motion is the recording.

usage (inside the isaac-sim container):
    /isaac-sim/python.sh isaac_render.py EXPORT_DIR FRAMES_DIR [id ...]
writes FRAMES_DIR/<id>/00000.jpg ... at the export's fps. env: W H (default 1920 1080), ONLY_FRAMES=n (test)
"""
import json, math, os, sys, time
from concurrent.futures import ThreadPoolExecutor

EXP, FR = sys.argv[1], sys.argv[2]
W, H = int(os.environ.get("W", 1920)), int(os.environ.get("H", 1080))
ONLY = int(os.environ.get("ONLY_FRAMES", 0))

from isaacsim import SimulationApp
app = SimulationApp({"headless": True, "width": W, "height": H, "renderer": "RaytracedLighting", "anti_aliasing": 3})

import numpy as np
import carb, omni.usd
import omni.replicator.core as rep
from PIL import Image
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, Vt

carols = json.load(open(f"{EXP}/carols.json"))
want = sys.argv[3:] or [c["id"] for c in carols]
D = np.load(f"{EXP}/duck.npz")
bodies, ducks = list(D["bodies"]), list(D["ducks"])

ctx = omni.usd.get_context()
ctx.new_stage()
for _ in range(3):
    app.update()
stage = ctx.get_stage()
UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
UsdGeom.SetStageMetersPerUnit(stage, 1.0)
world = UsdGeom.Xform.Define(stage, "/World")
stage.SetDefaultPrim(world.GetPrim())
s = carb.settings.get_settings()
s.set("/rtx/rendermode", "RaytracedLighting")
s.set("/rtx/post/motionblur/enabled", False)
STEP = os.environ.get("STEP", "orch")         # "update" is untested: its first frames come up empty
if STEP == "update":                                          # render in step with app.update()
    s.set("/app/asyncRendering", False)
    s.set("/app/asyncRenderingLowLatency", False)
s.set("/rtx/directLighting/sampledLighting/enabled", True)


def material(path, rgb, rough, metal=0.0, opacity=1.0):
    m = UsdShade.Material.Define(stage, path)
    sh = UsdShade.Shader.Define(stage, path + "/S")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*map(float, rgb)))
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(float(rough))
    sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(float(metal))
    if opacity < 1:
        sh.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(float(opacity))
    m.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return m


# ---- Pollen's materials (MuJoCo rgba, specular, shininess) as preview surfaces ----
mats = []
for i, (c, sp, sn) in enumerate(zip(D["mat_rgba"], D["mat_specular"], D["mat_shininess"])):
    rough = float(np.clip(0.75 - 0.55 * sn, 0.18, 0.85))
    mats.append(material(f"/World/Looks/duck_{i}", np.clip(c[:3], 0, 1) ** 2.2, rough, opacity=float(c[3])))   # sRGB -> linear

# ---- the duck's meshes, once each, as prototypes the parts reference ----
vo = np.concatenate([[0], np.cumsum(D["mesh_vert_n"])])
fo = D["mesh_face_off"]
protos = UsdGeom.Scope.Define(stage, "/World/Protos")
UsdGeom.Imageable(protos).MakeInvisible()
for k in range(len(D["mesh_vert_n"])):
    mesh = UsdGeom.Mesh.Define(stage, f"/World/Protos/m{k}")
    mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(D["mesh_vert"][vo[k]:vo[k + 1]]))
    f = D["mesh_face"][fo[k]:fo[k + 1]]
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray([3] * len(f)))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(f.reshape(-1).astype(np.int32)))
    mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(D["mesh_normal"][3 * fo[k]:3 * fo[k + 1]]))
    mesh.SetNormalsInterpolation(UsdGeom.Tokens.faceVarying)
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)

# ---- the ducks: one Xform per body (moved every frame), its parts under it (fixed) ----
ops = []                                                   # [duck][body] -> (translate op, orient op)
for di in range(len(ducks)):
    row = []
    for bi, b in enumerate(bodies):
        x = UsdGeom.Xform.Define(stage, f"/World/Duck_{di}/{b}")
        row.append((x.AddTranslateOp(), x.AddOrientOp(UsdGeom.XformOp.PrecisionFloat)))
    ops.append(row)
    for pi in range(len(D["part_body"])):
        b = bodies[D["part_body"][pi]]
        p = stage.DefinePrim(f"/World/Duck_{di}/{b}/p{pi}", "Mesh")
        p.GetReferences().AddInternalReference(f"/World/Protos/m{D['part_mesh'][pi]}")
        UsdGeom.Imageable(p).MakeVisible()
        xf = UsdGeom.Xformable(p)
        xf.AddTranslateOp().Set(Gf.Vec3d(*map(float, D["part_pos"][pi])))
        w, x_, y, z = map(float, D["part_quat"][pi])
        xf.AddOrientOp(UsdGeom.XformOp.PrecisionFloat).Set(Gf.Quatf(w, x_, y, z))
        UsdShade.MaterialBindingAPI.Apply(p).Bind(mats[D["part_mat"][pi]])

# ---- floor, sky, sun ----
floor = UsdGeom.Mesh.Define(stage, "/World/Floor")
R = 2000.0                                                 # no edge in sight
floor.CreatePointsAttr([(-R, -R, 0), (R, -R, 0), (R, R, 0), (-R, R, 0)])
floor.CreateFaceVertexCountsAttr([4]); floor.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
floor.CreateNormalsAttr([(0, 0, 1)] * 4); floor.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
UsdShade.MaterialBindingAPI.Apply(floor.GetPrim()).Bind(material("/World/Looks/floor", (0.20, 0.21, 0.22), 0.6))
dome = UsdLux.DomeLight.Define(stage, "/World/Sky")
dome.CreateIntensityAttr(float(os.environ.get("SKY", 500))); dome.CreateColorAttr(Gf.Vec3f(0.85, 0.9, 1.0))
sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
sun.CreateIntensityAttr(float(os.environ.get("SUN", 1500))); sun.CreateAngleAttr(2.0); sun.CreateColorAttr(Gf.Vec3f(1.0, 0.96, 0.9))
UsdGeom.Xformable(sun).AddRotateXYZOp().Set(Gf.Vec3f(40, 0, 125))   # high, from in front and to the left

cam = UsdGeom.Camera.Define(stage, "/World/Cam")
cam.CreateFocalLengthAttr(40.0); cam.CreateHorizontalApertureAttr(36.0); cam.CreateVerticalApertureAttr(36.0 * H / W)
cam.CreateClippingRangeAttr(Gf.Vec2f(0.02, 200.0))
cam_op = UsdGeom.Xformable(cam).AddTransformOp()
HFOV = 2 * math.atan(18.0 / 40.0)

rp = rep.create.render_product("/World/Cam", (W, H))
rgb = rep.AnnotatorRegistry.get_annotator("rgb")
rgb.attach([rp])
for _ in range(20):
    app.update()

trunk = bodies.index("trunk_base")
pool = ThreadPoolExecutor(4)                               # JPEGs written off the render thread


def place(pos, quat):
    with Sdf.ChangeBlock():
        for di in range(len(ducks)):
            for bi in range(len(bodies)):
                t, o = ops[di][bi]
                t.Set(Gf.Vec3d(*map(float, pos[di, bi])))
                w, x, y, z = map(float, quat[di, bi])
                o.Set(Gf.Quatf(w, x, y, z))


def aim(c, span, eye_prev):
    """Front on (the ducks face +x), a little above, far enough back for the whole line."""
    dist = max(0.8, (span / 2 + 0.2) / math.tan(HFOV / 2))
    eye = np.array([c[0] + dist * 0.98, c[1] + dist * 0.10, 0.12 + dist * 0.16])
    return eye


for c in carols:
    if c["id"] not in want:
        continue
    A = np.load(f"{EXP}/{c['id']}.npz")
    pos, quat, n = A["pos"], A["quat"], len(A["pos"])
    if ONLY:
        n = min(n, ONLY)
    out = f"{FR}/{c['id']}"
    os.makedirs(out, exist_ok=True)
    look = eye = None
    t = time.time(); t0 = time.perf_counter(); tt = [0.0, 0.0, 0.0]
    for i in range(n):
        place(pos[i], quat[i])
        tr = pos[i, :, trunk]                              # every duck's trunk
        tgt = np.array([tr[:, 0].mean(), tr[:, 1].mean(), 0.12])
        span = float(tr[:, 1].max() - tr[:, 1].min())
        e = aim(tgt, span, eye)
        k = 1.0 if look is None else 0.03 * 30 / float(A["fps"])      # a steady follow
        look = tgt if look is None else look + (tgt - look) * k
        eye = e if eye is None else eye + (e - eye) * k
        m = Gf.Matrix4d().SetLookAt(Gf.Vec3d(*eye), Gf.Vec3d(*look), Gf.Vec3d(0, 0, 1)).GetInverse()
        cam_op.Set(m)
        t1 = time.perf_counter()
        if STEP == "update":
            for _ in range(1 if i else 16):
                app.update()
        else:
            rep.orchestrator.step(rt_subframes=1 if i else 16, pause_timeline=False)
        t2 = time.perf_counter()
        img = np.asarray(rgb.get_data())
        while img.ndim != 3:                               # the annotator's first frames come up empty
            app.update(); img = np.asarray(rgb.get_data())
        img = img[:, :, :3].copy()
        pool.submit(lambda im, f: Image.fromarray(im).save(f, quality=92), img, f"{out}/{i:05d}.jpg")
        tt[0] += t1 - t0; tt[1] += t2 - t1; tt[2] += time.perf_counter() - t2; t0 = time.perf_counter()
    pool.shutdown(wait=True); pool = ThreadPoolExecutor(4)
    print(f"{c['id']}: {n} frames, {(time.time() - t) / max(1, n) * 1000:.0f} ms/frame"
          f" (pose+camera {tt[0] / n * 1000:.0f}, render {tt[1] / n * 1000:.0f}, read {tt[2] / n * 1000:.0f})", flush=True)

rep.orchestrator.wait_until_complete()
app.close()
