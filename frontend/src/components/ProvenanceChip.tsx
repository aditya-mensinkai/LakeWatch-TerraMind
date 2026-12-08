import { useId, useState } from 'react'
import { useProvenance } from '../data/provenance'

/**
 * A small chip that names where a number came from.
 *
 * Hovering or focusing it reveals the exported file, the field inside it, and
 * the repository artifact the export was derived from. If the metric key is not
 * in the registry, the chip says so in the warning colour instead of vanishing:
 * an unlabelled number is a defect the demo should show, not hide.
 */
export function ProvenanceChip({
  metric, label = 'source',
}: {
  metric: string
  label?: string
}) {
  const prov = useProvenance(metric)
  const [open, setOpen] = useState(false)
  const id = useId()

  if (!prov) {
    return (
      <span
        className="chip badge-unknown"
        data-provenance="MISSING"
        data-metric={metric}
        title={`no provenance registered for "${metric}"`}
      >
        no provenance
      </span>
    )
  }

  return (
    <span className="relative inline-flex">
      <button
        type="button"
        className="chip hover:border-water-400/60 hover:text-water-200"
        aria-describedby={open ? id : undefined}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        data-provenance={`${prov.file}#${prov.field}`}
        data-metric={metric}
      >
        {label}
      </button>
      {open ? (
        <span
          role="tooltip"
          id={id}
          className="panel panel-solid absolute bottom-full left-0 z-50 mb-2 w-72 p-3 text-left"
        >
          <span className="label-instrument block">exported file</span>
          <span className="value-data mt-0.5 block break-all text-xs text-water-200">
            {prov.file}
          </span>
          <span className="label-instrument mt-2 block">field</span>
          <span className="value-data mt-0.5 block break-all text-xs text-ink-100">
            {prov.field}
          </span>
          <span className="label-instrument mt-2 block">derived from</span>
          <span className="mt-0.5 block break-all text-xs text-ink-200">
            {prov.source_artifact}
          </span>
        </span>
      ) : null}
    </span>
  )
}
