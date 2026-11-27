import sys
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_data as b  # noqa: E402
import geocode as g     # noqa: E402


def test_totali_ufficiali_coincidono():
    rows = b.parse()
    assert b.check(rows) == []
    assert len(rows) == 138


def test_programma_precedente_completo():
    prev = b.parse_prev()          # si ferma se le somme non tornano con la Scheda A
    assert len(prev) == 167


def test_anno_cui():
    assert b.anno_cui("L00215150236201900113") == 2019
    assert b.anno_cui("L00215150236202600004") == 2026
    assert b.anno_cui("—") is None


def test_circoscrizioni_dalla_descrizione():
    assert b.circoscrizioni("Rifacimenti strade e marciapiedi Circ. 1^ e 6^ 2026") == ["1", "6"]
    assert b.circoscrizioni("Interventi nidi e scuole, Circ. 1-2-3-6, AQ 2026-28") == ["1", "2", "3", "6"]
    assert b.circoscrizioni("Percorso protetto via Campagnole (Circ. 7^)") == ["7"]
    assert b.circoscrizioni("Abbattimento barriere architettoniche nelle Circoscrizioni 2026") == ["tutte"]
    assert b.circoscrizioni("Restauro Ponte Scaligero") == []


def test_circoscrizioni_da_opencup():
    assert b.circoscrizioni_opencup("CIRCOSCRIZIONI 1^, 6^ E 7^, VERONA") == ["1", "6", "7"]
    assert b.circoscrizioni_opencup("Piazza Brà, Verona") == ["1"]
    assert b.circoscrizioni_opencup("Via Gran Sasso") == []


def _row(**kw):
    base = {"n": 1, "cui": "L00215150236202400001", "cup": "", "descrizione": "x", "importo_totale": D(1000),
            "anno_2026": D(0), "anno_2027": D(0), "anno_2028": D(0), "annualita_successive": D(0),
            "circoscrizioni": []}
    base.update(kw)
    return base


def _prev(**kw):
    base = {"cui": "L00215150236202400001", "cup": "", "descrizione": "x", "importo_totale": D(1000),
            "anno_2025": D(0), "anno_2026": D(0), "anno_2027": D(0), "annualita_successive": D(0)}
    base.update(kw)
    return base


def test_rinvio_quando_i_fondi_slittano():
    r = _row(anno_2027=D(1000))
    b.enrich([r], [_prev(anno_2026=D(1000))], {})
    assert r["rinvio_2026"] == D(1000)


def test_nessun_rinvio_se_la_quota_2025_e_stata_spesa():
    # nel 2025-27: 400 nel 2025 e 600 nel 2026; ora restano 600 nel 2026 → i 400 sono usciti, non rinviati
    r = _row(anno_2026=D(600), importo_totale=D(1000))
    b.enrich([r], [_prev(anno_2025=D(400), anno_2026=D(600))], {})
    assert r["rinvio_2026"] == 0


def test_stessa_opera_con_nuovo_cui_ritrovata_dal_cup():
    r = _row(cui="L00215150236201900113", cup="I33G19000010001", importo_totale=D(2400))
    usciti = b.enrich([r], [_prev(cui="L00215150236202000037", cup="I33G19000010001", importo_totale=D(1400))], {})
    assert r["delta_costo"] == D(1000) and usciti == []


def test_cup_condiviso_non_usato_per_abbinare():
    r = _row(cui="L00215150236202600099", cup="I39D24000210006")
    prev = [_prev(cui="A", cup="I39D24000210006"), _prev(cui="B", cup="I39D24000210006")]
    usciti = b.enrich([r], prev, {})
    assert r["prec"] is None and len(usciti) == 2


def test_geocode_salta_opere_diffuse_e_lineari():
    assert g.query_for({"descrizione": "Itinerario ciclabile PUMS B11", "opencup": {"localizzazione": "Via X"}}) is None
    assert g.query_for({"descrizione": "Manutenzione", "opencup": {"localizzazione": "VARIE SCUOLE"}}) is None
    assert g.query_for({"descrizione": "Rotatoria", "opencup": {"localizzazione": "Intersezione tra via Ligabò, via Dal Vino"}}) == "via Ligabò, Verona"
    assert g.query_for({"descrizione": "Restauro Arena", "opencup": None}) == "Arena di Verona"


def test_geocode_usa_cache_e_non_ripete_richieste():
    calls = []
    def fake(q):
        calls.append(q)
        return {"lat": 45.44, "lon": 10.99, "label": q}
    rows = [{"n": 1, "descrizione": "Restauro Arena", "opencup": None},
            {"n": 2, "descrizione": "Arena: impianti", "opencup": None}]
    out = g.geocode(rows, lookup=fake, cache={}, pause=0)
    assert calls == ["Arena di Verona"] and set(out) == {"1", "2"}


def test_geocode_scarta_risultati_fuori_comune():
    rows = [{"n": 1, "descrizione": "Spogliatoi", "opencup": {"localizzazione": "Via Colombo"}}]
    fake = lambda q: {"lat": 45.38, "lon": 11.04, "label": "Via Cristoforo Colombo, San Giovanni Lupatoto, Verona"}
    assert g.geocode(rows, lookup=fake, cache={}, pause=0) == {}


def test_geocode_preferisce_il_monumento_all_indirizzo():
    r = {"descrizione": "Restauro Ponte Scaligero di Castelvecchio", "opencup": {"localizzazione": "Corso Castelvecchio"}}
    assert g.queries_for(r) == ["Castelvecchio, Verona", "Corso Castelvecchio, Verona"]


def test_edifici_evidenziati_coerenti():
    import json
    dati = json.loads((Path(__file__).resolve().parent.parent / "web" / "data.json").read_text(encoding="utf-8"))
    righe = {r["n"]: r for r in dati["interventi"]}
    assert len(dati["edifici"]) == 8
    for e in dati["edifici"]:
        assert e["poligoni"] and 0 < e["altezza_m"] < 100
        for poligono in e["poligoni"]:
            for anello in poligono:
                assert anello[0] == anello[-1], f"{e['nome']}: anello non chiuso"
                assert all(10.9 < x < 11.1 and 45.3 < y < 45.5 for x, y in anello)
        for n in e["interventi"]:
            assert righe[n]["edificio"] == e["chiave"]


def test_circoscrizioni_coprono_il_comune():
    rows = b.parse()
    b.enrich(rows, b.parse_prev(), b.parse_opencup())
    t = b.territorio(rows)
    cs = t["circoscrizioni"]["features"]
    assert [f["properties"]["c"] for f in cs] == [str(i) for i in range(1, 9)]
    for f in cs:
        ring = f["geometry"]["coordinates"][0]
        assert ring[0] == ring[-1] and len(ring) > 20
        x, y = f["properties"]["etichetta"]
        assert 10.85 < x < 11.15 and 45.33 < y < 45.56
    # ogni intervento con circoscrizioni precise è contato in ognuna delle sue
    attese = sum(len([c for c in r["circoscrizioni"] if c != "tutte"]) for r in rows)
    assert sum(f["properties"]["interventi"] for f in cs) == attese
