/**
 * İstanbul Trafik ve Toplu Taşıma Yoğunluğu Tahmin Servisi - Harita İstemcisi
 */

const state = {
  date: null,
  hour: null,
  serverNow: null,
  layerMode: "all",       // "all" | "roads" | "transit"
  basemapMode: "light",   // "light" | "topo" | "osm"
  activeListTab: "roads", // "roads" | "transit"
  selectedItem: null,     // { type: "road" | "transit", id: string }
  geometries: null,
  benchmarks: [],
  snapshot: null,
  snapshotCache: new Map(),
  playTimer: null,
};

let map = null;
let activeBasemapLayers = [];
let roadsLayerGroup = null;
let transitLayerGroup = null;
let hubsLayerGroup = null;

const roadPolylines = new Map();
const transitPolylines = new Map();

// 14 Toplu Taşıma Rozeti için Çakışmasız (Non-Overlapping) Hat Üzeri Konum Oranları (0.0 - 1.0)
const TRANSIT_BADGE_FRAC = {
  METROBUS: 0.14, // Avcılar - Küçükçekmece
  MARMARAY: 0.80, // Bakırköy - Florya Sahil
  M1: 0.48,       // Otogar - Bayrampaşa
  M2: 0.16,       // İTÜ - Maslak
  M3: 0.84,       // Başakşehir
  M4: 0.82,       // Kartal
  M5: 0.16,       // Ümraniye - Çakmak
  M7: 0.54,       // Alibeyköy - Yeşilpınar
  M8: 0.50,       // İçerenköy - Kayışdağı
  M9: 0.16,       // Olimpiyat - İkitelli
  M11: 0.52,      // Göktürk - Kemerburgaz (İstanbul Havalimanı Metrosu)
  T1: 0.86,       // Sultanahmet - Eminönü
  T4: 0.84,       // Sultançiftliği
  T5: 0.52,       // Eyüpsultan Haliç
};

const MODE_EMOJI = {
  "BRT / Metrobüs": "🚌",
  "Banliyö / Raylı": "🚆",
  "Metro": "🚇",
  "Tramvay": "🚋",
};

const WEATHER_ICONS = {
  clear: "☀️",
  partly_cloudy: "🌤️",
  cloudy: "☁️",
  fog: "🌫️",
  rain: "🌧️",
  heavy_rain: "⛈️",
  snow: "❄️",
};

const LEVEL_COLORS = {
  green: "#16a34a",
  yellow: "#f59e0b",
  red: "#dc2626",
};

function formatNum(n) {
  return Number(n || 0).toLocaleString("tr-TR");
}

function setBasemap(mode) {
  state.basemapMode = mode;
  for (const lyr of activeBasemapLayers) {
    if (map.hasLayer(lyr)) map.removeLayer(lyr);
  }
  activeBasemapLayers = [];

  if (mode === "light") {
    // API Key gerektirmeyen Esri Sade Açık Harita + Türkçe İlçe/Semt Etiket Katmanı
    const base = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      {
        attribution: "Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ",
        maxZoom: 16,
      }
    ).addTo(map);
    const labels = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
      {
        maxZoom: 16,
        pane: "tilePane",
      }
    ).addTo(map);
    activeBasemapLayers.push(base, labels);
  } else if (mode === "topo") {
    // API Key gerektirmeyen Esri World Topo (Parklar, deniz, mahalleler detaylı açık görünüm)
    const topo = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
      {
        attribution: "Tiles &copy; Esri",
        maxZoom: 18,
      }
    ).addTo(map);
    activeBasemapLayers.push(topo);
  } else {
    // API Key gerektirmeyen OpenStreetMap (Yumuşatılmış renklerle)
    const osm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
      className: "osm-muted-tiles",
    }).addTo(map);
    activeBasemapLayers.push(osm);
  }
}

function initMap() {
  map = L.map("map", {
    center: [41.028, 29.005],
    zoom: 11,
    zoomControl: true,
    preferCanvas: false,
  });

  // Karayolları ve Raylı Sistemlerin üst üste biniş sırasını kesinleştirmek için özel Leaflet panelleri
  map.createPane("roadsPane");
  map.getPane("roadsPane").style.zIndex = 410;

  map.createPane("transitPane");
  map.getPane("transitPane").style.zIndex = 440;

  map.createPane("stationsPane");
  map.getPane("stationsPane").style.zIndex = 460;

  setBasemap("light");

  roadsLayerGroup = L.layerGroup().addTo(map);
  transitLayerGroup = L.layerGroup().addTo(map);
  hubsLayerGroup = L.layerGroup().addTo(map);
}

function buildStaticNetworkLayers() {
  if (!state.geometries) return;

  roadsLayerGroup.clearLayers();
  transitLayerGroup.clearLayers();
  hubsLayerGroup.clearLayers();
  roadPolylines.clear();
  transitPolylines.clear();

  // =========================================================================
  // 1) 12 ANA KARAYOLU KORİDORU -> "Çift Şeritli Asfalt Otoyol Görünümü"
  //    Dış beyaz hale + asfalt kenar + kalın pürüzsüz trafik rengi + orta beyaz şerit çizgisi
  // =========================================================================
  for (const road of state.geometries.roads) {
    const halo = L.polyline(road.coordinates, {
      pane: "roadsPane",
      color: "#ffffff",
      weight: 12,
      opacity: 0.9,
      lineCap: "round",
      lineJoin: "round",
      interactive: false,
    }).addTo(roadsLayerGroup);

    const shoulder = L.polyline(road.coordinates, {
      pane: "roadsPane",
      color: "#64748b",
      weight: 9.2,
      opacity: 0.45,
      lineCap: "round",
      lineJoin: "round",
      interactive: false,
    }).addTo(roadsLayerGroup);

    const stroke = L.polyline(road.coordinates, {
      pane: "roadsPane",
      color: "#94a3b8",
      weight: 7,
      opacity: 0.94,
      lineCap: "round",
      lineJoin: "round",
    }).addTo(roadsLayerGroup);

    const centerDivider = L.polyline(road.coordinates, {
      pane: "roadsPane",
      color: "#ffffff",
      weight: 1.3,
      opacity: 0.6,
      dashArray: "6, 8",
      lineCap: "butt",
      interactive: false,
    }).addTo(roadsLayerGroup);

    stroke.on("click", () => selectRoute("road", road.id, false));
    stroke.on("mouseover", () => {
      if (!isSelected("road", road.id)) stroke.setStyle({ weight: 9 });
    });
    stroke.on("mouseout", () => {
      if (!isSelected("road", road.id)) stroke.setStyle({ weight: 7 });
    });

    roadPolylines.set(road.id, { halo, shoulder, stroke, centerDivider, coords: road.coordinates });
  }

  // =========================================================================
  // 2) 13 METRO / MARMARAY / TRAMVAY / METROBÜS HATTI -> "Demiryolu Rayı + Durak Boncukları"
  //    Koyu lacivert (#0f172a) ray yatağı + iç yoğunluk rengi + travers çizgileri + beyaz durak daireleri
  // =========================================================================
  for (const line of state.geometries.transit_lines) {
    const coords = line.coordinates;
    if (!coords || coords.length < 2) continue;

    // Koyu lacivert dış ray yatağı (Karayollarından ilk bakışta keskin biçimde ayırır)
    const railBed = L.polyline(coords, {
      pane: "transitPane",
      color: "#0f172a",
      weight: 8.5,
      opacity: 0.96,
      lineCap: "round",
      lineJoin: "round",
      interactive: false,
    }).addTo(transitLayerGroup);

    // Kırmızı / Sarı / Yeşil yolcu yoğunluğu çekirdeği
    const stroke = L.polyline(coords, {
      pane: "transitPane",
      color: "#94a3b8",
      weight: 4.5,
      opacity: 1.0,
      lineCap: "round",
      lineJoin: "round",
    }).addTo(transitLayerGroup);

    // Tren rayı travers (dikme) dokusu
    const sleepers = L.polyline(coords, {
      pane: "transitPane",
      color: "#0f172a",
      weight: 6.5,
      opacity: 0.65,
      dashArray: "2, 9",
      lineCap: "butt",
      interactive: false,
    }).addTo(transitLayerGroup);

    stroke.on("click", () => selectRoute("transit", line.id, false));
    stroke.on("mouseover", () => {
      if (!isSelected("transit", line.id)) {
        railBed.setStyle({ weight: 10.5 });
        stroke.setStyle({ weight: 6 });
      }
    });
    stroke.on("mouseout", () => {
      if (!isSelected("transit", line.id)) {
        railBed.setStyle({ weight: 8.5 });
        stroke.setStyle({ weight: 4.5 });
      }
    });

    // Hat boyunca düzenli aralıklı beyaz metro/metrobüs istasyon boncukları (○—○—○)
    const stationBeads = [];
    const targetBeads = Math.min(12, Math.max(5, Math.floor(coords.length / 16)));
    const step = Math.max(1, Math.floor((coords.length - 1) / targetBeads));
    for (let idx = 0; idx < coords.length; idx += step) {
      const bead = L.circleMarker(coords[idx], {
        pane: "stationsPane",
        radius: 3.1,
        fillColor: "#ffffff",
        color: "#0f172a",
        weight: 1.8,
        fillOpacity: 1,
      }).addTo(transitLayerGroup);
      bead.on("click", () => selectRoute("transit", line.id, false));
      stationBeads.push(bead);
    }

    // Çakışmasız konumda iki bölmeli Metro/Metrobüs Hat Rozeti (🚇 M2 | %78)
    const frac = TRANSIT_BADGE_FRAC[line.id] ?? 0.5;
    const anchorIdx = Math.min(coords.length - 1, Math.max(0, Math.floor(coords.length * frac)));
    const anchorCoord = coords[anchorIdx];
    const emoji = MODE_EMOJI[line.mode] || "🚇";

    const badgeIcon = L.divIcon({
      className: "",
      html: `
        <div class="transit-map-badge" id="tbadge-${line.id}">
          <span class="tmb-code">${emoji} ${line.code}</span>
          <span class="tmb-pct" id="tpct-${line.id}" style="background:#64748b;">--%</span>
        </div>
      `,
      iconSize: [0, 0],
    });
    const badgeMarker = L.marker(anchorCoord, { icon: badgeIcon, pane: "stationsPane" }).addTo(transitLayerGroup);
    badgeMarker.on("click", () => selectRoute("transit", line.id, false));

    transitPolylines.set(line.id, { railBed, stroke, sleepers, stationBeads, badgeMarker, coords });
  }

  // 3) Ana Aktarma Merkezleri
  for (const hub of state.geometries.hubs) {
    const marker = L.circleMarker([hub.lat, hub.lon], {
      pane: "stationsPane",
      radius: 4.8,
      fillColor: "#ffffff",
      color: "#0f172a",
      weight: 2.4,
      fillOpacity: 1,
    }).addTo(hubsLayerGroup);
    marker.bindTooltip(`<strong>🚉 ${hub.name}</strong><br/>Aktarma: ${hub.lines.join(" • ")}`, {
      direction: "top",
      offset: [0, -5],
    });
  }
}

function isSelected(type, id) {
  return state.selectedItem && state.selectedItem.type === type && state.selectedItem.id === id;
}

function applyLayerVisibility() {
  const showRoads = state.layerMode === "all" || state.layerMode === "roads";
  const showTransit = state.layerMode === "all" || state.layerMode === "transit";

  if (showRoads) {
    if (!map.hasLayer(roadsLayerGroup)) map.addLayer(roadsLayerGroup);
  } else if (map.hasLayer(roadsLayerGroup)) {
    map.removeLayer(roadsLayerGroup);
  }

  if (showTransit) {
    if (!map.hasLayer(transitLayerGroup)) map.addLayer(transitLayerGroup);
    if (!map.hasLayer(hubsLayerGroup)) map.addLayer(hubsLayerGroup);
  } else {
    if (map.hasLayer(transitLayerGroup)) map.removeLayer(transitLayerGroup);
    if (map.hasLayer(hubsLayerGroup)) map.removeLayer(hubsLayerGroup);
  }
}

async function fetchSnapshot(dateStr, hour) {
  const cacheKey = `${dateStr}|${hour}`;
  if (state.snapshotCache.has(cacheKey)) {
    return state.snapshotCache.get(cacheKey);
  }
  const resp = await fetch(`/api/predict?date=${encodeURIComponent(dateStr)}&hour=${encodeURIComponent(hour)}`);
  if (!resp.ok) throw new Error("Tahmin servisi yanıt vermedi");
  const data = await resp.json();
  state.snapshotCache.set(cacheKey, data);
  return data;
}

async function loadAndRender(dateStr, hour) {
  state.date = dateStr;
  state.hour = Number(hour);

  document.getElementById("datePicker").value = state.date;
  document.getElementById("hourSlider").value = state.hour;
  document.getElementById("hourDisplay").textContent = `${String(state.hour).padStart(2, "0")}:00`;

  try {
    const snap = await fetchSnapshot(state.date, state.hour);
    state.snapshot = snap;
    renderTopContext(snap);
    renderCityOverview(snap);
    renderMapColors(snap);
    renderTimelineBars(snap);

    if (!state.selectedItem && snap.roads.length > 0) {
      const busiest = [...snap.roads].sort((a, b) => b.congestion_pct - a.congestion_pct)[0];
      state.selectedItem = { type: "road", id: busiest.id };
    }

    renderSelectedDetail();
    renderRoutesList();
  } catch (err) {
    console.error(err);
  }
}

function renderTopContext(snap) {
  const w = snap.weather;
  const c = snap.calendar;

  const wIcon = WEATHER_ICONS[w.icon_key] || "☀️";
  const rainExtra = w.precipitation > 0 ? ` (${w.precipitation} mm)` : "";
  document.getElementById("weatherIcon").textContent = wIcon;
  document.getElementById("weatherText").textContent = `${w.temperature_2m}°C ${w.condition_tr}${rainExtra} • Rüzgâr ${w.wind_speed_10m} km/s`;

  let calIcon = "🏫";
  if (c.is_holiday) calIcon = "🎉";
  else if (c.is_weekend) calIcon = "🛋️";
  else if (!c.is_school_open) calIcon = "🏖️";

  const statusPart = c.is_holiday
    ? c.holiday_name
    : `${c.school_label} • ${c.day_name_tr}`;
  document.getElementById("calendarIcon").textContent = calIcon;
  document.getElementById("calendarText").textContent = statusPart;

  document.getElementById("dateHumanLabel").textContent = `${c.formatted_date_tr} • ${c.period_label}`;
}

function renderCityOverview(snap) {
  const cs = snap.city_summary;

  document.getElementById("cityTrafficPct").textContent = `%${cs.traffic_index_pct}`;
  document.getElementById("cityAvgSpeed").textContent = `Ort. ${cs.avg_road_speed_kmh} km/s`;
  const tBar = document.getElementById("cityTrafficBar");
  tBar.style.width = `${cs.traffic_index_pct}%`;
  tBar.style.background = cs.traffic_index_pct >= 60 ? LEVEL_COLORS.red : cs.traffic_index_pct >= 35 ? LEVEL_COLORS.yellow : LEVEL_COLORS.green;

  document.getElementById("cityTransitPct").textContent = `%${cs.avg_transit_load_pct}`;
  document.getElementById("cityTransitPax").textContent = `${formatNum(cs.total_hourly_transit_passengers)} yolcu/sa`;
  const mBar = document.getElementById("cityTransitBar");
  mBar.style.width = `${cs.avg_transit_load_pct}%`;
  mBar.style.background = cs.avg_transit_load_pct >= 68 ? LEVEL_COLORS.red : cs.avg_transit_load_pct >= 38 ? LEVEL_COLORS.yellow : LEVEL_COLORS.green;
}

function renderMapColors(snap) {
  // 1) Karayollarını Kırmızı / Sarı / Yeşil güncelle
  for (const r of snap.roads) {
    const entry = roadPolylines.get(r.id);
    if (!entry) continue;
    const selected = isSelected("road", r.id);
    entry.stroke.setStyle({
      color: r.color,
      weight: selected ? 9.5 : 7,
    });
    entry.halo.setStyle({
      color: selected ? "#2563eb" : "#ffffff",
      weight: selected ? 15 : 12,
    });
    entry.stroke.unbindTooltip();
    entry.stroke.bindTooltip(
      `<strong>🛣️ ${r.name}</strong><br/>Tahmini Hız: <b>${r.pred_speed_kmh} km/s</b> (Yoğunluk %${r.congestion_pct})<br/>Durum: ${r.label_tr}`,
      { sticky: true }
    );
  }

  // 2) Metro ve Metrobüs hatlarını Kırmızı / Sarı / Yeşil güncelle
  for (const t of snap.transit_lines) {
    const entry = transitPolylines.get(t.id);
    if (!entry) continue;
    const selected = isSelected("transit", t.id);

    entry.stroke.setStyle({
      color: t.color,
      weight: selected ? 6.5 : 4.5,
    });
    entry.railBed.setStyle({
      color: selected ? "#2563eb" : "#0f172a",
      weight: selected ? 11.5 : 8.5,
    });

    entry.stroke.unbindTooltip();
    entry.stroke.bindTooltip(
      `<strong>🚇 ${t.name}</strong><br/>Saatlik Yolcu: <b>${formatNum(t.pred_hourly_passengers)}</b> (Doluluk %${t.load_pct})<br/>Durum: ${t.label_tr}`,
      { sticky: true }
    );

    const pctEl = document.getElementById(`tpct-${t.id}`);
    if (pctEl) {
      pctEl.style.background = t.color;
      pctEl.textContent = `%${t.load_pct}`;
    }
    const badgeEl = document.getElementById(`tbadge-${t.id}`);
    if (badgeEl) {
      badgeEl.style.borderColor = selected ? "#2563eb" : "#0f172a";
      badgeEl.style.transform = selected ? "translate(-50%, -50%) scale(1.12)" : "translate(-50%, -50%)";
    }
  }
}

function renderTimelineBars(snap) {
  const container = document.getElementById("hourBars");
  container.innerHTML = "";
  for (const pt of snap.hourly_curve) {
    const col =
      pt.traffic_congestion_pct >= 60
        ? LEVEL_COLORS.red
        : pt.traffic_congestion_pct >= 35
        ? LEVEL_COLORS.yellow
        : LEVEL_COLORS.green;
    const hPct = Math.max(18, Math.min(100, pt.traffic_congestion_pct));

    const div = document.createElement("div");
    div.className = `hbar${pt.hour === state.hour ? " active" : ""}`;
    div.title = `${pt.hour_str} • Trafik Yoğunluğu %${pt.traffic_congestion_pct} • ${pt.temp_c}°C${pt.is_rainy ? " (Yağışlı)" : ""}`;
    div.innerHTML = `
      <div class="hbar-fill" style="height:${hPct}%;background:${col};"></div>
      <span class="hbar-lbl">${pt.hour % 3 === 0 ? String(pt.hour).padStart(2, "0") : ""}</span>
    `;
    div.addEventListener("click", () => {
      stopPlayback();
      loadAndRender(state.date, pt.hour);
    });
    container.appendChild(div);
  }
}

function selectRoute(type, id, fly = true) {
  state.selectedItem = { type, id };
  if (state.snapshot) {
    renderMapColors(state.snapshot);
    renderSelectedDetail();
    renderRoutesList();
  }
  if (fly) {
    const entry = type === "road" ? roadPolylines.get(id) : transitPolylines.get(id);
    if (entry && entry.coords && entry.coords.length > 1) {
      const bounds = L.latLngBounds(entry.coords);
      map.flyToBounds(bounds, { padding: [55, 55], maxZoom: 13, duration: 0.45 });
    }
  }
}

function renderSelectedDetail() {
  if (!state.snapshot || !state.selectedItem) return;
  const { type, id } = state.selectedItem;

  const pill = document.getElementById("detailStatusPill");
  const recBanner = document.getElementById("detailRecommendation");
  const chipsWrap = document.getElementById("parallelChips");
  chipsWrap.innerHTML = "";

  if (type === "road") {
    const r = state.snapshot.roads.find((x) => x.id === id);
    if (!r) return;

    document.getElementById("detailTypeTag").textContent = `🛣️ KARAYOLU TAHMİNİ • ${r.side.toUpperCase()}`;
    document.getElementById("detailTitle").textContent = r.name;

    pill.className = `status-pill ${r.level}`;
    pill.textContent = r.label_tr;

    document.getElementById("kpi1Label").textContent = "Tahmini Hız";
    document.getElementById("kpi1Val").textContent = `${r.pred_speed_kmh} km/s`;
    document.getElementById("kpi1Sub").textContent = `Açık hız: ${r.free_flow_speed_kmh} km/s`;

    document.getElementById("kpi2Label").textContent = "Araç Geçişi";
    document.getElementById("kpi2Val").textContent = formatNum(r.pred_vehicles_per_hour);
    document.getElementById("kpi2Sub").textContent = "araç / saat";

    document.getElementById("kpi3Label").textContent = "Trafik Yoğunluğu";
    document.getElementById("kpi3Val").textContent = `%${r.congestion_pct}`;
    document.getElementById("kpi3Sub").textContent = r.road_code;

    for (const lid of r.parallel_transit || []) {
      const tr = state.snapshot.transit_lines.find((t) => t.id === lid);
      if (!tr) continue;
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "p-chip";
      const labelCode = tr.code === "34" ? "Metrobüs" : tr.code;
      chip.textContent = `🚇 ${labelCode}: %${tr.load_pct} doluluk (${formatNum(tr.pred_hourly_passengers)} yolcu/sa)`;
      chip.addEventListener("click", () => {
        state.activeListTab = "transit";
        updateListTabButtons();
        selectRoute("transit", tr.id, true);
      });
      chipsWrap.appendChild(chip);
    }

    recBanner.className = "recommendation-banner";
    recBanner.textContent = r.recommendation;
  } else {
    const t = state.snapshot.transit_lines.find((x) => x.id === id);
    if (!t) return;

    document.getElementById("detailTypeTag").textContent = `🚇 TOPLU TAŞIMA TAHMİNİ • ${t.mode.toUpperCase()}`;
    document.getElementById("detailTitle").textContent = t.name;

    pill.className = `status-pill ${t.level}`;
    pill.textContent = t.label_tr;

    document.getElementById("kpi1Label").textContent = "Saatlik Yolcu";
    document.getElementById("kpi1Val").textContent = formatNum(t.pred_hourly_passengers);
    document.getElementById("kpi1Sub").textContent = "yolcu / saat";

    document.getElementById("kpi2Label").textContent = "Günlük Toplam";
    document.getElementById("kpi2Val").textContent = formatNum(t.pred_daily_passengers);
    document.getElementById("kpi2Sub").textContent = "yolcu / gün";

    document.getElementById("kpi3Label").textContent = "Hat Doluluğu";
    document.getElementById("kpi3Val").textContent = `%${t.load_pct}`;
    document.getElementById("kpi3Sub").textContent = `Zirve ref: ${formatNum(t.peak_hourly_capacity_ref)}`;

    recBanner.className = "recommendation-banner";
    recBanner.textContent = t.recommendation;
  }
}

function renderRoutesList() {
  if (!state.snapshot) return;
  const wrap = document.getElementById("routesList");
  wrap.innerHTML = "";

  if (state.activeListTab === "roads") {
    const sorted = [...state.snapshot.roads].sort((a, b) => b.congestion_pct - a.congestion_pct);
    for (const r of sorted) {
      const div = document.createElement("div");
      div.className = `route-item${isSelected("road", r.id) ? " selected" : ""}`;
      div.innerHTML = `
        <div class="ri-left">
          <span class="ri-badge" style="background:${r.color};">%${r.congestion_pct}</span>
          <div style="min-width:0;">
            <div class="ri-name">${r.name}</div>
            <div class="ri-sub">${r.side} • ${formatNum(r.pred_vehicles_per_hour)} araç/sa</div>
          </div>
        </div>
        <div class="ri-right">
          <div class="ri-metric ${r.level}">${r.pred_speed_kmh} km/s</div>
          <div class="ri-sub">${r.label_tr}</div>
        </div>
      `;
      div.addEventListener("click", () => selectRoute("road", r.id, true));
      wrap.appendChild(div);
    }
  } else {
    const sorted = [...state.snapshot.transit_lines].sort((a, b) => b.load_pct - a.load_pct);
    for (const t of sorted) {
      const div = document.createElement("div");
      div.className = `route-item${isSelected("transit", t.id) ? " selected" : ""}`;
      div.innerHTML = `
        <div class="ri-left">
          <span class="ri-badge" style="background:#0f172a;border-left:4px solid ${t.color};">${t.code}</span>
          <div style="min-width:0;">
            <div class="ri-name">${t.name}</div>
            <div class="ri-sub">${t.mode} • Günlük ${formatNum(t.pred_daily_passengers)}</div>
          </div>
        </div>
        <div class="ri-right">
          <div class="ri-metric ${t.level}">%${t.load_pct}</div>
          <div class="ri-sub">${formatNum(t.pred_hourly_passengers)}/sa</div>
        </div>
      `;
      div.addEventListener("click", () => selectRoute("transit", t.id, true));
      wrap.appendChild(div);
    }
  }
}

function renderBenchmarksTable() {
  const tbody = document.getElementById("benchmarkTableBody");
  tbody.innerHTML = "";
  for (const row of state.benchmarks) {
    const tr = document.createElement("tr");
    if (row.selected) tr.className = "selected-model";
    tr.innerHTML = `
      <td>${row.task}</td>
      <td>${row.model}</td>
      <td>${formatNum(row.MAE)}</td>
      <td>${formatNum(row.RMSE)}</td>
      <td>%${row.MAPE_pct}</td>
      <td>${Number(row.R2).toFixed(4)}</td>
    `;
    tbody.appendChild(tr);
  }
}

function shiftDate(isoDate, deltaDays) {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
  return dt.toISOString().slice(0, 10);
}

function updateListTabButtons() {
  document.querySelectorAll(".list-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === state.activeListTab);
  });
}

function stopPlayback() {
  if (state.playTimer) {
    clearInterval(state.playTimer);
    state.playTimer = null;
    document.getElementById("btnPlayHours").textContent = "▶";
  }
}

function wireEvents() {
  document.getElementById("datePicker").addEventListener("change", (e) => {
    if (e.target.value) {
      stopPlayback();
      loadAndRender(e.target.value, state.hour);
    }
  });

  document.getElementById("btnPrevDay").addEventListener("click", () => {
    stopPlayback();
    loadAndRender(shiftDate(state.date, -1), state.hour);
  });

  document.getElementById("btnNextDay").addEventListener("click", () => {
    stopPlayback();
    loadAndRender(shiftDate(state.date, 1), state.hour);
  });

  document.getElementById("btnNow").addEventListener("click", () => {
    stopPlayback();
    const now = state.serverNow || {
      date: new Date().toISOString().slice(0, 10),
      hour: new Date().getHours(),
    };
    loadAndRender(now.date, now.hour);
  });

  document.getElementById("hourSlider").addEventListener("input", (e) => {
    stopPlayback();
    const h = Number(e.target.value);
    document.getElementById("hourDisplay").textContent = `${String(h).padStart(2, "0")}:00`;
    loadAndRender(state.date, h);
  });

  document.getElementById("btnPlayHours").addEventListener("click", () => {
    if (state.playTimer) {
      stopPlayback();
      return;
    }
    document.getElementById("btnPlayHours").textContent = "⏸";
    state.playTimer = setInterval(() => {
      const nextHour = (state.hour + 1) % 24;
      loadAndRender(state.date, nextHour);
    }, 700);
  });

  // Harita Katman Filtreleri
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.layerMode = btn.dataset.layer;
      applyLayerVisibility();
      if (state.layerMode === "roads" && state.activeListTab !== "roads") {
        state.activeListTab = "roads";
        updateListTabButtons();
        renderRoutesList();
      } else if (state.layerMode === "transit" && state.activeListTab !== "transit") {
        state.activeListTab = "transit";
        updateListTabButtons();
        renderRoutesList();
      }
    });
  });

  // Harita Altlığı Seçici (Sade Açık / Detaylı / Sokak)
  document.querySelectorAll(".bm-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".bm-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      setBasemap(btn.dataset.basemap);
    });
  });

  // Sağ Liste Sekmeleri
  document.querySelectorAll(".list-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeListTab = btn.dataset.tab;
      updateListTabButtons();
      renderRoutesList();
    });
  });

  // GBDT Karşılaştırma Tablosu Modalı
  const modal = document.getElementById("benchmarkModal");
  document.getElementById("btnOpenBenchmarks").addEventListener("click", () => {
    modal.classList.remove("hidden");
  });
  document.getElementById("btnCloseBenchmarks").addEventListener("click", () => {
    modal.classList.add("hidden");
  });
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });
}

async function bootstrap() {
  initMap();
  wireEvents();

  const resp = await fetch("/api/network");
  const netPayload = await resp.json();
  state.serverNow = netPayload.server_now;
  state.geometries = netPayload.geometries;
  state.benchmarks = netPayload.benchmarks || [];

  buildStaticNetworkLayers();
  renderBenchmarksTable();

  await loadAndRender(state.serverNow.date, state.serverNow.hour);
}

window.addEventListener("DOMContentLoaded", bootstrap);
