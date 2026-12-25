import { Link } from 'react-router'
import { ResourceView } from '../../components/DataState'
import { useResource } from '../../hooks/useResource'
import { apApi } from '../../services/apApi'
import { plural } from '../../services/format'
import type { Company } from '../../types/api'
import { entityLink } from '../documents/documentCommon'
import { APPROVAL_TYPE_LABEL, countsByType } from './approvalsCommon'

/** Finance Home panel: how many documents in this entity wait for the caller, with a link to the Approvals page. */
export function ApprovalsPanel({ company }: { company: Company }) {
  const queue = useResource(`home-approvals:${company.id}`, (signal) => apApi.approvals(company.id, signal))
  return (
    <section aria-labelledby="home-approvals" className="panel p-4 max-md:p-3">
      <h2 id="home-approvals">Awaiting your decision</h2>
      <div className="mt-3 space-y-2">
        <ResourceView resource={queue} what="approvals" rows={2}>
          {(data) => (
            <>
              <p data-testid="home-approvals-total" className="font-medium">
                {data.total === 0 ? 'Nothing is waiting for your decision in this entity.' : `${plural(data.total, 'item')} waiting for your decision in ${company.code}.`}
              </p>
              {data.total > 0 ? (
                <ul className="space-y-1">
                  {countsByType(data.items).map((entry) => (
                    <li key={entry.type}>
                      <span className="num font-medium">{entry.count}</span> {APPROVAL_TYPE_LABEL[entry.type].toLowerCase()}
                    </li>
                  ))}
                </ul>
              ) : null}
            </>
          )}
        </ResourceView>
        <p>
          <Link to={entityLink(company.code, '/approvals')}>Open approvals</Link>
        </p>
      </div>
    </section>
  )
}
