/**
 * Minimal ambient declarations for the two d3 submodules this app imports.
 *
 * The published @types/d3 available at install time was a v3-era package that
 * does not cover the modern submodules, and the brief allows d3 for scales and
 * shapes only. Declaring exactly the surface used keeps the type boundary tight
 * and avoids dragging a stale typings package into the build.
 */
declare module 'd3-scale' {
  export interface LinearScale {
    (value: number): number
    domain(): number[]
    domain(values: number[]): this
    range(): number[]
    range(values: number[]): this
    invert(value: number): number
  }
  export function scaleLinear(): LinearScale
}

declare module 'd3-shape' {
  export interface LineGenerator<D> {
    (data: D[]): string | null
    x(fn: (d: D) => number): this
    y(fn: (d: D) => number): this
    defined(fn: (d: D) => boolean): this
  }
  export function line<D = [number, number]>(): LineGenerator<D>
}