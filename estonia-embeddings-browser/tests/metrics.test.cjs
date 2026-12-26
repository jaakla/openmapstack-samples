// Run in the sample folder: node --test tests/metrics.test.cjs
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const { gunzipSync } = require("node:zlib");
const M = require("../web/metrics.js");

const AEF_LUT = Float32Array.from({ length: 256 }, (_, i) => (i === 0 ? 0 : ((i - 128) / 127.5) ** 2 * Math.sign(i - 128)));
const LINEAR_LUT = Float32Array.from({ length: 256 }, (_, i) => (i === 0 ? 0 : (i - 128) / 127));
// Integers as they are, for fixtures that can be checked by hand
const INT_LUT = Float32Array.from({ length: 256 }, (_, i) => i - 128);

const cubeOf = (rows, lut = INT_LUT) => ({ data: Int8Array.from(rows.flat()), dims: rows[0].length, lut });
const overlapsOf = (r) => r.overlaps.map((o) => o.count);

// percentileRanks as it was in app.js before it moved to metrics.js
function oldPercentileRanks(field) {
  const n = field.length;
  const vals = [];
  for (let i = 0; i < n; i++) if (!Number.isNaN(field[i])) vals.push(field[i]);
  const sorted = Float32Array.from(vals).sort();
  const m = sorted.length;
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const v = field[i];
    if (Number.isNaN(v)) {
      out[i] = NaN;
      continue;
    }
    let lo = 0;
    let hi = m;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (sorted[mid] < v) lo = mid + 1;
      else hi = mid;
    }
    out[i] = m > 1 ? lo / (m - 1) : 1;
  }
  return { ranks: out, sorted };
}

test("unit vectors: the three metrics rank alike, ties included", () => {
  // All of length 5 (3-4-5 triangles), so exact in binary; cells 1 and 4 tie, cells 2 and 5 tie
  const cube = cubeOf([[5, 0], [4, 3], [3, 4], [0, 5], [4, -3], [3, -4], [-5, 0]]);
  for (const unit of [false, true]) {
    const r = M.compareMetrics(cube, [5, 0], { unit, k: 4 });
    for (const key of ["cosine", "l2", "ip"]) assert.deepEqual(r.top[key], [0, 1, 4, 2], `${key} unit=${unit}`);
    assert.deepEqual(overlapsOf(r), [4, 4, 4]);
  }
});

test("raw vectors of different length: the three metrics choose different neighbours", () => {
  // Against (2, 0): same direction but far, near but turned, long and turned
  const cube = cubeOf([[9, 0], [2, 1], [20, 20]]);
  const raw = M.compareMetrics(cube, [2, 0], { k: 1 });
  assert.deepEqual([raw.top.cosine, raw.top.l2, raw.top.ip], [[0], [1], [2]]);
  assert.deepEqual(overlapsOf(raw), [0, 0, 0]);
  const unit = M.compareMetrics(cube, [2, 0], { k: 1, unit: true });
  assert.deepEqual([unit.top.cosine, unit.top.l2, unit.top.ip], [[0], [0], [0]]);
});

test("a raw 3x3 mean is shorter than its unit version, and only L2 sees that", () => {
  // The mean of (4,3) and (4,-3) is (4,0), not (5,0)
  const mean = [4, 0];
  const cube = cubeOf([[5, 0], [4, 1]]);
  assert.deepEqual(M.compareMetrics(cube, mean, { k: 2 }).top.l2, [0, 1]); // both at distance 1: lower index
  assert.equal(M.l2([4, 1], mean), 1);
  assert.equal(M.l2([4, 1], [5, 0]), Math.SQRT2);
  assert.equal(M.cosine([4, 1], mean), M.cosine([4, 1], [5, 0]));
});

test("int8 AlphaEarth cell: the fast score is close to, but not equal to, the exact cosine", () => {
  const cube = cubeOf([[90, 90, 0, 0], [91, 90, 5, 0], [127, 0, 0, 0]], AEF_LUT);
  const cell = M.decodeCell(cube, 1);
  const unitQuery = M.normalize(M.decodeCell(cube, 0));
  const fast = M.fastCosine(cell, unitQuery);
  const exact = M.cosine(cell, unitQuery);
  assert.notEqual(M.norm(cell), 1);
  assert.notEqual(fast, exact);
  assert.ok(Math.abs(fast / M.norm(cell) - exact) < 1e-12);
});

test("missing and zero vectors", () => {
  const zero = [0, 0];
  for (const bad of [null, undefined, [], [NaN, 1], [Infinity, 1]]) {
    for (const f of [M.cosine, M.rawDot, M.l2, M.fastCosine]) assert.ok(Number.isNaN(f(bad, [1, 0])) && Number.isNaN(f([1, 0], bad)));
    assert.ok(Number.isNaN(M.norm(bad)));
    assert.equal(M.normalize(bad), null);
  }
  assert.ok(Number.isNaN(M.cosine(zero, [1, 0])));
  assert.equal(M.normalize(zero), null);
  assert.equal(M.rawDot(zero, [1, 0]), 0);
  assert.equal(M.l2(zero, [3, 4]), 5);
  assert.equal(M.rawDot([2, 0], [3, 0]), 6); // not clipped to 1
  assert.throws(() => M.cosine([1, 0], [1, 0, 0]), /dimensions/);

  // Cell 0 nodata, cell 1 zero, cell 2 the query's own cell: none is a candidate
  const cube = cubeOf([[-128, 0], [0, 0], [1, 0], [1, 1]]);
  assert.equal(M.decodeCell(cube, 0), null);
  assert.deepEqual([...M.cellNorms(cube)], [NaN, 0, 1, Math.SQRT2]);
  const r = M.compareMetrics(cube, [1, 0], { exclude: 2 });
  assert.equal(r.candidates, 1);
  assert.deepEqual(r.top, { cosine: [3], l2: [3], ip: [3] });
  assert.equal(M.compareMetrics(cube, zero), null);
  assert.equal(M.compareMetrics(cube, null), null);
  assert.equal(M.randomPairCosines(cubeOf([[1, 0], [0, 0]]), Float64Array.of(1, 0)).length, 0);
});

test("top-k: lower index wins a tie at the boundary; k is limited to the candidates", () => {
  assert.deepEqual(M.topK([1, 0, 1, NaN, 1, 0], 3), [1, 5, 0]);
  assert.deepEqual(M.topK([NaN, 2, 1], 100), [2, 1]);
  assert.deepEqual(M.topK([1, 2], 0), []);
  const r = M.compareMetrics(cubeOf([[1, 0], [2, 1], [3, 0], [0, 1]]), [1, 0], { exclude: 0 });
  assert.equal(r.k, 3);
  assert.deepEqual(overlapsOf(r), [3, 3, 3]);
});

test("percentiles: ties share the lower rank, NaN stays NaN, one value is 1", () => {
  const field = Float32Array.of(0.5, NaN, 0.25, 0.5, 1);
  const { ranks, sorted } = M.percentileRanks(field);
  assert.deepEqual([...ranks], [...Float32Array.of(1 / 3, NaN, 0, 1 / 3, 1)]);
  assert.equal(M.percentileOf(sorted, 0.4), 1 / 3);
  assert.equal(M.percentileOf(sorted, 5), 1);
  assert.equal(M.percentileOf(sorted, -5), 0);
  assert.ok(Number.isNaN(M.percentileOf(sorted, NaN)));
  assert.ok(Number.isNaN(M.percentileOf(new Float32Array(0), 1)));
  assert.deepEqual([...M.percentileRanks(Float32Array.of(NaN, 7)).ranks], [NaN, 1]);
});

test("summary, histogram and seeded pairs are reproducible", () => {
  assert.deepEqual(M.summary([1, NaN, 3]), { count: 2, min: 1, mean: 2, max: 3, sd: 1 });
  assert.equal(M.summary([]).count, 0);
  assert.deepEqual(M.histogram([0, 0.5, 1, NaN], 0, 1, 2), [1, 2]);
  const cube = cubeOf([[1, 0], [0, 1], [1, 1]]);
  const norms = M.cellNorms(cube);
  const a = M.randomPairCosines(cube, norms, { seed: 1, pairs: 50 });
  assert.deepEqual(a, M.randomPairCosines(cube, norms, { seed: 1, pairs: 50 }));
  assert.notDeepEqual(a, M.randomPairCosines(cube, norms, { seed: 2, pairs: 50 }));
  assert.ok(a.every((c) => c < 0.99)); // never a cell with itself
});

// The published 2025 cubes, read and scored here without the module, then compared with it
const GRID = 900 * 611;
const REAL = [
  { name: "aef", dims: 64, lut: AEF_LUT, valid: 549900 },
  { name: "tessera", dims: 128, lut: LINEAR_LUT, valid: 453790 },
];
for (const { name, dims, lut, valid } of REAL) {
  test(`real 2025 ${name} cube`, () => {
    const chw = gunzipSync(readFileSync(path.join(__dirname, `../data/derived/estonia_${name}_2025.bin.gz`)));
    assert.equal(chw.length, GRID * dims);
    const data = new Int8Array(chw.length);
    for (let b = 0; b < dims; b++) for (let p = 0; p < GRID; p++) data[p * dims + b] = (chw[b * GRID + p] << 24) >> 24;
    const cube = { data, dims, lut };

    const own = 330 * 900 + 500; // an inland cell with data in both models
    const at = (p, b) => lut[data[p * dims + b] + 128];
    let qLen = 0;
    for (let b = 0; b < dims; b++) qLen += at(own, b) ** 2;
    qLen = Math.sqrt(qLen);
    const rows = [];
    const field = new Float32Array(GRID).fill(NaN);
    let shortest = Infinity;
    let longest = 0;
    let count = 0;
    let worst = 0;
    for (let p = 0; p < GRID; p++) {
      if (data[p * dims] === -128) continue;
      let dot = 0;
      let sq = 0;
      let d2 = 0;
      for (let b = 0; b < dims; b++) {
        const x = at(p, b);
        const q = at(own, b);
        dot += x * q;
        sq += x * x;
        d2 += (x - q) ** 2;
      }
      const len = Math.sqrt(sq);
      count++;
      shortest = Math.min(shortest, len);
      longest = Math.max(longest, len);
      field[p] = Math.max(-1, Math.min(1, dot / qLen));
      worst = Math.max(worst, Math.abs(field[p] - dot / (len * qLen)));
      if (p !== own) rows.push({ p, cosine: 1 - dot / (len * qLen), l2: Math.sqrt(d2), ip: -dot });
    }
    assert.equal(count, valid);
    assert.ok(shortest > 0.98 && longest < 1.02, `lengths ${shortest}..${longest}`);
    assert.ok(worst > 0 && worst < 0.01, `fast score differs from exact cosine by at most ${worst}`);

    const stats = M.summary(M.cellNorms(cube));
    assert.equal(stats.count, valid);
    assert.ok(Math.abs(stats.min - shortest) < 1e-12 && Math.abs(stats.max - longest) < 1e-12);

    const raw = M.compareMetrics(cube, M.decodeCell(cube, own), { exclude: own });
    assert.equal(raw.candidates, valid - 1);
    assert.equal(raw.k, 100);
    for (const key of ["cosine", "l2", "ip"]) {
      const expected = rows.sort((a, b) => a[key] - b[key] || a.p - b.p).slice(0, 100).map((r) => r.p);
      assert.deepEqual(raw.top[key], expected, key);
    }
    const unit = M.compareMetrics(cube, M.decodeCell(cube, own), { exclude: own, unit: true });
    assert.deepEqual(overlapsOf(unit), [100, 100, 100]);

    assert.deepEqual(M.percentileRanks(field), oldPercentileRanks(field));
  });
}
