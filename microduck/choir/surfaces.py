"""Photoreal surfaces for the windowsill set: real scanned PBR textures (Poly Haven, CC0) as OmniPBR MDL.

The set's materials (props._materials, christmas.materials) are UsdPreviewSurface flat colours. Here
each one keeps its prim path and its UsdPreviewSurface, and gains an MDL shader on the "mdl" render
context (`outputs:mdl:surface`). RTX picks the MDL when it is there, so nothing that binds or looks
up a material by path changes, and `strip` takes the MDL away again to get the flat look back.

The set is built from UsdGeom.Cubes, which have no UVs, so the textures use OmniPBR's world-space
cubic projection (project_uvw + world_or_object) at their real-world size, and OmniPBR's render-time
round edges stand in for bevels (a razor-sharp box edge is the first thing that reads as CG).

Textures download once, on a thread, into <cache>/textures/<id>/ (2k JPEGs, ~4 maps per set).
Until a set is there, or if it can't be fetched, its material stays as it was.
"""
import os
import threading
import urllib.request

from pxr import Gf, Sdf, UsdGeom, UsdShade

LOOKS = "/Looks"
MDL_NAME = "MDL"                       # the shader prim under each material
MARK = "microduck:photoreal"           # material attribute: which recipe its MDL was built from
RES = "2k"
API = "https://api.polyhaven.com/files/"
MAPS = {"diff": "Diffuse", "nor_gl": "nor_gl", "rough": "Rough", "ao": "AO"}

# material name (under <root>/Looks) -> recipe. tex: Poly Haven id; size: the texture's real width in
# metres (from Poly Haven's dimensions); tint multiplies the scan's colour; edge: round-edge radius (m).
RECIPES = {
    "Facade": dict(tex="red_brick_03", size=1.0, tint=(0.92, 0.88, 0.86), rough=0.85, edge=0.006, bump=1.0),
    "LedgeStone": dict(tex="rough_concrete", size=1.23, tint=(0.95, 0.93, 0.90), rough=0.8, edge=0.008, bump=0.8),
    "RoomPaint": dict(tex="painted_plaster_wall", size=2.0, tint=(1.0, 0.80, 0.58), rough=0.85, edge=0.004, bump=0.5),
    "Floorboards": dict(tex="wood_floor", size=1.7, tint=(0.85, 0.72, 0.6), rough=0.5, edge=0.002, bump=0.6),
    "Snow": dict(tex="snow_02", size=2.0, tint=(1.0, 1.0, 1.0), rough=0.55, edge=0.002, bump=0.7, brightness=1.15),
    # painted wood trim: no scan, but a semi-gloss white with soft edges
    "WindowFrame": dict(color=(0.86, 0.86, 0.83), rough=0.32, edge=0.003, specular=0.5),
    # the pinecones (props.pinecone_mesh): same colours as props, with softly rounded woody edges
    "Pinecone": dict(color=(0.36, 0.19, 0.085), rough=0.8, edge=0.0008, specular=0.35),
    "PineconeUnder": dict(color=(0.14, 0.075, 0.035), rough=0.85, edge=0.0008, specular=0.3),
    "PineconeTip": dict(color=(0.33, 0.25, 0.17), rough=0.9, edge=0.0008, specular=0.3),
    "PineconeTip1": dict(color=(0.42, 0.35, 0.27), rough=0.92, edge=0.0008, specular=0.3),
    "PineconeTip2": dict(color=(0.25, 0.15, 0.085), rough=0.85, edge=0.0008, specular=0.3),
}
GLASS = ("WindowGlass",)               # real thin glass: reflections of the sky and the lights


_roots = {}


def _tex_root(cache):
    """<cache>/textures if Kit may write there, else a folder in the container's temp dir (the
    textures then download again after a restart, but the set still looks right)."""
    if cache not in _roots:
        import tempfile
        root = os.path.join(cache, "textures")
        try:
            os.makedirs(root, exist_ok=True)
            ok = os.access(root, os.W_OK)
        except OSError:
            ok = False
        _roots[cache] = root if ok else os.path.join(tempfile.gettempdir(), "microduck_choir", "textures")
    return _roots[cache]


def _tex_dir(cache, tex):
    return os.path.join(_tex_root(cache), tex)


def _files(cache, tex):
    d = _tex_dir(cache, tex)
    return {k: os.path.join(d, f"{tex}_{k}_{RES}.jpg") for k in MAPS}


_fetching = {}                         # tex -> "busy" | "ok" | "failed"
_lock = threading.Lock()


def ready(cache, tex):
    """Are this set's diffuse, normal and roughness maps on disk? Starts the download if not
    (one thread per set, once per session). AO is optional."""
    f = _files(cache, tex)
    if _fetching.get(tex) == "busy":              # still downloading (the AO map comes last)
        return False
    if all(os.path.isfile(f[k]) for k in ("diff", "nor_gl", "rough")):
        return True
    with _lock:
        if _fetching.get(tex) in ("busy", "failed"):
            return False
        _fetching[tex] = "busy"
    threading.Thread(target=_fetch, args=(cache, tex), name=f"photoreal {tex}", daemon=True).start()
    return False


def status():
    return dict(_fetching)


UA = "MicroduckChoir/0.11 (Isaac Sim extension)"    # Poly Haven's API refuses Python's default agent


def _req(url):
    return urllib.request.Request(url, headers={"User-Agent": UA})


def _fetch(cache, tex):
    import json
    try:
        with urllib.request.urlopen(_req(API + tex), timeout=20) as r:
            info = json.load(r)
        d = _tex_dir(cache, tex)
        os.makedirs(d, exist_ok=True)
        for k, key in MAPS.items():
            out = _files(cache, tex)[k]
            if os.path.isfile(out):
                continue
            try:
                url = info[key][RES]["jpg"]["url"]
            except KeyError:
                if k == "ao":
                    continue
                raise
            tmp = out + ".part"
            with urllib.request.urlopen(_req(url), timeout=60) as r, open(tmp, "wb") as f:
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
            os.replace(tmp, out)
        _fetching[tex] = "ok"
    except Exception:  # noqa: BLE001  (offline, renamed set: keep the flat colour)
        _fetching[tex] = "failed"


def _asset(sh, name, path, raw):
    a = sh.CreateInput(name, Sdf.ValueTypeNames.Asset)
    a.Set(Sdf.AssetPath(path))
    if raw:
        a.GetAttr().SetColorSpace("raw")


def _shader(st, mat_path, mdl, sub):
    sh = UsdShade.Shader.Define(st, f"{mat_path}/{MDL_NAME}")
    sh.SetSourceAsset(Sdf.AssetPath(mdl), "mdl")
    sh.SetSourceAssetSubIdentifier(sub, "mdl")
    sh.CreateOutput("out", Sdf.ValueTypeNames.Token)
    return sh


def _connect(mat, sh):
    for out in ("surface", "displacement", "volume"):
        mat.CreateOutput(f"mdl:{out}", Sdf.ValueTypeNames.Token).ConnectToSource(sh.ConnectableAPI(), "out")


def _scale(st, size):
    """OmniPBR's tiling for a texture `size` metres wide, in world space (stage units)."""
    mpu = UsdGeom.GetStageMetersPerUnit(st) or 1.0
    s = mpu / max(size, 1e-3)
    return Gf.Vec2f(s, s)


def _omnipbr(st, mat, recipe, files):
    sh = _shader(st, str(mat.GetPath()), "OmniPBR.mdl", "OmniPBR")
    f, B, F, C = sh.CreateInput, Sdf.ValueTypeNames.Bool, Sdf.ValueTypeNames.Float, Sdf.ValueTypeNames.Color3f
    if files:
        _asset(sh, "diffuse_texture", files["diff"], False)
        _asset(sh, "reflectionroughness_texture", files["rough"], True)
        f("reflection_roughness_texture_influence", F).Set(1.0)
        _asset(sh, "normalmap_texture", files["nor_gl"], True)
        f("bump_factor", F).Set(float(recipe.get("bump", 1.0)))
        if os.path.isfile(files["ao"]):
            _asset(sh, "ao_texture", files["ao"], True)
            f("ao_to_diffuse", F).Set(1.0)
        f("diffuse_tint", C).Set(Gf.Vec3f(*recipe.get("tint", (1.0, 1.0, 1.0))))
        f("albedo_brightness", F).Set(float(recipe.get("brightness", 1.0)))
        f("project_uvw", B).Set(True)
        f("world_or_object", B).Set(True)
        f("texture_scale", Sdf.ValueTypeNames.Float2).Set(_scale(st, recipe["size"]))
    else:
        f("diffuse_color_constant", C).Set(Gf.Vec3f(*recipe["color"]))
    f("reflection_roughness_constant", F).Set(float(recipe.get("rough", 0.5)))
    f("specular_level", F).Set(float(recipe.get("specular", 0.5)))
    if recipe.get("edge"):
        f("round_edges_radius", F).Set(float(recipe["edge"]))
        f("round_edges_roundness", F).Set(1.0)
    _connect(mat, sh)


def _glass(st, mat):
    sh = _shader(st, str(mat.GetPath()), "OmniGlass.mdl", "OmniGlass")
    sh.CreateInput("glass_color", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.97, 0.99, 0.98))   # the faint green of float glass
    sh.CreateInput("glass_ior", Sdf.ValueTypeNames.Float).Set(1.52)
    sh.CreateInput("frosting_roughness", Sdf.ValueTypeNames.Float).Set(0.0)
    sh.CreateInput("thin_walled", Sdf.ValueTypeNames.Bool).Set(False)
    _connect(mat, sh)


def _mark(mat, value):
    mat.GetPrim().CreateAttribute(MARK, Sdf.ValueTypeNames.String, custom=True).Set(value)


def _marked(mat):
    a = mat.GetPrim().GetAttribute(MARK)
    return a.Get() if a and a.HasAuthoredValue() else None


def apply(st, root, cache):
    """Give every set material whose textures are ready its MDL (idempotent: a material already
    done with the same recipe is left alone). Returns (done, waiting) counts."""
    done = waiting = 0
    for name, recipe in RECIPES.items():
        mat = UsdShade.Material(st.GetPrimAtPath(f"{root}{LOOKS}/{name}"))
        if not mat:
            continue
        tex = recipe.get("tex")
        files = None
        if tex:
            if not ready(cache, tex):
                waiting += _fetching.get(tex) == "busy"
                continue
            files = _files(cache, tex)
        key = repr(sorted(recipe.items())) + (" ao" if files and os.path.isfile(files["ao"]) else "")
        if _marked(mat) != key:
            _omnipbr(st, mat, recipe, files)
            _mark(mat, key)
        done += 1
    for name in GLASS:
        mat = UsdShade.Material(st.GetPrimAtPath(f"{root}{LOOKS}/{name}"))
        if mat and _marked(mat) != "glass":
            _glass(st, mat)
            _mark(mat, "glass")
        done += bool(mat)
    return done, waiting


def strip(st, root):
    """Back to the flat UsdPreviewSurface look: remove every MDL this module added."""
    for name in list(RECIPES) + list(GLASS):
        prim = st.GetPrimAtPath(f"{root}{LOOKS}/{name}")
        if not prim or not prim.GetAttribute(MARK):
            continue
        for out in ("surface", "displacement", "volume"):
            if prim.GetAttribute(f"outputs:mdl:{out}"):
                prim.RemoveProperty(f"outputs:mdl:{out}")
        if st.GetPrimAtPath(f"{prim.GetPath()}/{MDL_NAME}"):
            st.RemovePrim(f"{prim.GetPath()}/{MDL_NAME}")
        prim.RemoveProperty(MARK)
