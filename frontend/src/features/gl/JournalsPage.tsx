import { useId, useState } from 'react'
import { Link } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { PlusIcon } from '../../components/icons'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { formatDate, plural } from '../../services/format'
import { glApi } from '../../services/glApi'
import type { JournalStatus, JournalSummary } from '../../types/gl'
import { JournalStatusBadge, Money } from './GlUi'
import { SOURCE_LABEL, STATUS_LABEL, TYPE_LABEL, useCurrencyFor, useGlCompany, useGlLink } from './glCommon'

const STATUSES: JournalStatus[] = ['draft', 'pending_approval', 'approved', 'posted', 'rejected']

function JournalsTable({ journals, entity }: { journals: JournalSummary[]; entity: string }) {
  const currencyFor = useCurrencyFor()
  const filterId = useId()
  const link = useGlLink()
  const [status, setStatus] = useState<'' | JournalStatus>('')
  const rows = status === '' ? journals : journals.filter((journal) => journal.status === status)
  const summary = `Showing ${plural(rows.length, 'journal')}${status !== '' ? ` with status ${STATUS_LABEL[status]}` : ''} of ${journals.length}.`
  useAnnouncement(summary)

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor={filterId} className="label">
            Status
          </label>
          <select
            id={filterId}
            className="field w-56"
            value={status}
            onChange={(event) => setStatus(event.target.value as '' | JournalStatus)}
          >
            <option value="">All statuses</option>
            {STATUSES.map((value) => (
              <option key={value} value={value}>
                {STATUS_LABEL[value]}
              </option>
            ))}
          </select>
        </div>
        <p className="meta pb-2" data-testid="journal-count">
          {summary}
        </p>
      </div>
      {rows.length === 0 ? (
        <EmptyState title={journals.length === 0 ? `No journals in ${entity} yet` : 'No journals match this filter'}>
          {journals.length === 0 ? 'Journals you prepare will be listed here.' : 'Choose another status to see more.'}
        </EmptyState>
      ) : (
        <div className="table-region" role="region" aria-label={`${entity} journals`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">{`${entity} journals, newest GL date first`}</caption>
            <thead>
              <tr>
                <th scope="col">Number</th>
                <th scope="col">GL date</th>
                <th scope="col">Type</th>
                <th scope="col">Source</th>
                <th scope="col">Description</th>
                <th scope="col">Status</th>
                <th scope="col" className="text-right">
                  Debits
                </th>
                <th scope="col" className="text-right">
                  Credits
                </th>
                <th scope="col">Prepared by</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((journal) => (
                <tr key={journal.id}>
                  <th scope="row" className="sticky-col">
                    <Link to={link(`/gl/journals/${journal.id}`)} className="code">
                      {journal.display_number}
                    </Link>
                  </th>
                  <td className="num whitespace-nowrap">{formatDate(journal.gl_date)}</td>
                  <td>{TYPE_LABEL[journal.journal_type] ?? journal.journal_type}</td>
                  <td>{SOURCE_LABEL[journal.source] ?? journal.source}</td>
                  <td className="min-w-48">{journal.description}</td>
                  <td>
                    <JournalStatusBadge status={journal.status} />
                  </td>
                  <td className="text-right">
                    <Money minor={journal.total_debit_minor} currency={currencyFor(journal.currency_code)} />
                  </td>
                  <td className="text-right">
                    <Money minor={journal.total_credit_minor} currency={currencyFor(journal.currency_code)} />
                  </td>
                  <td>{journal.prepared_by.full_name}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function JournalsBody() {
  const company = useGlCompany()
  const journals = useResource(`journals:${company.id}`, (signal) => glApi.journals(company.id, undefined, signal))
  return (
    <ResourceView resource={journals} what="journals">
      {(data) => <JournalsTable journals={data} entity={company.code} />}
    </ResourceView>
  )
}

export function JournalsPage() {
  const company = useGlCompany()
  const can = useCan()
  const link = useGlLink()
  const canPrepare = can('gl.journals.prepare')
  return (
    <>
      <PageHeader title="Journals">
        Manual journals for {company.legal_name}. A journal moves from draft to awaiting approval, approved and posted; a second person must approve it.
      </PageHeader>
      <RequirePermission permission="gl.journals.read" what="journals">
        {canPrepare ? (
          <p className="mb-3">
            <Link to={link('/gl/journals/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New journal
            </Link>
          </p>
        ) : null}
        <JournalsBody />
      </RequirePermission>
    </>
  )
}
