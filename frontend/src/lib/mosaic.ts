/**
 * Decoding of the PCA mosaic.
 *
 * The export stores it base64-encoded because a JSON array of 437,472 integers
 * would be roughly six times larger. The shape is documented in the file itself
 * (embedding_viz.json: mosaic.encoding) and restated here so a reader of this
 * code does not have to go looking.
 *
 *   shape:   [n_dates][588][3]  uint8, row-major
 *   588   = 3 chips x 196 tokens, in CHIP_ORDER
 *   value = PCA component 1..3 mapped to R,G,B at the 1st/99th percentiles
 */
export function decodeMosaic(b64: string): Uint8Array {
  const bin = atob(b64)
  const out = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out
}

/** Compact int arrays (drift_u16, mndwi_i16, ndvi_i16) arrive as plain arrays. */
export function readScaled(arr: number[], index: number, scale = 10000, sentinel?: number): number | null {
  const v = arr[index]
  if (v === undefined) return null
  if (sentinel !== undefined && v === sentinel) return null
  if (sentinel === undefined && (v === 65535 || v === -32768)) return null
  return v / scale
}
