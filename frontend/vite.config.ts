import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { viteSingleFile } from 'vite-plugin-singlefile'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, sep } from 'node:path'

/**
 * In the single-file build, inline every exported JSON file into the bundle as
 * `virtual:inline-data`. This is what makes the zip-on-a-USB case work when the
 * page is opened with file://, where browsers refuse to fetch sibling files.
 *
 * Only .json is inlined. The imagery is ~34 MB of WebP and stays external; the
 * UI detects that it cannot reach it and says so instead of showing blanks.
 */
function inlineDataPlugin(enabled: boolean): Plugin {
  const VIRTUAL = 'virtual:inline-data'
  const RESOLVED = '\0' + VIRTUAL
  const root = join(import.meta.dirname, 'public', 'data')

  const walk = (dir: string, out: string[] = []): string[] => {
    for (const name of readdirSync(dir)) {
      const p = join(dir, name)
      if (statSync(p).isDirectory()) walk(p, out)
      else if (name.endsWith('.json')) out.push(p)
    }
    return out
  }

  return {
    name: 'lakewatch:inline-data',
    resolveId: (id) => (id === VIRTUAL ? RESOLVED : null),
    load(id) {
      if (id !== RESOLVED) return null
      // in a normal build the module exists but carries nothing, so the loader
      // falls back to fetch(); only the single-file build embeds the JSON
      if (!enabled) return 'export default null;'
      const map: Record<string, unknown> = {}
      for (const file of walk(root)) {
        const key = relative(root, file).split(sep).join('/')
        map[key] = JSON.parse(readFileSync(file, 'utf8'))
      }
      return `export default ${JSON.stringify(map)};`
    },
  }
}

/**
 * Two build targets:
 *
 *   vite build               normal static build -> dist/  (serve with any static server)
 *   vite build --mode single one self-contained index.html -> dist-single/
 *                            (for the zip-on-a-USB run with no server at all)
 *
 * base: './' so both work when opened from a folder whose path is not the web root.
 *
 * NO network is configured here on purpose. There is no proxy, no CDN, no
 * external asset host: everything the app needs is either bundled or under
 * public/data/. The Playwright no-network test asserts this holds at runtime.
 */
export default defineConfig(({ mode }) => ({
  base: './',
  plugins: [
    react(),
    tailwindcss(),
    inlineDataPlugin(mode === 'single'),
    ...(mode === 'single' ? [viteSingleFile()] : []),
  ],
  build: {
    outDir: mode === 'single' ? 'dist-single' : 'dist',
    emptyOutDir: true,
    // imagery and data are static files under public/; do not inline them
    assetsInlineLimit: mode === 'single' ? 100_000_000 : 4096,
    chunkSizeWarningLimit: 1500,
    rollupOptions: {
      output: {
        // The single-file target sets codeSplitting: false, and rollup rejects
        // manualChunks in that case -- so the split is only declared for the
        // normal build.
        ...(mode === 'single'
          ? {}
          : {
              // split the heavy, independently-cacheable libraries so the first
              // paint does not wait for three.js or maplibre
              manualChunks(id: string) {
                if (!id.includes('node_modules')) return undefined
                if (/node_modules[\\/](react|react-dom|scheduler)[\\/]/.test(id)) return 'react'
                if (id.includes('framer-motion') || id.includes('motion-dom') || id.includes('motion-utils')) return 'motion'
                if (/node_modules[\\/]d3/.test(id)) return 'd3'
                // maplibre is deliberately NOT forced into a named chunk: it
                // resolves its worker relative to its own module URL, and
                // splitting it breaks that resolution. Vite still emits it as a
                // lazy chunk of its own.
                if (/node_modules[\\/]three[\\/]/.test(id)) return 'three'
                return undefined
              },
            }),
      },
    },
  },
  // MapLibre ships its worker as an ES module; without this Vite emits an
  // IIFE worker and MapLibre fails with "Worker failed to load".
  worker: { format: 'es' },
  server: { port: 5173, strictPort: true },
  preview: { port: 4173, strictPort: true },
}))
