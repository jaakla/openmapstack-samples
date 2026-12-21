/* Müra levik brauseris: ISO 9613-2, samad reeglid mis noise.py-s, kirjutatud eraldi (tõkete ümbris leitakse siin
   täpse pinualgoritmiga). Koordinaadid on meetrites plaani keskpunkti suhtes, z = kõrgus miinus 50 m. */
(function (root) {
  "use strict";
  const RAD = Math.PI / 180, GROUPS = ["mill", "elevator", "dryer", "bucket"];
  const SKIP_S = 1, SKIP_R = 1.5, OWN_WALL = 1.3;
  const pause = () => new Promise((r) => setTimeout(r, 0));

  class Noise {
    static async create(D, ground) {
      const n = new Noise(), { unpack } = root.Insolation;
      const [a, cut, vol, silo, w0, w1] = await Promise.all([unpack(D.a, Uint16Array), unpack(D.cut, Uint16Array), unpack(D.vol, Int16Array), unpack(D.silo, Uint16Array), unpack(D.walls0, Float64Array), unpack(D.walls1, Float64Array)]);
      [n.x0, n.y1, n.nx, n.ny] = D.domain;
      Object.assign(n, { D, M: D.model, ground, a, cut, vol, silo, w0, w1, z: new Float32Array(a.length), T: new Float64Array(2000), H: new Float64Array(2000) });
      return n;
    }

    /* Hoonestus: silos/volumes = Väike kaar 33 uued mahutid/hooned, keep = plaaniala vanad hooned alles, boxes = kavandatavad hooned */
    scene({ silos, volumes, keep, boxes, floorHeight, parapet }) {
      const { a, cut, vol, silo, z, nx, ny } = this;
      for (let i = 0; i < z.length; i++) { let h = a[i] + (volumes ? vol[i] : 0) - (keep ? 0 : cut[i]); if (silos && silo[i] > h) h = silo[i]; z[i] = h / 10; }
      const walls = [], src = volumes ? this.w1 : this.w0;
      const wall = (xa, ya, xb, yb, top, h) => { const l = Math.hypot(xb - xa, yb - ya), ux = (xb - xa) / l, uy = (yb - ya) / l; walls.push({ x: xa, y: ya, ux, uy, nx: uy, ny: -ux, l, top, h }); };
      for (let i = 0; i < src.length; i += 7) if (src[i + 6] === 0 || keep) wall(src[i], src[i + 1], src[i + 2], src[i + 3], src[i + 4], src[i + 5]);
      for (const b of boxes) {
        const top = b.base + b.floors * floorHeight + parapet, c = Noise.corners(b), ux = Math.sin(b.rot * RAD), uy = Math.cos(b.rot * RAD), r = Math.hypot(b.length, b.width) / 2;
        for (let k = 0; k < 4; k++) wall(...c[k], ...c[(k + 1) % 4], top, top - b.base);
        for (let j = Math.max(0, Math.floor(this.y1 - b.cy - r)); j <= Math.min(ny - 1, this.y1 - b.cy + r); j++) for (let i = Math.max(0, Math.floor(b.cx - r - this.x0)); i <= Math.min(nx - 1, b.cx + r - this.x0); i++) {
          const dx = this.x0 + i + 0.5 - b.cx, dy = this.y1 - j - 0.5 - b.cy;
          if (Math.abs(dx * ux + dy * uy) <= b.length / 2 && Math.abs(dx * uy - dy * ux) <= b.width / 2 && top > z[j * nx + i]) z[j * nx + i] = top;
        }
      }
      this.walls = walls; this.sources = volumes ? this.D.src1 : this.D.src0;
      for (const s of this.sources) s.hs = Math.max(s.z - this.ground(s.x, s.y), 0.5);
    }
    static corners(b) {
      const ux = Math.sin(b.rot * RAD), uy = Math.cos(b.rot * RAD), l = b.length / 2, w = b.width / 2;
      return [[1, 1], [1, -1], [-1, -1], [-1, 1]].map(([i, k]) => [b.cx + i * l * ux + k * w * uy, b.cy + i * l * uy - k * w * ux]);
    }
    height(x, y) { const i = Math.floor(x - this.x0), j = Math.floor(this.y1 - y); return i < 0 || j < 0 || i >= this.nx || j >= this.ny ? -1e6 : this.z[j * this.nx + i]; }

    /* Kavandatavate hoonete fassaadipunktid: iga u 6 m ja iga korrus, 1 m seinast */
    static facades(boxes, floorHeight) {
      const out = [];
      boxes.forEach((b, k) => {
        const c = Noise.corners(b);
        for (let q = 0; q < 4; q++) {
          const [xa, ya] = c[q], [xb, yb] = c[(q + 1) % 4], l = Math.hypot(xb - xa, yb - ya), ux = (xb - xa) / l, uy = (yb - ya) / l, m = Math.max(1, Math.floor(l / 6 + 0.5 + 1e-9));
          for (let i = 0; i < m; i++) { const s = (i + 0.5) / m * l; for (let f = 0; f < b.floors; f++) out.push({ k, f, x: xa + ux * s + uy, y: ya + uy * s - ux, z: b.base + f * floorHeight + 1.5, nx: uy, ny: -ux, w: l / m }); }
        }
      });
      return out;
    }

    /* Levikukadu A (dB). (x0, y0) on allikas või selle kujutis, w on peegeldav sein. */
    loss(s, x0, y0, dh, rx, ry, rz, hr, w) {
      const M = this.M, dz = rz - s.z, d = Math.sqrt(dh * dh + dz * dz), slope = dz / dh, ux = (rx - x0) / dh, uy = (ry - y0) / dh, T = this.T, H = this.H, { nx, ny, z } = this;
      let n = 1, ts = Infinity;
      T[0] = 0; H[0] = s.z;
      if (s.screen) {                    // müraekraan allika ümber
        let sx = ux, sy = uy;
        if (w) { const k = ux * w.nx + uy * w.ny; sx -= 2 * k * w.nx; sy -= 2 * k * w.ny; }
        for (let i = 0; i < s.screen.length; i++) {
          const a = s.screen[i], b = s.screen[(i + 1) % s.screen.length], ex = b[0] - a[0], ey = b[1] - a[1], ax = a[0] - s.x, ay = a[1] - s.y, det = sx * ey - sy * ex;
          if (Math.abs(det) < 1e-9) continue;
          const t = (ax * ey - ay * ex) / det, q = (ax * sy - ay * sx) / det;
          if (t > 0 && q >= 0 && q <= 1 && t < ts) ts = t;
        }
        if (ts >= dh - 1e-6 || s.top <= s.z + slope * ts + 1e-6) ts = Infinity;     // sama 1e-6 varu mis noise.py _hull-is
      }
      const put = (t, h) => {            // ülemine kumer ümbris
        while (n > 1 && (H[n - 1] - H[n - 2]) * (t - T[n - 1]) <= (h - H[n - 1]) * (T[n - 1] - T[n - 2])) n--;
        T[n] = t; H[n++] = h;
      };
      let px = x0 + ux * (SKIP_S + 0.5), py = y0 + uy * (SKIP_S + 0.5), line = s.z + slope * (SKIP_S + 0.5);
      for (let t = SKIP_S + 0.5; t < dh - SKIP_R; t += 1, px += ux, py += uy, line += slope) {
        if (ts <= t) { put(ts, s.top); ts = Infinity; }
        let x = px, y = py;
        if (w) { const g = (px - w.x) * w.nx + (py - w.y) * w.ny; if (g <= 1.2 && g >= -1.2) continue; if (g < 0) { x -= 2 * g * w.nx; y -= 2 * g * w.ny; } }
        const i = Math.floor(x - this.x0), j = Math.floor(this.y1 - y);
        if (i < 0 || j < 0 || i >= nx || j >= ny) continue;
        const h = z[j * nx + i];
        if (h > line + 1e-6) put(t, h);
      }
      if (ts < Infinity) put(ts, s.top);
      put(dh, rz);
      const spread = 20 * Math.log10(d) + 11 + M.alpha * d / 1000 - 10 * Math.log10(1 + (dh * dh + (s.hs - hr) ** 2) / (dh * dh + (s.hs + hr) ** 2));
      const soft = Math.max(0, 4.8 - (s.hs + hr) / d * (17 + 300 / d));
      if (n < 3) return spread + soft;
      const first = Math.hypot(T[1], H[1] - H[0]), last = Math.hypot(T[n - 1] - T[n - 2], H[n - 1] - H[n - 2]);
      let e = 0; for (let i = 2; i < n - 1; i++) e += Math.hypot(T[i] - T[i - 1], H[i] - H[i - 1]);
      const detour = Math.max(first + e + last - d, 1e-6), double = e > 0, r = (5 * M.lambda / e) ** 2, c3 = double ? (1 + r) / (1 / 3 + r) : 1;     // double = kaks või enam murdeserva, ükskõik kui lähestikku
      const met = Math.exp(-Math.sqrt(first * last * d / (2 * detour)) / 2000);
      return spread + Math.max(soft, Math.min(10 * Math.log10(3 + M.c2 / M.lambda * c3 * detour * met), double ? 25 : 20));
    }

    /* Energiad allikarühmade kaupa. rows = {nx, ny, x0, y1, step}, kui punktid on korrapärases võrgus (read põhjast lõunasse). mask[i] = 0 jätab punkti vahele. */
    async run(X, Y, Z, { rows, mask, token, progress } = {}) {
      const N = X.length, out = Object.fromEntries(GROUPS.map((g) => [g, new Float32Array(N)])), hr = new Float32Array(N);
      for (let i = 0; i < N; i++) hr[i] = Math.max(Z[i] - this.ground(X[i], Y[i]), 0.5);
      let due = performance.now() + 14, done = 0;
      const rest = async (p) => { if (performance.now() < due) return true; if (progress) progress(p); await pause(); due = performance.now() + 14; return !(token && token.dead); };
      for (const s of this.sources) {
        const E = out[s.group];
        for (let i = 0; i < N; i++) {
          if (mask && !mask[i]) continue;
          if (!(i & 127) && !(await rest((done + 0.6 * i / N) / this.sources.length))) return null;
          const dh = Math.max(Math.hypot(X[i] - s.x, Y[i] - s.y), 0.5);
          E[i] += 10 ** ((s.lwa - this.loss(s, s.x, s.y, dh, X[i], Y[i], Z[i], hr[i], null)) / 10);
        }
        for (let q = 0; q < this.walls.length; q++) {
          if (!(q & 7) && !(await rest((done + 0.6 + 0.4 * q / this.walls.length) / this.sources.length))) return null;
          const w = this.walls[q], f = (s.x - w.x) * w.nx + (s.y - w.y) * w.ny;
          if (f < 0.3) continue;
          const x0 = s.x - 2 * f * w.nx, y0 = s.y - 2 * f * w.ny;
          const one = (i) => {
            if (mask && !mask[i]) return;
            const rf = (X[i] - w.x) * w.nx + (Y[i] - w.y) * w.ny; if (rf <= OWN_WALL) return;
            const u = f / (f + rf), pz = s.z + (Z[i] - s.z) * u; if (pz >= w.top || pz <= w.top - w.h) return;
            const p = (x0 + (X[i] - x0) * u - w.x) * w.ux + (y0 + (Y[i] - y0) * u - w.y) * w.uy; if (p <= 0 || p >= w.l) return;
            const dh = Math.hypot(X[i] - x0, Y[i] - y0), d = Math.sqrt(dh * dh + (Z[i] - s.z) ** 2);
            if ((Math.min(w.l, w.h) * (f + rf) / d) ** 2 <= 2 * this.M.lambda * u * (1 - u) * d || s.lwa - 20 * Math.log10(d) - 9 <= 15) return;
            E[i] += 10 ** ((s.lwa - this.M.rho - this.loss(s, x0, y0, dh, X[i], Y[i], Z[i], hr[i], w)) / 10);
          };
          if (!rows) { for (let i = 0; i < N; i++) one(i); continue; }
          // peegelduskiil: kujutisallikast läbi seina otste; igas võrgureas üks vahemik
          const ax = w.x - x0, ay = w.y - y0, bx = ax + w.ux * w.l, by = ay + w.uy * w.l;
          for (let j = 0; j < rows.ny; j++) {
            const y = rows.y1 - j * rows.step - y0;
            let lo = -Infinity, hi = Infinity;
            const cut = (a, b) => { if (Math.abs(a) < 1e-12) { if (b < 0) hi = -Infinity; } else if (a > 0) lo = Math.max(lo, -b / a); else hi = Math.min(hi, -b / a); };    // a*x + b >= 0
            cut(-ay, ax * y); cut(by, -bx * y); cut(w.nx, y * w.ny - f - OWN_WALL);
            const i0 = Math.max(0, Math.ceil((lo + x0 - rows.x0) / rows.step - 1e-6)), i1 = Math.min(rows.nx - 1, Math.floor((hi + x0 - rows.x0) / rows.step + 1e-6));
            for (let i = i0; i <= i1; i++) one(j * rows.nx + i);
          }
        }
        done++;
      }
      return out;
    }

    weights(scenario) {
      const [time, state] = scenario.split("_"), ev = this.M.evening, cut = { dryer: 1, base: 0, mitigated: 10 ** (-this.M.mitigation / 10) }[state];
      return time === "day" ? [ev, ev * Math.sqrt(10), ev * cut, ev * 14 / 16 * cut] : [1, 0, cut, 0.7 * cut];
    }
    level(E, scenario, out) {
      const [a, b, c, d] = this.weights(scenario), n = E.mill.length, L = out || new Float32Array(n);
      for (let i = 0; i < n; i++) L[i] = 10 * Math.log10(a * E.mill[i] + b * E.elevator[i] + c * E.dryer[i] + d * E.bucket[i] + 1e-3);
      return L;
    }
  }

  /* Samatasemepind ruumivõrgus (marssivad tetraeedrid). val[k * ny * nx + j * nx + i]; at(i, j, k) -> [x, y, z] */
  function isosurface(val, nx, ny, nz, iso, at) {
    const pos = [], C = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], TET = [[0, 5, 1, 6], [0, 1, 2, 6], [0, 2, 3, 6], [0, 3, 7, 6], [0, 7, 4, 6], [0, 4, 5, 6]];
    const P = new Array(8), V = new Float64Array(8);
    const mix = (a, b) => { const t = (iso - V[a]) / (V[b] - V[a]), p = P[a], q = P[b]; pos.push(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, p[2] + (q[2] - p[2]) * t); };
    for (let k = 0; k < nz - 1; k++) for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      let above = 0;
      for (let c = 0; c < 8; c++) { V[c] = val[(k + C[c][2]) * ny * nx + (j + C[c][1]) * nx + i + C[c][0]]; if (V[c] > iso) above++; }
      if (!above || above === 8) continue;
      for (let c = 0; c < 8; c++) P[c] = at(i + C[c][0], j + C[c][1], k + C[c][2]);
      for (const t of TET) {
        const hi = t.filter((c) => V[c] > iso), lo = t.filter((c) => V[c] <= iso);
        if (hi.length === 1) for (const c of lo) mix(hi[0], c);
        else if (hi.length === 3) for (const c of hi) mix(lo[0], c);
        else if (hi.length === 2) { mix(hi[0], lo[0]); mix(hi[0], lo[1]); mix(hi[1], lo[1]); mix(hi[0], lo[0]); mix(hi[1], lo[1]); mix(hi[1], lo[0]); }
      }
    }
    return new Float32Array(pos);
  }
  root.NoiseModel = { Noise, isosurface, GROUPS };
})(typeof window !== "undefined" ? window : globalThis);
