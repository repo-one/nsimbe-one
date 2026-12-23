import type { PeriodStatus as PeriodStatusValue } from '../types/api'
import { ClockIcon, LockIcon, LockOpenIcon } from './icons'

const CONFIG = {
  open: { label: 'Open', className: 'status-open', Icon: LockOpenIcon },
  closed: { label: 'Closed', className: 'status-closed', Icon: LockIcon },
  future: { label: 'Future', className: 'status-future', Icon: ClockIcon },
} as const

/** Status is always text plus a distinct icon, never colour alone. */
export function PeriodStatus({ status }: { status: PeriodStatusValue }) {
  const { label, className, Icon } = CONFIG[status]
  return (
    <span className={`status ${className}`}>
      <Icon />
      {label}
    </span>
  )
}
