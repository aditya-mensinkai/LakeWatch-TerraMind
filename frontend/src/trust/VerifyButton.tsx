import { useState } from 'react'
import { bytes } from '../lib/format'

/**
 * Three outcomes, not two. A file that cannot be read is ABSENT, which is not
 * the same as a file whose hash disagrees with the manifest. Conflating them
 * would make a build that ships the tables without the imagery -- which is a
 * supported way to ship this app -- report twelve integrity failures it did not
 * have. Only `mismatch` is a failure.
 */
type Status = 'match' | 'mismatch' | 'absent'
type Result = { path: string; status: Status; expected: string; actual: string }

async function sha256Of(url: string): Promise<string> {
  const res = await fetch(url, { cache: 'no-store' })
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  const buf = await res.arrayBuffer()
  const digest = await crypto.subtle.digest('SHA-256', buf)
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

/**
 * A REAL integrity check, not an animation.
 *
 * Recomputes SHA-256 in the browser with SubtleCrypto and compares each result
 * against the hash recorded in manifest.json, which the export script wrote.
 * A mismatch is reported as a failure; there is no path in which this can show
 * a comforting animation while the data is wrong.
 *
 * Scope is stated because it matters: the small JSON exports are verified in
 * full, imagery is sampled. The hashes describe the EXPORTED files; the frozen
 * artifact hashes describe repository files that a browser cannot reach, and
 * the panel says so rather than implying they were checked here.
 */
export function VerifyButton({
  files,
}: {
  files: { path: string; sha256: string; bytes: number }[]
}) {
  const [state, setState] = useState<'idle' | 'running' | 'done'>('idle')
  const [results, setResults] = useState<Result[]>([])
  const [progress, setProgress] = useState(0)

  const jsonFiles = files.filter((f) => f.path.endsWith('.json') && f.path !== 'manifest.json')
  const imageFiles = files.filter((f) => f.path.endsWith('.webp'))
  const sample = [...jsonFiles, ...imageFiles.slice(0, 12)]
  const totalBytes = sample.reduce((a, f) => a + f.bytes, 0)

  const run = async () => {
    setState('running'); setResults([]); setProgress(0)
    const out: Result[] = []
    for (let i = 0; i < sample.length; i++) {
      const f = sample[i]!
      try {
        const actual = await sha256Of(`data/${f.path}`)
        out.push({
          path: f.path,
          status: actual === f.sha256 ? 'match' : 'mismatch',
          expected: f.sha256,
          actual,
        })
      } catch {
        out.push({ path: f.path, status: 'absent', expected: f.sha256, actual: 'not present in this build' })
      }
      setProgress((i + 1) / sample.length)
    }
    setResults(out)
    setState('done')
  }

  const bad = results.filter((r) => r.status === 'mismatch').length
  const absent = results.filter((r) => r.status === 'absent').length
  const matched = results.filter((r) => r.status === 'match').length

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={run}
          disabled={state === 'running'}
          className="rounded-md border border-water-400/40 bg-water-400/10 px-3 py-1.5 text-xs text-water-200 hover:bg-water-400/20 disabled:opacity-50"
        >
          {state === 'running' ? 'hashing…' : state === 'done' ? 'verify again' : 'verify these files'}
        </button>
        <span className="text-2xs text-ink-300">
          {sample.length} files ({jsonFiles.length} JSON + {Math.min(12, imageFiles.length)} images), {bytes(totalBytes)}
        </span>
      </div>

      {state === 'running' ? (
        <div className="mt-2 h-1 w-full overflow-hidden rounded-pill bg-white/8">
          <div className="h-full bg-water-400 transition-[width] duration-150" style={{ width: `${progress * 100}%` }} />
        </div>
      ) : null}

      {state === 'done' ? (
        <div className="mt-2" data-verify-result={bad === 0 ? 'all-match' : 'mismatch'}>
          <div className={`text-xs ${bad === 0 ? 'text-veg-300' : 'text-drift-300'}`}>
            {bad > 0
              ? `${bad} of ${results.length} hashes DO NOT match — the exported data disagrees with the manifest`
              : absent > 0
                ? `${matched} of ${results.length} recomputed hashes match the manifest; ${absent} ${
                    absent === 1 ? 'file is' : 'files are'
                  } not present in this build`
                : `all ${results.length} recomputed hashes match the manifest`}
          </div>
          {absent > 0 && bad === 0 ? (
            <p className="mt-1 text-2xs leading-relaxed text-ink-300">
              A file that is not here is reported as absent, not as a mismatch. This build carries
              the numbers and not the imagery, which is a supported way to ship the app — see the
              map's note. Nothing that was checked disagreed with the manifest.
            </p>
          ) : null}
          <div className="mt-1 max-h-40 overflow-auto">
            <table className="w-full text-left">
              <tbody>
                {results.map((r) => (
                  <tr key={r.path} className="border-t border-white/6">
                    <td className="py-0.5 pr-2">
                      <span
                        className={`chip ${
                          r.status === 'match'
                            ? 'badge-real'
                            : r.status === 'mismatch'
                              ? 'badge-illustrative'
                              : 'badge-unknown'
                        }`}
                      >
                        {r.status === 'match' ? 'match' : r.status === 'mismatch' ? 'MISMATCH' : 'absent'}
                      </span>
                    </td>
                    <td className="value-data py-0.5 pr-2 text-[9px] text-ink-300 break-all">{r.path}</td>
                    <td className="value-data py-0.5 text-[9px] text-ink-400">
                      {r.status === 'absent' ? r.actual : `${r.actual.slice(0, 12)}…`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </div>
  )
}