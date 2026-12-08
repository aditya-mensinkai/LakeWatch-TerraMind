import { createContext, useContext, useMemo, type ReactNode } from 'react'
import type { z } from 'zod'
import type { Provenance } from './schemas'

type ProvenanceData = z.infer<typeof Provenance>

/**
 * Provenance resolution.
 *
 * Every metric the UI prints must be traceable to a file and a field. The
 * registry here is loaded from provenance.json, which the export script writes
 * from the real artifacts. A metric key that is not in the registry renders a
 * visible "no provenance" marker -- it does not silently render without a chip.
 *
 * Each rendered chip carries data-provenance="<file>#<field>", which the
 * lineage test in tests/lineage.spec.ts walks to prove the claim.
 */
export type ProvEntry = { file: string; field: string; source_artifact: string }

const Ctx = createContext<{ map: Map<string, ProvEntry> }>({ map: new Map() })

export function ProvenanceProvider({
  data, children,
}: {
  data: { status: 'ok'; data: ProvenanceData } | { status: 'loading' } | { status: 'error'; message: string }
  children: ReactNode
}) {
  const map = useMemo(() => {
    const m = new Map<string, ProvEntry>()
    if (data.status === 'ok') {
      for (const f of data.data.fields) {
        m.set(f.ui, { file: f.file, field: f.field, source_artifact: f.source_artifact })
      }
    }
    return m
  }, [data])
  return <Ctx.Provider value={{ map }}>{children}</Ctx.Provider>
}

export function useProvenance(key: string): ProvEntry | null {
  const { map } = useContext(Ctx)
  return map.get(key) ?? null
}

/** All keys, for the lineage test to enumerate. */
export function useProvenanceKeys(): string[] {
  const { map } = useContext(Ctx)
  return [...map.keys()]
}
