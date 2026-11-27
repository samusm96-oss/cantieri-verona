# Cantieri Verona

Tracker civico delle opere pubbliche del Comune di Verona: tutti gli interventi del
Programma triennale dei lavori pubblici 2026-2028, con costi, annualità, CUP e responsabili.

Progetto indipendente, non affiliato al Comune di Verona.

**Sito:** https://samusm96-oss.github.io/cantieri-verona/

## Struttura

```
data/raw/scheda_d_2026_2028.md   Scheda D del programma 2026-2028 (fonte primaria)
data/raw/scheda_d_2025_2027.md   Scheda D del programma 2025-2027 (per il confronto)
data/raw/opencup.tsv             schede OpenCUP: anno del CUP, costo, finanziamento, luogo
data/raw/edifici_osm.json        sagome OpenStreetMap degli 8 edifici evidenziati sulla mappa
data/raw/anac_*.{csv,json}       ANAC: CIG collegati ai CUP, avvisi, aggiudicazioni, contratti, SAL, sospensioni
data/raw/circoscrizioni_osm.json confini delle 8 circoscrizioni (OSM); comune_istat.json confine comunale
scripts/build_data.py            parsing, confronti, categorie, circoscrizioni, controlli dei totali
scripts/geocode.py               coordinate per la mappa (Nominatim, da lanciare in locale)
data/programma_2026_2028.csv     dataset pulito (riusabile da chiunque)
web/                             sito statico: index.html + data.json (+ MapLibre in vendor/)
tests/                           pytest
```

```bash
python3 scripts/build_data.py          # rigenera CSV e JSON, verifica i totali
python3 scripts/geocode.py             # facoltativo: coordinate per la mappa (serve internet)
python3 scripts/build_data.py          # unisce le coordinate
python3 -m http.server 8000 -d web     # http://localhost:8000
python3 -m pytest -q tests
```

## Cosa calcola

- **Da quando è in programma**: l'anno nel codice CUI (L + codice fiscale + anno + progressivo).
- **Confronto con il 2025-2027**: abbinamento per CUI, oppure per CUP quando un'opera ha cambiato CUI
  ma il CUP identifica un solo intervento (es. Torre del Mastio). Da qui costi cambiati e fondi rinviati.
- **Fondi rinviati**: stima prudente. È la quota che il programma precedente metteva entro il 2026 e
  che ora compare in più dal 2027 in poi; ciò che è stato speso nel 2025 sparisce dal nuovo programma
  e non viene contato.
- **Non più nel programma**: interventi del 2025-2027 assenti nel 2026-2028. Il programma non dice se
  sono partiti, accorpati o abbandonati.
- **OpenCUP**: 51 schede consultate a mano il 26/11/2026; 4 pagine non erano disponibili e 10 CUP di
  manutenzioni generiche non sono stati consultati.

## Qualità dei dati

- Le somme per anno (2026, 2027, 2028) coincidono al centesimo con la Scheda A ufficiale:
  lo script si ferma con errore se non è così.
- 7 interventi hanno un costo totale superiore alla somma delle annualità (probabili quote già
  finanziate prima del 2026): sono segnalati nella pagina.
- Descrizioni abbreviate e categorie (assegnate da regole sulle parole chiave) vanno verificate
  sul PDF.

Fonte: Comune di Verona, Programma triennale dei lavori pubblici 2026/2028, 3ª variazione (16/06/2026).

## La mappa

`web/mappa.js` disegna la mappa con soli dati aperti, senza chiavi né account, ed è usato sia nella
pagina principale sia in `citta.html` (a tutto schermo, con pannello delle circoscrizioni e tour).

- **Base**: stile Positron di [OpenFreeMap](https://openfreemap.org) su dati OpenStreetMap, ridipinto in
  toni caldi e chiari perché i colori restino ai cantieri; ombreggiatura leggera del rilievo da
  [Mapterhorn](https://mapterhorn.com) (Torricelle e colline).
- **Solo il Comune, per circoscrizioni**: `web/territorio.json` (prodotto da `build_data.py`) contiene il
  confine ISTAT del Comune (`data/raw/comune_istat.json`, 1 gennaio 2026, da
  [openpolis/geojson-italy](https://github.com/openpolis/geojson-italy), CC BY) e le 8 circoscrizioni da
  OpenStreetMap (`data/raw/circoscrizioni_osm.json`, relazioni 6642354-6642361, ODbL), con quanti interventi
  e quanti euro le riguardano. La mappa parte dal Comune intero, colora le circoscrizioni per spesa
  (crema → rosso mattone) e ci entra al clic; fuori dal confine c'è un velo chiaro e la mappa non si sposta.
- **Cantieri**: gli interventi con un indirizzo sono cerchi con l'**area** proporzionale al costo
  (i grandi sotto i piccoli); quando un intervento riguarda un edificio preciso (Arena, Castelvecchio,
  Palazzo Barbieri, Arsenale, Teatro Romano, Forte San Procolo, Torre del Gardello, Arca di Mastino II)
  si colora la sua sagoma OSM (`data/raw/edifici_osm.json`). Colori per tipo di opera o per fondi rinviati.
- **Interazione**: nome e costo al passaggio del mouse, scheda al clic con il link all'elenco,
  tour tra i 10 cantieri più costosi.
- **Velocità**: stile, indice delle tile e territorio arrivano in parallelo; tutti gli strati sono nello
  stile fin dal primo disegno e le tile si scaricano solo dentro il riquadro del Comune.

## Il plastico del centro (pilota)

`web/plastico.html` mostra il centro storico come un plastico visto in obliquo, con i cantieri sopra.
È un'unica immagine grande (8000 px) disegnata in anticipo e tagliata in tessere zoomabili, come le
mappe di [Mini Cidades](https://miniworld.marceloeduardo.com), ma solo con dati aperti.

1. `data/raw/osm_centro.json.gz`: estratto Overpass di OpenStreetMap (edifici, strade, acqua, verde,
   alberi) del centro; `scripts/plastico/prepara.py` lo trasforma in `scena.geojson` (altezze da
   `height`/`building:levels`, altrimenti stimate; strade allargate secondo la classe; alberi nei parchi).
2. `scripts/plastico/render.py`: Blender 5.3 come modulo Python (`pip install bpy`), motore Cycles su
   CPU, camera ortografica inclinata di 45°, palette calda (coppi, pietra, Adige, verde). `tasselli.sh`
   disegna a 12 tasselli sovrapposti (la memoria non basta per 40 megapixel in un colpo) e
   `unisci.py` li unisce.
3. `scripts/plastico/tessere.py`: piramide Deep Zoom (DZI) in WebP; il sito la mostra con
   [OpenSeadragon](https://openseadragon.github.io) (in `web/vendor/`, licenza BSD).
4. `scripts/plastico/strati.py`: la camera è ortografica, quindi ogni punto (lon, lat, quota) va in un
   pixel con una trasformazione affine (`plastico/proiezione.json`); così cerchi dei cantieri e tetti
   degli edifici evidenziati cadono esattamente sul disegno.

## A che punto sono davvero (fasi ANAC)

Per ogni intervento con CUP, `build_data.py` cerca le procedure collegate nella banca dati dei contratti
pubblici ANAC e ne ricava la fase più avanzata documentata, con una frase e un colore:

| Fase | Quando |
|---|---|
| Solo nel programma | l'intervento non ha CUP |
| CUP, nessuna procedura | CUP presente, nessun CIG collegato; in rosso se il CUP è del 2023 o prima |
| In progettazione | incarichi tecnici (progettazione, sicurezza, indagini) affidati; in rosso se l'incarico principale è sospeso |
| Gara / procedura avviata | avviso per i lavori pubblicato, o CIG acquisito senza esito |
| Lavori | contratto dei lavori aggiudicato, iniziato o concluso |

I dati, consultati il 27/11/2026 e salvati in `data/raw/anac_*`:

1. **Abbinamento CIG-CUP**: dataset `cup` di [dati.anticorruzione.it](https://dati.anticorruzione.it/opendata)
   (7,2 milioni di righe): 12 dei 65 CUP hanno almeno un CIG, 16 in tutto.
2. **Avvisi**: [Piattaforma di pubblicità a valore legale](https://pubblicitalegale.anticorruzione.it)
   (dal 2024), cercati per CIG: oggetto, tipo di procedura, aggiudicatario, link ai documenti.
3. **Ciclo del contratto**: dataset `aggiudicazioni`, `aggiudicatari`, `avvio-contratto`,
   `stati-avanzamento`, `sospensioni`, `varianti`, `fine-contratto`, `collaudo` (file completi e
   aggiornamenti mensili fino a novembre 2026). Agli aggiudicatari è tolto il codice fiscale.

I file ANAC sono zip da 40-150 MB: sono stati letti in streaming e filtrati per CIG/CUP, tenendo
solo le righe pertinenti. Se un CUP è condiviso da più interventi, `anac_assegnazioni.json` dice a
quale lotto va ciascun CIG.

**Limiti**: lavori eseguiti dentro un accordo quadro con un altro CUP, o procedure in cui il CUP non è
stato indicato, non risultano. "Nessuna procedura" significa nessuna traccia pubblica collegata al
CUP, non per forza che nulla sia stato fatto.

## Prossimi passi

1. **Aggiornamento automatico**: rileggere ogni mese i file ANAC (escono aggiornamenti mensili) e le
   variazioni del programma, e pubblicare cosa è cambiato.
2. **Mappa**: 49 interventi collocati (27/11/2026). Mancano Caserma Rossani, Palazzo Erbisti, piscina
   Castagnetti e impianto Avesani, che Nominatim non trova: si possono aggiungere a mano in
   `data/raw/geocache.json`. Una correzione manuale è già lì: "Corso Castelvecchio" restituiva Corso Cavour.
3. **Storico più lungo**: aggiungere i programmi 2024-2026 e 2023-2025 (stessa struttura).
4. **Completare OpenCUP** per i CUP mancanti.

## Licenze

- Codice: MIT (vedi `LICENSE`).
- Dati: elaborazione di dati pubblici del Comune di Verona (programmi triennali dei lavori pubblici)
  di OpenCUP e dell'ANAC (open data, CC BY 4.0); citare le fonti originali in caso di riuso. Mappa: © OpenStreetMap contributors.

## Pubblicazione

A ogni push su `main`, GitHub Actions rigenera i dati, controlla che i totali tornino, lancia i test
e copia la cartella `web/` sul branch `gh-pages`, che GitHub Pages pubblica
(`.github/workflows/pages.yml`).
