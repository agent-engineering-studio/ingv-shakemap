// The page: one municipality, one earthquake. Every number comes from the
// API (app/api.py), which reads it from the library; nothing is computed here
// but the widths of the bars.
const $ = (id) => document.getElementById(id);
const api = async (path) => {
  const answer = await fetch(`api/${path}`);
  const body = await answer.json();
  if (!answer.ok) throw new Error(body.detail || body.error || answer.statusText);
  return body;
};
const g = (v) => (v == null ? "non noto" : `${v < 0.01 ? v.toFixed(4) : v.toFixed(3)} g`);
const day = (iso) => new Date(iso).toLocaleDateString("it-IT", { day: "numeric", month: "long", year: "numeric" });
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

let config, map, layer, place, quakes = [], shakings = {};

async function start() {
  config = await api("config");
  $("ente").textContent = config.ente;
  document.title = config.ente;
  $("dpc").href = config.dpc;
  $("version").textContent = config.version;
  for (const line of [config.source, `Comuni: ${config.places}`, "Catalogo: INGV FDSN event service, CC BY 4.0"]) {
    $("credits").append(el("li", line));
  }
  map = L.map("map", { zoomControl: true }).setView([42.5, 12.5], 6);
  L.tileLayer(config.tiles, { attribution: config.tiles_credit, maxZoom: 13 }).addTo(map);
  layer = L.layerGroup().addTo(map);
  $("search").addEventListener("submit", (event) => { event.preventDefault(); search(); });
  $("q").addEventListener("input", suggest);
  $("quake").addEventListener("change", () => show($("quake").value));
  const asked = new URLSearchParams(location.search).get("comune");
  await open(asked || config.comune);
}

async function suggest() {
  const found = await api(`find?q=${encodeURIComponent($("q").value)}`);
  $("found").replaceChildren(...found.map((p) => {
    const option = el("option");
    option.value = `${p.name} (${p.province})`;
    return option;
  }));
}

async function search() {
  const found = await api(`find?q=${encodeURIComponent($("q").value)}`);
  if (found.length) await open(found[0].istat);
  else state("Nessun Comune con questo nome.");
}

function state(text) { $("state").textContent = text || ""; }

async function open(code) {
  $("felt").hidden = $("before").hidden = true;
  shakings = {};
  try {
    place = await api(`comune/${code}`);
  } catch (error) { state(error.message); return; }
  history.replaceState(null, "", `?comune=${place.istat}`);
  $("title").textContent = place.name;
  $("crumbs").textContent = `${place.province} · ${place.region} · codice ISTAT ${place.istat}`;
  map.setView([place.latitude, place.longitude], 9);
  state("Cerco i terremoti vicini nel catalogo INGV…");
  let listed;
  try {
    listed = await api(`comune/${place.istat}/terremoti`);
  } catch (error) { state(`Il catalogo INGV non risponde: ${error.message}`); return; }
  quakes = listed.events;
  $("quake-help").textContent =
    `I ${quakes.length} più forti da magnitudo ${config.min_magnitude} con epicentro entro ` +
    `${config.within_km} km, dal ${day(config.since)} (${listed.count} nel catalogo).`;
  $("quake").replaceChildren(...quakes.map((q) => {
    const option = el("option", `${day(q.time)} · M ${q.magnitude} · ${q.place} · ${q.epicentre_km} km`);
    option.value = q.id;
    return option;
  }));
  if (!quakes.length) { state("Nessun terremoto in elenco per questo Comune."); draw(null); return; }
  await show(quakes[0].id);
  await compare();
}

async function load(id) {
  if (!shakings[id]) shakings[id] = await api(`comune/${place.istat}/terremoti/${id}`);
  return shakings[id];
}

async function show(id) {
  state("Leggo la ShakeMap di INGV (la prima volta sono alcuni MB)…");
  let s;
  try { s = await load(id); } catch (error) { state(`INGV non risponde: ${error.message}`); return; }
  state("");
  $("felt").hidden = false;
  mark(id);
  const fill = (name, text) => { $(name).textContent = text; };
  if (!s.shakemap || !s.in_map) {
    fill("pga", "non calcolato");
    fill("range", s.shakemap ? "Il Comune è fuori dalla mappa di questo terremoto: non vuol dire scuotimento nullo."
      : "INGV non ha pubblicato una ShakeMap per questo terremoto: non vuol dire scuotimento nullo.");
    for (const name of ["mmi", "pgv", "away", "nearest", "within", "map-version", "text"]) fill(name, "");
    $("notes").replaceChildren();
    draw(s.shakemap ? s : null);
    return;
  }
  fill("pga", g(s.pga_g));
  fill("range", s.pga_low_g == null ? "Intervallo non noto."
    : `${s.range_pct} volte su 100 il valore è tra ${g(s.pga_low_g)} e ${g(s.pga_high_g)}.`);
  fill("mmi", s.mmi == null ? "non nota" : `${s.mmi} (± ${s.sigma_mmi ?? "?"})`);
  fill("pgv", s.pgv_cm_s == null ? "non nota" : `${s.pgv_cm_s} cm/s`);
  fill("away", s.event.epicentre_km == null ? "non nota" : `${s.event.epicentre_km} km`);
  const near = s.nearest_station;
  fill("nearest", near ? `${near.name || near.id}, a ${near.distance_km} km: ha registrato ${g(near.recorded_pga_g)}`
    : "nessuna: la mappa è il solo modello");
  $("within-label").textContent = `Stazioni entro ${config.radius_km} km`;
  fill("within", s.stations_within ? String(s.stations_within.count) : "non noto");
  const m = s.map;
  fill("map-version", `versione ${m.version ?? "?"}` + (m.status === "automatic" ? ", automatica (non rivista)" : m.status ? `, ${m.status}` : "")
    + (m.runs > 1 ? `, ${m.runs} elaborazioni, l'ultima il ${day(m.last_run)}` : ""));
  $("notes").replaceChildren();
  if (near && near.distance_km > config.radius_km) {
    $("notes").append(el("li", `Nessuna stazione ha registrato entro ${config.radius_km} km: qui la mappa è soprattutto modello.`));
  }
  fill("text", s.text);
  draw(s);
}

function draw(s) {
  layer.clearLayers();
  if (!place) return;
  const dot = (lat, lon, color, fill, radius, text) =>
    L.circleMarker([lat, lon], { radius, color, weight: 2, fillColor: fill, fillOpacity: 1 }).bindPopup(text).addTo(layer);
  const points = [[place.latitude, place.longitude]];
  for (const st of (s && s.stations) || []) {
    dot(st.latitude, st.longitude, "#17324d", "#fff", 5, `${st.name || st.id}: registrato ${g(st.recorded_pga_g)}, a ${st.distance_km} km`);
    points.push([st.latitude, st.longitude]);
  }
  const quake = s && quakes.find((q) => q.id === s.event.id);
  if (quake) {
    dot(quake.latitude, quake.longitude, "#d1344c", "#d1344c", 8, `Epicentro: ${quake.place}, M ${quake.magnitude}`);
    points.push([quake.latitude, quake.longitude]);
  }
  dot(place.latitude, place.longitude, "#0066cc", "#0066cc", 8, `${place.name}: centro del Comune`);
  if (points.length > 1) map.fitBounds(points, { padding: [40, 40], maxZoom: 11 });
}

function mark(id) {
  $("quake").value = id;
  for (const row of $("history").children) row.classList.toggle("current", row.dataset.id === id);
}

async function compare() {
  $("before").hidden = false;
  $("history").replaceChildren();
  $("history-note").textContent = "Leggo le mappe degli altri terremoti…";
  let h;
  try {
    h = await api(`comune/${place.istat}/storia?events=${quakes.map((q) => q.id).join(",")}`);
  } catch (error) { $("history-note").textContent = `INGV non risponde: ${error.message}`; return; }
  const top = Math.max(...h.events.map((e) => e.pga_high_g ?? e.pga_g ?? 0), 1e-9);
  for (const e of h.events) {
    const row = el("li");
    row.dataset.id = e.event.id;
    const name = el("div", null, "name");
    const link = el("a", `${day(e.event.time)} · M ${e.event.magnitude} · ${e.event.description}`);
    link.href = "#";
    link.addEventListener("click", (event) => { event.preventDefault(); show(e.event.id); });
    name.append(link, el("strong", e.pga_g == null ? "fuori mappa" : `${g(e.pga_g)}${e.rank ? ` · ${e.rank}º` : ""}`));
    row.append(name);
    if (e.pga_g != null) {
      const track = el("div", null, "track");
      const bar = el("div", null, "bar");
      bar.style.width = `${(100 * e.pga_g) / top}%`;
      track.append(bar);
      if (e.pga_low_g != null) {
        const span = el("div", null, "span");
        span.style.left = `${(100 * e.pga_low_g) / top}%`;
        span.style.width = `${(100 * (e.pga_high_g - e.pga_low_g)) / top}%`;
        track.append(span);
      }
      row.append(track);
    }
    $("history").append(row);
  }
  const none = h.without_shakemap.length;
  $("history-note").textContent =
    (none ? `${none} terremoti dell'elenco non hanno una ShakeMap. ` : "") +
    "L'ordine è per accelerazione stimata: due valori i cui intervalli si sovrappongono non sono davvero in ordine.";
  mark($("quake").value);
}

start().catch((error) => state(error.message));
