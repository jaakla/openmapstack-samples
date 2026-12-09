/* Estonia Satellite Embeddings Browser — OpenMapStack v1 / openmapstack-views/0.1
 * 8 Interactive Operations over Multi-Year (2018/2021/2025) 64-D AlphaEarth Embeddings:
 *   1. Single-Year Similarity (Cosine, Angular, Euclidean L2, Manhattan L1, Gaussian RBF) + Few-Shot Multi-Reference
 *   2. Multi-Year Diff & Click-on-Diff Similarity (Total Change, Same Change Type, Same Change Amount)
 *   3. Vector Arithmetic (+ Positive / - Negative Few-Shot Query)
 *   4. Rarity & Local Edge Anomaly Map
 *   5. Unsupervised Spherical K-Means++ Clustering (auto-labeled via n=64 prototypes)
 *   6. 3-Year Trajectory (2018 -> 2021 -> 2025 Abrupt Jump / Sustained Drift / Cumulative)
 *   7. Distant Analog Finder (Exclude Local Radius + Top-5 Distant Matches)
 *   8. Global Mean / Land Mean / Density Mode Typicality Heatmap
 */

const BASEMAPS = {
  dark: "https://tiles.goplex.ee/styles/5.7.2/dark.json",
  light: "https://tiles.goplex.ee/styles/5.7.2/white.json",
};

const CANONICAL = {
  opMode: "single",
  year: 2025,
  yearA: 2018,
  yearB: 2025,
  diffSubmode: "change_mag",
  metric: "cosine",
  cutoff: 0.6,
  mode: "similarity",
  palette: "magma",
  opacity: 0.82,
  patchAvg: false,
  queryLon: 24.65,
  queryLat: 59.62,
  queryLabel: "Gulf of Finland",
};

const METRIC_INFO = {
  cosine: { label: "Cosine Similarity", short: "cos", min: -1, max: 1, defaultCutoff: 0.6 },
  angular: { label: "Angular Similarity (1−θ/π)", short: "ang", min: 0, max: 1, defaultCutoff: 0.7 },
  euclidean: { label: "Euclidean L2 Similarity", short: "L2", min: 0, max: 1, defaultCutoff: 0.55 },
  manhattan: { label: "Manhattan L1 Similarity", short: "L1", min: 0, max: 1, defaultCutoff: 0.55 },
  rbf: { label: "Gaussian RBF (σ=0.35)", short: "rbf", min: 0, max: 1, defaultCutoff: 0.25 },
  change_mag: { label: "Multi-Year Change (1−dot)", short: "Δ", min: 0, max: 0.6, defaultCutoff: 0.1 },
  change_dir_sim: { label: "Same Change Type (cos Δv)", short: "cosΔ", min: -1, max: 1, defaultCutoff: 0.35 },
  change_amt_sim: { label: "Same Change Amount", short: "simΔ", min: 0, max: 1, defaultCutoff: 0.85 },
  arithmetic: { label: "Vector Arithmetic Cosine", short: "arith", min: -1, max: 1, defaultCutoff: 0.35 },
  global_rarity: { label: "Global Rarity (1−dot μ)", short: "rare", min: 0, max: 1, defaultCutoff: 0.45 },
  local_edge: { label: "Local Edge Contrast", short: "edge", min: 0, max: 0.5, defaultCutoff: 0.08 },
  cluster: { label: "Unsupervised K-Means", short: "C", min: 0, max: 16, defaultCutoff: 0 },
  traj_abrupt: { label: "Abrupt Jump |Δ2−Δ1|", short: "jump", min: 0, max: 0.5, defaultCutoff: 0.07 },
  traj_sustained: { label: "Sustained Drift (18→25)", short: "drift", min: 0, max: 0.5, defaultCutoff: 0.08 },
  traj_total: { label: "Cumulative Activity (Δ1+Δ2)", short: "path", min: 0, max: 0.8, defaultCutoff: 0.14 },
  analog: { label: "Distant Analog Similarity", short: "twin", min: -1, max: 1, defaultCutoff: 0.7 },
  mean_land: { label: "Sim to Land-Only Mean", short: "μ_land", min: -1, max: 1, defaultCutoff: 0.75 },
  mode_land: { label: "Sim to Land-Only Mode", short: "M_land", min: -1, max: 1, defaultCutoff: 0.75 },
  mean_all: { label: "Sim to Global Mean (All)", short: "μ_all", min: -1, max: 1, defaultCutoff: 0.7 },
  mode_all: { label: "Sim to Global Mode (All)", short: "M_all", min: -1, max: 1, defaultCutoff: 0.85 },
};

// Qualitative 16-color palette for K-Means clusters (high contrast, colorblind-conscious)
const CLUSTER_COLORS = [
  [31, 120, 180],
  [51, 160, 44],
  [227, 26, 28],
  [255, 127, 0],
  [106, 61, 154],
  [177, 89, 40],
  [166, 206, 227],
  [178, 223, 138],
  [251, 154, 153],
  [253, 191, 111],
  [202, 178, 214],
  [255, 255, 153],
  [0, 178, 169],
  [231, 41, 138],
  [102, 166, 30],
  [230, 171, 2],
];

const R_EARTH = 6378137.0;

// Exact AlphaEarth int8 dequantization LUT: ((v / 127.5)^2) * sign(v)
const DEQUANT_LUT = new Float32Array(256);
for (let i = 0; i < 256; i++) {
  const v = i - 128;
  if (v === -128) DEQUANT_LUT[i] = 0;
  else {
    const n = v / 127.5;
    DEQUANT_LUT[i] = n * n * (v < 0 ? -1 : v > 0 ? 1 : 0);
  }
}

const PALETTE_STOPS = {
  magma: [
    [0.0, [20, 14, 54]],
    [0.25, [81, 18, 124]],
    [0.5, [183, 55, 121]],
    [0.75, [252, 137, 97]],
    [1.0, [252, 253, 191]],
  ],
  inferno: [
    [0.0, [16, 11, 46]],
    [0.25, [87, 16, 110]],
    [0.5, [188, 55, 84]],
    [0.75, [249, 142, 9]],
    [1.0, [252, 255, 164]],
  ],
  viridis: [
    [0.0, [68, 1, 84]],
    [0.25, [59, 82, 139]],
    [0.5, [33, 145, 140]],
    [0.75, [94, 201, 98]],
    [1.0, [253, 231, 37]],
  ],
  plasma: [
    [0.0, [13, 8, 135]],
    [0.25, [126, 3, 168]],
    [0.5, [204, 71, 120]],
    [0.75, [248, 149, 64]],
    [1.0, [240, 249, 33]],
  ],
  rdbu: [
    [0.0, [33, 102, 172]],
    [0.25, [103, 169, 207]],
    [0.5, [242, 242, 242]],
    [0.75, [239, 138, 98]],
    [1.0, [178, 24, 43]],
  ],
};

function buildColorLUT(paletteName) {
  const stops = PALETTE_STOPS[paletteName] || PALETTE_STOPS.magma;
  const lut = new Uint8Array(256 * 3);
  for (let i = 0; i < 256; i++) {
    const t = i / 255;
    let s0 = stops[0];
    let s1 = stops[stops.length - 1];
    for (let k = 0; k < stops.length - 1; k++) {
      if (t >= stops[k][0] && t <= stops[k + 1][0]) {
        s0 = stops[k];
        s1 = stops[k + 1];
        break;
      }
    }
    const f = (t - s0[0]) / Math.max(s1[0] - s0[0], 1e-6);
    lut[i * 3] = Math.round(s0[1][0] + (s1[1][0] - s0[1][0]) * f);
    lut[i * 3 + 1] = Math.round(s0[1][1] + (s1[1][1] - s0[1][1]) * f);
    lut[i * 3 + 2] = Math.round(s0[1][2] + (s1[1][2] - s0[1][2]) * f);
  }
  return lut;
}

function paletteCssGradient(paletteName) {
  const stops = PALETTE_STOPS[paletteName] || PALETTE_STOPS.magma;
  return `linear-gradient(90deg, ${stops
    .map(([p, [r, g, b]]) => `rgb(${r}, ${g}, ${b}) ${(p * 100).toFixed(0)}%`)
    .join(", ")})`;
}

function lonLatToMercator(lon, lat) {
  const x = (R_EARTH * lon * Math.PI) / 180.0;
  const y = R_EARTH * Math.log(Math.tan(Math.PI / 4.0 + ((lat * Math.PI) / 180.0) / 2.0));
  return [x, y];
}

function mercatorToLonLat(x, y) {
  const lon = (x / R_EARTH) * (180.0 / Math.PI);
  const lat = (2.0 * Math.atan(Math.exp(y / R_EARTH)) - Math.PI / 2.0) * (180.0 / Math.PI);
  return [lon, lat];
}

function haversineKm(lon1, lat1, lon2, lat2) {
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) ** 2;
  return 6371.0 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function bboxToCorners(bbox4326) {
  const [w, s, e, n] = bbox4326;
  return [
    [w, n],
    [e, n],
    [e, s],
    [w, s],
  ];
}

const EMPTY_PNG =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";

function lonLatToUtm(lonDeg, latDeg, zone) {
  const a = 6378137.0;
  const f = 1 / 298.257223563;
  const k0 = 0.9996;
  const e2 = f * (2 - f);
  const ep2 = e2 / (1 - e2);
  const lat = (latDeg * Math.PI) / 180;
  const lon = (lonDeg * Math.PI) / 180;
  const lon0 = (((zone - 1) * 6 - 180 + 3) * Math.PI) / 180;
  const sinLat = Math.sin(lat);
  const cosLat = Math.cos(lat);
  const tanLat = Math.tan(lat);
  const N = a / Math.sqrt(1 - e2 * sinLat * sinLat);
  const T = tanLat * tanLat;
  const C = ep2 * cosLat * cosLat;
  const A = cosLat * (lon - lon0);
  const e4 = e2 * e2;
  const e6 = e4 * e2;
  const M =
    a *
    ((1 - e2 / 4 - (3 * e4) / 64 - (5 * e6) / 256) * lat -
      ((3 * e2) / 8 + (3 * e4) / 32 + (45 * e6) / 1024) * Math.sin(2 * lat) +
      ((15 * e4) / 256 + (45 * e6) / 1024) * Math.sin(4 * lat) -
      ((35 * e6) / 3072) * Math.sin(6 * lat));
  const x =
    k0 *
      N *
      (A +
        ((1 - T + C) * A * A * A) / 6 +
        ((5 - 18 * T + T * T + 72 * C - 58 * ep2) * Math.pow(A, 5)) / 120) +
    500000.0;
  const y =
    k0 *
    (M +
      N *
        tanLat *
        ((A * A) / 2 +
          ((5 - T + 9 * C + 4 * C * C) * Math.pow(A, 4)) / 24 +
          ((61 - 58 * T + T * T + 600 * C - 330 * ep2) * Math.pow(A, 6)) / 720));
  return [x, y];
}

const CLC_LABELS = {
  "111": "Continuous urban fabric",
  "112": "Discontinuous urban fabric",
  "121": "Industrial or commercial units",
  "122": "Road and rail networks",
  "123": "Port areas",
  "124": "Airports",
  "131": "Mineral extraction sites",
  "132": "Dump sites",
  "133": "Construction sites",
  "141": "Green urban areas",
  "142": "Sport and leisure facilities",
  "211": "Non-irrigated arable land",
  "231": "Pastures",
  "242": "Complex cultivation patterns",
  "243": "Agriculture with significant natural vegetation",
  "311": "Broad-leaved forest",
  "312": "Coniferous forest",
  "313": "Mixed forest",
  "321": "Natural grasslands",
  "322": "Moors and heathland",
  "324": "Transitional woodland-shrub",
  "331": "Beaches, dunes, sands",
  "332": "Bare rocks",
  "333": "Sparsely vegetated areas",
  "411": "Inland marshes",
  "412": "Peat bogs",
  "421": "Salt marshes",
  "511": "Water courses",
  "512": "Water bodies",
  "521": "Coastal lagoons",
  "522": "Estuaries",
  "523": "Sea and ocean",
};

const state = {
  theme: "dark",
  meta: null,
  pcaDataUri: null,
  cubesByYear: {},
  tilesByYear: {},
  cogCache: new Map(),
  describeCache: new Map(),
  prototypePhotos: null,
  photoTopMatches: [],
  photoActiveIdx: 0,
  photoSlideById: {},
  lastPrimaryProtoId: null,
  photoMinimized: window.innerWidth <= 760,
  prototypes: [],
  landmarksGeojson: null,
  aoiGeojson: null,

  opMode: CANONICAL.opMode,
  year: CANONICAL.year,
  yearA: CANONICAL.yearA,
  yearB: CANONICAL.yearB,
  diffSubmode: CANONICAL.diffSubmode,
  metric: CANONICAL.metric,

  // Single-year few-shot multi-reference state
  fewShotMode: "single", // "single" | "multi"
  fewShotAgg: "centroid", // "centroid" | "max" | "min"
  fewShotPoints: [], // [{ uid, lon, lat, label, decodedClass, decodedName, clcHint, vector, norm, included }]
  fewShotMarkers: [],
  fewShotSeq: 0,

  // Vector arithmetic state
  arithSign: "pos",
  arithAlpha: 0.7,
  arithPoints: [], // [{ sign: 'pos'|'neg', lon, lat, label, vector }]

  // Anomaly state
  anomalySubmode: "global_rarity",

  // K-Means clustering state
  kmeansK: 8,
  clusterLabels: null, // Int16Array (H * W)
  clusterMeta: [], // [{ id, count, pct, label, clc, color }]
  clusterIsolate: -1, // -1 = all

  // Trajectory state
  trajSubmode: "traj_abrupt",

  // Distant analog state
  analogRadiusKm: 25,

  // Global mean / mode state
  centralSubmode: "mean_land",
  centralMedoid: null, // { lon, lat, cos }

  simGrid: null,
  simMin: -1,
  simMax: 1,
  simDataUrl: EMPTY_PNG,
  hires: null,

  query: null,
  mode: CANONICAL.mode,
  palette: CANONICAL.palette,
  colorLUT: buildColorLUT(CANONICAL.palette),
  cutoff: CANONICAL.cutoff,
  opacity: CANONICAL.opacity,
  patchAvg: CANONICAL.patchAvg,
  groupAnalysis: true,
  groupContext: true,

  map: null,
  marker: null,
  offscreenCanvas: document.createElement("canvas"),
  hiresCanvas: document.createElement("canvas"),
  sortCol: "sim_to_sea",
  sortAsc: false,
  describeSeq: 0,
};

const el = {
  statusBanner: document.getElementById("status-banner"),
  statusText: document.getElementById("status-text"),
  exploratoryBanner: document.getElementById("exploratory-banner"),
  btnResetCanonical: document.getElementById("btn-reset-canonical"),
  btnTheme: document.getElementById("btn-theme"),
  themeIcon: document.getElementById("theme-icon"),
  basemapSwitch: document.getElementById("basemap-switch"),
  opSelect: document.getElementById("op-select"),
  singleYearRow: document.getElementById("single-year-row"),
  yearSelect: document.getElementById("year-select"),
  metricRow: document.getElementById("metric-row"),
  metricSelect: document.getElementById("metric-select"),
  fewshotControls: document.getElementById("fewshot-controls"),
  fewshotModeGroup: document.getElementById("fewshot-mode-group"),
  fewshotDetails: document.getElementById("fewshot-details"),
  fewshotAgg: document.getElementById("fewshot-agg"),
  fewshotCoherence: document.getElementById("fewshot-coherence"),
  fewshotTbody: document.getElementById("fewshot-tbody"),
  btnFsDropOutliers: document.getElementById("btn-fs-drop-outliers"),
  btnFsClear: document.getElementById("btn-fs-clear"),
  diffControls: document.getElementById("diff-controls"),
  yearASelect: document.getElementById("year-a-select"),
  yearBSelect: document.getElementById("year-b-select"),
  diffSubmode: document.getElementById("diff-submode"),
  arithControls: document.getElementById("arith-controls"),
  arithSignGroup: document.getElementById("arith-sign-group"),
  arithAlpha: document.getElementById("arith-alpha"),
  arithAlphaVal: document.getElementById("arith-alpha-val"),
  arithChips: document.getElementById("arith-chips"),
  btnArithClear: document.getElementById("btn-arith-clear"),
  anomalyControls: document.getElementById("anomaly-controls"),
  anomalySubmode: document.getElementById("anomaly-submode"),
  clusterControls: document.getElementById("cluster-controls"),
  kmeansK: document.getElementById("kmeans-k"),
  kmeansKVal: document.getElementById("kmeans-k-val"),
  btnRunKmeans: document.getElementById("btn-run-kmeans"),
  btnKmeansAll: document.getElementById("btn-kmeans-all"),
  clusterLegend: document.getElementById("cluster-legend"),
  trajControls: document.getElementById("traj-controls"),
  trajSubmode: document.getElementById("traj-submode"),
  analogControls: document.getElementById("analog-controls"),
  analogRadius: document.getElementById("analog-radius"),
  analogRadiusVal: document.getElementById("analog-radius-val"),
  analogResults: document.getElementById("analog-results"),
  centralControls: document.getElementById("central-controls"),
  centralSubmode: document.getElementById("central-submode"),
  btnFlyMedoid: document.getElementById("btn-fly-medoid"),
  presetGrid: document.getElementById("preset-grid"),
  queryEmpty: document.getElementById("query-empty"),
  queryInfo: document.getElementById("query-info"),
  queryLabel: document.getElementById("query-label"),
  queryCoords: document.getElementById("query-coords"),
  verbalHeadline: document.getElementById("verbal-headline"),
  verbalPrototypes: document.getElementById("verbal-prototypes"),
  verbalOsm: document.getElementById("verbal-osm"),
  btnClear: document.getElementById("btn-clear"),
  metricAbove: document.getElementById("metric-above"),
  metricMedian: document.getElementById("metric-median"),
  metricMs: document.getElementById("metric-ms"),
  histRange: document.getElementById("hist-range"),
  histCanvas: document.getElementById("hist-canvas"),
  vecTitle: document.getElementById("vec-title"),
  vecCanvas: document.getElementById("vec-canvas"),
  vecNorm: document.getElementById("vec-norm"),
  benchmarkFilter: document.getElementById("benchmark-filter"),
  benchmarkTable: document.getElementById("benchmark-table"),
  benchmarkTbody: document.getElementById("benchmark-tbody"),
  layerMode: document.getElementById("layer-mode"),
  paletteSelect: document.getElementById("palette-select"),
  cutoffSlider: document.getElementById("cutoff-slider"),
  cutoffVal: document.getElementById("cutoff-val"),
  opacitySlider: document.getElementById("opacity-slider"),
  opacityVal: document.getElementById("opacity-val"),
  chkPatch: document.getElementById("chk-patch"),
  chkGroupAnalysis: document.getElementById("chk-group-analysis"),
  chkGroupContext: document.getElementById("chk-group-context"),
  btnHires: document.getElementById("btn-hires"),
  btnHiresClear: document.getElementById("btn-hires-clear"),
  hiresStatus: document.getElementById("hires-status"),
  metaGridInfo: document.getElementById("meta-grid-info"),
  hoverHud: document.getElementById("hover-hud"),
  hoverSim: document.getElementById("hover-sim"),
  hoverCoords: document.getElementById("hover-coords"),
  photoCard: document.getElementById("photo-card"),
  btnPhotoExpand: document.getElementById("btn-photo-expand"),
  photoBarLabel: document.getElementById("photo-bar-label"),
  photoRankPills: document.getElementById("photo-rank-pills"),
  btnPhotoMin: document.getElementById("btn-photo-min"),
  photoLink: document.getElementById("photo-link"),
  photoImg: document.getElementById("photo-img"),
  btnPhotoPrev: document.getElementById("btn-photo-prev"),
  btnPhotoNext: document.getElementById("btn-photo-next"),
  photoDots: document.getElementById("photo-dots"),
  photoSimBadge: document.getElementById("photo-sim-badge"),
  photoDesc: document.getElementById("photo-desc"),
  photoCreditLink: document.getElementById("photo-credit-link"),
  legendCard: document.getElementById("legend-card"),
  legendHeading: document.getElementById("legend-heading"),
  legendRes: document.getElementById("legend-res"),
  legendBar: document.getElementById("legend-bar"),
  legendMin: document.getElementById("legend-min"),
  legendMid: document.getElementById("legend-mid"),
  legendMax: document.getElementById("legend-max"),
  sidebar: document.getElementById("sidebar"),
  btnToggleSidebar: document.getElementById("btn-toggle-sidebar"),
};

function setStatus(kind, msg) {
  el.statusBanner.className = `status-banner ${kind}`;
  el.statusText.textContent = msg;
}

function activeMetricKey() {
  if (state.opMode === "single") return state.metric;
  if (state.opMode === "diff") return state.diffSubmode;
  if (state.opMode === "anomaly") return state.anomalySubmode;
  if (state.opMode === "trajectory") return state.trajSubmode;
  if (state.opMode === "central") return state.centralSubmode;
  return state.opMode; // arithmetic | cluster | analog
}

function updateExploratoryState() {
  const isFile = window.location.protocol === "file:";
  const isCanonical =
    state.opMode === CANONICAL.opMode &&
    state.year === CANONICAL.year &&
    state.metric === CANONICAL.metric &&
    state.fewShotMode === "single" &&
    Math.abs(state.cutoff - CANONICAL.cutoff) < 1e-4 &&
    state.patchAvg === CANONICAL.patchAvg &&
    (isFile || state.mode === CANONICAL.mode);

  document.documentElement.setAttribute("data-oms-state", isCanonical ? "canonical" : "exploratory");
  el.exploratoryBanner.classList.toggle("hidden", isCanonical);
}

function configureSliderRangeForMetric(metricKey, resetValue = false) {
  const info = METRIC_INFO[metricKey] || METRIC_INFO.cosine;
  state.simMin = info.min;
  state.simMax = info.max;
  el.cutoffSlider.min = String(info.min);
  el.cutoffSlider.max = String(Math.max(info.min + 0.02, info.max - 0.02));
  if (resetValue) state.cutoff = info.defaultCutoff;
  else state.cutoff = Math.min(info.max - 0.02, Math.max(info.min, state.cutoff));
  el.cutoffSlider.value = state.cutoff.toFixed(2);
  el.cutoffVal.textContent = state.cutoff.toFixed(2);
  el.histRange.textContent = `[${info.min} … ${info.max > 0 ? "+" : ""}${info.max}]`;
}

async function ensureYearLoaded(year) {
  if (state.cubesByYear[year]) return state.cubesByYear[year];
  if (window.location.protocol === "file:") return null;
  setStatus("loading", `Loading ${year} Estonia 64-D cube (~20 MB gzip)…`);
  const resp = await fetch(`data/derived/estonia_aef_${year}.bin.gz`);
  if (!resp.ok) throw new Error(`Failed to load year ${year} cube (${resp.status})`);
  const rawAb = await resp.arrayBuffer();
  const rawU8 = new Uint8Array(rawAb);
  let chw;
  // Detect gzip magic bytes (0x1f 0x8b); handles both raw .bin.gz (GitHub Pages / http.server) and CDN-decoded responses
  if (rawU8.length >= 2 && rawU8[0] === 0x1f && rawU8[1] === 0x8b) {
    if (typeof DecompressionStream !== "function") {
      throw new Error("Browser does not support native gzip DecompressionStream");
    }
    const ds = new DecompressionStream("gzip");
    const ab = await new Response(new Blob([rawU8]).stream().pipeThrough(ds)).arrayBuffer();
    chw = new Int8Array(ab);
  } else {
    chw = new Int8Array(rawAb);
  }
  const hw = state.meta.width * state.meta.height;
  const bands = 64;
  // Transpose band-major CHW (64, H*W) -> pixel-major HWC (H*W, 64) for fast similarity inner loops
  const hwc = new Int8Array(hw * bands);
  for (let b = 0; b < bands; b++) {
    const bOff = b * hw;
    for (let i = 0; i < hw; i++) {
      hwc[i * 64 + b] = chw[bOff + i];
    }
  }
  state.cubesByYear[year] = hwc;
  return hwc;
}

async function ensureTilesManifest(year) {
  if (state.tilesByYear[year]) return state.tilesByYear[year];
  const resp = await fetch(`data/derived/estonia_aef_${year}.json`);
  if (!resp.ok) throw new Error(`Failed to load ${year} tile index (${resp.status})`);
  const meta = await resp.json();
  state.tilesByYear[year] = meta.tiles || [];
  return state.tilesByYear[year];
}

function syncOpModeUI() {
  const op = state.opMode;
  el.opSelect.value = op;
  el.singleYearRow.classList.toggle("hidden", op === "diff" || op === "trajectory");
  el.metricRow.classList.toggle("hidden", op !== "single" && op !== "analog");
  el.fewshotControls.classList.toggle("hidden", op !== "single");
  el.diffControls.classList.toggle("hidden", op !== "diff");
  el.arithControls.classList.toggle("hidden", op !== "arithmetic");
  el.anomalyControls.classList.toggle("hidden", op !== "anomaly");
  el.clusterControls.classList.toggle("hidden", op !== "cluster");
  el.trajControls.classList.toggle("hidden", op !== "trajectory");
  el.analogControls.classList.toggle("hidden", op !== "analog");
  el.centralControls.classList.toggle("hidden", op !== "central");
}

async function resetToCanonical() {
  state.opMode = CANONICAL.opMode;
  state.year = CANONICAL.year;
  state.yearA = CANONICAL.yearA;
  state.yearB = CANONICAL.yearB;
  state.diffSubmode = CANONICAL.diffSubmode;
  state.metric = CANONICAL.metric;
  state.cutoff = CANONICAL.cutoff;
  state.mode = CANONICAL.mode;
  state.palette = CANONICAL.palette;
  state.colorLUT = buildColorLUT(CANONICAL.palette);
  state.opacity = CANONICAL.opacity;
  state.patchAvg = CANONICAL.patchAvg;
  state.groupAnalysis = true;
  state.groupContext = true;
  state.clusterIsolate = -1;
  state.fewShotMode = "single";
  state.fewShotAgg = "centroid";
  state.fewShotPoints = [];
  clearFewShotMarkers();
  syncFewShotUI();

  el.yearSelect.value = String(CANONICAL.year);
  el.metricSelect.value = CANONICAL.metric;
  el.paletteSelect.value = CANONICAL.palette;
  el.opacitySlider.value = String(CANONICAL.opacity);
  el.opacityVal.textContent = `${Math.round(CANONICAL.opacity * 100)}%`;
  el.chkPatch.checked = false;
  el.chkGroupAnalysis.checked = true;
  el.chkGroupContext.checked = true;

  syncOpModeUI();
  configureSliderRangeForMetric("cosine", true);
  const isFile = window.location.protocol === "file:";
  setOverlayMode(isFile && !state.cubesByYear[CANONICAL.year] ? "pca" : CANONICAL.mode);

  if (state.cubesByYear[CANONICAL.year]) {
    await runQueryAt(CANONICAL.queryLon, CANONICAL.queryLat, CANONICAL.queryLabel);
  }
  updateLegend();
  updateExploratoryState();
}

function setupTabs() {
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      tabs.forEach((other) => {
        const active = other === tab;
        other.classList.toggle("active", active);
        other.setAttribute("aria-selected", active ? "true" : "false");
        const panel = document.getElementById(other.getAttribute("aria-controls"));
        if (panel) panel.hidden = !active;
      });
    });
  });
}

function setupTableSortingAndFilter() {
  if (!el.benchmarkTable || !el.benchmarkTbody) return;
  el.benchmarkTbody.addEventListener("click", (ev) => {
    const tr = ev.target.closest("tr[data-lon]");
    if (!tr) return;
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
    runQueryAt(parseFloat(tr.dataset.lon), parseFloat(tr.dataset.lat), tr.dataset.label || "Landmark");
  });

  if (el.benchmarkFilter) {
    el.benchmarkFilter.addEventListener("input", () => {
      const q = el.benchmarkFilter.value.trim().toLowerCase();
      el.benchmarkTbody.querySelectorAll("tr").forEach((tr) => {
        const hay = `${tr.dataset.name || ""} ${tr.dataset.land_cover_class || ""}`.toLowerCase();
        tr.style.display = !q || hay.includes(q) ? "" : "none";
      });
    });
  }

  el.benchmarkTable.querySelectorAll("th[data-col]").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.dataset.col;
      if (state.sortCol === col) state.sortAsc = !state.sortAsc;
      else {
        state.sortCol = col;
        state.sortAsc = col === "name" || col === "land_cover_class";
      }
      const rows = Array.from(el.benchmarkTbody.querySelectorAll("tr"));
      rows.sort((a, b) => {
        const av = a.dataset[col] ?? "";
        const bv = b.dataset[col] ?? "";
        const an = parseFloat(av);
        const bn = parseFloat(bv);
        const cmp = !Number.isNaN(an) && !Number.isNaN(bn) ? an - bn : av.localeCompare(bv);
        return state.sortAsc ? cmp : -cmp;
      });
      rows.forEach((r) => el.benchmarkTbody.appendChild(r));
    });
  });
}

function sampleVectorFromCube(cubeObj, lon, lat, patchAvg) {
  const [xMin, yMin, xMax, yMax] = cubeObj.bbox_3857;
  const [x, y] = lonLatToMercator(lon, lat);
  if (x < xMin || x > xMax || y < yMin || y > yMax) return null;

  const col = Math.min(cubeObj.width - 1, Math.max(0, Math.floor(((x - xMin) / (xMax - xMin)) * cubeObj.width)));
  const row = Math.min(cubeObj.height - 1, Math.max(0, Math.floor(((yMax - y) / (yMax - yMin)) * cubeObj.height)));

  const vec = new Float32Array(64);
  const data = cubeObj.cube;
  const radius = patchAvg ? 1 : 0;
  let count = 0;

  for (let dr = -radius; dr <= radius; dr++) {
    const r = row + dr;
    if (r < 0 || r >= cubeObj.height) continue;
    for (let dc = -radius; dc <= radius; dc++) {
      const c = col + dc;
      if (c < 0 || c >= cubeObj.width) continue;
      const offset = (r * cubeObj.width + c) * 64;
      if (data[offset] === -128) continue;
      for (let b = 0; b < 64; b++) vec[b] += DEQUANT_LUT[data[offset + b] + 128];
      count++;
    }
  }
  if (count === 0) return null;

  let normSq = 0;
  for (let b = 0; b < 64; b++) {
    vec[b] /= count;
    normSq += vec[b] * vec[b];
  }
  const norm = Math.sqrt(normSq);
  if (norm < 1e-6) return null;
  for (let b = 0; b < 64; b++) vec[b] /= norm;
  return { vector: vec, norm, row, col };
}

function computeSingleYearField(cubeData, numPixels, qVec, metric) {
  const out = new Float32Array(numPixels);
  const lut = DEQUANT_LUT;

  if (metric === "manhattan") {
    for (let p = 0; p < numPixels; p++) {
      const base = p << 6;
      if (cubeData[base] === -128) {
        out[p] = NaN;
        continue;
      }
      let l1 = 0.0;
      for (let b = 0; b < 64; b += 4) {
        l1 +=
          Math.abs(lut[cubeData[base + b] + 128] - qVec[b]) +
          Math.abs(lut[cubeData[base + b + 1] + 128] - qVec[b + 1]) +
          Math.abs(lut[cubeData[base + b + 2] + 128] - qVec[b + 2]) +
          Math.abs(lut[cubeData[base + b + 3] + 128] - qVec[b + 3]);
      }
      const s = 1.0 - l1 / 16.0;
      out[p] = s < 0 ? 0 : s > 1 ? 1 : s;
    }
    return out;
  }

  const invPi = 1.0 / Math.PI;
  const rbfScale = -1.0 / (2.0 * 0.35 * 0.35);

  for (let p = 0; p < numPixels; p++) {
    const base = p << 6;
    if (cubeData[base] === -128) {
      out[p] = NaN;
      continue;
    }
    let dot = 0.0;
    for (let b = 0; b < 64; b += 8) {
      dot +=
        lut[cubeData[base + b] + 128] * qVec[b] +
        lut[cubeData[base + b + 1] + 128] * qVec[b + 1] +
        lut[cubeData[base + b + 2] + 128] * qVec[b + 2] +
        lut[cubeData[base + b + 3] + 128] * qVec[b + 3] +
        lut[cubeData[base + b + 4] + 128] * qVec[b + 4] +
        lut[cubeData[base + b + 5] + 128] * qVec[b + 5] +
        lut[cubeData[base + b + 6] + 128] * qVec[b + 6] +
        lut[cubeData[base + b + 7] + 128] * qVec[b + 7];
    }
    if (dot > 1.0) dot = 1.0;
    else if (dot < -1.0) dot = -1.0;

    if (metric === "cosine") out[p] = dot;
    else if (metric === "angular") out[p] = 1.0 - Math.acos(dot) * invPi;
    else if (metric === "euclidean") out[p] = 1.0 - Math.sqrt(Math.max(0.0, 2.0 - 2.0 * dot)) * 0.5;
    else if (metric === "rbf") out[p] = Math.exp(Math.max(0.0, 2.0 - 2.0 * dot) * rbfScale);
    else out[p] = dot;
  }
  return out;
}

function computeMultiYearField(cubeA, cubeB, numPixels, diffSubmode, qDeltaUnit, qChangeAmt) {
  const out = new Float32Array(numPixels);
  const lut = DEQUANT_LUT;

  if (diffSubmode === "change_dir_sim" && qDeltaUnit) {
    for (let p = 0; p < numPixels; p++) {
      const base = p << 6;
      if (cubeA[base] === -128 || cubeB[base] === -128) {
        out[p] = NaN;
        continue;
      }
      let dot = 0.0;
      let normSq = 0.0;
      for (let b = 0; b < 64; b += 4) {
        const d0 = lut[cubeB[base + b] + 128] - lut[cubeA[base + b] + 128];
        const d1 = lut[cubeB[base + b + 1] + 128] - lut[cubeA[base + b + 1] + 128];
        const d2 = lut[cubeB[base + b + 2] + 128] - lut[cubeA[base + b + 2] + 128];
        const d3 = lut[cubeB[base + b + 3] + 128] - lut[cubeA[base + b + 3] + 128];
        dot += d0 * qDeltaUnit[b] + d1 * qDeltaUnit[b + 1] + d2 * qDeltaUnit[b + 2] + d3 * qDeltaUnit[b + 3];
        normSq += d0 * d0 + d1 * d1 + d2 * d2 + d3 * d3;
      }
      const mag = Math.sqrt(normSq);
      out[p] = mag < 0.08 ? 0.0 : Math.max(-1, Math.min(1, dot / mag));
    }
    return out;
  }

  for (let p = 0; p < numPixels; p++) {
    const base = p << 6;
    if (cubeA[base] === -128 || cubeB[base] === -128) {
      out[p] = NaN;
      continue;
    }
    let dot = 0.0;
    for (let b = 0; b < 64; b += 8) {
      dot +=
        lut[cubeA[base + b] + 128] * lut[cubeB[base + b] + 128] +
        lut[cubeA[base + b + 1] + 128] * lut[cubeB[base + b + 1] + 128] +
        lut[cubeA[base + b + 2] + 128] * lut[cubeB[base + b + 2] + 128] +
        lut[cubeA[base + b + 3] + 128] * lut[cubeB[base + b + 3] + 128] +
        lut[cubeA[base + b + 4] + 128] * lut[cubeB[base + b + 4] + 128] +
        lut[cubeA[base + b + 5] + 128] * lut[cubeB[base + b + 5] + 128] +
        lut[cubeA[base + b + 6] + 128] * lut[cubeB[base + b + 6] + 128] +
        lut[cubeA[base + b + 7] + 128] * lut[cubeB[base + b + 7] + 128];
    }
    const chg = Math.max(0.0, Math.min(1.0, 1.0 - dot));
    out[p] = diffSubmode === "change_amt_sim" && qChangeAmt !== null ? Math.max(0.0, 1.0 - Math.abs(chg - qChangeAmt)) : chg;
  }
  return out;
}

// Operation 4: Global Rarity & Local Edge Anomaly
function computeAnomalyField(cube, width, height, submode) {
  const numPixels = width * height;
  const out = new Float32Array(numPixels);
  const lut = DEQUANT_LUT;

  if (submode === "global_rarity") {
    const mean = new Float32Array(64);
    let cnt = 0;
    for (let p = 0; p < numPixels; p += 4) {
      const base = p << 6;
      if (cube[base] === -128) continue;
      for (let b = 0; b < 64; b++) mean[b] += lut[cube[base + b] + 128];
      cnt++;
    }
    let normSq = 0;
    for (let b = 0; b < 64; b++) {
      mean[b] /= Math.max(cnt, 1);
      normSq += mean[b] * mean[b];
    }
    const norm = Math.sqrt(normSq) || 1;
    for (let b = 0; b < 64; b++) mean[b] /= norm;

    for (let p = 0; p < numPixels; p++) {
      const base = p << 6;
      if (cube[base] === -128) {
        out[p] = NaN;
        continue;
      }
      let dot = 0;
      for (let b = 0; b < 64; b += 8) {
        dot +=
          lut[cube[base + b] + 128] * mean[b] +
          lut[cube[base + b + 1] + 128] * mean[b + 1] +
          lut[cube[base + b + 2] + 128] * mean[b + 2] +
          lut[cube[base + b + 3] + 128] * mean[b + 3] +
          lut[cube[base + b + 4] + 128] * mean[b + 4] +
          lut[cube[base + b + 5] + 128] * mean[b + 5] +
          lut[cube[base + b + 6] + 128] * mean[b + 6] +
          lut[cube[base + b + 7] + 128] * mean[b + 7];
      }
      out[p] = Math.max(0, Math.min(1, 1.0 - dot));
    }
    return out;
  }

  // Local 4-neighbor boundary contrast (semantic edge detector)
  for (let r = 0; r < height; r++) {
    for (let c = 0; c < width; c++) {
      const p = r * width + c;
      const base = p << 6;
      if (cube[base] === -128 || r === 0 || c === 0 || r === height - 1 || c === width - 1) {
        out[p] = 0;
        continue;
      }
      const bR = (p + 1) << 6;
      const bD = (p + width) << 6;
      let dotR = 0;
      let dotD = 0;
      for (let b = 0; b < 64; b += 4) {
        const v0 = lut[cube[base + b] + 128];
        const v1 = lut[cube[base + b + 1] + 128];
        const v2 = lut[cube[base + b + 2] + 128];
        const v3 = lut[cube[base + b + 3] + 128];
        dotR +=
          v0 * lut[cube[bR + b] + 128] +
          v1 * lut[cube[bR + b + 1] + 128] +
          v2 * lut[cube[bR + b + 2] + 128] +
          v3 * lut[cube[bR + b + 3] + 128];
        dotD +=
          v0 * lut[cube[bD + b] + 128] +
          v1 * lut[cube[bD + b + 1] + 128] +
          v2 * lut[cube[bD + b + 2] + 128] +
          v3 * lut[cube[bD + b + 3] + 128];
      }
      out[p] = Math.max(0, Math.min(1, 1.0 - 0.5 * (dotR + dotD)));
    }
  }
  return out;
}

// Operation 5: Fast Client-Side Spherical K-Means++ Clustering
function runSphericalKMeans(cube, numPixels, K) {
  const lut = DEQUANT_LUT;
  // Deterministic strided training sample (~12,000 pixels) for ~150 ms execution
  const stride = Math.max(1, Math.floor(numPixels / 12000));
  const sampleIdx = [];
  for (let p = 0; p < numPixels; p += stride) {
    if (cube[p << 6] !== -128) sampleIdx.push(p);
  }
  const S = sampleIdx.length;
  const sample = new Float32Array(S * 64);
  for (let i = 0; i < S; i++) {
    const base = sampleIdx[i] << 6;
    const outB = i << 6;
    for (let b = 0; b < 64; b++) sample[outB + b] = lut[cube[base + b] + 128];
  }

  // Deterministic K-Means++ (farthest-point / greedy spread seeding)
  const centers = new Float32Array(K * 64);
  const firstIdx = Math.floor(S * 0.37);
  for (let b = 0; b < 64; b++) centers[b] = sample[(firstIdx << 6) + b];

  const bestSim = new Float32Array(S).fill(-2);
  for (let c = 1; c < K; c++) {
    const prevC = (c - 1) << 6;
    let worstIdx = 0;
    let worstVal = 2;
    for (let i = 0; i < S; i++) {
      const sb = i << 6;
      let dot = 0;
      for (let b = 0; b < 64; b += 4) {
        dot +=
          sample[sb + b] * centers[prevC + b] +
          sample[sb + b + 1] * centers[prevC + b + 1] +
          sample[sb + b + 2] * centers[prevC + b + 2] +
          sample[sb + b + 3] * centers[prevC + b + 3];
      }
      if (dot > bestSim[i]) bestSim[i] = dot;
      if (bestSim[i] < worstVal) {
        worstVal = bestSim[i];
        worstIdx = i;
      }
    }
    const dst = c << 6;
    const src = worstIdx << 6;
    for (let b = 0; b < 64; b++) centers[dst + b] = sample[src + b];
  }

  // 10 Lloyd iterations on sample
  const sLabels = new Int16Array(S);
  const sums = new Float32Array(K * 64);
  const counts = new Uint32Array(K);
  for (let it = 0; it < 10; it++) {
    sums.fill(0);
    counts.fill(0);
    for (let i = 0; i < S; i++) {
      const sb = i << 6;
      let bestK = 0;
      let bestD = -2;
      for (let c = 0; c < K; c++) {
        const cb = c << 6;
        let dot = 0;
        for (let b = 0; b < 64; b += 8) {
          dot +=
            sample[sb + b] * centers[cb + b] +
            sample[sb + b + 1] * centers[cb + b + 1] +
            sample[sb + b + 2] * centers[cb + b + 2] +
            sample[sb + b + 3] * centers[cb + b + 3] +
            sample[sb + b + 4] * centers[cb + b + 4] +
            sample[sb + b + 5] * centers[cb + b + 5] +
            sample[sb + b + 6] * centers[cb + b + 6] +
            sample[sb + b + 7] * centers[cb + b + 7];
        }
        if (dot > bestD) {
          bestD = dot;
          bestK = c;
        }
      }
      sLabels[i] = bestK;
      counts[bestK]++;
      const ob = bestK << 6;
      for (let b = 0; b < 64; b++) sums[ob + b] += sample[sb + b];
    }
    for (let c = 0; c < K; c++) {
      if (counts[c] === 0) continue;
      const cb = c << 6;
      let nsq = 0;
      for (let b = 0; b < 64; b++) nsq += sums[cb + b] * sums[cb + b];
      const invN = 1.0 / (Math.sqrt(nsq) || 1);
      for (let b = 0; b < 64; b++) centers[cb + b] = sums[cb + b] * invN;
    }
  }

  // Assign all 550k pixels to nearest centroid
  const fullLabels = new Int16Array(numPixels);
  const fullCounts = new Uint32Array(K);
  let validTot = 0;
  for (let p = 0; p < numPixels; p++) {
    const base = p << 6;
    if (cube[base] === -128) {
      fullLabels[p] = -1;
      continue;
    }
    let bestK = 0;
    let bestD = -2;
    for (let c = 0; c < K; c++) {
      const cb = c << 6;
      let dot = 0;
      for (let b = 0; b < 64; b += 8) {
        dot +=
          lut[cube[base + b] + 128] * centers[cb + b] +
          lut[cube[base + b + 1] + 128] * centers[cb + b + 1] +
          lut[cube[base + b + 2] + 128] * centers[cb + b + 2] +
          lut[cube[base + b + 3] + 128] * centers[cb + b + 3] +
          lut[cube[base + b + 4] + 128] * centers[cb + b + 4] +
          lut[cube[base + b + 5] + 128] * centers[cb + b + 5] +
          lut[cube[base + b + 6] + 128] * centers[cb + b + 6] +
          lut[cube[base + b + 7] + 128] * centers[cb + b + 7];
      }
      if (dot > bestD) {
        bestD = dot;
        bestK = c;
      }
    }
    fullLabels[p] = bestK;
    fullCounts[bestK]++;
    validTot++;
  }

  // Auto-label each cluster using its closest curated Estonian prototype!
  const meta = [];
  for (let c = 0; c < K; c++) {
    const vec = centers.subarray(c << 6, (c + 1) << 6);
    const match = decodeVectorPrototypes(vec)[0];
    meta.push({
      id: c,
      count: fullCounts[c],
      pct: validTot ? (fullCounts[c] / validTot) * 100 : 0,
      label: match ? match.name : `Cluster ${c + 1}`,
      clc: match ? match.clc_hint : "",
      sim: match ? match.sim : 0,
      color: CLUSTER_COLORS[c % CLUSTER_COLORS.length],
    });
  }
  meta.sort((a, b) => b.count - a.count);
  return { labels: fullLabels, meta };
}

// Operation 6: 3-Year Trajectory (2018 -> 2021 -> 2025)
function computeTrajectoryField(cube18, cube21, cube25, numPixels, submode) {
  const out = new Float32Array(numPixels);
  const lut = DEQUANT_LUT;
  for (let p = 0; p < numPixels; p++) {
    const base = p << 6;
    if (cube18[base] === -128 || cube21[base] === -128 || cube25[base] === -128) {
      out[p] = NaN;
      continue;
    }
    let d12 = 0;
    let d23 = 0;
    let d13 = 0;
    for (let b = 0; b < 64; b += 4) {
      const a0 = lut[cube18[base + b] + 128], b0 = lut[cube21[base + b] + 128], c0 = lut[cube25[base + b] + 128];
      const a1 = lut[cube18[base + b + 1] + 128], b1 = lut[cube21[base + b + 1] + 128], c1 = lut[cube25[base + b + 1] + 128];
      const a2 = lut[cube18[base + b + 2] + 128], b2 = lut[cube21[base + b + 2] + 128], c2 = lut[cube25[base + b + 2] + 128];
      const a3 = lut[cube18[base + b + 3] + 128], b3 = lut[cube21[base + b + 3] + 128], c3 = lut[cube25[base + b + 3] + 128];
      d12 += a0 * b0 + a1 * b1 + a2 * b2 + a3 * b3;
      d23 += b0 * c0 + b1 * c1 + b2 * c2 + b3 * c3;
      d13 += a0 * c0 + a1 * c1 + a2 * c2 + a3 * c3;
    }
    const chg1 = Math.max(0, 1.0 - d12);
    const chg2 = Math.max(0, 1.0 - d23);
    const net = Math.max(0, 1.0 - d13);
    const total = chg1 + chg2;
    if (submode === "traj_abrupt") {
      out[p] = Math.abs(chg2 - chg1);
    } else if (submode === "traj_sustained") {
      const straight = total > 0.02 ? Math.min(1.0, net / total) : 0;
      out[p] = net * straight;
    } else {
      out[p] = total;
    }
  }
  return out;
}

// Operation 7: Distant Analog Finder (mask local radius + return top-5 distant twins)
function maskLocalAndFindAnalogs(simGrid, width, height, bbox3857, clickLon, clickLat, radiusKm) {
  const [xMin, yMin, xMax, yMax] = bbox3857;
  const [cx, cy] = lonLatToMercator(clickLon, clickLat);
  const cosLat = Math.cos((clickLat * Math.PI) / 180);
  const rMerc = (radiusKm * 1000.0) / Math.max(cosLat, 0.2);
  const rMercSq = rMerc * rMerc;

  const masked = new Float32Array(simGrid.length);
  const dx = (xMax - xMin) / width;
  const dy = (yMax - yMin) / height;

  // Track best pixels outside exclusion radius, spatially separated by >= 15 km
  const candidates = [];
  for (let r = 0; r < height; r++) {
    const py = yMax - (r + 0.5) * dy;
    const ddy = py - cy;
    const ddy2 = ddy * ddy;
    for (let c = 0; c < width; c++) {
      const idx = r * width + c;
      const px = xMin + (c + 0.5) * dx;
      const ddx = px - cx;
      if (ddx * ddx + ddy2 < rMercSq) {
        masked[idx] = NaN;
      } else {
        const val = simGrid[idx];
        masked[idx] = val;
        if (!Number.isNaN(val) && val > 0.6 && (r % 2 === 0 && c % 2 === 0)) {
          candidates.push({ val, px, py });
        }
      }
    }
  }
  candidates.sort((a, b) => b.val - a.val);
  const top5 = [];
  for (const cand of candidates) {
    const [lon, lat] = mercatorToLonLat(cand.px, cand.py);
    if (top5.some((t) => haversineKm(t.lon, t.lat, lon, lat) < 18)) continue;
    const distKm = haversineKm(clickLon, clickLat, lon, lat);
    top5.push({ lon, lat, sim: cand.val, distKm });
    if (top5.length >= 5) break;
  }
  return { masked, top5 };
}

// Operation 8: Global / Land-Only Spherical Mean & vMF Density Mode
function computeCentralTendencyVector(cube, width, height, submode) {
  const numPixels = width * height;
  const lut = DEQUANT_LUT;
  const landOnly = submode === "mean_land" || submode === "mode_land";

  // Sea reference vector (Gulf of Finland prototype) for separating sea vs land
  const seaProto = state.prototypes.find((p) => p.id === "gulf_of_finland")?.vec || null;

  const isIncluded = (base) => {
    if (cube[base] === -128) return false;
    if (!landOnly || !seaProto) return true;
    let d = 0;
    for (let b = 0; b < 64; b += 8) {
      d +=
        lut[cube[base + b] + 128] * seaProto[b] +
        lut[cube[base + b + 1] + 128] * seaProto[b + 1] +
        lut[cube[base + b + 2] + 128] * seaProto[b + 2] +
        lut[cube[base + b + 3] + 128] * seaProto[b + 3] +
        lut[cube[base + b + 4] + 128] * seaProto[b + 4] +
        lut[cube[base + b + 5] + 128] * seaProto[b + 5] +
        lut[cube[base + b + 6] + 128] * seaProto[b + 6] +
        lut[cube[base + b + 7] + 128] * seaProto[b + 7];
    }
    return d < 0.75;
  };

  if (submode === "mean_all" || submode === "mean_land") {
    const mean = new Float32Array(64);
    let cnt = 0;
    for (let p = 0; p < numPixels; p += 2) {
      const base = p << 6;
      if (!isIncluded(base)) continue;
      for (let b = 0; b < 64; b++) mean[b] += lut[cube[base + b] + 128];
      cnt++;
    }
    let nsq = 0;
    for (let b = 0; b < 64; b++) {
      mean[b] /= Math.max(cnt, 1);
      nsq += mean[b] * mean[b];
    }
    const norm = Math.sqrt(nsq) || 1;
    for (let b = 0; b < 64; b++) mean[b] /= norm;
    return { vec: mean, countUsed: cnt * 2 };
  }

  // Spherical Mode via von Mises-Fisher kernel density (kappa = 25) on deterministic sample
  const refStride = Math.max(1, Math.floor(numPixels / 4500));
  const refs = [];
  for (let p = 0; p < numPixels; p += refStride) {
    const base = p << 6;
    if (!isIncluded(base)) continue;
    const v = new Float32Array(64);
    for (let b = 0; b < 64; b++) v[b] = lut[cube[base + b] + 128];
    refs.push(v);
  }
  const candStride = Math.max(1, Math.floor(refs.length / 450));
  let bestIdx = 0;
  let bestDens = -1;
  const kappa = 25.0;
  for (let i = 0; i < refs.length; i += candStride) {
    const ci = refs[i];
    let dens = 0;
    for (let j = 0; j < refs.length; j++) {
      const rj = refs[j];
      let dot = 0;
      for (let b = 0; b < 64; b += 8) {
        dot +=
          ci[b] * rj[b] +
          ci[b + 1] * rj[b + 1] +
          ci[b + 2] * rj[b + 2] +
          ci[b + 3] * rj[b + 3] +
          ci[b + 4] * rj[b + 4] +
          ci[b + 5] * rj[b + 5] +
          ci[b + 6] * rj[b + 6] +
          ci[b + 7] * rj[b + 7];
      }
      dens += Math.exp(kappa * (dot - 1.0));
    }
    if (dens > bestDens) {
      bestDens = dens;
      bestIdx = i;
    }
  }
  return { vec: refs[bestIdx] || new Float32Array(64), countUsed: refs.length };
}

async function runCentralMode() {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  const t0 = performance.now();
  const { width, height, bbox_3857 } = state.meta;
  const { vec } = computeCentralTendencyVector(cube, width, height, state.centralSubmode);
  const field = computeSingleYearField(cube, width * height, vec, "cosine");

  // Locate closest real pixel in Estonia (the medoid)
  let bestP = 0;
  let bestSim = -2;
  for (let p = 0; p < field.length; p++) {
    const v = field[p];
    if (!Number.isNaN(v) && v > bestSim) {
      bestSim = v;
      bestP = p;
    }
  }
  const mr = Math.floor(bestP / width);
  const mc = bestP % width;
  const [xMin, yMin, xMax, yMax] = bbox_3857;
  const mx = xMin + ((mc + 0.5) / width) * (xMax - xMin);
  const my = yMax - ((mr + 0.5) / height) * (yMax - yMin);
  const [mLon, mLat] = mercatorToLonLat(mx, my);
  state.centralMedoid = { lon: mLon, lat: mLat, cos: bestSim };

  if (!state.marker && state.map) {
    const markerEl = document.createElement("div");
    markerEl.className = "query-marker";
    state.marker = new maplibregl.Marker({ element: markerEl }).setLngLat([mLon, mLat]).addTo(state.map);
  } else if (state.marker) {
    state.marker.setLngLat([mLon, mLat]);
  }

  state.simGrid = field;
  const dtMs = performance.now() - t0;
  const info = METRIC_INFO[state.centralSubmode];
  el.queryEmpty.classList.add("hidden");
  el.queryInfo.classList.remove("hidden");
  el.queryLabel.textContent = `${info.label} (${state.year})`;
  el.queryCoords.textContent = `Closest real pixel (medoid): ${mLat.toFixed(4)}°N, ${mLon.toFixed(4)}°E (cos=${bestSim.toFixed(3)})`;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;

  drawVectorBars(vec, 1.0, `${info.label} 64-D Vector (${state.year})`);
  updateVerbalBox(vec, null, null, mLon, mLat, null);

  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `${info.label} (${state.year}, ${Math.round(dtMs)} ms)`);
}

function decodeVectorPrototypes(vec) {
  if (!state.prototypes || !state.prototypes.length || !vec) return [];
  const scored = state.prototypes.map((p) => {
    let dot = 0;
    for (let i = 0; i < 64; i++) dot += vec[i] * p.vec[i];
    return { ...p, sim: dot };
  });
  scored.sort((a, b) => b.sim - a.sim);
  return scored.slice(0, 3);
}

async function describeLocationDirect(lon, lat) {
  const key = `${lon.toFixed(4)},${lat.toFixed(4)}`;
  if (state.describeCache.has(key)) return state.describeCache.get(key);

  const places = [];
  const landcoverTags = [];
  const corineItems = [];
  const seenLc = new Set();
  const seenClc = new Set();

  // 1. Direct Nominatim reverse lookup (CORS: *)
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 4500);
    const nomUrl = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=14&extratags=1&lat=${lat.toFixed(6)}&lon=${lon.toFixed(6)}`;
    const r = await fetch(nomUrl, { signal: ctrl.signal, headers: { Accept: "application/json" } });
    clearTimeout(timer);
    if (r.ok) {
      const nom = await r.json();
      const addr = nom.address || {};
      for (const k of ["suburb", "village", "town", "city", "municipality", "county"]) {
        if (addr[k] && !places.includes(addr[k])) {
          places.push(addr[k]);
          if (places.length >= 2) break;
        }
      }
      if (nom.category && nom.type) {
        const entry = `${nom.category}=${nom.type}`;
        seenLc.add(entry);
        landcoverTags.push(entry);
      }
    }
  } catch {
    // Non-fatal: continue with Overpass or local Protomaps tags
  }

  // 2. Direct Overpass lightweight 120 m radius query (OSM + imported CORINE CLC tags)
  const query =
    `[out:json][timeout:4];(` +
    `way(around:120,${lat.toFixed(6)},${lon.toFixed(6)})[landuse];` +
    `way(around:120,${lat.toFixed(6)},${lon.toFixed(6)})[natural];` +
    `way(around:120,${lat.toFixed(6)},${lon.toFixed(6)})[wetland];` +
    `way(around:120,${lat.toFixed(6)},${lon.toFixed(6)})[water];` +
    `way(around:120,${lat.toFixed(6)},${lon.toFixed(6)})["CLC:code"];` +
    `relation(around:120,${lat.toFixed(6)},${lon.toFixed(6)})[natural];` +
    `relation(around:120,${lat.toFixed(6)},${lon.toFixed(6)})[landuse];);out tags 15;`;

  for (const endpoint of [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
  ]) {
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 4000);
      const r = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" },
        body: `data=${encodeURIComponent(query)}`,
        signal: ctrl.signal,
      });
      clearTimeout(timer);
      if (!r.ok) continue;
      const data = await r.json();
      for (const elem of data.elements || []) {
        const tags = elem.tags || {};
        for (const k of ["CLC:code", "corine:code", "clc:code"]) {
          const code = tags[k];
          if (code && !seenClc.has(code)) {
            seenClc.add(code);
            const label = CLC_LABELS[String(code).slice(0, 3)] || "CORINE land cover";
            corineItems.push(`CLC ${code}: ${label}`);
          }
        }
        for (const k of ["natural", "landuse", "wetland", "water", "leisure", "aeroway"]) {
          const v = tags[k];
          if (v && v !== "yes") {
            const entry = `${k}=${v}`;
            if (!seenLc.has(entry)) {
              seenLc.add(entry);
              landcoverTags.push(entry);
            }
          }
        }
      }
      break;
    } catch {
      continue;
    }
  }

  const result = {
    ok: Boolean(places.length || landcoverTags.length || corineItems.length),
    places: places.slice(0, 2),
    corine: corineItems.slice(0, 4),
    tags: landcoverTags.slice(0, 6),
  };
  if (state.describeCache.size > 256) state.describeCache.clear();
  state.describeCache.set(key, result);
  return result;
}

function syncPhotoCardMinimized() {
  if (!el.photoCard) return;
  el.photoCard.classList.toggle("minimized", state.photoMinimized);
  el.btnPhotoMin.innerHTML = state.photoMinimized ? "+" : "&minus;";
  el.btnPhotoMin.title = state.photoMinimized ? "Expand photo window" : "Minimize photo window";
  el.btnPhotoMin.setAttribute("aria-label", el.btnPhotoMin.title);
  el.btnPhotoMin.setAttribute("aria-expanded", state.photoMinimized ? "false" : "true");
}

function getPrototypePhotoList(protoId) {
  if (!state.prototypePhotos || !protoId) return [];
  const entry = state.prototypePhotos[protoId];
  if (!entry) return [];
  return Array.isArray(entry) ? entry : [entry];
}

function renderActivePhotoMatch() {
  if (!el.photoCard || !state.prototypePhotos || !state.photoTopMatches.length) {
    if (el.photoCard) el.photoCard.classList.add("hidden");
    return;
  }
  const idx = Math.min(state.photoActiveIdx, state.photoTopMatches.length - 1);
  const match = state.photoTopMatches[idx];
  const photos = getPrototypePhotoList(match.id);
  if (!photos.length) {
    el.photoCard.classList.add("hidden");
    return;
  }

  const slideIdx = ((state.photoSlideById[match.id] || 0) % photos.length + photos.length) % photos.length;
  state.photoSlideById[match.id] = slideIdx;
  const photo = photos[slideIdx];

  el.photoCard.classList.remove("hidden");
  syncPhotoCardMinimized();

  el.photoBarLabel.textContent = state.photoMinimized
    ? `${match.name} (${match.sim.toFixed(2)})`
    : match.name;
  el.photoSimBadge.textContent = `cos ${match.sim.toFixed(2)}`;
  el.photoDesc.textContent = `${match.clc_hint} · ${match.description}`;
  el.photoLink.href = photo.page_url;
  el.photoImg.alt = `${match.name}: ${match.description} (Estonia)`;
  if (el.photoImg.getAttribute("src") !== photo.thumb_url) {
    el.photoImg.style.opacity = "0.35";
    el.photoImg.onload = () => {
      el.photoImg.style.opacity = "1";
    };
    el.photoImg.onerror = () => {
      el.photoImg.style.opacity = "0.2";
    };
    el.photoImg.src = photo.thumb_url;
  }
  el.photoCreditLink.href = photo.page_url;
  el.photoCreditLink.textContent = `${slideIdx + 1}/${photos.length} · ${photo.author} (${photo.license}) ↗`;

  const hasMulti = photos.length > 1;
  if (el.btnPhotoPrev) el.btnPhotoPrev.classList.toggle("hidden", !hasMulti);
  if (el.btnPhotoNext) el.btnPhotoNext.classList.toggle("hidden", !hasMulti);
  if (el.photoDots) {
    el.photoDots.innerHTML = hasMulti
      ? photos
          .map(
            (_, si) =>
              `<button class="photo-dot${si === slideIdx ? " active" : ""}" data-slide-idx="${si}" type="button" aria-label="Photo ${si + 1} of ${photos.length}"></button>`
          )
          .join("")
      : "";
  }

  el.photoRankPills.innerHTML = state.photoTopMatches
    .map(
      (m, i) =>
        `<button class="photo-rank-btn${i === idx ? " active" : ""}" data-photo-idx="${i}" type="button" title="#${i + 1}: ${m.name} (${m.sim.toFixed(2)})">${i + 1}</button>`
    )
    .join("");
}

function stepPhotoSlide(delta) {
  if (!state.photoTopMatches.length) return;
  const match = state.photoTopMatches[Math.min(state.photoActiveIdx, state.photoTopMatches.length - 1)];
  const photos = getPrototypePhotoList(match.id);
  if (photos.length <= 1) return;
  const cur = state.photoSlideById[match.id] || 0;
  state.photoSlideById[match.id] = (cur + delta + photos.length) % photos.length;
  renderActivePhotoMatch();
}

function updatePhotoCardForVector(vecMain) {
  if (!el.photoCard || window.location.protocol === "file:" || !vecMain) {
    if (el.photoCard) el.photoCard.classList.add("hidden");
    return;
  }
  const top3 = decodeVectorPrototypes(vecMain);
  state.photoTopMatches = top3;
  state.photoActiveIdx = 0;
  if (top3.length > 0) {
    const primaryId = top3[0].id;
    const photos = getPrototypePhotoList(primaryId);
    // Alternate to next photo automatically when consecutive clicks match the same prototype
    if (state.lastPrimaryProtoId === primaryId && photos.length > 1) {
      state.photoSlideById[primaryId] = ((state.photoSlideById[primaryId] || 0) + 1) % photos.length;
    } else if (state.photoSlideById[primaryId] == null) {
      state.photoSlideById[primaryId] = 0;
    }
    state.lastPrimaryProtoId = primaryId;
  }
  if (state.prototypePhotos) {
    renderActivePhotoMatch();
  }
}

function updateVerbalBox(vecMain, extraHeadline, extraSub, lon, lat, mapFeatures) {
  const top3 = decodeVectorPrototypes(vecMain);
  if (extraHeadline) {
    el.verbalHeadline.textContent = extraHeadline;
    el.verbalPrototypes.textContent = extraSub || "";
  } else {
    if (top3.length > 0) {
      const best = top3[0];
      el.verbalHeadline.textContent = `${best.name}: ${best.description} (${best.clc_hint})`;
      el.verbalPrototypes.textContent =
        "Top prototypes (n=64): " + top3.map((m) => `${m.name} (${m.sim.toFixed(2)})`).join(" · ");
    } else {
      el.verbalHeadline.textContent = "64-D embedding sampled";
      el.verbalPrototypes.textContent = "";
    }
  }
  updatePhotoCardForVector(vecMain);

  const localHints = [];
  if (mapFeatures && mapFeatures.length) {
    const seen = new Set();
    for (const f of mapFeatures) {
      const p = f.properties || {};
      const piece = p.kind_detail || p.kind || p.landuse || p.natural || p.name;
      if (piece && !seen.has(piece)) {
        seen.add(piece);
        localHints.push(piece);
      }
      if (localHints.length >= 4) break;
    }
  }
  const baseHint = localHints.length ? `Map tags: ${localHints.join(", ")}` : "Map tags: open area";
  if (window.location.protocol === "file:" || lon == null) {
    el.verbalOsm.textContent = baseHint;
    return;
  }

  el.verbalOsm.textContent = `${baseHint} · Looking up OSM/CORINE…`;
  const seq = ++state.describeSeq;
  describeLocationDirect(lon, lat)
    .then((info) => {
      if (seq !== state.describeSeq || !info || !info.ok) {
        if (seq === state.describeSeq) el.verbalOsm.textContent = baseHint;
        return;
      }
      const parts = [];
      if (info.places?.length) parts.push(`Place: ${info.places.join(", ")}`);
      if (info.corine?.length) parts.push(`CORINE: ${info.corine.join("; ")}`);
      if (info.tags?.length) parts.push(`OSM: ${info.tags.slice(0, 4).join(", ")}`);
      el.verbalOsm.textContent = parts.length ? parts.join(" · ") : baseHint;
    })
    .catch(() => {
      if (seq === state.describeSeq) el.verbalOsm.textContent = baseHint;
    });
}

function renderSimToDataUrl(canvas, width, height, simGrid, cutoff, maxVal, colorLUT) {
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  const imgData = ctx.createImageData(width, height);
  const rgba = imgData.data;

  const span = Math.max(maxVal - cutoff, 0.02);
  const fadeBand = Math.min(0.02, span * 0.12);
  const total = width * height;

  for (let i = 0; i < total; i++) {
    const v = simGrid[i];
    if (Number.isNaN(v) || v < cutoff) continue;
    let t = (v - cutoff) / span;
    if (t < 0) t = 0;
    if (t > 1) t = 1;
    const ci = (t * 255) | 0;
    const pi = i << 2;
    rgba[pi] = colorLUT[ci * 3];
    rgba[pi + 1] = colorLUT[ci * 3 + 1];
    rgba[pi + 2] = colorLUT[ci * 3 + 2];
    const edge = fadeBand > 0 ? Math.min(1.0, (v - cutoff) / fadeBand) : 1.0;
    rgba[pi + 3] = Math.round(edge * 255);
  }
  ctx.putImageData(imgData, 0, 0);
  return canvas.toDataURL("image/png");
}

function renderClustersToDataUrl(canvas, width, height, labels, isolateId) {
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  const imgData = ctx.createImageData(width, height);
  const rgba = imgData.data;
  const total = width * height;
  for (let i = 0; i < total; i++) {
    const cid = labels[i];
    if (cid < 0) continue;
    if (isolateId >= 0 && cid !== isolateId) continue;
    const col = CLUSTER_COLORS[cid % CLUSTER_COLORS.length];
    const pi = i << 2;
    rgba[pi] = col[0];
    rgba[pi + 1] = col[1];
    rgba[pi + 2] = col[2];
    rgba[pi + 3] = 255;
  }
  ctx.putImageData(imgData, 0, 0);
  return canvas.toDataURL("image/png");
}

function drawHistogram(simGrid, cutoff, minVal, maxVal, colorLUT) {
  const canvas = el.histCanvas;
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  if (!simGrid) return;

  const bins = 48;
  const counts = new Uint32Array(bins);
  let validCount = 0;
  let aboveCount = 0;
  const range = Math.max(maxVal - minVal, 1e-6);

  for (let i = 0; i < simGrid.length; i += 2) {
    const v = simGrid[i];
    if (Number.isNaN(v)) continue;
    validCount++;
    if (v >= cutoff) aboveCount++;
    const bi = Math.min(bins - 1, Math.max(0, Math.floor(((v - minVal) / range) * bins)));
    counts[bi]++;
  }

  let maxC = 1;
  const halfTarget = validCount / 2;
  let running = 0;
  let medianVal = minVal;
  let foundMedian = false;

  for (let b = 0; b < bins; b++) {
    if (counts[b] > maxC) maxC = counts[b];
    running += counts[b];
    if (!foundMedian && running >= halfTarget) {
      medianVal = minVal + ((b + 0.5) / bins) * range;
      foundMedian = true;
    }
  }

  const barW = W / bins;
  const span = Math.max(maxVal - cutoff, 0.02);
  for (let b = 0; b < bins; b++) {
    const binCenter = minVal + ((b + 0.5) / bins) * range;
    const h = (counts[b] / maxC) * (H - 8);
    if (binCenter >= cutoff) {
      const t = Math.min(1, Math.max(0, (binCenter - cutoff) / span));
      const ci = (t * 255) | 0;
      ctx.fillStyle = `rgb(${colorLUT[ci * 3]}, ${colorLUT[ci * 3 + 1]}, ${colorLUT[ci * 3 + 2]})`;
    } else {
      ctx.fillStyle = "rgba(148, 163, 184, 0.28)";
    }
    ctx.fillRect(b * barW + 0.5, H - h - 2, Math.max(1, barW - 1), h);
  }

  const cx = Math.min(W - 1, Math.max(1, ((cutoff - minVal) / range) * W));
  ctx.strokeStyle = "#f59e0b";
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(cx, 2);
  ctx.lineTo(cx, H - 2);
  ctx.stroke();

  el.metricAbove.textContent = `${validCount > 0 ? ((aboveCount / validCount) * 100).toFixed(1) : "0.0"}%`;
  el.metricMedian.textContent = `${medianVal >= 0 && minVal < 0 ? "+" : ""}${medianVal.toFixed(2)}`;
}

function drawVectorBars(vec, norm, title) {
  const canvas = el.vecCanvas;
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  el.vecTitle.textContent = title || "64-D Embedding Vector (A00–A63)";

  const midY = H / 2;
  ctx.strokeStyle = "rgba(148, 163, 184, 0.25)";
  ctx.beginPath();
  ctx.moveTo(0, midY);
  ctx.lineTo(W, midY);
  ctx.stroke();

  let maxAbs = 0.05;
  for (let i = 0; i < 64; i++) if (Math.abs(vec[i]) > maxAbs) maxAbs = Math.abs(vec[i]);

  const barW = W / 64;
  for (let i = 0; i < 64; i++) {
    const v = vec[i];
    const barH = (Math.abs(v) / maxAbs) * (midY - 4);
    ctx.fillStyle = v >= 0 ? "#f59e0b" : "#38bdf8";
    if (v >= 0) ctx.fillRect(i * barW + 0.5, midY - barH, Math.max(1, barW - 1), barH);
    else ctx.fillRect(i * barW + 0.5, midY, Math.max(1, barW - 1), barH);
  }
  el.vecNorm.textContent = `‖v‖ = ${norm.toFixed(3)}`;
}

function updateLegend() {
  el.legendCard.classList.remove("hidden");
  if (!state.groupAnalysis || state.mode === "none") {
    el.legendHeading.textContent = "Reference Layers";
    el.legendRes.textContent = "Estonia AOI";
    el.legendBar.style.background = "linear-gradient(90deg, #94a3b8 0%, #f59e0b 100%)";
    el.legendMin.textContent = "AOI";
    el.legendMid.textContent = "";
    el.legendMax.textContent = "n=64";
    return;
  }
  if (state.mode === "pca") {
    el.legendHeading.textContent = "Embeddings PCA (RGB)";
    el.legendRes.textContent = `2025 ~${Math.round(state.meta?.ground_resolution_m || 438)} m`;
    el.legendBar.style.background = "linear-gradient(90deg, #0d6e8a 0%, #e03c7f 50%, #e5ea33 100%)";
    el.legendMin.textContent = "PC1";
    el.legendMid.textContent = "PC2";
    el.legendMax.textContent = "PC3";
    return;
  }
  if (state.opMode === "cluster") {
    el.legendHeading.textContent = `Spherical K-Means (K=${state.kmeansK})`;
    el.legendRes.textContent = `${state.year} ~438 m`;
    el.legendBar.style.background =
      "linear-gradient(90deg, #1f78b4 0%, #33a02c 25%, #e31a1c 50%, #ff7f00 75%, #6a3d9a 100%)";
    el.legendMin.textContent = "C1";
    el.legendMid.textContent = "Qualitative";
    el.legendMax.textContent = `C${state.kmeansK}`;
    return;
  }
  const key = activeMetricKey();
  const info = METRIC_INFO[key] || METRIC_INFO.cosine;
  el.legendHeading.textContent = info.label;
  const yrBadge =
    state.opMode === "diff"
      ? `${state.yearA}→${state.yearB}`
      : state.opMode === "trajectory"
        ? "2018→21→25"
        : state.hires && state.hires.year === state.year && state.opMode === "single"
          ? `${state.year} ${state.hires.native_10m ? "10 m" : "~" + Math.round(state.hires.ground_resolution_m) + " m"}`
          : `${state.year} ~${Math.round(state.meta?.ground_resolution_m || 438)} m`;
  el.legendRes.textContent = yrBadge;
  el.legendBar.style.background = paletteCssGradient(state.palette);
  el.legendMin.textContent = state.cutoff.toFixed(2);
  el.legendMid.textContent = (0.5 * (state.cutoff + state.simMax)).toFixed(2);
  el.legendMax.textContent = state.simMax.toFixed(2);
}

function findFirstLabelLayerId(map) {
  const layers = map.getStyle()?.layers || [];
  for (const layer of layers) if (layer.type === "symbol") return layer.id;
  return undefined;
}

function attachMapLayers() {
  const map = state.map;
  if (!map || !state.meta) return;
  const beforeId = findFirstLabelLayerId(map);
  const corners = bboxToCorners(state.meta.bbox_4326);

  if (!map.getSource("aef-pca-src")) {
    const pcaUrl =
      window.location.protocol === "file:" ? state.pcaDataUri || EMPTY_PNG : state.meta.pca_preview_file;
    map.addSource("aef-pca-src", { type: "image", url: pcaUrl, coordinates: corners });
  }
  if (!map.getLayer("aef-pca-layer")) {
    map.addLayer(
      {
        id: "aef-pca-layer",
        type: "raster",
        source: "aef-pca-src",
        layout: { visibility: state.groupAnalysis && state.mode === "pca" ? "visible" : "none" },
        paint: { "raster-opacity": state.opacity, "raster-resampling": "nearest", "raster-fade-duration": 0 },
      },
      beforeId
    );
  }

  if (!map.getSource("aef-sim-src")) {
    map.addSource("aef-sim-src", { type: "image", url: state.simDataUrl, coordinates: corners });
  }
  if (!map.getLayer("aef-sim-layer")) {
    const hasRaster = Boolean(state.simGrid) || Boolean(state.clusterLabels);
    map.addLayer(
      {
        id: "aef-sim-layer",
        type: "raster",
        source: "aef-sim-src",
        layout: { visibility: state.groupAnalysis && state.mode === "similarity" && hasRaster ? "visible" : "none" },
        paint: {
          "raster-opacity": state.opacity,
          "raster-resampling": state.opMode === "cluster" ? "nearest" : "linear",
          "raster-fade-duration": 0,
        },
      },
      beforeId
    );
  }

  if (state.hires) attachOrUpdateHiresLayer(beforeId);

  if (state.aoiGeojson && !map.getSource("estonia-aoi-src")) {
    map.addSource("estonia-aoi-src", { type: "geojson", data: state.aoiGeojson });
  }
  if (map.getSource("estonia-aoi-src") && !map.getLayer("estonia-aoi-line")) {
    map.addLayer({
      id: "estonia-aoi-line",
      type: "line",
      source: "estonia-aoi-src",
      layout: { visibility: state.groupContext ? "visible" : "none" },
      paint: {
        "line-color": state.theme === "dark" ? "#94a3b8" : "#475569",
        "line-width": 1.3,
        "line-dasharray": [4, 4],
        "line-opacity": 0.55,
      },
    });
  }

  if (state.landmarksGeojson && !map.getSource("landmark-samples-src")) {
    map.addSource("landmark-samples-src", { type: "geojson", data: state.landmarksGeojson });
  }
  if (map.getSource("landmark-samples-src") && !map.getLayer("landmark-samples-circle")) {
    map.addLayer({
      id: "landmark-samples-circle",
      type: "circle",
      source: "landmark-samples-src",
      layout: { visibility: state.groupAnalysis ? "visible" : "none" },
      paint: {
        "circle-radius": 3.5,
        "circle-color": "#f59e0b",
        "circle-stroke-color": "#0e1116",
        "circle-stroke-width": 1.3,
        "circle-opacity": 0.85,
      },
    });
  }
}

function attachOrUpdateHiresLayer(beforeId) {
  const map = state.map;
  if (!map || !state.hires) return;
  const corners = bboxToCorners(state.hires.bbox_4326);
  const src = map.getSource("aef-hires-src");
  if (src) src.updateImage({ url: state.hires.dataUrl, coordinates: corners });
  else map.addSource("aef-hires-src", { type: "image", url: state.hires.dataUrl, coordinates: corners });

  if (!map.getLayer("aef-hires-layer")) {
    map.addLayer(
      {
        id: "aef-hires-layer",
        type: "raster",
        source: "aef-hires-src",
        layout: {
          visibility:
            state.groupAnalysis && state.mode === "similarity" && state.opMode === "single" && Boolean(state.query)
              ? "visible"
              : "none",
        },
        paint: { "raster-opacity": state.opacity, "raster-resampling": "nearest", "raster-fade-duration": 0 },
      },
      beforeId || findFirstLabelLayerId(map)
    );
  }
}

function syncLayerVisibilityAndOpacity() {
  const map = state.map;
  if (!map) return;

  if (map.getLayer("aef-pca-layer")) {
    map.setLayoutProperty(
      "aef-pca-layer",
      "visibility",
      state.groupAnalysis && state.mode === "pca" ? "visible" : "none"
    );
    map.setPaintProperty("aef-pca-layer", "raster-opacity", state.opacity);
  }
  if (map.getLayer("aef-sim-layer")) {
    const hasRaster = Boolean(state.simGrid) || Boolean(state.clusterLabels);
    const showSim = state.groupAnalysis && state.mode === "similarity" && hasRaster;
    map.setLayoutProperty("aef-sim-layer", "visibility", showSim ? "visible" : "none");
    map.setPaintProperty("aef-sim-layer", "raster-opacity", state.opacity);
    map.setPaintProperty("aef-sim-layer", "raster-resampling", state.opMode === "cluster" ? "nearest" : "linear");
  }
  if (map.getLayer("aef-hires-layer")) {
    const showHires =
      state.groupAnalysis &&
      state.mode === "similarity" &&
      state.opMode === "single" &&
      Boolean(state.query) &&
      Boolean(state.hires) &&
      state.hires.year === state.year;
    map.setLayoutProperty("aef-hires-layer", "visibility", showHires ? "visible" : "none");
    map.setPaintProperty("aef-hires-layer", "raster-opacity", state.opacity);
  }
  if (map.getLayer("landmark-samples-circle")) {
    map.setLayoutProperty("landmark-samples-circle", "visibility", state.groupAnalysis ? "visible" : "none");
  }
  if (map.getLayer("estonia-aoi-line")) {
    map.setLayoutProperty("estonia-aoi-line", "visibility", state.groupContext ? "visible" : "none");
  }
  updateLegend();
  updateExploratoryState();
}

function recolorizeField() {
  if (!state.meta) return;
  if (state.opMode === "cluster" && state.clusterLabels) {
    state.simDataUrl = renderClustersToDataUrl(
      state.offscreenCanvas,
      state.meta.width,
      state.meta.height,
      state.clusterLabels,
      state.clusterIsolate
    );
    const src = state.map?.getSource("aef-sim-src");
    if (src) src.updateImage({ url: state.simDataUrl, coordinates: bboxToCorners(state.meta.bbox_4326) });
    updateLegend();
    updateExploratoryState();
    return;
  }
  if (!state.simGrid) return;
  state.simDataUrl = renderSimToDataUrl(
    state.offscreenCanvas,
    state.meta.width,
    state.meta.height,
    state.simGrid,
    state.cutoff,
    state.simMax,
    state.colorLUT
  );
  const src = state.map?.getSource("aef-sim-src");
  if (src) src.updateImage({ url: state.simDataUrl, coordinates: bboxToCorners(state.meta.bbox_4326) });

  if (state.hires && state.hires.simGrid && state.opMode === "single" && state.hires.year === state.year) {
    state.hires.dataUrl = renderSimToDataUrl(
      state.hiresCanvas,
      state.hires.width,
      state.hires.height,
      state.hires.simGrid,
      state.cutoff,
      state.simMax,
      state.colorLUT
    );
    attachOrUpdateHiresLayer();
  }

  drawHistogram(state.simGrid, state.cutoff, state.simMin, state.simMax, state.colorLUT);
  updateLegend();
  updateExploratoryState();
}

// --- Few-Shot Multi-Reference Engine (for Operation 1: Single-Year Similarity) ---

function clearFewShotMarkers() {
  state.fewShotMarkers.forEach((m) => m.remove());
  state.fewShotMarkers = [];
}

function syncFewShotUI() {
  const isMulti = state.fewShotMode === "multi";
  el.fewshotModeGroup.querySelectorAll(".seg-btn").forEach((b) => {
    const a = b.dataset.fs === state.fewShotMode;
    b.classList.toggle("active", a);
    b.setAttribute("aria-pressed", a ? "true" : "false");
  });
  el.fewshotDetails.classList.toggle("hidden", !isMulti);
  el.fewshotAgg.value = state.fewShotAgg;
  if (!isMulti) clearFewShotMarkers();
}

function analyzeFewShotCoherence() {
  const pts = state.fewShotPoints;
  const active = pts.filter((p) => p.included && p.vector);
  const k = active.length;

  // Compute centroid of all active points
  let centroid = null;
  if (k > 0) {
    centroid = new Float32Array(64);
    for (const p of active) for (let b = 0; b < 64; b++) centroid[b] += p.vector[b];
    let nsq = 0;
    for (let b = 0; b < 64; b++) nsq += centroid[b] * centroid[b];
    const norm = Math.sqrt(nsq) || 1;
    for (let b = 0; b < 64; b++) centroid[b] /= norm;
  }

  // Pairwise cosine similarity among active points
  let pairSum = 0;
  let pairCount = 0;
  let pairMin = 1.0;
  for (let i = 0; i < k; i++) {
    for (let j = i + 1; j < k; j++) {
      let d = 0;
      for (let b = 0; b < 64; b++) d += active[i].vector[b] * active[j].vector[b];
      pairSum += d;
      pairCount++;
      if (d < pairMin) pairMin = d;
    }
  }
  const meanPairwise = pairCount > 0 ? pairSum / pairCount : 1.0;

  // Leave-one-out similarity to average for every point (included or excluded)
  const looScores = pts.map((pt) => {
    if (!pt.vector || k === 0) return { simToAvg: NaN, diffToAvg: NaN, isOutlier: false };
    const others = active.filter((a) => a.uid !== pt.uid);
    if (others.length === 0) return { simToAvg: 1.0, diffToAvg: 0.0, isOutlier: false };
    const mu = new Float32Array(64);
    for (const o of others) for (let b = 0; b < 64; b++) mu[b] += o.vector[b];
    let nsq = 0;
    for (let b = 0; b < 64; b++) nsq += mu[b] * mu[b];
    const norm = Math.sqrt(nsq) || 1;
    let dot = 0;
    for (let b = 0; b < 64; b++) dot += pt.vector[b] * (mu[b] / norm);
    dot = Math.max(-1, Math.min(1, dot));
    return { simToAvg: dot, diffToAvg: Math.max(0, 1.0 - dot), isOutlier: false };
  });

  // Flag outliers among active points using robust leave-one-out threshold
  const activeLoo = pts
    .map((p, i) => ({ p, i, s: looScores[i].simToAvg }))
    .filter((x) => x.p.included && !Number.isNaN(x.s));
  if (activeLoo.length >= 2) {
    const meanS = activeLoo.reduce((acc, x) => acc + x.s, 0) / activeLoo.length;
    const stdS = Math.sqrt(
      activeLoo.reduce((acc, x) => acc + (x.s - meanS) ** 2, 0) / activeLoo.length
    );
    const thresh =
      activeLoo.length >= 3 ? Math.min(0.78, Math.max(0.55, meanS - 1.25 * stdS)) : 0.65;
    for (const x of activeLoo) {
      if (x.s < thresh && (meanS - x.s > 0.06 || x.s < 0.65)) {
        looScores[x.i].isOutlier = true;
      }
    }
  }
  // Also flag excluded points that are far from the active centroid
  for (let i = 0; i < pts.length; i++) {
    if (!pts[i].included && !Number.isNaN(looScores[i].simToAvg) && looScores[i].simToAvg < 0.72) {
      looScores[i].isOutlier = true;
    }
  }

  return { active, centroid, meanPairwise, pairMin: pairCount > 0 ? pairMin : 1.0, looScores };
}

function renderFewShotTableAndMarkers(analysis) {
  const { active, meanPairwise, pairMin, looScores } = analysis;
  const pts = state.fewShotPoints;

  // Update coherence summary bar
  el.fewshotCoherence.className = "coherence-bar";
  if (pts.length === 0) {
    el.fewshotCoherence.textContent =
      "Click multiple known biotope sites on the map (or try a preset above) to build a few-shot reference set.";
  } else if (active.length === 0) {
    el.fewshotCoherence.classList.add("coherence-bad");
    el.fewshotCoherence.innerHTML = "<strong>0 active references</strong> — re-check at least one point below.";
  } else if (active.length === 1) {
    el.fewshotCoherence.innerHTML =
      "<strong>1 active point</strong> — click additional sites to measure group coherence &amp; refine biotope matching.";
  } else {
    const outliers = pts.filter((p, i) => p.included && looScores[i].isOutlier).length;
    let verdict = "Tight cluster";
    let cls = "coherence-good";
    if (meanPairwise < 0.7) {
      verdict = "Heterogeneous — check outliers";
      cls = "coherence-bad";
    } else if (meanPairwise < 0.84) {
      verdict = "Moderate spread";
      cls = "coherence-warn";
    }
    el.fewshotCoherence.classList.add(cls);
    el.fewshotCoherence.innerHTML =
      `<strong>${active.length}/${pts.length} active</strong> · Pairwise cos: <strong>${meanPairwise.toFixed(3)}</strong> (min ${pairMin.toFixed(3)}) · ${verdict}` +
      (outliers > 0 ? ` · <strong>${outliers} outlier${outliers > 1 ? "s" : ""}</strong>` : "");
  }

  // Render table rows
  el.fewshotTbody.innerHTML = "";
  pts.forEach((pt, idx) => {
    const sc = looScores[idx];
    const tr = document.createElement("tr");
    if (!pt.included) tr.className = "fs-row-excluded";
    const badge = sc.isOutlier ? '<span class="fs-outlier-badge">OUTLIER</span>' : "";
    const simStr = Number.isNaN(sc.simToAvg) ? "—" : sc.simToAvg.toFixed(3);
    const diffStr = Number.isNaN(sc.diffToAvg) ? "—" : sc.diffToAvg.toFixed(3);
    tr.innerHTML =
      `<td><input type="checkbox" data-fs-toggle="${pt.uid}" ${pt.included ? "checked" : ""} aria-label="Include point ${idx + 1}" /></td>` +
      `<td data-fs-fly="${pt.uid}" title="${pt.decodedName} (${pt.clcHint}) · ${pt.lat.toFixed(4)}°N, ${pt.lon.toFixed(4)}°E">` +
      `<strong>#${idx + 1}</strong> ${pt.decodedClass}${badge}</td>` +
      `<td class="num">${simStr}</td>` +
      `<td class="num">${diffStr}</td>` +
      `<td><button type="button" class="fs-del-btn" data-fs-del="${pt.uid}" title="Remove">&times;</button></td>`;
    el.fewshotTbody.appendChild(tr);
  });

  // Render numbered markers on map
  clearFewShotMarkers();
  if (state.map && state.opMode === "single" && state.fewShotMode === "multi") {
    if (state.marker) {
      state.marker.remove();
      state.marker = null;
    }
    pts.forEach((pt, idx) => {
      const mEl = document.createElement("div");
      mEl.className = "fs-marker" + (!pt.included ? " excluded" : looScores[idx].isOutlier ? " outlier" : "");
      mEl.textContent = String(idx + 1);
      mEl.title = `#${idx + 1} ${pt.label} (${pt.decodedName})`;
      const mk = new maplibregl.Marker({ element: mEl }).setLngLat([pt.lon, pt.lat]).addTo(state.map);
      state.fewShotMarkers.push(mk);
    });
  }
}

function computeFewShotField(cubeData, numPixels, activePts, centroid, agg, metric) {
  if (agg === "centroid" || activePts.length === 1) {
    return computeSingleYearField(cubeData, numPixels, centroid, metric);
  }
  const fields = activePts.map((p) => computeSingleYearField(cubeData, numPixels, p.vector, metric));
  const out = new Float32Array(numPixels);
  if (agg === "max") {
    for (let i = 0; i < numPixels; i++) {
      let best = -Infinity;
      for (let k = 0; k < fields.length; k++) {
        const v = fields[k][i];
        if (!Number.isNaN(v) && v > best) best = v;
      }
      out[i] = best === -Infinity ? NaN : best;
    }
  } else {
    // min (strict consensus)
    for (let i = 0; i < numPixels; i++) {
      let worst = Infinity;
      for (let k = 0; k < fields.length; k++) {
        const v = fields[k][i];
        if (Number.isNaN(v)) {
          worst = NaN;
          break;
        }
        if (v < worst) worst = v;
      }
      out[i] = worst === Infinity ? NaN : worst;
    }
  }
  return out;
}

async function recomputeFewShotField(resampleForYear = false) {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;

  if (resampleForYear) {
    for (const pt of state.fewShotPoints) {
      const s = sampleVectorFromCube(
        { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube },
        pt.lon,
        pt.lat,
        state.patchAvg
      );
      if (s) {
        pt.vector = s.vector;
        pt.norm = s.norm;
        const top = decodeVectorPrototypes(s.vector)[0];
        pt.decodedClass = top ? top.land_cover_class : "unknown";
        pt.decodedName = top ? top.name : "Custom";
        pt.clcHint = top ? top.clc_hint : "";
      }
    }
  }

  const analysis = analyzeFewShotCoherence();
  renderFewShotTableAndMarkers(analysis);

  if (analysis.active.length === 0) {
    state.simGrid = null;
    state.simDataUrl = EMPTY_PNG;
    syncLayerVisibilityAndOpacity();
    return;
  }

  const t0 = performance.now();
  const totalPixels = state.meta.width * state.meta.height;
  state.simGrid = computeFewShotField(
    cube,
    totalPixels,
    analysis.active,
    analysis.centroid,
    state.fewShotAgg,
    state.metric
  );
  if (state.hires && state.hires.year === state.year) {
    state.hires.simGrid = computeFewShotField(
      state.hires.cube,
      state.hires.width * state.hires.height,
      analysis.active,
      analysis.centroid,
      state.fewShotAgg,
      state.metric
    );
  }
  const dtMs = performance.now() - t0;

  const lastPt = analysis.active[analysis.active.length - 1];
  state.query = {
    lon: lastPt.lon,
    lat: lastPt.lat,
    label: `Few-Shot (${analysis.active.length} shots · ${state.fewShotAgg})`,
    vector: analysis.centroid,
    norm: 1.0,
  };

  el.queryEmpty.classList.add("hidden");
  el.queryInfo.classList.remove("hidden");
  el.queryLabel.textContent = state.query.label;
  el.queryCoords.textContent = `Year ${state.year} · Pairwise coherence ${analysis.meanPairwise.toFixed(3)}`;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;

  if (state.mode !== "similarity") setOverlayMode("similarity");
  drawVectorBars(analysis.centroid, 1.0, `Few-Shot Centroid (${analysis.active.length} active shots, ${state.year})`);
  const top3 = decodeVectorPrototypes(analysis.centroid);
  const hl = top3[0]
    ? `Few-shot profile: ${top3[0].name} — ${top3[0].description} (${top3[0].clc_hint})`
    : "Few-shot reference set";
  const sub =
    "Centroid matches: " +
    top3.map((m) => `${m.name} (${m.sim.toFixed(2)})`).join(" · ");
  updateVerbalBox(analysis.centroid, hl, sub, null, null, null);

  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus(
    "ready",
    `Few-shot (${analysis.active.length} shots, ${state.fewShotAgg}, ${Math.round(dtMs)} ms)`
  );
}

async function addFewShotPoint(lon, lat, label = "Point") {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  let sampled = null;
  if (state.hires && state.hires.year === state.year) {
    sampled = sampleVectorFromCube(state.hires, lon, lat, state.patchAvg);
  }
  if (!sampled) {
    sampled = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube },
      lon,
      lat,
      state.patchAvg
    );
  }
  if (!sampled) {
    setStatus("error", "Clicked outside Estonia embedding bounds.");
    return;
  }
  const top = decodeVectorPrototypes(sampled.vector)[0];
  state.fewShotPoints.push({
    uid: ++state.fewShotSeq,
    lon,
    lat,
    label,
    decodedClass: top ? top.land_cover_class : "unknown",
    decodedName: top ? top.name : "Custom",
    clcHint: top ? top.clc_hint : "",
    vector: sampled.vector,
    norm: sampled.norm,
    included: true,
  });
  await recomputeFewShotField(false);
}

async function applyFewShotPreset(key) {
  state.fewShotMode = "multi";
  syncFewShotUI();
  state.fewShotPoints = [];
  const sets = {
    bogs: [
      [25.12, 58.47, "Soomaa Kuresoo Bog"],
      [26.25, 58.873, "Endla Bog"],
      [24.69, 58.005, "Nigula Bog"],
      [27.09, 59.155, "Muraka Mire"],
    ],
    alvars: [
      [22.15, 58.37, "Saaremaa Alvar"],
      [23.22, 58.62, "Muhu Alvar Pasture"],
      [21.84, 58.48, "Harilaid Dunes"],
    ],
    peat: [
      [24.82, 58.59, "Tootsi Peat"],
      [24.365, 58.525, "Lavassaare Peat"],
      [26.25, 58.315, "Sangla Peat"],
    ],
  };
  const coords = sets[key] || sets.bogs;
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  for (const [lon, lat, lbl] of coords) {
    const s = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube },
      lon,
      lat,
      state.patchAvg
    );
    if (!s) continue;
    const top = decodeVectorPrototypes(s.vector)[0];
    state.fewShotPoints.push({
      uid: ++state.fewShotSeq,
      lon,
      lat,
      label: lbl,
      decodedClass: top ? top.land_cover_class : "unknown",
      decodedName: top ? top.name : lbl,
      clcHint: top ? top.clc_hint : "",
      vector: s.vector,
      norm: s.norm,
      included: true,
    });
  }
  await recomputeFewShotField(false);
}

// --- Operation runners ---

async function recomputeDiffField() {
  if (!state.meta) return;
  const cubeA = await ensureYearLoaded(state.yearA);
  const cubeB = await ensureYearLoaded(state.yearB);
  if (!cubeA || !cubeB) return;

  const t0 = performance.now();
  const totalPixels = state.meta.width * state.meta.height;
  let qDeltaUnit = null;
  let qChangeAmt = null;

  if (state.query) {
    const sA = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube: cubeA },
      state.query.lon,
      state.query.lat,
      state.patchAvg
    );
    const sB = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube: cubeB },
      state.query.lon,
      state.query.lat,
      state.patchAvg
    );
    if (sA && sB) {
      let dot = 0;
      const delta = new Float32Array(64);
      let dNormSq = 0;
      for (let i = 0; i < 64; i++) {
        dot += sA.vector[i] * sB.vector[i];
        delta[i] = sB.vector[i] - sA.vector[i];
        dNormSq += delta[i] * delta[i];
      }
      qChangeAmt = Math.max(0, Math.min(1, 1.0 - dot));
      const dNorm = Math.sqrt(dNormSq);
      qDeltaUnit = new Float32Array(64);
      if (dNorm > 1e-6) for (let i = 0; i < 64; i++) qDeltaUnit[i] = delta[i] / dNorm;

      const topA = decodeVectorPrototypes(sA.vector)[0];
      const topB = decodeVectorPrototypes(sB.vector)[0];
      const hl =
        qChangeAmt < 0.08
          ? `Stable (${state.yearA}→${state.yearB}, Δ=${qChangeAmt.toFixed(3)}): ${topB?.name || ""}`
          : `Changed (${state.yearA}→${state.yearB}, Δ=${qChangeAmt.toFixed(3)}): ${topA?.land_cover_class} → ${topB?.land_cover_class}`;
      const sub = `${state.yearA}: ${topA?.name} (${topA?.sim.toFixed(2)}) · ${state.yearB}: ${topB?.name} (${topB?.sim.toFixed(2)})`;
      drawVectorBars(delta, dNorm, `64-D Change Vector Δv (${state.yearA}→${state.yearB})`);
      updateVerbalBox(sB.vector, hl, sub, state.query.lon, state.query.lat, state.query.mapFeatures);
    }
  }

  state.simGrid = computeMultiYearField(cubeA, cubeB, totalPixels, state.diffSubmode, qDeltaUnit, qChangeAmt);
  const dtMs = performance.now() - t0;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;
  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `${METRIC_INFO[state.diffSubmode].label} ${state.yearA}→${state.yearB} (${Math.round(dtMs)} ms)`);
}

function renderArithChips() {
  el.arithChips.innerHTML = "";
  state.arithPoints.forEach((pt, idx) => {
    const span = document.createElement("span");
    span.className = `vec-chip ${pt.sign}`;
    span.innerHTML = `${pt.sign === "pos" ? "+" : "−"} ${pt.label} <button type="button" data-idx="${idx}" aria-label="Remove">&times;</button>`;
    el.arithChips.appendChild(span);
  });
}

async function recomputeArithmeticField() {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  const pos = state.arithPoints.filter((p) => p.sign === "pos");
  const neg = state.arithPoints.filter((p) => p.sign === "neg");
  if (pos.length === 0) {
    setStatus("ready", "Vector Arithmetic: click map to add + Positive examples");
    return;
  }
  const t0 = performance.now();
  const q = new Float32Array(64);
  for (const p of pos) for (let b = 0; b < 64; b++) q[b] += p.vector[b] / pos.length;
  if (neg.length > 0 && state.arithAlpha > 0) {
    for (const n of neg) for (let b = 0; b < 64; b++) q[b] -= (state.arithAlpha * n.vector[b]) / neg.length;
  }
  let nsq = 0;
  for (let b = 0; b < 64; b++) nsq += q[b] * q[b];
  const norm = Math.sqrt(nsq) || 1;
  for (let b = 0; b < 64; b++) q[b] /= norm;

  state.simGrid = computeSingleYearField(cube, state.meta.width * state.meta.height, q, "cosine");
  const dtMs = performance.now() - t0;
  el.queryEmpty.classList.add("hidden");
  el.queryInfo.classList.remove("hidden");
  el.queryLabel.textContent = `Vector Arithmetic (+${pos.length} / −${neg.length}, α=${state.arithAlpha.toFixed(2)})`;
  el.queryCoords.textContent = `Year ${state.year} · Composite query vector`;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;
  drawVectorBars(q, 1.0, `Composite Query Vector (+${pos.length} − ${state.arithAlpha.toFixed(1)}×${neg.length})`);
  updateVerbalBox(q, null, null, null, null, null);

  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `Vector arithmetic computed (${Math.round(dtMs)} ms)`);
}

async function runAnomalyMode() {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  const t0 = performance.now();
  state.simGrid = computeAnomalyField(cube, state.meta.width, state.meta.height, state.anomalySubmode);
  const dtMs = performance.now() - t0;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;
  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `${METRIC_INFO[state.anomalySubmode].label} (${state.year}, ${Math.round(dtMs)} ms)`);
}

async function runClusterMode() {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  setStatus("loading", `Running Spherical K-Means++ (K=${state.kmeansK})…`);
  await new Promise((r) => setTimeout(r, 20));
  const t0 = performance.now();
  const { labels, meta } = runSphericalKMeans(cube, state.meta.width * state.meta.height, state.kmeansK);
  const dtMs = performance.now() - t0;
  state.clusterLabels = labels;
  state.clusterMeta = meta;
  state.clusterIsolate = -1;
  el.btnKmeansAll.classList.add("hidden");

  el.clusterLegend.innerHTML = "";
  meta.forEach((c) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cluster-item";
    btn.dataset.cid = String(c.id);
    btn.innerHTML =
      `<span class="cluster-swatch" style="background:rgb(${c.color[0]},${c.color[1]},${c.color[2]})"></span>` +
      `<span class="cluster-name" title="${c.label} (${c.clc})">C${c.id + 1}: ${c.label}</span>` +
      `<span class="cluster-pct">${c.pct.toFixed(1)}%</span>`;
    btn.addEventListener("click", () => {
      state.clusterIsolate = state.clusterIsolate === c.id ? -1 : c.id;
      el.clusterLegend.querySelectorAll(".cluster-item").forEach((b) =>
        b.classList.toggle("active", parseInt(b.dataset.cid, 10) === state.clusterIsolate)
      );
      el.btnKmeansAll.classList.toggle("hidden", state.clusterIsolate < 0);
      recolorizeField();
    });
    el.clusterLegend.appendChild(btn);
  });

  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `K-Means++ (K=${state.kmeansK}, ${state.year}) done in ${Math.round(dtMs)} ms`);
}

async function runTrajectoryMode() {
  const c18 = await ensureYearLoaded(2018);
  const c21 = await ensureYearLoaded(2021);
  const c25 = await ensureYearLoaded(2025);
  if (!c18 || !c21 || !c25 || !state.meta) return;
  const t0 = performance.now();
  state.simGrid = computeTrajectoryField(c18, c21, c25, state.meta.width * state.meta.height, state.trajSubmode);
  const dtMs = performance.now() - t0;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;
  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `${METRIC_INFO[state.trajSubmode].label} (${Math.round(dtMs)} ms)`);
}

async function runQueryAt(lon, lat, label = "Clicked Location", mapFeatures = null) {
  if (!state.meta) return;

  if (!state.marker && state.map) {
    const markerEl = document.createElement("div");
    markerEl.className = "query-marker";
    state.marker = new maplibregl.Marker({ element: markerEl }).setLngLat([lon, lat]).addTo(state.map);
  } else if (state.marker) {
    state.marker.setLngLat([lon, lat]);
  }

  el.queryEmpty.classList.add("hidden");
  el.queryInfo.classList.remove("hidden");
  el.queryLabel.textContent = label;
  el.queryCoords.textContent = `${lat.toFixed(4)}°N, ${lon.toFixed(4)}°E`;

  // Operation 2: Multi-year diff
  if (state.opMode === "diff") {
    state.query = { lon, lat, label, mapFeatures };
    await recomputeDiffField();
    return;
  }

  // Operation 6: 3-year trajectory inspection on click
  if (state.opMode === "trajectory") {
    const c18 = await ensureYearLoaded(2018);
    const c21 = await ensureYearLoaded(2021);
    const c25 = await ensureYearLoaded(2025);
    if (!c18 || !c21 || !c25) return;
    const mk = (c) => ({ width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube: c });
    const s18 = sampleVectorFromCube(mk(c18), lon, lat, state.patchAvg);
    const s21 = sampleVectorFromCube(mk(c21), lon, lat, state.patchAvg);
    const s25 = sampleVectorFromCube(mk(c25), lon, lat, state.patchAvg);
    if (s18 && s21 && s25) {
      let d12 = 0, d23 = 0, d13 = 0;
      for (let i = 0; i < 64; i++) {
        d12 += s18.vector[i] * s21.vector[i];
        d23 += s21.vector[i] * s25.vector[i];
        d13 += s18.vector[i] * s25.vector[i];
      }
      const m18 = decodeVectorPrototypes(s18.vector)[0];
      const m21 = decodeVectorPrototypes(s21.vector)[0];
      const m25 = decodeVectorPrototypes(s25.vector)[0];
      const hl = `Trajectory Δ(18→21)=${(1 - d12).toFixed(3)} · Δ(21→25)=${(1 - d23).toFixed(3)} · Net=${(1 - d13).toFixed(3)}`;
      const sub = `2018: ${m18?.name} → 2021: ${m21?.name} → 2025: ${m25?.name}`;
      drawVectorBars(s25.vector, s25.norm, "2025 Vector at Clicked Trajectory Point");
      updateVerbalBox(s25.vector, hl, sub, lon, lat, mapFeatures);
    }
    return;
  }

  const cube = await ensureYearLoaded(state.year);
  if (!cube) return;

  // Operation 3: Vector arithmetic (+ Pos / - Neg)
  if (state.opMode === "arithmetic") {
    const s = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube },
      lon,
      lat,
      state.patchAvg
    );
    if (!s) return;
    const guess = decodeVectorPrototypes(s.vector)[0];
    const shortLabel = label === "Clicked Location" && guess ? guess.name : label;
    state.arithPoints.push({ sign: state.arithSign, lon, lat, label: shortLabel, vector: s.vector });
    renderArithChips();
    await recomputeArithmeticField();
    return;
  }

  // Operation 4, 5, or 8: Inspect clicked point without overwriting global anomaly/cluster/mean-mode map
  if (state.opMode === "anomaly" || state.opMode === "cluster" || state.opMode === "central") {
    const s = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube },
      lon,
      lat,
      state.patchAvg
    );
    if (s) {
      drawVectorBars(s.vector, s.norm, `64-D Vector (${state.year}) at Clicked Spot`);
      updateVerbalBox(s.vector, null, null, lon, lat, mapFeatures);
    }
    return;
  }

  // Operation 1 (single) & Operation 7 (distant analog)
  if (state.opMode === "single" && state.fewShotMode === "multi") {
    await addFewShotPoint(lon, lat, label);
    return;
  }

  const t0 = performance.now();
  let sampled = null;
  let sampledFromHires = false;
  if (state.opMode === "single" && state.hires && state.hires.year === state.year) {
    sampled = sampleVectorFromCube(state.hires, lon, lat, state.patchAvg);
    if (sampled) sampledFromHires = true;
  }
  if (!sampled) {
    sampled = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube },
      lon,
      lat,
      state.patchAvg
    );
  }
  if (!sampled) {
    setStatus("error", "Clicked outside Estonia embedding bounds.");
    return;
  }

  const totalPixels = state.meta.width * state.meta.height;
  let field = computeSingleYearField(cube, totalPixels, sampled.vector, state.metric);

  if (state.opMode === "analog") {
    const { masked, top5 } = maskLocalAndFindAnalogs(
      field,
      state.meta.width,
      state.meta.height,
      state.meta.bbox_3857,
      lon,
      lat,
      state.analogRadiusKm
    );
    field = masked;
    el.analogResults.innerHTML = "";
    if (!top5.length) {
      el.analogResults.innerHTML = '<div class="help-text">No distant matches > 0.60 outside radius.</div>';
    } else {
      top5.forEach((hit, i) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "analog-item";
        btn.innerHTML = `<span>#${i + 1} (${hit.lat.toFixed(3)}°N, ${hit.lon.toFixed(3)}°E)</span><span class="cluster-pct">${hit.sim.toFixed(3)} · ${Math.round(hit.distKm)} km</span>`;
        btn.addEventListener("click", () => {
          state.map?.flyTo({ center: [hit.lon, hit.lat], zoom: Math.max(state.map.getZoom(), 9.5), duration: 700 });
        });
        el.analogResults.appendChild(btn);
      });
    }
  } else if (state.hires && state.hires.year === state.year) {
    state.hires.simGrid = computeSingleYearField(
      state.hires.cube,
      state.hires.width * state.hires.height,
      sampled.vector,
      state.metric
    );
  }

  state.simGrid = field;
  const dtMs = performance.now() - t0;

  state.query = {
    lon,
    lat,
    label: sampledFromHires ? `${label} (${state.hires.native_10m ? "10 m" : "Hi-Res"})` : label,
    vector: sampled.vector,
    norm: sampled.norm,
    mapFeatures,
  };
  el.queryLabel.textContent = state.query.label;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;

  if (state.mode !== "similarity") setOverlayMode("similarity");
  drawVectorBars(sampled.vector, sampled.norm, `64-D Embedding Vector (${state.year}, A00–A63)`);
  updateVerbalBox(sampled.vector, null, null, lon, lat, mapFeatures);
  recolorizeField();
  syncLayerVisibilityAndOpacity();

  const key = activeMetricKey();
  setStatus("ready", `${METRIC_INFO[key].label} (${state.year}, ${Math.round(dtMs)} ms)`);
}

function clearSelection() {
  state.query = null;
  if (state.opMode === "single" || state.opMode === "analog") {
    state.simGrid = null;
    state.simDataUrl = EMPTY_PNG;
  }
  if (state.marker) {
    state.marker.remove();
    state.marker = null;
  }
  el.queryInfo.classList.add("hidden");
  el.queryEmpty.classList.remove("hidden");
  el.hoverHud.classList.add("hidden");
  if (el.photoCard) el.photoCard.classList.add("hidden");
  state.photoTopMatches = [];
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
  syncLayerVisibilityAndOpacity();
}

function setOverlayMode(mode) {
  state.mode = mode;
  el.layerMode.querySelectorAll(".seg-btn").forEach((btn) => {
    const active = btn.dataset.mode === mode;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
  syncLayerVisibilityAndOpacity();
}

function setTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute("data-theme", theme);
  document.body.className = `theme-${theme}`;
  el.themeIcon.innerHTML = theme === "dark" ? "&#9788;" : "&#9790;";
  if (el.basemapSwitch) {
    el.basemapSwitch.querySelectorAll(".seg-btn").forEach((btn) => {
      const active = btn.dataset.theme === theme;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }
  if (state.map) state.map.setStyle(BASEMAPS[theme]);
}

function estimateViewportGroundResM() {
  if (!state.map) return 438;
  const b = state.map.getBounds();
  const [x0, y0] = lonLatToMercator(b.getWest(), b.getSouth());
  const [x1, y1] = lonLatToMercator(b.getEast(), b.getNorth());
  const span3857 = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0));
  return (span3857 / 384.0) * Math.cos((state.map.getCenter().lat * Math.PI) / 180.0);
}

let _cogLibsPromise = null;
function loadScriptOnce(src) {
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = src;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error(`Failed to load ${src}`));
    document.head.appendChild(s);
  });
}

async function ensureCogLibs() {
  if (_cogLibsPromise) return _cogLibsPromise;
  _cogLibsPromise = (async () => {
    if (!window.fzstd) await loadScriptOnce("web/vendor/fzstd.js");
    if (!window.GeoTIFF) await loadScriptOnce("web/vendor/geotiff.js");
    if (!window.__omsZstdRegistered) {
      class ZstdDecoder extends window.GeoTIFF.BaseDecoder {
        decodeBlock(buffer) {
          const out = window.fzstd.decompress(new Uint8Array(buffer));
          return out.buffer.slice(out.byteOffset, out.byteOffset + out.byteLength);
        }
      }
      window.GeoTIFF.addDecoder(50000, async () => ZstdDecoder);
      window.__omsZstdRegistered = true;
    }
  })();
  return _cogLibsPromise;
}

class FastRangeSource {
  constructor(url) {
    this.url = url;
    this.headerBuf = null;
    this.headerPromise = null;
    this.queue = [];
    this.flushScheduled = false;
    this.onProgress = null;
    this.resetStats();
  }
  resetStats() {
    this.reqCount = 0;
    this.doneBlocks = 0;
    this.totalBlocks = 0;
    this.bytesFetched = 0;
  }
  async _ensureHeader(needEnd, signal) {
    const hdrSize = Math.max(262144, needEnd);
    if (this.headerBuf && this.headerBuf.byteLength >= needEnd) return this.headerBuf;
    if (!this.headerPromise) {
      this.reqCount++;
      this.headerPromise = fetch(this.url, { headers: { Range: `bytes=0-${hdrSize - 1}` }, signal })
        .then((r) => {
          if (!r.ok && r.status !== 206) throw new Error(`COG header HTTP ${r.status}`);
          return r.arrayBuffer();
        })
        .then((ab) => {
          this.bytesFetched += ab.byteLength;
          this.headerBuf = ab;
          return ab;
        });
    }
    return this.headerPromise;
  }
  async fetch(slices, signal) {
    if (slices.length === 1 && (slices[0].offset || 0) + slices[0].length <= 262144) {
      const off = slices[0].offset || 0;
      const len = slices[0].length;
      const hdr = await this._ensureHeader(off + len, signal);
      return [hdr.slice(off, off + len)];
    }
    return Promise.all(
      slices.map(
        (s) =>
          new Promise((resolve, reject) => {
            this.queue.push({ offset: s.offset || 0, length: s.length, signal, resolve, reject });
            if (!this.flushScheduled) {
              this.flushScheduled = true;
              Promise.resolve().then(() => this._flush());
            }
          })
      )
    );
  }
  async _flush() {
    this.flushScheduled = false;
    const batch = this.queue.splice(0, this.queue.length);
    if (!batch.length) return;
    batch.sort((a, b) => a.offset - b.offset);
    const groups = [];
    for (const s of batch) {
      const last = groups[groups.length - 1];
      const sEnd = s.offset + s.length;
      if (last && s.offset <= last.end + 131072 && Math.max(last.end, sEnd) - last.start <= 6 * 1024 * 1024) {
        last.end = Math.max(last.end, sEnd);
        last.items.push(s);
      } else {
        groups.push({ start: s.offset, end: sEnd, items: [s] });
      }
    }
    this.totalBlocks += groups.length;
    const CONC = 8;
    let cur = 0;
    const worker = async () => {
      while (cur < groups.length) {
        const g = groups[cur++];
        try {
          this.reqCount++;
          const resp = await fetch(this.url, {
            headers: { Range: `bytes=${g.start}-${g.end - 1}` },
            signal: g.items[0].signal,
          });
          if (!resp.ok && resp.status !== 206) throw new Error(`COG range HTTP ${resp.status}`);
          const ab = await resp.arrayBuffer();
          this.bytesFetched += ab.byteLength;
          this.doneBlocks++;
          if (this.onProgress) this.onProgress(this.bytesFetched, this.doneBlocks, this.totalBlocks);
          for (const it of g.items) {
            const rel = it.offset - g.start;
            const len = Math.min(it.length, ab.byteLength - rel);
            it.resolve(ab.slice(rel, rel + len));
          }
        } catch (err) {
          for (const it of g.items) it.reject(err);
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(CONC, groups.length) }, worker));
  }
}

function getCachedCog(scUrl) {
  if (!state.cogCache.has(scUrl)) {
    const src = new FastRangeSource(scUrl);
    const promise = window.GeoTIFF.GeoTIFF.fromSource(src).then((tiff) => ({ tiff, src }));
    state.cogCache.set(scUrl, promise);
  }
  return state.cogCache.get(scUrl);
}

function updateHiresButtonState() {
  if (!state.map || !state.meta) return;
  const z = state.map.getZoom();
  const canFetch = z >= 9.5;
  el.btnHires.disabled = !canFetch;
  const estM = Math.max(10, Math.round(estimateViewportGroundResM()));
  const nativeTag = estM <= 15 ? "native 10 m!" : `~${estM} m`;
  el.btnHires.textContent = canFetch ? `Fetch ${state.year} (${nativeTag})` : "Fetch High-Res Viewport";
  if (!canFetch && !state.hires) {
    el.hiresStatus.textContent = `Zoom ${z.toFixed(1)} (zoom ≥ 9.5 for high-res; ≥ 12.5 for native 10 m)`;
  } else if (canFetch && !state.hires) {
    el.hiresStatus.textContent = `Zoom ${z.toFixed(1)} ready — streams ${nativeTag} via HTTP Range from Source Coop (${state.year}).`;
  }
}

async function fetchHighResViewport() {
  if (!state.map || !state.meta) return;
  const b = state.map.getBounds();
  const [ew, es, ee, en] = state.meta.bbox_4326;
  const w = Math.max(ew, b.getWest());
  const s = Math.max(es, b.getSouth());
  const e = Math.min(ee, b.getEast());
  const n = Math.min(en, b.getNorth());
  if (w >= e || s >= n) {
    el.hiresStatus.textContent = "Viewport is outside Estonia PoC bounds.";
    return;
  }

  const yr = state.opMode === "diff" ? state.yearB : state.year;
  el.btnHires.disabled = true;
  el.hiresStatus.textContent = `Loading COG reader & ${yr} tile index…`;
  setStatus("loading", `Streaming ${yr} high-res COG directly via HTTP Range…`);

  try {
    const t0 = performance.now();
    await ensureCogLibs();
    const tiles = await ensureTilesManifest(yr);

    const maxSize = 384;
    const [xMin, yMin0] = lonLatToMercator(w, s);
    const [xMax, yMax] = lonLatToMercator(e, n);
    const dx = xMax - xMin;
    const dy = yMax - yMin0;
    if (dx <= 0 || dy <= 0) throw new Error("Invalid viewport bounds");

    let width, height, pixelSize;
    if (dx >= dy) {
      width = maxSize;
      pixelSize = dx / width;
      height = Math.max(16, Math.round(dy / pixelSize));
    } else {
      height = maxSize;
      pixelSize = dy / height;
      width = Math.max(16, Math.round(dx / pixelSize));
    }
    const yMin = yMax - height * pixelSize;
    const [wEx, sEx] = mercatorToLonLat(xMin, yMin);
    const [eEx, nEx] = mercatorToLonLat(xMax, yMax);
    const midLat = 0.5 * (sEx + nEx);
    const groundResM = pixelSize * Math.cos((midLat * Math.PI) / 180.0);

    const hitTiles = tiles.filter(
      (t) =>
        t.bbox_4326[2] >= wEx &&
        t.bbox_4326[0] <= eEx &&
        t.bbox_4326[3] >= sEx &&
        t.bbox_4326[1] <= nEx
    );
    if (!hitTiles.length) throw new Error("No AlphaEarth tiles intersect the requested viewport.");
    if (hitTiles.length > 6) {
      throw new Error(`Viewport intersects ${hitTiles.length} tiles; zoom in closer (≤ 6 tiles).`);
    }

    // Nearest power-of-2 COG overview index (0 = native 10 m, 1 = 20 m, 2 = 40 m, ...)
    const ovrIdx = Math.min(8, Math.max(0, Math.round(Math.log2(Math.max(1.0, groundResM / 10.0)))));
    const ovrFactor = 1 << ovrIdx;
    const sourceResM = 10 * ovrFactor;

    // Precompute lon/lat axes of the target EPSG:3857 grid
    const colLons = new Float64Array(width);
    for (let c = 0; c < width; c++) {
      const xm = xMin + (c + 0.5) * pixelSize;
      colLons[c] = (xm / R_EARTH) * (180.0 / Math.PI);
    }
    const rowLats = new Float64Array(height);
    for (let r = 0; r < height; r++) {
      const ym = yMax - (r + 0.5) * pixelSize;
      rowLats[r] = (2.0 * Math.atan(Math.exp(ym / R_EARTH)) - Math.PI / 2.0) * (180.0 / Math.PI);
    }

    const mosaic = new Int8Array(height * width * 64);
    mosaic.fill(-128);

    let doneTiles = 0;
    const tileResults = await Promise.all(
      hitTiles.map(async (tile) => {
        const scUrl =
          tile.source_coop_url ||
          tile.gcs_url.replace(
            "https://storage.googleapis.com/alphaearth_foundations/satellite_embedding/",
            "https://data.source.coop/tge-labs/aef/"
          );
        const utmZone = parseInt(tile.utm_zone, 10);
        const { tiff, src } = await getCachedCog(scUrl);
        src.resetStats();
        src.onProgress = (bytes, done, total) => {
          el.hiresStatus.textContent = `Streaming ${sourceResM} m COG via Source Coop HTTP Range: ${(bytes / 1e6).toFixed(1)} MB (${done}/${total} blocks)…`;
        };
        const img0 = await tiff.getImage(0);
        const imgCount = await tiff.getImageCount();
        const useIdx = Math.min(ovrIdx, imgCount - 1);
        const ovrImg = useIdx === 0 ? img0 : await tiff.getImage(useIdx);

        // Read exact affine ModelTransformation directly (handles south-up e0 = +10)
        const mt = img0.fileDirectory.getValue("ModelTransformation");
        let a0, c0Geo, e0, f0Geo;
        if (mt && mt.length >= 8) {
          a0 = mt[0];
          c0Geo = mt[3];
          e0 = mt[5];
          f0Geo = mt[7];
        } else {
          const orig = img0.getOrigin();
          const res = img0.getResolution();
          a0 = res[0];
          c0Geo = orig[0];
          e0 = res[1];
          f0Geo = orig[1];
        }

        const ovrW = ovrImg.getWidth();
        const ovrH = ovrImg.getHeight();
        const a = a0 * (img0.getWidth() / ovrW);
        const eStep = e0 * (img0.getHeight() / ovrH);

        const corners = [
          lonLatToUtm(wEx, sEx, utmZone),
          lonLatToUtm(eEx, sEx, utmZone),
          lonLatToUtm(eEx, nEx, utmZone),
          lonLatToUtm(wEx, nEx, utmZone),
        ];
        const cols = corners.map(([ux]) => (ux - c0Geo) / a);
        const rows = corners.map(([, uy]) => (uy - f0Geo) / eStep);

        const pad = 4;
        const winC0 = Math.max(0, Math.floor(Math.min(...cols)) - pad);
        const winC1 = Math.min(ovrW, Math.ceil(Math.max(...cols)) + pad);
        const winR0 = Math.max(0, Math.floor(Math.min(...rows)) - pad);
        const winR1 = Math.min(ovrH, Math.ceil(Math.max(...rows)) + pad);
        const winW = winC1 - winC0;
        const winH = winR1 - winR0;
        if (winW <= 0 || winH <= 0) return null;

        el.hiresStatus.textContent = `Streaming ${hitTiles.length} tile(s) at ${sourceResM} m COG res via Source Coop HTTP Range…`;
        const rasters = await ovrImg.readRasters({ window: [winC0, winR0, winC1, winR1] });
        doneTiles++;
        el.hiresStatus.textContent = `Decoded ${doneTiles}/${hitTiles.length} COG tile(s) (${sourceResM} m)…`;
        return { utmZone, c0Geo, f0Geo, a, eStep, winC0, winR0, winW, winH, rasters };
      })
    );

    // Nearest-neighbor mosaic into target EPSG:3857 viewport grid
    for (const tr of tileResults) {
      if (!tr) continue;
      const { utmZone, c0Geo, f0Geo, a, eStep, winC0, winR0, winW, winH, rasters } = tr;
      const band0 = rasters[0];
      for (let r = 0; r < height; r++) {
        const lat = rowLats[r];
        const rowOff = r * width;
        for (let c = 0; c < width; c++) {
          const dstOff = (rowOff + c) * 64;
          if (mosaic[dstOff] !== -128) continue;
          const [ux, uy] = lonLatToUtm(colLons[c], lat, utmZone);
          const sc = Math.floor((ux - c0Geo) / a) - winC0;
          const sr = Math.floor((uy - f0Geo) / eStep) - winR0;
          if (sc < 0 || sc >= winW || sr < 0 || sr >= winH) continue;
          const sIdx = sr * winW + sc;
          if (band0[sIdx] === -128) continue;
          for (let band = 0; band < 64; band++) {
            mosaic[dstOff + band] = rasters[band][sIdx];
          }
        }
      }
    }

    const elapsedS = ((performance.now() - t0) / 1000).toFixed(1);
    const native10m = ovrFactor === 1;

    state.hires = {
      year: yr,
      width,
      height,
      bbox_4326: [wEx, sEx, eEx, nEx],
      bbox_3857: [xMin, yMin, xMax, yMax],
      ground_resolution_m: Math.round(groundResM * 10) / 10,
      native_10m: native10m,
      cube: mosaic,
      simGrid: null,
      dataUrl: EMPTY_PNG,
    };

    el.btnHiresClear.classList.remove("hidden");
    const resLabel = native10m
      ? `native 10 m (${state.hires.ground_resolution_m} m/px)`
      : `~${Math.round(groundResM)} m (COG ${sourceResM} m)`;
    el.hiresStatus.textContent = `Loaded ${yr} ${width}×${height} at ${resLabel} directly from ${hitTiles.length} Source Coop COG(s) in ${elapsedS}s.`;

    if (state.opMode === "single" && state.fewShotMode === "multi") {
      await recomputeFewShotField(false);
    } else if (state.opMode === "single" && state.query) {
      state.hires.simGrid = computeSingleYearField(
        state.hires.cube,
        state.hires.width * state.hires.height,
        state.query.vector,
        state.metric
      );
      recolorizeField();
      syncLayerVisibilityAndOpacity();
    } else if (state.opMode === "single") {
      const c = state.map.getCenter();
      await runQueryAt(c.lng, c.lat, "Viewport Center");
    }
    setStatus("ready", `High-res ${resLabel} streamed in browser`);
  } catch (err) {
    console.error(err);
    el.hiresStatus.textContent = `High-res fetch failed: ${err.message}`;
    setStatus("error", "High-res fetch failed (overview still active)");
  } finally {
    updateHiresButtonState();
  }
}

function clearHiresViewport() {
  state.hires = null;
  if (state.map?.getLayer("aef-hires-layer")) state.map.removeLayer("aef-hires-layer");
  if (state.map?.getSource("aef-hires-src")) state.map.removeSource("aef-hires-src");
  el.btnHiresClear.classList.add("hidden");
  el.hiresStatus.textContent = "";
  updateHiresButtonState();
  updateLegend();
}

function handleMouseMove(ev) {
  if (!state.meta) return;
  const { lng, lat } = ev.lngLat;
  const [xMin, yMin, xMax, yMax] = state.meta.bbox_3857;
  const [x, y] = lonLatToMercator(lng, lat);
  if (x < xMin || x > xMax || y < yMin || y > yMax) {
    el.hoverHud.classList.add("hidden");
    return;
  }
  const c = Math.min(state.meta.width - 1, Math.floor(((x - xMin) / (xMax - xMin)) * state.meta.width));
  const r = Math.min(state.meta.height - 1, Math.floor(((yMax - y) / (yMax - yMin)) * state.meta.height));

  if (state.opMode === "cluster" && state.clusterLabels) {
    const cid = state.clusterLabels[r * state.meta.width + c];
    const cm = state.clusterMeta.find((m) => m.id === cid);
    el.hoverHud.classList.remove("hidden");
    el.hoverSim.textContent = cm ? `C${cid + 1}: ${cm.label}` : "—";
    el.hoverCoords.textContent = `${lat.toFixed(3)}°N, ${lng.toFixed(3)}°E`;
    return;
  }

  if (!state.simGrid) {
    el.hoverHud.classList.add("hidden");
    return;
  }
  const val = state.simGrid[r * state.meta.width + c];
  if (Number.isNaN(val)) {
    el.hoverHud.classList.add("hidden");
    return;
  }
  const info = METRIC_INFO[activeMetricKey()] || METRIC_INFO.cosine;
  el.hoverHud.classList.remove("hidden");
  el.hoverSim.textContent = `${info.short} = ${val >= 0 && info.min < 0 ? "+" : ""}${val.toFixed(3)}`;
  el.hoverCoords.textContent = `${lat.toFixed(3)}°N, ${lng.toFixed(3)}°E`;
}

async function applyArithPreset(presetKey) {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  const sample = (lon, lat, label, sign) => {
    const s = sampleVectorFromCube(
      { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube },
      lon,
      lat,
      false
    );
    return s ? { sign, lon, lat, label, vector: s.vector } : null;
  };
  if (presetKey === "inland_water") {
    state.arithPoints = [
      sample(27.35, 58.65, "Lake Peipsi", "pos"),
      sample(26.04, 58.27, "Võrtsjärv", "pos"),
      sample(24.65, 59.62, "Baltic Sea", "neg"),
    ].filter(Boolean);
    state.arithAlpha = 0.85;
  } else if (presetKey === "pure_bog") {
    state.arithPoints = [
      sample(25.12, 58.47, "Soomaa Bog", "pos"),
      sample(26.25, 58.873, "Endla Bog", "pos"),
      sample(27.32, 59.14, "Alutaguse Forest", "neg"),
    ].filter(Boolean);
    state.arithAlpha = 0.7;
  } else if (presetKey === "pure_urban") {
    state.arithPoints = [
      sample(24.7536, 59.437, "Tallinn", "pos"),
      sample(26.729, 58.378, "Tartu", "pos"),
      sample(25.88, 59.54, "Lahemaa Forest", "neg"),
    ].filter(Boolean);
    state.arithAlpha = 0.6;
  }
  el.arithAlpha.value = state.arithAlpha.toFixed(2);
  el.arithAlphaVal.textContent = state.arithAlpha.toFixed(2);
  renderArithChips();
  await recomputeArithmeticField();
}

async function init() {
  setupTabs();
  setupTableSortingAndFilter();

  const map = new maplibregl.Map({
    container: "map",
    style: BASEMAPS[state.theme],
    center: [25.05, 58.65],
    zoom: 6.8,
    minZoom: 5,
    maxZoom: 16,
    attributionControl: true,
  });
  state.map = map;

  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new maplibregl.ScaleControl({ maxWidth: 120, unit: "metric" }), "bottom-left");

  map.on("style.load", () => {
    attachMapLayers();
    syncLayerVisibilityAndOpacity();
  });

  map.on("click", (ev) => {
    const lmHits = map.getLayer("landmark-samples-circle")
      ? map.queryRenderedFeatures(ev.point, { layers: ["landmark-samples-circle"] })
      : [];
    const baseFeatures = map
      .queryRenderedFeatures(ev.point)
      .filter((f) => !["landmark-samples-circle", "estonia-aoi-line"].includes(f.layer?.id));
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));

    // Shift+Click in Single-Year mode auto-promotes to Few-Shot multi-reference!
    if (state.opMode === "single" && ev.originalEvent?.shiftKey && state.fewShotMode !== "multi") {
      state.fewShotMode = "multi";
      if (state.query && state.query.vector && state.fewShotPoints.length === 0) {
        const top = decodeVectorPrototypes(state.query.vector)[0];
        state.fewShotPoints.push({
          uid: ++state.fewShotSeq,
          lon: state.query.lon,
          lat: state.query.lat,
          label: state.query.label,
          decodedClass: top ? top.land_cover_class : "unknown",
          decodedName: top ? top.name : state.query.label,
          clcHint: top ? top.clc_hint : "",
          vector: state.query.vector,
          norm: state.query.norm || 1.0,
          included: true,
        });
      }
      syncFewShotUI();
    }

    if (lmHits.length > 0) {
      const p = lmHits[0].properties;
      const [lon, lat] = lmHits[0].geometry.coordinates;
      runQueryAt(lon, lat, `${p.name} (${p.land_cover_class})`, baseFeatures);
    } else {
      runQueryAt(ev.lngLat.lng, ev.lngLat.lat, "Clicked Location", baseFeatures);
    }
  });

  map.on("mousemove", handleMouseMove);
  map.on("zoomend", updateHiresButtonState);

  // Wire controls
  el.btnResetCanonical.addEventListener("click", resetToCanonical);
  el.btnTheme.addEventListener("click", () => setTheme(state.theme === "dark" ? "light" : "dark"));
  el.basemapSwitch.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".seg-btn");
    if (btn) setTheme(btn.dataset.theme);
  });

  el.opSelect.addEventListener("change", async () => {
    state.opMode = el.opSelect.value;
    if (state.opMode !== "single") clearFewShotMarkers();
    syncOpModeUI();
    configureSliderRangeForMetric(activeMetricKey(), true);
    if (state.opMode === "diff") await recomputeDiffField();
    else if (state.opMode === "anomaly") await runAnomalyMode();
    else if (state.opMode === "cluster") await runClusterMode();
    else if (state.opMode === "trajectory") await runTrajectoryMode();
    else if (state.opMode === "central") await runCentralMode();
    else if (state.opMode === "arithmetic") {
      if (!state.arithPoints.length) await applyArithPreset("inland_water");
      else await recomputeArithmeticField();
    } else if (state.opMode === "single" && state.fewShotMode === "multi") {
      await recomputeFewShotField(false);
    } else if (state.query) {
      await runQueryAt(state.query.lon, state.query.lat, state.query.label, state.query.mapFeatures);
    }
    updateHiresButtonState();
    updateExploratoryState();
  });

  el.yearSelect.addEventListener("change", async () => {
    state.year = parseInt(el.yearSelect.value, 10);
    updateHiresButtonState();
    if (state.opMode === "anomaly") await runAnomalyMode();
    else if (state.opMode === "cluster") await runClusterMode();
    else if (state.opMode === "central") await runCentralMode();
    else if (state.opMode === "arithmetic") await recomputeArithmeticField();
    else if (state.opMode === "single" && state.fewShotMode === "multi") await recomputeFewShotField(true);
    else if (state.query) await runQueryAt(state.query.lon, state.query.lat, state.query.label, state.query.mapFeatures);
    updateExploratoryState();
  });

  el.yearASelect.addEventListener("change", async () => {
    state.yearA = parseInt(el.yearASelect.value, 10);
    if (state.opMode === "diff") await recomputeDiffField();
  });
  el.yearBSelect.addEventListener("change", async () => {
    state.yearB = parseInt(el.yearBSelect.value, 10);
    if (state.opMode === "diff") await recomputeDiffField();
  });
  el.diffSubmode.addEventListener("change", async () => {
    state.diffSubmode = el.diffSubmode.value;
    configureSliderRangeForMetric(state.diffSubmode, true);
    if (state.opMode === "diff") await recomputeDiffField();
  });

  el.metricSelect.addEventListener("change", async () => {
    state.metric = el.metricSelect.value;
    configureSliderRangeForMetric(state.metric, true);
    if (state.opMode === "single" && state.fewShotMode === "multi") {
      await recomputeFewShotField(false);
    } else if ((state.opMode === "single" || state.opMode === "analog") && state.query) {
      await runQueryAt(state.query.lon, state.query.lat, state.query.label, state.query.mapFeatures);
    }
    updateExploratoryState();
  });

  // Few-Shot multi-reference wiring
  el.fewshotModeGroup.addEventListener("click", async (ev) => {
    const btn = ev.target.closest(".seg-btn");
    if (!btn || btn.dataset.fs === state.fewShotMode) return;
    state.fewShotMode = btn.dataset.fs;
    if (state.fewShotMode === "multi" && state.fewShotPoints.length === 0 && state.query?.vector) {
      const top = decodeVectorPrototypes(state.query.vector)[0];
      state.fewShotPoints.push({
        uid: ++state.fewShotSeq,
        lon: state.query.lon,
        lat: state.query.lat,
        label: state.query.label,
        decodedClass: top ? top.land_cover_class : "unknown",
        decodedName: top ? top.name : state.query.label,
        clcHint: top ? top.clc_hint : "",
        vector: state.query.vector,
        norm: state.query.norm || 1.0,
        included: true,
      });
    }
    syncFewShotUI();
    if (state.fewShotMode === "multi") await recomputeFewShotField(false);
    else if (state.query) await runQueryAt(state.query.lon, state.query.lat, state.query.label);
    updateExploratoryState();
  });

  el.fewshotAgg.addEventListener("change", async () => {
    state.fewShotAgg = el.fewshotAgg.value;
    if (state.opMode === "single" && state.fewShotMode === "multi") await recomputeFewShotField(false);
  });

  el.fewshotControls.addEventListener("click", async (ev) => {
    const presetBtn = ev.target.closest("[data-fs-preset]");
    if (presetBtn) await applyFewShotPreset(presetBtn.dataset.fsPreset);
  });

  el.btnFsDropOutliers.addEventListener("click", async () => {
    const analysis = analyzeFewShotCoherence();
    let dropped = 0;
    state.fewShotPoints.forEach((pt, i) => {
      if (pt.included && analysis.looScores[i].isOutlier) {
        pt.included = false;
        dropped++;
      }
    });
    if (dropped === 0) {
      setStatus("ready", "No outliers detected — all active shots are coherent.");
    } else {
      await recomputeFewShotField(false);
      setStatus("ready", `Excluded ${dropped} outlier${dropped > 1 ? "s" : ""} and updated heatmap.`);
    }
  });

  el.btnFsClear.addEventListener("click", () => {
    state.fewShotPoints = [];
    clearFewShotMarkers();
    renderFewShotTableAndMarkers(analyzeFewShotCoherence());
    state.simGrid = null;
    state.simDataUrl = EMPTY_PNG;
    syncLayerVisibilityAndOpacity();
    setStatus("ready", "Few-shot list cleared — click map to add biotope reference points.");
  });

  el.fewshotTbody.addEventListener("change", async (ev) => {
    const chk = ev.target.closest("input[data-fs-toggle]");
    if (!chk) return;
    const uid = parseInt(chk.dataset.fsToggle, 10);
    const pt = state.fewShotPoints.find((p) => p.uid === uid);
    if (pt) {
      pt.included = chk.checked;
      await recomputeFewShotField(false);
    }
  });

  el.fewshotTbody.addEventListener("click", async (ev) => {
    const del = ev.target.closest("button[data-fs-del]");
    if (del) {
      const uid = parseInt(del.dataset.fsDel, 10);
      state.fewShotPoints = state.fewShotPoints.filter((p) => p.uid !== uid);
      await recomputeFewShotField(false);
      return;
    }
    const fly = ev.target.closest("[data-fs-fly]");
    if (fly) {
      const uid = parseInt(fly.dataset.fsFly, 10);
      const pt = state.fewShotPoints.find((p) => p.uid === uid);
      if (pt && state.map) {
        state.map.flyTo({ center: [pt.lon, pt.lat], zoom: Math.max(state.map.getZoom(), 9.5), duration: 600 });
      }
    }
  });

  // Vector arithmetic wiring
  el.arithSignGroup.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".seg-btn");
    if (!btn) return;
    state.arithSign = btn.dataset.sign;
    el.arithSignGroup.querySelectorAll(".seg-btn").forEach((b) => {
      const a = b === btn;
      b.classList.toggle("active", a);
      b.setAttribute("aria-pressed", a ? "true" : "false");
    });
  });
  el.arithAlpha.addEventListener("input", async () => {
    state.arithAlpha = parseFloat(el.arithAlpha.value);
    el.arithAlphaVal.textContent = state.arithAlpha.toFixed(2);
    if (state.opMode === "arithmetic") await recomputeArithmeticField();
  });
  el.arithControls.addEventListener("click", async (ev) => {
    const presetBtn = ev.target.closest("[data-arith-preset]");
    if (presetBtn) await applyArithPreset(presetBtn.dataset.arithPreset);
    const delBtn = ev.target.closest("button[data-idx]");
    if (delBtn) {
      state.arithPoints.splice(parseInt(delBtn.dataset.idx, 10), 1);
      renderArithChips();
      await recomputeArithmeticField();
    }
  });
  el.btnArithClear.addEventListener("click", () => {
    state.arithPoints = [];
    renderArithChips();
    setStatus("ready", "Cleared vector arithmetic points — click map to add + examples");
  });

  // Anomaly wiring
  el.anomalySubmode.addEventListener("change", async () => {
    state.anomalySubmode = el.anomalySubmode.value;
    configureSliderRangeForMetric(state.anomalySubmode, true);
    if (state.opMode === "anomaly") await runAnomalyMode();
  });

  // K-Means wiring
  el.kmeansK.addEventListener("input", () => {
    state.kmeansK = parseInt(el.kmeansK.value, 10);
    el.kmeansKVal.textContent = String(state.kmeansK);
  });
  el.btnRunKmeans.addEventListener("click", runClusterMode);
  el.btnKmeansAll.addEventListener("click", () => {
    state.clusterIsolate = -1;
    el.clusterLegend.querySelectorAll(".cluster-item").forEach((b) => b.classList.remove("active"));
    el.btnKmeansAll.classList.add("hidden");
    recolorizeField();
  });

  // Trajectory wiring
  el.trajSubmode.addEventListener("change", async () => {
    state.trajSubmode = el.trajSubmode.value;
    configureSliderRangeForMetric(state.trajSubmode, true);
    if (state.opMode === "trajectory") await runTrajectoryMode();
  });

  // Distant analog wiring
  el.analogRadius.addEventListener("input", async () => {
    state.analogRadiusKm = parseInt(el.analogRadius.value, 10);
    el.analogRadiusVal.textContent = `${state.analogRadiusKm} km`;
    if (state.opMode === "analog" && state.query) {
      await runQueryAt(state.query.lon, state.query.lat, state.query.label, state.query.mapFeatures);
    }
  });

  // Global mean / mode wiring
  el.centralSubmode.addEventListener("change", async () => {
    state.centralSubmode = el.centralSubmode.value;
    configureSliderRangeForMetric(state.centralSubmode, true);
    if (state.opMode === "central") await runCentralMode();
  });
  el.btnFlyMedoid.addEventListener("click", () => {
    if (!state.centralMedoid || !state.map) return;
    state.map.flyTo({ center: [state.centralMedoid.lon, state.centralMedoid.lat], zoom: 10.5, duration: 700 });
  });

  el.presetGrid.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".preset-btn");
    if (!btn) return;
    document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    runQueryAt(parseFloat(btn.dataset.lon), parseFloat(btn.dataset.lat), btn.dataset.label);
  });

  el.btnClear.addEventListener("click", clearSelection);
  el.layerMode.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".seg-btn");
    if (btn) setOverlayMode(btn.dataset.mode);
  });
  el.paletteSelect.addEventListener("change", () => {
    state.palette = el.paletteSelect.value;
    state.colorLUT = buildColorLUT(state.palette);
    recolorizeField();
  });
  el.cutoffSlider.addEventListener("input", () => {
    state.cutoff = parseFloat(el.cutoffSlider.value);
    el.cutoffVal.textContent = state.cutoff.toFixed(2);
    recolorizeField();
    updateExploratoryState();
  });
  el.opacitySlider.addEventListener("input", () => {
    state.opacity = parseFloat(el.opacitySlider.value);
    el.opacityVal.textContent = `${Math.round(state.opacity * 100)}%`;
    syncLayerVisibilityAndOpacity();
  });
  el.chkPatch.addEventListener("change", () => {
    state.patchAvg = el.chkPatch.checked;
    if (state.opMode === "single" && state.fewShotMode === "multi") recomputeFewShotField(true);
    else if (state.query) runQueryAt(state.query.lon, state.query.lat, state.query.label, state.query.mapFeatures);
    updateExploratoryState();
  });
  el.chkGroupAnalysis.addEventListener("change", () => {
    state.groupAnalysis = el.chkGroupAnalysis.checked;
    syncLayerVisibilityAndOpacity();
  });
  el.chkGroupContext.addEventListener("change", () => {
    state.groupContext = el.chkGroupContext.checked;
    syncLayerVisibilityAndOpacity();
  });
  el.btnHires.addEventListener("click", fetchHighResViewport);
  el.btnHiresClear.addEventListener("click", clearHiresViewport);

  // Floating visual analog photo card controls (minimize / expand + top-3 switcher)
  const togglePhotoMin = () => {
    state.photoMinimized = !state.photoMinimized;
    try {
      localStorage.setItem("oms_photo_min", state.photoMinimized ? "1" : "0");
    } catch {
      // Ignore storage restrictions
    }
    renderActivePhotoMatch();
  };
  try {
    const savedMin = localStorage.getItem("oms_photo_min");
    if (savedMin === "1") state.photoMinimized = true;
    else if (savedMin === "0") state.photoMinimized = false;
  } catch {
    // Ignore storage restrictions
  }
  if (el.btnPhotoMin) el.btnPhotoMin.addEventListener("click", togglePhotoMin);
  if (el.btnPhotoExpand) el.btnPhotoExpand.addEventListener("click", togglePhotoMin);
  if (el.photoRankPills) {
    el.photoRankPills.addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-photo-idx]");
      if (!btn) return;
      state.photoActiveIdx = parseInt(btn.dataset.photoIdx, 10) || 0;
      renderActivePhotoMatch();
    });
  }
  if (el.btnPhotoPrev) el.btnPhotoPrev.addEventListener("click", () => stepPhotoSlide(-1));
  if (el.btnPhotoNext) el.btnPhotoNext.addEventListener("click", () => stepPhotoSlide(1));
  if (el.photoDots) {
    el.photoDots.addEventListener("click", (ev) => {
      const dot = ev.target.closest("[data-slide-idx]");
      if (!dot || !state.photoTopMatches.length) return;
      const match = state.photoTopMatches[Math.min(state.photoActiveIdx, state.photoTopMatches.length - 1)];
      state.photoSlideById[match.id] = parseInt(dot.dataset.slideIdx, 10) || 0;
      renderActivePhotoMatch();
    });
  }

  // Bootstrap embedded metadata & load 2025 cube over HTTP
  try {
    const bootEl = document.getElementById("oms-bootstrap");
    const boot = bootEl && bootEl.textContent ? JSON.parse(bootEl.textContent) : null;
    const isFileProtocol = window.location.protocol === "file:";

    if (!isFileProtocol) {
      fetch("web/prototype-photos.json")
        .then((r) => (r.ok ? r.json() : null))
        .then((photos) => {
          if (!photos) return;
          state.prototypePhotos = photos;
          renderActivePhotoMatch();
        })
        .catch(() => {});
    }

    if (boot && boot.meta) {
      state.meta = boot.meta;
      state.pcaDataUri = boot.pca_data_uri || null;
      state.aoiGeojson = boot.aoi || null;
      state.landmarksGeojson = boot.landmarks || null;
      state.prototypes = boot.prototypes || [];
    }

    if (state.meta) {
      el.metaGridInfo.innerHTML = `<strong>Grid:</strong> ${state.meta.width}&times;${state.meta.height} &times; 64D (~${Math.round(
        state.meta.ground_resolution_m
      )} m, EPSG:3857, 2018/2021/2025, n=${state.prototypes.length} prototypes)`;
    }

    if (!isFileProtocol && state.meta) {
      await ensureYearLoaded(CANONICAL.year);
    }

    const onReady = () => {
      if (isFileProtocol && !state.cubesByYear[CANONICAL.year]) state.mode = "pca";
      attachMapLayers();
      if (state.meta) {
        map.fitBounds(
          [
            [state.meta.bbox_4326[0], state.meta.bbox_4326[1]],
            [state.meta.bbox_4326[2], state.meta.bbox_4326[3]],
          ],
          { padding: 24, duration: 0 }
        );
      }
      updateHiresButtonState();

      if (state.cubesByYear[CANONICAL.year]) {
        setStatus("ready", `Ready — 8 operations & ${state.prototypes.length} prototypes loaded!`);
        const seaBtn = el.presetGrid.querySelector('[data-label="Gulf of Finland"]');
        if (seaBtn) seaBtn.classList.add("active");
        runQueryAt(CANONICAL.queryLon, CANONICAL.queryLat, CANONICAL.queryLabel);
      } else {
        setOverlayMode("pca");
        updateLegend();
        setStatus("ready", "Static preview (serve via GitHub Pages or any static HTTP server for interactive 64-D operations)");
      }
    };

    if (map.isStyleLoaded()) onReady();
    else map.once("load", onReady);
  } catch (err) {
    console.error(err);
    setStatus("error", `Load error: ${err.message}`);
  }
}

init();
