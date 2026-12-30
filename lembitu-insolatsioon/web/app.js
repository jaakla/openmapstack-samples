(async function () {
  "use strict";
  const $ = (id) => document.getElementById(id), T = THREE, { Engine, unpack } = Insolation;
  const DATA = JSON.parse($("openmapstack-app-data").textContent), META = JSON.parse($("openmapstack-view").textContent);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const et = (v, d = 1) => { const s = Math.abs(v).toFixed(d).replace(".", ","); return (v < 0 && /[1-9]/.test(s) ? "−" : "") + s; };
  const lossTxt = (v) => Math.abs(v) < 0.045 ? "0 h" : (v > 0 ? "−" : "+") + et(Math.abs(v)) + " h";
  const hhmm = (m) => String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(Math.floor(m % 60)).padStart(2, "0");
  const MONTH = ["jaanuar", "veebruar", "märts", "aprill", "mai", "juuni", "juuli", "august", "september", "oktoober", "november", "detsember"];
  const dateText = (d) => +d.slice(8) + ". " + MONTH[+d.slice(5, 7) - 1];
  const ON = ["jaanuaril", "veebruaril", "märtsil", "aprillil", "mail", "juunil", "juulil", "augustil", "septembril", "oktoobril", "novembril", "detsembril"];
  const dateOn = (d) => +d.slice(8) + ". " + ON[+d.slice(5, 7) - 1];
  const OF = ["jaanuari", "veebruari", "märtsi", "aprilli", "mai", "juuni", "juuli", "augusti", "septembri", "oktoobri", "novembri", "detsembri"];
  const dateOf = (d) => +d.slice(8) + ". " + OF[+d.slice(5, 7) - 1];                     // „22. aprilli kohta”
  const span = (a, b) => `${+a.slice(8)}. ${OF[+a.slice(5, 7) - 1]}st ${+b.slice(8)}. ${OF[+b.slice(5, 7) - 1]}ni`;   // „28. maist 17. juulini”
  const MON3 = ["jaan", "veebr", "märts", "apr", "mai", "juuni", "juuli", "aug", "sept", "okt", "nov", "dets"];
  const css = (n) => { const p = document.createElement("i"); p.style.color = `var(${n})`; document.body.append(p); const c = getComputedStyle(p).color; p.remove(); return c; };
  const P = DATA.params, N = DATA.neighbours, [X0, Y1, EW, EH] = DATA.extent;
  const STATUS = ["mõju puudub", "väheneb, juhendi piires", "napp ka ilma plaanita, väheneb veel", "üle juhendi piiri"];
  const LOSS = [[0.085, "--l0", "kuni 5 min"], [0.5, "--l1", "kuni 0,5 h"], [1, "--l2", "0,5–1 h"], [2, "--l3", "1–2 h"], [3, "--l4", "2–3 h"], [99, "--l5", "üle 3 h"]];
  const lossVar = (v) => LOSS.find((l) => v <= l[0])[1];

  // ---------------------------------------------------------------- olek
  const canon = () => DATA.planned.map((b) => ({ ...b }));
  const S = { date: P.canonical_date, minute: 480, planned: true, silos: true, vol: true, keep: false, fh: P.floor_height, clamp: true, boxes: canon(), worst: 6, nb: null, sel: null, map: false, byLimit: false, heat: "off", base: "kaart" };
  const layers = Object.fromEntries(DATA.layer_groups.map((g) => [g.id, true]));
  let R = null, worstNow = null, note = "", nextNote = "", undo = [], nextId = DATA.planned.length + 1;
  const active = () => (S.planned ? S.boxes : []);
  const keepOld = () => S.keep || !S.planned;
  const sameBoxes = () => JSON.stringify(S.boxes) === JSON.stringify(DATA.planned);

  // ---------------------------------------------------------------- 3D stseen
  const eng = await Engine.create(DATA), pos16 = await unpack(DATA.mesh.pos, Int16Array);
  const stage = $("stage"), host = $("map"), small = Math.min(innerWidth, innerHeight) < 700;
  let renderer;
  try { renderer = new T.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" }); }
  catch (e) { $("load").textContent = "Brauser ei toeta 3D graafikat (WebGL). Arvutustulemused on külgpaneelil."; }
  const scene = new T.Scene(), cam = new T.PerspectiveCamera(38, 1, 5, 6000);
  const v3 = (x, y, z) => new T.Vector3(x, z, -y);
  const sunLight = new T.DirectionalLight(0xfff1d0, 3.1), hemi = new T.HemisphereLight(0xdfeaf5, 0xb9ad98, 1.35);
  const SH = 560;
  Object.assign(sunLight.shadow.camera, { left: -SH, right: SH, top: SH, bottom: -SH, near: 50, far: 2400 });
  sunLight.shadow.mapSize.set(small ? 2048 : 4096, small ? 2048 : 4096);
  sunLight.shadow.bias = -0.0006; sunLight.castShadow = true;
  scene.add(sunLight, sunLight.target, hemi);
  let dirty = true, shadowDirty = true, controls = null;
  const redraw = (sh) => { dirty = true; if (sh) shadowDirty = true; };
  const target0 = v3(-10, 0, eng.ground5(0, 0));
  sunLight.target.position.copy(target0);
  if (renderer) {
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFShadowMap; renderer.shadowMap.autoUpdate = false;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2)); host.append(renderer.domElement);
    controls = new T.MapControls(cam, renderer.domElement);
    Object.assign(controls, { maxPolarAngle: 1.5, minDistance: 40, maxDistance: 1900, zoomToCursor: true, enableDamping: false });
    controls.addEventListener("change", () => redraw());
  }

  // maapind
  const tr = DATA.terrain, gPos = new Float32Array(tr.nx * tr.ny * 3), gUv = new Float32Array(tr.nx * tr.ny * 2), gIdx = new Uint32Array((tr.nx - 1) * (tr.ny - 1) * 6);
  for (let j = 0, i = 0; j < tr.ny; j++) for (let k = 0; k < tr.nx; k++, i++) {
    const x = X0 + (k + 0.5) * tr.cell, y = Y1 - (j + 0.5) * tr.cell;
    gPos.set([x, eng.terrain[i] / 100, -y], i * 3); gUv.set([(x - X0) / EW, 1 - (Y1 - y) / EH], i * 2);
  }
  for (let j = 0, q = 0; j < tr.ny - 1; j++) for (let k = 0; k < tr.nx - 1; k++) { const a = j * tr.nx + k; gIdx.set([a, a + tr.nx, a + 1, a + 1, a + tr.nx, a + tr.nx + 1], q); q += 6; }
  const gGeo = new T.BufferGeometry();
  gGeo.setAttribute("position", new T.BufferAttribute(gPos, 3)); gGeo.setAttribute("uv", new T.BufferAttribute(gUv, 2)); gGeo.setIndex(new T.BufferAttribute(gIdx, 1)); gGeo.computeVertexNormals();
  const maxTex = renderer ? renderer.capabilities.maxTextureSize : 2048, TW = Math.min(maxTex, small ? 2048 : 4096), PX = TW / EW, TH = Math.round(EH * PX);
  const gCan = document.createElement("canvas"); gCan.width = TW; gCan.height = TH;
  const gTex = new T.CanvasTexture(gCan); gTex.colorSpace = T.SRGBColorSpace; gTex.anisotropy = 8;
  const ground = new T.Mesh(gGeo, new T.MeshLambertMaterial({ map: gTex })); ground.receiveShadow = true; scene.add(ground);

  const TILE = { kaart: ["hallkaart", 12], foto: ["foto", small ? 12 : 13] }, tiles = {};
  let tileFail = false;
  function loadTiles(kind) {
    if (tiles[kind]) return tiles[kind];
    const embedded = DATA.basemap.embedded && DATA.basemap.embedded[kind];
    if (embedded) {                      // iseseisev koopia: aluspilt on failis kaasas
      const img = new Image(), t = { img, x: X0, y: Y1, size: EW, h: EH, ok: false };
      img.onload = () => { t.ok = true; if (S.base === kind) paintSoon(); }; img.src = embedded;
      return (tiles[kind] = [t]);
    }
    const [name, z] = TILE[kind], res = 4000 / 2 ** z, size = 256 * res, [ox, oy] = DATA.origin, list = [];
    const x0 = ox + X0, y0 = oy + Y1 - EH, gx = 40500, gy = 5993000;
    for (let tx = Math.floor((x0 - gx) / size); tx <= (x0 + EW - gx) / size; tx++) for (let ty = Math.floor((y0 - gy) / size); ty <= (y0 + EH - gy) / size; ty++) {
      const img = new Image(); img.crossOrigin = "anonymous";
      const t = { img, x: gx + tx * size - ox, y: gy + (ty + 1) * size - oy, size, ok: false };
      img.onload = () => { t.ok = true; if (S.base === kind) paintSoon(); };
      img.onerror = () => { tileFail = true; credits(); };
      img.src = DATA.basemap.tiles[0].replace("hallkaart", name).replace("{z}", z).replace("{x}", tx).replace("{y}", ty);
      list.push(t);
    }
    return (tiles[kind] = list);
  }
  let paintT = 0;
  const paintSoon = () => { clearTimeout(paintT); paintT = setTimeout(paintGround, 120); };
  function paintGround() {
    const g = gCan.getContext("2d"), G = DATA.ground, X = (x) => (x - X0) * PX, Y = (y) => (Y1 - y) * PX;
    const path = (c, close) => { g.beginPath(); for (let i = 0; i < c.length; i += 2) g[i ? "lineTo" : "moveTo"](X(c[i] / 10), Y(c[i + 1] / 10)); if (close) g.closePath(); };
    g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.setLineDash([]); g.lineJoin = g.lineCap = "round";
    g.fillStyle = "#dfe3d3"; g.fillRect(0, 0, TW, TH);
    const photo = S.base === "foto";
    if (S.base !== "off") { g.globalAlpha = photo ? 1 : 0.75; for (const t of loadTiles(S.base)) if (t.ok) g.drawImage(t.img, X(t.x), Y(t.y), t.size * PX + 0.5, (t.h || t.size) * PX + 0.5); g.globalAlpha = 1; }
    if (layers.streets) {
      if (!photo) {
        g.fillStyle = "#cfcdc6"; for (const r of G.road_areas) { path(r, true); g.fill(); }
        for (const pass of [0, 1]) for (const r of G.roads) { const w = Math.max(r.w, 1.5); g.strokeStyle = pass ? (w < 3.2 ? "#efece2" : "#f8f7f3") : "#a9a69c"; g.lineWidth = (w + (pass ? 0 : 0.9)) * PX; path(r.c); g.stroke(); }
      }
      g.strokeStyle = "#5d5a57"; g.lineWidth = 1.7 * PX; for (const r of G.rails) { path(r); g.stroke(); }
      g.strokeStyle = "#cfcac2"; g.lineWidth = 1.1 * PX; g.lineCap = "butt"; g.setLineDash([0.7 * PX, 0.9 * PX]); for (const r of G.rails) { path(r); g.stroke(); } g.setLineDash([]); g.lineCap = "round";
    }
    if (layers.zone) {
      g.strokeStyle = "rgba(40,40,40,.4)"; g.lineWidth = 0.35 * PX; for (const r of G.parcels) { path(r, true); g.stroke(); }
      g.fillStyle = "rgba(255,255,255,.35)"; for (const r of G.street) { path(r, true); g.fill(); }
      g.fillStyle = "rgba(106,76,226,.14)"; g.strokeStyle = "#6a4ce2"; g.lineWidth = 0.6 * PX; g.setLineDash([2.5 * PX, 1.8 * PX]); for (const r of (S.vol ? G.zone : G.zone_now)) { path(r, true); g.fill(); g.stroke(); } g.setLineDash([]);
      g.strokeStyle = "#c4124a"; g.lineWidth = 1.3 * PX; for (const r of G.plan) { path(r, true); g.stroke(); }
    }
    if (layers.streets) {
      const best = new Map();
      for (const r of G.roads) if (r.n && !/juurdepääsutee/.test(r.n)) for (let i = 0; i + 3 < r.c.length; i += 2) { const l = Math.hypot(r.c[i + 2] - r.c[i], r.c[i + 3] - r.c[i + 1]) / 10, b = best.get(r.n); if (!b || l > b.l) best.set(r.n, { l, c: r.c.slice(i, i + 4) }); }
      g.textAlign = "center"; g.textBaseline = "middle"; g.font = `700 ${7.5 * PX}px Manrope,system-ui,sans-serif`; g.lineWidth = 1.8 * PX; g.strokeStyle = "rgba(255,255,255,.92)"; g.fillStyle = "#26313b";
      for (const [n, b] of best) {
        if (b.l < 25) continue;
        const [x0, y0, x1, y1] = b.c.map((v) => v / 10); let a = Math.atan2(-(y1 - y0), x1 - x0); if (Math.abs(a) > Math.PI / 2) a += Math.PI;
        g.save(); g.translate(X((x0 + x1) / 2), Y((y0 + y1) / 2)); g.rotate(a); g.strokeText(n, 0, 0); g.fillText(n, 0, 0); g.restore();
      }
    }
    gTex.needsUpdate = true; redraw();
  }

  // hooned
  const unit = DATA.mesh.unit, groups = [[], [], [], [], [], []];
  DATA.mesh.ranges.forEach((r) => groups[r[1]].push(r));
  const eMat = new T.LineBasicMaterial({ color: 0x2b333b, transparent: true, opacity: 0.4 });
  function building(list, color, vertexColors) {
    const n = list.reduce((s, r) => s + r[3], 0), p = new Float32Array(n * 3), faces = [];
    let o = 0;
    for (const r of list) { faces.push({ from: o, to: o + r[3], nb: r[4] }); for (let i = r[2]; i < r[2] + r[3]; i++, o++) { p[o * 3] = pos16[i * 3] * unit; p[o * 3 + 1] = pos16[i * 3 + 2] * unit; p[o * 3 + 2] = -pos16[i * 3 + 1] * unit; } }
    const g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(p, 3)); g.computeVertexNormals();
    if (vertexColors) g.setAttribute("color", new T.BufferAttribute(new Float32Array(n * 3).fill(1), 3));
    const m = new T.Mesh(g, new T.MeshLambertMaterial({ color, vertexColors: !!vertexColors, side: T.DoubleSide, flatShading: true })); m.castShadow = m.receiveShadow = true;
    const e = new T.LineSegments(new T.EdgesGeometry(g, 24), eMat), grp = new T.Group(); grp.add(m, e); scene.add(grp);
    return { grp, mesh: m, faces };
  }
  const bOther = building(groups[0], 0xd9d8d3), bNb = building(groups[1], 0xffffff, true), bOld = building(groups[2], 0xb9a58f), bSilo = building(groups[3], 0x8fb4c2), bVol = building(groups[4], 0xb7cdd2), bGone = building(groups[5], 0xd9d8d3);
  function paintNeighbours() {
    const a = bNb.mesh.geometry.attributes.color, c = new T.Color();
    for (const f of bNb.faces) { c.setStyle(M.on ? (M.nb && M.nb[f.nb] ? noiseColor(M.nb[f.nb]) : "#f4f1ea") : lossColor[lossVar(R.rows[f.nb].loss)]); for (let i = f.from; i < f.to; i++) a.setXYZ(i, c.r, c.g, c.b); }
    a.needsUpdate = true; redraw();
  }
  const lossColor = { "--l0": "#f4f1ea", "--l1": "#fbd3a4", "--l2": "#f5a04f", "--l3": "#e2661b", "--l4": "#b03a0a", "--l5": "#701c04" };

  // mürakihi olek; arvutus ja joonised on faili lõpuosas
  const ND = DATA.noise, CR = ND.check.criterion, M0 = { on: false, view: "report", time: "night", state: "dryer", cat: "II", h: 2, shell: true }, M = { ...M0, nb: null, own: null };
  const NCLASS = [[30, "#e8f1fa"], [35, "#cfe1f2"], [40, "#a9cce6"], [45, "#7db3d8"], [50, "#5295c7"], [55, "#3076b3"], [60, "#175a9a"], [65, "#0a3f78"], [70, "#062650"]];
  const noiseColor = (v) => { let c = "#f7fafd"; for (const [l, h] of NCLASS) if (v >= l) c = h; return c; };

  const plannedGrp = new T.Group(), ghost = new T.Group(), dots = new T.Group(), heatGrp = new T.Group(); scene.add(plannedGrp, ghost, dots, heatGrp);
  const mats = { on: new T.MeshLambertMaterial({ color: 0x7b5cf0 }), off: new T.MeshLambertMaterial({ color: 0xa593f5 }), bad: new T.MeshLambertMaterial({ color: 0xd8315b }) };
  const lineOn = new T.LineBasicMaterial({ color: 0x21105e }), worstLine = new T.LineBasicMaterial({ color: 0xc4124a });
  const top = (b) => b.base + b.floors * S.fh + P.parapet;
  function boxMesh(b, mat) {
    const h = top(b) - b.base + 3, g = new T.BoxGeometry(b.width, h, b.length), m = new T.Mesh(g, mat), w = b.width / 2 + 0.03, l = b.length / 2 + 0.03, seg = [];
    for (let i = 0; i <= b.floors; i++) { const y = Math.min(3 + i * S.fh, h) - h / 2 + (i === b.floors ? P.parapet : 0); seg.push(-w, y, -l, w, y, -l, w, y, -l, w, y, l, w, y, l, -w, y, l, -w, y, l, -w, y, -l); }
    for (const [x, z] of [[-w, -l], [w, -l], [w, l], [-w, l]]) seg.push(x, -h / 2, z, x, h / 2, z);
    const lg = new T.BufferGeometry(); lg.setAttribute("position", new T.Float32BufferAttribute(seg, 3));
    m.add(new T.LineSegments(lg, mat === null ? worstLine : lineOn));
    m.position.set(b.cx, top(b) - h / 2, -b.cy); m.rotation.y = -b.rot * Math.PI / 180;
    return m;
  }
  const clean = (grp) => { for (const c of [...grp.children]) { grp.remove(c); c.traverse((o) => o.geometry && o.geometry !== dotGeo && o.geometry.dispose()); } };
  const dotGeo = new T.SphereGeometry(0.75, 10, 8);
  const issue = (b, list = S.boxes) => !eng.inZone(b) ? "väljaspool hoonestusala" : list.some((q) => q !== b && Engine.gap(b, q) < P.fire_gap) ? "alla 8 m naaberhoonest" : "";
  function drawPlanned() {
    clean(plannedGrp);
    if (S.planned) S.boxes.forEach((b, i) => { const m = boxMesh(b, issue(b) ? mats.bad : S.sel === i ? mats.on : mats.off); m.castShadow = m.receiveShadow = true; m.userData.i = i; plannedGrp.add(m); });
    plannedGrp.visible = layers.planned; bOld.grp.visible = layers.existing && keepOld(); bOther.grp.visible = bNb.grp.visible = layers.existing; bSilo.grp.visible = S.silos; bVol.grp.visible = S.vol; bGone.grp.visible = layers.existing && !S.vol;
    redraw(true);
  }
  function drawGhost() {
    clean(ghost);
    if (S.nb !== null && worstNow && worstNow.best) { const m = boxMesh(worstNow.best, new T.MeshBasicMaterial({ color: 0xc4124a, transparent: true, opacity: 0.16, depthWrite: false })); m.children[0].material = worstLine; ghost.add(m); }
    if (S.nb !== null && S.map && worstNow && worstNow.cells) {
      const max = Math.max(...worstNow.cells.map((c) => c.loss), 0.01), m = new T.InstancedMesh(new T.BoxGeometry(7.2, 0.3, 7.2), new T.MeshBasicMaterial({ transparent: true, opacity: 0.85 }), worstNow.cells.length), o = new T.Object3D(), c = new T.Color();
      worstNow.cells.forEach((q, i) => { o.position.set(q.x, q.base + 0.5, -q.y); o.updateMatrix(); m.setMatrixAt(i, o.matrix); m.setColorAt(i, ramp(c, q.loss / max)); });
      ghost.add(m);
    }
    redraw();
  }
  const RAMP = ["#fff3d6", "#fbd3a4", "#f5a04f", "#e2661b", "#b03a0a", "#701c04"].map((h) => new T.Color(h));
  function ramp(c, t) { const u = Math.max(0, Math.min(0.9999, t)) * 5, i = Math.floor(u); return c.copy(RAMP[i]).lerp(RAMP[i + 1], u - i); }
  function drawDots() {
    clean(dots);
    if (S.nb === null) return redraw();
    const st = eng.pointStates(S.nb, sunNow(), active(), S.fh, keepOld()), pts = eng.byOwner[S.nb], m = new T.InstancedMesh(dotGeo, new T.MeshBasicMaterial(), pts.length), o = new T.Object3D(), c = new T.Color();
    pts.forEach((p, i) => { o.position.set(eng.xyz[p * 3], eng.xyz[p * 3 + 2], -eng.xyz[p * 3 + 1]); o.updateMatrix(); m.setMatrixAt(i, o.matrix); m.setColorAt(i, c.set([0xffd84a, 0x4d5761, 0x6a4ce2, 0x4d5761][st[i]])); });
    dots.add(m); redraw();
  }

  // maapinna päikesetunnid
  const hCan = document.createElement("canvas"); hCan.width = DATA.dsm.nx; hCan.height = DATA.dsm.ny;
  const hTex = new T.CanvasTexture(hCan); hTex.colorSpace = T.SRGBColorSpace;
  const hMesh = new T.Mesh(gGeo, new T.MeshBasicMaterial({ map: hTex, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 })); hMesh.visible = false; scene.add(hMesh);
  function drawHeat() {
    hMesh.visible = S.heat !== "off" && !M.on;
    $("heatkey").innerHTML = S.heat === "off" ? "" : S.heat === "loss" ? LOSS.slice(1).map((l) => `<span><i class="sw" style="--c:var(${l[1]})"></i>${l[2]}</span>`).join("") : [["#33405c", "alla 1 h"], ["#6d7a94", "1–3 h"], ["#c9c08f", "3–6 h"], ["#f3d863", "6–9 h"], ["#ffe98f", "üle 9 h"]].map((l) => `<span><i class="sw" style="--c:${l[0]}"></i>${l[1]}</span>`).join("");
    if (S.heat === "off") return redraw();
    const after = eng.groundHours(S.date, active(), S.fh, keepOld(), false), before = S.heat === "loss" ? eng.groundHours(S.date, [], S.fh, true, true) : null;
    const g = hCan.getContext("2d"), im = g.createImageData(hCan.width, hCan.height), c = new T.Color(), put = (i, hex, a) => { c.set(hex).convertLinearToSRGB(); im.data.set([c.r * 255, c.g * 255, c.b * 255, a], i * 4); };
    for (let i = 0; i < after.length; i++) {
      const h = after[i]; if (Number.isNaN(h)) continue;
      if (before) { const d = before[i] - h; if (d > 0.3) put(i, lossColor[lossVar(d)], 205); } else put(i, h < 1 ? "#33405c" : h < 3 ? "#6d7a94" : h < 6 ? "#c9c08f" : h < 9 ? "#f3d863" : "#ffe98f", 185);
    }
    g.putImageData(im, 0, 0); hTex.needsUpdate = true; redraw();
  }

  // ---------------------------------------------------------------- päike ja aeg
  const sunNow = () => eng.sunAt(S.date, S.minute);
  const COMP = ["põhjas", "kirdes", "idas", "kagus", "lõunas", "edelas", "läänes", "loodes"];
  function updateSun() {
    const s = sunNow(), e = s.el * Math.PI / 180, a = s.az * Math.PI / 180, up = s.el > 0.3;
    sunLight.visible = up;
    sunLight.position.copy(target0).add(new T.Vector3(Math.sin(a) * Math.cos(e), Math.sin(e), -Math.cos(a) * Math.cos(e)).multiplyScalar(1250));
    sunLight.intensity = up ? Math.min(4.6, 2.1 / Math.sin(Math.max(e, 0.1))) * Math.min(1, 0.3 + s.el / 9) : 0; sunLight.color.set(s.el < 8 ? 0xffcf94 : s.el < 18 ? 0xffe3b8 : 0xfff4dd);
    hemi.intensity = up ? 1.25 : 0.8;
    $("clock").textContent = hhmm(S.minute);
    $("sunpos").textContent = s.el <= 0 ? (S.minute < 780 ? "Päike ei ole tõusnud" : "Päike on loojunud") : `Päike ${et(s.el, 0)}° kõrgusel, ${COMP[Math.round(s.trueAz / 45) % 8]}` + (s.el < 6 ? " (alla 6° ei loeta)" : "");
    $("minute").setAttribute("aria-valuetext", hhmm(S.minute));
    redraw(true);
  }
  function drawTrack() {
    const c = $("tk"), w = c.width = Math.max(200, c.clientWidth * 2), h = c.height = 36, g = c.getContext("2d");
    const pts = S.nb !== null ? eng.byOwner[S.nb] : null;
    const cal = pts ? eng.calendar(S.nb, [S.date], active(), S.fh, keepOld(), 240, 1380, 5)[0] : null;
    const n = 228, o = 14;
    g.fillStyle = "#39424c"; g.fillRect(0, 0, w, h);
    for (let i = 0; i < n; i++) {
      const el = eng.sunAt(S.date, 240 + i * 5 + 2.5).el, x = o + (w - 2 * o) * i / n, ww = (w - 2 * o) / n + 1;
      if (el <= 0) continue;
      g.fillStyle = el < 6 ? "#8d8a76" : cal ? "#8f958f" : "#ffd84a"; g.fillRect(x, 0, ww, h);
      if (cal && el >= 6) { const [b, a] = cal[i]; g.fillStyle = "#e2661b"; g.fillRect(x, h * (1 - b), ww, h * b); g.fillStyle = "#ffd84a"; g.fillRect(x, h * (1 - a), ww, h * a); }
    }
  }

  // ---------------------------------------------------------------- arvutus ja paneelid
  const wKey = new Map(DATA.worst.map((w) => [w.etak_id + "|" + w.floors, w]));
  const published = () => S.date === P.canonical_date && Math.abs(S.fh - P.floor_height) < 1e-6 && !keepOld() && S.silos && S.vol;
  function evaluate() { R = eng.evaluate(S.date, active(), S.fh, keepOld()); R.boxCount = active().length; }
  function state() {
    const why = [];
    if (!P.dates.includes(S.date)) why.push("kuupäev");
    if (!S.planned) why.push("plaan välja lülitatud");
    if (!sameBoxes()) why.push("hoonete paigutus või korrused");
    if (Math.abs(S.fh - P.floor_height) > 1e-6) why.push("korruse kõrgus");
    if (S.keep) why.push("vanad hooned alles");
    if (!S.silos) why.push("Väike kaar 33 uued mahutid välja lülitatud");
    if (!S.vol) why.push("Väike kaar 33 uued hooned välja lülitatud");
    document.documentElement.dataset.omsState = why.length ? "exploratory" : "canonical";
    document.querySelector("[data-oms-exploratory]").hidden = !why.length;
    $("why").textContent = "Uuritav variant, muudetud: " + why.join(", ");
  }
  function lead() {
    const hit = R.rows.map((r, i) => ({ ...r, i })).filter((r) => r.lossMax > 0.1).sort((a, b) => b.loss - a.loss), over = R.rows.filter((r) => r.status === 3).length;
    $("lead").innerHTML = !hit.length ? `<strong>Praegune seis ei võta ühelgi naabril üle 5 minuti päikest</strong>${dateOn(S.date)}, ${N.length} hoonet kuni 200 m kaugusel.`
      : `<strong>Enim kaotab ${esc(N[hit[0].i].address)}: ${et(hit[0].loss)} h päevas</strong>${dateOn(S.date)} saab üle 5 minuti vähem päikest ${hit.length} hoonet ${N.length}-st. ${over ? `Neist ${over} hoonel on vähemalt üks fassaadipunkt üle juhendi piiri.` : "Ükski punkt ei lähe üle juhendi piiri."}`;
    const risk = DATA.worst.filter((w) => w.floors === S.worst && w.over_points).length, PD = DATA.period;
    if (published() && sameBoxes()) {
      const L = PD.literal;
      $("lead").innerHTML += ` Juhendi kogu perioodil ${span(PD.from, PD.to)} (arvutatud ${PD.days} päeva) ${PD.points ? `läheb vähemalt ühel päeval üle piiri ${PD.points} punkti ${PD.buildings} hoonel, kokku ${PD.point_days} punkti-päeva` : "ei lähe ühelgi päeval ükski punkt üle piiri"}; ilma 5-minutilise täpsusvaruta (läved ${L.run_min} ja ${L.total_min} min) ${L.points} punkti ${L.buildings} hoonel, ${L.point_days} punkti-päeva.`;
      $("lead").innerHTML += ` ${dateOn(P.canonical_date)} viiks üksik ${S.worst}-korruseline hoone otsingu leitud halvimas kohas üle piiri ${risk} naabrit (otsing on ligikaudne ja tehtud ainult selle päeva järgi).`;
    }
    const d = S.date.slice(5);
    if (d < "04-22" || d > "08-22") $("lead").innerHTML += "<small>Juhendi nõue kehtib 22. aprillist 22. augustini, sellel päeval on võrdlus ainult teadmiseks.</small>";
  }
  const pubWorst = (i) => wKey.get(N[i].etak_id + "|" + S.worst);
  function list() {
    const q = $("q").value.trim().toLowerCase(), k = $("sort").value;
    const rows = N.map((n, i) => ({ n, i, r: R.rows[i], w: pubWorst(i) })).filter((r) => !q || r.n.address.toLowerCase().includes(q));
    rows.sort({ loss: (a, b) => b.r.loss - a.r.loss || b.w.loss_mean_h - a.w.loss_mean_h, worst: (a, b) => b.w.loss_mean_h - a.w.loss_mean_h, limit: (a, b) => b.w.over_points - a.w.over_points || b.w.loss_mean_h - a.w.loss_mean_h, name: (a, b) => a.n.address.localeCompare(b.n.address, "et", { numeric: true }), dist: (a, b) => a.n.distance_m - b.n.distance_m }[k]);
    const canon_ = published();
    $("wnote").textContent = canon_ ? `Halvim asukoht on halvim koht, mille otsing leidis (8 m ja 15° võrk, siis täpsustus), ${dateOf(P.canonical_date)} päikese järgi. Otsing võib halvema koha vahele jätta.`
      : `Halvima asukoha numbrid ja nende järgi järjestamine on avaldatud olukorra kohta (${dateText(P.canonical_date)}, korrus ${et(P.floor_height)} m, Väike kaar 33 uued hooned ja mahutid olemas). Naabrit avades arvutatakse halvim koht praeguse valiku järgi.`;
    $("list").innerHTML = rows.map(({ n, i, r, w }) => `<li><button type="button" data-n="${i}"><i class="sw" style="--c:var(${lossVar(r.loss)})"></i><b>${esc(n.address)}</b><span class="v num">${lossTxt(r.loss)}</span><span class="s num">${et(r.before)} → ${et(r.after)} h, ${STATUS[r.status]}</span><span class="w num">${canon_ ? "" : "avaldatud "}halvim ${lossTxt(w.loss_mean_h)}</span>${w.over_points ? `<span class="s x">${canon_ ? "Halvas" : "Avaldatud olukorras läheks halvas"} kohas ${canon_ ? "läheks " : ""}${w.over_points} punkti ${n.points}-st üle juhendi piiri</span>` : ""}</button></li>`).join("") || `<li class="muted">Sellist aadressi naabrite seas ei ole.</li>`;
  }

  const CAL = { from: 270, to: 1350, step: 20 }, calDates = [];
  for (let m = 1; m <= 12; m++) for (const d of ["01", "15"]) calDates.push(`${DATA.year}-${String(m).padStart(2, "0")}-${d}`);
  let cal = null;
  function detail() {
    const el = $("detail"), i = S.nb;
    $("listbox").before($("wfbox"));
    el.hidden = i === null; $("listbox").hidden = $("leadbox").hidden = $("caveats").hidden = i !== null;
    if (i === null) return;
    const n = N[i], r = R.rows[i], pts = eng.byOwner[i], lv = [];
    for (const p of pts) { const l = (lv[eng.level[p]] ||= { b: 0, a: 0, n: 0 }); l.b += R.tb[p] / 60; l.a += R.ta[p] / 60; l.n++; }
    const mx = Math.max(...lv.filter(Boolean).map((l) => l.b / l.n), 0.1);
    const same = `Ükski vaatluspunkt ei kaota üle 5 minuti päikest${r.lossMax > 0 ? " (mõni kaotab kuni 5 minutit, see on juhendi täpsuse piires)" : ""}.` + (r.loss < -0.004 ? ` Plaaniala vanade hoonete lammutamise tõttu saab maja keskmiselt ${et(-r.loss, 2)} h päevas rohkem päikest.` : "");
    const pub = published() && sameBoxes(), PD = DATA.period, per = !pub ? "" : n.period_points_over_limit
      ? `<p class="note">Juhendi kogu perioodil ${span(PD.from, PD.to)} läheb ${n.period_points_over_limit} punkti ${n.points}-st vähemalt ühel päeval üle piiri: kokku ${n.period_days_over_limit} päeval ${span(n.period_first_date, n.period_last_date)}. Päevad on vahelehel „Allikad” tabelis „Juhendi periood”. Vali mõni neist kuupäeva liuguriga, et seda vaates näha.</p>`
      : `<p class="muted">Juhendi kogu perioodil ${span(PD.from, PD.to)} (arvutatud ${PD.days} päeva) ei lähe ükski selle maja punkt ühelgi päeval üle piiri.</p>`;
    const w = worstNow, sl = eng.backgroundLoss(i, S.date), txt = [same, "Päikest jääb vähemaks, kuid ükski punkt ei lange alla piisava kestuse ega kaota üle poole.", `${r.low} punkti ${n.points}-st on ka ilma plaanita alla piisava kestuse ja kaotavad veel. Juhend ei luba sellisel eluruumil päikest vähendada.`, `${r.over} punkti ${n.points}-st langeb alla piisava kestuse või kaotab üle poole päikesest.` + (r.low ? ` Lisaks kaotab ${r.low} ka ilma plaanita napi päikesega punkti.` : "")][r.status];
    el.innerHTML = `<button class="btn" type="button" id="back">← Kõik naabrid</button>
      <h2 style="margin-top:12px">${esc(n.address)}</h2><p class="muted">${esc(n.etak_class)}, ${et(n.height_m, 0)} m kõrge, plaanialast ${et(n.distance_m, 0)} m</p>${(DATA.mill_offices || []).includes(n.address) ? `<p class="muted">DP-18-017 järgi on see veski büroohoone (ala A). ETAK-is on see elu- või ühiskondlik hoone, seepärast on see naabrite hulgas; juhend kehtib eluruumidele.</p>` : ""}
      <div class="kpis num"><div><b>${et(r.before)} h</b>ilma plaanita</div><div><b>${et(r.after)} h</b>plaaniga</div><div><b>${lossTxt(r.lossMax)}</b>halvim punkt</div></div>
      <p class="note">${txt}</p>${per}${Math.abs(sl) > 0.04 ? `<p class="muted">Väike kaar 33 planeering ${sl > 0 ? "võtab siin" : "annab siin vanade ladude lammutamisega"} ${dateOn(S.date)} ise ${et(Math.abs(sl))} h päevas${sl > 0 ? "" : " juurde"}. See on „ilma plaanita” ajas juba arvestatud.</p>` : ""}
      <h3>Korruste kaupa, ${dateText(S.date)}</h3>${lv.map((l, k) => l ? `<div class="lv num"><span>${k + 1}. korrus</span><i><span style="width:${100 * l.a / l.n / mx}%"></span><span style="width:${100 * (l.b - l.a) / l.n / mx}%"></span></i><em>${et(l.a / l.n)} / ${et(l.b / l.n)} h</em></div>` : "").reverse().join("")}
      <div class="key"><span><i class="sw" style="--c:var(--sun)"></i>jääb alles</span><span><i class="sw" style="--c:var(--l3)"></i>kaob plaani tõttu</span></div>
      <h3>Millal päike kaob</h3><canvas id="cal" role="img" aria-label="Aasta kuud ja kellaajad: millal plaan varjab"></canvas>
      <div class="key"><span><i class="sw" style="--c:var(--sun)"></i>päike alles</span><span><i class="sw" style="--c:var(--l1)"></i>osaliselt varjus</span><span><i class="sw" style="--c:var(--l4)"></i>täielikult varjus</span></div>
      <p class="muted num" id="calt">Vali kalendris ruut, et minna sellesse hetke.</p>
      <h3>Halvim asukoht ühele hoonele, mille otsing leidis</h3><div id="wfslot"></div><div class="chips" role="group" aria-label="Mida halvimaks lugeda"><button type="button" id="o0" aria-pressed="${!S.byLimit}">Enim kadunud tunde</button><button type="button" id="o1" aria-pressed="${S.byLimit}">Enim punkte üle piiri</button></div>
      <p style="font-size:14px;margin-top:4px">${w && w.best ? `${S.worst}-korruseline 42 × 16 m hoone punase raami kohal võtaks ${dateOn(S.date)} keskmiselt <b>${et(w.row.loss)} h</b> ja halvimas punktis ${et(w.row.lossMax)} h päikest. Üle juhendi piiri läheks <b>${w.row.over} punkti ${n.points}-st</b>.` : S.byLimit ? `Otsing ei leidnud lubatud asukohta, kus ${S.worst}-korruseline hoone viiks selle maja punkte üle juhendi piiri.` : "Otsing ei leidnud lubatud asukohta, kus proovihoone seda maja varjaks."}${w && w.best ? " See on otsingu leitud halvim koht; otsing käib 8 m ja 15° sammuga, seega võib mõni koht olla veel halvem." : " Otsing käib 8 m ja 15° sammuga, seega võib mõni koht siiski veidi varjata."}${published() ? ` Halvimat kohta on otsitud ainult ${dateOf(P.canonical_date)} päikese järgi; teistel päevadel võib see olla mujal.` : ""}</p>
      ${published() ? `<p class="muted">Kui kogu hoonestusala oleks 8 korrust täis, oleks kaotus keskmiselt ${et(n.envelope_loss_mean_h)} h ja halvimas punktis ${et(n.envelope_loss_max_h)} h. See on ligikaudne ülempiir igale paigutusele.</p>` : ""}
      <div class="btns"><button class="btn" type="button" id="wm" aria-pressed="${S.map}">Näita kõiki asukohti</button><button class="btn" type="button" id="wput" ${w && w.best ? "" : "disabled"}>Vii ${S.sel !== null && S.boxes[S.sel] ? S.boxes[S.sel].id : "lähim hoone"} sinna</button><button class="btn main" type="button" id="wall">Sea kõik hooned halvimalt</button></div>
      <p class="muted" id="wmsg" role="status">${note ? esc(note) : S.map && w && w.cells ? `Ruudu värv näitab, ${S.byLimit ? "mitu punkti viiks samasse kohta pandud hoone üle piiri" : "kui palju päikest võtaks samasse kohta pandud hoone"}, tumedam on rohkem.` : ""}</p>`;
    $("wfslot").append($("wfbox")); drawCal();
  }
  function drawCal() {
    const c = $("cal"); if (!c || !cal) return;
    const w = c.width = c.clientWidth * 2, h = c.height = 500, L = 76, B = 40, g = c.getContext("2d"), cols = cal[0].length, cw = (w - L) / cols, ch = (h - B) / cal.length;
    const ink = css("--oms-text-muted"), col = { sun: "#ffd84a", a: css("--l1"), b: css("--l2"), c: css("--l3"), d: css("--l4"), none: css("--oms-surface-2") };
    g.clearRect(0, 0, w, h); g.font = `500 24px ${getComputedStyle(document.body).fontFamily}`; g.textBaseline = "middle";
    cal.forEach((row, j) => {
      row.forEach(([b, a], k) => { const l = b ? Math.max(0, (b - a) / b) : 0; g.fillStyle = !b && !a ? col.none : l < 0.02 ? col.sun : l < 0.34 ? col.a : l < 0.67 ? col.b : l < 0.99 ? col.c : col.d; g.fillRect(L + k * cw + 1, j * ch + 1, cw - 2, ch - 2); });
      if (j % 4 === 0) { g.fillStyle = ink; g.textAlign = "right"; g.fillText(MON3[j / 2], L - 10, j * ch + ch); }
    });
    g.textAlign = "center"; g.fillStyle = ink; for (let m = 360; m < CAL.to; m += 180) g.fillText(hhmm(m), L + (m - CAL.from) / CAL.step * cw, h - 14);
    const dj = calDates.reduce((b, d, j) => Math.abs(Date.parse(d) - Date.parse(S.date)) < Math.abs(Date.parse(calDates[b]) - Date.parse(S.date)) ? j : b, 0), k = Math.floor((S.minute - CAL.from) / CAL.step);
    if (k >= 0 && k < cols) { g.strokeStyle = css("--oms-text"); g.lineWidth = 4; g.strokeRect(L + k * cw, dj * ch, cw, ch); }
  }
  function calHit(ev) { const c = $("cal"), r = c.getBoundingClientRect(), L = 38, B = 20, k = Math.floor((ev.clientX - r.left - L) / ((r.width - L) / cal[0].length)), j = Math.floor((ev.clientY - r.top) / ((r.height - B) / cal.length)); return k >= 0 && k < cal[0].length && j >= 0 && j < cal.length ? { k, j, m: Engine.calendarMinute(CAL.from, CAL.step, k) } : null; }

  function buildings() {
    const A = S.boxes.reduce((s, b) => s + b.length * b.width, 0), G = S.boxes.reduce((s, b) => s + b.length * b.width * b.floors, 0), hi = S.boxes.filter((b) => b.floors > 6).reduce((s, b) => s + b.length * b.width, 0) / (A || 1);
    $("blist").innerHTML = S.boxes.map((b, i) => { const e = issue(b); return `<div class="bl" data-on="${i === S.sel}"><button class="id" type="button" data-b="${i}">${esc(b.id)}</button><span class="muted num">${et(b.length, 0)} × ${et(b.width, 0)} m, ${et(b.floors * S.fh + P.parapet)} m kõrge${e ? `<br><span class="bad">${e}</span>` : ""}</span><span class="step"><button type="button" data-f="-1" data-i="${i}" aria-label="${esc(b.id)} korrus vähem">−</button><output>${b.floors}</output><button type="button" data-f="1" data-i="${i}" aria-label="${esc(b.id)} korrus juurde">+</button></span></div>`; }).join("");
    $("sum").innerHTML = `<b class="num">${S.boxes.length} hoonet, ehitisealune ${Math.round(A).toLocaleString("et")} m², brutopind umbes ${(Math.round(G / 100) * 100).toLocaleString("et")} m²</b><br>` + (hi > 0.1 ? `<span style="color:var(--oms-error);font-weight:700">Üle 6 korruse on ${et(hi * 100, 0)}% ehitisealusest pinnast, lähteseisukoht lubab kuni 10%.</span>` : `Üle 6 korruse on ${et(hi * 100, 0)}% ehitisealusest pinnast (lubatud kuni 10%).`);
    const b = S.boxes[S.sel];
    $("bedit").innerHTML = b ? `<h3>${esc(b.id)} mõõdud ja suund</h3>${[["length", "Pikkus", 12, 90, 1, "m"], ["width", "Laius", 10, 30, 1, "m"], ["rot", "Suund", 0, 179, 1, "°"]].map(([k, l, a, z, s, u]) => `<div class="field" style="display:block"><label for="e-${k}">${l} <b class="num">${et(b[k], 0)} ${u}</b></label><input type="range" id="e-${k}" data-e="${k}" min="${a}" max="${z}" step="${s}" value="${b[k]}"></div>`).join("")}<button class="btn" type="button" id="del">Eemalda ${esc(b.id)}</button>` : "";
    $("undo").disabled = !undo.length;
    document.querySelectorAll("#allf button").forEach((q) => q.setAttribute("aria-pressed", String(S.boxes.length > 0 && S.boxes.every((b) => b.floors === +q.dataset.v))));
  }

  function computeWorst() {
    note = "";
    if (S.nb === null) { worstNow = null; return; }
    if (published()) {
      const w = pubWorst(S.nb), [x, y, rot] = S.byLimit ? [w.over_x, w.over_y, w.over_rotation_deg] : [w.x, w.y, w.rotation_deg];
      worstNow = { best: x === null ? null : { cx: x, cy: y, rot, length: P.probe[0], width: P.probe[1], floors: S.worst } };
      if (S.map) worstNow.cells = eng.worstMap(S.nb, S.date, S.worst, S.fh, false, S.byLimit).cells;
    } else worstNow = eng.worstMap(S.nb, S.date, S.worst, S.fh, keepOld(), S.byLimit);
    if (worstNow.best) { worstNow.best.base = eng.baseOf(worstNow.best); worstNow.row = eng.evaluate(S.date, [worstNow.best], S.fh, keepOld(), S.nb).rows[S.nb]; }
  }

  /* Uuendused: live = lohistamise ajal (kerge), muidu täielik */
  let full = 0;
  function update(live) {
    note = nextNote; nextNote = "";      // teade kehtib järgmise muudatuseni
    evaluate(); state(); lead(); if (M.on) noiseStale(); drawPlanned(); paintNeighbours(); drawDots(); buildings();
    if (S.nb === null) list(); else if (!live) detail();
    clearTimeout(full);
    if (live) return;
    full = setTimeout(() => {
      if (S.nb !== null) { cal = eng.calendar(S.nb, calDates, active(), S.fh, keepOld(), CAL.from, CAL.to, CAL.step); detail(); } else list();
      drawTrack(); drawHeat(); noiseSoon();
    }, 30);
  }
  function change(fn) { undo.push(JSON.stringify(S.boxes)); if (undo.length > 60) undo.shift(); fn(); update(); }
  function chips(id, opts, cur, on) { const el = $(id); el.innerHTML = opts.map(([v, l]) => `<button type="button" data-v="${esc(v)}" data-oms-value="${esc(v)}">${esc(l)}</button>`).join(""); el.onclick = (e) => { const b = e.target.closest("button"); if (b) on(b.dataset.v); }; mark(id, cur); }
  const mark = (id, cur) => document.querySelectorAll(`#${id} button`).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === String(cur))));
  const dayIndex = (d) => Math.round((Date.parse(d) - Date.parse(DATA.year + "-01-01")) / 864e5);
  function setDate(d, live) { S.date = d; $("day").value = dayIndex(d); $("dayl").textContent = dateText(d); mark("rd", d); updateSun(); if (!published() || S.nb !== null) computeWorst(); drawGhost(); update(live); drawTrack(); }
  function setMinute(m) { S.minute = m; $("minute").value = m; updateSun(); drawDots(); drawCal(); }
  function focus(i) {                   // too naaber ja plaaniala koos pilti, vaatesuund jääb samaks
    if (!controls) return;
    const t = nbCentre[i].clone().lerp(target0, 0.35), off = cam.position.clone().sub(controls.target), k = Math.max(1, 1.45 / cam.aspect);
    off.setLength(Math.min(off.length(), 330 * k)); controls.target.copy(t); cam.position.copy(t).add(off); controls.update(); redraw();
  }
  function selectNb(i, go) { S.nb = i; if (go) focus(i); if (i === null) S.map = false; computeWorst(); drawGhost(); cal = null; showTab("tab-n"); update(); document.querySelector(".panels").scrollTop = 0; $("hint").hidden = true; }
  function selectB(i) { S.sel = i; drawPlanned(); buildings(); if (S.nb !== null) detail(); }

  // ---------------------------------------------------------------- sildid ja kaamera
  const over = $("over"), tmp = new T.Vector3();
  function place(el, p, dy, pad = 0) { tmp.copy(p).project(cam); const w = host.clientWidth, h = host.clientHeight, ok = tmp.z < 1 && Math.abs(tmp.x) < 1.05 && Math.abs(tmp.y) < 1.05; el.style.display = ok ? "" : "none"; if (ok) el.style.transform = `translate(${Math.max(pad, Math.min(w - pad, (tmp.x + 1) / 2 * w))}px,${(1 - tmp.y) / 2 * h}px) translate(-50%,calc(-100% - ${dy}px))`; }
  const nbCentre = N.map((_, i) => { let x = 0, y = 0, z = -1e9; for (const p of eng.byOwner[i]) { x += eng.xyz[p * 3]; y += eng.xyz[p * 3 + 1]; z = Math.max(z, eng.xyz[p * 3 + 2]); } const n = eng.byOwner[i].length; return v3(x / n, y / n, z + 4); });
  const bar = document.createElement("div"); bar.className = "tb"; bar.innerHTML = `<button type="button" data-a="r-" aria-label="Pööra vastupäeva">⟲</button><button type="button" data-a="f-" aria-label="Korrus vähem">−</button><span></span><button type="button" data-a="f+" aria-label="Korrus juurde">+</button><button type="button" data-a="r+" aria-label="Pööra päripäeva">⟳</button>`;
  const tagNb = document.createElement("div"); tagNb.className = "tag sel"; const tagW = document.createElement("div"); tagW.className = "tag worst"; over.append(tagNb, tagW, bar);
  const tags = [], tagS = document.createElement("div"), tagE = document.createElement("div"), tagV = DATA.volumes.filter((v) => v.id === "C" || v.id === "F").map((v) => { const t = document.createElement("div"); t.className = "tag silo"; t.textContent = `${v.name}, kuni ${v.h} m`; return { t, v }; }); tagS.className = "tag silo"; tagE.className = "tag"; tagE.textContent = "Tartu Milli elevaator"; over.prepend(tagS, tagE, ...tagV.map((q) => q.t));
  const mid = DATA.silos.reduce((s, m) => [s[0] + m.cx / DATA.silos.length, s[1] + m.cy / DATA.silos.length], [0, 0]), mill = DATA.elevator;
  function labels() {
    const wide = host.clientWidth >= 560;
    if (S.silos && !M.on) { tagS.textContent = wide ? "Uued viljamahutid, 35 m" : "Mahutid"; S.vol ? place(tagS, v3(mid[0], mid[1], DATA.silos[0].top), -40) : place(tagS, v3(mid[0], mid[1], eng.ground5(mid[0], mid[1])), -34); } else tagS.style.display = "none";
    if (layers.existing && wide && !M.on) place(tagE, v3(mill[0], mill[1], mill[2]), 4); else tagE.style.display = "none";
    for (const { t, v } of tagV) if (S.vol && wide && !M.on) place(t, v3(v.cx, v.cy, v.top), v.id === "F" ? -34 : 4); else t.style.display = "none";
    while (tags.length < S.boxes.length) { const t = document.createElement("div"); t.className = "tag plan"; over.prepend(t); tags.push(t); }
    const show = S.planned && layers.planned;
    tags.forEach((t, i) => { const b = S.boxes[i]; if (!b || !show || i === S.sel) { t.style.display = "none"; return; } t.textContent = host.clientWidth < 560 ? b.id : `${b.id}, ${b.floors} k`; place(t, v3(b.cx, b.cy, top(b)), 3); });
    const b = show && S.sel !== null ? S.boxes[S.sel] : null;
    if (b) { bar.children[2].textContent = `${b.id}, ${b.floors} k`; place(bar, v3(b.cx, b.cy, top(b)), 10, 125); } else bar.style.display = "none";
    if (S.nb !== null) { tagNb.textContent = N[S.nb].address; place(tagNb, nbCentre[S.nb], 6); } else tagNb.style.display = "none";
    const w = S.nb !== null && worstNow && worstNow.best; if (w) { tagW.textContent = `Otsingu halvim koht, ${w.floors} k`; place(tagW, v3(w.cx, w.cy, top(w)), 3); } else tagW.style.display = "none";
    noiseLabels();
    const d = new T.Vector3(); cam.getWorldDirection(d);
    $("needle").setAttribute("transform", `rotate(${(-Math.atan2(d.x + cam.up.x * 1e-4, -d.z) * 180 / Math.PI - DATA.convergence).toFixed(1)} 23 23)`);
  }
  function view(kind) {
    if (!controls) return;
    const asp = cam.aspect, k = Math.max(1, 1.45 / asp), t = target0.clone();
    if (kind === "top") cam.position.set(t.x, t.y + 830 * Math.max(1, 1.05 / asp), t.z + 1);
    else if (kind === "sun") { const s = sunNow(), e = Math.max(s.el, 4) * Math.PI / 180, a = s.az * Math.PI / 180; cam.position.copy(t).add(new T.Vector3(Math.sin(a) * Math.cos(e), Math.sin(e), -Math.cos(a) * Math.cos(e)).multiplyScalar(900 * k)); }
    else if (kind === "noise") { t.copy(v3(95, -110, 13)); cam.position.set(t.x - 150 * k, t.y + 290 * k, t.z + 370 * k); }
    else cam.position.set(t.x - 260 * k, t.y + 330 * k, t.z + 430 * k);
    if (kind === "sw") t.z += 40;
    controls.target.copy(t); controls.update(); redraw();
  }
  function resize() { const w = host.clientWidth, h = host.clientHeight; if (!renderer || !w || !h) return; renderer.setSize(w, h, false); renderer.domElement.style.width = w + "px"; renderer.domElement.style.height = h + "px"; cam.aspect = w / h;
    const pad = innerWidth < 761 ? 130 : 90; cam.setViewOffset(w, h, 0, pad / 2, w, h); cam.updateProjectionMatrix(); drawTrack(); drawCal(); redraw(); }
  function frame() { if (dirty && renderer) { dirty = false; if (shadowDirty) { renderer.shadowMap.needsUpdate = true; shadowDirty = false; } renderer.render(scene, cam); labels(); } requestAnimationFrame(frame); }

  // ---------------------------------------------------------------- lohistamine ja valimine
  const ray = new T.Raycaster(), ptr = new T.Vector2(), plane = new T.Plane(new T.Vector3(0, 1, 0), 0), hit = new T.Vector3();
  let drag = null, down = null, moveQ = 0;
  const aim = (e) => { const r = renderer.domElement.getBoundingClientRect(); ptr.set((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2); ray.setFromCamera(ptr, cam); };
  const pickPlanned = () => S.planned && layers.planned ? ray.intersectObjects(plannedGrp.children, false)[0] : null;
  function tryMove(i, patch) {
    const b = S.boxes[i], test = (p) => { const q = { ...b, ...p }; return !S.clamp || issue(b) || !issue(q, S.boxes.map((o, k) => k === i ? q : o)); };
    const opt = [patch, "cx" in patch && { cx: patch.cx }, "cy" in patch && { cy: patch.cy }].filter(Boolean).find(test);
    if (!opt) return false;
    Object.assign(b, opt); b.base = +eng.baseOf(b).toFixed(2); return true;
  }
  if (renderer) {
    const dom = renderer.domElement;
    dom.addEventListener("pointerdown", (e) => {
      if (!e.isPrimary) { if (drag) endDrag(); return; }
      down = { x: e.clientX, y: e.clientY }; if (e.button !== 0) return;
      aim(e); const h = pickPlanned(); if (!h) return;
      const i = h.object.userData.i, b = S.boxes[i]; plane.constant = -h.point.y; ray.ray.intersectPlane(plane, hit);
      drag = { i, dx: b.cx - hit.x, dy: b.cy + hit.z, before: JSON.stringify(S.boxes), moved: false }; controls.enabled = false; if (S.sel !== i) selectB(i);
      try { dom.setPointerCapture(e.pointerId); } catch (_) { /* sünteetiline sündmus */ }
    }, true);
    dom.addEventListener("pointermove", (e) => {
      if (!drag) { if (e.pointerType === "mouse" && !e.buttons) { aim(e); dom.style.cursor = pickPlanned() ? "grab" : ""; } return; }
      if (!drag.moved && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 4) return;
      drag.moved = true; dom.style.cursor = "grabbing"; aim(e);
      if (!ray.ray.intersectPlane(plane, hit)) return;
      const p = { cx: +(hit.x + drag.dx).toFixed(2), cy: +(drag.dy - hit.z).toFixed(2) };
      cancelAnimationFrame(moveQ); moveQ = requestAnimationFrame(() => { if (drag && tryMove(drag.i, p)) update(true); });
    });
    const endDrag = () => { const d = drag; drag = null; controls.enabled = true; dom.style.cursor = ""; if (d && d.moved) { undo.push(d.before); $("hint").hidden = true; update(); } };
    dom.addEventListener("pointerup", (e) => {
      if (drag) return endDrag();
      if (!down || e.button !== 0 || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
      aim(e); const h = layers.existing ? ray.intersectObjects([bNb.mesh, bOther.mesh, ground, ...(S.silos ? [bSilo.mesh] : []), ...(S.vol ? [bVol.mesh] : [bGone.mesh])], false)[0] : null;
      if (h && h.object === bNb.mesh) { const f = h.faceIndex * 3, q = bNb.faces.find((r) => f >= r.from && f < r.to); if (q) selectNb(q.nb); } else if (S.sel !== null) selectB(null);
    });
    dom.addEventListener("pointercancel", endDrag);
  }
  /* Hoone i halvimasse kohta. Kui „Hoia hooned lubatud alas” on sees, hoiab ka siin 8 m vahet: vajadusel läheb hoone halvimasse kohta, mis vahet hoiab, ja teade ütleb seda. */
  function putWorst(i, w) {
    const id = S.boxes[i].id, p = eng.placeWorst(S.nb, S.date, S.boxes, i, w, S.fh, keepOld(), S.byLimit), m = P.fire_gap;
    const why = p.exact ? "" : p.gap < 0.05 ? `Punase raami kohal kattuks ${id} hoonega ${p.near.id}` : `Punase raami kohal jääks hoonete ${id} ja ${p.near.id} vahele ${et(p.gap)} m, vaja on ${m} m`;
    const to = p.exact || !S.clamp ? w : p.b;
    if (!to) { note = `${why}. Kohta, mis hoiaks teiste hoonetega ${m} m vahet ja ${S.byLimit ? "viiks selle maja punkte üle piiri" : "varjaks seda maja"}, otsing ei leidnud. ${id} jäi paigale.`; detail(); return; }
    const b = { cx: to.cx, cy: to.cy, rot: to.rot, length: w.length, width: w.width, floors: w.floors }; b.base = +eng.baseOf(b).toFixed(2);
    const r = eng.evaluate(S.date, [b], S.fh, keepOld(), S.nb).rows[S.nb], take = (q) => S.byLimit ? `viiks see üksi üle piiri ${q.over} punkti` : `võtaks see üksi keskmiselt ${et(q.loss, 2)} h`;
    nextNote = p.exact ? `${id} on nüüd punase raami kohal.` : !S.clamp ? `${why}. Piirang on vahelehel „Hooned” välja lülitatud, seepärast viidi ${id} siiski sinna.`
      : `${why}. Seepärast viidi ${id} halvimasse kohta, mille otsing leidis nii, et vahe teiste hoonetega on vähemalt ${m} m. Seal ${take(r)}, punase raami kohal ${S.byLimit ? `${worstNow.row.over} punkti` : `${et(worstNow.row.loss, 2)} h`}.`;
    change(() => { Object.assign(S.boxes[i], b); S.sel = i; });
  }
  function floors(i, d) { const f = Math.max(3, Math.min(8, S.boxes[i].floors + d)); if (f !== S.boxes[i].floors) change(() => { S.boxes[i].floors = f; }); }
  let flashT = 0;
  function flash(t) { $("hint").textContent = t; $("hint").hidden = false; clearTimeout(flashT); flashT = setTimeout(() => { $("hint").hidden = true; }, 3500); }
  function turn(i, d) {
    const before = JSON.stringify(S.boxes);
    if (tryMove(i, { rot: (S.boxes[i].rot + d + 180) % 180 })) { undo.push(before); update(); } else flash("Nii pööratuna läheks hoone lubatud alast välja või teisele liiga lähedale. Nihuta enne või lülita piirang välja (Hooned).");
  }
  bar.addEventListener("click", (e) => { const a = e.target.dataset.a; if (!a || S.sel === null) return; a[0] === "f" ? floors(S.sel, a[1] === "+" ? 1 : -1) : turn(S.sel, a[1] === "+" ? 5 : -5); });

  // ---------------------------------------------------------------- juhtnupud
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  function showTab(id) { tabs.forEach((t) => { const on = t.id === id; t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1; $(t.getAttribute("aria-controls")).hidden = !on; }); }
  tabs.forEach((t, i) => { t.onclick = () => showTab(t.id); t.onkeydown = (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { const n = tabs[(i + d + tabs.length) % tabs.length]; showTab(n.id); n.focus(); } }; });
  const refs = P.dates.map((d) => [d, `${+d.slice(8)}. ${MON3[+d.slice(5, 7) - 1]}`]);
  chips("rd", refs, S.date, (v) => setDate(v));
  const setWorst = (v) => { S.worst = +v; mark("wf", v); computeWorst(); drawGhost(); lead(); S.nb === null ? list() : detail(); };
  chips("wf", P.worst_floors.map((f) => [f, String(f)]), S.worst, setWorst);
  chips("allf", [3, 4, 5, 6].map((f) => [f, `${f} korrust`]), "", (v) => change(() => S.boxes.forEach((b) => { b.floors = +v; })));
  chips("base", [["kaart", "Kaart"], ["foto", "Ortofoto"], ["off", "Puudub"]], S.base, (v) => { S.base = v; mark("base", v); credits(); paintGround(); });
  chips("heat", [["off", "Ei näita"], ["loss", "Plaani tõttu kadunud"], ["sun", "Alles jäävad"]], S.heat, (v) => { S.heat = v; mark("heat", v); drawHeat(); });
  const SWATCH = { planned: "#7b5cf0", existing: "#e6e1d6", dp33: "#8fb4c2", dp33v: "#b7cdd2", noise: "#3076b3" };
  $("layers").innerHTML = DATA.layer_groups.map((g) => `<div class="field"><label for="lg-${g.id}">${SWATCH[g.id] ? `<i class="sw" style="--c:${SWATCH[g.id]};margin-right:8px"></i>` : ""}${esc(g.title)}</label><input type="checkbox" id="lg-${g.id}" data-oms-layer-group="${g.id}" ${g.id === "noise" ? "" : "checked"} style="width:22px;height:22px"></div>`).join("");
  const setBg = (silos, vol) => { const z = vol !== S.vol; S.silos = silos; S.vol = vol; eng.setBackground(silos, vol); $("silos_on").checked = $("lg-dp33").checked = silos; $("volumes_on").checked = $("lg-dp33v").checked = vol; if (z) paintGround(); };
  const bgChange = (silos, vol) => { setBg(silos, vol); computeWorst(); drawGhost(); update(); };
  $("silos_on").onchange = (e) => bgChange(e.target.checked, S.vol);
  $("volumes_on").onchange = (e) => bgChange(S.silos, e.target.checked);
  $("layers").onchange = (e) => { const id = e.target.dataset.omsLayerGroup; if (id === "noise") return noiseOn(e.target.checked); if (id === "dp33") return bgChange(e.target.checked, S.vol); if (id === "dp33v") return bgChange(S.silos, e.target.checked); layers[id] = e.target.checked; drawPlanned(); if (id === "zone" || id === "streets") paintGround(); };
  $("losskey").innerHTML = LOSS.map((l) => `<span><i class="sw" style="--c:var(${l[1]})"></i>${l[2]}</span>`).join("");
  $("minute").oninput = (e) => { stop(); setMinute(+e.target.value); };
  let dayT = 0;
  $("day").oninput = (e) => { const d = new Date(Date.parse(DATA.year + "-01-01") + e.target.value * 864e5).toISOString().slice(0, 10); S.date = d; $("dayl").textContent = dateText(d); mark("rd", d); updateSun(); clearTimeout(dayT); dayT = setTimeout(() => setDate(d), 90); };
  let timer = 0;
  const stop = () => { clearInterval(timer); timer = 0; $("play").textContent = "▶"; $("play").setAttribute("aria-label", "Mängi päev läbi"); };
  $("play").onclick = () => { if (timer) return stop(); $("play").textContent = "❚❚"; $("play").setAttribute("aria-label", "Peata"); const day = []; for (let m = 240; m <= 1380; m += 5) if (eng.sunAt(S.date, m).el > 0) day.push(m); let k = day.findIndex((m) => m > S.minute); if (k < 0) k = 0; timer = setInterval(() => { setMinute(day[k]); k = (k + 1) % day.length; }, 70); };
  $("planned_on").onchange = (e) => { S.planned = e.target.checked; computeWorst(); drawGhost(); update(); };
  $("keep").onchange = (e) => { S.keep = e.target.checked; computeWorst(); drawGhost(); update(); };
  $("clamp").onchange = (e) => { S.clamp = e.target.checked; };
  const showFh = () => { $("fh").value = S.fh; $("fhv").textContent = et(S.fh) + " m"; };
  $("fh").oninput = (e) => { S.fh = +e.target.value; showFh(); computeWorst(); drawGhost(); update(); };
  $("blist").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; if (b.dataset.f) floors(+b.dataset.i, +b.dataset.f); else { selectB(+b.dataset.b === S.sel ? null : +b.dataset.b); } };
  $("bedit").addEventListener("input", (e) => { const k = e.target.dataset.e; if (!k) return; const before = JSON.stringify(S.boxes); if (tryMove(S.sel, { [k]: +e.target.value })) { undo.push(before); const id = e.target.id; update(); $(id).focus(); } else e.target.value = S.boxes[S.sel][k]; });
  $("bedit").addEventListener("click", (e) => { if (e.target.id === "del") change(() => { S.boxes.splice(S.sel, 1); S.sel = null; }); });
  $("undo").onclick = () => { if (!undo.length) return; S.boxes = JSON.parse(undo.pop()); if (S.sel !== null && !S.boxes[S.sel]) S.sel = null; update(); };
  function newId() { while ([...S.boxes, ...DATA.planned].some((b) => b.id === "H" + nextId)) nextId++; return "H" + nextId++; }      // tunnus, mida ühelgi hoonel veel ei ole
  $("add").onclick = () => { const c = eng.candidates(40, 16, 8, 15).find((c) => S.boxes.every((b) => Engine.gap(b, c) >= P.fire_gap)); if (!c) { $("copied").textContent = "Vaba kohta 40 × 16 m hoonele ei ole."; return; } change(() => { S.boxes.push({ id: newId(), cx: +c.cx.toFixed(2), cy: +c.cy.toFixed(2), length: 40, width: 16, rot: c.rot, floors: 4, base: +c.base.toFixed(2) }); S.sel = S.boxes.length - 1; }); };
  $("copy").onclick = async () => {
    const [ox, oy] = DATA.origin, r2 = (v) => +v.toFixed(2), fc = { type: "FeatureCollection", name: "planned_buildings", crs: { type: "name", properties: { name: "urn:ogc:def:crs:EPSG::3301" } }, features: S.boxes.map((b) => { const c = Engine.corners(b).map(([x, y]) => [r2(x + ox), r2(y + oy)]); return { type: "Feature", properties: { id: b.id, status: "hypothetical", cx: r2(b.cx + ox), cy: r2(b.cy + oy), length_m: b.length, width_m: b.width, rotation_deg: b.rot, floors: b.floors }, geometry: { type: "Polygon", coordinates: [[...c, c[0]]] } }; }) };
    try { await navigator.clipboard.writeText(JSON.stringify(fc, null, 1)); $("copied").textContent = "Paigutus on lõikelaual. Salvesta see faili data/overrides/planned-buildings.geojson ja käivita arvutus uuesti, kui tahad selle avaldatud tulemuseks teha."; } catch (_) { $("copied").textContent = "Brauser ei lubanud lõikelauale kirjutada."; }
  };
  $("q").oninput = list; $("sort").onchange = list;
  $("list").onclick = (e) => { const b = e.target.closest("button"); if (b) selectNb(+b.dataset.n, true); };
  $("detail").addEventListener("click", (e) => {
    const id = e.target.id;
    if (id === "back") selectNb(null);
    else if (id === "o0" || id === "o1") { S.byLimit = id === "o1"; computeWorst(); drawGhost(); detail(); }
    else if (id === "wm") { S.map = !S.map; computeWorst(); drawGhost(); detail(); }
    else if (id === "wput") { const w = worstNow.best; let i = S.sel; if (i === null) i = S.boxes.map((b, k) => [Math.hypot(b.cx - w.cx, b.cy - w.cy), k]).sort((a, b) => a[0] - b[0])[0]?.[1] ?? null; if (i === null) return; putWorst(i, w); }
    else if (id === "wall") { $("wmsg").textContent = "Otsin …"; e.target.disabled = true; setTimeout(() => { let res; change(() => { res = eng.worstLayout(S.nb, S.date, S.boxes, S.fh, S.keep); S.boxes = res.list.map((b) => ({ ...b, cx: +b.cx.toFixed(2), cy: +b.cy.toFixed(2), base: +b.base.toFixed(2) })); S.planned = true; $("planned_on").checked = true; S.sel = null; }); setTimeout(() => { if ($("wmsg")) $("wmsg").textContent = "Hooned on paigutatud ükshaaval sinna, kus see naaber kaotab kõige rohkem. Tulemus on ligikaudne halvim." + (res.failed ? ` ${res.failed} hoonet ei mahtunud enam alale.` : ""); }, 120); }, 30); }
    else if (id === "cal") { const h = calHit(e); if (h) { setMinute(h.m); setDate(calDates[h.j]); } }
  });
  $("detail").addEventListener("pointermove", (e) => { if (e.target.id !== "cal" || !cal) return; const h = calHit(e); if (!h) return; const [b, a] = cal[h.j][h.k]; $("calt").textContent = `${dateText(calDates[h.j])} kell ${hhmm(h.m)}: ${b ? `päikest saab ${Math.round(a * 100)}% fassaadipunktidest, ilma plaanita ${Math.round(b * 100)}%` : "otsest päikest ei ole"}`; });
  document.querySelector("[data-oms-reset]").onclick = () => { Object.assign(S, { planned: true, keep: false, fh: P.floor_height, boxes: canon(), sel: null, worst: 6, byLimit: false }); setBg(true, true); undo = []; $("planned_on").checked = true; $("keep").checked = false; showFh(); setWorst(6); noiseReset(); setDate(P.canonical_date); };
  document.querySelectorAll("[data-view]").forEach((b) => { b.onclick = () => view(b.dataset.view); }); $("north").onclick = () => view("top");
  addEventListener("keydown", (e) => { if (S.sel === null || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return; const d = { ArrowUp: [0, 1], ArrowDown: [0, -1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }[e.key], b = S.boxes[S.sel]; if (d && !e.target.closest('[role="tab"]')) { e.preventDefault(); const before = JSON.stringify(S.boxes); if (tryMove(S.sel, { cx: b.cx + d[0] * 2, cy: b.cy + d[1] * 2 })) { undo.push(before); update(); } } });

  // ---------------------------------------------------------------- müra
  const nz = await NoiseModel.Noise.create(ND, (x, y) => eng.ground5(x, y)), NOISE = NoiseModel.Noise;
  const nCan = document.createElement("canvas"), NPX = 2; nCan.width = Math.round(EW * NPX); nCan.height = Math.round(EH * NPX);
  const nTex = new T.CanvasTexture(nCan); nTex.colorSpace = T.SRGBColorSpace; nTex.anisotropy = 8;
  const nMesh = new T.Mesh(gGeo, new T.MeshBasicMaterial({ map: nTex, transparent: true, opacity: 0.86, depthWrite: false, side: T.DoubleSide, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 })); nMesh.visible = false; nMesh.renderOrder = 2;
  const wallGrp = new T.Group(), spotGrp = new T.Group(), srcGrp = new T.Group();
  const shell = new T.Mesh(new T.BufferGeometry(), new T.MeshLambertMaterial({ color: 0x3f8fd0, transparent: true, opacity: 0.3, side: T.DoubleSide, depthWrite: false })); shell.visible = false; shell.renderOrder = 3;
  scene.add(nMesh, wallGrp, spotGrp, srcGrp, shell);
  const scen = () => `${M.time}_${M.state}`, limit = (cat) => ND.limits[cat][M.time], TIME = { night: "öösel kl 23–07", day: "päeval kl 07–23" };
  const STATE = { dryer: "viljakuivati töötab", base: "viljakuivati ei tööta", mitigated: "viljakuivati töötab leevendusmeetmetega" };
  const nMap = () => ND.maps.find((m) => m.scenario === scen() && m.extension === (S.silos && M.state === "dryer")) || ND.maps.find((m) => m.scenario === scen());
  const nUnpacked = new Map(), grid8 = async (key, z) => { if (!nUnpacked.has(key)) nUnpacked.set(key, await unpack(z, Uint8Array)); return nUnpacked.get(key); };
  let nJob = { dead: true }, nTimer = 0, nCache = {}, nParity = null, nStatus = "";

  function paintNoise(x0, y1, cell, w, h, colour, above) {        // ruudud ja piirväärtuse joon pinnale
    const g = nCan.getContext("2d"), X = (i) => (x0 + i * cell - X0) * NPX, Y = (j) => (Y1 - y1 + j * cell) * NPX, s = cell * NPX;
    g.clearRect(0, 0, nCan.width, nCan.height);
    for (let j = 0; j < h; j++) for (let i = 0; i < w;) { const c = colour(j * w + i); let k = i + 1; while (k < w && colour(j * w + k) === c) k++; if (c) { g.fillStyle = c; g.fillRect(X(i), Y(j), s * (k - i), s); } i = k; }
    if (above) {
      g.strokeStyle = "#101418"; g.lineWidth = 2.6; g.lineCap = "square"; g.beginPath();
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) { const a = above(j * w + i); if (a === null) continue;
        if (i + 1 < w) { const b = above(j * w + i + 1); if (b !== null && b !== a) { g.moveTo(X(i + 1), Y(j)); g.lineTo(X(i + 1), Y(j + 1)); } }
        if (j + 1 < h) { const b = above((j + 1) * w + i); if (b !== null && b !== a) { g.moveTo(X(i), Y(j + 1)); g.lineTo(X(i + 1), Y(j + 1)); } } }
      g.stroke();
    }
    nTex.needsUpdate = true;
  }
  const DIFF = [["#1d5fa8", "arvutus vähemalt 2 klassi vaiksem"], ["#9cc3e8", "1 klass vaiksem"], ["#dcdcd8", "sama 5 dB klass"], ["#f3b58a", "1 klass valjem"], ["#b8480f", "arvutus vähemalt 2 klassi valjem"], ["#8f8a5a", "hoonestus on muutunud, ei võrdle"]];
  const diffMap = () => ND.maps.find((m) => m.scenario === scen() && ND.check.grids[m.id]);
  const trafficImg = {}; let nDraw = 0;

  async function drawNoise() {              // pildi lahtipakkimise ajal võib vaade vahetuda: siis joonistab uuem kutse
    const my = ++nDraw, old = () => my !== nDraw, calc = M.on && M.view === "calc"; nFresh();
    nMesh.visible = M.on && (M.view !== "calc" || nMapReady()); nMesh.position.y = calc ? M.h - 2 + 0.2 : 0.15;
    shell.visible = calc && M.shell && !!nCache.vol; wallGrp.visible = calc && S.planned && layers.planned; spotGrp.visible = M.on && M.view === "report"; srcGrp.visible = M.on && M.view !== "traffic";
    noisePanel();
    if (!M.on) { M.nb = M.own = null; paintNeighbours(); return redraw(); }
    if (M.view === "report") {
      const m = nMap(), z = await grid8(m.id, m.z), lim = limit(M.cat); if (old()) return;
      paintNoise(ND.extent[0], ND.extent[3], 1, m.w, m.h, (i) => z[i] ? noiseColor(z[i]) : null, (i) => z[i] ? z[i] >= lim : null);
      clean(spotGrp);
      const mesh = new T.InstancedMesh(new T.SphereGeometry(1.1, 10, 8), new T.MeshBasicMaterial(), Math.max(1, m.spots.length)), o = new T.Object3D(), c = new T.Color(); mesh.count = m.spots.length;
      m.spots.forEach(([x, y, v], i) => { o.position.set(x / 10, eng.ground5(x / 10, y / 10) + 2, -y / 10); o.updateMatrix(); mesh.setMatrixAt(i, o.matrix); mesh.setColorAt(i, c.set(noiseColor(v))); }); spotGrp.add(mesh);
      M.nb = null;
    } else if (M.view === "diff") {
      const m = diffMap();
      if (m) {
        const g = ND.check.grids[m.id], a = await grid8("g" + m.id, g.z), z = await grid8(m.id, m.z), cell = ND.check.cell; if (old()) return;
        const col = new Array(a.length).fill(null);
        for (let j = 0, i = 0; j < g.h; j++) for (let k = 0; k < g.w; k++, i++) { const r = z[Math.floor((j + 0.5) * cell) * m.w + Math.floor((k + 0.5) * cell)]; if (!a[i] || !r) continue; if (a[i] === 255) { col[i] = DIFF[5][0]; continue; } const d = Math.floor(a[i] / 5) - r / 5; col[i] = DIFF[Math.max(-2, Math.min(2, d)) + 2][0]; }
        paintNoise(ND.extent[0], ND.extent[3], cell, g.w, g.h, (i) => col[i]);
      } else { nCan.getContext("2d").clearRect(0, 0, nCan.width, nCan.height); nTex.needsUpdate = true; }
      M.nb = null;
    } else if (M.view === "traffic") {
      const t = ND.traffic.find((q) => q.id === M.time), img = trafficImg[t.id] ||= Object.assign(new Image(), { src: t.img }); await img.decode(); if (old()) return;
      const g = nCan.getContext("2d"), [a, b, c, d] = t.extent; g.clearRect(0, 0, nCan.width, nCan.height); g.drawImage(img, (a - X0) * NPX, (Y1 - d) * NPX, (c - a) * NPX, (d - b) * NPX); nTex.needsUpdate = true; M.nb = null;
    } else drawCalc();
    drawSources(); paintNeighbours(); redraw();
  }

  function drawCalc() {
    const sc = scen(), lim = limit(M.cat), c = nCache;
    if (nMapReady()) { const { E, w, h, step, x0, y1, mask } = c.map, L = nz.level(E, sc); paintNoise(x0 - step / 2, y1 + step / 2, step, w, h, (i) => mask[i] && L[i] >= 30 ? noiseColor(L[i]) : null, (i) => mask[i] ? L[i] >= lim : null); }
    if (c.nb) { const L = nz.level(c.nb.E, sc); M.nb = []; c.nb.owner.forEach((o, i) => { if (!(M.nb[o] >= L[i])) M.nb[o] = L[i]; }); }
    clean(wallGrp); M.own = null;
    if (c.own && c.own.F.length) {
      const L = nz.level(c.own.E, sc), pos = [], col = [], k = new T.Color(); M.own = [];
      c.own.F.forEach((f, i) => {
        const r = (M.own[f.k] ||= []); r[f.f] = Math.max(r[f.f] ?? 0, L[i]);
        const x = f.x - f.nx * 0.85, y = f.y - f.ny * 0.85, tx = -f.ny * (f.w / 2 - 0.12), ty = f.nx * (f.w / 2 - 0.12), z0 = f.z - 1.5 + 0.12, z1 = z0 + c.own.fh - 0.24; k.set(noiseColor(L[i]));
        for (const [s, z] of [[-1, z0], [1, z0], [1, z1], [-1, z0], [1, z1], [-1, z1]]) { pos.push(x + tx * s, z, -(y + ty * s)); col.push(k.r, k.g, k.b); }
      });
      const g = new T.BufferGeometry(); g.setAttribute("position", new T.Float32BufferAttribute(pos, 3)); g.setAttribute("color", new T.Float32BufferAttribute(col, 3));
      wallGrp.add(new T.Mesh(g, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide })));
    }
    if (c.vol && M.shell) { const { E, nx, ny, nz: n, at } = c.vol, p = NoiseModel.isosurface(nz.level(E, sc), nx, ny, n, lim, at), g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(p, 3)); g.computeVertexNormals(); shell.geometry.dispose(); shell.geometry = g; }
    noisePanel();
  }

  /* Arvutus taustal: enne fassaadid, siis kaart ja lõpuks ruumivõrk. Uus muudatus katkestab poolelioleva. */
  const nMapReady = () => !!nCache.map && nCache.map.hgt === M.h;                     // kaart on arvutatud just valitud kõrgusel
  const nKey = () => JSON.stringify([active(), S.fh, S.silos, S.vol, keepOld()]);      // olukord, mille kohta vahemälu kehtib
  async function runNoise() {
    nJob.dead = true; const job = nJob = { dead: false };
    if (!M.on || M.view !== "calc") return;
    const key = nKey();
    if (nCache.key !== key) { nCache = { key }; nz.scene({ silos: S.silos, volumes: S.vol, keep: keepOld(), boxes: active(), floorHeight: S.fh, parapet: P.parapet }); }
    const c = nCache, say = (t) => (p) => { nStatus = `${t} ${Math.round(p * 100)}%`; $("nstat").textContent = nStatus; }, opt = (t, o = {}) => ({ token: job, progress: say(t), ...o });
    const [dx, dy, dw, dh] = ND.domain;
    if (!c.own) {
      const F = NOISE.facades(active(), S.fh), E = await nz.run(F.map((f) => f.x), F.map((f) => f.y), F.map((f) => f.z), opt("Arvutan fassaade")); if (!E) return; c.own = { F, E, fh: S.fh };
    }
    if (!c.nb) {
      const X = [], Y = [], Z = [], owner = [], level = [], hub = ND.model.hub;       // sama keskpunkt ja raadius mis arvutuskäigus (seitse tabeli allikat)
      N.forEach((_, i) => { for (const p of eng.byOwner[i]) { const a = eng.normal[p] * Math.PI / 180, x = eng.xyz[p * 3] + 0.7 * Math.sin(a), y = eng.xyz[p * 3 + 1] + 0.7 * Math.cos(a); if (Math.hypot(x - hub[0], y - hub[1]) < ND.model.reach && x > dx && x < dx + dw && y < dy && y > dy - dh) { X.push(x); Y.push(y); Z.push(eng.xyz[p * 3 + 2]); owner.push(i); level.push(eng.level[p]); } } });
      const E = await nz.run(X, Y, Z, opt("Arvutan naabermaju")); if (!E) return; c.nb = { E, owner, level };
    }
    drawNoise(); noiseParity();
    if (!nMapReady()) {
      const step = 4, w = dw / step, h = dh / step, x0 = dx + step / 2, y1 = dy - step / 2, X = new Float32Array(w * h), Y = new Float32Array(w * h), Z = new Float32Array(w * h), mask = new Uint8Array(w * h), hgt = M.h;
      for (let j = 0, i = 0; j < h; j++) for (let k = 0; k < w; k++, i++) { X[i] = x0 + k * step; Y[i] = y1 - j * step; const g = eng.ground5(X[i], Y[i]); Z[i] = g + hgt; mask[i] = nz.height(X[i], Y[i]) < Z[i] - 0.3 ? 1 : 0; }
      const E = await nz.run(X, Y, Z, opt("Arvutan kaarti", { rows: { nx: w, ny: h, x0, y1, step }, mask })); if (!E) return; c.map = { E, w, h, step, x0, y1, mask, hgt }; drawNoise();
    }
    if (!c.vol && M.shell) {
      const step = small ? 10 : 8, dz = 5, w = Math.floor(dw / step), h = Math.floor(dh / step), n = 12, x0 = dx + step / 2, y1 = dy - step / 2, parts = [];
      for (let k = 0; k < n; k++) {
        const X = new Float32Array(w * h), Y = new Float32Array(w * h), Z = new Float32Array(w * h);
        for (let j = 0, i = 0; j < h; j++) for (let q = 0; q < w; q++, i++) { X[i] = x0 + q * step; Y[i] = y1 - j * step; Z[i] = eng.ground5(X[i], Y[i]) + 1 + k * dz; }
        const E = await nz.run(X, Y, Z, { token: job, rows: { nx: w, ny: h, x0, y1, step }, progress: (p) => say("Arvutan ruumi")((k + p) / n) }); if (!E) return; parts.push(E);
      }
      const E = Object.fromEntries(NoiseModel.GROUPS.map((g) => { const a = new Float32Array(w * h * n); parts.forEach((p, k) => a.set(p[g], k * w * h)); return [g, a]; }));
      c.vol = { E, nx: w, ny: h, nz: n, at: (i, j, k) => { const x = x0 + i * step, y = y1 - j * step; return [x, eng.ground5(x, y) + 1 + k * dz, -y]; } };
    }
    nStatus = ""; drawNoise();
  }
  function nFresh() { if (nCache.key !== nKey()) { nCache = {}; M.nb = M.own = null; } }      // vana paigutuse tasemeid ei näita
  function noiseStale() { nJob.dead = true; nFresh(); wallGrp.visible = false; if (M.view === "calc") shell.visible = false; }
  function noiseSoon() { clearTimeout(nTimer); if (M.on) nTimer = setTimeout(() => { drawNoise(); runNoise(); }, 60); }
  function noiseParity() {              // brauseri ja arvutuskäigu võrdlus avaldatud olukorras
    if (!published() || !sameBoxes() || !S.planned || nParity !== null) return;
    const c = nCache, id = new Map(N.map((n, i) => [String(n.etak_id), i])), got = new Map(), put = (k, L, i) => { const a = got.get(k) || ND.scenarios.map(() => 0); L.forEach((l, s) => { a[s] = Math.max(a[s], l[i]); }); got.set(k, a); };
    const A = ND.scenarios.map((s) => nz.level(c.nb.E, s)), B = ND.scenarios.map((s) => nz.level(c.own.E, s));
    c.nb.owner.forEach((o, i) => put(`n${o}|${c.nb.level[i] + 1}`, A, i)); c.own.F.forEach((f, i) => put(`p${DATA.planned[f.k].id}|${f.f + 1}`, B, i));
    let worst = 0, sum = 0, n = 0, off = 0; const seen = new Set();           // off = tase, mis 0,1 dB täpsusega erineb avaldatust
    for (const [kind, oid, fl, ...v] of ND.levels) { const k = kind === "planned" ? `p${oid}|${fl}` : `n${id.get(oid)}|${fl}`, g = got.get(k); seen.add(k); if (!g) { worst = 99; off++; continue; } v.forEach((q, s) => { const d = Math.abs(q - g[s]); worst = Math.max(worst, d); sum += d; n++; if (g[s].toFixed(1) !== q.toFixed(1)) off++; }); }
    if ([...got.keys()].some((k) => !seen.has(k))) { worst = 99; off++; }   // brauser arvutas korruse, mida arvutuskäigu tabelis ei ole
    nParity = { worst, mean: sum / n, n, off }; document.documentElement.dataset.noiseParity = `${off}/${worst.toFixed(3)}`; noisePanel();
  }

  // müraallikad, mõõtepunktid ja sildid
  const srcNow = () => (S.vol && M.view === "calc" ? ND.src1 : ND.src0), running = (g) => !(g === "elevator" && M.time === "night") && !((g === "dryer" || g === "bucket") && M.state === "base");
  const SRC_TAGS = [["mill", "Veski katuseseadmed"], ["elevator", "Elevaatori summuti, 104 dB"], ["dryer", "Kuivati väljapuhe, 97 dB"], ["bucket", "Kopp-elevaator, 95 dB"]].map(([g, n]) => { const t = document.createElement("div"); t.className = "tag noise"; over.append(t); return { g, n, t }; });
  const MP_TAGS = ND.measured.map((m) => { const t = document.createElement("div"); t.className = "tag"; t.textContent = `Mõõdetud ${m.laeq_2023_07_26} dB`; t.title = m.name; over.append(t); return { m, t }; });
  function drawSources() {
    clean(srcGrp);
    for (const s of srcNow()) { const on = running(s.group), m = new T.Mesh(new T.SphereGeometry(1.5, 14, 10), new T.MeshBasicMaterial({ color: on ? 0xffd84a : 0x8b949c, depthTest: false, transparent: true })); m.renderOrder = 6; m.position.copy(v3(s.x, s.y, s.z)); srcGrp.add(m); }
  }
  function noiseLabels() {
    const show = M.on && M.view !== "traffic", wide = host.clientWidth >= 560;
    for (const { g, n, t } of SRC_TAGS) { if (!show || (!wide && !running(g))) { t.style.display = "none"; continue; } const p = srcNow().filter((s) => s.group === g), top_ = p.reduce((a, b) => (b.z > a.z ? b : a)); t.textContent = running(g) ? n : `${n.split(",")[0]}, ei tööta`; t.style.opacity = running(g) ? 1 : 0.7; place(t, v3(top_.x, top_.y, top_.z), { bucket: -30, dryer: 9, elevator: 12, mill: 9 }[g]); }
    for (const { m, t } of MP_TAGS) if (M.on && M.view === "report" && wide) place(t, v3(m.x, m.y, eng.ground5(m.x, m.y) + 1.5), 2); else t.style.display = "none";
  }

  // paneel
  const beyond = (v, lim) => Math.round(v * 10) / 10 > lim;      // sama täpsus mis avaldatud tabelis, lisavaru ei ole
  const VIEWS = [["report", "Aruande kaart"], ["calc", "3D kontrollarvutus"], ["diff", "Erinevus"], ["traffic", "Raudtee ja liiklus"]];
  function noisePanel() {
    $("noise_on").checked = $("lg-noise").checked = M.on; $("nbody").hidden = !M.on; if (!M.on) return;
    mark("nview", M.view); mark("ntime", M.time); mark("nstate", M.state); mark("ncat", M.cat); mark("nshell", String(M.shell));
    const calc = M.view === "calc", lim = limit(M.cat), m = nMap(), row = ND.check.rows.find((r) => r.scenario === scen());
    $("nstatebox").hidden = M.view === "traffic"; $("ncalc").hidden = !calc; $("ncatbox").hidden = M.view === "diff" || M.view === "traffic"; $("nhv").textContent = `${M.h} m`; $("nh").value = M.h;
    document.querySelectorAll("#ncat button").forEach((b) => { b.textContent = b.dataset.v === "II" ? `Elamud, ${limit("II")} dB` : `Plaaniala, ${limit("III")} dB`; });
    document.querySelector('#nstate [data-v="mitigated"]').disabled = M.view === "diff";
    const when = `${TIME[M.time]}, ${STATE[M.state]}`;
    $("ntext").innerHTML = {
      report: `<b>Mürahinnang ${esc(m.document)}, joonis ${m.figure}</b>: ${when}${m.extension ? ", nelja uue mahutiga" : ""}. Tase 2 m kõrgusel maapinnast, aruande enda arvutus.${M.state !== "dryer" && S.silos ? " Uute mahutitega kaarti selle olukorra kohta aruandes ei ole." : ""} Täpid on aruande fassaaditasemed.`,
      calc: `<b>Minu kontrollarvutus</b>: ${when}. Arvestab hooneid nii, nagu need praegu vaates on, ka siis, kui sa neid nihutad. Seinte värv näitab taset korruste kaupa.`,
      diff: row ? `<b>Arvutus võrreldes joonisega ${row.figure}</b>: ${when}, tänane hoonestus, 2 m kõrgusel. Samas või naaberklassis on ${et(row.grid_within_one_class * 100, 0)}% võrreldud pinnast, keskmine vahe ${et(row.grid_mean_difference_db)} dB. Raudtee pool on vahe ${et(row.rail_side_difference_db)} dB. Vahed on arvutatud aruande 5 dB klassi keskpaiga suhtes.`
        + ` Võrreldud on ${row.grid_cells.toLocaleString("et")} lahtrit ${row.grid_comparable_cells.toLocaleString("et")}-st, kus hoonestus ei ole muutunud; ülejäänutele aruanne klassi ei anna.`
        + `<br><b>Enne võrdlust seatud tingimus</b>: vähemalt ${et(CR.grid_within_one_class * 100, 0)}% samas või naaberklassis, keskmine vahe pinnal ja fassaadidel kuni ${CR.grid_mean_difference_db} dB, fassaadidel absoluutselt kuni ${CR.facade_mean_abs_difference_db} dB. `
        + (row.criterion_met ? "Selle joonise puhul on tingimus täidetud." : `<span class="bad">Selle joonise puhul ei ole tingimus täidetud</span> (pinnal ${et(row.grid_within_one_class * 100, 0)}%, fassaadidel keskmiselt ${et(row.facade_mean_difference_db)} dB ja absoluutselt ${et(row.facade_mean_abs_difference_db)} dB).`) : "Leevendusmeetmetega olukorda eraldi ei võrdle: aruanne annab summuti sumbuvuse sagedusribade kaupa, aga mitte kuivati enda müra spektrit, seega on meetmete mõju arvutuses tuletatud samalt kaardilt.",
      traffic: `<b>KSH aruande joonis ${M.time === "day" ? 17 : 18}</b>: raudtee- ja liiklusmüra ${TIME[M.time]}. See on väljavõte linna strateegilisest mürakaardist. Tee- ja raudteekiht on pildil üksteise peal, seetõttu loe taset siltidelt, mitte värvilt.${M.time === "night" ? " DP-25-003 ala raudteepoolsel osal on silt 55–59 dB." : ""} Tartu Milli müra siin ei ole ja minu arvutus seda kihti ei sisalda.`,
    }[M.view];
    $("nkey").innerHTML = M.view === "traffic" ? "" : M.view === "diff" ? DIFF.map(([c, l]) => `<span><i class="sw" style="--c:${c}"></i>${l}</span>`).join("") : NCLASS.map(([l, c], i) => `<span><i class="sw" style="--c:${c}"></i>${i === NCLASS.length - 1 ? "üle 70" : `${l}–${l + 5}`}</span>`).join("") + `<span><i class="sw" style="--c:#101418;height:3px"></i>piirväärtus ${lim} dB</span>`;
    $("nshellnote").textContent = M.shell ? `Sinine läbipaistev kest piirab ruumi, kus müra on üle ${lim} dB.` : "";
    if (calc) {
      $("nstat").textContent = nStatus;
      const L3 = limit("III"), L2 = limit("II"), mx = (r) => Math.max(...r);
      $("nown").innerHTML = M.own ? `<table class="nt num"><thead><tr><th>Hoone</th><th>1. korrus</th><th>Valjeim korrus</th></tr></thead><tbody>${M.own.map((r, k) => { const v = mx(r), over_ = beyond(v, L3); return `<tr><td><b>${esc(S.boxes[k].id)}</b></td><td>${et(r[0])} dB</td><td><i class="sw" style="--c:${noiseColor(v)}"></i> ${et(v)} dB, ${r.indexOf(v) + 1}. korrus${over_ ? ` <span class="bad">üle ${L3} dB</span>` : ""}</td></tr>`; }).join("")}</tbody></table>` : `<p class="muted">${S.planned ? "Arvutan …" : "Kavandatavad hooned on välja lülitatud."}</p>`;
      const list_ = M.nb ? M.nb.map((v, i) => [v, i]).filter((r) => r && r[0]).sort((a, b) => b[0] - a[0]) : [], over2 = list_.filter((r) => beyond(r[0], L2)).length;
      $("nnb").innerHTML = list_.length ? `<p class="muted">Üle ${L2} dB on ${over2} hoonet ${list_.length}-st.</p><table class="nt num"><tbody>${list_.slice(0, 8).map(([v, i]) => `<tr><td><button type="button" class="lnk" data-nn="${i}">${esc(N[i].address)}</button></td><td><i class="sw" style="--c:${noiseColor(v)}"></i> ${et(v)} dB${beyond(v, L2) ? ` <span class="bad">üle ${L2} dB</span>` : ""}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">Arvutan …</p>`;
    }
    $("nlevels").hidden = !calc;
    $("npar").textContent = nParity ? (!nParity.off ? `Kontroll: brauseri ja arvutuskäigu tasemed on 0,1 dB täpsusega samad kõigil ${nParity.n} võrdlusel.` : `Tähelepanu: ${nParity.off} brauseri taset ${nParity.n}-st erineb 0,1 dB täpsusega arvutuskäigust (suurim vahe ${et(nParity.worst, 2)} dB).`) : "";
  }
  function noiseOn(v) { M.on = v; if (v) { $("hint").hidden = true; view("noise"); } else nJob.dead = true; drawHeat(); drawNoise(); if (v) runNoise(); }
  function noiseReset() { nJob.dead = true; Object.assign(M, M0, { nb: null, own: null }); drawNoise(); }
  const nSet = (patch) => { Object.assign(M, patch); if (M.view === "diff" && M.state === "mitigated") M.state = "dryer"; drawNoise(); runNoise(); };
  $("noise_on").onchange = (e) => noiseOn(e.target.checked);
  chips("nview", VIEWS, M.view, (v) => nSet({ view: v }));
  chips("ntime", [["night", "Öö 23–07"], ["day", "Päev 07–23"]], M.time, (v) => nSet({ time: v }));
  chips("nstate", [["dryer", "Töötab"], ["base", "Ei tööta"], ["mitigated", "Leevendusmeetmetega"]], M.state, (v) => nSet({ state: v }));
  chips("ncat", [["II", "Elamud"], ["III", "Plaaniala"]], M.cat, (v) => nSet({ cat: v }));
  chips("nshell", [["true", "Näita"], ["false", "Peida"]], "true", (v) => nSet({ shell: v === "true" }));
  let nhT = 0; $("nh").oninput = (e) => { M.h = +e.target.value; $("nhv").textContent = `${M.h} m`; if (M.view === "calc") { nMesh.visible = nMapReady(); redraw(); } clearTimeout(nhT); nhT = setTimeout(runNoise, 160); };
  $("nnb").onclick = (e) => { const b = e.target.closest("[data-nn]"); if (b) focus(+b.dataset.nn); };
  $("nsrc").innerHTML = ND.sources.map((s) => `<tr><td><b>${esc(s.name)}</b><br><span class="muted">${esc(s.note)}</span></td><td>${s.lwa} dB</td></tr>`).join("");
  $("nmeas").innerHTML = ND.measured.map((m) => `<tr><td>${esc(m.name)}</td><td>${m.laeq_2020_08_27}</td><td>${m.laeq_2023_07_26}</td><td>${et(m.calc_with_dryer, 0)} / ${et(m.calc_without_dryer, 0)}</td></tr>`).join("");
  noisePanel();

  // ---------------------------------------------------------------- tekstid
  function credits() { $("credit").textContent = S.base === "off" ? "Andmed: Maa- ja Ruumiamet" : (S.base === "foto" ? "Ortofoto: " : "Aluskaart: ") + "Maa- ja Ruumiamet" + (tileFail ? " (pilt ei laadinud, näha on ETAK-i tänavad)" : ""); }
  const inl = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/\[([^\]]+)\]\(((?:https?:\/\/|[\w./-]+)[^)\s]*)\)/g, (_, t, u) => DATA.standalone && !/^https?:/.test(u) ? t : `<a href="${u}">${t}</a>`);
  function markdown(md) { let out = "", ul = false; for (const line of md.split(/\r?\n/)) { const l = line.trim(), h = l.match(/^(#{1,3})\s+(.*)/), li = /^[-*] /.test(l); if (ul && !li) { out += "</ul>"; ul = false; } if (!l) continue; if (h) out += `<h${h[1].length}>${inl(h[2])}</h${h[1].length}>`; else if (li) { if (!ul) { out += "<ul>"; ul = true; } out += `<li>${inl(l.slice(2))}</li>`; } else out += `<p>${inl(l)}</p>`; } return out + (ul ? "</ul>" : ""); }
  const TITLES = { "naidispaigutuse-moju": "Näidispaigutuse mõju", "juhendi-piiri-uletused": "Juhendi piir", "asukoht-voib-viia-ule-piiri": "Asukoht võib viia üle piiri", "halvim-uksikhoone-asukoht": "Halvim üksikhoone asukoht", "talvine-olukord": "Talvine olukord", "vaike-kaar-33-mahutid": "Väike kaar 33 uued mahutid", "mura-aruandes": "Müra: mida ütleb aruanne", "mura-kontroll": "Müra: kontrollarvutus", "mura-aruande-ebakolad": "Müra: küsitavused aruandes", "mura-planeeringualal": "Müra planeeringualal", "mura-naabritel": "Müra naabritel", Findings: "Järeldused", "Assumptions and limitations": "Eeldused ja piirangud" };
  const F = DATA.findings || {}; $("md").innerHTML = markdown(String(F.markdown || "").replace(/^(#{1,3}) (.+)$/gm, (_, h, t) => `${h} ${TITLES[t.trim()] || t}`).replace(/^Scope: /m, "Ulatus: ").replace(/ Run: /, " Arvutus: ").replace("Validation: **passed**", "Kontrollid: **läbitud**").replace("Validation: **warning**", "Kontrollid: **hoiatusega**").replace(/^Evidence:$/gm, "Andmed:").replace(/^Limitations?: /gm, "Piirang: ").replace("[Project, sources and definitions]", "[Projekt, allikad ja mõisted]").replace("[Validation report]", "[Kontrolliaruanne]"));
  $("caveats").textContent = DATA.warnings.map((w) => w.statement).join(" ");
  $("warns").innerHTML = DATA.warnings.map((w) => `<p class="warn-item"><b>${esc(w.id)}</b> ${esc(w.statement)} <span class="muted">${esc(w.mitigation)}</span></p>`).join("");
  $("assume").innerHTML = DATA.assumptions.map((a) => `<p class="src"><b>${esc(a.statement)}</b><br><span class="muted">${esc(a.rationale)}</span></p>`).join("");
  $("srcs").innerHTML = Object.values((META.semantics || {}).sources || {}).map((s) => `<p class="src"><b>${esc(s.dataset)}</b><br>${esc(s.provider)}, ${esc(s.version && s.version.identifier)}<br><span class="muted">${esc(s.license && s.license.name)}</span></p>`).join("");
  $("pv").textContent = "Avaldatud tulemus: " + dateText(P.canonical_date) + ", " + DATA.planned.length + " hoone näidispaigutus.";

  // ---------------------------------------------------------------- käivitus
  credits(); showFh(); evaluate(); paintGround(); resize(); view("sw"); setDate(S.date); setMinute(S.minute); frame();
  new ResizeObserver(resize).observe(host); $("load").hidden = true;
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(paintSoon);
  setTimeout(() => {                    // kahe sõltumatu arvutuse võrdlus
    const idx = new Map(N.map((n, i) => [n.etak_id, i])), by = {}; let worst = 0;
    for (const d of P.dates) by[d] = eng.evaluate(d, DATA.planned, P.floor_height, false).rows;
    for (const r of DATA.by_date) { const q = by[r.date][idx.get(r.etak_id)]; worst = Math.max(worst, Math.abs(q.before - r.before_mean_h), Math.abs(q.after - r.after_mean_h), Math.abs(q.lossMax - r.loss_max_h), Math.abs(q.over - r.points_over_limit)); }
    // avaldatud halvimad asukohad: sama koht, sama alus ja sama hoonestusala test peavad andma sama tulemuse
    let wDiff = 0, wBad = 0, wN = 0;
    for (const w of DATA.worst) {
      const j = idx.get(w.etak_id);
      for (const [x, y, rot, over] of [[w.x, w.y, w.rotation_deg, false], [w.over_x, w.over_y, w.over_rotation_deg, true]]) {
        if (x === null) continue;
        const b = { cx: x, cy: y, length: P.probe[0], width: P.probe[1], rot, floors: w.floors }; b.base = eng.baseOf(b); wN++;
        const q = eng.evaluate(P.canonical_date, [b], P.floor_height, false, j).rows[j];
        if (!eng.inZone(b, eng.zoneBuilt) || q.over !== (over ? w.over_points : w.points_over_limit)) wBad++;
        if (!over) wDiff = Math.max(wDiff, Math.abs(q.loss - w.loss_mean_h), Math.abs(q.lossMax - w.loss_max_h));
      }
    }
    const ok = worst < 0.02 && !wBad && wDiff < 0.02;
    $("parity").textContent = ok ? `Kontroll: brauseri arvutus klapib arvutuskäigu tulemusega kõigil ${DATA.by_date.length} kuupäeva võrdlusel (suurim erinevus ${et(worst, 3)} h) ja kõigil ${wN} avaldatud halvimal asukohal (suurim erinevus ${et(wDiff, 3)} h).`
      : `Tähelepanu: brauseri arvutus erineb arvutuskäigu tulemusest kuni ${et(Math.max(worst, wDiff), 2)} h${wBad ? `, ${wBad} avaldatud halvimat asukohta annab brauseris teise tulemuse` : ""}.`;
    document.documentElement.dataset.parity = worst.toFixed(4);
    document.documentElement.dataset.worstParity = `${wBad}/${wN}/${wDiff.toFixed(4)}`;
  }, 600);
  window.__insolation = { S, M, noiseOn, nSet, get noise() { return { cache: nCache, parity: nParity, status: nStatus, busy: !nJob.dead && !!nStatus }; }, eng, update, view, setDate, setMinute, selectNb, selectB, get R() { return R; }, get worst() { return worstNow; }, cam, controls };
})().catch((e) => { console.error(e); const l = document.getElementById("load"); l.hidden = false; l.textContent = "Vaate avamine ebaõnnestus: " + e.message; });
