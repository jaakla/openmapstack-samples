/* Vector metrics, rankings and diagnostics for int8 embedding cubes.
 * Pure functions without DOM or state: a classic script (window.EmbeddingMetrics) that Node can also require().
 *
 * Conventions
 * - A cube is { data: Int8Array (pixel-major), dims, lut: Float32Array(256) }; first band -128 = nodata.
 * - A vector is missing when it is null, empty or has a non-finite value: every metric is then NaN.
 * - A zero vector has no direction: its cosine is NaN (never 0), but its raw dot product and L2 are defined.
 * - The raw dot product is never clamped.
 * - Rankings are ascending (smallest distance first); equal values are ordered by the lower cell index.
 * - Percentiles: equal values share the lower rank, rank / (valid values - 1).
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.EmbeddingMetrics = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const NODATA = -128;

  // The three distances of the diagnostics: all ascending, so a smaller value is a closer match
  const DISTANCES = {
    cosine: { label: "Cosine distance", formula: "1 − a·b / (|a||b|)" },
    l2: { label: "L2 distance", formula: "|a − b|" },
    ip: { label: "Negative inner product", formula: "−a·b" },
  };
  const PAIRS = [
    ["cosine", "l2"],
    ["cosine", "ip"],
    ["l2", "ip"],
  ];

  function isMissing(v) {
    if (!v || !v.length) return true;
    for (let i = 0; i < v.length; i++) if (!Number.isFinite(v[i])) return true;
    return false;
  }

  function checkPair(a, b) {
    if (isMissing(a) || isMissing(b)) return false;
    if (a.length !== b.length) throw new Error(`Vectors of ${a.length} and ${b.length} dimensions cannot be compared`);
    return true;
  }

  function rawDot(a, b) {
    if (!checkPair(a, b)) return NaN;
    let s = 0;
    for (let i = 0; i < a.length; i++) s += a[i] * b[i];
    return s;
  }

  function norm(a) {
    return Math.sqrt(rawDot(a, a));
  }

  function l2(a, b) {
    if (!checkPair(a, b)) return NaN;
    let s = 0;
    for (let i = 0; i < a.length; i++) s += (a[i] - b[i]) * (a[i] - b[i]);
    return Math.sqrt(s);
  }

  // Bounded to [-1, 1] only against floating-point rounding; the exact value never leaves that range
  function cosine(a, b) {
    const n = norm(a) * norm(b);
    return n > 0 ? Math.max(-1, Math.min(1, rawDot(a, b) / n)) : NaN;
  }

  // Unit-length copy, or null when the vector is missing or zero
  function normalize(a) {
    const n = norm(a);
    return n > 0 ? Float64Array.from(a, (x) => x / n) : null;
  }

  // Decoded, not normalized vector of one cell; null for nodata
  function decodeCell(cube, index) {
    const { data, dims, lut } = cube;
    const base = index * dims;
    if (data[base] === NODATA) return null;
    const v = new Float64Array(dims);
    for (let b = 0; b < dims; b++) v[b] = lut[data[base + b] + 128];
    return v;
  }

  // The score behind the map: the stored cell times a unit query, limited to [-1, 1]. It equals the
  // cosine only for a cell of length exactly 1.
  function fastCosine(cell, unitQuery) {
    const d = rawDot(cell, unitQuery);
    return Number.isNaN(d) ? NaN : Math.max(-1, Math.min(1, d));
  }

  // Number of sorted values below v
  function lowerBound(sorted, v) {
    let lo = 0;
    let hi = sorted.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (sorted[mid] < v) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  function sortedValid(field) {
    return Float32Array.from(field.filter((v) => !Number.isNaN(v))).sort();
  }

  // Percentile rank in [0, 1] of any value among sorted values
  function percentileOf(sorted, v) {
    if (Number.isNaN(v) || !sorted.length) return NaN;
    return sorted.length > 1 ? Math.min(1, lowerBound(sorted, v) / (sorted.length - 1)) : 1;
  }

  // Percentile rank in [0, 1] of every valid value (NaN stays NaN); ties share the lower rank.
  function percentileRanks(field) {
    const sorted = sortedValid(field);
    return { ranks: Float32Array.from(field, (v) => percentileOf(sorted, v)), sorted };
  }

  // Indices of the k smallest values, nearest first. NaN is never a candidate.
  function topK(values, k) {
    const idx = [];
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      if (Number.isNaN(v) || k < 1) continue;
      if (idx.length === k && v >= values[idx[k - 1]]) continue; // a tie keeps the lower index
      let j = idx.length < k ? idx.length : k - 1;
      while (j > 0 && values[idx[j - 1]] > v) {
        idx[j] = idx[j - 1];
        j--;
      }
      idx[j] = i;
    }
    return idx;
  }

  function overlapCount(a, b) {
    const set = new Set(a);
    return b.reduce((n, i) => n + (set.has(i) ? 1 : 0), 0);
  }

  // Ranks the same candidates by the three distances. query = the decoded (not normalized) query vector;
  // unit = scale query and cells to length 1 first. Candidates are the cells with data and a non-zero
  // vector, without `exclude` (the query's own cell).
  function compareMetrics(cube, query, { unit = false, exclude = -1, k = 100 } = {}) {
    const { data, dims: D, lut } = cube;
    if (query && query.length !== D) throw new Error(`Query of ${query.length} dimensions does not fit a ${D}-D cube`);
    const qNorm = norm(query);
    if (!(qNorm > 0)) return null;
    const q = unit ? normalize(query) : Float64Array.from(query);
    const qLen = unit ? 1 : qNorm;
    const n = Math.floor(data.length / D);
    const dist = {};
    for (const key of Object.keys(DISTANCES)) dist[key] = new Float64Array(n).fill(NaN);
    let candidates = 0;
    for (let p = 0; p < n; p++) {
      const base = p * D;
      if (p === exclude || data[base] === NODATA) continue;
      let sq = 0;
      for (let b = 0; b < D; b++) {
        const x = lut[data[base + b] + 128];
        sq += x * x;
      }
      if (sq === 0) continue;
      const len = Math.sqrt(sq);
      const scale = unit ? 1 / len : 1;
      let dot = 0;
      let d2 = 0;
      for (let b = 0; b < D; b++) {
        const x = lut[data[base + b] + 128] * scale;
        dot += x * q[b];
        d2 += (x - q[b]) * (x - q[b]);
      }
      dist.cosine[p] = 1 - dot / (unit ? 1 : len * qLen);
      dist.l2[p] = Math.sqrt(d2);
      dist.ip[p] = -dot;
      candidates++;
    }
    const kUsed = Math.min(k, candidates);
    const top = {};
    for (const key of Object.keys(DISTANCES)) top[key] = topK(dist[key], kUsed);
    const overlaps = PAIRS.map(([a, b]) => ({ a, b, count: overlapCount(top[a], top[b]) }));
    return { k: kUsed, candidates, unit, queryNorm: qNorm, top, overlaps };
  }

  // Count, min, mean, max and (population) standard deviation of the non-NaN values
  function summary(values) {
    let count = 0;
    let min = Infinity;
    let max = -Infinity;
    let mean = 0;
    let m2 = 0;
    for (const v of values) {
      if (Number.isNaN(v)) continue;
      count++;
      if (v < min) min = v;
      if (v > max) max = v;
      const d = v - mean;
      mean += d / count;
      m2 += d * (v - mean);
    }
    return count ? { count, min, mean, max, sd: Math.sqrt(m2 / count) } : { count, min: NaN, mean: NaN, max: NaN, sd: NaN };
  }

  function histogram(values, min, max, bins) {
    const counts = new Array(bins).fill(0);
    const range = max - min || 1;
    for (const v of values) {
      if (!Number.isNaN(v)) counts[Math.max(0, Math.min(bins - 1, Math.floor(((v - min) / range) * bins)))]++;
    }
    return counts;
  }

  // Vector length of every cell; NaN for nodata
  function cellNorms(cube) {
    const { data, dims: D, lut } = cube;
    const out = new Float64Array(Math.floor(data.length / D)).fill(NaN);
    for (let p = 0; p < out.length; p++) {
      const base = p * D;
      if (data[base] === NODATA) continue;
      let sq = 0;
      for (let b = 0; b < D; b++) {
        const x = lut[data[base + b] + 128];
        sq += x * x;
      }
      out[p] = Math.sqrt(sq);
    }
    return out;
  }

  // Small seeded generator (mulberry32), uniform in [0, 1)
  function seededRandom(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // Exact cosine of `pairs` random pairs of two different cells, drawn with replacement from the cells
  // that have a direction (norm > 0). Same seed, same sample. Empty with fewer than two such cells.
  function randomPairCosines(cube, norms, { seed = 42, pairs = 20000 } = {}) {
    const cells = [];
    for (let p = 0; p < norms.length; p++) if (norms[p] > 0) cells.push(p);
    if (cells.length < 2) return new Float64Array(0);
    const random = seededRandom(seed);
    return Float64Array.from({ length: pairs }, () => {
      const i = Math.floor(random() * cells.length);
      const j = (i + 1 + Math.floor(random() * (cells.length - 1))) % cells.length;
      return cosine(decodeCell(cube, cells[i]), decodeCell(cube, cells[j]));
    });
  }

  return {
    DISTANCES,
    isMissing,
    rawDot,
    norm,
    l2,
    cosine,
    normalize,
    decodeCell,
    fastCosine,
    sortedValid,
    percentileOf,
    percentileRanks,
    topK,
    overlapCount,
    compareMetrics,
    summary,
    histogram,
    cellNorms,
    seededRandom,
    randomPairCosines,
  };
});
