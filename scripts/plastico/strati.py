"""Strati del plastico: cantieri e edifici evidenziati proiettati in pixel dell'immagine.

Uso: python3 strati.py proiezione.json scena.geojson data.json edifici_osm.json out.json
"""
import json, sys, re
proj, scena, D, E, out = [json.load(open(p)) for p in sys.argv[1:5]] + [sys.argv[5]]
A = proj["affine"]; LON0, LAT0 = proj["origine"]; KX, KY = proj["kx"], proj["ky"]
W, H = proj["px"]
def px(lon, lat, z=0.0):
    x, y = (lon - LON0) * KX, (lat - LAT0) * KY
    return [round(A["o"][0] + A["x"][0] * x + A["y"][0] * y + A["z"][0] * z, 1),
            round(A["o"][1] + A["x"][1] * x + A["y"][1] * y + A["z"][1] * z, 1)]
bb = scena["bbox"]
dentro = lambda lon, lat: bb[0] <= lon <= bb[2] and bb[1] <= lat <= bb[3]

# altezza usata nel disegno per ciascun edificio OSM (way/relation id)
alt = {}
for f in scena["features"]:
    p = f["properties"]
    if p["kind"] == "building": alt[p["id"]] = p["height"]

# l'Arena nel disegno è a gradoni: si evidenzia il suo contorno esterno, in cima al primo gradone
arena_ext = next((f for f in scena["features"] if f["properties"].get("id") == "arena24"), None)
edifici = []
for e in E["edifici"]:
    if e["chiave"] == "arena" and arena_ext:
        g = arena_ext["geometry"]; ring = (g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0])
        edifici.append({"chiave": "arena", "nome": e["nome"], "interventi": e["interventi"], "altezza": 24,
                        "poligoni": [{"tetto": [px(*c, 24) for c in ring], "base": [px(*c, 0) for c in ring]}]})
        continue
    ids = [int(re.sub(r"\D", "", s)) for s in e["osm"]]
    h = max([alt.get(i, 0) for i in ids] or [0]) or e["altezza_m"]
    polys = []
    for poly in e["poligoni"]:
        ring = poly[0]
        if not any(dentro(*c) for c in ring): continue
        polys.append({"tetto": [px(*c, h) for c in ring], "base": [px(*c, 0) for c in ring]})
    if polys:
        edifici.append({"chiave": e["chiave"], "nome": e["nome"], "interventi": e["interventi"], "altezza": h, "poligoni": polys})

punti = {}
for r in D["interventi"]:
    g = r.get("geo")
    if not g or r.get("edificio") or not dentro(g["lon"], g["lat"]): continue
    k = f'{g["lat"]:.5f},{g["lon"]:.5f}'
    punti.setdefault(k, {"px": px(g["lon"], g["lat"], 0), "interventi": []})["interventi"].append(r["n"])

json.dump({"px": [W, H], "edifici": edifici, "punti": list(punti.values()), "bbox": bb}, open(out, "w"), separators=(",", ":"))
print("edifici", len(edifici), [e["chiave"] for e in edifici], "punti", len(punti))
