import { useSearchParams } from 'react-router'
import { EmptyState } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { P_FINDINGS_RAISE, P_FINDINGS_READ } from '../auditCommon'
import { FindingDetailView } from './FindingDetailView'
import { FindingsList } from './FindingsList'
import { RaiseFindingForm } from './RaiseFindingForm'

/**
 * `/audit/findings`: the list; `?finding=<id>` opens one finding; `?raise=1` (with the optional `control_test_id`,
 * `control_id`, `close_attempt_id`) opens the form that raises one.
 */
export function FindingsPage() {
  const [params] = useSearchParams()
  const raw = params.get('finding')
  const id = raw && /^[1-9][0-9]{0,9}$/.test(raw) ? Number(raw) : null
  return (
    <RequirePermission permission={P_FINDINGS_READ} what="audit findings">
      {raw !== null ? (
        id !== null ? (
          <FindingDetailView id={id} />
        ) : (
          <EmptyState title="Finding not found" />
        )
      ) : params.get('raise') === '1' ? (
        <RequirePermission permission={P_FINDINGS_RAISE} what="raising findings">
          <PageHeader title="Raise a finding">An auditor raises a finding about a control, a deficient control test or a close attempt. The owner then responds with actions, and the auditor verifies and closes it.</PageHeader>
          <RaiseFindingForm />
        </RequirePermission>
      ) : (
        <>
          <PageHeader title="Findings">Issues the auditor has raised, the owner's actions to fix them and the evidence that they were fixed.</PageHeader>
          <FindingsList />
        </>
      )}
    </RequirePermission>
  )
}
