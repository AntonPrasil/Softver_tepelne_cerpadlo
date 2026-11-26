/* Tepelko – mapa 2D/3D (MapLibre GL). Súradnice všade ako GeoJSON [lon, lat]. */
"use strict";
var Q = new URLSearchParams(location.search);
var TILES = Q.get("tiles") || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
var VECTOR = Q.get("vector") || "https://tiles.openfreemap.org/planet";
var bridge = null, map = null;
var objects = [], byId = {}, selected = null;
var labelMarkers = [], pointMarkers = {}, handles = [], dims = [];
var draw = null;            // {type, mode, pts:[], cursor}
var locMarker = null;
window.mapStatus = {webgl: false, styleLoaded: false, raster: 0, vector: 0, errors: [], ready: false};

var banner = document.getElementById("banner"), errBox = document.getElementById("err");
function showBanner(html) { banner.innerHTML = html; banner.style.display = html ? "block" : "none"; }
function showError(msg) { errBox.innerHTML = msg; errBox.style.display = msg ? "block" : "none"; }
function call(name) {               // bezpečné volanie Pythonu
  var a = Array.prototype.slice.call(arguments, 1);
  if (bridge && bridge[name]) bridge[name].apply(bridge, a);
}

/* ---------------- geometria ---------------- */
function toXY(c, o) { return [(c[0] - o[0]) * 111320 * Math.cos(o[1] * Math.PI / 180), (c[1] - o[1]) * 110540]; }
function toLL(p, o) { return [o[0] + p[0] / (111320 * Math.cos(o[1] * Math.PI / 180)), o[1] + p[1] / 110540]; }
function dist(a, b) { var p = toXY(b, a); return Math.hypot(p[0], p[1]); }
function centroid(cs) {
  var x = 0, y = 0, n = cs.length;
  if (n > 2 && cs[0][0] === cs[n - 1][0] && cs[0][1] === cs[n - 1][1]) n--;
  for (var i = 0; i < n; i++) { x += cs[i][0]; y += cs[i][1]; }
  return [x / n, y / n];
}
function inside(pt, ring) {
  var c = false;
  for (var i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    var xi = ring[i][0], yi = ring[i][1], xj = ring[j][0], yj = ring[j][1];
    if (((yi > pt[1]) !== (yj > pt[1])) && (pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi)) c = !c;
  }
  return c;
}
function closeRing(cs) {
  var r = cs.slice();
  if (r.length && (r[0][0] !== r[r.length - 1][0] || r[0][1] !== r[r.length - 1][1])) r.push(r[0]);
  return r;
}

/* ---------------- mapa ---------------- */
function buildStyle() {
  return {
    version: 8,
    sources: {
      osm: {type: "raster", tiles: [TILES], tileSize: 256, maxzoom: 19,
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'},
      ofm: {type: "vector", url: VECTOR, attribution: '<a href="https://openfreemap.org">OpenFreeMap</a>'},
      objs: {type: "geojson", data: {type: "FeatureCollection", features: []}},
      drawsrc: {type: "geojson", data: {type: "FeatureCollection", features: []}},
      hover: {type: "geojson", data: {type: "FeatureCollection", features: []}}
    },
    layers: [
      {id: "osm", type: "raster", source: "osm"},
      {id: "osm-bld", type: "fill-extrusion", source: "ofm", "source-layer": "building", minzoom: 14,
       paint: {"fill-extrusion-color": "#b0b8c0",
               "fill-extrusion-height": ["coalesce", ["get", "render_height"], 9],
               "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
               "fill-extrusion-opacity": 0.55}},
      {id: "hover-fill", type: "fill-extrusion", source: "hover",
       paint: {"fill-extrusion-color": "#ffb300", "fill-extrusion-height": ["coalesce", ["get", "h"], 9],
               "fill-extrusion-opacity": 0.8}},
      {id: "objs-ext", type: "fill-extrusion", source: "objs", filter: ["==", ["geometry-type"], "Polygon"],
       paint: {"fill-extrusion-color": ["get", "color"], "fill-extrusion-height": ["get", "height"],
               "fill-extrusion-opacity": 0.88}},
      {id: "objs-outline", type: "line", source: "objs", filter: ["==", ["geometry-type"], "Polygon"],
       paint: {"line-color": ["case", ["get", "sel"], "#ffd54f", "#263238"],
               "line-width": ["case", ["get", "sel"], 4, 1.5]}},
      {id: "pipe-hot", type: "line", source: "objs",
       filter: ["all", ["==", ["geometry-type"], "LineString"], ["==", ["get", "kind"], "hot"]],
       layout: {"line-cap": "round", "line-join": "round"},
       paint: {"line-color": "#d9480f", "line-width": ["case", ["get", "sel"], 8, 5]}},
      {id: "pipe-cold", type: "line", source: "objs",
       filter: ["all", ["==", ["geometry-type"], "LineString"], ["!=", ["get", "kind"], "hot"]],
       layout: {"line-cap": "round", "line-join": "round"},
       paint: {"line-color": "#1c7ed6", "line-width": ["case", ["get", "sel"], 8, 5], "line-dasharray": [2, 1.2]}},
      {id: "pipe-sel", type: "line", source: "objs",
       filter: ["all", ["==", ["geometry-type"], "LineString"], ["get", "sel"]],
       paint: {"line-color": "#ffd54f", "line-width": 2}},
      {id: "draw-fill", type: "fill", source: "drawsrc", filter: ["==", ["geometry-type"], "Polygon"],
       paint: {"fill-color": "#f57f17", "fill-opacity": 0.25}},
      {id: "draw-line", type: "line", source: "drawsrc",
       paint: {"line-color": "#f57f17", "line-width": 2.5, "line-dasharray": [2, 1]}},
      {id: "draw-pt", type: "circle", source: "drawsrc", filter: ["==", ["geometry-type"], "Point"],
       paint: {"circle-radius": 5, "circle-color": "#fff", "circle-stroke-color": "#f57f17", "circle-stroke-width": 2}}
    ]
  };
}

function init() {
  try {
    map = new maplibregl.Map({container: "map", style: buildStyle(), center: [19.7, 48.7], zoom: 7,
                              maxPitch: 75, attributionControl: true, preserveDrawingBuffer: true});
    window.mapStatus.webgl = true;
  } catch (e) {
    showError("Mapu nie je možné zobraziť: grafická karta/ovládač nepodporuje WebGL.<br>" + e);
    window.mapStatus.errors.push("webgl: " + e);
    return;
  }
  map.addControl(new maplibregl.NavigationControl({visualizePitch: true}), "top-right");
  map.addControl(new maplibregl.ScaleControl({unit: "metric"}), "bottom-right");
  map.on("load", function () { window.mapStatus.styleLoaded = true; });
  map.on("sourcedata", function (e) {
    if (e.tile && e.sourceId === "osm") window.mapStatus.raster++;
    if (e.tile && e.sourceId === "ofm") window.mapStatus.vector++;
  });
  var errShown = false;
  map.on("error", function (e) {
    var m = (e && e.error && (e.error.message || e.error.status)) || String(e);
    if (window.mapStatus.errors.length < 30) window.mapStatus.errors.push((e.sourceId || "") + ": " + m);
    if (e.sourceId === "osm" && !errShown) {
      errShown = true;
      showError("Mapové podklady sa nenačítali (" + m + "). Skontroluj pripojenie na internet.");
      setTimeout(function () { showError(""); }, 8000);
    }
  });
  map.on("zoom", zoomClass); map.on("load", zoomClass);
  map.on("mousemove", onMove);
  map.on("click", onClick);
  map.on("dblclick", onDblClick);
  map.on("contextmenu", onContext);
  document.addEventListener("keydown", onKey);
  document.addEventListener("click", function () { hideCtx(); });
}

function zoomClass() {
  var z = map.getZoom();
  document.body.classList.toggle("z-low", z < 15.5);
  document.body.classList.toggle("z-vlow", z < 13);
}

/* ---------------- objekty z Pythonu ---------------- */
function setObjects(json) {
  objects = JSON.parse(json);
  byId = {};
  objects.forEach(function (o) { byId[o.id] = o; });
  if (selected && !byId[selected]) selected = null;
  render();
}

function featureOf(o) {
  var g;
  if (o.geom === "polygon") g = {type: "Polygon", coordinates: [closeRing(o.coords)]};
  else if (o.geom === "line") g = {type: "LineString", coordinates: o.coords};
  else g = {type: "Point", coordinates: o.coords[0]};
  return {type: "Feature", geometry: g,
          properties: {id: o.id, color: o.color, height: o.height || 0, kind: o.kind || "", sel: o.id === selected}};
}

function pad(p) {
  var c = map.getCanvas();
  return Math.max(10, Math.min(p, Math.floor(Math.min(c.clientWidth, c.clientHeight) / 4)));
}

function render() {
  if (!map || !map.getSource("objs")) { setTimeout(render, 200); return; }
  zoomClass();
  map.getSource("objs").setData({type: "FeatureCollection", features: objects.map(featureOf)});
  labelMarkers.forEach(function (m) { m.remove(); }); labelMarkers = [];
  Object.keys(pointMarkers).forEach(function (k) { pointMarkers[k].remove(); }); pointMarkers = {};
  objects.forEach(function (o) {
    var at, el;
    if (o.geom === "point") {
      el = document.createElement("div");
      el.className = "pt" + (o.id === selected ? " sel" : "");
      el.style.background = o.color; el.textContent = o.icon || "";
      el.title = o.name;
      var m = new maplibregl.Marker({element: el, draggable: true}).setLngLat(o.coords[0]).addTo(map);
      el.addEventListener("click", function (ev) { ev.stopPropagation(); call("selected", o.id); });
      el.addEventListener("contextmenu", function (ev) { ev.preventDefault(); ev.stopPropagation();
        openCtx(ev.clientX, ev.clientY, map.unproject([ev.clientX, ev.clientY]), o.id); });
      m.on("dragend", function () { var ll = m.getLngLat(); o.coords = [[ll.lng, ll.lat]];
        call("geometryChanged", o.id, JSON.stringify(o.coords)); });
      pointMarkers[o.id] = m;
      at = o.coords[0];
    } else if (o.geom === "line") {
      at = o.coords[Math.floor((o.coords.length - 1) / 2)];
    } else {
      at = centroid(o.coords);
    }
    el = document.createElement("div");
    el.className = "lbl" + (o.id === selected ? " sel" : "") + (o.type === "building" ? " lbl-b" : (o.geom === "line" ? " lbl-l" : ""));
    el.textContent = o.label || o.name;
    labelMarkers.push(new maplibregl.Marker({element: el, offset: o.geom === "point" ? [0, -24] : [0, 0]})
      .setLngLat(at).addTo(map));
  });
  renderHandles();
}

/* ---------------- výber a úpravy ---------------- */
function select(id, fly) {
  selected = id || null;
  render();
  var o = byId[selected];
  if (o && fly) {
    var b = new maplibregl.LngLatBounds();
    o.coords.forEach(function (c) { b.extend(c); });
    if (o.geom === "point") map.easeTo({center: b.getCenter(), zoom: Math.max(map.getZoom(), 16.5)});
    else if (map.getZoom() < 15.5 || !map.getBounds().contains(b.getCenter()))
      map.fitBounds(b, {padding: pad(140), maxZoom: 18, pitch: map.getPitch(), bearing: map.getBearing()});
  }
}

function clearHandles() {
  handles.forEach(function (m) { m.remove(); }); handles = [];
  dims.forEach(function (m) { m.remove(); }); dims = [];
}

function pushGeom(o, live) {
  if (!live) call("geometryChanged", o.id, JSON.stringify(o.coords));
  map.getSource("objs").setData({type: "FeatureCollection", features: objects.map(featureOf)});
}

function renderHandles() {
  clearHandles();
  var o = byId[selected];
  if (!o || o.geom === "point" || draw) return;
  var poly = o.geom === "polygon";
  var n = o.coords.length;
  o.coords.forEach(function (c, i) {
    var el = document.createElement("div"); el.className = "vtx"; el.title = "Ťahaj = posun bodu, pravé tlačidlo = zmazať bod";
    var m = new maplibregl.Marker({element: el, draggable: true}).setLngLat(c).addTo(map);
    m.on("drag", function () { var ll = m.getLngLat(); o.coords[i] = [ll.lng, ll.lat]; pushGeom(o, true); });
    m.on("dragend", function () { pushGeom(o); renderHandles(); });
    el.addEventListener("contextmenu", function (ev) {
      ev.preventDefault(); ev.stopPropagation();
      if (o.coords.length > (poly ? 3 : 2)) { o.coords.splice(i, 1); pushGeom(o); render(); }
    });
    handles.push(m);
  });
  var segs = poly ? n : n - 1;
  for (var i = 0; i < segs; i++) {
    (function (i) {
      var a = o.coords[i], b = o.coords[(i + 1) % n];
      var mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      var el = document.createElement("div"); el.className = "mid"; el.title = "Klik = pridať bod";
      el.addEventListener("click", function (ev) { ev.stopPropagation(); o.coords.splice(i + 1, 0, mid); pushGeom(o); render(); });
      handles.push(new maplibregl.Marker({element: el}).setLngLat(mid).addTo(map));
      var d = document.createElement("div"); d.className = "dim"; d.textContent = dist(a, b).toFixed(1) + " m";
      dims.push(new maplibregl.Marker({element: d, offset: [0, 12]}).setLngLat(mid).addTo(map));
    })(i);
  }
  if (poly) {
    var el = document.createElement("div"); el.className = "ctr"; el.textContent = "✥"; el.title = "Ťahaj = posun celého objektu";
    var c0 = centroid(o.coords);
    var m = new maplibregl.Marker({element: el, draggable: true}).setLngLat(c0).addTo(map);
    var start = null, orig = null;
    m.on("dragstart", function () { start = m.getLngLat(); orig = o.coords.map(function (c) { return c.slice(); }); });
    m.on("drag", function () {
      var ll = m.getLngLat(), dx = ll.lng - start.lng, dy = ll.lat - start.lat;
      o.coords = orig.map(function (c) { return [c[0] + dx, c[1] + dy]; }); pushGeom(o, true);
    });
    m.on("dragend", function () { pushGeom(o); render(); });
    handles.push(m);
  }
}

/* ---------------- kreslenie ---------------- */
var HINT = {
  polygon: "Klikaj rohy pôdorysu. <b>Dokonči</b> kliknutím na prvý bod, dvojklikom alebo Enter. Backspace = späť, Esc = zrušiť.",
  rect: "Obdĺžnik: <b>1.</b> klik = roh, <b>2.</b> klik = druhý roh (smer steny), <b>3.</b> klik = šírka. Esc = zrušiť.",
  point: "Klikni na miesto v mape. Esc = zrušiť.",
  line: "Klikaj body trasy. <b>Dokonči</b> dvojklikom alebo Enter. Backspace = späť, Esc = zrušiť.",
  pick: "Klikni na budovu v mape – prevezme sa jej pôdorys a výška z OpenStreetMap. Esc = zrušiť.",
  location: "Klikni na miesto, ktoré bude lokalitou projektu (klíma, stred mapy). Esc = zrušiť."
};

function startDraw(type, mode, label) {
  cancelDraw(true);
  draw = {type: type, mode: mode, pts: [], cursor: null, label: label || ""};
  map.doubleClickZoom.disable();
  map.getCanvas().style.cursor = "crosshair";
  clearHandles();
  showBanner((label ? "<b>" + label + "</b> – " : "") + HINT[mode]);
  if (mode === "pick" && !map.getLayer("osm-bld")) showBanner("Zástavba z OSM nie je načítaná – priblíž mapu (zoom ≥ 15).");
  if (mode === "pick" && map.getZoom() < 15) map.easeTo({zoom: 16.5});
}

function cancelDraw(silent) {
  if (!draw) return;
  draw = null;
  map.getCanvas().style.cursor = "";
  showBanner("");
  setDrawPreview([]);
  map.getSource("hover") && map.getSource("hover").setData({type: "FeatureCollection", features: []});
  setTimeout(function () { map.doubleClickZoom.enable(); }, 300);
  if (!silent) call("drawCancelled");
  renderHandles();
}

function setDrawPreview(features) {
  if (map.getSource("drawsrc")) map.getSource("drawsrc").setData({type: "FeatureCollection", features: features});
}

function rectFrom(a, b, c) {
  var o = a, B = toXY(b, o), C = toXY(c, o);
  var L = Math.hypot(B[0], B[1]) || 1e-9, ux = B[0] / L, uy = B[1] / L, nx = -uy, ny = ux;
  var w = C[0] * nx + C[1] * ny;
  return [a, b, toLL([B[0] + nx * w, B[1] + ny * w], o), toLL([nx * w, ny * w], o)];
}

function updatePreview() {
  var d = draw, pts = d.pts.slice(), f = [];
  if (d.mode === "rect") {
    if (pts.length === 1 && d.cursor) f.push({type: "Feature", geometry: {type: "LineString", coordinates: [pts[0], d.cursor]}});
    if (pts.length === 2 && d.cursor) {
      var r = rectFrom(pts[0], pts[1], d.cursor);
      f.push({type: "Feature", geometry: {type: "Polygon", coordinates: [closeRing(r)]}});
      f.push({type: "Feature", geometry: {type: "LineString", coordinates: closeRing(r)}});
      showBanner("<b>" + d.label + "</b> – " + dist(r[0], r[1]).toFixed(1) + " × " + dist(r[1], r[2]).toFixed(1) + " m. Klik = potvrdiť, Esc = zrušiť.");
    }
  } else if (d.mode === "polygon" || d.mode === "line") {
    if (d.cursor) pts.push(d.cursor);
    if (pts.length >= 2) f.push({type: "Feature", geometry: {type: "LineString",
      coordinates: d.mode === "polygon" && pts.length > 2 ? closeRing(pts) : pts}});
    if (d.mode === "polygon" && pts.length > 2) f.push({type: "Feature", geometry: {type: "Polygon", coordinates: [closeRing(pts)]}});
    if (d.cursor && d.pts.length) {
      var L = 0; for (var i = 1; i < pts.length; i++) L += dist(pts[i - 1], pts[i]);
      showBanner("<b>" + d.label + "</b> – " + (d.mode === "line" ? "dĺžka " : "obvod ") + L.toFixed(0) + " m. " + HINT[d.mode]);
    }
  }
  d.pts.forEach(function (p) { f.push({type: "Feature", geometry: {type: "Point", coordinates: p}}); });
  setDrawPreview(f);
}

function finishDraw(coords, extra) {
  var d = draw;
  cancelDraw(true);
  call("created", d.type, d.mode, JSON.stringify(coords), JSON.stringify(extra || {}));
}

function onMove(e) {
  var ll = [e.lngLat.lng, e.lngLat.lat];
  document.getElementById("coords").textContent = e.lngLat.lat.toFixed(5) + ", " + e.lngLat.lng.toFixed(5) +
    "   zoom " + map.getZoom().toFixed(1);
  if (!draw) return;
  draw.cursor = ll;
  if (draw.mode === "pick") {
    var f = pickOsm(e.point);
    map.getSource("hover").setData({type: "FeatureCollection", features: f ? [{type: "Feature", geometry: f.geometry,
      properties: {h: f.properties.render_height || 9}}] : []});
    return;
  }
  updatePreview();
}

function pickOsm(point) {
  if (!map.getLayer("osm-bld")) return null;
  var fs = map.queryRenderedFeatures(point, {layers: ["osm-bld"]});
  return fs.length ? fs[0] : null;
}

function largestRing(geom) {
  if (geom.type === "Polygon") return geom.coordinates[0];
  var best = null, area = -1;
  geom.coordinates.forEach(function (p) {
    var r = p[0], a = 0;
    for (var i = 0, j = r.length - 1; i < r.length; j = i++) a += (r[j][0] + r[i][0]) * (r[j][1] - r[i][1]);
    if (Math.abs(a) > area) { area = Math.abs(a); best = r; }
  });
  return best;
}

function onClick(e) {
  var ll = [e.lngLat.lng, e.lngLat.lat];
  if (!draw) {
    var fs = map.queryRenderedFeatures(e.point, {layers: ["objs-ext", "objs-outline", "pipe-hot", "pipe-cold"]});
    call("selected", fs.length ? fs[0].properties.id : "");
    return;
  }
  var d = draw;
  if (d.mode === "point" || d.mode === "location") { finishDraw([ll]); return; }
  if (d.mode === "pick") {
    var f = pickOsm(e.point);
    if (!f) { showBanner("Tu nie je budova z OSM. Klikni na sivú budovu alebo Esc."); return; }
    var ring = largestRing(f.geometry).slice(0, -1);
    finishDraw(ring, {height: f.properties.render_height || null, min_height: f.properties.render_min_height || 0});
    return;
  }
  if (d.mode === "rect") {
    d.pts.push(ll);
    if (d.pts.length === 3) finishDraw(rectFrom(d.pts[0], d.pts[1], d.pts[2]));
    else updatePreview();
    return;
  }
  if (d.mode === "polygon" && d.pts.length >= 3) {
    var p0 = map.project(d.pts[0]);
    if (Math.hypot(p0.x - e.point.x, p0.y - e.point.y) < 12) { finishDraw(d.pts.slice()); return; }
  }
  var last = d.pts[d.pts.length - 1];
  if (!last || last[0] !== ll[0] || last[1] !== ll[1]) d.pts.push(ll);
  updatePreview();
}

function onDblClick(e) {
  if (!draw) return;
  e.preventDefault();
  tryFinishPath();
}

function tryFinishPath() {
  var d = draw; if (!d) return;
  // dvojklik pridal dva rovnaké body – odstráň duplicitu
  var pts = d.pts.filter(function (p, i, a) { return i === 0 || p[0] !== a[i - 1][0] || p[1] !== a[i - 1][1]; });
  if (d.mode === "polygon" && pts.length >= 3) finishDraw(pts);
  else if (d.mode === "line" && pts.length >= 2) finishDraw(pts);
}

function onKey(e) {
  if (e.key === "Escape") { if (draw) cancelDraw(); hideCtx(); }
  if (!draw) return;
  if (e.key === "Enter") tryFinishPath();
  if (e.key === "Backspace") { draw.pts.pop(); updatePreview(); e.preventDefault(); }
}

/* ---------------- kontextové menu ---------------- */
var ctx = document.getElementById("ctx");
function hideCtx() { ctx.style.display = "none"; }
function onContext(e) {
  if (draw) { cancelDraw(); return; }
  var fs = map.queryRenderedFeatures(e.point, {layers: ["objs-ext", "objs-outline", "pipe-hot", "pipe-cold"]});
  openCtx(e.originalEvent.clientX, e.originalEvent.clientY, e.lngLat, fs.length ? fs[0].properties.id : null);
}
function openCtx(x, y, lngLat, objId) {
  var items = window.CTX_ITEMS || [];
  var html = "";
  if (objId && byId[objId]) {
    html += '<div data-a="select">Vybrať: <b>' + byId[objId].name + "</b></div>";
    html += '<div data-a="delete">Odstrániť objekt</div>';
    if (byId[objId].type === "building") html += '<div data-a="surround">Analyzovať okolie (tienenie, vietor)</div>';
    html += "<hr>";
  }
  html += '<div data-a="location">Nastaviť lokalitu projektu sem</div><hr>';
  items.forEach(function (it) { html += '<div data-a="add:' + it[0] + '">Pridať sem: ' + it[1] + "</div>"; });
  ctx.innerHTML = html;
  ctx.style.left = x + "px"; ctx.style.top = y + "px"; ctx.style.display = "block";
  Array.prototype.forEach.call(ctx.querySelectorAll("div[data-a]"), function (el) {
    el.addEventListener("click", function (ev) {
      ev.stopPropagation(); hideCtx();
      var a = el.getAttribute("data-a");
      if (a === "surround") { call("surroundings", objId, JSON.stringify(analyzeSurroundings(objId))); return; }
      call("contextAction", a, objId || "", lngLat.lng, lngLat.lat);
    });
  });
}

/* ---------------- okolie: horizont a tienenie vetra ---------------- */
function analyzeSurroundings(id) {
  var o = byId[id];
  if (!o || o.geom !== "polygon") return null;
  var c = centroid(o.coords), H = Math.max(o.height || 10, 3), ring = closeRing(o.coords);
  var R = 200;                                // m – polomer analýzy
  var horizon = [0, 0, 0, 0, 0, 0, 0, 0], shelter = [0, 0, 0, 0, 0, 0, 0, 0], n = 0;
  var feats = map.getSource("ofm") ? map.querySourceFeatures("ofm", {sourceLayer: "building"}) : [];
  feats.forEach(function (f) {
    var r = largestRing(f.geometry); if (!r) return;
    var fc = centroid(r);
    if (inside(fc, ring)) return;               // to je samotná budova
    var h = f.properties.render_height || 9;
    r.forEach(function (p) {
      var xy = toXY(p, c), d = Math.hypot(xy[0], xy[1]);
      if (d < 2 || d > R) return;
      var az = (Math.atan2(xy[0], xy[1]) * 180 / Math.PI + 360) % 360;
      var s = Math.round(az / 45) % 8;
      var ang = Math.atan2(h - H / 2, d) * 180 / Math.PI;     // výška prekážky nad stredom fasády
      if (ang > horizon[s]) horizon[s] = ang;
      var sh = Math.min(1, (h / H)) * Math.max(0, 1 - d / (10 * h));
      if (sh > shelter[s]) shelter[s] = sh;
    });
    n++;
  });
  return {horizon: horizon.map(function (x) { return Math.round(x * 10) / 10; }),
          shelter: shelter.map(function (x) { return Math.round(x * 100) / 100; }), buildings: n,
          loaded: feats.length > 0};
}

/* ---------------- ostatné API ---------------- */
function flyTo(lon, lat, zoom) { map.jumpTo({center: [lon, lat], zoom: zoom || 15}); }
function setLocationMarker(lon, lat) {
  if (!locMarker) {
    var el = document.createElement("div"); el.className = "loc"; el.innerHTML = "<div></div>"; el.title = "Lokalita projektu";
    locMarker = new maplibregl.Marker({element: el}).setLngLat([lon, lat]).addTo(map);
  } else locMarker.setLngLat([lon, lat]);
}
function fitAll() {
  if (!objects.length) return;
  var b = new maplibregl.LngLatBounds();
  objects.forEach(function (o) { o.coords.forEach(function (c) { b.extend(c); }); });
  map.fitBounds(b, {padding: pad(80), maxZoom: 17, duration: 0});
}
function setView3D(on) {
  map.easeTo({pitch: on ? 60 : 0, bearing: on ? -20 : 0, duration: 600});
  document.getElementById("b3d").classList.toggle("on", on);
  document.getElementById("b2d").classList.toggle("on", !on);
}
function toggleOsmBuildings() {
  var v = map.getLayoutProperty("osm-bld", "visibility") !== "none";
  map.setLayoutProperty("osm-bld", "visibility", v ? "none" : "visible");
  document.getElementById("bosm").classList.toggle("on", !v);
}
function status() {
  var st = Object.assign({}, window.mapStatus);
  try {
    st.osmBuildings = map.getSource("ofm") ? map.querySourceFeatures("ofm", {sourceLayer: "building"}).length : -1;
    st.zoom = map.getZoom(); st.pitch = map.getPitch();
  } catch (e) { st.osmBuildings = "chyba: " + e; }
  return JSON.stringify(st);
}

init();
new QWebChannel(qt.webChannelTransport, function (ch) {
  bridge = ch.objects.bridge;
  window.mapStatus.ready = true;
  bridge.ready();
});
