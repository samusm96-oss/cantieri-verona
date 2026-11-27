/* Cantieri Verona – la città in 3D.
 *
 * Solo dati aperti, nessuna chiave:
 *   - mappa di base e edifici: OpenFreeMap (stile Liberty, ridipinto) su dati OpenStreetMap
 *   - rilievo: AWS Terrain Tiles (formato Terrarium, derivati da SRTM e altre fonti aperte)
 *   - cantieri: data.json di questo progetto (sagome OSM + colonne)
 *
 * Uso:  CantieriMappa.create(elemento, dati, opzioni) → Promise<controller>
 */
(function () {
  "use strict";

  const STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";
  const DEM_TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
  const DEM_ATTR = '<a href="https://registry.opendata.aws/terrain-tiles/" target="_blank" rel="noopener">Rilievo: Terrain Tiles</a>';
  const FONT = ["Noto Sans Bold"];

  const CAT_COLORS = {
    "Patrimonio storico e musei": "#b3263a", "Scuole e nidi": "#e0911c", "Sport": "#1f84b4",
    "Verde e ambiente": "#2f9a4a", "Mobilità e ciclabili": "#7051c4", "Strade, ponti e marciapiedi": "#55606e",
    "Edifici comunali e impianti": "#c2508f",
  };
  const RINVIO = { si: "#d63a2a", no: "#9aa4b1" };

  // Tavolozza chiara e calda, ispirata alle mappe 3D di Apple: terra color sabbia,
  // verde morbido, acqua azzurra, edifici color pietra.
  const PALETTE = {
    background: "#f2eee7", landuse_residential: "#ece6dc", landuse_school: "#efe5d6", landuse_hospital: "#f3e2df",
    landuse_cemetery: "#d6e2c6", landuse_pitch: "#c4e0a8", landuse_track: "#e9d3c0", park: "#cfe5b6",
    landcover_wood: "#b4d497", landcover_grass: "#d3e8bd", landcover_wetland: "#cfe4d8", landcover_sand: "#f1e6c9",
    water: "#9dcbf0", aeroway_fill: "#e6e1d8",
  };

  // Tre luci del giorno: posizione del sole [distanza, azimut°, angolo dallo zenit°], colori del cielo
  const LUCI = {
    mattina: {
      light: { anchor: "map", position: [1.4, 110, 55], color: "#fff1dc", intensity: 0.42 },
      sky: { "sky-color": "#9dc6ef", "horizon-color": "#f6e6cf", "fog-color": "#f3ece2", "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.35, "atmosphere-blend": 0.6 },
    },
    giorno: {
      light: { anchor: "map", position: [1.5, 200, 35], color: "#ffffff", intensity: 0.32 },
      sky: { "sky-color": "#7cb4ec", "horizon-color": "#e4edf6", "fog-color": "#eef2f6", "sky-horizon-blend": 0.55, "horizon-fog-blend": 0.55, "fog-ground-blend": 0.3, "atmosphere-blend": 0.6 },
    },
    tramonto: {
      light: { anchor: "map", position: [1.3, 255, 65], color: "#ffd9b3", intensity: 0.42 },
      sky: { "sky-color": "#5f7fb8", "horizon-color": "#f4b17f", "fog-color": "#efcfb6", "sky-horizon-blend": 0.7, "horizon-fog-blend": 0.7, "fog-ground-blend": 0.45, "atmosphere-blend": 0.8 },
    },
  };

  const sum = (a, f) => a.reduce((s, x) => s + f(x), 0);

  function restyle(style) {
    style.layers = style.layers.filter(l => !["natural_earth", "building", "building-3d"].includes(l.id) && !l.id.startsWith("poi_"));
    for (const l of style.layers) {
      if (l.id === "background") l.paint = { "background-color": PALETTE.background };
      else if (PALETTE[l.id] && l.type === "fill") l.paint = { ...l.paint, "fill-color": PALETTE[l.id], "fill-opacity": 1 };
      else if (/^waterway_(river|other)$/.test(l.id)) l.paint = { ...l.paint, "line-color": PALETTE.water };
    }
    delete style.sources.ne2_shaded;
    // Due sorgenti DEM distinte (consigliato da MapLibre): una per il rilievo, una per l'ombreggiatura
    for (const id of ["dem", "dem-hill"]) {
      style.sources[id] = { type: "raster-dem", tiles: [DEM_TILES], encoding: "terrarium", tileSize: 256, maxzoom: 14, attribution: DEM_ATTR };
    }
    const at = style.layers.findIndex(l => l.id === "waterway_tunnel");
    style.layers.splice(at < 0 ? 1 : at, 0, {
      id: "ombreggiatura", type: "hillshade", source: "dem-hill",
      paint: { "hillshade-exaggeration": 0.38, "hillshade-shadow-color": "#5b5143", "hillshade-highlight-color": "#ffffff", "hillshade-accent-color": "#8a7d68" },
    });
    return style;
  }

  function fallbackStyle() {
    return { version: 8, sources: {}, layers: [{ id: "background", type: "background", paint: { "background-color": PALETTE.background } }] };
  }

  const hex = (lat, lon, m) => {
    const dLat = m / 111320, dLon = m / (111320 * Math.cos(lat * Math.PI / 180)), ring = [];
    for (let i = 0; i <= 6; i++) { const a = Math.PI / 3 * i + Math.PI / 6; ring.push([lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]); }
    return [ring];
  };
  const centroid = rings => {
    const r = rings[0]; let x = 0, y = 0;
    for (let i = 0; i < r.length - 1; i++) { x += r[i][0]; y += r[i][1]; }
    return [x / (r.length - 1), y / (r.length - 1)];
  };
  const H = euro => 15 + euro / 1e6 * 60;   // colonne: 15 m + 60 m per milione di euro (scala lineare)

  function buildData(D, mode) {
    const rows = D.interventi, byN = new Map(rows.map(r => [r.n, r]));
    const colorOf = rs => mode === "rinvio" ? (rs.some(r => r.rinvio_2026 > 0) ? RINVIO.si : RINVIO.no) : (CAT_COLORS[rs[0].categoria] || "#55606e");
    const groups = new Map();
    rows.filter(r => r.geo && !r.edificio).forEach(r => {
      const k = r.geo.lat.toFixed(5) + "," + r.geo.lon.toFixed(5);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    });
    const stops = [];
    const cols = [...groups.values()].map(rs => {
      const tot = sum(rs, r => r.importo_totale);
      stops.push({ titolo: rs.length > 1 ? `${rs.length} interventi` : rs[0].descrizione, ns: rs.map(r => r.n), tot, center: [rs[0].geo.lon, rs[0].geo.lat], zoom: 16.2 });
      return { type: "Feature", properties: { ns: rs.map(r => r.n).join(","), h: H(tot), color: colorOf(rs) },
        geometry: { type: "Polygon", coordinates: hex(rs[0].geo.lat, rs[0].geo.lon, 24) } };
    });
    const bld = [], labels = [];
    for (const e of D.edifici || []) {
      const rs = e.interventi.map(n => byN.get(n)), tot = sum(rs, r => r.importo_totale);
      for (const p of e.poligoni) bld.push({ type: "Feature", properties: { ns: e.interventi.join(","), nome: e.nome, h: e.altezza_m + 1.5, color: colorOf(rs) }, geometry: { type: "Polygon", coordinates: p } });
      const biggest = e.poligoni.reduce((a, b) => (b[0].length > a[0].length ? b : a));
      const c = centroid(biggest);
      labels.push({ type: "Feature", properties: { nome: e.nome, ns: e.interventi.join(",") }, geometry: { type: "Point", coordinates: c } });
      stops.push({ titolo: e.nome, ns: e.interventi, tot, center: c, zoom: e.chiave === "arsenale" ? 16.4 : 17.2 });
    }
    stops.sort((a, b) => b.tot - a.tot);
    return {
      cols: { type: "FeatureCollection", features: cols },
      bld: { type: "FeatureCollection", features: bld },
      labels: { type: "FeatureCollection", features: labels },
      stops,
    };
  }

  async function create(container, D, opts = {}) {
    const narrow = matchMedia("(max-width: 600px)").matches;
    let mode = opts.colorMode || "cat";
    let luce = opts.luce || "giorno";
    let style;
    try {
      const ctrl = new AbortController(); setTimeout(() => ctrl.abort(), 7000);
      style = restyle(await fetch(STYLE_URL, { signal: ctrl.signal }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }));
    } catch {
      style = fallbackStyle();
    }
    const hasBase = !!style.sources.openmaptiles;

    const map = new maplibregl.Map({
      container, style, center: opts.center || [10.9935, 45.4405], zoom: opts.zoom ?? (narrow ? 12.6 : 14.2),
      pitch: opts.pitch ?? (narrow ? 0 : 62), bearing: opts.bearing ?? -20, maxPitch: 78,
      attributionControl: { compact: true }, canvasContextAttributes: { antialias: true },
    });
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    if (opts.fullscreen) map.addControl(new maplibregl.FullscreenControl(), "top-right");

    const data = buildData(D, mode);
    const wait = document.createElement("div");
    wait.textContent = "Carico la città in 3D…";
    wait.setAttribute("role", "status");
    wait.style.cssText = "position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);z-index:5;padding:10px 16px;border-radius:999px;" +
      "background:rgba(255,255,255,.9);box-shadow:0 4px 18px rgba(0,0,0,.12);font:600 13px system-ui,sans-serif;color:#1d2433;pointer-events:none";
    container.appendChild(wait);
    await new Promise(res => map.once("load", res));
    map.once("idle", () => wait.remove());
    setTimeout(() => wait.remove(), 15000);

    if (hasBase) {
      map.setTerrain({ source: "dem", exaggeration: 1.35 });
      const firstSymbol = map.getStyle().layers.find(l => l.type === "symbol")?.id;
      map.addLayer({
        id: "alberi", type: "fill-extrusion", source: "openmaptiles", "source-layer": "landcover", minzoom: 11,
        filter: ["==", ["get", "class"], "wood"],
        paint: { "fill-extrusion-color": "#8cbd6e", "fill-extrusion-height": 12, "fill-extrusion-opacity": 0.9, "fill-extrusion-vertical-gradient": true },
      }, firstSymbol);
      map.addLayer({
        id: "citta-3d", type: "fill-extrusion", source: "openmaptiles", "source-layer": "building", minzoom: 13,
        filter: ["!=", ["get", "hide_3d"], true],
        paint: {
          "fill-extrusion-color": ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], 7],
            0, "#f6f1e8", 10, "#f0e8db", 20, "#e8decd", 40, "#dccfba", 80, "#cdbfa8"],
          "fill-extrusion-height": ["interpolate", ["linear"], ["zoom"], 13, 0, 13.8, ["coalesce", ["get", "render_height"], 7]],
          "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
          "fill-extrusion-opacity": 1, "fill-extrusion-vertical-gradient": true,
        },
      }, firstSymbol);
    }
    map.setSky(LUCI[luce].sky);
    map.setLight(LUCI[luce].light);

    map.addSource("bld", { type: "geojson", data: data.bld });
    map.addSource("cols", { type: "geojson", data: data.cols });
    map.addSource("labels", { type: "geojson", data: data.labels });
    for (const id of ["bld", "cols"]) {
      map.addLayer({ id: id + "-3d", type: "fill-extrusion", source: id,
        paint: { "fill-extrusion-color": ["get", "color"], "fill-extrusion-height": ["get", "h"], "fill-extrusion-opacity": 0.95, "fill-extrusion-vertical-gradient": true } });
    }
    if (hasBase) {
      map.addLayer({ id: "etichette", type: "symbol", source: "labels", minzoom: 14.5,
        layout: { "text-field": ["get", "nome"], "text-font": FONT, "text-size": 12, "text-offset": [0, -1.2], "text-anchor": "bottom", "text-max-width": 9 },
        paint: { "text-color": "#2a2f3a", "text-halo-color": "#ffffff", "text-halo-width": 1.6 } });
    }

    const byN = new Map(D.interventi.map(r => [r.n, r]));
    const eur = new Intl.NumberFormat("it-IT", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
    let popup = null;
    function openPopup(lngLat, ns, nome) {
      const rs = ns.map(n => byN.get(n)).filter(Boolean);
      const box = document.createElement("div"); box.className = "pop";
      const h = document.createElement("h4");
      h.textContent = nome || (rs.length > 1 ? `${rs.length} interventi in questo punto` : "Intervento");
      box.appendChild(h);
      const ul = document.createElement("ul");
      for (const r of rs) {
        const li = document.createElement("li");
        const b = document.createElement("b"); b.textContent = r.descrizione; li.appendChild(b);
        const m = document.createElement("span"); m.className = "m";
        m.textContent = `${eur.format(r.importo_totale)}${r.rinvio_2026 > 0 ? ` · ${eur.format(r.rinvio_2026)} rinviati dal 2026` : ""}${r.in_programma_dal && r.in_programma_dal < 2026 ? ` · in programma dal ${r.in_programma_dal}` : ""}`;
        li.appendChild(m); ul.appendChild(li);
      }
      box.appendChild(ul);
      if (opts.onList) {
        const btn = document.createElement("button"); btn.type = "button"; btn.textContent = opts.listLabel || "Mostra nell'elenco";
        btn.addEventListener("click", () => opts.onList(ns));
        box.appendChild(btn);
      }
      popup?.remove();
      popup = new maplibregl.Popup({ maxWidth: "310px" }).setLngLat(lngLat).setDOMContent(box).addTo(map);
    }
    for (const id of ["bld-3d", "cols-3d", ...(hasBase ? ["etichette"] : [])]) {
      map.on("click", id, e => openPopup(e.lngLat, String(e.features[0].properties.ns).split(",").map(Number), e.features[0].properties.nome));
      map.on("mouseenter", id, () => map.getCanvas().style.cursor = "pointer");
      map.on("mouseleave", id, () => map.getCanvas().style.cursor = "");
    }

    // --- Tour in volo tra i cantieri, dal più costoso -----------------------------
    let touring = false, tourTimer = null;
    function stopTour() {
      touring = false; clearTimeout(tourTimer);
      opts.onTour?.(null);
    }
    async function tour(limit = 10) {
      if (touring) return stopTour();
      touring = true;
      const stops = data.stops.slice(0, limit);
      for (let i = 0; i < stops.length && touring; i++) {
        const s = stops[i];
        opts.onTour?.({ ...s, i, of: stops.length });
        map.flyTo({ center: s.center, zoom: s.zoom, pitch: 66, bearing: (map.getBearing() + 70) % 360, duration: 4200, essential: true, curve: 1.3 });
        await new Promise(res => map.once("moveend", res));
        if (!touring) break;
        // lenta rotazione attorno al cantiere, come un Flyover
        map.easeTo({ bearing: map.getBearing() + 40, duration: 4000, easing: t => t });
        await new Promise(res => { tourTimer = setTimeout(res, 4100); });
      }
      if (touring) stopTour();
    }
    map.on("mousedown", () => touring && stopTour());
    map.on("touchstart", () => touring && stopTour());

    return {
      map,
      stops: data.stops,
      tour, stopTour,
      setColorMode(m) {
        mode = m;
        const d = buildData(D, mode);
        map.getSource("bld").setData(d.bld);
        map.getSource("cols").setData(d.cols);
      },
      setLuce(l) { luce = l; map.setSky(LUCI[l].sky); map.setLight(LUCI[l].light); },
      toggle3d() {
        const flat = map.getPitch() < 5;
        map.easeTo({ pitch: flat ? 62 : 0, bearing: flat ? -20 : 0, duration: 800 });
        return !flat;
      },
      legend(m = mode) {
        return m === "rinvio"
          ? [[RINVIO.si, "Con fondi rinviati dal 2026"], [RINVIO.no, "Senza rinvii"]]
          : Object.entries(CAT_COLORS).map(([k, c]) => [c, k]);
      },
      hasBase,
    };
  }

  window.CantieriMappa = { create, CAT_COLORS };
})();
