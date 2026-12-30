import { useId, useState } from 'react'
import { Link } from 'react-router'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import { formatTimestamp, plural } from '../../../services/format'
import type { Control, ControlCategory, ControlTestSummary } from '../../../types/audit'
import { useCompany, useDocLink } from '../../documents/documentCommon'
import { Note } from '../../documents/DocumentUi'
import { RowList } from '../../projects/projectsUi'
import { CATEGORY_LABEL, P_CONTROLS_READ, TYPE_LABEL } from '../auditCommon'
import { ResultChip, TestStatusChip } from '../auditUi'

type CategoryChoice = 'all' | ControlCategory

function Register({ category }: { category: CategoryChoice }) {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`controls:${company.id}:${category}`, (signal) => auditApi.controls(company.id, category === 'all' ? undefined : category, signal))
  return (
    <ResourceView resource={resource} what="the control register" rows={6}>
      {(page) =>
        page.items.length === 0 ? (
          <EmptyState title="No controls match">The register holds no {category === 'all' ? '' : `${CATEGORY_LABEL[category]?.toLowerCase()} `}controls for {company.code}.</EmptyState>
        ) : (
          <div className="space-y-2">
            <p className="meta" data-testid="controls-count">
              {plural(page.total, 'control')}
            </p>
            <RowList<Control>
              label={`${company.code} control register`}
              testId="controls-register"
              rowKey={(control) => control.id}
              rows={page.items}
              columns={[
                {
                  key: 'code',
                  header: 'Control',
                  rowHeader: true,
                  cell: (control) => (
                    <Link to={link(`/audit/controls/${control.id}`)} className="code">
                      {control.code}
                    </Link>
                  ),
                },
                { key: 'name', header: 'Name', cell: (control) => <span data-testid={`control-${control.code}-name`}>{control.name}</span> },
                { key: 'condition', header: 'Pass condition', cell: (control) => <span data-testid={`control-${control.code}-condition`}>{control.pass_condition}</span> },
                { key: 'category', header: 'Category', cell: (control) => CATEGORY_LABEL[control.category] ?? control.category },
                { key: 'type', header: 'How it is tested', cell: (control) => TYPE_LABEL[control.control_type] ?? control.control_type },
                { key: 'owner', header: 'Owner role', cell: (control) => control.owner_role_code },
                { key: 'frequency', header: 'Frequency', cell: (control) => control.frequency },
                { key: 'risk', header: 'Risk', cell: (control) => control.risk },
                {
                  key: 'actions',
                  header: 'Action',
                  cell: (control) =>
                    control.allowed_actions.includes('test') ? (
                      <Link to={link(`/audit/controls/${control.id}/test/new`)} aria-label={`Record a test of ${control.code} ${control.name}`}>
                        Record a test
                      </Link>
                    ) : (
                      <span className="meta">No action</span>
                    ),
                },
              ]}
            />
          </div>
        )
      }
    </ResourceView>
  )
}

function actionWords(test: ControlTestSummary): string {
  if (test.allowed_actions.includes('sign_off')) return 'Sign off or return'
  if (test.status === 'submitted') return 'Waiting for sign-off'
  if (test.allowed_actions.includes('submit')) return 'Add evidence and submit'
  return 'View'
}

function Tests() {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`control-tests:${company.id}`, (signal) => auditApi.controlTests(company.id, {}, signal))
  return (
    <ResourceView resource={resource} what="manual control tests" rows={4}>
      {(page) =>
        page.items.length === 0 ? (
          <EmptyState title="No manual control tests yet">A test is recorded against a manual key control for a period, supported by evidence, then signed off by someone else.</EmptyState>
        ) : (
          <RowList<ControlTestSummary>
            label={`${company.code} manual control tests`}
            testId="control-tests"
            rowKey={(test) => test.id}
            rows={page.items}
            columns={[
              {
                key: 'test',
                header: 'Test',
                rowHeader: true,
                cell: (test) => (
                  <Link to={link(`/audit/controls/tests/${test.id}`)} aria-label={`Open test ${test.id} of ${test.control_code}`}>
                    {`Test ${test.id}`}
                  </Link>
                ),
              },
              { key: 'control', header: 'Control', cell: (test) => `${test.control_code} ${test.control_name}` },
              { key: 'period', header: 'Period', cell: (test) => test.period_name },
              { key: 'result', header: 'Result', cell: (test) => <ResultChip result={test.result} /> },
              { key: 'status', header: 'Status', cell: (test) => <TestStatusChip status={test.status} /> },
              { key: 'by', header: 'Tested by', cell: (test) => `${test.tested_by.full_name}, ${formatTimestamp(test.tested_at)}` },
              { key: 'next', header: 'Next', cell: (test) => actionWords(test) },
            ]}
          />
        )
      }
    </ResourceView>
  )
}

/** `/audit/controls`: the control register and the manual control tests of the entity. */
export function ControlsPage() {
  const id = useId()
  const [category, setCategory] = useState<CategoryChoice>('all')
  return (
    <RequirePermission permission={P_CONTROLS_READ} what="the control register">
      <PageHeader title="Controls">The controls that apply to this entity: the automated close controls that read the live ledger, and the manual key controls that people test and another person signs off.</PageHeader>
      <div className="space-y-5">
        <Note tone="info" testId="controls-honesty">
          Close controls gate the period close. Manual key controls are tested and signed off here but never block a close. Nothing on this page is a stored pass: automated results are evaluated from the ledger when asked.
        </Note>
        <section aria-labelledby={`${id}-register`} className="space-y-3">
          <h2 id={`${id}-register`}>Control register</h2>
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor={`${id}-category`} className="label !mb-0">
              Category
            </label>
            <select id={`${id}-category`} className="field w-full sm:w-auto" value={category} onChange={(event) => setCategory(event.target.value as CategoryChoice)}>
              <option value="all">All controls</option>
              <option value="close">Close controls</option>
              <option value="key">Key controls</option>
            </select>
          </div>
          <Register category={category} />
        </section>
        <section aria-labelledby={`${id}-tests`} className="space-y-3">
          <h2 id={`${id}-tests`}>Manual control tests</h2>
          <Tests />
        </section>
      </div>
    </RequirePermission>
  )
}
