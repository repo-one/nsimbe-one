import { Children, useId, useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon, ClockIcon, CloseIcon, LockIcon, PencilIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { ConfirmDialog, Money } from '../gl/GlUi'
import { useCan } from '../../app/permissions'
import type { CounterpartyRef, FxDirection } from '../../types/ap'
import { FormField } from './FormKit'
import {
  STATUS_LABEL,
  counterpartyPath,
  entityLink,
  fxDirectionOf,
  fxWords,
  useCompany,
  useCurrencyFor,
  useDocLink,
  type ActionField,
  type ActionSpec,
  type DetailContext,
  type DetailResult,
} from './documentCommon'

// ---- Status and amounts --------------------------------------------------------------------

const STATUS_STYLE: Record<string, { className: string; Icon: typeof CheckIcon }> = {
  draft: { className: 'status-closed', Icon: PencilIcon },
  pending_approval: { className: 'status-future', Icon: ClockIcon },
  submitted: { className: 'status-future', Icon: ClockIcon },
  approved: { className: 'status-open', Icon: CheckIcon },
  released: { className: 'status-open', Icon: CheckIcon },
  posted: { className: 'status-open', Icon: LockIcon },
  active: { className: 'status-open', Icon: CheckIcon },
  partially_approved: { className: 'status-open', Icon: CheckIcon },
  rejected: { className: 'border-danger-700 bg-danger-50 text-danger-700', Icon: AlertIcon },
  cancelled: { className: 'border-danger-700 bg-danger-50 text-danger-700', Icon: CloseIcon },
  closed: { className: 'status-closed', Icon: LockIcon },
  ended: { className: 'status-closed', Icon: LockIcon },
  inactive: { className: 'status-closed', Icon: LockIcon },
}

/** Status is the word plus a distinct icon, never colour alone. */
export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const { className, Icon } = STATUS_STYLE[status] ?? { className: 'status-closed', Icon: PencilIcon }
  return (
    <span className={`status ${className}`}>
      <Icon />
      {label ?? STATUS_LABEL[status] ?? status}
    </span>
  )
}

/** An amount with its currency taken from the document's own `currency_code`. */
export function Amount({ minor, code }: { minor: number; code: string }) {
  const currency = useCurrencyFor()(code)
  return <Money minor={minor} currency={currency} />
}

/** Realised FX in words: "Gain of £625.00", "Loss of £625.00" or "No exchange difference" (never colour alone). */
export function FxText({ minor, code, direction }: { minor: number; code: string; direction?: FxDirection }) {
  const currency = useCurrencyFor()(code)
  return <span>{fxWords(minor, direction ?? fxDirectionOf(minor), currency)}</span>
}

export function Field({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="contents">
      <dt className="meta">{term}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  )
}

export function DetailList({ children }: { children: ReactNode }) {
  return <dl className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-[max-content_1fr]">{children}</dl>
}

export function BackLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to}>{children}</Link>
}

/** A note about something the reader should know (segregation of duties, a duplicate warning). */
export function Note({ tone = 'warn', children, testId }: { tone?: 'warn' | 'info'; children: ReactNode; testId?: string }) {
  return (
    <p
      role="note"
      data-testid={testId}
      className={`flex items-start gap-2 rounded-md border p-3 ${
        tone === 'warn' ? 'border-warn-700 bg-warn-50 text-warn-700' : 'border-line bg-sunken text-ink-700'
      }`}
    >
      <AlertIcon className="mt-0.5 size-5" />
      <span>{children}</span>
    </p>
  )
}

// ---- Layout --------------------------------------------------------------------------------

function ChooseEntity({ title, intro, entryPath }: { title: string; intro: string; entryPath: string }) {
  const { companies } = useEntity()
  return (
    <>
      <PageHeader title={title}>{intro}</PageHeader>
      <section aria-labelledby="choose-entity" className="panel p-4">
        <h2 id="choose-entity">Choose an entity</h2>
        <ul className="mt-3 space-y-2">
          {companies.map((company) => (
            <li key={company.id}>
              <Link to={entityLink(company.code, entryPath)}>
                {company.code} - {company.short_name} ({company.functional_currency.code})
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}

export interface Section {
  path: string
  label: string
}

/** Section tabs for one destination. In the group view it asks for an entity instead of guessing. */
export function SectionLayout({
  title,
  intro,
  navLabel,
  sections,
}: {
  title: string
  intro: string
  navLabel: string
  sections: readonly Section[]
}) {
  const { company, selection } = useEntity()
  const entry = sections[0]?.path ?? '/'
  if (!company) return <ChooseEntity title={title} intro={intro} entryPath={entry} />
  return (
    <div className="space-y-4">
      <nav aria-label={navLabel}>
        <ul className="flex flex-wrap gap-x-1 border-b border-line">
          {sections.map((section) => (
            <li key={section.path}>
              <NavLink
                to={entityLink(selection, section.path)}
                className={({ isActive }) =>
                  `-mb-px flex min-h-9 items-center border-b-2 px-3 text-sm no-underline max-md:min-h-11 ${
                    isActive ? 'border-accent-600 font-semibold text-ink-900' : 'border-transparent text-ink-700 hover:border-line-strong'
                  }`
                }
              >
                {section.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <Outlet />
    </div>
  )
}

/** Page shell for pages outside a section layout that need one entity (the approvals page). */
export function EntityRequired({ title, intro, entryPath, children }: { title: string; intro: string; entryPath: string; children: ReactNode }) {
  const { company } = useEntity()
  if (!company) return <ChooseEntity title={title} intro={intro} entryPath={entryPath} />
  return <>{children}</>
}

// ---- Result line and pager ----------------------------------------------------------------

/** After an action the dialog is gone; the status line takes focus once so the outcome is not lost. */
export function ResultNotice({ result }: { result: DetailResult }) {
  if (!result) return null
  return (
    <p
      ref={(node) => {
        if (node && result.focus && node.dataset.focused !== 'true') {
          node.dataset.focused = 'true'
          node.focus()
        }
      }}
      tabIndex={-1}
      role="status"
      className={`flex items-start gap-2 rounded-md border p-3 ${
        result.tone === 'ok' ? 'border-ok-700 bg-ok-50 text-ok-700' : 'border-danger-700 bg-danger-50 text-danger-700'
      }`}
    >
      {result.tone === 'ok' ? <CheckIcon className="mt-0.5 size-5" /> : <AlertIcon className="mt-0.5 size-5" />}
      {result.message}
    </p>
  )
}

export function Pager({
  total,
  offset,
  limit,
  shown,
  what,
  onPage,
}: {
  total: number
  offset: number
  limit: number
  shown: number
  what: string
  onPage: (offset: number) => void
}) {
  if (total === 0) return null
  const first = offset + 1
  const last = offset + shown
  const pages = Math.max(1, Math.ceil(total / limit))
  const page = Math.floor(offset / limit) + 1
  return (
    <nav aria-label={`${what} pages`} className="flex flex-wrap items-center gap-3">
      <p className="meta" data-testid="pager-summary">
        Showing {first} to {last} of {total}
      </p>
      <p className="meta">
        Page {page} of {pages}
      </p>
      <button type="button" className="btn-secondary" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - limit))}>
        Previous page
      </button>
      <button type="button" className="btn-secondary" disabled={offset + limit >= total} onClick={() => onPage(offset + limit)}>
        Next page
      </button>
    </nav>
  )
}

// ---- Detail shell ---------------------------------------------------------------------------

function WrongEntity({ ownerCompanyId, what }: { ownerCompanyId: number; what: string }) {
  const { companies, selection } = useEntity()
  const { pathname } = useLocation()
  const owner = companies.find((company) => company.id === ownerCompanyId)
  return (
    <div data-testid="wrong-entity">
      <EmptyState title={`This ${what} belongs to ${owner?.code ?? 'another entity'}`}>
        It is not shown under {selection}, so its amounts and actions are not offered here.
      </EmptyState>
      {owner ? (
        <p className="mt-3">
          <Link to={entityLink(owner.code, pathname)}>Switch to {owner.code} to open this {what}</Link>
        </p>
      ) : null}
    </div>
  )
}

/**
 * Loads one document, holds the result line across the reload that follows an action, and refuses a document that
 * belongs to another entity than the one selected (no amounts, no actions).
 */
export function DetailShell<T extends { company_id: number }>({
  id,
  what,
  load,
  children,
}: {
  id: number
  what: string
  load: (id: number, signal: AbortSignal) => Promise<T>
  children: (data: T, context: DetailContext) => ReactNode
}) {
  const company = useCompany()
  const location = useLocation()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const resource = useResource(`${what}:${id}`, (signal) => load(id, signal))
  const [result, setResult] = useState<DetailResult>(() => {
    const notice = (location.state as { notice?: string } | null)?.notice
    return notice ? { tone: 'ok', message: notice, focus: true } : null
  })
  const reload = resource.retry
  const context: DetailContext = {
    result,
    reload,
    done: (message, navigateTo) => {
      setResult({ tone: 'ok', message, focus: true })
      announce(message)
      if (navigateTo !== undefined) void navigate(navigateTo, { state: { notice: message } })
      else reload()
    },
  }
  return (
    <ResourceView resource={resource} what={what}>
      {(data) => (data.company_id !== company.id ? <WrongEntity ownerCompanyId={data.company_id} what={what} /> : children(data, context))}
    </ResourceView>
  )
}

// ---- Actions with confirmation ------------------------------------------------------------

function ActionDialog({
  spec,
  onCancel,
  onDone,
}: {
  spec: ActionSpec
  onCancel: () => void
  onDone: (message: string, navigateTo?: string) => void
}) {
  const base = useId()
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries((spec.fields ?? []).map((field) => [field.key, field.initial ?? ''])),
  )
  const [errors, setErrors] = useState<Record<string, string>>({})

  function check(field: ActionField): string | null {
    const text = (values[field.key] ?? '').trim()
    if (field.required && text === '') return `Enter the ${field.label.toLowerCase()}.`
    if (field.min !== undefined && text.length < field.min && (field.required || text !== '')) {
      return `${field.label} must be at least ${field.min} characters.`
    }
    if (field.max !== undefined && text.length > field.max) return `${field.label} must be at most ${field.max} characters.`
    return null
  }

  async function confirm() {
    const found: Record<string, string> = {}
    for (const field of spec.fields ?? []) {
      const problem = check(field)
      if (problem) found[field.key] = problem
    }
    setErrors(found)
    const first = Object.values(found)[0]
    if (first) throw new Error(first)
    const outcome = await spec.run(Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value.trim()])))
    onDone(outcome.message, outcome.navigateTo)
  }

  return (
    <ConfirmDialog title={spec.title} description={spec.description} confirmLabel={spec.confirmLabel} onConfirm={confirm} onCancel={onCancel}>
      {(spec.fields ?? []).map((field) => {
        const id = `${base}-${field.key}`
        const set = (value: string) => setValues((current) => ({ ...current, [field.key]: value }))
        return (
          <FormField key={field.key} id={id} label={field.label} required={field.required} hint={field.hint} error={errors[field.key]}>
            {(props) =>
              field.type === 'textarea' ? (
                <textarea
                  {...props}
                  className="field min-h-20 py-1"
                  rows={3}
                  maxLength={field.max}
                  value={values[field.key] ?? ''}
                  onChange={(event) => set(event.target.value)}
                />
              ) : (
                <input
                  {...props}
                  type={field.type}
                  className="field"
                  maxLength={field.max}
                  value={values[field.key] ?? ''}
                  onChange={(event) => set(event.target.value)}
                />
              )
            }
          </FormField>
        )
      })}
    </ConfirmDialog>
  )
}

/**
 * The buttons for the actions the server allows (`allowed`), in `order`. An action with no spec, or not in `allowed`,
 * never appears. Every action goes through a confirmation dialog; on small screens the bar sticks to the bottom.
 */
export function ActionBar({
  allowed,
  order,
  specs,
  onDone,
  children,
  emptyText = 'No actions are available to you on this document right now.',
}: {
  allowed: readonly string[]
  order: readonly string[]
  specs: Record<string, ActionSpec | undefined>
  onDone: (message: string, navigateTo?: string) => void
  /** Extra controls placed first (an Edit link). */
  children?: ReactNode
  emptyText?: string
}) {
  const [active, setActive] = useState<string | null>(null)
  const available = order.filter((action) => allowed.includes(action) && specs[action] !== undefined)
  const spec = active ? specs[active] : undefined
  return (
    <section
      aria-label="Actions"
      className="flex flex-wrap items-center gap-2 max-md:sticky max-md:bottom-0 max-md:z-10 max-md:-mx-3 max-md:border-t max-md:border-line max-md:bg-panel max-md:p-3"
    >
      {children}
      {available.map((action) => {
        const item = specs[action] as ActionSpec
        return (
          <button
            key={action}
            type="button"
            className={item.variant === 'primary' ? 'btn-primary' : 'btn-secondary'}
            onClick={() => setActive(action)}
          >
            {item.label}
          </button>
        )
      })}
      {available.length === 0 && Children.toArray(children).length === 0 && emptyText !== '' ? <p className="meta">{emptyText}</p> : null}
      {spec ? (
        <ActionDialog
          key={active}
          spec={spec}
          onCancel={() => setActive(null)}
          onDone={(message, navigateTo) => {
            setActive(null)
            onDone(message, navigateTo)
          }}
        />
      ) : null}
    </section>
  )
}

/**
 * A link to a supplier or contractor page, only when the caller may read it: a contractor page needs
 * `contractors.read`, a supplier page `ap.read` (both in the selected entity). Otherwise plain text, never a link to a restricted page.
 */
export function PartyLink({ party, children }: { party: CounterpartyRef; children: ReactNode }) {
  const can = useCan()
  const link = useDocLink()
  const allowed = can(party.type === 'contractor' ? 'contractors.read' : 'ap.read')
  if (!allowed) return <span>{children}</span>
  return <Link to={link(counterpartyPath(party))}>{children}</Link>
}

/** A link that is only a link when the caller holds `permission` in the selected entity; otherwise plain text. */
export function GuardedLink({ permission, to, className, children }: { permission: string; to: string; className?: string; children: ReactNode }) {
  const can = useCan()
  if (!can(permission)) return <span className={className}>{children}</span>
  return (
    <Link to={to} className={className}>
      {children}
    </Link>
  )
}

/** A link to a journal in the General Ledger. */
export function JournalLinkText({ journal }: { journal: { id: number; journal_number: string | null } | null }) {
  const link = useDocLink()
  if (!journal) return <span className="meta">Not posted</span>
  return (
    <Link to={link(`/gl/journals/${journal.id}`)} className="code">
      {journal.journal_number ?? `Journal ${journal.id}`}
    </Link>
  )
}
