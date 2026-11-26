# Cantieri Verona

Tracker civico delle opere pubbliche del Comune di Verona: tutti gli interventi del
Programma triennale dei lavori pubblici 2026-2028, con costi, annualità, CUP e responsabili.

Progetto indipendente, non affiliato al Comune di Verona.

## Struttura

```
data/raw/scheda_d_2026_2028.md   estratto della Scheda D dal PDF ufficiale (fonte primaria)
scripts/build_data.py            parsing, categorie, circoscrizioni e controlli dei totali
data/programma_2026_2028.csv     dataset pulito (riusabile da chiunque)
web/                             sito statico: index.html + data.json
```

```bash
python3 scripts/build_data.py          # rigenera CSV e JSON, verifica i totali
python3 -m http.server 8000 -d web     # http://localhost:8000
```

## Qualità dei dati

- Le somme per anno (2026, 2027, 2028) coincidono al centesimo con la Scheda A ufficiale:
  lo script si ferma con errore se non è così.
- 7 interventi hanno un costo totale superiore alla somma delle annualità (probabili quote già
  finanziate prima del 2026): sono segnalati nella pagina.
- Descrizioni abbreviate e categorie (assegnate da regole sulle parole chiave) vanno verificate
  sul PDF.

Fonte: Comune di Verona, Programma triennale dei lavori pubblici 2026/2028, 3ª variazione (16/06/2026).

## Prossimi passi

1. Stato di avanzamento per CUP dalle banche dati nazionali (OpenCUP, monitoraggio opere pubbliche, ANAC).
2. Storico: confronto con i programmi degli anni precedenti (opere che slittano, costi che cambiano).
3. Mappa degli interventi.
