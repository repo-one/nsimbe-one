import type { ReactNode } from 'react'
import { usePageTitle } from '../hooks/usePageTitle'

/** The one h1 of a page; also sets the document title. */
export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  usePageTitle(title)
  return (
    <div className="mb-4">
      <h1>{title}</h1>
      {children ? <div className="meta mt-1 max-w-[65ch]">{children}</div> : null}
    </div>
  )
}
