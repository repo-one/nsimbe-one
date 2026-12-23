import { useCallback, useMemo, useRef, type ReactNode } from 'react'
import { AnnouncerContext } from '../hooks/useAnnouncer'

/** Owns the single polite live region; messages are written straight to the DOM node. */
export function AnnouncerProvider({ children }: { children: ReactNode }) {
  const region = useRef<HTMLDivElement>(null)
  const announce = useCallback((message: string) => {
    if (region.current) region.current.textContent = message
  }, [])
  const value = useMemo(() => ({ announce }), [announce])
  return (
    <AnnouncerContext value={value}>
      {children}
      <div ref={region} role="status" aria-live="polite" aria-atomic="true" className="sr-only" data-testid="live-region" />
    </AnnouncerContext>
  )
}
