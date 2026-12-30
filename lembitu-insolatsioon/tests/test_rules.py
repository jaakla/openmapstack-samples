"""Reeglite ja kahe arvutustuuma (Python, JavaScript) võrdlus juhtudel, mille vastus on käsitsi kontrollitav.

Käivita projekti kaustas: python -m unittest discover -s tests
"""
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import noise  # noqa: E402
import solar  # noqa: E402

# Kindel näidispaigutus testidele, mille oodatav vastus sõltub hoonete asukohast. Avaldatud paigutust võib igaüks README järgi muuta,
# seepärast kontrollivad testid avaldatud paigutusel ainult seda, mis peab kehtima iga paigutuse puhul.
LAYOUT = ROOT / "tests/fixtures/example-layout.geojson"


def fixture_boxes():
    """Näidispaigutus vaate kujul, koordinaadid veel L-EST97-s; vaade lahutab alguspunkti ja arvutab aluse ise."""
    return [{"id": p["id"], "cx": p["cx"], "cy": p["cy"], "length": p["length_m"], "width": p["width_m"], "rot": p["rotation_deg"], "floors": p["floors"]}
            for p in (f["properties"] for f in json.loads(LAYOUT.read_text(encoding="utf-8"))["features"])]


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
            const fixed = JSON.parse(fs.readFileSync(0, "utf8")).map((b) => ({ ...b, cx: b.cx - D.origin[0], cy: b.cy - D.origin[1] })); fixed.forEach((b) => { b.base = +e.baseOf(b).toFixed(2); });
            const known = e.evaluate("2027-05-28", fixed, 3.5, false).code[1402];
            console.log(JSON.stringify({ worst, period, bases, known }));
          });"""
        run = subprocess.run(["node", "-e", script, str(ROOT / "web/engine.js"), str(ROOT / "dashboard.html")], input=json.dumps(fixture_boxes()), capture_output=True, text=True, check=True)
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
        self.assertEqual(got["known"], 3)                                  # Väike kaar 78, ülevaatuses leitud juhtum, kindlal näidispaigutusel
        source, fixture = (json.loads(p.read_text(encoding="utf-8"))["features"] for p in (ROOT / "data/overrides/planned-buildings.geojson", LAYOUT))
        if source == fixture:                                              # sama juhtum peab olema ka avaldatud tabelis
            self.assertIn((1402, "2027-05-28"), published)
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


    @unittest.skipUnless(shutil.which("node"), "node puudub")
    def test_calendar_cell_is_labelled_with_the_minute_it_is_computed_at(self):
        """Ruudu [270 + k * 20, + 20) kellaaeg on vahemiku keskpaik ja ruudu väärtus on samal minutil otse arvutatud osakaal."""
        script = r"""
          const fs = require("fs"); require(process.argv[1]); const { Engine } = globalThis.Insolation;
          const html = fs.readFileSync(process.argv[2], "utf8"), D = JSON.parse(html.match(/<script id="openmapstack-app-data" type="application\/json">([\s\S]*?)<\/script>/)[1]), P = D.params;
          Engine.create(D).then((e) => {
            const j = D.neighbours.findIndex((n) => n.address === "Väike kaar 78"), date = `${D.year}-06-01`, row = e.calendar(j, [date], D.planned, P.floor_height, false, 270, 1350, 20)[0];
            console.log(JSON.stringify(row.map(([before, after], k) => {
              const minute = Engine.calendarMinute(270, 20, k), at = (list) => { const s = e.pointStates(j, e.sunAt(date, minute), list, P.floor_height, false); return s.filter((v) => v === 0).length / s.length; };
              return { minute, before, after, now: at(D.planned) };
            })));
          });"""
        run = subprocess.run(["node", "-e", script, str(ROOT / "web/engine.js"), str(ROOT / "dashboard.html")], capture_output=True, text=True, check=True)
        cells = json.loads(run.stdout)
        self.assertEqual([c["minute"] for c in cells], list(range(280, 1350, 20)))
        for c in cells:
            self.assertAlmostEqual(c["after"], c["now"], places=9)
        self.assertGreater(len({c["before"] for c in cells}), 5)                # ilma plaanita osakaal ei sõltu paigutusest

    @unittest.skipUnless(shutil.which("node"), "node puudub")
    def test_moving_a_building_to_the_worst_position_keeps_the_gap(self):
        """Halvimasse kohta viimine hoiab teiste hoonetega 8 m vahet kõigi avaldatud halvimate kohtade puhul (6 korrust), nii avaldatud kui ka kindlal näidispaigutusel."""
        script = r"""
          const fs = require("fs"); require(process.argv[1]); const { Engine } = globalThis.Insolation;
          const html = fs.readFileSync(process.argv[2], "utf8"), D = JSON.parse(html.match(/<script id="openmapstack-app-data" type="application\/json">([\s\S]*?)<\/script>/)[1]), P = D.params;
          Engine.create(D).then((e) => {
            const out = [], fixed = JSON.parse(fs.readFileSync(0, "utf8")).map((b) => ({ ...b, cx: b.cx - D.origin[0], cy: b.cy - D.origin[1] }));
            for (const [layout, list] of [["published", D.planned], ["fixture", fixed]]) D.neighbours.forEach((n, j) => {
              const w = D.worst.find((r) => r.etak_id === n.etak_id && r.floors === 6);
              for (const [x, y, rot, byLimit] of [[w.x, w.y, w.rotation_deg, false], [w.over_x, w.over_y, w.over_rotation_deg, true]]) {
                if (x === null) continue;
                const spot = { cx: x, cy: y, length: P.probe[0], width: P.probe[1], rot, floors: 6 }; spot.base = e.baseOf(spot);
                const i = list.map((b, k) => [Math.hypot(b.cx - x, b.cy - y), k]).sort((a, b) => a[0] - b[0])[0][1];
                const r = e.placeWorst(j, P.canonical_date, list, i, spot, P.floor_height, false, byLimit), loss = (b) => e.evaluate(P.canonical_date, [b], P.floor_height, false, j).rows[j];
                out.push({ layout, address: n.address, byLimit, moved: list[i].id, near: r.near && r.near.id, gap: Number.isFinite(r.gap) ? r.gap : 1e9, exact: r.exact, found: !!r.b, inside: !!r.b && e.inZone(r.b), loss: r.b && loss(r.b).loss,
                  kept: r.b && Math.min(1e9, ...list.filter((_, k) => k !== i).map((b) => Engine.gap(b, r.b))) });
              }
            });
            console.log(JSON.stringify(out));
          });"""
        run = subprocess.run(["node", "-e", script, str(ROOT / "web/engine.js"), str(ROOT / "dashboard.html")], input=json.dumps(fixture_boxes()), capture_output=True, text=True, check=True)
        rows = json.loads(run.stdout)
        case = next(r for r in rows if r["layout"] == "fixture" and r["address"] == "Väike kaar 82" and not r["byLimit"])      # ülevaatuses leitud juhtum
        self.assertEqual((case["moved"], case["near"], round(case["gap"], 2), case["exact"], case["found"]), ("H2", "H1", 4.72, False, True))
        for r in rows:
            with self.subTest(layout=r["layout"], address=r["address"], by_limit=r["byLimit"]):
                self.assertEqual(r["exact"], r["gap"] >= 8)
                if r["found"]:
                    self.assertTrue(r["inside"])
                    self.assertGreaterEqual(r["kept"], 8)
                    self.assertGreater(r["loss"], 0)


class PublishedPage(unittest.TestCase):
    """Avaldatud leht päris brauseris: mida lugeja kalendris näeb ja mida nupp „Vii … sinna” paigutusega teeb."""

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            raise unittest.SkipTest("playwright puudub") from None
        cls.play = sync_playwright().start()
        cls.addClassCleanup(cls.play.stop)
        try:
            cls.browser = cls.play.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        except Error as e:
            raise unittest.SkipTest(f"Chromium puudub (python -m playwright install chromium): {str(e).splitlines()[0]}") from None
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1280, "height": 900})
        self.addCleanup(self.page.close)
        self.page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:")) else r.abort())      # ilma võrguta
        self.page.goto((ROOT / "dashboard.html").as_uri())
        self.page.wait_for_function("window.__insolation && document.documentElement.dataset.worstParity", timeout=120000)

    def use(self, boxes=None):
        """Paigutus vaatesse; None = avaldatud paigutus."""
        if boxes is not None:
            self.page.evaluate("""(list) => { const I = window.__insolation, o = JSON.parse(document.getElementById("openmapstack-app-data").textContent).origin;
              I.S.boxes = list.map((b) => ({ ...b, cx: b.cx - o[0], cy: b.cy - o[1] })); I.S.boxes.forEach((b) => { b.base = +I.eng.baseOf(b).toFixed(2); }); I.S.sel = null; I.update(); }""", boxes)

    def open(self, address):
        self.page.locator("#list button", has=self.page.locator("b", has_text=re.compile(f"^{re.escape(address)}$"))).click()
        self.page.wait_for_timeout(400)                                       # kalender ja teine joonistus tulevad 30 ms viitega

    def boxes(self):
        return self.page.evaluate("window.__insolation.S.boxes")

    def gap(self, i):
        """Hoone i vahe lähima teise hoonega, m."""
        return self.page.evaluate("(i) => { const B = window.__insolation.S.boxes; return Math.min(1e9, ...B.filter((_, k) => k !== i).map((b) => Insolation.Engine.gap(b, B[i]))); }", i)

    def test_page_is_built_from_the_current_sources(self):
        page = (ROOT / "dashboard.html").read_text(encoding="utf-8")
        for name in ("app.js", "engine.js", "noise.js"):
            self.assertTrue((ROOT / "web" / name).read_text(encoding="utf-8") in page, f"web/{name} on muutunud, käivita arvutuskäik uuesti")

    def test_calendar_shows_the_time_its_value_is_computed_for(self):
        """Iga 1. juuni ruudu juures näidatud osakaal on see, mis kehtib samas tekstis näidatud kellaajal; klõps viib samasse hetke."""
        self.use(fixture_boxes())
        self.open("Väike kaar 78")
        self.page.locator("#cal").scroll_into_view_if_needed()
        box = self.page.locator("#cal").bounding_box()
        columns, row = 54, 10                                                 # 04:30–22:30 iga 20 minuti järel; ridu on 24, kaks kuus
        x, y = (lambda k: box["x"] + 38 + (k + .5) * (box["width"] - 38) / columns), box["y"] + (row + .5) * (box["height"] - 20) / 24
        shares = """(minutes) => { const I = window.__insolation, e = I.eng, day = I.S.date.slice(0, 4) + "-06-01";
          const at = (m, list, keep) => { const s = e.pointStates(I.S.nb, e.sunAt(day, m), list, I.S.fh, keep); return Math.round(s.filter((v) => v === 0).length / s.length * 100); };
          return minutes.map((m) => [at(m, I.S.boxes, false), at(m, [], true)]); }"""
        shown = []
        for k in range(columns):
            self.page.mouse.move(x(k), y)
            text = self.page.locator("#calt").text_content()
            day, h, m, value = re.fullmatch(r"(1\. juuni) kell (\d\d):(\d\d): (.+)", text).groups()
            got = re.fullmatch(r"päikest saab (\d+)% fassaadipunktidest, ilma plaanita (\d+)%", value)
            shown.append((int(h) * 60 + int(m), [int(v) for v in got.groups()] if got else None))
        direct = self.page.evaluate(shares, [m for m, _ in shown])
        for (minute, value), now in zip(shown, direct):
            with self.subTest(minute=minute):
                self.assertEqual(value or [now[0], 0], now)
        shifted = self.page.evaluate(shares, [m - 10 for m, _ in shown])
        self.assertTrue(any(v and v != s for (_, v), s in zip(shown, shifted)))      # 10-minutiline nihe oleks siin nähtav
        k = next(k for k, (_, v) in enumerate(shown) if v and v[0])
        self.page.mouse.click(x(k), y)
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.locator("#clock").text_content(), f"{shown[k][0] // 60:02d}:{shown[k][0] % 60:02d}")

    def test_worst_position_button_keeps_the_gap_and_says_so(self):
        """Ülevaatuses leitud juhtum: Väike kaar 82, 6 korrust, avaldatud koht jätaks hoonete H2 ja H1 vahele 4,72 m."""
        self.use(fixture_boxes())
        before = self.boxes()
        self.open("Väike kaar 82")
        self.page.locator("#wput").click()
        self.page.wait_for_timeout(400)
        after = self.boxes()
        self.assertEqual([b["id"] for a, b in zip(before, after) if a != b], ["H2"])
        self.assertGreaterEqual(self.gap(1), 8)
        self.assertEqual((after[1]["length"], after[1]["width"], after[1]["floors"]), (42, 16, 6))
        message = self.page.locator("#wmsg").text_content()
        self.assertIn("H2 ja H1 vahele 4,7 m, vaja on 8 m", message)
        self.assertIn("vähemalt 8 m", message)

    def test_worst_position_button_uses_the_exact_spot_when_the_limit_is_off(self):
        self.use(fixture_boxes())
        self.open("Väike kaar 82")
        self.page.evaluate("() => { const c = document.getElementById('clamp'); c.checked = false; c.dispatchEvent(new Event('change')); }")
        self.page.locator("#wput").click()
        self.page.wait_for_timeout(400)
        self.assertAlmostEqual(self.gap(1), 4.72, places=2)
        self.assertIn("välja lülitatud", self.page.locator("#wmsg").text_content())

    def test_worst_position_button_leaves_the_building_when_nothing_fits(self):
        boxes = fixture_boxes()[:2]
        boxes[0].update(length=900, width=900)                                # katab kogu hoonestusala
        self.use(boxes)
        self.open("Väike kaar 82")
        self.page.evaluate("window.__insolation.selectB(1)")
        self.page.evaluate("window.__insolation.selectNb(window.__insolation.S.nb)")
        self.page.wait_for_timeout(400)
        before = self.boxes()
        self.page.locator("#wput").click()
        self.page.wait_for_timeout(400)
        self.assertEqual(self.boxes(), before)
        self.assertIn("H2 jäi paigale", self.page.locator("#wmsg").text_content())

    def test_added_buildings_get_unused_ids(self):
        """Ülevaatuses leitud juhtum: H1 on eemaldatud, ülejäänud üheksa avaldatud ja lugeja lisab hooneid. Ka kopeeritud failis on iga tunnus üks kord."""
        page, origin = (ROOT / "dashboard.html").read_text(encoding="utf-8"), self.page.evaluate("JSON.parse(document.getElementById('openmapstack-app-data').textContent).origin")
        nine = [{**b, "cx": b["cx"] - origin[0], "cy": b["cy"] - origin[1], "base": 10} for b in fixture_boxes()[1:]]
        head, data, tail = re.fullmatch(r"(.*<script id=\"openmapstack-app-data\" type=\"application/json\">)(.*?)(</script>.*)", page, re.S).groups()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dashboard.html"
            path.write_text(head + json.dumps({**json.loads(data), "planned": nine}).replace("</", "<\\/") + tail, encoding="utf-8")
            for name, url in (("nine", path.as_uri()), ("published", (ROOT / "dashboard.html").as_uri())):
                with self.subTest(layout=name):
                    self.page.goto(url)
                    self.page.wait_for_function("window.__insolation && document.documentElement.dataset.worstParity", timeout=120000)
                    before = [b["id"] for b in self.boxes()]
                    self.page.locator("#tab-b").click()
                    self.page.locator("#add").click()
                    self.page.locator("#add").click()
                    ids = [b["id"] for b in self.boxes()]
                    self.assertEqual(ids[:len(before)], before)
                    if name == "nine":
                        self.assertGreater(len(ids), len(before))
                    self.assertEqual(len(set(ids)), len(ids), ids)
                    self.page.evaluate("Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (t) => { window.copiedText = t; } } })")
                    self.page.locator("#copy").click()
                    self.page.wait_for_function("window.copiedText")
                    self.assertEqual([f["properties"]["id"] for f in json.loads(self.page.evaluate("window.copiedText"))["features"]], ids)

    def test_worst_position_button_on_the_published_layout(self):
        """Iga paigutuse puhul: liigub kõige rohkem üks hoone, 8 m vahe jääb alles ja lugeja näeb teadet."""
        self.open("Väike kaar 82")
        before = self.boxes()
        self.page.locator("#wput").click()
        self.page.wait_for_timeout(400)
        moved = [i for i, (a, b) in enumerate(zip(before, self.boxes())) if a != b]
        self.assertLessEqual(len(moved), 1)
        for i in moved:
            self.assertGreaterEqual(self.gap(i), 8)
        self.assertRegex(self.page.locator("#wmsg").text_content(), "punase raami|Punase raami")


class FacadeLabels(unittest.TestCase):
    def test_joined_labels_are_split_and_other_text_is_left_alone(self):
        word = lambda x, text, width, height=1.6: (x, 10.0, x + width, 10.0 + height, text, 0, 0, 0)
        words = [word(0, "45", 1.2), word(5, "38", 1.3), word(10, "4744", 2.6), word(20, "4334", 5.0, 3.5),       # kinnistu number suuremas kirjas
                 word(30, "2023", 1.3), word(40, "123", 1.9), word(50, "4a", 1.2)]                              # teise tähelaiusega arv, kolm numbrit, tekst
        got = [(round(x, 2), round(y, 2), v) for x, y, v in noise.split_labels(words)]
        self.assertEqual(got, [(0.6, 10.8, 45), (5.65, 10.8, 38), (10.65, 10.8, 47), (11.95, 10.8, 44)])


    def test_every_label_on_the_maps_must_belong_to_a_mark(self):
        """Päris mürakaardid: kõik sildid on loetud; üks üleliigne silt joonise 4 raamis on viga."""
        import pipeline
        import yaml
        from unittest import mock
        project = yaml.safe_load((ROOT / "project.yaml").read_text(encoding="utf-8"))
        etak = pipeline.load_inputs(project)[2]
        hub = pipeline.Point(658380, 6473170)
        reference = [g for _, g in etak.values() if g.distance(hub) < 330]
        paths = {k: ROOT / project["sources"][v]["pin"]["path"] for k, v in pipeline.MAP_FILES.items()}
        cfg = pipeline.step(project, "read_noise_maps")["parameters"]["maps"]
        self.assertEqual([m for m, v in noise.read_maps(paths, cfg, reference).items() if not pipeline.labels_read(v)], [])
        figure4 = [m for m in cfg if m["id"] == "J4"]
        real, middle = noise.split_labels, sum(figure4[0]["page_y"]) / 2
        with mock.patch.object(noise, "split_labels", lambda words: real(words) + [(5.0, middle, 44)]):
            got = noise.read_maps(paths, figure4, reference)["J4"]
        self.assertEqual((got["marks"], got["labels"], got["labels_used"]), (99, 100, 99))
        self.assertFalse(pipeline.labels_read(got))


class DuplicateIds(unittest.TestCase):
    def test_pipeline_stops_before_writing_anything(self):
        """Vaate vanem versioon võis lisatud hoonele anda juba kasutatud tunnuse: arvutuskäik ütleb, mida muuta, ega kirjuta tulemusi."""
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "sample"
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".openmapstack", "dashboard.html", "derived", "runs", "validation"))
            layout = json.loads(LAYOUT.read_text(encoding="utf-8"))
            layout["features"][0]["properties"]["id"] = "H10"
            (copy / "data/overrides/planned-buildings.geojson").write_text(json.dumps(layout), encoding="utf-8")
            before = (copy / "findings.md").read_bytes()
            run = subprocess.run([sys.executable, "pipeline.py"], cwd=copy, capture_output=True, text=True)
            written = [p.name for d in ("data/derived", "runs", "validation") for p in (copy / d).iterdir()] + ["dashboard.html"] * (copy / "dashboard.html").exists()
            self.assertEqual((run.returncode, written, (copy / "findings.md").read_bytes()), (1, [], before))
        for text in ("data/overrides/planned-buildings.geojson", "H10 (2 hoonel)", "vaba on näiteks H1)"):
            self.assertIn(text, run.stderr)
        self.assertNotIn("Traceback", run.stderr)

    def test_evening_share_is_calculated_per_building(self):
        """Mürataseme tundlikkus arvutatakse hoone järjekorranumbri, mitte tunnuse järgi: kahe H10 tasemed ei segune (peatus on selleks testis välja lülitatud)."""
        import yaml
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "sample"
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".openmapstack", "dashboard.html", "derived", "runs", "validation"))
            layout = json.loads(LAYOUT.read_text(encoding="utf-8"))
            layout["features"][0]["properties"]["id"] = "H10"
            (copy / "data/overrides/planned-buildings.geojson").write_text(json.dumps(layout), encoding="utf-8")
            project = yaml.safe_load((copy / "project.yaml").read_text(encoding="utf-8"))
            next(s for s in project["processing"]["steps"] if s["id"] == "evaluate_layout")["parameters"]["period_step_days"] = 122
            (copy / "project.yaml").write_text(yaml.safe_dump(project, sort_keys=False, allow_unicode=True), encoding="utf-8")
            script = """import json, pipeline
class Stop(Exception): pass
real = pipeline.noise_analysis
def noise_only(*a):
    print("levels", json.dumps([[r["floor"], r["day_dryer"]] for r in real(*a)["levels"] if r["object_id"] == "H10"]))
    raise Stop
pipeline.noise_analysis, pipeline.require_unique_ids = noise_only, lambda *a: None
try: pipeline.main()
except Stop: pass"""
            run = subprocess.run([sys.executable, "-c", script], cwd=copy, capture_output=True, text=True)
        self.assertIn("levels ", run.stdout, run.stderr[-2000:])
        ground = [v for floor, v in json.loads(run.stdout.split("levels ", 1)[1]) if floor == 1]
        self.assertEqual(len(ground), 2)
        self.assertNotEqual(*ground)


class OwnLayout(unittest.TestCase):
    """Lugeja enda paigutus: üheksa hoonet (H1 on eemaldatud) ja H9 asemel tunnus 6850890, mis on ka naabri Lembitu tn 10a ETAK-i tunnus.

    Arvutuskäik jookseb ajutises koopias ühe korra algusest lõpuni, nagu lugejal; testid loevad sealt tabelit, järeldusi ja lehte. See kestab umbes kaks minutit.
    """
    SHARED, ADDRESS = "6850890", "Lembitu tn 10a"

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.copy = Path(tmp.name) / "sample"
        shutil.copytree(ROOT, cls.copy, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".openmapstack", "dashboard.html", "derived", "runs", "validation"))
        layout = json.loads(LAYOUT.read_text(encoding="utf-8"))
        layout["features"] = [f for f in layout["features"] if f["properties"]["id"] != "H1"]
        renamed = next(f["properties"] for f in layout["features"] if f["properties"]["id"] == "H9")
        renamed["id"], cls.floors = cls.SHARED, renamed["floors"]
        (cls.copy / "data/overrides/planned-buildings.geojson").write_text(json.dumps(layout), encoding="utf-8")
        script = """import json, pipeline
real = pipeline.noise_scene
def noise_scene(project, sound, ox, oy):
    out = real(project, sound, ox, oy)
    print("own-layout", json.dumps({"calc": sound["named"]["%s"]["calc"], "name": out["names"]["%s"]}))
    return out
pipeline.noise_scene = noise_scene
pipeline.main()""" % (cls.ADDRESS, cls.SHARED)
        cls.done = subprocess.run([sys.executable, "-c", script], cwd=cls.copy, capture_output=True, text=True)

    def setUp(self):
        self.assertEqual(self.done.returncode, 0, self.done.stderr[-2000:])

    def test_building_id_equal_to_a_neighbours_etak_id_is_kept_apart(self):
        """Sama tunnus naabril ja kavandataval hoonel: müratabelis on mõlemad eraldi ning naabri tasemete otsing järelduste jaoks võtab ainult naabri read."""
        import csv
        rows = [r for r in csv.DictReader((self.copy / "data/derived/noise_levels.csv").read_text(encoding="utf-8").splitlines()) if r["object_id"] == self.SHARED]
        neighbour, planned = ([r for r in rows if r["kind"] == kind] for kind in ("neighbour", "planned"))
        self.assertEqual(({r["name"] for r in neighbour}, {r["name"] for r in planned}), ({self.ADDRESS}, {self.SHARED}))
        self.assertEqual([int(r["floor"]) for r in planned], list(range(1, self.floors + 1)))
        self.assertEqual({r["today_night_dryer"] for r in planned}, {""})                # tänases olukorras kavandatavat hoonet ei ole
        today = [float(r["today_night_dryer"]) for r in neighbour]
        self.assertTrue(today)
        self.assertIn("own-layout ", self.done.stdout, self.done.stderr[-2000:])
        seen = json.loads(self.done.stdout.split("own-layout ", 1)[1].splitlines()[0])
        self.assertEqual(seen, {"calc": today, "name": self.ADDRESS})
        text = " ja ".join(f"{v:.1f} dB ({k}. korrus)".replace(".", ",", 1) for k, v in enumerate(today, 1))
        self.assertIn(f"{self.ADDRESS} juures sama kaart ületamist ei näita", (self.copy / "findings.md").read_text(encoding="utf-8"))
        self.assertIn(f"Sõltumatu arvutus annab selle maja fassaadidel {text},", (self.copy / "findings.md").read_text(encoding="utf-8"))

    def test_nine_buildings_are_described_as_nine_in_the_findings(self):
        findings = (self.copy / "findings.md").read_text(encoding="utf-8")
        layout, share = re.findall(r"näidispaigutus \((\d+) hoonet,", findings), re.findall(r"\d+ hoonet (\d+)-st", findings)
        self.assertTrue(layout and share, "järeldustes ei ole hoonete arvu")
        self.assertEqual(set(layout + share), {"9"})
        self.assertNotRegex(findings, r"hoonete arv \(\d+\)")

    def test_nine_buildings_are_described_as_nine_on_the_page(self):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            self.skipTest("playwright puudub")
        with sync_playwright() as play:
            try:
                browser = play.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            except Error as e:
                self.skipTest(f"Chromium puudub (python -m playwright install chromium): {str(e).splitlines()[0]}")
            page, errors = browser.new_page(viewport={"width": 1280, "height": 900}), []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:")) else r.abort())      # ilma võrguta
            page.goto((self.copy / "dashboard.html").as_uri())
            page.wait_for_function("window.__insolation && document.documentElement.dataset.worstParity", timeout=120000)
            line, ids = page.locator("#pv").text_content(), page.evaluate("window.__insolation.S.boxes.map((b) => b.id)")
            browser.close()
        self.assertEqual(len(ids), 9)
        self.assertIn(self.SHARED, ids)
        self.assertTrue(line.endswith(", 9 hoone näidispaigutus."), line)
        self.assertEqual(errors, [])


class CanonicalDate(unittest.TestCase):
    def test_neighbour_status_uses_22_april_when_22_august_differs(self):
        """Paigutus, mis viib Lembitu tn 2 neli punkti üle piiri 22. aprillil, aga mitte ühtegi 22. augustil: naabri seis peab jääma aprilli järgi.

        Käivitab arvutuskäigu ajutises koopias kuni naabrite tabeli kirjutamiseni (periood ainult kahe otspäevaga, müra jääb vahele).
        """
        import duckdb
        import yaml
        from shapely.affinity import rotate, translate
        from shapely.geometry import box, mapping
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "sample"
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".openmapstack", "dashboard.html", "derived", "runs", "validation"))
            path = copy / "data/overrides/planned-buildings.geojson"
            layout = json.loads(LAYOUT.read_text(encoding="utf-8"))
            h1 = next(f for f in layout["features"] if f["properties"]["id"] == "H1")
            h1["properties"].update(cx=658450, cy=6473184, length_m=42, width_m=16, rotation_deg=45, floors=3)
            h1["geometry"] = mapping(translate(rotate(box(-8, -21, 8, 21), -45, origin=(0, 0)), 658450, 6473184))
            path.write_text(json.dumps(layout), encoding="utf-8")
            project = yaml.safe_load((copy / "project.yaml").read_text(encoding="utf-8"))
            next(s for s in project["processing"]["steps"] if s["id"] == "evaluate_layout")["parameters"]["period_step_days"] = 122
            (copy / "project.yaml").write_text(yaml.safe_dump(project, sort_keys=False, allow_unicode=True), encoding="utf-8")
            script = "import pipeline\nclass Stop(Exception): pass\ndef stop(*a): raise Stop\npipeline.noise_analysis = stop\ntry: pipeline.main()\nexcept Stop: print('neighbours written')"
            run = subprocess.run([sys.executable, "-c", script], cwd=copy, capture_output=True, text=True)
            self.assertIn("neighbours written", run.stdout, run.stderr[-2000:])
            status, points, first, last = duckdb.sql(f"SELECT status, points_over_limit, period_first_date, period_last_date FROM '{copy}/data/derived/neighbours.parquet' WHERE address = 'Lembitu tn 2'").fetchall()[0]
        self.assertEqual((points, str(first), str(last)), (4, "2027-04-22", "2027-04-22"))          # neli punkti aprillis, augustis mitte ühtegi
        self.assertEqual(status, 3)


class Validation(unittest.TestCase):
    def test_status_from_another_date_is_reported(self):
        import pipeline
        owner, april, august = np.array([7, 7, 7, 8, 8]), np.array([0, 3, 2, 0, 1]), np.array([0, 0, 1, 0, 1])
        rows = lambda c: [{"etak_id": i, "status": int(c[owner == i].max()), "points_over_limit": 1 if i == 7 else 0, "points_insufficient_reduced": 1 if i == 7 else 0} for i in (7, 8)]
        self.assertEqual(pipeline.status_mismatches(rows(april), owner, april), {})
        self.assertEqual(pipeline.status_mismatches(rows(august), owner, april), {7: ((1, 1, 1), (3, 1, 1))})      # päevatabelist loetud arvud õiged, seis augustist

    def test_a13_must_match_the_calculation(self):
        import pipeline
        import yaml
        a13 = next(a["statement"] for a in yaml.safe_load((ROOT / "project.yaml").read_text(encoding="utf-8"))["interpretation"]["assumptions"] if a["id"] == "A13")
        evening, rail = {"evening_hours": [2, 3.5, 4], "bound_db": [-0.71, 0.21]}, {"J5": 6.4, "J7": -9.0}
        self.assertEqual(pipeline.undisclosed(a13, evening, rail), [])
        for old, new in (("jääks 2 h", "jääks 1 h"), ("kui 4 h", "kui 5 h"), ("õhtusse 3,5 h", "õhtusse 3 h"), ("0,7 dB vaiksem", "0,5 dB vaiksem"), ("0,2 dB valjem", "0,1 dB valjem"),
                         ("6,4 ja", "5,4 ja"), ("klassi keskpaiga (alampiir + 2,5 dB) suhtes", "klassi suhtes")):
            with self.subTest(changed=old):
                self.assertIn(old, a13)
                self.assertEqual(len(pipeline.undisclosed(a13.replace(old, new), evening, rail)), 1)

    def test_every_declared_check_must_be_reported_once(self):
        import pipeline
        declared = {"required": ["a", "b"], "domain_checks": [{"name": "c"}]}
        self.assertEqual(pipeline.undeclared(declared, ["a", "b", "c"]), {})
        self.assertEqual(pipeline.undeclared(declared, ["a", "b", "b", "d"]), {"b": (1, 2), "c": (1, 0), "d": (0, 1)})


if __name__ == "__main__":
    unittest.main()
