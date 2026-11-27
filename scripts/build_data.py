"""Converte l'estratto della Scheda D in CSV/JSON puliti e verifica i totali.

    python scripts/build_data.py

Controlli (escono con errore se falliscono):
- somme per anno = importi della Scheda A per 1°, 2° e 3° anno
- somma del triennio = totale della Scheda A (che NON comprende le annualità
  successive al 2028 né eventuali quote già spese: il costo complessivo delle
  opere è più alto)
Le righe in cui le annualità non sommano al totale vengono solo segnalate:
può essere un dato reale del PDF (spese già sostenute, importi fuori programma)
o un errore di estrazione, da controllare sul documento.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "raw" / "scheda_d_2026_2028.md"
SRC_PREV = ROOT / "data" / "raw" / "scheda_d_2025_2027.md"
SRC_OPENCUP = ROOT / "data" / "raw" / "opencup.tsv"
SRC_GEO = ROOT / "data" / "geo.json"            # facoltativo, prodotto da scripts/geocode.py
SRC_EDIFICI = ROOT / "data" / "raw" / "edifici_osm.json"   # sagome OSM degli edifici interessati
SCHEDA_A_PREV = {"2025": Decimal("15749085.16"), "2026": Decimal("59373692.60"), "2027": Decimal("59942352.40")}
SRC_CIRC = ROOT / "data" / "raw" / "circoscrizioni_osm.json"   # confini delle 8 circoscrizioni (OSM)
SRC_COMUNE = ROOT / "data" / "raw" / "comune_istat.json"       # confine del Comune (ISTAT)
SRC_CIG_CUP = ROOT / "data" / "raw" / "anac_cig_cup.csv"           # ANAC: quali CIG per ogni CUP
SRC_PUBBL = ROOT / "data" / "raw" / "anac_pubblicita_legale.json"  # ANAC: avvisi pubblicati per CIG
SRC_FASI = ROOT / "data" / "raw" / "anac_fasi.json"                # ANAC: aggiudicazioni, contratti, SAL…
SRC_ASSEGN = ROOT / "data" / "raw" / "anac_assegnazioni.json"      # CIG di un CUP condiviso → intervento
ANAC_CONSULTATO = "2026-11-27"
ANNO_RIF = 2026   # anno del programma: un CUP del 2023 o prima senza procedure è fermo da 3+ anni
OUT_CSV = ROOT / "data" / "programma_2026_2028.csv"
OUT_TERR = ROOT / "web" / "territorio.json"
OUT_JSON = ROOT / "web" / "data.json"

# Totali ufficiali dalla Scheda A del programma (3ª variazione, 16/06/2026)
SCHEDA_A = {
    "totale": Decimal("101669905.05"),
    "2026": Decimal("21513699.06"),
    "2027": Decimal("48090593.99"),
    "2028": Decimal("32065612.00"),
}
FONTE = {
    "titolo": "Programma triennale dei lavori pubblici 2026/2028 – 3ª variazione (Scheda D)",
    "ente": "Comune di Verona",
    "data": "2026-06-16",
    "url": "https://www.comune.verona.it/ocmultibinary/download/22834/542271/3/"
           "8f1b2e15348d89dfc37ad1da201f59bd.pdf/file/All%2B51-2026%2BB%2BProgramma%2Bdei%2BLavori%2B26%2B28%2B3%2Bvar_signed.pdf",
}

# Categoria: prima regola che corrisponde (ordine importante)
CATEGORIE = [
    ("Mobilità e ciclabili", r"ciclab|ciclopedonal|rotatori|filoviar|semafor|segnaletica|sosta|parcheggio|PUMS|utenza debole"),
    ("Scuole e nidi", r"scuol|nido|nidi|primaria|infanzia|cortili scolastici|Coccinella|Filastrocca|educativo"),
    ("Sport", r"sportiv|piscina|palestra|Palaforum|AGSM Forum|Gavagnin|Spianà|De Stefani|Avesani|campi sintetici|spogliatoi"),
    ("Verde e ambiente", r"verde|verdi|forestazion|albero|Bosco|acque meteoriche"),
    ("Patrimonio storico e musei", r"Arena|Castelvecchio|Museo|Musei|Scavi|Torre|Arche|Teatro Romano|Mura|Forte|Forti|Cinta magistrale|Ponte Scaligero|Casa di Giulietta|Palazzo Erbisti|strada romana|Arsenale|Ars District|campo concentramento"),
    ("Strade, ponti e marciapiedi", r"strad|marciapied|ponti|cavalcaferrovia|muri di sostegno|circolazione|barriere architettoniche|via "),
    ("Edifici comunali e impianti", r".*"),
]


def num(s: str) -> Decimal:
    s = s.strip()
    return Decimal(s.replace(".", "").replace(",", ".")) if s not in ("", "—") else Decimal(0)


def circoscrizioni(desc: str) -> list[str]:
    # "Circ. 1^ e 6^ 2026", "Circ. 1-2-3-6", "(Circ. 7^)": l'anno che segue non va preso
    m = re.search(r"Circ\.\s*((?:\d\^?\s*(?:e|-)\s*)*\d\^?)", desc)
    if m:
        return sorted(set(re.findall(r"\d", m.group(1))), key=int)
    if re.search(r"Circoscrizion", desc, re.I):
        return ["tutte"]
    return []


# Luoghi della Circoscrizione 1 (Centro storico) riconoscibili nell'indirizzo OpenCUP
CENTRO_STORICO = r"Piazza Br[aà]|Piazza Erbe|Corso Castelvecchio|Corso Cavour|Via Cappello|Arche Scaligere|Via Dante|Cortile del Tribunale|Mercato Vecchio|Regaste Redentore|Salita Santa Lucia"


def circoscrizioni_opencup(loc: str) -> list[str]:
    if not loc:
        return []
    m = re.findall(r"Circoscrizion[ei]\s*((?:\d\^?\s*(?:,|e)?\s*)+)", loc, re.I)
    if m:
        return sorted(set(re.findall(r"\d", " ".join(m))), key=int)
    if re.search(CENTRO_STORICO, loc, re.I):
        return ["1"]
    return []


def categoria(desc: str) -> str:
    for nome, pattern in CATEGORIE:
        if re.search(pattern, desc, re.I):
            return nome
    raise AssertionError


def parse() -> list[dict]:
    rows = []
    for line in SRC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        n, cui, cup, desc, prio, tot, rip, rup = cells
        m = re.match(r"(.+?) / (.+?) / (.+?) \((.+?)\)$", rip)
        if not m:
            raise ValueError(f"riga {n}: ripartizione non leggibile: {rip}")
        a26, a27, a28, succ = (num(x) for x in m.groups())
        rows.append({
            "n": int(n), "cui": cui, "cup": "" if cup == "—" else cup, "descrizione": desc,
            "priorita": "" if prio == "—" else int(prio), "importo_totale": num(tot),
            "anno_2026": a26, "anno_2027": a27, "anno_2028": a28, "annualita_successive": succ,
            "rup": rup, "categoria": categoria(desc), "circoscrizioni": circoscrizioni(desc),
        })
    return rows


def parse_prev() -> list[dict]:
    out = []
    for line in SRC_PREV.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cui, cup, desc, tot, a25, a26, a27, succ = [c.strip() for c in line.strip().strip("|").split("|")]
        out.append({"cui": cui, "cup": "" if cup == "—" or not cup.startswith("I") else cup, "descrizione": desc,
                    "importo_totale": num(tot), "anno_2025": num(a25), "anno_2026": num(a26),
                    "anno_2027": num(a27), "annualita_successive": num(succ)})
    for anno in ("2025", "2026", "2027"):
        s_ = sum(r[f"anno_{anno}"] for r in out)
        if s_ != SCHEDA_A_PREV[anno]:
            raise SystemExit(f"Programma 2025-27, anno {anno}: {s_} ≠ Scheda A {SCHEDA_A_PREV[anno]}")
    return out


def parse_opencup() -> dict[str, dict]:
    out = {}
    for line in SRC_OPENCUP.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cup, stato, anno, costo, cop, loc, titolo = line.split("\t")
        out[cup] = {"stato": stato.title(), "anno_decisione": int(anno), "costo_cup": float(costo),
                    "copertura": cop.title(), "localizzazione": loc, "titolo_cup": titolo}
    return out


def anno_cui(cui: str) -> int | None:
    """Il CUI è L + codice fiscale (11 cifre) + anno di primo inserimento + progressivo."""
    m = re.match(r"^[LS]\d{11}(\d{4})\d{5}$", cui)
    return int(m.group(1)) if m else None


def enrich(rows: list[dict], prev: list[dict], opencup: dict[str, dict]) -> list[dict]:
    by_cui = {p["cui"]: p for p in prev}
    cup_count: dict[str, int] = {}
    for p in prev:
        if p["cup"]:
            cup_count[p["cup"]] = cup_count.get(p["cup"], 0) + 1
    by_cup = {p["cup"]: p for p in prev if p["cup"] and cup_count[p["cup"]] == 1}
    now_cup_count: dict[str, int] = {}
    for r in rows:
        if r["cup"]:
            now_cup_count[r["cup"]] = now_cup_count.get(r["cup"], 0) + 1
    matched = set()
    for r in rows:
        r["in_programma_dal"] = anno_cui(r["cui"])
        p = by_cui.get(r["cui"])
        if p is None and r["cup"] and now_cup_count[r["cup"]] == 1:
            p = by_cup.get(r["cup"])          # stessa opera con nuovo CUI (es. Torre del Mastio)
        if p:
            matched.add(p["cui"])
            r["prec"] = {"importo_totale": p["importo_totale"], "anno_2025": p["anno_2025"], "anno_2026": p["anno_2026"],
                         "anno_2027": p["anno_2027"], "cui": p["cui"]}
            r["delta_costo"] = r["importo_totale"] - p["importo_totale"]
            # Rinvio prudente: quanto il programma precedente metteva entro il 2026 e che ora compare
            # in più negli anni dal 2027 in poi. Un importo speso nel 2025 sparisce dal nuovo programma
            # e quindi non viene contato come rinviato.
            prima_entro_2026 = p["anno_2025"] + p["anno_2026"]
            calo_2026 = prima_entro_2026 - r["anno_2026"]
            dopo_ora = r["anno_2027"] + r["anno_2028"] + r["annualita_successive"]
            dopo_prima = p["anno_2027"] + p["annualita_successive"]
            r["rinvio_2026"] = max(Decimal(0), min(calo_2026, dopo_ora - dopo_prima))
        else:
            r["prec"] = None
            r["delta_costo"] = None
            r["rinvio_2026"] = Decimal(0)
        oc = opencup.get(r["cup"])
        r["opencup"] = oc
        if oc and not r["circoscrizioni"]:
            r["circoscrizioni"] = circoscrizioni_opencup(oc["localizzazione"])
            if r["circoscrizioni"]:
                r["circ_fonte"] = "OpenCUP"
        elif r["circoscrizioni"]:
            r["circ_fonte"] = "descrizione"
        # confronto col costo dichiarato al CUP solo se il CUP identifica un solo intervento
        if oc and now_cup_count[r["cup"]] == 1 and abs(Decimal(str(oc["costo_cup"])) - r["importo_totale"]) >= 1:
            r["delta_cup"] = r["importo_totale"] - Decimal(str(oc["costo_cup"]))
        r["stato_programma"] = ("nuovo nel 2026" if r["in_programma_dal"] == 2026 and not p
                                else "già nel programma precedente" if p else "non trovato nel 2025-27")
    usciti = [p for p in prev if p["cui"] not in matched]
    return usciti


def check(rows: list[dict]) -> list[str]:
    errors, warnings = [], []
    tri = sum(r["anno_2026"] + r["anno_2027"] + r["anno_2028"] for r in rows)
    if tri != SCHEDA_A["totale"]:
        errors.append(f"triennio {tri} ≠ Scheda A {SCHEDA_A['totale']} (diff {tri - SCHEDA_A['totale']})")
    for anno in ("2026", "2027", "2028"):
        s = sum(r[f"anno_{anno}"] for r in rows)
        if s != SCHEDA_A[anno]:
            errors.append(f"anno {anno}: {s} ≠ Scheda A {SCHEDA_A[anno]} (diff {s - SCHEDA_A[anno]})")
    for r in rows:
        parti = r["anno_2026"] + r["anno_2027"] + r["anno_2028"] + r["annualita_successive"]
        if parti != r["importo_totale"]:
            warnings.append(f"riga {r['n']}: annualità {parti} ≠ totale {r['importo_totale']} – {r['descrizione']}")
            r["nota"] = (f"Il costo totale supera di € {r['importo_totale'] - parti:,.2f} la somma delle annualità: "
                         "probabilmente una quota già finanziata o spesa prima del 2026. Da verificare.")
    ns = [r["n"] for r in rows]
    if ns != list(range(1, len(rows) + 1)):
        errors.append("numerazione righe non continua")
    for w in warnings:
        print("  ATTENZIONE", w)
    return errors


def territorio(rows: list[dict]) -> dict:
    """Confine del Comune e le 8 circoscrizioni, con quanti interventi e quanti euro le riguardano.

    Un intervento che tocca più circoscrizioni conta in ognuna; quelli «diffusi su tutta la città»
    sono tenuti a parte (chiave "tutte")."""
    raw = json.loads(SRC_CIRC.read_text(encoding="utf-8"))["circoscrizioni"]
    feats = []
    for c in sorted(raw, key=lambda c: int(c["c"])):
        p = c["p"]
        ring = [[round(10.8 + p[i] / 1e5, 5), round(45.3 + p[i + 1] / 1e5, 5)] for i in range(0, len(p), 2)]
        if ring[0] != ring[-1]:
            raise SystemExit(f"circoscrizione {c['c']}: anello non chiuso")
        rs = [r for r in rows if c["c"] in r["circoscrizioni"]]
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
                      "properties": {"c": c["c"], "nome": c["n"], "etichetta": c["l"], "interventi": len(rs),
                                     "importo": float(sum((r["importo_totale"] for r in rs), Decimal(0))),
                                     "ns": [r["n"] for r in rs]}})
    tutte = [r for r in rows if "tutte" in r["circoscrizioni"]]
    comune = json.loads(SRC_COMUNE.read_text(encoding="utf-8"))["anello"]
    return {"fonte": "Circoscrizioni: © OpenStreetMap (ODbL). Confine comunale: ISTAT, via openpolis/geojson-italy (CC BY).",
            "comune": {"type": "Polygon", "coordinates": [comune]},
            "circoscrizioni": {"type": "FeatureCollection", "features": feats},
            "tutte": {"interventi": len(tutte), "importo": float(sum((r["importo_totale"] for r in tutte), Decimal(0)))}}


# Fasi, dalla meno alla più avanzata; livello = colore del cartellino nel sito
FASI = ["programma", "cup", "procedura", "progettazione", "gara", "lavori", "conclusi"]


def _data_it(d: str | None) -> str:
    return f"{d[8:10]}/{d[5:7]}/{d[0:4]}" if d else ""


def anno_cup(cup: str) -> int | None:
    """Nel CUP le cifre 5-6 sono l'anno di generazione (es. I32F25000470004 → 2025)."""
    return 2000 + int(cup[4:6]) if cup and len(cup) == 15 and cup[4:6].isdigit() else None


def carica_anac() -> tuple[dict, dict, dict, dict]:
    per_cup: dict[str, list[str]] = {}
    for line in SRC_CIG_CUP.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or line.startswith("cig;"):
            continue
        cig, cup = line.split(";")
        per_cup.setdefault(cup, []).append(cig)
    avvisi = json.loads(SRC_PUBBL.read_text(encoding="utf-8"))["avvisi"]
    fasi = json.loads(SRC_FASI.read_text(encoding="utf-8"))
    assegn = {k: v for k, v in json.loads(SRC_ASSEGN.read_text(encoding="utf-8"))["cig"].items()}
    return per_cup, avvisi, fasi, assegn


def procedura(cig: str, avvisi: dict, fasi: dict) -> dict:
    """Riassunto di un CIG: che cosa è, a chi è andato, a che punto è."""
    av = avvisi.get(cig) or []
    nature = {it["n"] for a in av for it in a["i"]}
    natura = "Lavori" if "Lavori" in nature else ("Servizi" if "Servizi" in nature else (next(iter(nature)) if nature else None))
    agg = fasi["aggiudicazioni"].get(cig)
    oggetto = av[0]["x"] if av else None
    link = next((a["l"] for a in av if a.get("l")), None)
    if link and link.startswith("ttps://"):
        link = "h" + link
    sosp = fasi["sospensioni"].get(cig) or []
    aperta = next((x for x in sosp if not x["al"]), None)
    return {
        "cig": cig, "natura": natura, "oggetto": oggetto,
        "avviso": av[0]["d"] if av else None, "tipo_avviso": av[0]["t"] if av else None,
        "aggiudicata": agg["data"] if agg else None, "importo": agg["importo"] if agg else None,
        "ribasso": agg["ribasso"] if agg else None,
        "aggiudicatari": fasi["aggiudicatari"].get(cig) or (av[0]["i"][0]["a"] if av and av[0]["i"] else []),
        "stipula": (fasi["avvio"].get(cig) or {}).get("stipula"), "inizio": (fasi["avvio"].get(cig) or {}).get("inizio"),
        "sal": fasi["avanzamento"].get(cig) or [], "fine": fasi["fine"].get(cig), "collaudo": fasi["collaudo"].get(cig),
        "sospesa_dal": aperta["dal"] if aperta else None, "motivo_sospensione": aperta["motivo"] if aperta else None,
        "link": link, "anac": f"https://pubblicitalegale.anticorruzione.it/?cig={cig}",
    }


def fase(r: dict, procs: list[dict]) -> dict:
    """La fase più avanzata documentata per un intervento, in una frase."""
    if not r["cup"]:
        return {"codice": "programma", "livello": "n", "testo": "Solo nel programma: nessun CUP"}
    a = anno_cup(r["cup"])
    if not procs:
        vecchio = a is not None and a <= ANNO_RIF - 3
        return {"codice": "cup", "livello": "ritardo" if vecchio else "attesa",
                "testo": f"CUP del {a}, nessuna gara o incarico collegato in ANAC"}
    lav = [p for p in procs if p["natura"] == "Lavori"]
    serv = [p for p in procs if p["natura"] != "Lavori" and p["aggiudicata"]]
    if any(p["fine"] or p["collaudo"] for p in lav):
        return {"codice": "conclusi", "livello": "ok", "testo": "Lavori conclusi"}
    if any(p["aggiudicata"] for p in lav):
        p = max((p for p in lav if p["aggiudicata"]), key=lambda p: p["aggiudicata"])
        t = f"Lavori iniziati il {_data_it(p['inizio'])}" if p["inizio"] else f"Lavori affidati il {_data_it(p['aggiudicata'])}"
        return {"codice": "lavori", "livello": "ok", "testo": t}
    if lav:
        p = max(lav, key=lambda p: p["avviso"] or "")
        return {"codice": "gara", "livello": "ok", "testo": f"Gara dei lavori avviata il {_data_it(p['avviso'])}"}
    if serv:
        principale = max(serv, key=lambda p: p["importo"] or 0)   # l'incarico più grande è la progettazione vera e propria
        if principale["sospesa_dal"]:
            return {"codice": "progettazione", "livello": "ritardo",
                    "testo": f"Progettazione sospesa dal {_data_it(principale['sospesa_dal'])} ({principale['motivo_sospensione'].lower()})"}
        p = max(serv, key=lambda p: p["aggiudicata"])
        return {"codice": "progettazione", "livello": "attesa", "testo": f"In progettazione: incarico affidato il {_data_it(p['aggiudicata'])}"}
    return {"codice": "procedura", "livello": "attesa", "testo": "Procedura avviata (CIG), esito non ancora pubblicato"}


def collega_anac(rows: list[dict]) -> None:
    per_cup, avvisi, fasi, assegn = carica_anac()
    for r in rows:
        cigs = [c for c in per_cup.get(r["cup"], []) if c not in assegn or r["n"] in assegn[c]]
        procs = sorted((procedura(c, avvisi, fasi) for c in cigs), key=lambda p: p["aggiudicata"] or p["avviso"] or "")
        r["procedure"] = procs
        r["fase"] = fase(r, procs)


def main() -> None:
    rows = parse()
    errors = check(rows)
    prev = parse_prev()
    opencup = parse_opencup()
    usciti = enrich(rows, prev, opencup)
    collega_anac(rows)
    geo = json.loads(SRC_GEO.read_text(encoding="utf-8")) if SRC_GEO.exists() else {}
    for r in rows:
        if str(r["n"]) in geo:
            r["geo"] = geo[str(r["n"])]
    edifici = []
    if SRC_EDIFICI.exists():
        by_n = {r["n"]: r for r in rows}
        for e in json.loads(SRC_EDIFICI.read_text(encoding="utf-8"))["edifici"]:
            for n in e["interventi"]:
                if n not in by_n:
                    raise SystemExit(f"edifici_osm.json: intervento {n} inesistente")
                by_n[n]["edificio"] = e["chiave"]
            edifici.append({"chiave": e["chiave"], "nome": e["nome"], "osm": e["osm"], "altezza_m": e["altezza_m"],
                            "interventi": e["interventi"], "poligoni": e["poligoni"]})
        print(f"Edifici evidenziati: {len(edifici)} per {sum(len(e['interventi']) for e in edifici)} interventi")
    print(f"Confronto 2025-27: {sum(1 for r in rows if r['prec'])} interventi ritrovati, {len(usciti)} non più nel programma")
    print(f"OpenCUP: {sum(1 for r in rows if r['opencup'])} interventi con scheda")
    print(f"{len(rows)} interventi, totale € {sum(r['importo_totale'] for r in rows):,.2f}")
    if errors:
        for e in errors:
            print("  ERRORE", e)
        sys.exit(1)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    cols = ["n", "cui", "cup", "descrizione", "categoria", "circoscrizioni", "priorita", "importo_totale",
            "anno_2026", "anno_2027", "anno_2028", "annualita_successive", "rup", "nota"]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({**{k: r.get(k, "") for k in cols}, "circoscrizioni": " ".join(r["circoscrizioni"])})

    def j(v):
        if isinstance(v, Decimal):
            return float(v)
        if isinstance(v, dict):
            return {k: j(x) for k, x in v.items()}
        if isinstance(v, list):
            return [j(x) for x in v]
        return v
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({
        "fonte": FONTE, "scheda_a": {k: float(v) for k, v in SCHEDA_A.items()},
        "fonte_prec": {"titolo": "Programma triennale dei lavori pubblici 2025/2027 – 5ª variazione (Scheda D)",
                       "url": "https://www.comune.verona.it/ocmultibinary/download/9466/201222/16/f1f082a0500bd23568cb74bb04913b9d.pdf/file/Programma%2Btriennale%2Bllpp%2B25%2B27%2B5%2Bvariazione.pdf",
                       "scheda_a": {k: float(v) for k, v in SCHEDA_A_PREV.items()}},
        "opencup_consultato": "2026-11-26",
        "anac_consultato": ANAC_CONSULTATO,
        "interventi": [{k: j(v) for k, v in r.items()} for r in rows],
        "usciti": [{k: j(v) for k, v in u.items()} for u in sorted(usciti, key=lambda u: -u["importo_totale"])],
        "edifici": edifici,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    terr = territorio(rows)
    OUT_TERR.write_text(json.dumps(terr, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Scritti {OUT_CSV.relative_to(ROOT)}, {OUT_JSON.relative_to(ROOT)} e {OUT_TERR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
