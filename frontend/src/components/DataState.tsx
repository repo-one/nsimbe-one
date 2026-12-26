import type { ReactNode } from 'react'
import type { Resource } from '../hooks/useResource'
import { AlertIcon, ShieldIcon } from './icons'

/** Skeleton of the final shape so the layout does not jump when data arrives. */
export function LoadingState({ label, rows = 5 }: { label: string; rows?: number }) {
  return (
    <div role="status" className="panel p-4" aria-busy="true">
      <p className="meta mb-3">Loading {label}</p>
      <div aria-hidden="true" className="space-y-2">
        {Array.from({ length: rows }, (_, index) => (
          <div key={index} className="skeleton h-6 w-full" />
        ))}
      </div>
    </div>
  )
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="panel p-4">
      <p className="font-semibold">{title}</p>
      {children ? <p className="meta mt-1">{children}</p> : null}
    </div>
  )
}

export function ErrorState({ what, message, onRetry }: { what: string; message?: string; onRetry: () => void }) {
  return (
    <div role="alert" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
      <p className="flex items-center gap-2 font-semibold">
        <AlertIcon className="size-5" />
        {`Could not load ${what}`}
      </p>
      {message ? <p className="mt-1">{message}</p> : null}
      <button type="button" className="btn-secondary mt-3" onClick={onRetry}>
        Retry
      </button>
    </div>
  )
}

export function RestrictedState({ what, permission }: { what: string; permission?: string }) {
  return (
    <div className="panel p-4" data-testid="restricted-state">
      <p className="flex items-center gap-2 font-semibold">
        <ShieldIcon className="size-5" />
        {`Access to ${what} is restricted`}
      </p>
      <p className="meta mt-1">
        Your role does not include{' '}
        {permission ? (
          permission.split(' or ').map((code, index) => (
            <span key={code}>
              {index > 0 ? ' or ' : ''}
              <span className="code" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
                {code}
              </span>
            </span>
          ))
        ) : (
          'this permission'
        )}
        . Ask a system administrator if you need access.
      </p>
    </div>
  )
}

interface ResourceViewProps<T> {
  resource: Resource<T>
  /** Plural noun for messages, e.g. "cost centres". */
  what: string
  rows?: number
  children: (data: T) => ReactNode
}

export function ResourceView<T>({ resource, what, rows, children }: ResourceViewProps<T>) {
  switch (resource.status) {
    case 'loading':
      return <LoadingState label={what} rows={rows} />
    case 'error':
      return <ErrorState what={what} message={resource.message} onRetry={resource.retry} />
    case 'restricted':
      return <RestrictedState what={what} />
    case 'success':
      return <>{children(resource.data as T)}</>
  }
}
