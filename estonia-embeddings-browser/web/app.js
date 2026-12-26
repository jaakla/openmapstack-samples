/* Estonia Satellite Embeddings Browser — OpenMapStack v1 / openmapstack-views/0.1
 * Two embedding models on one EPSG:3857 grid: AlphaEarth Foundations V1 (64-D) and TESSERA v1.1 (128-D).
 * The model selector drives every operation. Vectors of the two models are never mixed in one
 * computation: compare mode computes each heatmap in its own embedding space and only compares
 * the resulting scores by percentile rank.
 * 8 Interactive Operations over Multi-Year (2018/2021/2025) embeddings:
 *   1. Single-Year Similarity (Cosine, Angular, L2-based, Manhattan L1, Gaussian RBF) + Few-Shot Multi-Reference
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

// Vector metrics, percentile ranks and diagnostics (web/metrics.js, loaded before this file)
const Metrics = window.EmbeddingMetrics;
const { percentileRanks } = Metrics;

const METRIC_INFO = {
  cosine: { label: "Cosine Similarity", short: "cos", min: -1, max: 1, defaultCutoff: 0.6 },
  angular: { label: "Angular Similarity (1−θ/π)", short: "ang", min: 0, max: 1, defaultCutoff: 0.7 },
  euclidean: { label: "L2-Based Similarity (1−L2/2)", short: "1−L2/2", min: 0, max: 1, defaultCutoff: 0.55 },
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

// Per-model metric ranges and default cutoffs. AlphaEarth keeps METRIC_INFO unchanged; TESSERA
// applies the pipeline's rank-matched overrides (same share of cells above the default cutoff).
function metricInfo(key, modelId) {
  const base = METRIC_INFO[key] || METRIC_INFO.cosine;
  const mid = modelId || state.model;
  if (mid === "aef") return base;
  const p = MODELS[mid].params;
  if (!p) return base;
  const info = { ...base, ...((p.metric_overrides || {})[key] || {}) };
  if (key === "rbf") info.label = `Gaussian RBF (σ=${p.rbfSigma.toFixed(2)})`;
  return info;
}

function modelParams(modelId) {
  return MODELS[modelId || state.model].params || AEF_PARAMS;
}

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

// TESSERA cubes store unit vectors requantised as round(127 * u); -128 = nodata
const LINEAR_LUT = new Float32Array(256);
for (let i = 0; i < 256; i++) {
  const v = i - 128;
  LINEAR_LUT[i] = v === -128 ? 0 : v / 127;
}

// AlphaEarth thresholds of the original browser. TESSERA uses its own values: rank-matched
// through the pipeline's per-model quantile tables (data/derived/estonia_tessera_*.json).
const AEF_PARAMS = {
  rbfSigma: 0.35,
  seaLandCos: 0.75, // land-only mean/mode: cos(v, sea prototype) below this is "land"
  analogMinCos: 0.6, // distant analog candidates
  stableChange: 0.08, // change magnitude below this is "stable"; change-direction needs |Δv| >= this
  coherenceTight: 0.84,
  coherenceModerate: 0.7,
  looFloor: 0.55,
  looCeil: 0.78,
  looAbs: 0.65,
  looExcluded: 0.72,
};

const MODELS = {
  aef: {
    id: "aef",
    label: "AlphaEarth",
    long: "AlphaEarth Foundations V1",
    credit: "Google & Google DeepMind, CC-BY 4.0",
    dims: 64,
    lut: DEQUANT_LUT,
    years: [2018, 2021, 2025],
    cubeFile: (y) => `data/derived/estonia_aef_${y}.bin.gz`,
    sizeHint: "~20 MB",
    params: AEF_PARAMS,
    calib: null,
    prototypes: [],
    ready: true,
  },
  tessera: {
    id: "tessera",
    label: "TESSERA",
    long: "TESSERA v1.1",
    credit: "Feng et al. 2025, arXiv:2506.20380, CC0",
    dims: 128,
    lut: LINEAR_LUT,
    years: [],
    cubeFile: (y) => `data/derived/estonia_tessera_${y}.bin.gz`,
    metaFile: (y) => `data/derived/estonia_tessera_${y}.json`,
    sizeHint: "",
    params: null,
    calib: null,
    prototypes: null,
    meta: null,
    ready: false,
  },
};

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

// Inverse of lonLatToUtm (WGS84, northern hemisphere; Snyder 1987 series), returns [lon, lat]
function utmToLonLat(x, y, zone) {
  const a = 6378137.0;
  const f = 1 / 298.257223563;
  const k0 = 0.9996;
  const e2 = f * (2 - f);
  const ep2 = e2 / (1 - e2);
  const e1 = (1 - Math.sqrt(1 - e2)) / (1 + Math.sqrt(1 - e2));
  const lon0 = (((zone - 1) * 6 - 180 + 3) * Math.PI) / 180;
  const M = y / k0;
  const mu = M / (a * (1 - e2 / 4 - (3 * e2 * e2) / 64 - (5 * e2 * e2 * e2) / 256));
  const phi1 =
    mu +
    ((3 * e1) / 2 - (27 * e1 ** 3) / 32) * Math.sin(2 * mu) +
    ((21 * e1 * e1) / 16 - (55 * e1 ** 4) / 32) * Math.sin(4 * mu) +
    ((151 * e1 ** 3) / 96) * Math.sin(6 * mu) +
    ((1097 * e1 ** 4) / 512) * Math.sin(8 * mu);
  const sin1 = Math.sin(phi1);
  const cos1 = Math.cos(phi1);
  const tan1 = Math.tan(phi1);
  const N1 = a / Math.sqrt(1 - e2 * sin1 * sin1);
  const T1 = tan1 * tan1;
  const C1 = ep2 * cos1 * cos1;
  const R1 = (a * (1 - e2)) / Math.pow(1 - e2 * sin1 * sin1, 1.5);
  const D = (x - 500000.0) / (N1 * k0);
  const lat =
    phi1 -
    ((N1 * tan1) / R1) *
      ((D * D) / 2 -
        ((5 + 3 * T1 + 10 * C1 - 4 * C1 * C1 - 9 * ep2) * D ** 4) / 24 +
        ((61 + 90 * T1 + 298 * C1 + 45 * T1 * T1 - 252 * ep2 - 3 * C1 * C1) * D ** 6) / 720);
  const lon =
    lon0 +
    (D - ((1 + 2 * T1 + C1) * D ** 3) / 6 + ((5 - 2 * C1 + 28 * T1 - 3 * C1 * C1 + 8 * ep2 + 24 * T1 * T1) * D ** 5) / 120) /
      cos1;
  return [(lon * 180) / Math.PI, (lat * 180) / Math.PI];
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
  model: "aef", // "aef" | "tessera": drives every operation
  cubes: { aef: {}, tessera: {} }, // model -> year -> { data: Int8Array (HWC), dims, lut, model, year }
  cubePromises: {},
  compare: false, // split view: selected model (left/top) + the other model (right/bottom)
  compareView: "heatmap", // "heatmap" | "agreement"
  cmp: { map: null, marker: null, simGrid: null, dataUrl: EMPTY_PNG, cutoff: null, share: null, rankDiff: null, syncing: false, model: null },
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
  cmpCanvas: document.createElement("canvas"),
  sortCol: "sim_to_sea",
  sortAsc: false,
  describeSeq: 0,

  inspector: null, // { field, sorted }: the map scores sorted once per query, for percentiles
  hoverCell: null, // last hovered grid cell of the current field
  metricVectors: "raw", // advanced panel: "raw" | "unit"
  metricPanelKey: null, // the query the panel shows (or is computing)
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
  modelSwitch: document.getElementById("model-switch"),
  modelNote: document.getElementById("model-note"),
  subtitleModel: document.getElementById("subtitle-model"),
  chkCompare: document.getElementById("chk-compare"),
  compareControls: document.getElementById("compare-controls"),
  compareView: document.getElementById("compare-view"),
  mapWrap: document.getElementById("map-wrap"),
  mainTitle: document.getElementById("main-pane-title"),
  inspector: document.getElementById("inspector"),
  inspFacts: document.getElementById("insp-facts"),
  inspQuery: document.getElementById("insp-query"),
  inspHover: document.getElementById("insp-hover"),
  inspCutoff: document.getElementById("insp-cutoff"),
  inspNote: document.getElementById("insp-note"),
  metricPanel: document.getElementById("metric-panel"),
  metricPanelStatus: document.getElementById("metric-panel-status"),
  metricPanelResults: document.getElementById("metric-panel-results"),
  metricVectors: document.getElementById("metric-vectors"),
  overlapTbody: document.getElementById("overlap-tbody"),
  overlapNote: document.getElementById("overlap-note"),
  normCanvas: document.getElementById("norm-canvas"),
  normText: document.getElementById("norm-text"),
  pairCanvas: document.getElementById("pair-canvas"),
  pairText: document.getElementById("pair-text"),
  cmpPane: document.getElementById("compare-pane"),
  cmpTitle: document.getElementById("compare-pane-title"),
  cmpLegend: document.getElementById("compare-legend"),
  cmpLegendHeading: document.getElementById("compare-legend-heading"),
  cmpLegendBar: document.getElementById("compare-legend-bar"),
  cmpLegendMin: document.getElementById("compare-legend-min"),
  cmpLegendMid: document.getElementById("compare-legend-mid"),
  cmpLegendMax: document.getElementById("compare-legend-max"),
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
    state.model === "aef" &&
    !state.compare &&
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
  const info = metricInfo(metricKey);
  state.simMin = info.min;
  state.simMax = info.max;
  el.cutoffSlider.min = String(info.min);
  el.cutoffSlider.max = String(Math.max(info.min + 0.02, info.max - 0.02));
  if (resetValue) state.cutoff = info.defaultCutoff;
  else state.cutoff = Math.min(info.max - 0.02, Math.max(info.min, state.cutoff));
  el.cutoffSlider.value = state.cutoff.toFixed(2);
  el.cutoffVal.textContent = state.cutoff.toFixed(2);
  const fmt = (v) => (Number.isInteger(v) ? String(v) : v.toFixed(2));
  el.histRange.textContent = `[${fmt(info.min)} … ${info.max > 0 ? "+" : ""}${fmt(info.max)}]`;
}

function modelYears(modelId) {
  return MODELS[modelId || state.model].years;
}

function hasYear(year, modelId) {
  return modelYears(modelId).includes(year);
}

// Lazily load a model's sidecar (prototype bank, rank-matched parameters, store identity).
async function ensureModelReady(modelId) {
  const m = MODELS[modelId];
  if (m.ready) return m;
  if (!m.readyPromise) {
    m.readyPromise = (async () => {
      const metaYear = m.years.includes(CANONICAL.year) ? CANONICAL.year : m.years[m.years.length - 1];
      const resp = await fetch(m.metaFile(metaYear));
      if (!resp.ok) throw new Error(`Failed to load ${m.label} metadata (${resp.status})`);
      const meta = await resp.json();
      m.meta = meta;
      m.prototypes = meta.prototypes || [];
      m.params = { ...AEF_PARAMS, ...(meta.ui_params || {}) };
      m.calib = meta.rank_calibration || null;
      m.ready = true;
      return m;
    })().catch((err) => {
      m.readyPromise = null;
      throw err;
    });
  }
  return m.readyPromise;
}

// Stream a band-major CHW (D, H*W) int8 cube straight into a pixel-major HWC (H*W, D) array for fast
// similarity inner loops. Decompressing chunk by chunk avoids holding the gzip bytes and a full CHW
// copy next to the HWC cube (keeps the tab small with both 2025 cubes loaded).
async function fetchCubeHwc(url, bands, hw, label) {
  const resp = await fetch(url);
  if (!resp.ok || !resp.body) throw new Error(`Failed to load ${label} cube (${resp.status})`);
  const reader = resp.body.getReader();
  const first = await reader.read();
  const head = first.value || new Uint8Array(0);
  // gzip magic (0x1f 0x8b): raw .bin.gz from GitHub Pages / http.server; otherwise a CDN already decoded it
  const isGzip = head.length >= 2 && head[0] === 0x1f && head[1] === 0x8b;
  let source = new ReadableStream({
    start(controller) {
      if (head.length) controller.enqueue(head);
      if (first.done) controller.close();
    },
    async pull(controller) {
      const { value, done } = await reader.read();
      if (done) controller.close();
      else controller.enqueue(value);
    },
    cancel(reason) {
      reader.cancel(reason);
    },
  });
  if (isGzip) {
    if (typeof DecompressionStream !== "function") throw new Error("Browser does not support native gzip DecompressionStream");
    source = source.pipeThrough(new DecompressionStream("gzip"));
  }
  const hwc = new Int8Array(hw * bands);
  const total = hw * bands;
  let pos = 0;
  let band = 0;
  let pix = 0;
  const sr = source.getReader();
  for (;;) {
    const { value, done } = await sr.read();
    if (done) break;
    if (pos + value.length > total) throw new Error(`${label} cube is larger than expected`);
    const bytes = new Int8Array(value.buffer, value.byteOffset, value.byteLength);
    for (let k = 0; k < bytes.length; k++) {
      hwc[pix * bands + band] = bytes[k];
      if (++pix === hw) {
        pix = 0;
        band++;
      }
    }
    pos += bytes.length;
  }
  if (pos !== total) throw new Error(`${label} cube has unexpected size ${pos}`);
  return hwc;
}

// Returns a cube object { data, dims, lut, model, year } or null when the model has no such year.
async function ensureYearLoaded(year, modelId) {
  const mid = modelId || state.model;
  const m = MODELS[mid];
  if (state.cubes[mid][year]) return state.cubes[mid][year];
  if (window.location.protocol === "file:") return null;
  if (!m.years.includes(year)) return null;
  await ensureModelReady(mid);
  const key = `${mid}:${year}`;
  if (!state.cubePromises[key]) {
    state.cubePromises[key] = (async () => {
      setStatus("loading", `Loading ${year} ${m.label} ${m.dims}-D Estonia cube (${m.sizeHint || "gzip"})…`);
      const hw = state.meta.width * state.meta.height;
      const data = await fetchCubeHwc(m.cubeFile(year), m.dims, hw, `${m.label} ${year}`);
      const cube = { data, dims: m.dims, lut: m.lut, model: mid, year };
      state.cubes[mid][year] = cube;
      return cube;
    })().finally(() => {
      delete state.cubePromises[key];
    });
  }
  return state.cubePromises[key];
}

function gridOf(cube) {
  return { width: state.meta.width, height: state.meta.height, bbox_3857: state.meta.bbox_3857, cube };
}

function modelPrototypes(modelId) {
  return MODELS[modelId || state.model].prototypes || [];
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
  syncScoreDetails();
}

async function resetToCanonical() {
  if (state.compare) setCompare(false);
  if (state.model !== "aef") {
    state.model = "aef";
    if (state.hires && state.hires.model !== "aef") clearHiresViewport();
    syncModelUI();
  }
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
  setOverlayMode(isFile && !state.cubes.aef[CANONICAL.year] ? "pca" : CANONICAL.mode);

  if (state.cubes.aef[CANONICAL.year]) {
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

// Locate (row, col) of lon/lat in a grid object: the EPSG:3857 country grid / AlphaEarth hi-res
// viewport (bbox_3857), or a native UTM window of TESSERA (kind "utm": x0/y0 = top-left, 10 m pixels).
function gridCellOf(gridObj, lon, lat) {
  if (gridObj.kind === "utm") {
    const [ux, uy] = lonLatToUtm(lon, lat, gridObj.zone);
    const col = Math.floor((ux - gridObj.x0) / gridObj.pixel);
    const row = Math.floor((gridObj.y0 - uy) / gridObj.pixel);
    if (col < 0 || row < 0 || col >= gridObj.width || row >= gridObj.height) return null;
    return [row, col];
  }
  const [xMin, yMin, xMax, yMax] = gridObj.bbox_3857;
  const [x, y] = lonLatToMercator(lon, lat);
  if (x < xMin || x > xMax || y < yMin || y > yMax) return null;
  const col = Math.min(gridObj.width - 1, Math.max(0, Math.floor(((x - xMin) / (xMax - xMin)) * gridObj.width)));
  const row = Math.min(gridObj.height - 1, Math.max(0, Math.floor(((yMax - y) / (yMax - yMin)) * gridObj.height)));
  return [row, col];
}

function sampleVectorFromCube(gridObj, lon, lat, patchAvg) {
  const rc = gridCellOf(gridObj, lon, lat);
  if (!rc) return null;
  const [row, col] = rc;
  const { data, dims: D, lut } = gridObj.cube;

  const vec = new Float32Array(D);
  const radius = patchAvg ? 1 : 0;
  let count = 0;

  for (let dr = -radius; dr <= radius; dr++) {
    const r = row + dr;
    if (r < 0 || r >= gridObj.height) continue;
    for (let dc = -radius; dc <= radius; dc++) {
      const c = col + dc;
      if (c < 0 || c >= gridObj.width) continue;
      const offset = (r * gridObj.width + c) * D;
      if (data[offset] === -128) continue;
      for (let b = 0; b < D; b++) vec[b] += lut[data[offset + b] + 128];
      count++;
    }
  }
  if (count === 0) return null;

  let normSq = 0;
  for (let b = 0; b < D; b++) {
    vec[b] /= count;
    normSq += vec[b] * vec[b];
  }
  const norm = Math.sqrt(normSq);
  if (norm < 1e-6) return null;
  const rawVector = vec.slice(); // decoded (3×3 mean) query before it is scaled to unit length
  for (let b = 0; b < D; b++) vec[b] /= norm;
  return { vector: vec, rawVector, norm, row, col, model: gridObj.cube.model };
}

// Fast map scores. Cells are used as stored (length close to 1, see the advanced panel), so "cosine" is a
// dot product with the unit query: an approximation of the exact cosine. "euclidean" is the transform
// 1 − L2/2 with L2 = sqrt(2 − 2·dot), which also assumes unit length.
function computeSingleYearField(cube, numPixels, qVec, metric) {
  const out = new Float32Array(numPixels);
  const { data: cubeData, dims: D, lut } = cube;
  if (qVec.length !== D) throw new Error(`Query vector (${qVec.length}-D) does not belong to this ${D}-D model`);

  if (metric === "manhattan") {
    const l1Max = 2.0 * Math.sqrt(D); // largest L1 distance between two unit vectors in D dims
    for (let p = 0; p < numPixels; p++) {
      const base = p * D;
      if (cubeData[base] === -128) {
        out[p] = NaN;
        continue;
      }
      let l1 = 0.0;
      for (let b = 0; b < D; b += 4) {
        l1 +=
          Math.abs(lut[cubeData[base + b] + 128] - qVec[b]) +
          Math.abs(lut[cubeData[base + b + 1] + 128] - qVec[b + 1]) +
          Math.abs(lut[cubeData[base + b + 2] + 128] - qVec[b + 2]) +
          Math.abs(lut[cubeData[base + b + 3] + 128] - qVec[b + 3]);
      }
      const s = 1.0 - l1 / l1Max;
      out[p] = s < 0 ? 0 : s > 1 ? 1 : s;
    }
    return out;
  }

  const invPi = 1.0 / Math.PI;
  const sigma = modelParams(cube.model).rbfSigma;
  const rbfScale = -1.0 / (2.0 * sigma * sigma);

  for (let p = 0; p < numPixels; p++) {
    const base = p * D;
    if (cubeData[base] === -128) {
      out[p] = NaN;
      continue;
    }
    let dot = 0.0;
    for (let b = 0; b < D; b += 8) {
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

function computeMultiYearField(cubeObjA, cubeObjB, numPixels, diffSubmode, qDeltaUnit, qChangeAmt) {
  if (cubeObjA.model !== cubeObjB.model) throw new Error("Multi-year change needs two years of the same model");
  const out = new Float32Array(numPixels);
  const cubeA = cubeObjA.data;
  const cubeB = cubeObjB.data;
  const { dims: D, lut } = cubeObjA;
  const minMag = modelParams(cubeObjA.model).stableChange;

  if (diffSubmode === "change_dir_sim" && qDeltaUnit) {
    for (let p = 0; p < numPixels; p++) {
      const base = p * D;
      if (cubeA[base] === -128 || cubeB[base] === -128) {
        out[p] = NaN;
        continue;
      }
      let dot = 0.0;
      let normSq = 0.0;
      for (let b = 0; b < D; b += 4) {
        const d0 = lut[cubeB[base + b] + 128] - lut[cubeA[base + b] + 128];
        const d1 = lut[cubeB[base + b + 1] + 128] - lut[cubeA[base + b + 1] + 128];
        const d2 = lut[cubeB[base + b + 2] + 128] - lut[cubeA[base + b + 2] + 128];
        const d3 = lut[cubeB[base + b + 3] + 128] - lut[cubeA[base + b + 3] + 128];
        dot += d0 * qDeltaUnit[b] + d1 * qDeltaUnit[b + 1] + d2 * qDeltaUnit[b + 2] + d3 * qDeltaUnit[b + 3];
        normSq += d0 * d0 + d1 * d1 + d2 * d2 + d3 * d3;
      }
      const mag = Math.sqrt(normSq);
      out[p] = mag < minMag ? 0.0 : Math.max(-1, Math.min(1, dot / mag));
    }
    return out;
  }

  for (let p = 0; p < numPixels; p++) {
    const base = p * D;
    if (cubeA[base] === -128 || cubeB[base] === -128) {
      out[p] = NaN;
      continue;
    }
    let dot = 0.0;
    for (let b = 0; b < D; b += 8) {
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
function computeAnomalyField(cubeObj, width, height, submode) {
  const numPixels = width * height;
  const out = new Float32Array(numPixels);
  const { data: cube, dims: D, lut } = cubeObj;

  if (submode === "global_rarity") {
    const mean = new Float32Array(D);
    let cnt = 0;
    for (let p = 0; p < numPixels; p += 4) {
      const base = p * D;
      if (cube[base] === -128) continue;
      for (let b = 0; b < D; b++) mean[b] += lut[cube[base + b] + 128];
      cnt++;
    }
    let normSq = 0;
    for (let b = 0; b < D; b++) {
      mean[b] /= Math.max(cnt, 1);
      normSq += mean[b] * mean[b];
    }
    const norm = Math.sqrt(normSq) || 1;
    for (let b = 0; b < D; b++) mean[b] /= norm;

    for (let p = 0; p < numPixels; p++) {
      const base = p * D;
      if (cube[base] === -128) {
        out[p] = NaN;
        continue;
      }
      let dot = 0;
      for (let b = 0; b < D; b += 8) {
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
      const base = p * D;
      if (cube[base] === -128) {
        out[p] = NaN; // nodata cell (TESSERA open sea); AlphaEarth has none
        continue;
      }
      if (r === 0 || c === 0 || r === height - 1 || c === width - 1) {
        out[p] = 0;
        continue;
      }
      const bR = (p + 1) * D;
      const bD = (p + width) * D;
      if (cube[bR] === -128 || cube[bD] === -128) {
        out[p] = NaN; // no contrast defined next to nodata (TESSERA open sea)
        continue;
      }
      let dotR = 0;
      let dotD = 0;
      for (let b = 0; b < D; b += 4) {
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
function runSphericalKMeans(cubeObj, numPixels, K) {
  const { data: cube, dims: D, lut } = cubeObj;
  // Deterministic strided training sample (~12,000 pixels) for ~150 ms execution
  const stride = Math.max(1, Math.floor(numPixels / 12000));
  const sampleIdx = [];
  for (let p = 0; p < numPixels; p += stride) {
    if (cube[p * D] !== -128) sampleIdx.push(p);
  }
  const S = sampleIdx.length;
  const sample = new Float32Array(S * D);
  for (let i = 0; i < S; i++) {
    const base = sampleIdx[i] * D;
    const outB = i * D;
    for (let b = 0; b < D; b++) sample[outB + b] = lut[cube[base + b] + 128];
  }

  // Deterministic K-Means++ (farthest-point / greedy spread seeding)
  const centers = new Float32Array(K * D);
  const firstIdx = Math.floor(S * 0.37);
  for (let b = 0; b < D; b++) centers[b] = sample[firstIdx * D + b];

  const bestSim = new Float32Array(S).fill(-2);
  for (let c = 1; c < K; c++) {
    const prevC = (c - 1) * D;
    let worstIdx = 0;
    let worstVal = 2;
    for (let i = 0; i < S; i++) {
      const sb = i * D;
      let dot = 0;
      for (let b = 0; b < D; b += 4) {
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
    const dst = c * D;
    const src = worstIdx * D;
    for (let b = 0; b < D; b++) centers[dst + b] = sample[src + b];
  }

  // 10 Lloyd iterations on sample
  const sLabels = new Int16Array(S);
  const sums = new Float32Array(K * D);
  const counts = new Uint32Array(K);
  for (let it = 0; it < 10; it++) {
    sums.fill(0);
    counts.fill(0);
    for (let i = 0; i < S; i++) {
      const sb = i * D;
      let bestK = 0;
      let bestD = -2;
      for (let c = 0; c < K; c++) {
        const cb = c * D;
        let dot = 0;
        for (let b = 0; b < D; b += 8) {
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
      const ob = bestK * D;
      for (let b = 0; b < D; b++) sums[ob + b] += sample[sb + b];
    }
    for (let c = 0; c < K; c++) {
      if (counts[c] === 0) continue;
      const cb = c * D;
      let nsq = 0;
      for (let b = 0; b < D; b++) nsq += sums[cb + b] * sums[cb + b];
      const invN = 1.0 / (Math.sqrt(nsq) || 1);
      for (let b = 0; b < D; b++) centers[cb + b] = sums[cb + b] * invN;
    }
  }

  // Assign all 550k pixels to nearest centroid
  const fullLabels = new Int16Array(numPixels);
  const fullCounts = new Uint32Array(K);
  let validTot = 0;
  for (let p = 0; p < numPixels; p++) {
    const base = p * D;
    if (cube[base] === -128) {
      fullLabels[p] = -1;
      continue;
    }
    let bestK = 0;
    let bestD = -2;
    for (let c = 0; c < K; c++) {
      const cb = c * D;
      let dot = 0;
      for (let b = 0; b < D; b += 8) {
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
    const vec = centers.subarray(c * D, (c + 1) * D);
    const match = decodeVectorPrototypes(vec, cubeObj.model)[0];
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
function computeTrajectoryField(c18, c21, c25, numPixels, submode) {
  if (c18.model !== c21.model || c21.model !== c25.model) throw new Error("Trajectory needs three years of the same model");
  const out = new Float32Array(numPixels);
  const { dims: D, lut } = c25;
  const cube18 = c18.data;
  const cube21 = c21.data;
  const cube25 = c25.data;
  for (let p = 0; p < numPixels; p++) {
    const base = p * D;
    if (cube18[base] === -128 || cube21[base] === -128 || cube25[base] === -128) {
      out[p] = NaN;
      continue;
    }
    let d12 = 0;
    let d23 = 0;
    let d13 = 0;
    for (let b = 0; b < D; b += 4) {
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
function maskLocalAndFindAnalogs(simGrid, width, height, bbox3857, clickLon, clickLat, radiusKm, minSim = 0.6) {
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
        if (!Number.isNaN(val) && val > minSim && (r % 2 === 0 && c % 2 === 0)) {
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
function computeCentralTendencyVector(cubeObj, width, height, submode) {
  const numPixels = width * height;
  const { data: cube, dims: D, lut, model } = cubeObj;
  const landOnly = submode === "mean_land" || submode === "mode_land";
  const seaLandCos = modelParams(model).seaLandCos;

  // Sea reference vector (Gulf of Finland prototype of the same model) for separating sea vs land
  const seaProto = modelPrototypes(model).find((p) => p.id === "gulf_of_finland")?.vec || null;

  const isIncluded = (base) => {
    if (cube[base] === -128) return false;
    if (!landOnly || !seaProto) return true;
    let d = 0;
    for (let b = 0; b < D; b += 8) {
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
    return d < seaLandCos;
  };

  if (submode === "mean_all" || submode === "mean_land") {
    const mean = new Float32Array(D);
    let cnt = 0;
    for (let p = 0; p < numPixels; p += 2) {
      const base = p * D;
      if (!isIncluded(base)) continue;
      for (let b = 0; b < D; b++) mean[b] += lut[cube[base + b] + 128];
      cnt++;
    }
    let nsq = 0;
    for (let b = 0; b < D; b++) {
      mean[b] /= Math.max(cnt, 1);
      nsq += mean[b] * mean[b];
    }
    const norm = Math.sqrt(nsq) || 1;
    for (let b = 0; b < D; b++) mean[b] /= norm;
    return { vec: mean, countUsed: cnt * 2 };
  }

  // Spherical Mode via von Mises-Fisher kernel density (kappa = 25) on deterministic sample
  const refStride = Math.max(1, Math.floor(numPixels / 4500));
  const refs = [];
  for (let p = 0; p < numPixels; p += refStride) {
    const base = p * D;
    if (!isIncluded(base)) continue;
    const v = new Float32Array(D);
    for (let b = 0; b < D; b++) v[b] = lut[cube[base + b] + 128];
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
      for (let b = 0; b < D; b += 8) {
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
  return { vec: refs[bestIdx] || new Float32Array(D), countUsed: refs.length };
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
  const info = metricInfo(state.centralSubmode);
  const mLabel = MODELS[cube.model].label;
  el.queryEmpty.classList.add("hidden");
  el.queryInfo.classList.remove("hidden");
  el.queryLabel.textContent = `${info.label} (${mLabel} ${state.year})`;
  el.queryCoords.textContent = `Closest real pixel (medoid): ${mLat.toFixed(4)}°N, ${mLon.toFixed(4)}°E (cos=${bestSim.toFixed(3)})`;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;

  drawVectorBars(vec, 1.0, `${info.label} ${cube.dims}-D ${mLabel} Vector (${state.year})`);
  updateVerbalBox(vec, null, null, mLon, mLat, null);

  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `${info.label} · ${mLabel} (${state.year}, ${Math.round(dtMs)} ms)`);
}

// Decode a vector against the prototype bank of ITS OWN model (never across models).
function decodeVectorPrototypes(vec, modelId) {
  const mid = modelId || state.model;
  const bank = modelPrototypes(mid);
  if (!bank.length || !vec) return [];
  const D = MODELS[mid].dims;
  if (vec.length !== D) return [];
  const scored = bank.map((p) => {
    let dot = 0;
    for (let i = 0; i < D; i++) dot += vec[i] * p.vec[i];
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
    const m = MODELS[state.model];
    if (top3.length > 0) {
      const best = top3[0];
      el.verbalHeadline.textContent = `${best.name}: ${best.description} (${best.clc_hint})`;
      el.verbalPrototypes.textContent =
        `Top ${m.label} prototypes (n=${modelPrototypes().length}): ` +
        top3.map((p) => `${p.name} (${p.sim.toFixed(2)})`).join(" · ");
    } else {
      el.verbalHeadline.textContent = `${m.dims}-D ${m.label} embedding sampled`;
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
  const D = vec.length;
  el.vecTitle.textContent = title || `${D}-D ${MODELS[state.model].label} Embedding Vector`;

  const midY = H / 2;
  ctx.strokeStyle = "rgba(148, 163, 184, 0.25)";
  ctx.beginPath();
  ctx.moveTo(0, midY);
  ctx.lineTo(W, midY);
  ctx.stroke();

  let maxAbs = 0.05;
  for (let i = 0; i < D; i++) if (Math.abs(vec[i]) > maxAbs) maxAbs = Math.abs(vec[i]);

  const barW = W / D;
  for (let i = 0; i < D; i++) {
    const v = vec[i];
    const barH = (Math.abs(v) / maxAbs) * (midY - 4);
    ctx.fillStyle = v >= 0 ? "#f59e0b" : "#38bdf8";
    if (v >= 0) ctx.fillRect(i * barW + 0.5, midY - barH, Math.max(1, barW - 1), barH);
    else ctx.fillRect(i * barW + 0.5, midY, Math.max(1, barW - 1), barH);
  }
  el.vecNorm.textContent = `‖v‖ = ${norm.toFixed(3)}`;
}

function hiresActive() {
  return Boolean(state.hires && state.hires.model === state.model && state.hires.year === state.year);
}

function pcaUrlFor(modelId) {
  if (modelId === "aef") {
    return window.location.protocol === "file:" ? state.pcaDataUri || EMPTY_PNG : state.meta.pca_preview_file;
  }
  return MODELS[modelId].meta?.pca_preview_file || EMPTY_PNG;
}

function updateLegend() {
  el.legendCard.classList.remove("hidden");
  const mLabel = MODELS[state.model].label;
  if (!state.groupAnalysis || state.mode === "none") {
    el.legendHeading.textContent = "Reference Layers";
    el.legendRes.textContent = "Estonia AOI";
    el.legendBar.style.background = "linear-gradient(90deg, #94a3b8 0%, #f59e0b 100%)";
    el.legendMin.textContent = "AOI";
    el.legendMid.textContent = "";
    el.legendMax.textContent = `n=${modelPrototypes().length || 64}`;
    return;
  }
  if (state.mode === "pca") {
    el.legendHeading.textContent = `${mLabel} PCA (RGB)`;
    el.legendRes.textContent = `2025 ~${Math.round(state.meta?.ground_resolution_m || 438)} m`;
    el.legendBar.style.background = "linear-gradient(90deg, #0d6e8a 0%, #e03c7f 50%, #e5ea33 100%)";
    el.legendMin.textContent = "PC1";
    el.legendMid.textContent = "PC2";
    el.legendMax.textContent = "PC3";
    return;
  }
  if (state.opMode === "cluster") {
    el.legendHeading.textContent = `K-Means (K=${state.kmeansK}) · ${mLabel}`;
    el.legendRes.textContent = `${state.year} ~438 m`;
    el.legendBar.style.background =
      "linear-gradient(90deg, #1f78b4 0%, #33a02c 25%, #e31a1c 50%, #ff7f00 75%, #6a3d9a 100%)";
    el.legendMin.textContent = "C1";
    el.legendMid.textContent = "Qualitative";
    el.legendMax.textContent = `C${state.kmeansK}`;
    return;
  }
  const key = activeMetricKey();
  const info = metricInfo(key);
  el.legendHeading.textContent = `${info.label} · ${mLabel}`;
  const yrBadge =
    state.opMode === "diff"
      ? `${state.yearA}→${state.yearB}`
      : state.opMode === "trajectory"
        ? "2018→21→25"
        : hiresActive() && state.opMode === "single"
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
    map.addSource("aef-pca-src", { type: "image", url: pcaUrlFor(state.model), coordinates: corners });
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
  const corners = state.hires.corners || bboxToCorners(state.hires.bbox_4326);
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
      hiresActive();
    map.setLayoutProperty("aef-hires-layer", "visibility", showHires ? "visible" : "none");
    map.setPaintProperty("aef-hires-layer", "raster-opacity", state.opacity);
  }
  if (map.getLayer("landmark-samples-circle")) {
    map.setLayoutProperty("landmark-samples-circle", "visibility", state.groupAnalysis ? "visible" : "none");
  }
  if (map.getLayer("estonia-aoi-line")) {
    map.setLayoutProperty("estonia-aoi-line", "visibility", state.groupContext ? "visible" : "none");
  }
  syncCompareLayers();
  updateLegend();
  updateExploratoryState();
  syncScoreDetails();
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

  if (state.hires && state.hires.simGrid && state.opMode === "single" && hiresActive()) {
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
  if (state.compare) renderCompare();
  updateLegend();
  updateExploratoryState();
  renderInspector();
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
  syncScoreDetails();
}

function analyzeFewShotCoherence() {
  const D = MODELS[state.model].dims;
  const P = modelParams();
  // Only vectors of the active model take part (points are re-sampled when the model changes)
  const pts = state.fewShotPoints;
  const usable = (p) => p.vector && p.vector.length === D;
  const active = pts.filter((p) => p.included && usable(p));
  const k = active.length;

  // Compute centroid of all active points
  let centroid = null;
  if (k > 0) {
    centroid = new Float32Array(D);
    for (const p of active) for (let b = 0; b < D; b++) centroid[b] += p.vector[b];
    let nsq = 0;
    for (let b = 0; b < D; b++) nsq += centroid[b] * centroid[b];
    const norm = Math.sqrt(nsq) || 1;
    for (let b = 0; b < D; b++) centroid[b] /= norm;
  }

  // Pairwise cosine similarity among active points
  let pairSum = 0;
  let pairCount = 0;
  let pairMin = 1.0;
  for (let i = 0; i < k; i++) {
    for (let j = i + 1; j < k; j++) {
      let d = 0;
      for (let b = 0; b < D; b++) d += active[i].vector[b] * active[j].vector[b];
      pairSum += d;
      pairCount++;
      if (d < pairMin) pairMin = d;
    }
  }
  const meanPairwise = pairCount > 0 ? pairSum / pairCount : 1.0;

  // Leave-one-out similarity to average for every point (included or excluded)
  const looScores = pts.map((pt) => {
    if (!usable(pt) || k === 0) return { simToAvg: NaN, diffToAvg: NaN, isOutlier: false };
    const others = active.filter((a) => a.uid !== pt.uid);
    if (others.length === 0) return { simToAvg: 1.0, diffToAvg: 0.0, isOutlier: false };
    const mu = new Float32Array(D);
    for (const o of others) for (let b = 0; b < D; b++) mu[b] += o.vector[b];
    let nsq = 0;
    for (let b = 0; b < D; b++) nsq += mu[b] * mu[b];
    const norm = Math.sqrt(nsq) || 1;
    let dot = 0;
    for (let b = 0; b < D; b++) dot += pt.vector[b] * (mu[b] / norm);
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
      activeLoo.length >= 3 ? Math.min(P.looCeil, Math.max(P.looFloor, meanS - 1.25 * stdS)) : P.looAbs;
    for (const x of activeLoo) {
      if (x.s < thresh && (meanS - x.s > 0.06 || x.s < P.looAbs)) {
        looScores[x.i].isOutlier = true;
      }
    }
  }
  // Also flag excluded points that are far from the active centroid
  for (let i = 0; i < pts.length; i++) {
    if (!pts[i].included && !Number.isNaN(looScores[i].simToAvg) && looScores[i].simToAvg < P.looExcluded) {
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
    const P = modelParams();
    if (meanPairwise < P.coherenceModerate) {
      verdict = "Heterogeneous — check outliers";
      cls = "coherence-bad";
    } else if (meanPairwise < P.coherenceTight) {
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

  const modelChanged = state.fewShotPoints.some((pt) => pt.model !== cube.model);
  if (resampleForYear || modelChanged) {
    for (const pt of state.fewShotPoints) {
      const s = sampleVectorFromCube(gridOf(cube), pt.lon, pt.lat, state.patchAvg);
      pt.model = cube.model;
      if (s) {
        pt.vector = s.vector;
        pt.norm = s.norm;
        const top = decodeVectorPrototypes(s.vector)[0];
        pt.decodedClass = top ? top.land_cover_class : "unknown";
        pt.decodedName = top ? top.name : "Custom";
        pt.clcHint = top ? top.clc_hint : "";
      } else {
        pt.vector = null; // nodata in this model (e.g. TESSERA open sea)
        pt.decodedClass = "nodata";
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
  if (hiresActive()) {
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
  el.queryCoords.textContent = `${MODELS[cube.model].label} ${state.year} · Pairwise coherence ${analysis.meanPairwise.toFixed(3)}`;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;

  if (state.mode !== "similarity") setOverlayMode("similarity");
  drawVectorBars(analysis.centroid, 1.0, `Few-Shot Centroid · ${MODELS[cube.model].label} (${analysis.active.length} shots, ${state.year})`);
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
  if (hiresActive()) {
    sampled = sampleVectorFromCube(state.hires, lon, lat, state.patchAvg);
  }
  if (!sampled) {
    sampled = sampleVectorFromCube(gridOf(cube), lon, lat, state.patchAvg);
  }
  if (!sampled) {
    setStatus("error", `No ${MODELS[cube.model].label} embedding here (outside bounds or nodata).`);
    return;
  }
  const top = decodeVectorPrototypes(sampled.vector)[0];
  state.fewShotPoints.push({
    uid: ++state.fewShotSeq,
    model: cube.model,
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
    const s = sampleVectorFromCube(gridOf(cube), lon, lat, state.patchAvg);
    if (!s) continue;
    const top = decodeVectorPrototypes(s.vector)[0];
    state.fewShotPoints.push({
      uid: ++state.fewShotSeq,
      model: cube.model,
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
  if (!opAvailable("diff")) {
    setStatus("error", unavailableMessage("diff"));
    return;
  }
  const cubeA = await ensureYearLoaded(state.yearA);
  const cubeB = await ensureYearLoaded(state.yearB);
  if (!cubeA || !cubeB) return;

  const t0 = performance.now();
  const totalPixels = state.meta.width * state.meta.height;
  let qDeltaUnit = null;
  let qChangeAmt = null;
  const D = cubeA.dims;
  const mLabel = MODELS[cubeA.model].label;

  if (state.query) {
    const sA = sampleVectorFromCube(gridOf(cubeA), state.query.lon, state.query.lat, state.patchAvg);
    const sB = sampleVectorFromCube(gridOf(cubeB), state.query.lon, state.query.lat, state.patchAvg);
    if (sA && sB) {
      let dot = 0;
      const delta = new Float32Array(D);
      let dNormSq = 0;
      for (let i = 0; i < D; i++) {
        dot += sA.vector[i] * sB.vector[i];
        delta[i] = sB.vector[i] - sA.vector[i];
        dNormSq += delta[i] * delta[i];
      }
      qChangeAmt = Math.max(0, Math.min(1, 1.0 - dot));
      const dNorm = Math.sqrt(dNormSq);
      qDeltaUnit = new Float32Array(D);
      if (dNorm > 1e-6) for (let i = 0; i < D; i++) qDeltaUnit[i] = delta[i] / dNorm;

      const topA = decodeVectorPrototypes(sA.vector)[0];
      const topB = decodeVectorPrototypes(sB.vector)[0];
      const hl =
        qChangeAmt < modelParams().stableChange
          ? `Stable (${mLabel} ${state.yearA}→${state.yearB}, Δ=${qChangeAmt.toFixed(3)}): ${topB?.name || ""}`
          : `Changed (${mLabel} ${state.yearA}→${state.yearB}, Δ=${qChangeAmt.toFixed(3)}): ${topA?.land_cover_class} → ${topB?.land_cover_class}`;
      const sub = `${state.yearA}: ${topA?.name} (${topA?.sim.toFixed(2)}) · ${state.yearB}: ${topB?.name} (${topB?.sim.toFixed(2)})`;
      drawVectorBars(delta, dNorm, `${D}-D ${mLabel} Change Vector Δv (${state.yearA}→${state.yearB})`);
      updateVerbalBox(sB.vector, hl, sub, state.query.lon, state.query.lat, state.query.mapFeatures);
    }
  }

  state.simGrid = computeMultiYearField(cubeA, cubeB, totalPixels, state.diffSubmode, qDeltaUnit, qChangeAmt);
  const dtMs = performance.now() - t0;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;
  if (state.mode !== "similarity") setOverlayMode("similarity");
  recolorizeField();
  syncLayerVisibilityAndOpacity();
  setStatus("ready", `${metricInfo(state.diffSubmode).label} · ${mLabel} ${state.yearA}→${state.yearB} (${Math.round(dtMs)} ms)`);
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
  // Points carry vectors of the model they were sampled from: re-sample after a model or year change
  for (const pt of state.arithPoints) {
    if (pt.model !== cube.model || pt.year !== cube.year) {
      const s = sampleVectorFromCube(gridOf(cube), pt.lon, pt.lat, false);
      pt.vector = s ? s.vector : null;
      pt.model = cube.model;
      pt.year = cube.year;
    }
  }
  const D = cube.dims;
  const pos = state.arithPoints.filter((p) => p.sign === "pos" && p.vector);
  const neg = state.arithPoints.filter((p) => p.sign === "neg" && p.vector);
  if (pos.length === 0) {
    setStatus("ready", "Vector Arithmetic: click map to add + Positive examples");
    return;
  }
  const t0 = performance.now();
  const q = new Float32Array(D);
  for (const p of pos) for (let b = 0; b < D; b++) q[b] += p.vector[b] / pos.length;
  if (neg.length > 0 && state.arithAlpha > 0) {
    for (const n of neg) for (let b = 0; b < D; b++) q[b] -= (state.arithAlpha * n.vector[b]) / neg.length;
  }
  let nsq = 0;
  for (let b = 0; b < D; b++) nsq += q[b] * q[b];
  const norm = Math.sqrt(nsq) || 1;
  for (let b = 0; b < D; b++) q[b] /= norm;

  state.simGrid = computeSingleYearField(cube, state.meta.width * state.meta.height, q, "cosine");
  const dtMs = performance.now() - t0;
  el.queryEmpty.classList.add("hidden");
  el.queryInfo.classList.remove("hidden");
  el.queryLabel.textContent = `Vector Arithmetic (+${pos.length} / −${neg.length}, α=${state.arithAlpha.toFixed(2)})`;
  el.queryCoords.textContent = `${MODELS[cube.model].label} ${state.year} · Composite query vector`;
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
  setStatus("ready", `${metricInfo(state.anomalySubmode).label} · ${MODELS[cube.model].label} (${state.year}, ${Math.round(dtMs)} ms)`);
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
  setStatus("ready", `K-Means++ (K=${state.kmeansK}, ${MODELS[cube.model].label} ${state.year}) done in ${Math.round(dtMs)} ms`);
}

async function runTrajectoryMode() {
  if (!opAvailable("trajectory")) {
    setStatus("error", unavailableMessage("trajectory"));
    return;
  }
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
  setStatus("ready", `${metricInfo(state.trajSubmode).label} · ${MODELS[c25.model].label} (${Math.round(dtMs)} ms)`);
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
    if (!opAvailable("trajectory")) {
      setStatus("error", unavailableMessage("trajectory"));
      return;
    }
    const c18 = await ensureYearLoaded(2018);
    const c21 = await ensureYearLoaded(2021);
    const c25 = await ensureYearLoaded(2025);
    if (!c18 || !c21 || !c25) return;
    const s18 = sampleVectorFromCube(gridOf(c18), lon, lat, state.patchAvg);
    const s21 = sampleVectorFromCube(gridOf(c21), lon, lat, state.patchAvg);
    const s25 = sampleVectorFromCube(gridOf(c25), lon, lat, state.patchAvg);
    if (s18 && s21 && s25) {
      let d12 = 0, d23 = 0, d13 = 0;
      for (let i = 0; i < c25.dims; i++) {
        d12 += s18.vector[i] * s21.vector[i];
        d23 += s21.vector[i] * s25.vector[i];
        d13 += s18.vector[i] * s25.vector[i];
      }
      const m18 = decodeVectorPrototypes(s18.vector)[0];
      const m21 = decodeVectorPrototypes(s21.vector)[0];
      const m25 = decodeVectorPrototypes(s25.vector)[0];
      const hl = `${MODELS[c25.model].label} trajectory Δ(18→21)=${(1 - d12).toFixed(3)} · Δ(21→25)=${(1 - d23).toFixed(3)} · Net=${(1 - d13).toFixed(3)}`;
      const sub = `2018: ${m18?.name} → 2021: ${m21?.name} → 2025: ${m25?.name}`;
      drawVectorBars(s25.vector, s25.norm, `2025 ${MODELS[c25.model].label} Vector at Clicked Trajectory Point`);
      updateVerbalBox(s25.vector, hl, sub, lon, lat, mapFeatures);
    }
    return;
  }

  const cube = await ensureYearLoaded(state.year);
  if (!cube) {
    setStatus("error", `${MODELS[state.model].label} has no ${state.year} cube in this sample.`);
    return;
  }
  // The year or model changed while this cube was loading: that change runs its own query
  if (cube.year !== state.year || cube.model !== state.model) return;
  const mLabel = MODELS[cube.model].label;

  // Operation 3: Vector arithmetic (+ Pos / - Neg)
  if (state.opMode === "arithmetic") {
    const s = sampleVectorFromCube(gridOf(cube), lon, lat, state.patchAvg);
    if (!s) {
      setStatus("error", `No ${mLabel} embedding at this point (outside bounds or nodata).`);
      return;
    }
    const guess = decodeVectorPrototypes(s.vector)[0];
    const shortLabel = label === "Clicked Location" && guess ? guess.name : label;
    state.arithPoints.push({
      sign: state.arithSign,
      lon,
      lat,
      label: shortLabel,
      vector: s.vector,
      model: cube.model,
      year: cube.year,
    });
    renderArithChips();
    await recomputeArithmeticField();
    return;
  }

  // Operation 4, 5, or 8: Inspect clicked point without overwriting global anomaly/cluster/mean-mode map
  if (state.opMode === "anomaly" || state.opMode === "cluster" || state.opMode === "central") {
    const s = sampleVectorFromCube(gridOf(cube), lon, lat, state.patchAvg);
    if (s) {
      drawVectorBars(s.vector, s.norm, `${cube.dims}-D ${mLabel} Vector (${state.year}) at Clicked Spot`);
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
  if (state.opMode === "single" && hiresActive()) {
    sampled = sampleVectorFromCube(state.hires, lon, lat, state.patchAvg);
    if (sampled) sampledFromHires = true;
  }
  if (!sampled) {
    sampled = sampleVectorFromCube(gridOf(cube), lon, lat, state.patchAvg);
  }
  if (!sampled) {
    // Nothing to rank against in this model: hide the heatmap rather than leave another one on screen
    state.simGrid = null;
    if (state.compare) {
      await updateCompareForQuery(lon, lat);
      renderCompare();
    }
    syncLayerVisibilityAndOpacity();
    setStatus("error", `No ${mLabel} embedding at this point (outside bounds or nodata).`);
    return;
  }

  const totalPixels = state.meta.width * state.meta.height;
  let field = computeSingleYearField(cube, totalPixels, sampled.vector, state.metric);

  if (state.opMode === "analog") {
    const minSim = modelParams().analogMinCos;
    const { masked, top5 } = maskLocalAndFindAnalogs(
      field,
      state.meta.width,
      state.meta.height,
      state.meta.bbox_3857,
      lon,
      lat,
      state.analogRadiusKm,
      minSim
    );
    field = masked;
    el.analogResults.innerHTML = "";
    if (!top5.length) {
      el.analogResults.innerHTML = `<div class="help-text">No distant ${mLabel} matches > ${minSim.toFixed(2)} outside radius.</div>`;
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
  } else if (hiresActive()) {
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
    model: cube.model,
    mapFeatures,
    // What the inspector and the metric panel describe; they show nothing once any of it is out of date
    rawVector: sampled.rawVector,
    year: cube.year,
    metric: state.metric,
    patchAvg: state.patchAvg,
    fromHires: sampledFromHires,
    cell: gridCellOf(gridOf(cube), lon, lat),
    field,
  };
  el.queryLabel.textContent = state.query.label;
  el.metricMs.textContent = `${Math.round(dtMs)} ms`;

  if (state.mode !== "similarity") setOverlayMode("similarity");
  const bandHint = cube.model === "aef" ? ", A00–A63" : "";
  drawVectorBars(sampled.vector, sampled.norm, `${cube.dims}-D ${mLabel} Vector (${state.year}${bandHint})`);
  updateVerbalBox(sampled.vector, null, null, lon, lat, mapFeatures);
  if (state.compare && state.opMode === "single") await updateCompareForQuery(lon, lat);
  recolorizeField();
  syncLayerVisibilityAndOpacity();

  const key = activeMetricKey();
  setStatus("ready", `${metricInfo(key).label} · ${mLabel} (${state.year}, ${Math.round(dtMs)} ms)`);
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
  if (state.cmp.marker) {
    state.cmp.marker.remove();
    state.cmp.marker = null;
  }
  state.cmp.simGrid = null;
  if (state.compare) renderCompare();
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
  if (state.cmp.map) state.cmp.map.setStyle(BASEMAPS[theme]);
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

const TESSERA_NATIVE_MIN_ZOOM = 11.5;

function updateHiresButtonState() {
  if (!state.map || !state.meta) return;
  const z = state.map.getZoom();
  if (state.model === "tessera") {
    // TESSERA has no overviews: only native 10 m windows (capped near 4 x 4 km); mid zooms use the coarse cube
    const yearOk = hasYear(state.year, "tessera") && (state.meta && MODELS.tessera.meta?.native);
    const canFetch = z >= TESSERA_NATIVE_MIN_ZOOM && yearOk;
    el.btnHires.disabled = !canFetch;
    el.btnHires.textContent = canFetch
      ? `Fetch TESSERA native 10 m (≤ ${MODELS.tessera.meta.native.max_window_km} km)`
      : "Fetch TESSERA native 10 m window";
    if (!state.hires || state.hires.model !== "tessera") {
      el.hiresStatus.textContent = canFetch
        ? `Zoom ${z.toFixed(1)} ready — reads the native 10 m TESSERA pixels around the map centre straight from the Zarr shards on Source Cooperative (HTTP Range).`
        : `Zoom ${z.toFixed(1)}: zoom ≥ ${TESSERA_NATIVE_MIN_ZOOM} to stream a native 10 m TESSERA window. TESSERA has no overview levels, so lower zooms use the ~438 m cube.`;
    }
    return;
  }
  const canFetch = z >= 9.5;
  el.btnHires.disabled = !canFetch;
  const estM = Math.max(10, Math.round(estimateViewportGroundResM()));
  const nativeTag = estM <= 15 ? "native 10 m!" : `~${estM} m`;
  el.btnHires.textContent = canFetch ? `Fetch ${state.year} (${nativeTag})` : "Fetch High-Res Viewport";
  if (!canFetch && (!state.hires || state.hires.model !== "aef")) {
    el.hiresStatus.textContent = `Zoom ${z.toFixed(1)} (zoom ≥ 9.5 for high-res; ≥ 12.5 for native 10 m)`;
  } else if (canFetch && (!state.hires || state.hires.model !== "aef")) {
    el.hiresStatus.textContent = `Zoom ${z.toFixed(1)} ready — streams ${nativeTag} via HTTP Range from Source Coop (${state.year}).`;
  }
}

async function fetchHighResViewport() {
  if (!state.map || !state.meta) return;
  if (state.model === "tessera") {
    await fetchTesseraNativeWindow();
    return;
  }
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
      model: "aef",
      year: yr,
      width,
      height,
      bbox_4326: [wEx, sEx, eEx, nEx],
      bbox_3857: [xMin, yMin, xMax, yMax],
      ground_resolution_m: Math.round(groundResM * 10) / 10,
      native_10m: native10m,
      cube: { data: mosaic, dims: 64, lut: DEQUANT_LUT, model: "aef", year: yr },
      simGrid: null,
      dataUrl: EMPTY_PNG,
    };

    el.btnHiresClear.classList.remove("hidden");
    const resLabel = native10m
      ? `native 10 m (${state.hires.ground_resolution_m} m/px)`
      : `~${Math.round(groundResM)} m (COG ${sourceResM} m)`;
    el.hiresStatus.textContent = `Loaded ${yr} ${width}×${height} at ${resLabel} directly from ${hitTiles.length} Source Coop COG(s) in ${elapsedS}s.`;

    await refreshAfterHiresLoad();
    setStatus("ready", `High-res ${resLabel} streamed in browser`);
  } catch (err) {
    console.error(err);
    el.hiresStatus.textContent = `High-res fetch failed: ${err.message}`;
    setStatus("error", "High-res fetch failed (overview still active)");
  } finally {
    updateHiresButtonState();
  }
}

async function refreshAfterHiresLoad() {
  if (state.opMode === "single" && state.fewShotMode === "multi") {
    await recomputeFewShotField(false);
  } else if (state.opMode === "single" && state.query && state.query.vector && state.query.model === state.hires.model) {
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
}

// --- Native 10 m TESSERA window (Zarr shards on Source Cooperative, HTTP Range, no server) ---
let _tesseraNativePromise = null;
function ensureTesseraNativeLibs() {
  if (!_tesseraNativePromise) {
    _tesseraNativePromise = (async () => {
      if (!window.fzstd) await loadScriptOnce("web/vendor/fzstd.js");
      if (!window.Blosc1) await loadScriptOnce("web/vendor/blosc1-decode.js");
      if (!window.TesseraNative) await loadScriptOnce("web/tessera-native.js");
    })().catch((err) => {
      _tesseraNativePromise = null;
      throw err;
    });
  }
  return _tesseraNativePromise;
}

async function fetchTesseraNativeWindow() {
  const native = MODELS.tessera.meta?.native;
  if (!native || !hasYear(state.year, "tessera")) {
    el.hiresStatus.textContent = `No TESSERA ${state.year} store metadata in this sample.`;
    return;
  }
  const yr = state.year;
  const center = state.map.getCenter();
  const zone = center.lng < 24 ? 34 : 35;
  const group = native.groups[`utm${zone}`];
  const timeIndex = native.time_index_by_year[String(yr)];
  if (!group || timeIndex == null) {
    el.hiresStatus.textContent = `TESSERA ${yr}: no UTM ${zone}N group or time index recorded.`;
    return;
  }
  el.btnHires.disabled = true;
  setStatus("loading", `Streaming TESSERA ${yr} native 10 m window via HTTP Range…`);
  el.hiresStatus.textContent = "Loading Zarr shard reader…";
  try {
    await ensureTesseraNativeLibs();
    const [cx, cy] = lonLatToUtm(center.lng, center.lat, zone);
    const b = state.map.getBounds();
    const corners = [
      lonLatToUtm(b.getWest(), b.getNorth(), zone),
      lonLatToUtm(b.getEast(), b.getNorth(), zone),
      lonLatToUtm(b.getEast(), b.getSouth(), zone),
      lonLatToUtm(b.getWest(), b.getSouth(), zone),
    ];
    const t0 = performance.now();
    const win = await window.TesseraNative.fetchWindow({
      storeUrl: native.store_url,
      group: `utm${zone}`,
      transform: group.transform,
      timeIndex,
      centerX: cx,
      centerY: cy,
      viewport: {
        xmin: Math.min(...corners.map((c) => c[0])),
        xmax: Math.max(...corners.map((c) => c[0])),
        ymin: Math.min(...corners.map((c) => c[1])),
        ymax: Math.max(...corners.map((c) => c[1])),
      },
      maxChunks: native.max_window_chunks,
      concurrency: 6,
      onProgress: (p) => {
        el.hiresStatus.textContent =
          p.phase === "index"
            ? `Reading ${p.shards} shard index(es) (${(p.bytes / 1e6).toFixed(2)} MB)…`
            : `Streaming ${p.chunks} chunks · ${(p.bytesDone / 1e6).toFixed(1)} / ${(p.bytesTotal / 1e6).toFixed(1)} MB (${p.requestsDone}/${p.requests} range requests)…`;
      },
    });
    const elapsedS = ((performance.now() - t0) / 1000).toFixed(1);
    // Image corners (top-left, top-right, bottom-right, bottom-left) of the native UTM pixel grid
    const x1 = win.x0 + win.width * win.pixel;
    const y1 = win.y0 - win.height * win.pixel;
    const toLL = (x, y) => utmToLonLat(x, y, zone);
    state.hires = {
      kind: "utm",
      model: "tessera",
      year: yr,
      zone,
      x0: win.x0,
      y0: win.y0,
      pixel: win.pixel,
      width: win.width,
      height: win.height,
      corners: [toLL(win.x0, win.y0), toLL(x1, win.y0), toLL(x1, y1), toLL(win.x0, y1)],
      ground_resolution_m: win.pixel,
      native_10m: true,
      cube: { data: win.data, dims: 128, lut: LINEAR_LUT, model: "tessera", year: yr },
      simGrid: null,
      dataUrl: EMPTY_PNG,
      stats: win.stats,
    };
    el.btnHiresClear.classList.remove("hidden");
    const km = ((win.width * win.pixel) / 1000).toFixed(2);
    el.hiresStatus.textContent =
      `Loaded TESSERA ${yr} native 10 m: ${win.width}×${win.height} px (${km} km), ${win.stats.chunks} chunks, ` +
      `${(win.stats.bytes / 1e6).toFixed(1)} MB in ${win.stats.requests} range requests, ${elapsedS}s` +
      (win.stats.emptyChunks ? ` (${win.stats.emptyChunks} empty chunks)` : "") +
      ".";
    await refreshAfterHiresLoad();
    setStatus("ready", `TESSERA native 10 m window streamed in browser (${(win.stats.bytes / 1e6).toFixed(1)} MB, ${elapsedS}s)`);
  } catch (err) {
    console.error(err);
    el.hiresStatus.textContent = `TESSERA native fetch failed: ${err.message}`;
    setStatus("error", "TESSERA native fetch failed (the ~438 m cube is still active)");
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
  const idx = r * state.meta.width + c;
  const val = state.simGrid[idx];
  const info = metricInfo(activeMetricKey());
  const fmt = (v) => `${v >= 0 && info.min < 0 ? "+" : ""}${v.toFixed(3)}`;
  if (state.compare && state.cmp.simGrid && state.cmp.ranksPrimary && state.cmp.ranksOther) {
    // Raw scores of the two models are not comparable: show each with its percentile rank
    const other = state.cmp.model;
    const v2 = state.cmp.simGrid[idx];
    const part = (label, v, ranks) =>
      Number.isNaN(v) ? `${label}: nodata` : `${label} ${info.short} ${fmt(v)} (rank ${Math.round(100 * ranks[idx])}%)`;
    const rP = state.cmp.ranksPrimary;
    const rO = state.cmp.ranksOther;
    if (Number.isNaN(val) && Number.isNaN(v2)) {
      el.hoverHud.classList.add("hidden");
      return;
    }
    el.hoverHud.classList.remove("hidden");
    el.hoverSim.textContent = `${part(MODELS[state.model].label, val, rP)} · ${part(MODELS[other].label, v2, rO)}`;
    el.hoverCoords.textContent = `${lat.toFixed(3)}°N, ${lng.toFixed(3)}°E`;
    state.hoverCell = idx;
    renderHoveredCell();
    return;
  }
  if (Number.isNaN(val)) {
    el.hoverHud.classList.add("hidden");
    return;
  }
  el.hoverHud.classList.remove("hidden");
  el.hoverSim.textContent = `${MODELS[state.model].label} ${info.short} = ${fmt(val)}`;
  el.hoverCoords.textContent = `${lat.toFixed(3)}°N, ${lng.toFixed(3)}°E`;
  if (inspectorReady()) {
    state.hoverCell = idx;
    renderHoveredCell();
    el.hoverSim.textContent += ` · percentile ${fmtPercentile(val)}`;
  }
}

// --- Point inspector: how to read one score of the selected model ---

// The current query, only while the map really shows its result for the selected model, year and settings
function currentPointQuery() {
  const q = state.query;
  if (state.opMode !== "single" || state.fewShotMode !== "single") return null;
  if (!q || !q.field || q.field !== state.simGrid) return null;
  if (q.model !== state.model || q.year !== state.year || q.metric !== state.metric || q.patchAvg !== state.patchAvg) return null;
  return q;
}

function inspectorReady() {
  return Boolean(state.inspector) && state.inspector.field === currentPointQuery()?.field;
}

// Rounded down, so that 100 means the top rank itself
function fmtPercentile(score) {
  const p = Metrics.percentileOf(state.inspector.sorted, score);
  return (Math.floor(p * 10000 + 1e-6) / 100).toFixed(2);
}

function cellScores(query, index) {
  const cell = Metrics.decodeCell(state.cubes[query.model][query.year], index);
  return [query.field[index], Metrics.fastCosine(cell, query.vector), Metrics.cosine(cell, query.rawVector)];
}

function fillInspectorRow(row, values) {
  values.forEach((v, i) => {
    row.cells[i + 1].textContent = typeof v === "string" ? v : Number.isNaN(v) ? "no data" : v.toFixed(4);
  });
}

// The hover box must not keep a score of the previous query or model
function forgetHoveredCell() {
  if (state.hoverCell !== null) el.hoverHud.classList.add("hidden");
  state.hoverCell = null;
}

function renderHoveredCell() {
  const query = currentPointQuery();
  if (!query || state.hoverCell === null) {
    fillInspectorRow(el.inspHover, ["—", "—", "—", "—"]);
    return;
  }
  const scores = cellScores(query, state.hoverCell);
  const percentile = state.compare ? "see map" : Number.isNaN(scores[0]) ? "—" : fmtPercentile(scores[0]);
  fillInspectorRow(el.inspHover, [...scores, percentile]);
}

function renderInspector() {
  const query = currentPointQuery();
  el.inspector.classList.toggle("hidden", !query);
  if (!query) {
    state.inspector = null;
    forgetHoveredCell();
    return;
  }
  const m = MODELS[query.model];
  if (state.inspector?.field !== query.field) {
    state.inspector = { field: query.field, sorted: Metrics.sortedValid(query.field) };
    forgetHoveredCell();
    const res = `~${Math.round(state.meta.ground_resolution_m)} m`;
    const facts = [
      ["Model", `${m.label}, ${m.dims} dimensions`],
      ["Year, cells", `${query.year}, ${res}${query.fromHires ? " (query vector from the high-res window)" : ""}`],
      ["Map score", metricInfo(query.metric).label],
      ["Normalization", `Query scaled from length ${query.norm.toFixed(4)} to 1; cells used as stored (length close to 1)`],
    ];
    el.inspFacts.replaceChildren(
      ...facts.flatMap(([name, value]) => {
        const dt = document.createElement("dt");
        const dd = document.createElement("dd");
        dt.textContent = name;
        dd.textContent = value;
        return [dt, dd];
      })
    );
    fillInspectorRow(el.inspQuery, [...cellScores(query, query.cell[0] * state.meta.width + query.cell[1]), "—"]);
  }
  renderHoveredCell();
  fillInspectorRow(el.inspCutoff, [state.cutoff, "—", "—", state.compare ? "—" : fmtPercentile(state.cutoff)]);
  const total = query.field.length.toLocaleString("en-US");
  const valid = state.inspector.sorted.length.toLocaleString("en-US");
  const [w, s, e, n] = state.meta.bbox_4326;
  el.inspNote.textContent = state.compare
    ? "Compare mode: the ranks on the map use only the cells valid in both models, so the single-model percentile is not shown here."
    : `Percentile = position among all ${m.label} ${query.year} scores for this query: ${valid} cells with data of ${total} in the map extent ` +
      `(${w.toFixed(1)}–${e.toFixed(1)}°E, ${s.toFixed(1)}–${n.toFixed(1)}°N). Equal scores share the lower rank. ` +
      "The query's own cell scores near the maximum by definition, so it gets none. A percentile is not a probability, and not comparable with another model's score.";
}

// --- Advanced panel: does the choice of metric change the nearest cells? ---

const PAIR_SAMPLE = { seed: 42, pairs: 20000 };

function metricPanelBlocker() {
  if (state.opMode !== "single") return "Not available for this operation: choose Single-Year Similarity.";
  if (state.fewShotMode !== "single") return "Not available for Few-Shot references: choose Single Point.";
  if (state.compare) return "Not available in compare mode: this panel describes one model at a time.";
  if (!state.query) return "Click the map to choose a query point.";
  const query = currentPointQuery();
  if (!query) return "No result for this point yet: it is being computed, or the model has no data there.";
  if (query.fromHires) return "Not available for a query from the high-res window: clear the window and click again.";
  return null;
}

// Called on every change of query, model, year or mode, so neither block outlives its query
function syncScoreDetails() {
  renderInspector();
  syncMetricPanel();
}

// Clears the panel as soon as its query is out of date; computes only while it is open.
function syncMetricPanel() {
  const blocker = metricPanelBlocker();
  const q = state.query;
  const key = blocker ? null : [q.model, q.year, q.lon, q.lat, q.patchAvg, state.metricVectors].join("|");
  if (key && key === state.metricPanelKey) return;
  state.metricPanelKey = null;
  el.metricPanelResults.classList.add("hidden");
  if (blocker || !el.metricPanel.open) {
    el.metricPanelStatus.textContent = blocker || "";
    return;
  }
  state.metricPanelKey = key;
  el.metricPanelStatus.textContent = "Computing…";
  setTimeout(() => {
    if (state.metricPanelKey === key) renderMetricPanel(currentPointQuery());
  }, 30);
}

function renderMetricPanel(query) {
  const m = MODELS[query.model];
  const cube = state.cubes[query.model][query.year];
  const unit = state.metricVectors === "unit";
  const own = query.cell[0] * state.meta.width + query.cell[1];
  const r = Metrics.compareMetrics(cube, query.rawVector, { unit, exclude: own });
  // Norms and random pairs belong to the cube, not to the query
  if (!cube.stats) {
    const norms = Metrics.cellNorms(cube);
    cube.stats = { norms, normSummary: Metrics.summary(norms), pairs: Metrics.randomPairCosines(cube, norms, PAIR_SAMPLE) };
  }
  const { norms, normSummary: ns, pairs } = cube.stats;
  const count = (v) => v.toLocaleString("en-US");

  el.metricPanelStatus.textContent = `${m.label} ${query.year}, ${query.label}: ${unit ? "unit" : "raw"} vectors.`;
  el.overlapTbody.replaceChildren(
    ...r.overlaps.map(({ a, b, count: same }) => {
      const tr = document.createElement("tr");
      for (const text of [`${Metrics.DISTANCES[a].label} / ${Metrics.DISTANCES[b].label}`, `${same} of ${r.k}`]) {
        const td = document.createElement("td");
        td.textContent = text;
        tr.appendChild(td);
      }
      tr.cells[1].className = "num";
      return tr;
    })
  );
  el.overlapNote.textContent =
    `Nearest ${r.k} of ${count(r.candidates)} candidate cells, smallest distance first; equal distances go to the lower cell index (from the north-west). ` +
    "The query's own cell is not a candidate. " +
    (unit
      ? "Query and cells are scaled to length 1, so the three distances must give the same order."
      : `Cells are used as stored; the query is the decoded ${query.patchAvg ? "3×3 mean" : "cell"}, length ${r.queryNorm.toFixed(4)}.`);

  drawBars(el.normCanvas, Metrics.histogram(norms, ns.min, ns.max, 48));
  const f4 = (v) => v.toFixed(4);
  el.normText.textContent =
    `${count(ns.count)} cells: min ${f4(ns.min)}, mean ${f4(ns.mean)}, max ${f4(ns.max)}, standard deviation ${f4(ns.sd)}. ` +
    "The vectors had length 1 before they were stored as 8-bit integers: the spread is rounding, not signal strength.";
  el.normCanvas.setAttribute("aria-label", `Histogram of ${m.label} ${query.year} vector lengths. ${el.normText.textContent}`);

  const ps = Metrics.summary(pairs);
  const sorted = pairs.slice().sort();
  const at = (p) => sorted[Math.floor(p * (sorted.length - 1))].toFixed(2);
  drawBars(el.pairCanvas, Metrics.histogram(pairs, -1, 1, 48));
  el.pairText.textContent =
    `${count(pairs.length)} random pairs of cells (seed ${PAIR_SAMPLE.seed}): mean ${ps.mean.toFixed(2)}, median ${at(0.5)}, middle 90% from ${at(0.05)} to ${at(0.95)}. ` +
    "A match means little if its cosine is common between random cells.";
  el.pairCanvas.setAttribute("aria-label", `Histogram from −1 to +1 of exact cosine between random ${m.label} ${query.year} cells. ${el.pairText.textContent}`);
  el.metricPanelResults.classList.remove("hidden");
}

function drawBars(canvas, counts) {
  const ctx = canvas.getContext("2d");
  const { width: W, height: H } = canvas;
  const top = Math.max(...counts, 1);
  const barW = W / counts.length;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#d97706"; // readable on both themes
  counts.forEach((c, i) => {
    const h = c ? Math.max(1, (c / top) * (H - 6)) : 0;
    ctx.fillRect(i * barW + 0.5, H - h - 1, Math.max(1, barW - 1), h);
  });
}

// --- Model selector ---

function opAvailable(op, modelId) {
  const years = modelYears(modelId);
  if (op === "diff") return years.length >= 2 && years.includes(state.yearA) && years.includes(state.yearB);
  if (op === "trajectory") return [2018, 2021, 2025].every((y) => years.includes(y));
  return years.includes(state.year);
}

function unavailableMessage(op, modelId) {
  const m = MODELS[modelId || state.model];
  const ys = m.years.join(", ") || "none";
  if (op === "diff") return `${m.label}: change needs both ${state.yearA} and ${state.yearB} (extracted years: ${ys}).`;
  if (op === "trajectory") return `${m.label}: the trajectory needs 2018, 2021 and 2025 (extracted years: ${ys}).`;
  return `${m.label} has no ${state.year} cube (extracted years: ${ys}).`;
}

function syncModelUI() {
  const m = MODELS[state.model];
  el.modelSwitch.querySelectorAll(".seg-btn").forEach((btn) => {
    const active = btn.dataset.model === state.model;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
  // Years and operations a model does not have are disabled, not hidden
  for (const sel of [el.yearSelect, el.yearASelect, el.yearBSelect]) {
    sel.querySelectorAll("option").forEach((opt) => {
      opt.disabled = !m.years.includes(parseInt(opt.value, 10));
    });
  }
  el.opSelect.querySelectorAll("option").forEach((opt) => {
    const needs = opt.value === "diff" ? 2 : opt.value === "trajectory" ? 3 : 1;
    opt.disabled = m.years.length < needs;
  });
  el.metricSelect.querySelector('option[value="rbf"]').textContent = `Gaussian RBF Kernel (σ = ${m.params ? m.params.rbfSigma.toFixed(2) : "0.35"})`;
  el.metricSelect.querySelector('option[value="manhattan"]').textContent = `Manhattan L1 Similarity (1 − d/${(2 * Math.sqrt(m.dims)).toFixed(m.dims === 64 ? 0 : 1)})`;
  el.modelNote.textContent =
    `${m.long} · ${m.dims}-D · ${m.credit} · years ${m.years.join(", ") || "—"}. ` +
    (state.compare
      ? "Compare mode: each heatmap is computed in its own model's space; the second pane uses a rank-matched cutoff."
      : "Every operation below runs on this model only.");
  if (el.subtitleModel) el.subtitleModel.textContent = `${m.label} ${m.dims}-D`;
}

async function setModel(modelId) {
  if (!MODELS[modelId] || modelId === state.model) return;
  const prev = state.model;
  try {
    setStatus("loading", `Loading ${MODELS[modelId].label}…`);
    await ensureModelReady(modelId);
    if (!hasYear(state.year, modelId)) {
      state.year = modelYears(modelId).includes(CANONICAL.year) ? CANONICAL.year : modelYears(modelId).slice(-1)[0];
      el.yearSelect.value = String(state.year);
    }
    if (!(await ensureYearLoaded(state.year, modelId))) throw new Error(unavailableMessage("single", modelId));
  } catch (err) {
    console.error(err);
    setStatus("error", `Could not switch to ${MODELS[modelId].label}: ${err.message}`);
    return;
  }
  state.model = modelId;
  if (state.compare) state.cmp.model = prev;
  // Model-specific state is recomputed in the new space; nothing carries vectors across models
  state.clusterLabels = null;
  state.simGrid = null; // hides the previous model's heatmap until the new one is drawn
  if (state.hires && state.hires.model !== modelId) clearHiresViewport();
  syncModelUI();
  updatePcaSource();
  syncLayerVisibilityAndOpacity();
  if (!opAvailable(state.opMode)) {
    const lostOp = state.opMode;
    state.opMode = "single";
    syncOpModeUI();
    setStatus("ready", `${unavailableMessage(lostOp)} Switched to single-year similarity.`);
  }
  configureSliderRangeForMetric(activeMetricKey(), true);
  await rerunCurrentOperation();
  updateHiresButtonState();
  updateExploratoryState();
}

async function rerunCurrentOperation() {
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
  } else {
    syncLayerVisibilityAndOpacity();
  }
}

function updatePcaSource() {
  // Only swap an image when its URL really changes (each swap cancels a pending load)
  const src = state.map?.getSource("aef-pca-src");
  const mainUrl = pcaUrlFor(state.model);
  if (src && state.meta && src.url !== mainUrl) src.updateImage({ url: mainUrl, coordinates: bboxToCorners(state.meta.bbox_4326) });
  const csrc = state.cmp.map?.getSource("cmp-pca-src");
  const cmpUrl = state.cmp.model ? pcaUrlFor(state.cmp.model) : null;
  if (csrc && state.meta && cmpUrl && csrc.url !== cmpUrl) {
    csrc.updateImage({ url: cmpUrl, coordinates: bboxToCorners(state.meta.bbox_4326) });
  }
}

// --- Compare mode: one click -> similarity in both models, side by side ---

function otherModel(modelId) {
  return (modelId || state.model) === "aef" ? "tessera" : "aef";
}

function shareAtOrAbove(field, cutoff) {
  let valid = 0;
  let above = 0;
  for (let i = 0; i < field.length; i++) {
    const v = field[i];
    if (Number.isNaN(v)) continue;
    valid++;
    if (v >= cutoff) above++;
  }
  return valid ? above / valid : 0;
}

async function updateCompareForQuery(lon, lat) {
  const other = otherModel();
  state.cmp.model = other;
  state.cmp.simGrid = null;
  state.cmp.note = "";
  const m = MODELS[other];
  try {
    await ensureModelReady(other);
    updatePcaSource();
  } catch (err) {
    state.cmp.note = `${m.label} could not be loaded: ${err.message}`;
    return;
  }
  if (!hasYear(state.year, other)) {
    state.cmp.note = `${m.label} has no ${state.year} cube (extracted: ${m.years.join(", ")}).`;
    return;
  }
  const cube = await ensureYearLoaded(state.year, other);
  if (!cube) return;
  const s = sampleVectorFromCube(gridOf(cube), lon, lat, state.patchAvg);
  if (!s) {
    state.cmp.note = `No ${m.label} embedding at this point (nodata).`;
    return;
  }
  // The other model's own query vector, compared only with its own cube
  state.cmp.simGrid = computeSingleYearField(cube, state.meta.width * state.meta.height, s.vector, state.metric);
  state.cmp.top = decodeVectorPrototypes(s.vector, other)[0] || null;
  if (state.cmp.map) {
    if (!state.cmp.marker) {
      const markerEl = document.createElement("div");
      markerEl.className = "query-marker";
      state.cmp.marker = new maplibregl.Marker({ element: markerEl }).setLngLat([lon, lat]).addTo(state.cmp.map);
    } else {
      state.cmp.marker.setLngLat([lon, lat]);
    }
  }
}

function renderCompare() {
  const cmp = state.cmp;
  if (!state.compare || !cmp.map) return;
  const corners = bboxToCorners(state.meta.bbox_4326);
  const src = cmp.map.getSource("cmp-sim-src");
  const info = metricInfo(state.metric, cmp.model);
  const mOther = MODELS[cmp.model];
  if (!cmp.simGrid || state.opMode !== "single") {
    cmp.dataUrl = EMPTY_PNG;
    cmp.ranksPrimary = null;
    cmp.ranksOther = null;
    if (src) src.updateImage({ url: EMPTY_PNG, coordinates: corners });
    el.cmpTitle.textContent = `${mOther.label} ${mOther.dims}-D`;
    el.cmpLegendHeading.textContent = cmp.note || "Click the map: both models compute a heatmap";
    el.cmpLegendBar.style.background = "transparent";
    el.cmpLegendMin.textContent = "";
    el.cmpLegendMid.textContent = "";
    el.cmpLegendMax.textContent = "";
    return;
  }
  if (!state.simGrid) {
    // The selected model has no data at the clicked cell: show the other model on its own default cutoff
    cmp.ranksPrimary = null;
    cmp.ranksOther = null;
    const cut = info.defaultCutoff;
    cmp.dataUrl = renderSimToDataUrl(state.cmpCanvas, state.meta.width, state.meta.height, cmp.simGrid, cut, info.max, state.colorLUT);
    if (src) src.updateImage({ url: cmp.dataUrl, coordinates: corners });
    el.cmpTitle.textContent = `${mOther.label} ${mOther.dims}-D · ${info.label}`;
    el.cmpLegendHeading.textContent = `${info.label} · ${mOther.label} (own default cutoff; ${MODELS[state.model].label} has no data here)`;
    el.cmpLegendBar.style.background = paletteCssGradient(state.palette);
    el.cmpLegendMin.textContent = cut.toFixed(2);
    el.cmpLegendMid.textContent = (0.5 * (cut + info.max)).toFixed(2);
    el.cmpLegendMax.textContent = info.max.toFixed(2);
    return;
  }
  // Percentile ranks of each model's own scores, over the cells valid in BOTH models (TESSERA has
  // no open sea), recomputed only when a field changes (not on every cutoff-slider move)
  if (cmp.rankSrcP !== state.simGrid || cmp.rankSrcO !== cmp.simGrid) {
    const n = state.simGrid.length;
    const fP = new Float32Array(n);
    const fO = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = state.simGrid[i];
      const b = cmp.simGrid[i];
      const ok = !Number.isNaN(a) && !Number.isNaN(b);
      fP[i] = ok ? a : NaN;
      fO[i] = ok ? b : NaN;
    }
    cmp.P = percentileRanks(fP);
    cmp.O = percentileRanks(fO);
    cmp.fP = fP;
    cmp.rankSrcP = state.simGrid;
    cmp.rankSrcO = cmp.simGrid;
  }
  const P = cmp.P;
  const O = cmp.O;
  cmp.ranksPrimary = P.ranks;
  cmp.ranksOther = O.ranks;
  if (state.compareView === "agreement") {
    // Rank-based agreement: percentile(selected model) − percentile(other model), never raw values
    const n = state.simGrid.length;
    const diff = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = P.ranks[i];
      const b = O.ranks[i];
      diff[i] = Number.isNaN(a) || Number.isNaN(b) ? NaN : a - b;
    }
    cmp.rankDiff = diff;
    cmp.dataUrl = renderDivergingToDataUrl(state.cmpCanvas, state.meta.width, state.meta.height, diff, 1.0);
    el.cmpTitle.textContent = `Rank agreement: ${MODELS[state.model].label} − ${mOther.label}`;
    el.cmpLegendHeading.textContent = "Percentile-rank difference (rank-based; raw scores are not comparable)";
    el.cmpLegendBar.style.background = paletteCssGradient("rdbu");
    el.cmpLegendMin.textContent = `−1 ${mOther.label} ranks higher`;
    el.cmpLegendMid.textContent = "0 agree";
    el.cmpLegendMax.textContent = `+1 ${MODELS[state.model].label} higher`;
  } else {
    // Same share of (commonly valid) cells above the cutoff in both panes: the second cutoff is rank-matched
    const share = shareAtOrAbove(cmp.fP, state.cutoff);
    const m = O.sorted.length;
    let cut = info.max;
    if (m > 0 && share > 0) cut = O.sorted[Math.max(0, Math.min(m - 1, Math.floor((1 - share) * m)))];
    cmp.cutoff = cut;
    cmp.share = share;
    const maxVal = Math.max(info.max, cut + 0.02);
    cmp.dataUrl = renderSimToDataUrl(state.cmpCanvas, state.meta.width, state.meta.height, cmp.simGrid, cut, maxVal, state.colorLUT);
    el.cmpTitle.textContent = `${mOther.label} ${mOther.dims}-D · ${info.label}`;
    el.cmpLegendHeading.textContent = `${info.label} · ${mOther.label} (cutoff rank-matched: top ${(share * 100).toFixed(1)}%)`;
    el.cmpLegendBar.style.background = paletteCssGradient(state.palette);
    el.cmpLegendMin.textContent = cut.toFixed(2);
    el.cmpLegendMid.textContent = (0.5 * (cut + maxVal)).toFixed(2);
    el.cmpLegendMax.textContent = maxVal.toFixed(2);
  }
  if (src) src.updateImage({ url: cmp.dataUrl, coordinates: corners });
  el.mainTitle.textContent = `${MODELS[state.model].label} ${MODELS[state.model].dims}-D · ${metricInfo(state.metric).label}`;
}

function renderDivergingToDataUrl(canvas, width, height, grid, span) {
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(width, height);
  const rgba = img.data;
  const lut = buildColorLUT("rdbu");
  for (let i = 0; i < grid.length; i++) {
    const v = grid[i];
    if (Number.isNaN(v)) continue;
    const t = Math.max(0, Math.min(1, 0.5 + 0.5 * (v / span)));
    const ci = (t * 255) | 0;
    const pi = i << 2;
    rgba[pi] = lut[ci * 3];
    rgba[pi + 1] = lut[ci * 3 + 1];
    rgba[pi + 2] = lut[ci * 3 + 2];
    rgba[pi + 3] = 235;
  }
  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL("image/png");
}

function attachCompareLayers() {
  const map = state.cmp.map;
  if (!map || !state.meta) return;
  const beforeId = findFirstLabelLayerId(map);
  const corners = bboxToCorners(state.meta.bbox_4326);
  if (!map.getSource("cmp-pca-src")) {
    map.addSource("cmp-pca-src", { type: "image", url: pcaUrlFor(state.cmp.model || otherModel()), coordinates: corners });
  }
  if (!map.getLayer("cmp-pca-layer")) {
    map.addLayer(
      {
        id: "cmp-pca-layer",
        type: "raster",
        source: "cmp-pca-src",
        layout: { visibility: "none" },
        paint: { "raster-opacity": state.opacity, "raster-resampling": "nearest", "raster-fade-duration": 0 },
      },
      beforeId
    );
  }
  if (!map.getSource("cmp-sim-src")) {
    map.addSource("cmp-sim-src", { type: "image", url: state.cmp.dataUrl || EMPTY_PNG, coordinates: corners });
  }
  if (!map.getLayer("cmp-sim-layer")) {
    map.addLayer(
      {
        id: "cmp-sim-layer",
        type: "raster",
        source: "cmp-sim-src",
        layout: { visibility: "visible" },
        paint: { "raster-opacity": state.opacity, "raster-resampling": "linear", "raster-fade-duration": 0 },
      },
      beforeId
    );
  }
  if (state.aoiGeojson && !map.getSource("cmp-aoi-src")) map.addSource("cmp-aoi-src", { type: "geojson", data: state.aoiGeojson });
  if (map.getSource("cmp-aoi-src") && !map.getLayer("cmp-aoi-line")) {
    map.addLayer({
      id: "cmp-aoi-line",
      type: "line",
      source: "cmp-aoi-src",
      paint: { "line-color": state.theme === "dark" ? "#94a3b8" : "#475569", "line-width": 1.3, "line-dasharray": [4, 4], "line-opacity": 0.55 },
    });
  }
  syncCompareLayers();
}

function syncCompareLayers() {
  const map = state.cmp.map;
  if (!map || !state.compare) return;
  if (map.getLayer("cmp-sim-layer")) {
    map.setLayoutProperty("cmp-sim-layer", "visibility", state.groupAnalysis && state.mode === "similarity" ? "visible" : "none");
    map.setPaintProperty("cmp-sim-layer", "raster-opacity", state.opacity);
  }
  if (map.getLayer("cmp-pca-layer")) {
    map.setLayoutProperty("cmp-pca-layer", "visibility", state.groupAnalysis && state.mode === "pca" ? "visible" : "none");
    map.setPaintProperty("cmp-pca-layer", "raster-opacity", state.opacity);
  }
  if (map.getLayer("cmp-aoi-line")) map.setLayoutProperty("cmp-aoi-line", "visibility", state.groupContext ? "visible" : "none");
  const pcaOther = state.mode === "pca";
  el.cmpLegend.classList.toggle("hidden", pcaOther);
  if (pcaOther) el.cmpTitle.textContent = `${MODELS[state.cmp.model || otherModel()].label} PCA (RGB)`;
}

function syncCameras(from, to) {
  if (state.cmp.syncing || !from || !to) return;
  state.cmp.syncing = true;
  to.jumpTo({ center: from.getCenter(), zoom: from.getZoom(), bearing: from.getBearing(), pitch: from.getPitch() });
  state.cmp.syncing = false;
}

function ensureCompareMap() {
  if (state.cmp.map) return state.cmp.map;
  const cmap = new maplibregl.Map({
    container: "map-compare",
    style: BASEMAPS[state.theme],
    center: state.map.getCenter(),
    zoom: state.map.getZoom(),
    minZoom: 5,
    maxZoom: 16,
    attributionControl: { compact: true, customAttribution: EMBEDDING_ATTRIBUTION },
  });
  state.cmp.map = cmap;
  cmap.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  cmap.on("style.load", attachCompareLayers);
  cmap.on("error", logMapErrors);
  cmap.once("load", () => collapseCompactAttribution(cmap));
  cmap.on("move", () => syncCameras(cmap, state.map));
  state.map.on("move", () => syncCameras(state.map, cmap));
  cmap.on("click", (ev) => onMapClick(ev, cmap));
  cmap.on("mousemove", handleMouseMove);
  return cmap;
}

function setCompare(on) {
  state.compare = Boolean(on);
  el.chkCompare.checked = state.compare;
  el.mapWrap.classList.toggle("split", state.compare);
  el.compareControls.classList.toggle("hidden", !state.compare);
  el.cmpPane.classList.toggle("hidden", !state.compare);
  el.mainTitle.classList.toggle("hidden", !state.compare);
  if (state.compare) {
    state.cmp.model = otherModel();
    if (state.opMode !== "single" || state.fewShotMode !== "single") {
      state.opMode = "single";
      state.fewShotMode = "single";
      syncFewShotUI();
      syncOpModeUI();
      configureSliderRangeForMetric(state.metric, true);
    }
    ensureCompareMap();
    el.mainTitle.textContent = `${MODELS[state.model].label} ${MODELS[state.model].dims}-D`;
  } else {
    state.cmp.simGrid = null;
    state.cmp.ranksPrimary = null;
    state.cmp.ranksOther = null;
  }
  syncModelUI();
  syncScoreDetails();
  requestAnimationFrame(() => {
    state.map?.resize();
    if (state.map) collapseCompactAttribution(state.map);
    if (state.cmp.map) {
      state.cmp.map.resize();
      syncCameras(state.map, state.cmp.map);
      collapseCompactAttribution(state.cmp.map);
    }
  });
  updateExploratoryState();
}

async function applyArithPreset(presetKey) {
  const cube = await ensureYearLoaded(state.year);
  if (!cube || !state.meta) return;
  const sample = (lon, lat, label, sign) => {
    const s = sampleVectorFromCube(gridOf(cube), lon, lat, false);
    return s ? { sign, lon, lat, label, vector: s.vector, model: cube.model, year: cube.year } : null;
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

const EMBEDDING_ATTRIBUTION =
  "Embeddings: AlphaEarth © Google &amp; Google DeepMind (CC-BY 4.0) · " +
  '<a href="https://geotessera.org/about" target="_blank" rel="noopener">TESSERA v1.1</a> (Feng et al. 2025, CC0)';

// Replacing an image overlay cancels its pending load; MapLibre reports that cancel as an
// AbortError "error" event. Real errors are still logged.
function logMapErrors(ev) {
  const err = ev && ev.error;
  if (err && err.name === "AbortError") return;
  console.error(err || ev);
}

// A compact attribution starts expanded; on small panes collapse it to its (i) button after load
function collapseCompactAttribution(map) {
  const attrib = map.getContainer().querySelector(".maplibregl-ctrl-attrib.maplibregl-compact");
  if (attrib && map.getContainer().clientWidth <= 640) {
    attrib.classList.remove("maplibregl-compact-show");
    attrib.removeAttribute("open");
  }
}

function onMapClick(ev, mapInstance) {
  const map = mapInstance || state.map;
  const lmHits = map.getLayer("landmark-samples-circle")
    ? map.queryRenderedFeatures(ev.point, { layers: ["landmark-samples-circle"] })
    : [];
  const baseFeatures = map
    .queryRenderedFeatures(ev.point)
    .filter((f) => !["landmark-samples-circle", "estonia-aoi-line", "cmp-aoi-line"].includes(f.layer?.id));
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));

  // Shift+Click in Single-Year mode auto-promotes to Few-Shot multi-reference (not in compare mode)
  if (state.opMode === "single" && ev.originalEvent?.shiftKey && state.fewShotMode !== "multi" && !state.compare) {
    state.fewShotMode = "multi";
    if (state.query && state.query.vector && state.query.model === state.model && state.fewShotPoints.length === 0) {
      const top = decodeVectorPrototypes(state.query.vector)[0];
      state.fewShotPoints.push({
        uid: ++state.fewShotSeq,
        model: state.model,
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
    attributionControl: { customAttribution: EMBEDDING_ATTRIBUTION },
  });
  state.map = map;

  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new maplibregl.ScaleControl({ maxWidth: 120, unit: "metric" }), "bottom-left");

  map.on("style.load", () => {
    attachMapLayers();
    syncLayerVisibilityAndOpacity();
  });

  map.on("click", (ev) => onMapClick(ev, map));
  map.on("error", logMapErrors);
  map.once("load", () => collapseCompactAttribution(map));

  map.on("mousemove", handleMouseMove);
  map.on("zoomend", updateHiresButtonState);

  // Model selector & compare mode
  el.modelSwitch.addEventListener("click", async (ev) => {
    const btn = ev.target.closest(".seg-btn");
    if (btn && !btn.disabled) await setModel(btn.dataset.model);
  });
  el.chkCompare.addEventListener("change", async () => {
    setCompare(el.chkCompare.checked);
    if (state.compare) {
      setStatus("loading", `Compare mode: loading ${MODELS[otherModel()].label}…`);
      if (state.query) await runQueryAt(state.query.lon, state.query.lat, state.query.label, state.query.mapFeatures);
      else setStatus("ready", "Compare mode: click the map to compute both heatmaps");
    } else {
      if (state.cmp.marker) {
        state.cmp.marker.remove();
        state.cmp.marker = null;
      }
      syncLayerVisibilityAndOpacity();
    }
  });
  el.compareView.addEventListener("change", () => {
    state.compareView = el.compareView.value;
    renderCompare();
  });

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
    // Compare mode is a single-year similarity view: other operations leave it
    if (state.compare && state.opMode !== "single") setCompare(false);
    syncOpModeUI();
    configureSliderRangeForMetric(activeMetricKey(), true);
    await rerunCurrentOperation();
    updateHiresButtonState();
    updateExploratoryState();
  });

  el.yearSelect.addEventListener("change", async () => {
    state.year = parseInt(el.yearSelect.value, 10);
    syncScoreDetails();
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

  el.metricPanel.addEventListener("toggle", syncMetricPanel);
  el.metricVectors.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".seg-btn");
    if (!btn) return;
    state.metricVectors = btn.dataset.vectors;
    el.metricVectors.querySelectorAll(".seg-btn").forEach((b) => {
      b.classList.toggle("active", b === btn);
      b.setAttribute("aria-pressed", b === btn ? "true" : "false");
    });
    syncMetricPanel();
  });

  // Few-Shot multi-reference wiring
  el.fewshotModeGroup.addEventListener("click", async (ev) => {
    const btn = ev.target.closest(".seg-btn");
    if (!btn || btn.dataset.fs === state.fewShotMode) return;
    state.fewShotMode = btn.dataset.fs;
    if (state.fewShotMode === "multi" && state.compare) setCompare(false);
    if (state.fewShotMode === "multi" && state.fewShotPoints.length === 0 && state.query?.vector && state.query.model === state.model) {
      const top = decodeVectorPrototypes(state.query.vector)[0];
      state.fewShotPoints.push({
        uid: ++state.fewShotSeq,
        model: state.model,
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
      MODELS.aef.prototypes = boot.prototypes || [];
      const tess = boot.models?.tessera;
      if (tess) {
        MODELS.tessera.years = tess.available_years || [];
        MODELS.tessera.sizeHint = tess.size_hint || "";
      }
    }
    // TESSERA is offered only when this build carries its cubes; it is fetched lazily on first use
    el.modelSwitch.querySelector('[data-model="tessera"]').disabled = !MODELS.tessera.years.length || isFileProtocol;
    el.chkCompare.disabled = !MODELS.tessera.years.length || isFileProtocol;
    syncModelUI();

    if (state.meta) {
      el.metaGridInfo.innerHTML =
        `<strong>Grid:</strong> ${state.meta.width}&times;${state.meta.height} cells (~${Math.round(state.meta.ground_resolution_m)} m, EPSG:3857). ` +
        `AlphaEarth 64-D: 2018/2021/2025, n=${MODELS.aef.prototypes.length} prototypes. ` +
        `TESSERA v1.1 128-D: ${MODELS.tessera.years.join("/") || "—"} (same cells, own prototype bank).`;
    }

    if (!isFileProtocol && state.meta) {
      await ensureYearLoaded(CANONICAL.year, "aef");
    }

    const onReady = () => {
      if (isFileProtocol && !state.cubes.aef[CANONICAL.year]) state.mode = "pca";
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

      if (state.cubes.aef[CANONICAL.year]) {
        setStatus("ready", `Ready — 8 operations & ${MODELS.aef.prototypes.length} prototypes loaded!`);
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
