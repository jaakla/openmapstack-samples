/* tessera-native.js — read a native 10 m TESSERA v1.1 window in the browser.
 *
 * Store: Zarr v3 on Source Cooperative (CORS *, HTTP Range), one group per UTM zone.
 * embeddings: int8 [time, 128, y, x], shards [1, 128, 4096, 4096] with a sharding_indexed
 * codec of inner chunks [1, 128, 32, 32] (blosc zstd + bitshuffle), index at the shard end:
 * 128 x 128 entries of (uint64 offset, uint64 nbytes) little-endian + crc32c (4 bytes).
 * Inner chunks are stored in Morton order, so consecutive needed chunks merge into one range.
 *
 * Output pixels are unit vectors requantised as round(127 * u) (nodata = -128 in every band),
 * the same encoding as the country-wide TESSERA cube, so the same similarity code runs on both.
 * Lazily loaded together with web/vendor/fzstd.js and web/vendor/blosc1-decode.js.
 */
(function (root) {
  "use strict";
  const DIMS = 128;
  const INNER = 32;
  const PER = 128; // inner chunks per shard edge
  const INDEX_BYTES = PER * PER * 16 + 4;
  const PIX = INNER * INNER;

  const indexCache = new Map(); // shard url -> Promise<{ off: Float64Array, nb: Float64Array } | null>

  async function shardIndex(url) {
    if (!indexCache.has(url)) {
      indexCache.set(
        url,
        (async () => {
          // HEAD (a simple CORS request) gives the size; then an explicit byte range for the index
          const head = await fetch(url, { method: "HEAD" });
          if (head.status === 404 || head.status === 403) return null;
          if (!head.ok) throw new Error(`HEAD ${head.status} for shard`);
          const size = Number(head.headers.get("Content-Length"));
          if (!Number.isFinite(size) || size < INDEX_BYTES) throw new Error("shard size unknown");
          const resp = await fetch(url, { headers: { Range: `bytes=${size - INDEX_BYTES}-${size - 1}` } });
          if (resp.status !== 206) throw new Error(`shard index HTTP ${resp.status}`);
          const buf = new Uint8Array(await resp.arrayBuffer());
          if (buf.length !== INDEX_BYTES) throw new Error(`short shard index (${buf.length})`);
          const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
          const n = PER * PER;
          const off = new Float64Array(n);
          const nb = new Float64Array(n);
          const dataEnd = size - INDEX_BYTES;
          for (let k = 0; k < n; k++) {
            const lo = dv.getUint32(k * 16, true);
            const hi = dv.getUint32(k * 16 + 4, true);
            if (lo === 0xffffffff && hi === 0xffffffff) {
              off[k] = -1;
              continue;
            }
            off[k] = hi * 4294967296 + lo;
            nb[k] = dv.getUint32(k * 16 + 12, true) * 4294967296 + dv.getUint32(k * 16 + 8, true);
            if (off[k] + nb[k] > dataEnd) throw new Error("shard index points past the data");
          }
          return { off, nb, size };
        })().catch((err) => {
          indexCache.delete(url);
          throw err;
        })
      );
    }
    return indexCache.get(url);
  }

  async function runPool(tasks, concurrency) {
    let next = 0;
    const worker = async () => {
      while (next < tasks.length) {
        const i = next++;
        await tasks[i]();
      }
    };
    await Promise.all(Array.from({ length: Math.min(concurrency, tasks.length) }, worker));
  }

  // Requantise one decoded inner chunk (128, 32, 32) into the HWC window
  function placeChunk(i8, out, width, rowOff, colOff) {
    for (let py = 0; py < INNER; py++) {
      for (let px = 0; px < INNER; px++) {
        const pix = py * INNER + px;
        let ss = 0;
        for (let b = 0; b < DIMS; b++) {
          const v = i8[b * PIX + pix];
          ss += v * v;
        }
        const base = ((rowOff + py) * width + colOff + px) * DIMS;
        if (ss === 0) continue; // all-zero vector = nodata (window is pre-filled with -128)
        const s = 127 / Math.sqrt(ss);
        for (let b = 0; b < DIMS; b++) {
          let q = Math.round(i8[b * PIX + pix] * s);
          if (q > 127) q = 127;
          else if (q < -127) q = -127;
          out[base + b] = q;
        }
      }
    }
  }

  /**
   * opts: { storeUrl, group, transform: [10,0,x0,0,-10,y0], timeIndex, centerX, centerY,
   *         viewport: {xmin,xmax,ymin,ymax} (UTM), maxChunks, concurrency, onProgress }
   * Returns { x0, y0 (top-left UTM), pixel, width, height, data: Int8Array HWC, stats }.
   */
  async function fetchWindow(opts) {
    const Blosc1 = root.Blosc1;
    if (!Blosc1) throw new Error("blosc1-decode.js is not loaded");
    const [a, , x0, , e, y0] = opts.transform;
    if (a !== 10 || e !== -10) throw new Error("unexpected TESSERA transform");
    const cs = INNER * a; // 320 m per inner chunk
    const maxChunks = Math.max(1, opts.maxChunks | 0);
    const jc = Math.floor((opts.centerX - x0) / cs);
    const ic = Math.floor((y0 - opts.centerY) / cs);
    const half = Math.floor(maxChunks / 2);
    let j0 = jc - half;
    let i0 = ic - half;
    let j1 = j0 + maxChunks - 1;
    let i1 = i0 + maxChunks - 1;
    const vp = opts.viewport;
    if (vp) {
      j0 = Math.max(j0, Math.floor((vp.xmin - x0) / cs));
      j1 = Math.min(j1, Math.floor((vp.xmax - x0) / cs));
      i0 = Math.max(i0, Math.floor((y0 - vp.ymax) / cs));
      i1 = Math.min(i1, Math.floor((y0 - vp.ymin) / cs));
    }
    if (j1 < j0 || i1 < i0) throw new Error("empty window");
    const nJ = j1 - j0 + 1;
    const nI = i1 - i0 + 1;
    const width = nJ * INNER;
    const height = nI * INNER;
    const progress = opts.onProgress || (() => {});

    // 1. shard indexes
    const chunks = [];
    const shardUrls = new Map();
    for (let I = i0; I <= i1; I++) {
      for (let J = j0; J <= j1; J++) {
        const sy = Math.floor(I / PER);
        const sx = Math.floor(J / PER);
        const url = `${opts.storeUrl}/${opts.group}/embeddings/c/${opts.timeIndex}/0/${sy}/${sx}`;
        shardUrls.set(url, true);
        chunks.push({ I, J, url, k: (I - sy * PER) * PER + (J - sx * PER) });
      }
    }
    progress({ phase: "index", shards: shardUrls.size, bytes: shardUrls.size * INDEX_BYTES });
    const indexes = new Map();
    await Promise.all(
      Array.from(shardUrls.keys()).map(async (url) => {
        indexes.set(url, await shardIndex(url));
      })
    );

    // 2. byte ranges: needed chunks sorted by offset, consecutive ones merged
    let empty = 0;
    const present = [];
    for (const c of chunks) {
      const idx = indexes.get(c.url);
      if (!idx || idx.off[c.k] < 0) {
        empty++;
        continue;
      }
      present.push({ ...c, off: idx.off[c.k], nb: idx.nb[c.k] });
    }
    present.sort((p, q) => (p.url < q.url ? -1 : p.url > q.url ? 1 : p.off - q.off));
    const ranges = [];
    for (const c of present) {
      const last = ranges[ranges.length - 1];
      if (last && last.url === c.url && c.off === last.end) {
        last.end = c.off + c.nb;
        last.items.push(c);
      } else ranges.push({ url: c.url, start: c.off, end: c.off + c.nb, items: [c] });
    }
    const bytesTotal = present.reduce((s, c) => s + c.nb, 0);

    // 3. fetch + decode
    const out = new Int8Array(width * height * DIMS);
    out.fill(-128);
    let bytesDone = 0;
    let requestsDone = 0;
    progress({ phase: "data", chunks: present.length, bytesDone, bytesTotal, requestsDone, requests: ranges.length });
    await runPool(
      ranges.map((r) => async () => {
        const resp = await fetch(r.url, { headers: { Range: `bytes=${r.start}-${r.end - 1}` } });
        if (resp.status !== 206) throw new Error(`chunk range HTTP ${resp.status}`);
        const buf = new Uint8Array(await resp.arrayBuffer());
        if (buf.length !== r.end - r.start) throw new Error("short chunk range");
        for (const c of r.items) {
          const raw = buf.subarray(c.off - r.start, c.off - r.start + c.nb);
          const dec = Blosc1.decompress(raw);
          if (dec.length !== DIMS * PIX) throw new Error(`inner chunk decoded to ${dec.length} bytes`);
          placeChunk(new Int8Array(dec.buffer, dec.byteOffset, dec.length), out, width, (c.I - i0) * INNER, (c.J - j0) * INNER);
        }
        bytesDone += buf.length;
        requestsDone++;
        progress({ phase: "data", chunks: present.length, bytesDone, bytesTotal, requestsDone, requests: ranges.length });
      }),
      opts.concurrency || 6
    );

    return {
      x0: x0 + j0 * cs,
      y0: y0 - i0 * cs,
      pixel: a,
      width,
      height,
      data: out,
      stats: {
        chunks: present.length,
        emptyChunks: empty,
        bytes: bytesTotal,
        indexBytes: shardUrls.size * INDEX_BYTES,
        requests: ranges.length,
        shards: shardUrls.size,
      },
    };
  }

  root.TesseraNative = { fetchWindow, _placeChunk: placeChunk };
})(typeof self !== "undefined" ? self : this);
