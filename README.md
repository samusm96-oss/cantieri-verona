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
data/raw/edifici_osm.json        sagome OpenStreetMap degli 8 edifici evidenziati in 3D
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

## Città in 3D

`web/mappa3d.js` costruisce la città in 3D con soli dati aperti, senza chiavi né account, ed è usato
sia dalla mappa nella pagina principale sia da `citta.html` (a tutto schermo, con il tour dei cantieri).

- **Base**: stile Liberty di [OpenFreeMap](https://openfreemap.org) su dati OpenStreetMap, ridipinto con
  una tavolozza chiara e calda; edifici OSM estrusi alla loro altezza, colorati dal chiaro allo scuro
  con l'altezza; boschi in volume.
- **Rilievo**: [Mapterhorn](https://mapterhorn.com) (formato Terrarium, tile da 512 px), una sola
  sorgente per rilievo e ombreggiatura, con esagerazione verticale 1,35 (Torricelle, Lessinia, Baldo).
- **Solo il Comune, per circoscrizioni**: `web/territorio.json` (prodotto da `build_data.py`) contiene il
  confine ISTAT del Comune (`data/raw/comune_istat.json`, 1 gennaio 2026, da
  [openpolis/geojson-italy](https://github.com/openpolis/geojson-italy), CC BY) e le 8 circoscrizioni da
  OpenStreetMap (`data/raw/circoscrizioni_osm.json`, relazioni 6642354-6642361, ODbL), con quanti interventi
  e quanti euro le riguardano. La mappa parte dal Comune intero, colora le circoscrizioni per spesa e ci
  entra al clic; fuori dal confine c'è un velo chiaro, le tile non si scaricano e la mappa non si sposta.
- **Velocità**: stile, indice delle tile e confine arrivano in parallelo; tutti gli strati (città,
  boschi, cantieri, rilievo, cielo) sono nello stile fin dal primo disegno, così la mappa carica una volta sola.
- **Cielo e luce**: tre luci del giorno (mattina, mezzogiorno, tramonto) con foschia all'orizzonte.
- **Tour**: volo tra i 10 cantieri più costosi con rotazione attorno a ciascuno; si ferma toccando la mappa.

- **Edifici evidenziati**: quando un intervento riguarda un edificio preciso (Arena, Castelvecchio,
  Palazzo Barbieri, Arsenale, Teatro Romano, Forte San Procolo, Torre del Gardello, Arca di Mastino II)
  si colora la sua sagoma OSM. Le altezze sono indicative: nessuno di questi elementi ha il tag
  `height` in OSM. Per aggiungerne uno, inserisci sagoma e numeri degli interventi in
  `data/raw/edifici_osm.json`.
- **Colonne**: gli altri interventi con un indirizzo diventano colonne alte 15 m + 60 m per milione di
  euro (scala lineare, così le altezze si confrontano onestamente). Interventi nello stesso punto
  diventano un'unica colonna.
- Su schermi stretti la mappa parte in 2D.

## Prossimi passi

1. **Gara e lavori**: collegare i CUP alla banca dati dei contratti pubblici ANAC (CIG, aggiudicazioni,
   stati di avanzamento). Il portale open data ANAC non era raggiungibile dall'ambiente di sviluppo.
2. **Mappa**: 49 interventi collocati (27/11/2026). Mancano Caserma Rossani, Palazzo Erbisti, piscina
   Castagnetti e impianto Avesani, che Nominatim non trova: si possono aggiungere a mano in
   `data/raw/geocache.json`. Una correzione manuale è già lì: "Corso Castelvecchio" restituiva Corso Cavour.
3. **Storico più lungo**: aggiungere i programmi 2024-2026 e 2023-2025 (stessa struttura).
4. **Completare OpenCUP** per i CUP mancanti.

## Licenze

- Codice: MIT (vedi `LICENSE`).
- Dati: elaborazione di dati pubblici del Comune di Verona (programmi triennali dei lavori pubblici)
  e di OpenCUP; citare le fonti originali in caso di riuso. Mappa: © OpenStreetMap contributors.

## Pubblicazione

A ogni push su `main`, GitHub Actions rigenera i dati, controlla che i totali tornino, lancia i test
e copia la cartella `web/` sul branch `gh-pages`, che GitHub Pages pubblica
(`.github/workflows/pages.yml`).
