/* Cantieri Verona – la mappa dei cantieri (2D).
 *
 * Solo dati aperti, nessuna chiave:
 *   - base: OpenFreeMap, stile Positron ridipinto, su dati OpenStreetMap
 *   - rilievo ombreggiato: Mapterhorn (formato Terrarium)
 *   - confine del Comune: ISTAT (via openpolis/geojson-italy); circoscrizioni: OpenStreetMap
 *   - cantieri: data.json e territorio.json di questo progetto
 *
 * Uso:  CantieriMappa.create(elemento, dati, opzioni) → Promise<controller>
 */
(function () {
  "use strict";

  const STYLE_URL = "https://tiles.openfreemap.org/styles/positron";
  const DEM_TILES = "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp";
  const DEM_ATTR = '<a href="https://mapterhorn.com/attribution" target="_blank" rel="noopener">Rilievo: © Mapterhorn</a>';
  const TERR_URL = "territorio.json";
  const BOLD = ["Noto Sans Bold"], REG = ["Noto Sans Regular"];

  const CAT_COLORS = {
    "Patrimonio storico e musei": "#b3263a", "Scuole e nidi": "#e0911c", "Sport": "#1f84b4",
    "Verde e ambiente": "#2f9a4a", "Mobilità e ciclabili": "#7051c4", "Strade, ponti e marciapiedi": "#55606e",
    "Edifici comunali e impianti": "#c2508f",
  };
  const RINVIO = { si: "#d63a2a", no: "#9aa4b1" };

  // Base chiara e calda: la mappa fa da sfondo, i colori sono dei cantieri
  const BASE = {
    background: "#f5f3ef", park: "#e4ecdc", landcover_wood: "#dde7d4", landuse_residential: "#efebe5",
    water: "#c7dbe8", waterway: "#b8d1e1", building: "#e6e1d9",
  };
  // Circoscrizioni: crema → arancio → rosso mattone, più scuro = più euro
  const RAMPA = ["#fbf0dc", "#e7a072", "#b8432f"];

  const sum = (a, f) => a.reduce((s, x) => s + f(x), 0);
  const bboxOf = ring => ring.reduce((b, [x, y]) => [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)], [180, 90, -180, -90]);
  const pad = (b, dx, dy) => [b[0] - dx, b[1] - dy, b[2] + dx, b[3] + dy];
  const mln = v => (v / 1e6).toLocaleString("it-IT", { maximumFractionDigits: 1, minimumFractionDigits: 1 }) + " mln €";

  async function getJSON(url, ms) {
    const ctrl = new AbortController(), t = setTimeout(() => ctrl.abort(), ms);
    try { const r = await fetch(url, { signal: ctrl.signal }); if (!r.ok) throw new Error(r.status); return await r.json(); }
    finally { clearTimeout(t); }
  }

  function restyle(style, tilejson, area) {
    style.layers = style.layers.filter(l => !/^(landcover_(ice|glacier)|boundary_|label_(country|state)|airport|highway-shield|road_shield)/.test(l.id));
    for (const l of style.layers) {
      if (l.id === "background") l.paint = { "background-color": BASE.background };
      else if (BASE[l.id] && l.type === "fill") l.paint = { ...l.paint, "fill-color": BASE[l.id] };
      else if (l.id === "waterway") l.paint = { ...l.paint, "line-color": BASE.waterway };
      if (l.type === "symbol" && l.paint?.["text-color"]) {
        l.paint = { ...l.paint, "text-color": /^label_(city|town)/.test(l.id) ? "#3b3631" : /^water/.test(l.id) ? "#55748f" : "#7d766d",
          "text-halo-color": "rgba(245,243,239,.9)", "text-halo-width": 1.4 };
      }
    }
    delete style.sources.ne2_shaded;
    const b = area ? pad(bboxOf(area.coordinates[0]), 0.02, 0.015) : null;
    if (tilejson && style.sources.openmaptiles) {
      style.sources.openmaptiles = { type: "vector", tiles: tilejson.tiles, minzoom: tilejson.minzoom ?? 0, maxzoom: tilejson.maxzoom ?? 14,
        attribution: style.sources.openmaptiles.attribution || tilejson.attribution, ...(b && { bounds: b }) };
    }
    // Rilievo solo come ombreggiatura leggera (Torricelle e colline), sotto strade ed edifici
    style.sources.dem = { type: "raster-dem", tiles: [DEM_TILES], encoding: "terrarium", tileSize: 512, maxzoom: 12, attribution: DEM_ATTR, ...(b && { bounds: b }) };
    const at = style.layers.findIndex(l => l.id === "waterway");
    style.layers.splice(at < 0 ? 1 : at, 0, {
      id: "ombreggiatura", type: "hillshade", source: "dem",
      paint: { "hillshade-exaggeration": 0.28, "hillshade-shadow-color": "#6d6458", "hillshade-highlight-color": "#ffffff", "hillshade-accent-color": "#8f8576" },
    });
    if (area) {
      for (const l of style.layers) {
        if (l.type !== "symbol" || l.source !== "openmaptiles") continue;
        l.filter = l.filter ? ["all", l.filter, ["within", area]] : ["within", area];
      }
    }
    return style;
  }

  const fallbackStyle = () => ({ version: 8, glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf", sources: {},
    layers: [{ id: "background", type: "background", paint: { "background-color": BASE.background } }] });

  const centroid = rings => {
    const r = rings[0]; let x = 0, y = 0;
    for (let i = 0; i < r.length - 1; i++) { x += r[i][0]; y += r[i][1]; }
    return [x / (r.length - 1), y / (r.length - 1)];
  };

  function buildData(D, mode) {
    const rows = D.interventi, byN = new Map(rows.map(r => [r.n, r]));
    const colorOf = rs => mode === "rinvio" ? (rs.some(r => r.rinvio_2026 > 0) ? RINVIO.si : RINVIO.no) : (CAT_COLORS[rs[0].categoria] || "#55606e");
    const groups = new Map();
    rows.filter(r => r.geo && !r.edificio).forEach(r => {
      const k = r.geo.lat.toFixed(5) + "," + r.geo.lon.toFixed(5);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    });
    const stops = [], punti = [], bld = [], labels = [];
    for (const rs of groups.values()) {
      const tot = sum(rs, r => r.importo_totale), c = [rs[0].geo.lon, rs[0].geo.lat];
      const nome = rs.length > 1 ? `${rs.length} interventi` : rs[0].descrizione;
      stops.push({ titolo: nome, ns: rs.map(r => r.n), tot, center: c, zoom: 16.4 });
      punti.push({ type: "Feature", geometry: { type: "Point", coordinates: c },
        properties: { ns: rs.map(r => r.n).join(","), tot, color: colorOf(rs), n: rs.length, breve: rs.length > 1 ? `${rs.length} interventi` : "" } });
    }
    for (const e of D.edifici || []) {
      const rs = e.interventi.map(n => byN.get(n)), tot = sum(rs, r => r.importo_totale);
      for (const p of e.poligoni) bld.push({ type: "Feature", properties: { ns: e.interventi.join(","), nome: e.nome, color: colorOf(rs) }, geometry: { type: "Polygon", coordinates: p } });
      const c = centroid(e.poligoni.reduce((a, b) => (b[0].length > a[0].length ? b : a)));
      labels.push({ type: "Feature", properties: { nome: e.nome, ns: e.interventi.join(",") }, geometry: { type: "Point", coordinates: c } });
      stops.push({ titolo: e.nome, ns: e.interventi, tot, center: c, zoom: e.chiave === "arsenale" ? 16.6 : 17.3 });
    }
    stops.sort((a, b) => b.tot - a.tot);
    const fc = features => ({ type: "FeatureCollection", features });
    return { punti: fc(punti), bld: fc(bld), labels: fc(labels), stops, maxTot: Math.max(1, ...punti.map(p => p.properties.tot)) };
  }

  async function create(container, D, opts = {}) {
    const narrow = matchMedia("(max-width: 700px)").matches;
    let mode = opts.colorMode || "cat";
    const data = buildData(D, mode);

    const [base, terr] = await Promise.all([
      getJSON(STYLE_URL, 7000).then(async st => [st, await getJSON(st.sources.openmaptiles.url, 5000).catch(() => null)]).catch(() => [null, null]),
      getJSON(opts.territorioUrl || TERR_URL, 5000).catch(() => null),
    ]);
    const area = terr?.comune || null;
    const style = base[0] ? restyle(base[0], base[1], area) : fallbackStyle();
    const hasBase = !!style.sources.openmaptiles;

    // Tutti gli strati entrano nello stile prima del primo disegno
    const firstSymbol = style.layers.findIndex(l => l.type === "symbol");
    const insert = (...ls) => style.layers.splice(firstSymbol < 0 ? style.layers.length : firstSymbol, 0, ...ls);
    const sel = ["boolean", ["feature-state", "sel"], false], hov = ["boolean", ["feature-state", "hover"], false];

    if (terr?.circoscrizioni) {
      const feats = terr.circoscrizioni.features, maxImp = Math.max(...feats.map(f => f.properties.importo));
      style.sources.circ = { type: "geojson", data: terr.circoscrizioni, promoteId: "c" };
      style.sources["circ-etichette"] = { type: "geojson", data: { type: "FeatureCollection", features: feats.map(f => ({
        type: "Feature", geometry: { type: "Point", coordinates: f.properties.etichetta },
        properties: { c: f.properties.c, titolo: `${f.properties.c} · ${f.properties.nome}`, sotto: `${f.properties.interventi} interventi · ${mln(f.properties.importo)}` } })) } };
      insert({
        id: "circ-tinta", type: "fill", source: "circ",
        paint: {
          "fill-color": ["interpolate", ["linear"], ["get", "importo"], 0, RAMPA[0], maxImp * 0.5, RAMPA[1], maxImp, RAMPA[2]],
          "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11, ["case", sel, 0.6, hov, 0.55, 0.42], 13.5, ["case", sel, 0.16, hov, 0.18, 0.12], 15, ["case", sel, 0.06, 0.04]],
        },
      });
    }
    if (area) {
      style.sources.comune = { type: "geojson", data: { type: "Feature", properties: {}, geometry: area } };
      style.sources.fuori = { type: "geojson", data: { type: "Feature", properties: {},
        geometry: { type: "Polygon", coordinates: [[[0, 38], [24, 38], [24, 52], [0, 52], [0, 38]], area.coordinates[0]] } } };
      insert({ id: "fuori-comune", type: "fill", source: "fuori", paint: { "fill-color": "#f1eee9", "fill-opacity": 0.9 } });
    }
    // Edifici dei cantieri: sagome piene, con bordo più scuro
    style.sources.bld = { type: "geojson", data: data.bld };
    insert(
      { id: "bld-fill", type: "fill", source: "bld", paint: { "fill-color": ["get", "color"], "fill-opacity": 0.82 } },
      { id: "bld-line", type: "line", source: "bld", paint: { "line-color": "#2a1f1a", "line-opacity": 0.45, "line-width": ["interpolate", ["linear"], ["zoom"], 13, 0.5, 17, 1.4] } },
    );
    if (terr?.circoscrizioni) {
      insert({
        id: "circ-alone", type: "line", source: "circ",
        paint: { "line-color": "#ffffff", "line-opacity": 0.9, "line-width": ["interpolate", ["linear"], ["zoom"], 11, 3, 15, 5] },
      }, {
        id: "circ-confine", type: "line", source: "circ",
        paint: { "line-color": "#8a7b6b", "line-opacity": ["case", sel, 0, 0.7], "line-dasharray": [3, 2],
          "line-width": ["interpolate", ["linear"], ["zoom"], 11, 1, 15, 1.6] },
      }, {
        id: "circ-scelta", type: "line", source: "circ",
        paint: { "line-color": "#8c1c2b", "line-opacity": ["case", sel, 1, 0],
          "line-width": ["interpolate", ["linear"], ["zoom"], 11, 2.6, 15, 3.5] },
      });
    }
    if (area) insert({ id: "confine-comune", type: "line", source: "comune",
      paint: { "line-color": "#8c1c2b", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1.8, 15, 3] } });

    // Cantieri puntuali: cerchi con area proporzionale al costo, i grandi sotto i piccoli
    const R = ["sqrt", ["/", ["get", "tot"], data.maxTot]];
    style.sources.punti = { type: "geojson", data: data.punti };
    style.layers.push({
      id: "punti-ombra", type: "circle", source: "punti",
      paint: { "circle-color": "#000", "circle-opacity": 0.12, "circle-blur": 0.6, "circle-translate": [0, 1.5],
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, ["+", 3.5, ["*", 13, R]], 16, ["+", 7, ["*", 30, R]]] },
    }, {
      id: "punti", type: "circle", source: "punti",
      layout: { "circle-sort-key": ["-", 0, ["get", "tot"]] },
      paint: {
        "circle-color": ["get", "color"], "circle-opacity": 0.9,
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, ["+", 3, ["*", 12, R]], 16, ["+", 6, ["*", 28, R]]],
        "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.4,
      },
    });
    if (hasBase) {
      style.sources.labels = { type: "geojson", data: data.labels };
      style.layers.push({ id: "punti-n", type: "symbol", source: "punti", filter: [">", ["get", "n"], 1], minzoom: 12.5,
        layout: { "text-field": ["to-string", ["get", "n"]], "text-font": BOLD, "text-size": 11, "text-allow-overlap": true },
        paint: { "text-color": "#ffffff" } });
      style.layers.push({ id: "etichette", type: "symbol", source: "labels", minzoom: 14.6,
        layout: { "text-field": ["get", "nome"], "text-font": BOLD, "text-size": 12, "text-max-width": 9 },
        paint: { "text-color": "#2a1f1a", "text-halo-color": "#ffffff", "text-halo-width": 1.8 } });
      if (terr?.circoscrizioni) style.layers.push({ id: "circ-nomi", type: "symbol", source: "circ-etichette", maxzoom: 14,
        layout: { "text-field": ["format", ["get", "titolo"], { "text-font": ["literal", BOLD] }, "\n", {}, ["get", "sotto"], { "font-scale": 0.8, "text-font": ["literal", REG] }],
          "text-font": BOLD, "text-size": ["interpolate", ["linear"], ["zoom"], 11, 12.5, 13.5, 15], "text-max-width": 14, "text-line-height": 1.25,
          "text-letter-spacing": 0.01, "text-allow-overlap": true, "text-variable-anchor": ["center", "top", "bottom"] },
        paint: { "text-color": "#2a1f1a", "text-halo-color": "rgba(255,255,255,.95)", "text-halo-width": 2,
          "text-opacity": ["interpolate", ["linear"], ["zoom"], 13.4, 1, 14, 0] } });
    }

    const box = area ? bboxOf(area.coordinates[0]) : null;
    const padding = () => opts.padding || (narrow ? 14 : { top: 30, bottom: 30, left: opts.panelWidth || 30, right: 30 });
    const map = new maplibregl.Map({
      container, style, ...(box && !opts.center ? { bounds: [[box[0], box[1]], [box[2], box[3]]], fitBoundsOptions: { padding: padding() } }
        : { center: opts.center || [10.9935, 45.4405], zoom: opts.zoom ?? 13 }),
      minZoom: 10, maxZoom: 18.5, maxPitch: 0, dragRotate: false, pitchWithRotate: false, touchPitch: false,
      ...(box && { maxBounds: [[box[0] - 0.12, box[1] - 0.08], [box[2] + 0.12, box[3] + 0.08]] }),
      attributionControl: { compact: true }, fadeDuration: 150,
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 110 }), "bottom-right");
    if (opts.fullscreen) map.addControl(new maplibregl.FullscreenControl(), "top-right");

    const wait = document.createElement("div");
    wait.textContent = "Carico la mappa…";
    wait.setAttribute("role", "status");
    wait.style.cssText = "position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);z-index:5;padding:10px 16px;border-radius:999px;" +
      "background:rgba(255,255,255,.92);box-shadow:0 4px 18px rgba(0,0,0,.12);font:600 13px system-ui,sans-serif;color:#1d2433;pointer-events:none";
    container.appendChild(wait);
    const done = () => wait.remove();
    map.once("load", done); setTimeout(done, 12000);

    // --- Schede: suggerimento al passaggio, dettagli al clic -----------------------------
    const byN = new Map(D.interventi.map(r => [r.n, r]));
    const eur = new Intl.NumberFormat("it-IT", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
    let popup = null;
    const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "tip", maxWidth: "260px" });
    function righe(rs) {
      return rs.map(r => {
        const li = document.createElement("li");
        const b = document.createElement("b"); b.textContent = r.descrizione; li.appendChild(b);
        if (r.fase?.testo) { const f = document.createElement("span"); f.className = "fase fase-" + (r.fase.livello || "n"); f.textContent = r.fase.testo; li.appendChild(f); }
        const m = document.createElement("span"); m.className = "m";
        m.textContent = `${eur.format(r.importo_totale)}${r.rinvio_2026 > 0 ? ` · ${eur.format(r.rinvio_2026)} rinviati dal 2026` : ""}${r.in_programma_dal && r.in_programma_dal < 2026 ? ` · in programma dal ${r.in_programma_dal}` : ""}`;
        li.appendChild(m);
        return li;
      });
    }
    function openPopup(lngLat, ns, nome) {
      const rs = ns.map(n => byN.get(n)).filter(Boolean);
      const el = document.createElement("div"); el.className = "pop";
      const h = document.createElement("h4");
      h.textContent = nome || (rs.length > 1 ? `${rs.length} interventi in questo punto` : rs[0]?.categoria || "Intervento");
      el.appendChild(h);
      const ul = document.createElement("ul"); righe(rs).forEach(li => ul.appendChild(li)); el.appendChild(ul);
      if (opts.onList) {
        const btn = document.createElement("button"); btn.type = "button"; btn.textContent = opts.listLabel || "Mostra nell'elenco";
        btn.addEventListener("click", () => opts.onList(ns));
        el.appendChild(btn);
      }
      tip.remove(); popup?.remove();
      popup = new maplibregl.Popup({ maxWidth: "320px", offset: 10 }).setLngLat(lngLat).setDOMContent(el).addTo(map);
    }
    const nsOf = f => String(f.properties.ns).split(",").map(Number);
    for (const id of ["bld-fill", "punti", ...(hasBase ? ["etichette"] : [])]) {
      map.on("click", id, e => { e.originalEvent.__cantiere = true; openPopup(e.lngLat, nsOf(e.features[0]), e.features[0].properties.nome); });
      map.on("mousemove", id, e => {
        map.getCanvas().style.cursor = "pointer";
        if (popup?.isOpen()) return;
        const f = e.features[0], rs = nsOf(f).map(n => byN.get(n)).filter(Boolean);
        const t = f.properties.nome || (rs.length > 1 ? `${rs.length} interventi` : rs[0]?.descrizione || "");
        const el = document.createElement("div");
        const b = document.createElement("b"); b.textContent = t.length > 90 ? t.slice(0, 88) + "…" : t; el.appendChild(b);
        const s = document.createElement("span"); s.textContent = " " + eur.format(sum(rs, r => r.importo_totale)); el.appendChild(s);
        tip.setLngLat(e.lngLat).setDOMContent(el).addTo(map);
      });
      map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; tip.remove(); });
    }

    // --- Circoscrizioni: evidenza al passaggio, clic per entrarci ----------------------
    const circFeat = c => terr?.circoscrizioni?.features.find(f => f.properties.c === String(c));
    let hoverC = null, selC = null;
    function selectCirc(c, fly = true) {
      if (selC) map.setFeatureState({ source: "circ", id: selC }, { sel: false });
      selC = c ? String(c) : null;
      if (selC) map.setFeatureState({ source: "circ", id: selC }, { sel: true });
      const f = selC && circFeat(selC);
      if (f && fly) {
        stopTour();
        const b = bboxOf(f.geometry.coordinates[0]);
        const p = padding(), pp = typeof p === "number" ? p + 30 : { top: p.top + 30, bottom: p.bottom + 30, left: p.left + 20, right: p.right + 30 };
        map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: pp, duration: 1400, maxZoom: 15.5 });
      }
      opts.onCirc?.(f ? f.properties : null);
    }
    if (terr?.circoscrizioni) {
      map.on("mousemove", "circ-tinta", e => {
        const c = e.features[0]?.properties.c;
        if (c === hoverC) return;
        if (hoverC) map.setFeatureState({ source: "circ", id: hoverC }, { hover: false });
        hoverC = c; if (c) map.setFeatureState({ source: "circ", id: c }, { hover: true });
      });
      map.on("mouseleave", "circ-tinta", () => {
        if (hoverC) map.setFeatureState({ source: "circ", id: hoverC }, { hover: false });
        hoverC = null;
      });
      map.on("click", e => {
        if (e.originalEvent.__cantiere || map.getZoom() >= 13.5) return;
        const f = map.queryRenderedFeatures(e.point, { layers: ["circ-tinta"] })[0];
        if (f) selectCirc(f.properties.c);
      });
    }
    function wholeComune(duration = 1400) {
      if (!box) return;
      stopTour(); selectCirc(null, false); popup?.remove();
      map.fitBounds([[box[0], box[1]], [box[2], box[3]]], { padding: padding(), duration });
    }

    // --- Tour tra i cantieri, dal più costoso -----------------------------------------------
    let touring = false, tourTimer = null;
    function stopTour() {
      if (!touring) return;
      touring = false; clearTimeout(tourTimer);
      opts.onTour?.(null);
    }
    async function tour(limit = 10) {
      if (touring) return stopTour();
      touring = true; popup?.remove();
      const stops = data.stops.slice(0, limit);
      for (let i = 0; i < stops.length && touring; i++) {
        const s = stops[i];
        opts.onTour?.({ ...s, i, of: stops.length });
        map.flyTo({ center: s.center, zoom: s.zoom, duration: 3200, essential: true, curve: 1.4 });
        await new Promise(res => map.once("moveend", res));
        if (!touring) break;
        await new Promise(res => { tourTimer = setTimeout(res, 3200); });
      }
      if (touring) { touring = false; opts.onTour?.(null); }
    }
    map.on("mousedown", () => touring && stopTour());
    map.on("touchstart", () => touring && stopTour());

    return {
      map, stops: data.stops, tour, stopTour, hasBase,
      setColorMode(m) {
        mode = m;
        const d = buildData(D, mode);
        map.getSource("bld").setData(d.bld);
        map.getSource("punti").setData(d.punti);
      },
      legend(m = mode) {
        return m === "rinvio"
          ? [[RINVIO.si, "Con fondi rinviati dal 2026"], [RINVIO.no, "Senza rinvii"]]
          : Object.entries(CAT_COLORS).map(([k, c]) => [c, k]);
      },
      rampa: RAMPA,
      comune: wholeComune,
      circoscrizione: c => selectCirc(c),
      circoscrizioni: () => (terr?.circoscrizioni?.features || []).map(f => f.properties),
      tutte: terr?.tutte || null,
    };
  }

  window.CantieriMappa = { create, CAT_COLORS };
})();
