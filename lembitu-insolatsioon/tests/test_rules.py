"""Reeglite ja kahe arvutustuuma (Python, JavaScript) võrdlus juhtudel, mille vastus on käsitsi kontrollitav.

Käivita projekti kaustas: python -m unittest discover -s tests
"""
import json
import math
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import noise  # noqa: E402
import solar  # noqa: E402


def lit(*runs, n=60):
    """Ajarida: runs = (algus, pikkus) sammudes."""
    a = np.zeros((1, n), bool)
    for start, length in runs:
        a[0, start:start + length] = True
    return a


class SunRules(unittest.TestCase):
    def code(self, before, after):
        return int(solar.classify(before, after)[2][0])

    def test_short_shadow_that_breaks_the_only_long_run_is_over_limit(self):
        self.assertEqual(self.code(lit((0, 30)), lit((0, 15), (16, 14))), 3)     # 150 min järjest -> 75 + 70 min

    def test_short_loss_at_the_edge_stays_sufficient(self):
        self.assertEqual(self.code(lit((0, 30)), lit((1, 29))), 0)                # 145 min järjest on juhendi täpsuse piires

    def test_short_shadow_is_harmless_when_the_total_is_enough(self):
        self.assertEqual(self.code(lit((0, 40)), lit((0, 20), (21, 19))), 0)      # kokku 195 min

    def test_reduction_classes(self):
        self.assertEqual(self.code(lit((0, 50)), lit((0, 40))), 1)
        self.assertEqual(self.code(lit((0, 20)), lit((0, 10))), 2)
        self.assertEqual(self.code(lit((0, 60)), lit((0, 29))), 3)                # üle poole kadunud


    @unittest.skipUnless(shutil.which("node"), "node puudub")
    def test_browser_engine_uses_the_same_classes(self):
        cases = [(lit((0, 30)), lit((0, 15), (16, 14))), (lit((0, 30)), lit((1, 29))), (lit((0, 40)), lit((0, 20), (21, 19))), (lit((0, 50)), lit((0, 40))),
                 (lit((0, 20)), lit((0, 10))), (lit((0, 60)), lit((0, 29))), (lit((0, 30)), lit((0, 30))), (lit((0, 30)), lit((0, 20), (35, 20)))]
        rng = np.random.default_rng(1)
        for _ in range(400):                                                     # juhuslikud ajaread piisavuse lävede ümber
            b = rng.random((1, 60)) < rng.choice([.5, .8, .97])
            cases.append((b, b & (rng.random((1, 60)) < rng.choice([.5, .9, .98]))))
        before, after = np.concatenate([c[0] for c in cases]), np.concatenate([c[1] for c in cases])
        script = """
          require(process.argv[1]); const E = globalThis.Insolation.Engine, q = JSON.parse(require("fs").readFileSync(0, "utf8")), e = Object.create(E.prototype);
          const sun = Array.from({ length: 60 }, (_, k) => ({ minute: 5 * k }));
          Object.assign(e, { n: q.n, data: { rules: q.rules, params: { parapet: 0.5 } }, xyz: new Float32Array(3 * q.n), byOwner: [[0]], lit: () => ({ sun, K: 60, a: q.a, b: q.b }) });
          console.log(JSON.stringify([...e.evaluate("", [], 3.5, false).code]));"""
        rules = {"step_min": solar.STEP_MIN, "run": solar.ENOUGH_RUN, "total": solar.ENOUGH_TOTAL}
        data = {"n": len(cases), "a": before.astype(int).ravel().tolist(), "b": after.astype(int).ravel().tolist(), "rules": rules}
        run = subprocess.run(["node", "-e", script, str(ROOT / "web/engine.js")], input=json.dumps(data), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout), solar.classify(before, after)[2].tolist())
        self.assertEqual(set(json.loads(run.stdout)), {0, 1, 2, 3})


def upper_hull(points):
    out = []
    for t, z in points:
        while len(out) > 1 and (out[-1][1] - out[-2][1]) * (t - out[-1][0]) <= (z - out[-1][1]) * (out[-1][0] - out[-2][0]):
            out.pop()
        out.append((t, z))
    return out


class NoiseModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Profiilid: sile küngas (palju murdepunkte), üks sein, kaks maja, lage maa ja üheainsa servaga tõke."""
        cls.nx, cls.ny = 620, 5
        x = np.arange(cls.nx) + 0.5
        hump = np.where((x > 10) & (x < 610), 2 + 8 * np.sin(np.pi * np.clip((x - 10) / 600, 0, 1)), 0)
        wall, houses = np.zeros(cls.nx), np.zeros(cls.nx)
        wall[300:302] = 12
        houses[100:112], houses[400:415] = 9, 14
        near = np.zeros(cls.nx)
        near[40] = 50
        cls.z = np.stack([hump, wall, houses, np.zeros(cls.nx), near])
        cls.field = noise.Field(cls.z, 0.0, float(cls.ny), lambda a, b: np.zeros(np.shape(a)))
        cls.lwa = 100.0

    def python_loss(self):
        out = []
        for row in range(self.ny):
            y = self.ny - row - 0.5
            src = {"x": 10.0, "y": y, "z": 2.0, "lwa": self.lwa}
            e = noise.energy(src, np.array([610.0]), np.array([y]), np.array([2.0]), self.field, [])
            out.append(self.lwa - 10 * math.log10(e[0]))
        return out

    def test_hull_matches_an_exact_scan(self):
        t = np.arange(1.5, 598.5) * np.ones((self.ny, 1))
        z = np.stack([self.z[r, 11:608] for r in range(self.ny)])
        d, two = np.full(self.ny, 600.0), np.full(self.ny, 2.0)
        got = [[] for _ in range(self.ny)]
        for rows, tm, zm in noise._hull(t, z, np.ones(t.shape, bool), two, two, d):
            for r, a, b in zip(rows, tm, zm):
                got[r].append((a, b))
        for r in range(self.ny):
            exact = upper_hull([(0.0, 2.0), *((a, b) for a, b in zip(t[r], z[r]) if b > 2 + 1e-6), (600.0, 2.0)])[1:-1]
            self.assertEqual(got[r], exact)
        self.assertGreater(len(got[0]), 100)

    def test_attenuation_cap_depends_on_the_number_of_edges(self):
        """ISO 9613-2 p 7.4: üks serv kuni 20 dB, kaks serva kuni 25 dB, ka siis, kui servad on lähestikku."""
        def loss(*at):
            t = np.array([[*at]])
            return float(noise._loss(np.array([2.0]), np.array([2.0]), 2.0, np.array([2.0]), np.array([100.0]), t, np.full(t.shape, 50.0), np.ones(t.shape, bool))[0])
        self.assertAlmostEqual(loss(49.0, 49.5), loss(48.999, 49.5), places=2)
        self.assertAlmostEqual(loss(49.0, 49.5) - loss(49.0), 5, places=6)

    @unittest.skipUnless(shutil.which("node"), "node puudub")
    def test_browser_engine_gives_the_same_loss(self):
        script = """
          require(process.argv[1]); const N = globalThis.NoiseModel.Noise, q = JSON.parse(require("fs").readFileSync(0, "utf8")), n = new N();
          Object.assign(n, { x0: 0, y1: q.ny, nx: q.nx, ny: q.ny, z: Float32Array.from(q.z.flat()), T: new Float64Array(2000), H: new Float64Array(2000), M: q.model });
          console.log(JSON.stringify(q.z.map((_, r) => n.loss({ x: 10, y: q.ny - r - 0.5, z: 2, hs: 2 }, 10, q.ny - r - 0.5, 600, 610, q.ny - r - 0.5, 2, 2, null))));"""
        model = {"lambda": noise.LAMBDA, "alpha": noise.ALPHA, "c2": noise.C2}
        run = subprocess.run(["node", "-e", script, str(ROOT / "web/noise.js")], input=json.dumps({"nx": self.nx, "ny": self.ny, "z": self.z.tolist(), "model": model}), capture_output=True, text=True, check=True)
        for a, b in zip(self.python_loss(), json.loads(run.stdout)):
            self.assertAlmostEqual(a, b, places=3)


class PublishedResults(unittest.TestCase):
    """Avaldatud tulemused uuesti brauseri arvutustuumaga, vaate enda andmetest (dashboard.html)."""

    @unittest.skipUnless(shutil.which("node"), "node puudub")
    def test_browser_replays_worst_positions_and_guideline_period(self):
        script = r"""
          const fs = require("fs"); require(process.argv[1]);
          const html = fs.readFileSync(process.argv[2], "utf8"), m = html.match(/<script id="openmapstack-app-data" type="application\/json">([\s\S]*?)<\/script>/);
          const D = JSON.parse(m[1]), P = D.params, idx = new Map(D.neighbours.map((n, i) => [n.etak_id, i]));
          globalThis.Insolation.Engine.create(D).then((e) => {
            const worst = [], period = [], bases = D.planned.map((b) => [b.id, b.base, +e.baseOf(b).toFixed(2)]);     // nihutatud ja tagasi toodud hoone saab sama aluse
            for (const w of D.worst) {
              const j = idx.get(w.etak_id);
              for (const [x, y, rot, kind] of [[w.x, w.y, w.rotation_deg, "best"], [w.over_x, w.over_y, w.over_rotation_deg, "over"]]) {
                if (x === null) continue;
                const b = { cx: x, cy: y, length: P.probe[0], width: P.probe[1], rot, floors: w.floors }; b.base = e.baseOf(b);
                const r = e.evaluate(P.canonical_date, [b], P.floor_height, false, j).rows[j];
                worst.push({ etak_id: w.etak_id, floors: w.floors, kind, inside: e.inZone(b, e.zoneBuilt), loss: r.loss, lossMax: r.lossMax, over: r.over });
              }
            }
            for (let t = Date.parse(D.period.from); t <= Date.parse(D.period.to); t += D.period.step_days * 864e5) {
              const date = new Date(t).toISOString().slice(0, 10);
              e.evaluate(date, D.planned, P.floor_height, false).code.forEach((c, p) => { if (c === 3) period.push([p, date]); });
            }
            console.log(JSON.stringify({ worst, period, bases }));
          });"""
        run = subprocess.run(["node", "-e", script, str(ROOT / "web/engine.js"), str(ROOT / "dashboard.html")], capture_output=True, text=True, check=True)
        got = json.loads(run.stdout)
        import csv
        rows = {(int(r["etak_id"]), int(r["floors"])): r for r in csv.DictReader((ROOT / "data/derived/worst_positions.csv").read_text(encoding="utf-8").splitlines())}
        self.assertEqual(len(got["worst"]), sum((r["x"] != "") + (r["over_x"] != "") for r in rows.values()))
        for g in got["worst"]:
            r = rows[g["etak_id"], g["floors"]]
            with self.subTest(etak_id=g["etak_id"], floors=g["floors"], kind=g["kind"]):
                self.assertTrue(g["inside"])                                   # vaade loeb avaldatud koha lubatuks
                if g["kind"] == "best":
                    self.assertEqual(g["over"], int(r["points_over_limit"]))
                    self.assertAlmostEqual(g["loss"], float(r["loss_mean_h"]), delta=0.0006)
                    self.assertAlmostEqual(g["lossMax"], float(r["loss_max_h"]), delta=0.0006)
                else:
                    self.assertEqual(g["over"], int(r["over_points"]))
        published = {(int(r["point_id"]), r["date"]) for r in csv.DictReader((ROOT / "data/derived/period_over_limit.csv").read_text(encoding="utf-8").splitlines())}
        self.assertEqual({tuple(p) for p in got["period"]}, published)
        self.assertIn((1402, "2027-05-28"), published)                     # Väike kaar 78, ülevaatuses leitud juhtum
        for bid, base, again in got["bases"]:
            self.assertEqual(base, again, bid)


    @unittest.skipUnless(shutil.which("node"), "node puudub")
    def test_browser_noise_levels_round_the_same(self):
        """Brauseri müraarvutus (web/noise.js) vaate andmetest annab tabeliga noise_levels.csv samad 0,1 dB tasemed."""
        script = r"""
          const fs = require("fs"); require(process.argv[1]); require(process.argv[2]);
          const html = fs.readFileSync(process.argv[3], "utf8"), m = html.match(/<script id="openmapstack-app-data" type="application\/json">([\s\S]*?)<\/script>/);
          const D = JSON.parse(m[1]), ND = D.noise, P = D.params;
          (async () => {
            const e = await globalThis.Insolation.Engine.create(D), nz = await globalThis.NoiseModel.Noise.create(ND, (x, y) => e.ground5(x, y)), out = {};
            nz.scene({ silos: true, volumes: true, keep: false, boxes: D.planned, floorHeight: P.floor_height, parapet: P.parapet });
            const X = [], Y = [], Z = [], key = [], hub = ND.model.hub, [dx, dy, dw, dh] = ND.domain;
            D.neighbours.forEach((n, i) => { for (const p of e.byOwner[i]) { const a = e.normal[p] * Math.PI / 180, x = e.xyz[p * 3] + 0.7 * Math.sin(a), y = e.xyz[p * 3 + 1] + 0.7 * Math.cos(a);
              if (Math.hypot(x - hub[0], y - hub[1]) < ND.model.reach && x > dx && x < dx + dw && y < dy && y > dy - dh) { X.push(x); Y.push(y); Z.push(e.xyz[p * 3 + 2]); key.push(`neighbour|${n.etak_id}|${e.level[p] + 1}`); } } });
            const F = globalThis.NoiseModel.Noise.facades(D.planned, P.floor_height);
            F.forEach((f) => { X.push(f.x); Y.push(f.y); Z.push(f.z); key.push(`planned|${D.planned[f.k].id}|${f.f + 1}`); });
            const E = await nz.run(X, Y, Z);
            for (const s of ND.scenarios) { const L = nz.level(E, s); key.forEach((k, i) => { const o = (out[k] ||= {}); o[s] = Math.max(o[s] ?? -1e9, L[i]); }); }
            console.log(JSON.stringify(out));
          })();"""
        run = subprocess.run(["node", "-e", script, str(ROOT / "web/engine.js"), str(ROOT / "web/noise.js"), str(ROOT / "dashboard.html")], capture_output=True, text=True, check=True)
        got = json.loads(run.stdout)
        import csv
        rows = list(csv.DictReader((ROOT / "data/derived/noise_levels.csv").read_text(encoding="utf-8").splitlines()))
        self.assertEqual(set(got), {f"{r['kind']}|{r['object_id']}|{r['floor']}" for r in rows})
        scenarios = ("night_dryer", "night_base", "night_mitigated", "day_dryer", "day_base", "day_mitigated")
        for r in rows:
            for s in scenarios:
                with self.subTest(row=f"{r['name']} {r['floor']}", scenario=s):
                    self.assertEqual(f"{got[f'{r['kind']}|{r['object_id']}|{r['floor']}'][s]:.1f}", f"{float(r[s]):.1f}")


class Validation(unittest.TestCase):
    def test_every_declared_check_must_be_reported_once(self):
        import pipeline
        declared = {"required": ["a", "b"], "domain_checks": [{"name": "c"}]}
        self.assertEqual(pipeline.undeclared(declared, ["a", "b", "c"]), {})
        self.assertEqual(pipeline.undeclared(declared, ["a", "b", "b", "d"]), {"b": (1, 2), "c": (1, 0), "d": (0, 1)})


if __name__ == "__main__":
    unittest.main()
