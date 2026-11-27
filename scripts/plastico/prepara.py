"""Dai dati Overpass (verona_centro.json) alla scena del plastico (scena.geojson)."""
import json, math, hashlib, random
from pathlib import Path
from shapely.geometry import Polygon, LineString, MultiPolygon, box, mapping, Point
from shapely.ops import unary_union, linemerge, polygonize
from shapely.validation import make_valid

BBOX = (10.9800, 45.4318, 11.0080, 45.4492)   # l'ansa dell'Adige con Castelvecchio, Arena, Teatro Romano, San Zeno escluso
LON0, LAT0 = 10.9935, 45.4405
KX = 111320 * math.cos(math.radians(LAT0)); KY = 110540
clip = box(*BBOX)
osm = json.load(open("osm_centro.json"))["elements"]

def ring(geom):
    return [(p["lon"], p["lat"]) for p in geom]

def poly_from_way(e):
    g = e.get("geometry") or []
    if len(g) < 4 or (g[0]["lon"], g[0]["lat"]) != (g[-1]["lon"], g[-1]["lat"]):
        return None
    p = make_valid(Polygon(ring(g)))
    return p if not p.is_empty else None

def poly_from_rel(e):
    outer = [LineString(ring(m["geometry"])) for m in e.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
    inner = [LineString(ring(m["geometry"])) for m in e.get("members", []) if m.get("role") == "inner" and m.get("geometry")]
    if not outer: return None
    po = unary_union(list(polygonize(linemerge(outer))))
    if inner:
        pi = unary_union(list(polygonize(linemerge(inner))))
        po = po.difference(pi)
    return make_valid(po) if not po.is_empty else None

def h_of(t, key):
    def num(v):
        try: return float(str(v).replace(",", ".").split()[0].rstrip("m"))
        except Exception: return None
    h = num(t.get("height")) or num(t.get("building:height"))
    lv = num(t.get("building:levels"))
    b = t.get("building", "yes")
    if not h and lv: h = lv * 3.3 + 1.5
    if not h:
        r = int(hashlib.md5(key.encode()).hexdigest(), 16) % 100 / 100
        h = {"church": 20, "cathedral": 26, "chapel": 9, "garage": 3.5, "garages": 3.5, "shed": 3, "roof": 4, "kiosk": 3,
             "tower": 30, "bell_tower": 45, "commercial": 15, "public": 16, "palace": 18, "civic": 15}.get(b, 11 + 6 * r)
    if t.get("man_made") == "tower" or t.get("tower:type") == "bell_tower": h = max(h, 35)
    mh = num(t.get("min_height")) or ((num(t.get("building:min_level")) or 0) * 3.3)
    return round(h, 1), round(mh or 0, 1)

WIDTH = {"motorway": 14, "trunk": 12, "primary": 10, "secondary": 9, "tertiary": 8, "unclassified": 6, "residential": 6,
         "living_street": 5, "service": 4, "pedestrian": 6, "footway": 2.5, "cycleway": 2.5, "path": 1.8, "steps": 2}
feats, roads, green, water, paved, trees = [], [], [], [], [], []
for e in osm:
    t = e.get("tags", {})
    if e["type"] == "node":
        if t.get("natural") == "tree": trees.append(Point(e["lon"], e["lat"]))
        continue
    g = poly_from_way(e) if e["type"] == "way" else poly_from_rel(e)
    if "building" in t and g is not None:
        g = g.intersection(clip)
        if g.is_empty: continue
        h, mh = h_of(t, str(e["id"]))
        feats.append({"type": "Feature", "properties": {"kind": "building", "height": h, "min_height": mh, "id": e["id"],
                      "nome": t.get("name"), "tipo": t.get("building")}, "geometry": mapping(g)})
    elif t.get("natural") == "water" or t.get("waterway") == "riverbank":
        if g is not None: water.append(g)
    elif t.get("leisure") in ("park", "garden", "pitch", "playground") or t.get("landuse") in ("grass", "park", "recreation_ground", "cemetery", "meadow", "forest", "village_green") or t.get("natural") in ("wood", "scrub", "grassland"):
        if g is not None: green.append((g, t))
    elif t.get("place") == "square" or "area:highway" in t or (t.get("highway") and t.get("area") == "yes"):
        if g is not None: paved.append(g)
    elif t.get("highway") and e["type"] == "way" and t["highway"] in WIDTH:
        if t.get("tunnel") in ("yes", "building_passage"): continue
        line = LineString(ring(e["geometry"]))
        roads.append(line.buffer(WIDTH[t["highway"]] / 2 / KX * 1.0, cap_style=1, join_style=1))

def add(kind, geoms):
    u = unary_union([make_valid(x) for x in geoms]).intersection(clip)
    if not u.is_empty:
        feats.append({"type": "Feature", "properties": {"kind": kind}, "geometry": mapping(u.simplify(0.000003))})
    return u

acqua = add("water", water)
add("square", paved)
verde = add("green", [g for g, _ in green])
add("road", roads)

# alberi: quelli mappati + alberi sparsi nei parchi e boschi (densità moderata, seme fisso)
random.seed(42)
for g, tg in green:
    g = g.intersection(clip)
    if g.is_empty or tg.get("leisure") == "pitch": continue
    area_m2 = g.area * KX * KY
    dens = 1 / 140 if tg.get("natural") == "wood" or tg.get("landuse") == "forest" else 1 / 320
    n = int(area_m2 * dens)
    minx, miny, maxx, maxy = g.bounds
    for _ in range(n * 3):
        if n <= 0: break
        p = Point(random.uniform(minx, maxx), random.uniform(miny, maxy))
        if g.contains(p): trees.append(p); n -= 1
edifici = unary_union([make_valid(Polygon(f["geometry"]["coordinates"][0])) if f["geometry"]["type"] == "Polygon" else make_valid(MultiPolygon([Polygon(p[0]) for p in f["geometry"]["coordinates"]])) for f in feats if f["properties"]["kind"] == "building"])
k = 0
for p in trees:
    if clip.contains(p) and not edifici.contains(p) and not acqua.contains(p):
        r = 2.6 + (int(hashlib.md5(f"{p.x}{p.y}".encode()).hexdigest(), 16) % 100) / 100 * 1.8
        feats.append({"type": "Feature", "properties": {"kind": "tree", "r": round(r, 2)}, "geometry": mapping(p)}); k += 1

json.dump({"type": "FeatureCollection", "origine": [LON0, LAT0], "bbox": list(BBOX), "azimut": 0, "features": feats}, open("scena.geojson", "w"))
from collections import Counter
print(Counter(f["properties"]["kind"] for f in feats), "alberi", k)
hs = sorted(f["properties"]["height"] for f in feats if f["properties"]["kind"] == "building")
print("altezze: mediana", hs[len(hs)//2], "max", hs[-5:])

# --- L'Arena: gradoni concentrici dal muro esterno alla platea, invece di un disco pieno -------------
from shapely import affinity
ARENA_IDS = {1248235437, 311873, 1248235494, 1248235495, 1248235508, 1248235509}
from shapely.geometry import shape as _shape
esterno = next((_shape(f["geometry"]) for f in feats if f["properties"].get("id") == 1248235437), None)
platea = None
for e in json.load(open(Path(__file__).resolve().parents[2] / "data" / "raw" / "edifici_osm.json"))["edifici"]:
    if e["chiave"] == "arena": platea = Polygon(e["poligoni"][0][0])
if esterno is not None and platea is not None:
    feats = [f for f in feats if f["properties"].get("id") not in ARENA_IDS]
    c = platea.centroid
    # anelli: (fattore di scala tra esterno e platea, altezza)
    passi = [(1.0, 24), (0.93, 21), (0.84, 17), (0.75, 13), (0.66, 9), (0.0, 0)]
    def anello(t):   # interpola tra il contorno esterno (t=1) e la platea (t=0) scalando attorno al centro
        sx = (platea.bounds[2] - platea.bounds[0]) / (esterno.bounds[2] - esterno.bounds[0])
        sy = (platea.bounds[3] - platea.bounds[1]) / (esterno.bounds[3] - esterno.bounds[1])
        return affinity.scale(esterno, xfact=sx + (1 - sx) * t, yfact=sy + (1 - sy) * t, origin=c)
    for (t1, h), (t2, _) in zip(passi, passi[1:]):
        g = anello(t1).difference(anello(t2) if t2 > 0 else platea)
        feats.append({"type": "Feature", "properties": {"kind": "building", "height": h, "min_height": 0, "id": f"arena{h}",
                      "tipo": "arena", "nome": "Arena di Verona"}, "geometry": mapping(g)})
    feats.append({"type": "Feature", "properties": {"kind": "sabbia"}, "geometry": mapping(platea)})
    json.dump({"type": "FeatureCollection", "origine": [LON0, LAT0], "bbox": list(BBOX), "azimut": 0, "features": feats}, open("scena.geojson", "w"))
    print("Arena a gradoni")
