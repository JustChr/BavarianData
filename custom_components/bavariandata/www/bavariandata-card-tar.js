/*
 * BavarianData Card: a tar of frames.
 *
 * One part of the card class. bavariandata-card.js loads it from beside itself
 * (see CARD_PARTS there) and mixes it into BavarianDataCard.
 *
 * The integration serves each 360° spin (plain, lights on, night) as one ustar
 * tar of encoded frames, `NN.avif` (or .webp/.png). One file keeps one signed
 * URL per spin, which the browser caches; a tar because it needs no index of
 * its own and `tar tvf` reads it. The whole spin is about 2 MB, so it is read
 * once it is all in; the spin part decides what to do with the frames.
 */

const TAR_FRAME = /^(\d{2})\.(avif|webp|png)$/;
const TAR_TYPES = { avif: "image/avif", webp: "image/webp", png: "image/png" };
// The ustar layout: 512-byte blocks, each member a header block followed by
// its data, padded to whole blocks. The header fields read here: the name,
// the size (octal text) and the type flag ("0", or NUL in old tars, is a file).
const TAR_BLOCK = 512;
const TAR_NAME_AT = 0;
const TAR_NAME_LEN = 100;
const TAR_SIZE_AT = 124;
const TAR_SIZE_LEN = 12;
const TAR_TYPE_AT = 156;
const TAR_TYPE_FILE = 0x30; // "0"
const TAR_TYPE_OLD_FILE = 0;

export default (Base) => class TarPart extends Base {
  /** Download the tar at `url` and return its frames: a Blob per frame index
   * below `frames`, missing ones left empty. Entries that aren't a frame (another
   * name, a link, a directory) are skipped; a header it can't read ends the
   * tar, keeping what came before it. Rejects when the download fails. */
  async _tarFrames(url, frames) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const b = new Uint8Array(await res.arrayBuffer());
    const text = (at, len) => {
      let s = "";
      for (let i = at; i < at + len && b[i]; i++) s += String.fromCharCode(b[i]);
      return s;
    };
    const out = new Array(frames).fill(null);
    // An empty name ends the tar (its end is two blocks of zeros).
    for (let o = 0; o + TAR_BLOCK <= b.length && b[o + TAR_NAME_AT] !== 0; ) {
      const sizeText = text(o + TAR_SIZE_AT, TAR_SIZE_LEN).trim();
      const size = /^[0-7]+$/.test(sizeText) ? parseInt(sizeText, 8) : -1;
      const data = o + TAR_BLOCK;
      if (size < 0 || data + size > b.length) break;
      const m = TAR_FRAME.exec(text(o + TAR_NAME_AT, TAR_NAME_LEN));
      const kind = b[o + TAR_TYPE_AT];
      if (m && Number(m[1]) < frames && (kind === TAR_TYPE_FILE || kind === TAR_TYPE_OLD_FILE)) {
        out[Number(m[1])] = new Blob([b.subarray(data, data + size)], { type: TAR_TYPES[m[2]] });
      }
      o = data + Math.ceil(size / TAR_BLOCK) * TAR_BLOCK;
    }
    return out;
  }
};
