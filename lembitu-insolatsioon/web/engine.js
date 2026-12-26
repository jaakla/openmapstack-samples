/* Insolatsiooni arvutustuum brauseris. Sama reeglistik mis solar.py-s, kirjutatud eraldi;
   vaade võrdleb avamisel mõlema tulemusi. Koordinaadid on meetrites plaani keskpunkti suhtes
   (x ida, y võrgu põhi, z kõrgus), asimuudid kaardivõrgu järgi. */
(function (root) {
  "use strict";
  const RAD = Math.PI / 180, DEG = 180 / Math.PI;

  async function unpack(text, Type) {
    const bin = atob(text), raw = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) raw[i] = bin.charCodeAt(i);
    const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"));
    return new Type(await new Response(stream).arrayBuffer());
  }

  function sunPosition(ms, lat, lon) {
    const jd = ms / 86400000 + 2440587.5, t = (jd - 2451545) / 36525;
    const l0 = 280.46646 + t * (36000.76983 + 0.0003032 * t);
    const m = (357.52911 + t * (35999.05029 - 0.0001537 * t)) * RAD;
    const c = (1.914602 - t * (0.004817 + 0.000014 * t)) * Math.sin(m) + (0.019993 - 0.000101 * t) * Math.sin(2 * m) + 0.000289 * Math.sin(3 * m);
    const om = (125.04 - 1934.136 * t) * RAD;
    const lam = (l0 + c - 0.00569 - 0.00478 * Math.sin(om)) * RAD;
    const eps = (23.439291 - 0.0130042 * t + 0.00256 * Math.cos(om)) * RAD;
    const ra = Math.atan2(Math.cos(eps) * Math.sin(lam), Math.cos(lam)), dec = Math.asin(Math.sin(eps) * Math.sin(lam));
    const gmst = (280.46061837 + 360.98564736629 * (jd - 2451545)) % 360;
    const h = (gmst + lon) * RAD - ra, phi = lat * RAD;
    const el = Math.asin(Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.cos(h));
    const az = Math.atan2(-Math.sin(h), Math.tan(dec) * Math.cos(phi) - Math.sin(phi) * Math.cos(h));
    return { el: el * DEG, az: ((az * DEG) % 360 + 360) % 360 };
  }

  const fmt = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Tallinn", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  function midnight(date) {            // kohaliku kesköö UTC-aeg (suve- ja talveaeg arvesse võetud)
    const noon = Date.parse(date + "T12:00:00Z"), [h, mi] = fmt.format(noon).split(":").map(Number);
    return Date.parse(date + "T00:00:00Z") - ((h - 12) * 60 + mi) * 60000;
  }
  const angDiff = (a, b) => Math.abs((((a - b + 180) % 360) + 360) % 360 - 180);

  // Poolsirge ja pööratud risttahuka lõikumine: kõrgus, kus kiir siseneb (Infinity, kui mööda läheb).
  function entry(px, py, pz, sx, sy, tan, b) {
    const ox = px - b.cx, oy = py - b.cy;
    let t0 = 0, t1 = Infinity;
    let o = ox * b.ux + oy * b.uy, d = sx * b.ux + sy * b.uy;
    if (Math.abs(d) < 1e-9) d = 1e-9;
    let p = (-b.hl - o) / d, q = (b.hl - o) / d;
    if (p > q) { const s = p; p = q; q = s; }
    if (p > t0) t0 = p; if (q < t1) t1 = q;
    if (t1 <= t0) return Infinity;
    o = ox * b.uy - oy * b.ux; d = sx * b.uy - sy * b.ux;
    if (Math.abs(d) < 1e-9) d = 1e-9;
    p = (-b.hw - o) / d; q = (b.hw - o) / d;
    if (p > q) { const s = p; p = q; q = s; }
    if (p > t0) t0 = p; if (q < t1) t1 = q;
    return t1 <= t0 ? Infinity : pz + t0 * tan;
  }
  const prep = (b, top) => ({ cx: b.cx, cy: b.cy, ux: Math.sin(b.rot * RAD), uy: Math.cos(b.rot * RAD), hl: b.length / 2, hw: b.width / 2, top });

  class Engine {
    static async create(data) {
      const e = new Engine(), P = data.points;
      e.data = data; e.n = P.n;
      const [xyz, normal, owner, level, ha0, hb0, hs, ha1, hb1, terrain, dsmA, cut, silo, vol, ground] = await Promise.all([
        unpack(P.xyz, Float32Array), unpack(P.normal, Float32Array), unpack(P.owner, Uint16Array), unpack(P.level, Uint8Array),
        unpack(P.ha, Uint8Array), unpack(P.hb, Uint8Array), unpack(P.hs, Uint8Array), unpack(P.va, Uint8Array), unpack(P.vb, Uint8Array), unpack(data.terrain.z, Uint16Array),
        unpack(data.dsm.a, Uint16Array), unpack(data.dsm.cut, Uint16Array), unpack(data.dsm.silo, Uint16Array), unpack(data.dsm.vol, Int16Array), unpack(data.dsm.ground, Uint16Array)]);
      for (let i = 0; i < ha0.length; i++) { hb0[i] = ha0[i] - hb0[i]; ha1[i] = ha0[i] + ha1[i]; hb1[i] = ha1[i] - hb1[i]; }      // 1 = DP-18-017 hooned ehitatud
      Object.assign(e, { xyz, normal, owner, level, ha0, hb0, hs, ha1, hb1, ha: new Uint8Array(ha0.length), hb: new Uint8Array(ha0.length), terrain, dsmA, cut, silo, vol, ground });
      e.byOwner = data.neighbours.map(() => []);
      for (let i = 0; i < e.n; i++) e.byOwner[owner[i]].push(i);
      [e.zoneBuilt, e.zoneNow] = [data.ground.zone, data.ground.zone_now].map((z) => z.map((r) => { const o = []; for (let i = 0; i < r.length; i += 2) o.push([r[i] / 10, r[i + 1] / 10]); return o; }));
      e.sunCache = new Map(); e.litCache = new Map(); e.candCache = new Map();
      e.setBackground(true, true);
      return e;
    }

    /* Väike kaar 33 planeering (DP-18-017): silos = uued mahutid, volumes = uued hooned (vanad laod lammutatud).
       Sisse lülitatud osa on juba ehitatud, selle vari on ka võrdluse „enne” poolel. */
    setBackground(silos, volumes) {
      this.silos = silos; this.volumes = volumes; this.litCache.clear(); this.candCache.clear();
      this.zone = volumes ? this.zoneBuilt : this.zoneNow;
      const A = volumes ? this.ha1 : this.ha0, B = volumes ? this.hb1 : this.hb0;
      for (let i = 0; i < this.ha.length; i++) { const s = silos ? this.hs[i] : 0; this.ha[i] = A[i] > s ? A[i] : s; this.hb[i] = B[i] > s ? B[i] : s; }
    }
    backgroundLoss(j, date) {          // sisse lülitatud osade endi mõju tänasele olukorrale, h fassaadide keskmisena (miinus = päikest tuleb juurde)
      let lost = 0;
      for (const p of this.byOwner[j]) for (const s of this.sunTable(date)) lost += this.litPoint(this.ha0, p, s) - this.litPoint(this.ha, p, s);
      return lost * this.data.rules.step_min / 60 / this.byOwner[j].length;
    }

    sunAt(date, minute) {
      const s = sunPosition(midnight(date) + minute * 60000, this.data.lat, this.data.lon);
      return { el: s.el, az: ((s.az - this.data.convergence) % 360 + 360) % 360, trueAz: s.az };
    }

    sunTable(date) {
      if (this.sunCache.has(date)) return this.sunCache.get(date);
      const step = this.data.rules.step_min, rows = [];
      for (let k = 0; k < 1440 / step; k++) {
        const minute = k * step + step / 2, s = this.sunAt(date, minute);
        if (s.el < this.data.rules.min_elev) continue;
        rows.push({ minute, el: s.el, az: s.az, el4: s.el * 4, i: Math.round(s.az) - this.data.horizon.az0, sx: Math.sin(s.az * RAD), sy: Math.cos(s.az * RAD), tan: Math.tan(s.el * RAD) });
      }
      this.sunCache.set(date, rows);
      return rows;
    }

    litPoint(h, p, s) {                // päike paistab punkti p olemasolevate takistustega
      const n = this.data.horizon.n;
      return s.i >= 0 && s.i < n && h[p * n + s.i] < s.el4 && angDiff(s.az, this.normal[p]) <= 90 - this.data.rules.min_facade;
    }

    lit(date) {                        // [enne, pärast lammutamist] maskid, [punkt * K + samm]
      if (this.litCache.has(date)) return this.litCache.get(date);
      const sun = this.sunTable(date), K = sun.length, a = new Uint8Array(this.n * K), b = new Uint8Array(this.n * K);
      for (let p = 0; p < this.n; p++) for (let k = 0; k < K; k++) {
        if (this.litPoint(this.hb, p, sun[k])) { b[p * K + k] = 1; if (this.litPoint(this.ha, p, sun[k])) a[p * K + k] = 1; }
      }
      if (this.litCache.size > 30) this.litCache.clear();
      const r = { sun, K, a, b };
      this.litCache.set(date, r);
      return r;
    }

    boxes(list, fh) { return list.map((b) => prep(b, b.base + b.floors * fh + this.data.params.parapet)); }

    static blocked(x, y, z, s, boxes) {
      for (let i = 0; i < boxes.length; i++) if (entry(x, y, z, s.sx, s.sy, s.tan, boxes[i]) < boxes[i].top) return true;
      return false;
    }

    /* Kõigi naabrite enne/pärast. keep = olemasolevad hooned plaanialal jäävad alles. only = ainult selle naabri punktid. */
    evaluate(date, list, fh, keep, only) {
      const { sun, K, a, b } = this.lit(date), boxes = this.boxes(list, fh), RU = this.data.rules, step = RU.step_min, base = keep ? a : b;
      const tb = new Uint16Array(this.n), ta = new Uint16Array(this.n), code = new Uint8Array(this.n);
      const one = (p) => {
        const x = this.xyz[p * 3], y = this.xyz[p * 3 + 1], z = this.xyz[p * 3 + 2];
        let nb = 0, na = 0, rb = 0, ra = 0, mb = 0, ma = 0;
        for (let k = 0, q = p * K; k < K; k++, q++) {
          if (a[q]) { nb++; if (++rb > mb) mb = rb; } else rb = 0;
          if (base[q] && !(boxes.length && Engine.blocked(x, y, z, sun[k], boxes))) { na++; if (++ra > ma) ma = ra; } else ra = 0;
        }
        nb *= step; na *= step; tb[p] = nb; ta[p] = na;
        const loss = nb - na, sb = mb * step >= RU.run || nb >= RU.total, sa = ma * step >= RU.run || na >= RU.total;
        code[p] = sb && (!sa || loss > 0.5 * nb) ? 3 : loss <= step ? 0 : sb ? 1 : 2;     // täpsus 5 min on juba lävedes sees
      };
      if (only === undefined) for (let p = 0; p < this.n; p++) one(p); else this.byOwner[only].forEach(one);
      const rows = this.byOwner.map((pts, j) => {
        if (only !== undefined && j !== only) return null;
        let s0 = 0, s1 = 0, mx = -1e9, n2 = 0, n3 = 0, st = 0;
        for (const p of pts) { s0 += tb[p]; s1 += ta[p]; mx = Math.max(mx, tb[p] - ta[p]); n2 += code[p] === 2; n3 += code[p] === 3; st = Math.max(st, code[p]); }
        const n = pts.length * 60;
        return { before: s0 / n, after: s1 / n, loss: (s0 - s1) / n, lossMax: mx / 60, over: n3, low: n2, status: st };
      });
      return { rows, tb, ta, code };
    }

    /* Kalendri ruudu k kellaaeg minutites: ruut arvutatakse oma vahemiku keskel ja vaade näitab sama aega */
    static calendarMinute(from, step, k) { return from + (k + 0.5) * step; }

    /* Päikesekalender ühele naabrile: kuupäev x ajavahemik -> [osakaal enne, osakaal pärast] vahemiku keskel */
    calendar(j, dates, list, fh, keep, from, to, step) {
      const pts = this.byOwner[j], boxes = this.boxes(list, fh), out = [];
      for (const date of dates) {
        const row = [];
        for (let k = 0; from + k * step < to; k++) {
          const q = this.sunAt(date, Engine.calendarMinute(from, step, k));
          let n0 = 0, n1 = 0;
          if (q.el >= this.data.rules.min_elev) {
            const s = { el4: q.el * 4, az: q.az, i: Math.round(q.az) - this.data.horizon.az0, sx: Math.sin(q.az * RAD), sy: Math.cos(q.az * RAD), tan: Math.tan(q.el * RAD) };
            for (const p of pts) {
              if (this.litPoint(this.ha, p, s)) n0++;
              if (this.litPoint(keep ? this.ha : this.hb, p, s) && !Engine.blocked(this.xyz[p * 3], this.xyz[p * 3 + 1], this.xyz[p * 3 + 2], s, boxes)) n1++;
            }
          }
          row.push([n0 / pts.length, n1 / pts.length]);
        }
        out.push(row);
      }
      return out;
    }

    /* Punktide seis antud hetkel: 0 päike, 1 varjus olemasoleva tõttu, 2 plaan varjab, 3 päike on fassaadi taga/loojas */
    pointStates(j, sunNow, list, fh, keep) {
      const s = { el4: sunNow.el * 4, az: sunNow.az, i: Math.round(sunNow.az) - this.data.horizon.az0, sx: Math.sin(sunNow.az * RAD), sy: Math.cos(sunNow.az * RAD), tan: Math.tan(sunNow.el * RAD) };
      const boxes = this.boxes(list, fh), up = sunNow.el >= this.data.rules.min_elev;
      return this.byOwner[j].map((p) => {
        if (!up || angDiff(s.az, this.normal[p]) > 90 - this.data.rules.min_facade) return 3;
        if (!this.litPoint(keep ? this.ha : this.hb, p, s)) return 1;
        return Engine.blocked(this.xyz[p * 3], this.xyz[p * 3 + 1], this.xyz[p * 3 + 2], s, boxes) ? 2 : 0;
      });
    }

    ground5(x, y) {                    // maapinna kõrgus (bilineaarne, 5 m võrk)
      const t = this.data.terrain, e = this.data.extent, half = t.cell / 2;
      const u = Math.min(Math.max((x - e[0] - half) / t.cell, 0), t.nx - 1.001), v = Math.min(Math.max((e[1] - y - half) / t.cell, 0), t.ny - 1.001);
      const i = Math.floor(u), j = Math.floor(v), f = u - i, g = v - j, z = this.terrain, k = j * t.nx + i;
      return ((z[k] * (1 - f) + z[k + 1] * f) * (1 - g) + (z[k + t.nx] * (1 - f) + z[k + t.nx + 1] * f) * g) / 100;
    }

    static corners(b) {
      const ux = Math.sin(b.rot * RAD), uy = Math.cos(b.rot * RAD), l = b.length / 2, w = b.width / 2;
      return [[1, 1], [1, -1], [-1, -1], [-1, 1]].map(([i, k]) => [b.cx + i * l * ux + k * w * uy, b.cy + i * l * uy - k * w * ux]);
    }
    baseOf(b) { const c = Engine.corners(b).concat([[b.cx, b.cy]]); return c.reduce((s, q) => s + this.ground5(q[0], q[1]), 0) / 5; }

    inZone(b, zone = this.zone) {      // pipeline.py ViewZone kordab sama testi samade tehetega
      const c = Engine.corners(b);
      return zone.some((ring) => {
        if (!c.every((q) => inside(q, ring))) return false;
        for (let i = 0; i + 1 < ring.length; i++) for (let k = 0; k < 4; k++) if (cross(ring[i], ring[i + 1], c[k], c[(k + 1) % 4])) return false;
        return true;
      });
    }
    static gap(a, b) {
      const p = Engine.corners(a), q = Engine.corners(b);
      if (inside(p[0], q.concat([q[0]])) || inside(q[0], p.concat([p[0]]))) return 0;
      let d = Infinity;
      for (let i = 0; i < 4; i++) for (let k = 0; k < 4; k++) {
        if (cross(p[i], p[(i + 1) % 4], q[k], q[(k + 1) % 4])) return 0;
        d = Math.min(d, segDist(p[i], q[k], q[(k + 1) % 4]), segDist(q[i], p[k], p[(k + 1) % 4]));
      }
      return d;
    }

    candidates(length, width, grid, turn) {
      const key = [length, width, grid, turn].join();
      if (this.candCache.has(key)) return this.candCache.get(key);
      const all = this.zone.flat(), xs = all.map((p) => p[0]), ys = all.map((p) => p[1]), out = [];       // võrk täismeetritest, nagu ViewZone.candidates
      for (let y = Math.floor(Math.min(...ys)); y < Math.max(...ys); y += grid) for (let x = Math.floor(Math.min(...xs)); x < Math.max(...xs); x += grid) {
        if (!this.zone.some((r) => inside([x, y], r))) continue;
        for (let rot = 0; rot < 180; rot += turn) { const b = { cx: x, cy: y, length, width, rot }; if (this.inZone(b)) { b.base = this.baseOf(b); out.push(b); } }
      }
      this.candCache.set(key, out);
      return out;
    }

    // naabri j valgustatud paarid (punkt, ajasamm) pärast lammutamist, ilma uute hooneteta
    pairs(j, date, keep) {
      const { sun, K, a, b } = this.lit(date), src = keep ? a : b, out = [];
      for (const p of this.byOwner[j]) for (let k = 0; k < K; k++) if (src[p * K + k]) out.push({ x: this.xyz[p * 3], y: this.xyz[p * 3 + 1], z: this.xyz[p * 3 + 2], s: sun[k], p });
      return out;
    }
    static hits(pairs, cand, height) {
      const b = prep(cand, cand.base + height);
      let n = 0;
      for (let i = 0; i < pairs.length; i++) { const q = pairs[i]; if (entry(q.x, q.y, q.z, q.s.sx, q.s.sy, q.s.tan, b) < b.top) n++; }
      return n;
    }
    refine(pairs, best, height, ok) {
      for (const [mv, tn] of [[4, 10], [2, 5], [1, 2.5]]) {
        const c = best.b;
        for (const dx of [-mv, 0, mv]) for (const dy of [-mv, 0, mv]) for (const dr of [-tn, 0, tn]) {
          const b = { ...c, cx: c.cx + dx, cy: c.cy + dy, rot: (c.rot + dr + 180) % 180 };
          if (!ok(b)) continue;
          b.base = this.baseOf(b);
          const n = Engine.hits(pairs, b, height);
          if (n > best.n) best = { n, b };
        }
      }
      return best;
    }

    /* Proovihoone kõik asukohad: kaotus (keskmine, h) igas võrgupunktis parima pöördega + halvim koht */
    worstMap(j, date, floors, fh, keep, byLimit, allow = () => true) {     // allow = lisatingimus asukohale, nt vahe teiste hoonetega
      if (byLimit) return this.limitMap(j, date, floors, fh, keep, allow);
      const [length, width] = this.data.params.probe, height = floors * fh + this.data.params.parapet;
      const pairs = this.pairs(j, date, keep), cells = new Map();
      let best = { n: 0, b: null };
      for (const c of this.candidates(length, width, 8, 15)) {
        const n = Engine.hits(pairs, c, height), id = c.cx + "," + c.cy, cur = cells.get(id);
        if (!cur || n > cur.n) cells.set(id, { n, x: c.cx, y: c.cy, base: c.base });
        if (n > best.n && allow(c)) best = { n, b: c };
      }
      if (best.b) best = this.refine(pairs, best, height, (b) => this.inZone(b) && allow(b));
      const unit = this.data.rules.step_min / 60 / this.byOwner[j].length;
      return { cells: [...cells.values()].map((c) => ({ ...c, loss: c.n * unit })), best: best.b && { ...best.b, floors }, loss: best.n * unit };
    }

    /* Sama otsing, kuid loeb punkte, mis enne said piisavalt päikest ja lähevad üle juhendi piiri */
    limitMap(j, date, floors, fh, keep, allow = () => true) {     // seeme: avaldatud koht, siis peenhäälestus
      const [length, width] = this.data.params.probe, height = floors * fh + this.data.params.parapet, { K, a } = this.lit(date), RU = this.data.rules, st = RU.step_min;
      const pts = this.byOwner[j], pairs = this.pairs(j, date, keep), info = new Map(), cells = new Map();
      pts.forEach((p) => { let n = 0, r = 0, m = 0; for (let k = 0; k < K; k++) if (a[p * K + k]) { n++; if (++r > m) m = r; } else r = 0; info.set(p, { before: n, enough: m * st >= RU.run || n * st >= RU.total, from: 0, to: 0 }); });
      pairs.forEach((q, i) => { const o = info.get(q.p); if (!o.to) o.from = i; o.to = i + 1; });
      const list = [...info.values()].filter((o) => o.enough);
      const count = (c) => {
        const b = prep(c, c.base + height); let over = 0;
        for (const o of list) {
          let left = 0, run = 0, best = 0, last = -9;
          for (let i = o.from; i < o.to; i++) {
            const q = pairs[i]; if (entry(q.x, q.y, q.z, q.s.sx, q.s.sy, q.s.tan, b) < b.top) continue;
            left++; run = q.s.minute - last === st ? run + 1 : 1; last = q.s.minute; if (run > best) best = run;
          }
          if (o.before - left > 0.5 * o.before || !(best * st >= RU.run || left * st >= RU.total)) over++;
        }
        return over;
      };
      let best = { n: 0, b: null };
      const look = (c) => { const n = count(c), id = c.cx + "," + c.cy, cur = cells.get(id); if (!cur || n > cur.n) cells.set(id, { n, loss: n, x: c.cx, y: c.cy, base: c.base }); if (n > best.n && allow(c)) best = { n, b: c }; };
      this.candidates(length, width, 8, 15).forEach(look);
      for (const w of this.data.worst) if (w.etak_id === this.data.neighbours[j].etak_id && w.over_points) { const c = { cx: w.over_x, cy: w.over_y, length, width, rot: w.over_rotation_deg }; c.base = this.baseOf(c); if (this.volumes || this.inZone(c)) look(c); }
      if (best.b) for (const [mv, tn] of [[4, 10], [2, 5], [1, 2.5]]) {
        const o = best.b;
        for (const dx of [-mv, 0, mv]) for (const dy of [-mv, 0, mv]) for (const dr of [-tn, 0, tn]) { const c = { ...o, cx: o.cx + dx, cy: o.cy + dy, rot: (o.rot + dr + 180) % 180 }; if (this.inZone(c) && allow(c)) { c.base = this.baseOf(c); const n = count(c); if (n > best.n) best = { n, b: c }; } }
      }
      return { cells: [...cells.values()], best: best.b && { ...best.b, floors }, over: best.n };
    }

    /* Hoone i viimine naabri j halvimasse kohta spot nii, et vahe teiste hoonetega jääb lubatuks. Kui spot on mõnele hoonele liiga
       lähedal, otsib sama reegliga halvima koha, mis vahet hoiab. b = uus koht (null, kui sellist ei ole), gap = spot-i vahe lähima hoonega near. */
    placeWorst(j, date, list, i, spot, fh, keep, byLimit) {
      const others = list.filter((_, k) => k !== i), min = this.data.params.fire_gap;
      const near = others.map((b) => ({ b, gap: Engine.gap(spot, b) })).sort((p, q) => p.gap - q.gap)[0] || { b: null, gap: Infinity };
      if (near.gap >= min) return { b: spot, exact: true, gap: near.gap, near: near.b };
      const found = this.worstMap(j, date, spot.floors, fh, keep, byLimit, (b) => others.every((q) => Engine.gap(b, q) >= min)).best;
      return { b: found, exact: false, gap: near.gap, near: near.b };
    }

    /* Ahne otsing: paiguta hooned ükshaaval sinna, kus naaber j kaotab kõige rohkem */
    worstLayout(j, date, list, fh, keep) {
      let pairs = this.pairs(j, date, keep);
      const gapMin = this.data.params.fire_gap, placed = [], order = list.map((b, i) => ({ b, i })).sort((p, q) => q.b.floors * q.b.length - p.b.floors * p.b.length);
      const idle = [], out = list.map((b) => ({ ...b }));
      const free = (b) => placed.every((q) => Engine.gap(b, q) >= gapMin);
      for (const { b, i } of order) {
        const height = b.floors * fh + this.data.params.parapet;
        let best = { n: 0, b: null };
        if (pairs.length) for (const c of this.candidates(b.length, b.width, 8, 15)) {
          const n = Engine.hits(pairs, c, height);
          if (n > best.n && free(c)) best = { n, b: c };
        }
        if (!best.b) { idle.push(i); continue; }
        best = this.refine(pairs, best, height, (q) => this.inZone(q) && free(q));
        out[i] = { ...b, cx: best.b.cx, cy: best.b.cy, rot: best.b.rot, base: best.b.base };
        placed.push(out[i]);
        const box = prep(out[i], out[i].base + height);
        pairs = pairs.filter((q) => !(entry(q.x, q.y, q.z, q.s.sx, q.s.sy, q.s.tan, box) < box.top));
      }
      let failed = 0;
      for (const i of idle) {            // mõjuta hooned jäävad võimalusel oma kohale
        const b = list[i];
        if (!free(b)) {
          const c = this.candidates(b.length, b.width, 8, 15).filter(free).sort((p, q) => Math.hypot(p.cx - b.cx, p.cy - b.cy) - Math.hypot(q.cx - b.cx, q.cy - b.cy))[0];
          if (c) out[i] = { ...b, cx: c.cx, cy: c.cy, rot: c.rot, base: c.base }; else { failed++; out[i] = null; continue; }
        }
        placed.push(out[i]);
      }
      return { list: out.filter(Boolean), failed };
    }

    /* Maapinna päikesetunnid 2 m võrgus (varjutasandi levitamine päikesest eemale) */
    groundHours(date, list, fh, keep, existingOnly) {
      const D = this.data.dsm, { nx, ny, cell } = D, e = this.data.extent, N = nx * ny;
      const dsm = new Float32Array(N), gnd = new Float32Array(N), hours = new Float32Array(N), H = new Float32Array(N);
      for (let i = 0; i < N; i++) { gnd[i] = this.ground[i] / 10; dsm[i] = (this.dsmA[i] + (this.volumes ? this.vol[i] : 0) - (keep || existingOnly ? 0 : this.cut[i])) / 10; if (this.silos && this.silo[i] / 10 > dsm[i]) dsm[i] = this.silo[i] / 10; }
      if (!existingOnly) for (const b of list) {
        const q = prep(b, b.base + b.floors * fh + this.data.params.parapet), r = Math.hypot(q.hl, q.hw);
        for (let j = Math.max(0, Math.floor((e[1] - b.cy - r) / cell)); j <= Math.min(ny - 1, (e[1] - b.cy + r) / cell); j++) for (let i = Math.max(0, Math.floor((b.cx - r - e[0]) / cell)); i <= Math.min(nx - 1, (b.cx + r - e[0]) / cell); i++) {
          const x = e[0] + (i + 0.5) * cell - b.cx, y = e[1] - (j + 0.5) * cell - b.cy;
          if (Math.abs(x * q.ux + y * q.uy) <= q.hl && Math.abs(x * q.uy - y * q.ux) <= q.hw) dsm[j * nx + i] = Math.max(dsm[j * nx + i], q.top);
        }
      }
      const sun = this.sunTable(date).filter((_, k) => k % 3 === 1), add = 3 * this.data.rules.step_min / 60;
      for (const s of sun) {
        const ew = Math.abs(s.sx) > Math.abs(s.sy), major = ew ? Math.abs(s.sx) : Math.abs(s.sy), drop = cell / major * s.tan;
        const nMaj = ew ? nx : ny, nMin = ew ? ny : nx, strideMaj = ew ? 1 : nx, strideMin = ew ? nx : 1;
        const dir = ew ? Math.sign(s.sx) : -Math.sign(s.sy), shift = (ew ? -s.sy : s.sx) / major;   // samm päikese poole
        const fl = Math.floor(shift), f = shift - fl;
        for (let a = 0; a < nMaj; a++) {
          const m = dir > 0 ? nMaj - 1 - a : a, prev = m + dir, has = prev >= 0 && prev < nMaj;
          for (let c = 0; c < nMin; c++) {
            const q = m * strideMaj + c * strideMin;
            let h = -1e9;
            const c0 = c + fl, c1 = c0 + 1;
            if (has && c0 >= 0 && c1 < nMin) h = H[prev * strideMaj + c0 * strideMin] * (1 - f) + H[prev * strideMaj + c1 * strideMin] * f - drop;
            if (h <= gnd[q] + 0.2) hours[q] += add;
            H[q] = h > dsm[q] ? h : dsm[q];
          }
        }
      }
      for (let i = 0; i < N; i++) if (dsm[i] - gnd[i] > 2) hours[i] = NaN;
      return hours;
    }
  }

  function inside(p, ring) {
    let c = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const a = ring[i], b = ring[j];
      if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) c = !c;
    }
    return c;
  }
  const side = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  const cross = (a, b, c, d) => side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
  function segDist(p, a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1], t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
  }
  root.Insolation = { Engine, unpack, sunPosition, midnight };
})(typeof window !== "undefined" ? window : globalThis);
