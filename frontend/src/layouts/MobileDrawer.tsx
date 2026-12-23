import { useEffect, useRef, type KeyboardEvent, type ReactNode, type RefObject } from 'react'
import { CloseIcon } from '../components/icons'

const FOCUSABLE = 'a[href], button:not([disabled]), select:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])'

interface MobileDrawerProps {
  onClose: () => void
  /** Focus goes back here on close. The opener cannot be read from document.activeElement: the page behind goes inert first, which blurs it. */
  returnFocusTo: RefObject<HTMLElement | null>
  children: ReactNode
}

/**
 * Modal navigation drawer for narrow screens: focus moves in on open, Tab is trapped,
 * Escape closes, and focus returns to the menu button. The page behind is `inert`
 * (set by the shell) while this is mounted.
 */
export function MobileDrawer({ onClose, returnFocusTo, children }: MobileDrawerProps) {
  const dialog = useRef<HTMLDivElement>(null)
  const closeButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const opener = returnFocusTo.current
    closeButton.current?.focus()
    return () => opener?.focus()
  }, [returnFocusTo])

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.stopPropagation()
      onClose()
      return
    }
    if (event.key !== 'Tab' || !dialog.current) return
    const items = Array.from(dialog.current.querySelectorAll<HTMLElement>(FOCUSABLE))
    const first = items[0]
    const last = items[items.length - 1]
    if (!first || !last) return
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }

  return (
    <div className="fixed inset-0 z-40 md:hidden" onKeyDown={onKeyDown}>
      <div className="absolute inset-0 bg-ink-900/60" aria-hidden="true" onClick={onClose} />
      <div
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-label="Main navigation"
        className="on-dark drawer absolute inset-y-0 left-0 flex w-[min(20rem,88vw)] flex-col overflow-y-auto bg-ink-900 text-rail-text shadow-xl"
      >
        <div className="flex items-center justify-between px-3 py-2">
          <p className="text-base font-semibold text-white">Nsimbe One</p>
          <button
            ref={closeButton}
            type="button"
            onClick={onClose}
            className="btn border-transparent text-rail-text hover:bg-white/10"
          >
            <CloseIcon />
            Close menu
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}
