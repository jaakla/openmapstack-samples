/* blosc1-decode.js v1.0.0 — minimal Blosc1 (format version 2) decoder for zstd + bitshuffle/shuffle frames.
 * Written for the openmapstack-samples Estonia embeddings browser (MIT, see LICENSE.txt).
 * Implements the public Blosc1 chunk layout (16-byte header, block-start table, per-split
 * int32-length-prefixed streams) and the bitshuffle bit-transpose; the zstd streams are
 * decompressed by the vendored fzstd (window.fzstd / require("./fzstd.js")).
 * Scope: what the TESSERA v1.1 Zarr store uses (cname zstd, bitshuffle, typesize 1) plus
 * byte shuffle and memcpy'ed chunks; other compressors throw.
 */
(function (root, factory) {
  if (typeof module !== "undefined" && typeof exports === "object") module.exports = factory(require("./fzstd.js"));
  else root.Blosc1 = factory(root.fzstd);
})(typeof self !== "undefined" ? self : this, function (fzstd) {
  "use strict";

  const FLAG_SHUFFLE = 0x01;
  const FLAG_MEMCPYED = 0x02;
  const FLAG_BITSHUFFLE = 0x04;
  const FLAG_DONT_SPLIT = 0x10;
  const ZSTD_FORMAT = 4;

  // SPREAD_LO[v] / SPREAD_HI[v]: the 8 bits of v spread to the low bit of 8 bytes (little-endian words)
  const SPREAD_LO = new Uint32Array(256);
  const SPREAD_HI = new Uint32Array(256);
  for (let v = 0; v < 256; v++) {
    let lo = 0;
    let hi = 0;
    for (let j = 0; j < 4; j++) {
      if (v & (1 << j)) lo |= 1 << (8 * j);
      if (v & (1 << (j + 4))) hi |= 1 << (8 * j);
    }
    SPREAD_LO[v] = lo;
    SPREAD_HI[v] = hi;
  }

  // Inverse bitshuffle for typesize 1: src holds 8 bit-planes of n/8 bytes; plane k, byte m, bit j
  // is bit k of element 8m + j. dst must be zeroed and dstOff 4-byte aligned.
  function bitunshuffle1(src, n, dst, dstOff) {
    const nb = n >> 3;
    const dst32 = new Uint32Array(dst.buffer, dst.byteOffset + dstOff, n >> 2);
    for (let k = 0; k < 8; k++) {
      const plane = k * nb;
      for (let m = 0; m < nb; m++) {
        const v = src[plane + m];
        if (v === 0) continue;
        const w = m << 1;
        dst32[w] |= SPREAD_LO[v] << k;
        dst32[w + 1] |= SPREAD_HI[v] << k;
      }
    }
    // leftover elements (n not a multiple of 8) are stored unshuffled
    for (let i = n - (n % 8); i < n; i++) dst[dstOff + i] = src[i];
  }

  function byteunshuffle(src, n, typesize, dst, dstOff) {
    const neles = Math.floor(n / typesize);
    for (let j = 0; j < typesize; j++) {
      for (let i = 0; i < neles; i++) dst[dstOff + i * typesize + j] = src[j * neles + i];
    }
    for (let i = neles * typesize; i < n; i++) dst[dstOff + i] = src[i];
  }

  function decompress(src) {
    if (!(src instanceof Uint8Array)) src = new Uint8Array(src);
    const dv = new DataView(src.buffer, src.byteOffset, src.byteLength);
    const flags = src[2];
    const typesize = src[3];
    const nbytes = dv.getUint32(4, true);
    const blocksize = dv.getUint32(8, true);
    const cbytes = dv.getUint32(12, true);
    if (cbytes > src.length) throw new Error(`blosc: truncated chunk (${src.length} < ${cbytes})`);
    const out = new Uint8Array(nbytes);
    if (flags & FLAG_MEMCPYED) {
      out.set(src.subarray(16, 16 + nbytes));
      return out;
    }
    const format = (flags & 0xe0) >> 5;
    if (format !== ZSTD_FORMAT) throw new Error(`blosc: compressor format ${format} not supported (zstd only)`);
    if (!fzstd) throw new Error("blosc: fzstd is not loaded");
    const bitshuffle = (flags & FLAG_BITSHUFFLE) !== 0;
    const shuffle = (flags & FLAG_SHUFFLE) !== 0 && !bitshuffle;
    if (bitshuffle && typesize !== 1) throw new Error(`blosc: bitshuffle with typesize ${typesize} not supported`);
    const nblocks = Math.ceil(nbytes / blocksize);
    const tmp = new Uint8Array(blocksize);
    for (let b = 0; b < nblocks; b++) {
      const bsize = b === nblocks - 1 && nbytes % blocksize ? nbytes % blocksize : blocksize;
      const nsplits = flags & FLAG_DONT_SPLIT || bsize !== blocksize ? 1 : typesize;
      const neblock = Math.floor(bsize / nsplits);
      let p = dv.getInt32(16 + 4 * b, true);
      tmp.fill(0);
      for (let s = 0; s < nsplits; s++) {
        const csize = dv.getInt32(p, true);
        p += 4;
        if (csize === neblock) tmp.set(src.subarray(p, p + csize), s * neblock);
        else if (csize > 0) {
          const dec = fzstd.decompress(src.subarray(p, p + csize));
          if (dec.length !== neblock) throw new Error(`blosc: stream decoded to ${dec.length}, expected ${neblock}`);
          tmp.set(dec, s * neblock);
        }
        p += csize;
      }
      const dstOff = b * blocksize;
      if (bitshuffle) bitunshuffle1(tmp, bsize, out, dstOff);
      else if (shuffle) byteunshuffle(tmp, bsize, typesize, out, dstOff);
      else out.set(tmp.subarray(0, bsize), dstOff);
    }
    return out;
  }

  return { decompress, version: "1.0.0" };
});
