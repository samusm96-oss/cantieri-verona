"""Unisce i tasselli in plastico.png usando le frazioni di bordo (robusto a ±1 px di arrotondamento)."""
import json, glob
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
W, Hreq, C, R = 8000, 4970, 4, 3
Hact = json.load(open("tasselli/t_0_0.png.json"))["px"][1]
out = Image.new("RGB", (W, Hact), (226, 214, 193))
righe = [l.split() for l in open("tasselli/fatti.txt") if l[0].isdigit()]
for r, c, x0, x1, y0, y1, _ in righe:
    r, c, x0, x1, y0, y1 = int(r), int(c), int(x0), int(x1), int(y0), int(y1)
    im = Image.open(f"tasselli/t_{r}_{c}.png").convert("RGB")
    X = round(x0 / W * W); Y = round(y0 / Hreq * Hact)
    # nucleo del tassello (senza sovrapposizione), in coordinate dell'immagine finale
    cx0, cx1 = c * W // C, (c + 1) * W // C
    cy0, cy1 = round(r * Hreq // R / Hreq * Hact), round((r + 1) * Hreq // R / Hreq * Hact) if r < R - 1 else Hact
    box = (cx0 - X, cy0 - Y, min(im.width, cx1 - X), min(im.height, cy1 - Y))
    out.paste(im.crop(box), (cx0, cy0))
out.save("plastico.png")
json.dump(json.load(open("tasselli/t_0_0.png.json")), open("plastico.png.json", "w"), indent=1)
print("unito", out.size, len(righe), "tasselli")
