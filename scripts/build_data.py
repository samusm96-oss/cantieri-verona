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
OUT_CSV = ROOT / "data" / "programma_2026_2028.csv"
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


def main() -> None:
    rows = parse()
    errors = check(rows)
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
        return float(v) if isinstance(v, Decimal) else v
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({
        "fonte": FONTE, "scheda_a": {k: float(v) for k, v in SCHEDA_A.items()},
        "interventi": [{k: j(v) for k, v in r.items()} for r in rows],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Scritti {OUT_CSV.relative_to(ROOT)} e {OUT_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
