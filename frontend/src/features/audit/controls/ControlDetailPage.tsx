import { Link, useParams } from 'react-router'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import { formatTimestamp, plural } from '../../../services/format'
import type { ControlDetail, StoredControlResult } from '../../../types/audit'
import { useCompany, useDocLink } from '../../documents/documentCommon'
import { BackLink, DetailList, Field } from '../../documents/DocumentUi'
import { RowList } from '../../projects/projectsUi'
import { CATEGORY_LABEL, FIX_LINK, P_CONTROLS_READ, TYPE_LABEL, hasMeasured, useNumberParam } from '../auditCommon'
import { MeasuredValues, PeriodPicker, ResultChip, TestStatusChip } from '../auditUi'

function LiveStatus({ controlId, periodId }: { controlId: number; periodId: number }) {
  const resource = useResource(`control-live:${controlId}:${periodId}`, (signal) => auditApi.control(controlId, periodId, signal))
  const link = useDocLink()
  return (
    <ResourceView resource={resource} what="the live status" rows={3}>
      {(data) => {
        const live = data.live
        if (!live) return <EmptyState title="No live status">This control is not evaluated against the ledger for a period.</EmptyState>
        const fix = FIX_LINK[data.control.code]
        return (
          <div className="panel space-y-2 p-4" data-testid="control-live">
            <p className="flex flex-wrap items-center gap-2">
              <ResultChip result={live.status} testId="control-live-status" />
              <span className="font-semibold">{live.period_name}</span>
            </p>
            <p>{live.message}</p>
            <div>
              <p className="meta">Measured now from the ledger</p>
              <MeasuredValues measured={live.measured} testId="control-live-measured" />
            </div>
            {!live.passed && fix ? (
              <p>
                <Link to={link(fix.path)}>{fix.label}</Link>
              </p>
            ) : null}
          </div>
        )
      }}
    </ResourceView>
  )
}

function History({ rows }: { rows: StoredControlResult[] }) {
  const link = useDocLink()
  if (rows.length === 0) {
    return <EmptyState title="No stored results yet">Automated results are stored when a close is attempted; manual results when a test is recorded.</EmptyState>
  }
  return (
    <RowList<StoredControlResult>
      label="Stored results of this control"
      testId="control-history"
      rowKey={(row) => `${row.kind}-${row.id}`}
      rows={rows}
      columns={[
        { key: 'period', header: 'Period', rowHeader: true, cell: (row) => row.period_name },
        { key: 'kind', header: 'Kind', cell: (row) => (row.kind === 'automated' ? (row.attempt_number ? `Close attempt ${row.attempt_number}` : 'Automated') : 'Manual test') },
        { key: 'result', header: 'Result', cell: (row) => <ResultChip result={row.result} /> },
        { key: 'status', header: 'Status', cell: (row) => <TestStatusChip status={row.status} /> },
        { key: 'by', header: 'By', cell: (row) => `${row.tested_by.full_name}, ${formatTimestamp(row.tested_at)}` },
        {
          key: 'detail',
          header: 'Detail',
          cell: (row) =>
            row.kind === 'manual' ? (
              <Link to={link(`/audit/controls/tests/${row.id}`)}>
                {`Open test ${row.id}`}
              </Link>
            ) : hasMeasured(row.measured) ? (
              <details>
                <summary className="cursor-pointer">Measured values</summary>
                <div className="mt-1">
                  <MeasuredValues measured={row.measured} />
                </div>
              </details>
            ) : (
              <span className="meta">None stored</span>
            ),
        },
      ]}
    />
  )
}

function Content({ data }: { data: ControlDetail }) {
  const company = useCompany()
  const link = useDocLink()
  const [requested, setPeriod] = useNumberParam('period')
  const { control } = data
  const automated = control.control_type === 'automated'
  if (control.company_id !== company.id) {
    return <EmptyState title="This control belongs to another entity">It is not shown under {company.code}.</EmptyState>
  }
  return (
    <div className="space-y-5">
      <PageHeader title={`${control.code} ${control.name}`}>{control.description ?? undefined}</PageHeader>
      <BackLink to={link('/audit/controls')}>Back to the control register</BackLink>
      <section aria-labelledby="control-details-heading" className="panel p-4">
        <h2 id="control-details-heading">About this control</h2>
        <DetailList>
          <Field term="Pass condition">
            <span data-testid="control-condition">{control.pass_condition}</span>
          </Field>
          <Field term="Category">{CATEGORY_LABEL[control.category] ?? control.category}</Field>
          <Field term="How it is tested">{TYPE_LABEL[control.control_type] ?? control.control_type}</Field>
          <Field term="Owner role">{control.owner_role_code}</Field>
          {control.due_working_day !== null ? <Field term="Due">{`Working day ${control.due_working_day}`}</Field> : null}
          <Field term="Frequency">{control.frequency}</Field>
          <Field term="Risk">{control.risk}</Field>
          <Field term="In use">{control.is_active ? 'Active' : 'Inactive'}</Field>
        </DetailList>
        {control.allowed_actions.includes('test') ? (
          <p className="mt-3">
            <Link to={link(`/audit/controls/${control.id}/test/new`)} className="btn-primary no-underline">
              Record a test
            </Link>
          </p>
        ) : null}
      </section>

      {automated ? (
        <section aria-labelledby="control-live-heading" className="space-y-3">
          <h2 id="control-live-heading">Live status</h2>
          <PeriodPicker requested={requested} onChange={setPeriod}>
            {(period) => <LiveStatus key={period.id} controlId={control.id} periodId={period.id} />}
          </PeriodPicker>
        </section>
      ) : null}

      <section aria-labelledby="control-history-heading" className="space-y-3">
        <h2 id="control-history-heading">History</h2>
        <p className="meta">{plural(data.history.length, 'stored result')}</p>
        <History rows={data.history} />
      </section>
    </div>
  )
}

function Loader({ id }: { id: number }) {
  const resource = useResource(`control:${id}`, (signal) => auditApi.control(id, undefined, signal))
  return (
    <ResourceView resource={resource} what="the control" rows={6}>
      {(data) => <Content data={data} />}
    </ResourceView>
  )
}

/** `/audit/controls/:controlId`: one control, its live status for a period (automated) and the stored history. */
export function ControlDetailPage() {
  const { controlId } = useParams()
  const id = Number(controlId)
  return (
    <RequirePermission permission={P_CONTROLS_READ} what="the control register">
      {Number.isInteger(id) && id > 0 ? (
        <Loader id={id} />
      ) : (
        <>
          <PageHeader title="Control" />
          <EmptyState title="Control not found" />
        </>
      )}
    </RequirePermission>
  )
}
