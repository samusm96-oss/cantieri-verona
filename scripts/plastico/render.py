"""Plastico di Verona: da scena.geojson a un'immagine obliqua in stile plastico caldo (Blender/Cycles).

Uso: python3 render.py scena.geojson out.png LARGHEZZA_PX CAMPIONI [x0 y0 x1 y1 in frazioni per un ritaglio]
Scrive anche out.png.json con la trasformazione (lon, lat, quota) → pixel per gli strati sopra.
"""
import bpy, bmesh, json, math, sys, hashlib
import numpy as np
import shapely
from shapely.geometry import shape, Polygon, MultiPolygon, GeometryCollection
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

src, out = sys.argv[1], sys.argv[2]
W = int(sys.argv[3]); SAMPLES = int(sys.argv[4])
data = json.load(open(src))
LON0, LAT0 = data["origine"]
KX = 111320 * math.cos(math.radians(LAT0)); KY = 110540
xy = lambda lon, lat: ((lon - LON0) * KX, (lat - LAT0) * KY)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
srgb = lambda h: tuple(((int(h[i:i+2], 16) / 255) ** 2.2) for i in (1, 3, 5))
def mat(name, hexc, rough=0.85):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*srgb(hexc), 1); b.inputs["Roughness"].default_value = rough
    return m
TETTI = [mat(f"tetto{i}", c) for i, c in enumerate(["#c46a43", "#b85d3d", "#cf7d52", "#ad5638", "#d08c5e", "#bb6c4b", "#c97250"])]
MURI = [mat(f"muro{i}", c) for i, c in enumerate(["#e9dcc2", "#e2cfad", "#efe4cf", "#dcc7a2", "#e6d5bb", "#d9c4a6"])]
CHIESA_TETTO, CHIESA_MURO = mat("chiesa_t", "#9e5a3e"), mat("chiesa_m", "#e8d9bf")
ARENA_T, ARENA_M = mat("arena_t", "#dcb48f"), mat("arena_m", "#d7a884")
M = {"ground": mat("suolo", "#e2d6c1"), "water": mat("acqua", "#7fb3c9", 0.15), "green": mat("verde", "#a3c47f"),
     "road": mat("strada", "#efe8dc"), "square": mat("piazza", "#e9dcc4"), "tree": mat("albero", "#6e9a52"),
     "tree2": mat("albero2", "#7fa95e"), "sabbia": mat("sabbia", "#e7cfa6")}
pick = lambda lst, key: lst[int(hashlib.md5(str(key).encode()).hexdigest(), 16) % len(lst)]

def polys(g):
    if isinstance(g, Polygon): return [g]
    if isinstance(g, (MultiPolygon, GeometryCollection)): return [p for x in g.geoms for p in polys(x)]
    return []

class Mesh:
    """Accumula triangoli e pareti in un'unica mesh per materiale (molto più veloce di un oggetto per edificio)."""
    def __init__(self): self.v, self.f, self.m = [], [], []
    def tri(self, a, b, c, mi):
        n = len(self.v); self.v += [a, b, c]; self.f.append((n, n + 1, n + 2)); self.m.append(mi)
    def quad(self, a, b, c, d, mi):
        n = len(self.v); self.v += [a, b, c, d]; self.f.append((n, n + 1, n + 2, n + 3)); self.m.append(mi)
    def build(self, name, mats):
        me = bpy.data.meshes.new(name); me.from_pydata(self.v, [], self.f)
        for mt in mats: me.materials.append(mt)
        for p, mi in zip(me.polygons, self.m): p.material_index = mi
        me.validate(); me.update()
        ob = bpy.data.objects.new(name, me); scene.collection.objects.link(ob)
        return ob

def top_tris(p, z, mesh, mi):
    pm = shapely.transform(p, lambda c: np.column_stack([(c[:, 0] - LON0) * KX, (c[:, 1] - LAT0) * KY]))
    try:
        tris = shapely.constrained_delaunay_triangles(pm)
    except Exception:
        tris = shapely.delaunay_triangles(pm)
    for t in getattr(tris, "geoms", []):
        c = list(t.exterior.coords)[:3]
        a, b, cc = [(x, y, z) for x, y in c]
        # verso l'alto
        if (b[0] - a[0]) * (cc[1] - a[1]) - (b[1] - a[1]) * (cc[0] - a[0]) < 0: b, cc = cc, b
        mesh.tri(a, b, cc, mi)
    return pm

def walls(pm, z0, z1, mesh, mi):
    for r in [pm.exterior, *pm.interiors]:
        cs = list(r.coords)
        ccw = r.is_ccw
        for (x1, y1), (x2, y2) in zip(cs, cs[1:]):
            if ccw: mesh.quad((x1, y1, z0), (x2, y2, z0), (x2, y2, z1), (x1, y1, z1), mi)
            else: mesh.quad((x2, y2, z0), (x1, y1, z0), (x1, y1, z1), (x2, y2, z1), mi)

edif = Mesh(); flat = {k: Mesh() for k in ("water", "green", "road", "square", "sabbia")}
nT, nM = len(TETTI), len(MURI)
trees = []
for i, f in enumerate(data["features"]):
    p = f["properties"]; kind = p["kind"]
    if kind == "tree":
        trees.append((xy(*f["geometry"]["coordinates"]), p.get("r", 3))); continue
    g = shape(f["geometry"])
    for q in polys(g):
        if q.area < 1e-11: continue
        if kind == "building":
            h, z0 = max(p["height"], 2.5), p.get("min_height", 0)
            chiesa = p.get("tipo") in ("church", "cathedral", "chapel", "basilica")
            ti = nT + nM if chiesa else int(hashlib.md5(str(p["id"]).encode()).hexdigest(), 16) % nT
            mi = nT + nM + 1 if chiesa else nT + int(hashlib.md5((str(p["id"]) + "m").encode()).hexdigest(), 16) % nM
            if p.get("tipo") == "arena": ti, mi = nT + nM + 2, nT + nM + 3
            pm = top_tris(q, h, edif, ti)
            walls(pm, z0, h, edif, mi)
        else:
            z = {"water": 0.02, "green": 0.15, "road": 0.1, "square": 0.12, "sabbia": 0.3}[kind]
            top_tris(q, z, flat[kind], 0)
edif.build("edifici", TETTI + MURI + [CHIESA_TETTO, CHIESA_MURO, ARENA_T, ARENA_M])
for k, m in flat.items():
    if m.v: m.build(k, [M[k]])

# alberi: una chioma condivisa, istanze collegate
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1)
base = bpy.context.object; base.data.materials.append(M["tree"]); base.name = "chioma"
coll = scene.collection
for n, ((x, y), r) in enumerate(trees):
    o = base.copy() if n else base
    if n:
        o.data = base.data if n % 3 else base.data
        coll.objects.link(o)
    o.location = (x, y, r * 1.6 + 1.2); o.scale = (r, r, r * 0.9)
    if n % 4 == 0 and n:
        o.data = o.data.copy(); o.data.materials[0] = M["tree2"]

# suolo
bb = data["bbox"]; (x0, y0), (x1, y1) = xy(bb[0], bb[1]), xy(bb[2], bb[3])
bpy.ops.mesh.primitive_plane_add(size=1, location=((x0 + x1) / 2, (y0 + y1) / 2, 0))
pl = bpy.context.object; pl.scale = ((x1 - x0) * 1.6, (y1 - y0) * 1.6, 1); pl.data.materials.append(M["ground"])

# camera ortografica obliqua (45°), girata di AZ
TILT, AZ = math.radians(45), math.radians(data.get("azimut", -18))
cam = bpy.data.cameras.new("cam"); cam.type = "ORTHO"; cam.clip_end = 6000
camob = bpy.data.objects.new("cam", cam); coll.objects.link(camob); scene.camera = camob
cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
direction = Vector((math.sin(AZ) * math.sin(TILT), -math.cos(AZ) * math.sin(TILT), math.cos(TILT)))
camob.location = Vector((cx, cy, 0)) + direction * 2500
camob.rotation_euler = (TILT, 0, AZ)
# inquadratura: il riquadro interno (rientrato del 4%) occupa tutta l'immagine
inset = 0.04
corners = [Vector((x0 + (x1 - x0) * a, y0 + (y1 - y0) * b, 0)) for a in (inset, 1 - inset) for b in (inset, 1 - inset)]
bpy.context.view_layer.update()
R = camob.matrix_world.to_3x3()
loc = [R.transposed() @ (c - camob.location) for c in corners]
wx = max(v.x for v in loc) - min(v.x for v in loc); wy = max(v.y for v in loc) - min(v.y for v in loc)
H = int(W * wy / wx)
cam.ortho_scale = wx
scene.render.resolution_x, scene.render.resolution_y = W, H
if len(sys.argv) > 8:
    fx0, fy0, fx1, fy1 = map(float, sys.argv[5:9])
    scene.render.use_border = True; scene.render.use_crop_to_border = True
    scene.render.border_min_x, scene.render.border_min_y, scene.render.border_max_x, scene.render.border_max_y = fx0, fy0, fx1, fy1

# luce calda bassa da sud-ovest e cielo morbido
sun = bpy.data.lights.new("sole", "SUN"); sun.energy = 2.6; sun.color = (1.0, 0.92, 0.80); sun.angle = math.radians(4)
so = bpy.data.objects.new("sole", sun); coll.objects.link(so); so.rotation_euler = (math.radians(52), 0, math.radians(-35))
world = bpy.data.worlds.new("w"); scene.world = world; world.use_nodes = True
bg = world.node_tree.nodes["Background"]; bg.inputs[0].default_value = (0.80, 0.86, 0.96, 1); bg.inputs[1].default_value = 0.75

scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"; scene.cycles.samples = SAMPLES; scene.cycles.use_denoising = True
scene.cycles.max_bounces = 3; scene.cycles.diffuse_bounces = 2; scene.cycles.glossy_bounces = 1
scene.render.threads_mode = "AUTO"
scene.view_settings.view_transform = "Standard"; scene.view_settings.look = "None"
scene.view_settings.exposure = 0.1
scene.render.filepath = out
scene.render.image_settings.file_format = "PNG"
bpy.ops.render.render(write_still=True)

# trasformazione affine (x, y, z metri) → (u, v) pixel, con v dall'alto
def px(p):
    c = world_to_camera_view(scene, camob, Vector(p)); return (c.x * W, (1 - c.y) * H)
o, ex, ey, ez = px((0, 0, 0)), px((1, 0, 0)), px((0, 1, 0)), px((0, 0, 1))
json.dump({"origine": [LON0, LAT0], "kx": KX, "ky": KY, "px": [W, H],
           "affine": {"o": o, "x": [ex[0] - o[0], ex[1] - o[1]], "y": [ey[0] - o[0], ey[1] - o[1]], "z": [ez[0] - o[0], ez[1] - o[1]]}},
          open(out + ".json", "w"), indent=1)
print("fatto", W, H, "edifici tri", len(edif.f), "alberi", len(trees))
