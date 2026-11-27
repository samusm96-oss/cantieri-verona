"""Piramide Deep Zoom (DZI) in WebP da un'immagine grande. Uso: python3 tessere.py in.png cartella_out [lato=510]"""
import sys, os, math
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
src, outdir = sys.argv[1], sys.argv[2]; T = int(sys.argv[3]) if len(sys.argv) > 3 else 510; OV = 1
im = Image.open(src).convert("RGB"); W, H = im.size
L = math.ceil(math.log2(max(W, H)))
os.makedirs(outdir + "/mappa_files", exist_ok=True)
lev = im; n = 0
for level in range(L, -1, -1):
    w, h = lev.size
    d = f"{outdir}/mappa_files/{level}"; os.makedirs(d, exist_ok=True)
    for ty in range(math.ceil(h / T)):
        for tx in range(math.ceil(w / T)):
            x0, y0 = max(tx * T - OV, 0), max(ty * T - OV, 0)
            x1, y1 = min((tx + 1) * T + OV, w), min((ty + 1) * T + OV, h)
            lev.crop((x0, y0, x1, y1)).save(f"{d}/{tx}_{ty}.webp", "WEBP", quality=80, method=4); n += 1
    if w == 1 and h == 1: break
    lev = lev.resize((max(1, math.ceil(w / 2)), max(1, math.ceil(h / 2))), Image.LANCZOS)
open(f"{outdir}/mappa.dzi", "w").write(f'<?xml version="1.0" encoding="UTF-8"?><Image xmlns="http://schemas.microsoft.com/deepzoom/2008" Format="webp" Overlap="{OV}" TileSize="{T}"><Size Width="{W}" Height="{H}"/></Image>')
im.resize((1600, round(1600 * H / W)), Image.LANCZOS).save(f"{outdir}/anteprima.webp", "WEBP", quality=82)
print("tessere", n, "livelli", L + 1, W, H)
