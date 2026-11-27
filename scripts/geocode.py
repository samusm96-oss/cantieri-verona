"""Colloca gli interventi sulla mappa (da lanciare sul tuo computer, serve internet).

    python3 scripts/geocode.py            # geocodifica e scrive data/geo.json
    python3 scripts/build_data.py         # unisce le coordinate in web/data.json

Usa Nominatim (OpenStreetMap) rispettando le sue regole: un User-Agent che identifica
il progetto, al massimo una richiesta al secondo, e una cache locale così ogni indirizzo
viene chiesto una volta sola. Gli interventi diffusi ("varie vie", "territorio comunale",
una circoscrizione intera) non vengono collocati: sulla mappa sarebbero un punto falso.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "web" / "data.json"
CACHE = ROOT / "data" / "raw" / "geocache.json"
OUT = ROOT / "data" / "geo.json"
USER_AGENT = "cantieri-verona/0.1 (progetto civico; https://github.com/samusm96-oss/cantieri-verona)"
VERONA_VIEWBOX = "10.88,45.50,11.12,45.38"

# Interventi senza indirizzo utile su OpenCUP ma con un luogo riconoscibile nella descrizione.
# Chiave: espressione regolare sulla descrizione; valore: testo da cercare.
LUOGHI = {
    r"Arena": "Arena di Verona",
    r"Torre del Mastio": "Museo di Castelvecchio, Verona",
    r"Castelvecchio": "Castelvecchio, Verona",
    r"Forte Procolo": "Forte Procolo, Verona",
    r"nido Filastrocca": "Salita Santa Lucia, Verona",
    r"Arsenale|Ars District": "Arsenale, Verona",
    r"Caserma Rossani": "Caserma Rossani, Verona",
    r"Palazzo Erbisti": "Palazzo Erbisti, Verona",
    r"Palazzo Barbieri": "Palazzo Barbieri, Verona",
    r"Porta Nuova": "Porta Nuova, Verona",
    r"Porta Palio": "Porta Palio, Verona",
    r"campo concentramento Montorio": "Montorio, Verona",
    r"Villa Are": "Villa Are, Verona",
    r"Bosco Urbano.*Chievo": "Forte Chievo, Verona",
    r"Palaforum|AGSM Forum": "Piazzale Atleti Azzurri d'Italia, Verona",
    r"Piscina Castagnetti": "Piscina Castagnetti, Verona",
    r"Cavalcaferrovia Strada dell'Alpo": "Strada dell'Alpo, Verona",
    r"Cavalcaferrovia Strada Ca' Brusà": "Strada Ca' Brusà, Verona",
    r"Porta Vescovo": "Porta Vescovo, Verona",
    r"Rotatorie via Albere": "Via Albere, Verona",
    r"via Boscomantico": "Via Boscomantico, Verona",
    r"Viale Cardinale": "Via Camuzzoni, Verona",
    r"Gavagnin": "Via Montorio, Verona",
    r"via Montelungo": "Via Montelungo, Verona",
    r"Avesani": "Impianto sportivo Avesani, Verona",
    r"via Colombo \(Ascianghi\)": "Via Colombo, Verona",
    r"via Lanificio": "Via Lanificio, Montorio, Verona",
    r"Poiano": "Poiano, Verona",
}
DIFFUSO = re.compile(r"^(varie|via varie|territorio comunale|circoscrizion|muri di sostegno)", re.I)
# Opere lineari (piste ciclabili, itinerari): un punto solo sarebbe fuorviante
LINEARE = re.compile(r"itinerario ciclabile|collegamento ciclabile|pista ciclabile|percorso delle mura|cinta magistrale", re.I)


def pulisci(loc: str) -> str:
    """Riduce un indirizzo OpenCUP a qualcosa che un geocoder capisce."""
    loc = re.sub(r"[-,]?\s*Circoscrizion\S*\s*\d+\^?", "", loc, flags=re.I)
    loc = re.sub(r",?\s*Verona$", "", loc.strip(), flags=re.I)
    loc = re.sub(r"^Intersezione (tra )?", "", loc, flags=re.I)
    loc = re.split(r",| e ", loc)[0]          # "Cortile del Tribunale e Via Dante" → "Cortile del Tribunale"
    return loc.strip()


# Comuni confinanti: Nominatim a volte risponde con una via omonima appena fuori Verona
FUORI_COMUNE = re.compile(r"San Giovanni Lupatoto|San Martino Buon Albergo|Villafranca|Sona\b|Bussolengo|"
                          r"Pescantina|Negrar|Grezzana|Buttapietra|Castel d'Azzano|Lavagno|Zevio|San Pietro in Cariano", re.I)


def queries_for(r: dict) -> list[str]:
    """Query in ordine di affidabilità: prima il luogo noto citato nella descrizione
    (un monumento è più preciso di un indirizzo generico), poi l'indirizzo OpenCUP."""
    if LINEARE.search(r["descrizione"]):
        return []
    out = [q for pattern, q in LUOGHI.items() if re.search(pattern, r["descrizione"], re.I)][:1]
    oc = r.get("opencup") or {}
    loc = (oc.get("localizzazione") or "").strip()
    if loc and not DIFFUSO.search(loc):
        out.append(f"{pulisci(loc)}, Verona")
    return list(dict.fromkeys(out))


def query_for(r: dict) -> str | None:
    q = queries_for(r)
    return q[0] if q else None


def accettabile(hit: dict | None) -> bool:
    return bool(hit) and not FUORI_COMUNE.search(hit.get("label", ""))


def nominatim(q: str) -> dict | None:
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": q, "format": "jsonv2", "limit": 1, "viewbox": VERONA_VIEWBOX, "bounded": 1, "countrycodes": "it"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "it"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        res = json.load(resp)
    if not res:
        return None
    return {"lat": float(res[0]["lat"]), "lon": float(res[0]["lon"]), "label": res[0].get("display_name", "")}


def geocode(rows: list[dict], lookup=nominatim, cache: dict | None = None, pause: float = 1.1) -> dict:
    cache = {} if cache is None else cache
    out = {}
    for r in rows:
        for q in queries_for(r):
            if q not in cache:
                try:
                    cache[q] = lookup(q)
                except Exception as e:  # rete, limiti, risposta strana: si salta e si riprova al prossimo giro
                    print(f"  ! {q}: {e}", file=sys.stderr)
                    continue
                time.sleep(pause)
            hit = cache[q]
            if accettabile(hit):
                out[str(r["n"])] = {"lat": round(hit["lat"], 6), "lon": round(hit["lon"], 6), "query": q,
                                    "luogo": hit.get("label", "")}
                break
    return out


def main() -> None:
    rows = json.loads(DATA.read_text(encoding="utf-8"))["interventi"]
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    out = geocode(rows, cache=cache)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} interventi collocati su {len(rows)} → {OUT.relative_to(ROOT)}")
    print("Controlla i punti sulla mappa: un indirizzo ambiguo può finire nel posto sbagliato.")


if __name__ == "__main__":
    main()
