"""Bake a recorded run into one USD stage to open and render in Isaac Sim's UI (Movie Capture): every carol
back to back on the timeline, the ducks in Pollen's own meshes and colours on a plain floor, each body
animated where Pollen's body_server had it, and a camera that keeps the whole line in frame.

There is no physics in the stage: the motion is the recording (robotd + the official policies, in
Pollen's simulator). Movie Capture records no sound, so isaac_split.py cuts the render into one video
per carol and lays each carol's WAV under it, using the segments this writes.

usage: isaac_usd.py EXPORT_DIR OUT.usd     (EXPORT_DIR from isaac_export.py; needs numpy and pxr)
env OUTFIT (default plain): the clothes, for the renders page's tabs
env SOLO_DIST (0.62 m), TGT_Z (0.12 m): one duck's camera distance and the height it looks at; CAM=fixed: one
duck's camera stays where the duck first faced (for a dance, which turns round)
writes OUT.usd and OUT.segments.json ([{id, first, frames}], frames on the stage's own clock)"""
import json, math, os, sys
import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, Vt

EXP, OUT = sys.argv[1], sys.argv[2]
W, H = 1920, 1080
carols = json.load(open(f"{EXP}/carols.json"))
D = np.load(f"{EXP}/duck.npz")
bodies, ducks = list(D["bodies"]), list(D["ducks"])

stage = Usd.Stage.CreateNew(OUT)
UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
UsdGeom.SetStageMetersPerUnit(stage, 1.0)
world = UsdGeom.Xform.Define(stage, "/World")
stage.SetDefaultPrim(world.GetPrim())


def material(path, rgb, rough, opacity=1.0):
    m = UsdShade.Material.Define(stage, path)
    sh = UsdShade.Shader.Define(stage, path + "/S")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*map(float, rgb)))
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(float(rough))
    sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
    if opacity < 1:
        sh.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(float(opacity))
    m.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return m


# ---- Pollen's materials: MuJoCo rgba is display colour, USD wants linear ----
mats = [material(f"/World/Looks/duck_{i}", np.clip(c[:3], 0, 1) ** 2.2,
                 float(np.clip(0.75 - 0.55 * sn, 0.18, 0.85)), float(c[3]))
        for i, (c, sn) in enumerate(zip(D["mat_rgba"], D["mat_shininess"]))]

# ---- the meshes once each; every duck's parts reference them ----
vo = np.concatenate([[0], np.cumsum(D["mesh_vert_n"])])
fo = D["mesh_face_off"]
UsdGeom.Scope.Define(stage, "/World/Protos").GetPrim().SetSpecifier(Sdf.SpecifierClass)   # not drawn itself
for k in range(len(D["mesh_vert_n"])):
    mesh = UsdGeom.Mesh.Define(stage, f"/World/Protos/m{k}")
    mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(np.ascontiguousarray(D["mesh_vert"][vo[k]:vo[k + 1]])))
    f = D["mesh_face"][fo[k]:fo[k + 1]]
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray([3] * len(f)))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(np.ascontiguousarray(f.reshape(-1).astype(np.int32))))
    mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(np.ascontiguousarray(D["mesh_normal"][3 * fo[k]:3 * fo[k + 1]])))
    mesh.SetNormalsInterpolation(UsdGeom.Tokens.faceVarying)
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    pts = D["mesh_vert"][vo[k]:vo[k + 1]]
    mesh.CreateExtentAttr([Gf.Vec3f(*map(float, pts.min(0))), Gf.Vec3f(*map(float, pts.max(0)))])

ops = []
for di in range(len(ducks)):
    row = []
    for b in bodies:
        x = UsdGeom.Xform.Define(stage, f"/World/Ducks/Duck_{di}/{b}")
        row.append((x.AddTranslateOp(), x.AddOrientOp(UsdGeom.XformOp.PrecisionFloat)))
    ops.append(row)
    for pi in range(len(D["part_body"])):
        p = stage.DefinePrim(f"/World/Ducks/Duck_{di}/{bodies[D['part_body'][pi]]}/p{pi}", "Mesh")
        p.GetReferences().AddInternalReference(f"/World/Protos/m{D['part_mesh'][pi]}")
        xf = UsdGeom.Xformable(p)
        xf.AddTranslateOp().Set(Gf.Vec3d(*map(float, D["part_pos"][pi])))
        w, x_, y, z = map(float, D["part_quat"][pi])
        xf.AddOrientOp(UsdGeom.XformOp.PrecisionFloat).Set(Gf.Quatf(w, x_, y, z))
        UsdShade.MaterialBindingAPI.Apply(p).Bind(mats[D["part_mat"][pi]])

# ---- floor, sky, sun ----
floor = UsdGeom.Mesh.Define(stage, "/World/Floor")
R = 2000.0
floor.CreatePointsAttr([(-R, -R, 0), (R, -R, 0), (R, R, 0), (-R, R, 0)])
floor.CreateFaceVertexCountsAttr([4]); floor.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
floor.CreateNormalsAttr([(0, 0, 1)] * 4); floor.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
floor.CreateExtentAttr([(-R, -R, 0), (R, R, 0)])
UsdShade.MaterialBindingAPI.Apply(floor.GetPrim()).Bind(material("/World/Looks/floor", (0.20, 0.21, 0.22), 0.6))
dome = UsdLux.DomeLight.Define(stage, "/World/Sky")
dome.CreateIntensityAttr(500.0); dome.CreateColorAttr(Gf.Vec3f(0.85, 0.9, 1.0))
sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
sun.CreateIntensityAttr(1500.0); sun.CreateAngleAttr(2.0); sun.CreateColorAttr(Gf.Vec3f(1.0, 0.96, 0.9))
UsdGeom.Xformable(sun).AddRotateXYZOp().Set(Gf.Vec3f(40, 0, 125))   # high, from in front and to the left

cam = UsdGeom.Camera.Define(stage, "/World/Cam")
cam.CreateFocalLengthAttr(40.0); cam.CreateHorizontalApertureAttr(36.0); cam.CreateVerticalApertureAttr(36.0 * H / W)
cam.CreateClippingRangeAttr(Gf.Vec2f(0.02, 5000.0))
cam_op = UsdGeom.Xformable(cam).AddTransformOp()
HFOV = 2 * math.atan(18.0 / 40.0)
SOLO_DIST = float(os.environ.get("SOLO_DIST", 0.62))     # one duck (25 cm) about two thirds of the frame high
TGT_Z = float(os.environ.get("TGT_Z", 0.12))             # height the camera looks at
CAM_FIXED = os.environ.get("CAM") == "fixed"             # one duck: keep facing where it faced at the start
                                                         # (a dance turns round; a following camera would orbit)
trunk = bodies.index("trunk_base")

# ---- the carols, back to back ----
segs, frame, fps = [], 0, None
for c in carols:
    A = np.load(f"{EXP}/{c['id']}.npz")
    pos, quat = A["pos"], A["quat"]
    fps = fps or int(A["fps"]); n = len(pos)
    look = eye = None
    with Sdf.ChangeBlock():
        for i in range(n):
            tc = Usd.TimeCode(frame + i)
            for di in range(len(ducks)):
                for bi in range(len(bodies)):
                    t, o = ops[di][bi]
                    t.Set(Gf.Vec3d(*map(float, pos[i, di, bi])), tc)
                    w, x, y, z = map(float, quat[i, di, bi])
                    o.Set(Gf.Quatf(w, x, y, z), tc)
            tr = pos[i, :, trunk]                          # every duck's trunk
            tgt = np.array([tr[:, 0].mean(), tr[:, 1].mean(), TGT_Z])
            # Side-on to the line, so the first duck stays on the left and the last on the right. Sitting down
            # and standing up walk and turn the ducks a little every carol; a camera fixed on +x ends up
            # looking at a turned duck side-on, or past one duck at another.
            ab = tr[-1, :2] - tr[0, :2]
            span = float(np.linalg.norm(ab))
            if len(ducks) == 1:                                         # one duck: in front of its face, centred
                w, x, y, z = map(float, quat[0 if CAM_FIXED else i, 0, trunk])
                yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
                f = -np.array([math.cos(yaw), math.sin(yaw)])           # it faces +x in its own frame
                r = np.array([f[1], -f[0]])
                dist = SOLO_DIST
            else:
                r = ab / span if span > 1e-6 else np.array([0.0, 1.0])  # the camera's right
                f = np.array([-r[1], r[0]])                             # where it looks (ducks face +x at the start)
                dist = max(0.8, (span / 2 + 0.2) / math.tan(HFOV / 2))
            xy = tgt[:2] - 0.98 * dist * f + (0.0 if len(ducks) == 1 else 0.10) * dist * r
            e = np.array([xy[0], xy[1], TGT_Z + dist * 0.16])
            k = 0.03 * 30 / fps                            # a steady follow; a cut at each carol
            look = tgt if look is None else look + (tgt - look) * k
            eye = e if eye is None else eye + (e - eye) * k
            cam_op.Set(Gf.Matrix4d().SetLookAt(Gf.Vec3d(*eye), Gf.Vec3d(*look), Gf.Vec3d(0, 0, 1)).GetInverse(), tc)
    segs.append({"id": c["id"], "first": frame, "frames": n, "pose": c.get("pose")})
    print(f"  {c['id']}: frames {frame}..{frame + n - 1}", flush=True)
    frame += n

stage.SetTimeCodesPerSecond(fps); stage.SetFramesPerSecond(fps)
stage.SetStartTimeCode(0); stage.SetEndTimeCode(frame - 1)
# microduckCarolSim: the extension's mark (carolsim.MARK) that this stage is to be left alone, and its pose
stage.GetRootLayer().customLayerData = {"cameraSettings": {"boundCamera": "/World/Cam"},
                                        "microduckCarolSim": carols[0].get("pose") or "duet",
                                        "microduckCarolOutfit": os.environ.get("OUTFIT", "plain")}
stage.GetRootLayer().Save()
json.dump({"fps": fps, "segments": segs}, open(OUT.rsplit(".", 1)[0] + ".segments.json", "w"), indent=1)
print(f"{OUT}: {frame} frames at {fps} fps ({frame / fps / 60:.1f} min), camera /World/Cam")
