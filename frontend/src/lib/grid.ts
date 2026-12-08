/**
 * The fixed grid, in envelope pixels.
 *
 * Pipeline constants, all verified against the frozen artifacts:
 *   - a chip is 224 px = 2240 m at 10 m
 *   - a token is 16 px = 160 m, so a chip is 14 x 14 tokens
 *   - Bellandur's three chips tile a 2x2 grid with the TOP-RIGHT cell absent,
 *     giving a 448 x 448 envelope
 *
 * The absent cell matters: it is why the upper-right quadrant of every exported
 * image is transparent, and the UI says so rather than looking broken.
 */
export const ENVELOPE_PX = 448
export const CHIP_PX = 224
export const TOKEN_PX = 16
export const TOKENS_PER_SIDE = 14

/** chip id -> top-left corner of the chip inside the envelope */
export const CHIP_ORIGIN: Record<string, { x: number; y: number }> = {
  BEL_000_000: { x: 0, y: 0 },
  BEL_001_000: { x: 0, y: 224 },
  BEL_001_001: { x: 224, y: 224 },
}

/** Draw order must match the export's mosaic token_order. */
export const CHIP_ORDER = ['BEL_000_000', 'BEL_001_000', 'BEL_001_001'] as const

/** Which cell of the 2x2 chip grid is empty. */
export const ABSENT_CELL = { x: 224, y: 0, w: 224, h: 224 }

/** The chip that holds all 22 scoring tokens. */
export const SCORING_CHIP = 'BEL_001_001'

export function tokenRect(chipId: string, tokRow: number, tokCol: number) {
  const o = CHIP_ORIGIN[chipId]
  if (!o) return null
  return {
    x: o.x + tokCol * TOKEN_PX,
    y: o.y + tokRow * TOKEN_PX,
    w: TOKEN_PX,
    h: TOKEN_PX,
  }
}

/** Index of a token inside the 588-token mosaic (chip-major, then row-major). */
export function mosaicIndex(chipId: string, tokRow: number, tokCol: number): number | null {
  const ci = CHIP_ORDER.indexOf(chipId as (typeof CHIP_ORDER)[number])
  if (ci < 0) return null
  return ci * 196 + tokRow * TOKENS_PER_SIDE + tokCol
}

/** width/height of the envelope in metres, derived from the pixel size */
export function envelopeMetres(pixelMetres = 10): number {
  return ENVELOPE_PX * pixelMetres
}
