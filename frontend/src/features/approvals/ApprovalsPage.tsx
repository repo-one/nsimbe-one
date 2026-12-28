import { Link } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { useResource } from '../../hooks/useResource'
import { apApi } from '../../services/apApi'
import { formatTimestamp, plural } from '../../services/format'
import type { ApprovalItem, ApprovalQueue } from '../../types/ap'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, EntityRequired } from '../documents/DocumentUi'
import { type AnyApprovalType, APPROVAL_TYPE_LABEL, APPROVAL_TYPE_ORDER, APPROVAL_TYPE_SINGULAR, approvalActionLabel, approvalParams, approvalPath } from './approvalsCommon'

function ItemNumber({ item }: { item: ApprovalItem }) {
  const link = useDocLink()
  const path = approvalPath(item)
  if (path === null) {
    return (
      <span className="code">
        {item.number} <span className="meta">(page not built yet)</span>
      </span>
    )
  }
  return (
    <Link to={link(path, approvalParams(item))} className="code">
      {item.number}
    </Link>
  )
}

function Group({ type, items }: { type: AnyApprovalType; items: ApprovalItem[] }) {
  const narrow = useIsNarrow()
  const heading = `${APPROVAL_TYPE_LABEL[type]} (${items.length})`
  return (
    <section aria-labelledby={`approvals-${type}`} className="space-y-2">
      <h2 id={`approvals-${type}`}>{heading}</h2>
      {narrow ? (
        <ul className="space-y-2" aria-label={APPROVAL_TYPE_LABEL[type]}>
          {items.map((item) => (
            <li key={`${item.type}-${item.id}`} className="panel p-3">
              <p className="font-semibold">
                <ItemNumber item={item} />
              </p>
              <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
                <dt className="meta">From</dt>
                <dd>{item.counterparty}</dd>
                <dt className="meta">Amount</dt>
                <dd>
                  <Amount minor={item.amount_minor} code={item.currency_code} />
                </dd>
                <dt className="meta">Needed</dt>
                <dd>{approvalActionLabel(item)}</dd>
                <dt className="meta">Submitted</dt>
                <dd>{item.submitted_at ? formatTimestamp(item.submitted_at) : '-'}</dd>
              </dl>
            </li>
          ))}
        </ul>
      ) : (
        <div className="table-region" role="region" aria-label={APPROVAL_TYPE_LABEL[type]} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">{APPROVAL_TYPE_LABEL[type]} awaiting your decision, oldest first</caption>
            <thead>
              <tr>
                <th scope="col">{APPROVAL_TYPE_SINGULAR[type]}</th>
                <th scope="col">From</th>
                <th scope="col" className="text-right">Amount</th>
                <th scope="col">Needed</th>
                <th scope="col">Submitted</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={`${item.type}-${item.id}`}>
                  <th scope="row">
                    <ItemNumber item={item} />
                  </th>
                  <td>{item.counterparty}</td>
                  <td className="text-right">
                    <Amount minor={item.amount_minor} code={item.currency_code} />
                  </td>
                  <td>{approvalActionLabel(item)}</td>
                  <td className="num whitespace-nowrap">{item.submitted_at ? formatTimestamp(item.submitted_at) : '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function Queue({ queue }: { queue: ApprovalQueue }) {
  const company = useCompany()
  const summary = queue.total === 0 ? 'Nothing is waiting for your decision.' : `${plural(queue.total, 'item')} waiting for your decision in ${company.code}.`
  useAnnouncement(summary)
  if (queue.total === 0) {
    return (
      <EmptyState title="Nothing is waiting for your decision">
        Documents that need your approval or release in {company.code} appear here. Your own documents never do: someone else decides those.
      </EmptyState>
    )
  }
  return (
    <div className="space-y-5">
      <p data-testid="approvals-total" className="font-semibold">
        {summary}
      </p>
      {APPROVAL_TYPE_ORDER.map((type) => {
        const items = queue.items.filter((item) => item.type === type)
        return items.length > 0 ? <Group key={type} type={type} items={items} /> : null
      })}
    </div>
  )
}

function ApprovalsBody() {
  const company = useCompany()
  const queue = useResource(`approvals:${company.id}`, (signal) => apApi.approvals(company.id, signal))
  return (
    <ResourceView resource={queue} what="approvals">
      {(data) => <Queue queue={data} />}
    </ResourceView>
  )
}

export function ApprovalsPage() {
  return (
    <EntityRequired title="Approvals" intro="Approvals work in one legal entity at a time." entryPath="/approvals">
      <PageHeader title="Approvals">
        Documents in this entity that wait for your decision: approvals and releases you are allowed to make. Your own documents are not listed, because someone else must decide them.
      </PageHeader>
      <ApprovalsBody />
    </EntityRequired>
  )
}
