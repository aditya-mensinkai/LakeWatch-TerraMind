import { useEffect, useRef, useState, type ReactNode } from 'react'

/**
 * Mounts its children only when the placeholder comes near the viewport, and
 * keeps them mounted afterwards.
 *
 * The story has ten visuals, several of which decode a 0.5 MB base64 mosaic and
 * paint canvases. Mounting all of them on load would blow the first-paint
 * budget; mounting them on approach keeps a stage preloaded one screen ahead.
 */
export function LazyMount({
  children, minHeight = 320, rootMargin = '600px', fallback,
}: {
  children: ReactNode
  minHeight?: number
  rootMargin?: string
  fallback?: ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [show, setShow] = useState(false)

  useEffect(() => {
    const el = ref.current
    if (!el || show) return
    if (!('IntersectionObserver' in window)) { setShow(true); return }
    const io = new IntersectionObserver((ents) => {
      if (ents.some((e) => e.isIntersecting)) { setShow(true); io.disconnect() }
    }, { rootMargin })
    io.observe(el)
    return () => io.disconnect()
  }, [show, rootMargin])

  return (
    <div ref={ref} style={show ? undefined : { minHeight }}>
      {show ? children : (fallback ?? (
        <div className="flex items-center justify-center rounded-lg border border-dashed border-white/10" style={{ minHeight }}>
          <span className="label-instrument">loading&hellip;</span>
        </div>
      ))}
    </div>
  )
}