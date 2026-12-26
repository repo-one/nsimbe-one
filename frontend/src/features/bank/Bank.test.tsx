import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { page } from '../../test/apFixtures'
import { companies, makePeriods } from '../../test/fixtures'
import { makeMe } from '../../test/glFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { BankStatement, BsrOverview, BsrRow, StatementPreview, StatementPreviewRow } from '../../types/bank'
import {
  accountDetail,
  accountSummary,
  adjustment,
  finalFigures,
  harriet,
  harrietRef,
  makeRec,
  mapping,
  noBank,
  richard,
  richardRef,
  rows as statementRows,
  statementSummary,
  suspenseItem,
} from './bankFixtures'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

const REC = 'GET /reconciliations/7'

// ---- Statement import ---------------------------------------------------------------------------------------------

const CSV = 'Transaction ID,Date,Reference,Amount\nBT-1001,2026-10-02,HARBOUR RETAIL INV-UK-237,472,000.00\nBT-1002,2026-10-06,PAY-UK-3301 KESTREL SCAFFOLDING,-73800.00\nBT-1002,2026-10-06,PAY-UK-3301 KESTREL SCAFFOLDING,-73800.00\n'

const previewRows: StatementPreviewRow[] = statementRows.map((row) => ({
  row_number: row.row_number,
  bank_txn_id: row.bank_txn_id,
  txn_date: row.txn_date,
  reference: row.reference,
  amount_minor: row.amount_minor,
  is_duplicate: row.status === 'duplicate',
  duplicate_of_row_number: row.status === 'duplicate' ? 2 : null,
  errors: [],
}))

const goodPreview: StatementPreview = {
  currency_code: 'GBP',
  row_count: 11,
  duplicate_count: 1,
  error_count: 0,
  rows: previewRows,
  already_imported: false,
  balance_check: { opening_balance_minor: 250000000, closing_balance_minor: 322279426, rows_counted: 10, rows_net_minor: 72279426, computed_closing_minor: 322279426, difference_minor: 0, agrees: true },
}

const badPreview: StatementPreview = {
  ...goodPreview,
  error_count: 1,
  rows: previewRows.map((row) => (row.row_number === 5 ? { ...row, amount_minor: null, errors: ['Amount "2,4OO.00" is not a number.'] } : row)),
  balance_check: { ...goodPreview.balance_check, rows_counted: 9, computed_closing_minor: 321799426, difference_minor: 480000, agrees: false },
}

const imported: BankStatement = { ...statementSummary, rows: [], allowed_actions: ['start_reconciliation'] }

const importRoutes = (extra: Record<string, Handler>) =>
  routes(harriet, {
    'GET /bank-accounts?company_id=1': ok(page([accountSummary])),
    'GET /bank-accounts/1/mappings': ok(page([mapping])),
    ...extra,
  })

async function fillImportForm(user: ReturnType<typeof userEvent.setup>) {
  await user.selectOptions(await screen.findByLabelText(/^Bank account/), '1')
  await screen.findByRole('option', { name: mapping.name })
  await user.type(screen.getByLabelText(/^Statement reference/), 'STMT-2026-10')
  fireEvent.change(screen.getByLabelText(/^Period start/), { target: { value: '2026-10-01' } })
  fireEvent.change(screen.getByLabelText(/^Period end/), { target: { value: '2026-10-31' } })
  await user.type(screen.getByLabelText(/^Opening balance/), '2,500,000.00')
  await user.type(screen.getByLabelText(/^Closing balance/), '3222794.26')
  await user.upload(screen.getByLabelText(/^Statement file/), new File([CSV], 'october.csv', { type: 'text/csv' }))
  await screen.findByTestId('file-summary')
}

describe('statement import', () => {
  it('previews every row with the duplicate flagged and the balance check sentence, then imports and offers to start the reconciliation', async () => {
    let previewBody: Record<string, unknown> | undefined
    let importBody: Record<string, unknown> | undefined
    const server = mockApi(
      importRoutes({
        'POST /bank-statements/preview': ({ body }) => {
          previewBody = body as Record<string, unknown>
          return ok(goodPreview)
        },
        'POST /bank-statements': ({ body }) => {
          importBody = body as Record<string, unknown>
          return { status: 201, body: imported }
        },
        'POST /reconciliations': ok(makeRec()),
        [REC]: ok(makeRec()),
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/statements/import?entity=MCUK')
    await fillImportForm(user)
    expect(screen.queryByRole('button', { name: 'Import statement' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Preview' }))
    expect(await screen.findByTestId('balance-check')).toHaveTextContent('Opening £2,500,000.00 + 10 rows = £3,222,794.26, agrees to the stated closing balance')
    expect(previewBody).toMatchObject({
      bank_account_id: 1,
      mapping_id: 3,
      statement_reference: 'STMT-2026-10',
      period_start: '2026-10-01',
      period_end: '2026-10-31',
      opening_balance: '2500000.00',
      closing_balance: '3222794.26',
      file_name: 'october.csv',
      csv_text: CSV,
    })
    expect(screen.getByTestId('preview-counts')).toHaveTextContent('11 rows read, 1 duplicate excluded (R0), 0 row errors.')
    const table = screen.getByTestId('preview-rows')
    expect(within(table).getAllByRole('row')).toHaveLength(12)
    expect(within(table).getByText('Duplicate of row 2 (R0) – excluded')).toBeInTheDocument()
    expect(within(table).getAllByText('Row is fine')).toHaveLength(10)

    const importButton = screen.getByRole('button', { name: 'Import statement' })
    expect(importButton).toBeEnabled()
    await user.click(importButton)
    expect(await screen.findByTestId('import-result')).toHaveTextContent('11 rows imported, 1 duplicate excluded')
    expect(importBody).toEqual(previewBody)

    await user.click(screen.getByRole('button', { name: 'Start reconciliation for STMT-2026-10' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/bank/reconciliations/7?entity=MCUK'))
    expect(await screen.findByTestId('figure-unreconciled_difference_minor')).toBeInTheDocument()
    expect(server.calls).toContain('POST /reconciliations')
  })

  it('keeps Import disabled while the preview has row errors or the balances do not agree, and after any edit', async () => {
    let previews = 0
    const server = mockApi(
      importRoutes({
        'POST /bank-statements/preview': () => {
          previews += 1
          return ok(previews === 1 ? badPreview : goodPreview)
        },
        'POST /bank-statements': { status: 201, body: imported },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/statements/import?entity=MCUK')
    await fillImportForm(user)
    await user.click(screen.getByRole('button', { name: 'Preview' }))

    expect(await screen.findByTestId('balance-check')).toHaveTextContent('does NOT agree to the stated closing balance of £3,222,794.26 (difference £4,800.00)')
    expect(within(screen.getByTestId('preview-rows')).getByText(/Error: Amount "2,4OO.00" is not a number/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Import statement' })).toBeDisabled()
    expect(screen.getByTestId('import-blocker')).toHaveTextContent('Fix the 1 row error in the file first.')

    await user.click(screen.getByRole('button', { name: 'Preview' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Import statement' })).toBeEnabled())

    await user.type(screen.getByLabelText(/^Statement reference/), 'X')
    expect(screen.getByRole('button', { name: 'Import statement' })).toBeDisabled()
    expect(screen.getByTestId('import-blocker')).toHaveTextContent('Preview the file first.')
    expect(server.calls).not.toContain('POST /bank-statements')
  })

  it('refuses to preview with missing fields and says which', async () => {
    const server = mockApi(importRoutes({}))
    const user = userEvent.setup()
    renderApp('/bank/statements/import?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Preview' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Bank account: Choose a bank account.')
    expect(summary).toHaveTextContent('Statement file: Choose the statement file.')
    expect(server.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('shows the server refusal when the same file was imported before', async () => {
    mockApi(
      importRoutes({
        'POST /bank-statements/preview': ok(goodPreview),
        'POST /bank-statements': fail(409, 'statement_already_imported', 'This file was already imported for this bank account.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/statements/import?entity=MCUK')
    await fillImportForm(user)
    await user.click(screen.getByRole('button', { name: 'Preview' }))
    await user.click(await screen.findByRole('button', { name: 'Import statement' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('This file was already imported for this bank account.')
  })

  it('is restricted for someone who may not import', async () => {
    const reader = makeMe(50, 'a.reader', 'A Reader', ['bank.read'])
    const server = mockApi(routes(reader))
    renderApp('/bank/statements/import?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('bank.statements.import')
    expect(server.calls.some((call) => call.includes('/bank-accounts'))).toBe(false)
  })
})

// ---- Reconciliation workspace -------------------------------------------------------------------------------------

describe('reconciliation workspace', () => {
  it('shows every figure and the status chips of a D-shaped statement', async () => {
    mockApi(routes(harriet, { [REC]: ok(makeRec()) }))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await screen.findByTestId('figure-statement_closing_balance_minor')
    const figure = (key: string) => screen.getByTestId(`figure-${key}`)
    expect(figure('statement_closing_balance_minor')).toHaveTextContent('£3,222,794.26')
    expect(figure('ledger_balance_before_adjustments_minor')).toHaveTextContent('£3,212,534.26')
    expect(figure('unadjusted_difference_minor')).toHaveTextContent('£10,260.00')
    expect(figure('adjustments_minor')).toHaveTextContent('£0.00')
    expect(figure('adjusted_ledger_balance_minor')).toHaveTextContent('£3,212,534.26')
    expect(figure('unpresented_payments_minor')).toHaveTextContent('£25,200.00')
    expect(figure('deposits_in_transit_minor')).toHaveTextContent('£19,600.00')
    expect(figure('reconciled_bank_balance_minor')).toHaveTextContent('£3,217,194.26')
    expect(figure('unreconciled_difference_minor')).toHaveTextContent('£4,660.00 (not reconciled)')
    expect(figure('statement_rows_imported')).toHaveTextContent('Statement rows imported11')
    expect(figure('duplicate_rows_excluded')).toHaveTextContent('Duplicate rows excluded1')
    expect(figure('auto_matched_pairs')).toHaveTextContent('Auto-matched pairs5')
    expect(figure('reference_mismatch_count')).toHaveTextContent('Reference mismatches2')
    expect(figure('bank_fees')).toHaveTextContent('Bank fees2 rows, £140.00')
    expect(figure('unmatched_bank')).toHaveTextContent('Unmatched bank items to suspense1 row, £4,800.00')
    expect(figure('unpresented_payment_count')).toHaveTextContent('Unpresented payment items1')
    expect(figure('deposit_in_transit_count')).toHaveTextContent('Deposits in transit items1')

    const statement = within(screen.getByTestId('statement-rows'))
    expect(statement.getAllByRole('row')).toHaveLength(12)
    expect(statement.getAllByText('Matched R1')).toHaveLength(5)
    expect(statement.getAllByText('Proposed (R2)')).toHaveLength(2)
    expect(statement.getAllByText('Bank fee')).toHaveLength(2)
    expect(statement.getAllByText('Unidentified')).toHaveLength(1)
    expect(statement.getAllByText('Duplicate – excluded')).toHaveLength(1)
    expect(statement.getAllByText('£72,000.00').length).toBeGreaterThan(0)
    const ledger = within(screen.getByTestId('ledger-lines'))
    expect(ledger.getAllByText('Matched R1')).toHaveLength(5)
    expect(ledger.getAllByText('Proposed (R2)')).toHaveLength(2)
    expect(ledger.getByText('Unpresented')).toBeInTheDocument()
    expect(ledger.getByText('In transit')).toBeInTheDocument()
    expect(ledger.getByRole('link', { name: 'MJ-UK-2026-10-0008' })).toHaveAttribute('href', '/gl/journals/908?entity=MCUK')

    // exceptions are grouped by type with counts
    expect(screen.getByRole('heading', { name: 'Reference mismatches (R2 proposals) (2)' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Bank fees (R3) (2)' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Unmatched bank items (R4) (1)' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Duplicate imports (R0) (1)' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Unpresented payments (R5) (1)' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Deposits in transit (R5) (1)' })).toBeInTheDocument()
    expect(screen.getByTestId('signoff-blockers')).toHaveTextContent('2 open reference mismatch exceptions')
  })

  it('needs a typed reason to confirm a proposed match, then sends it', async () => {
    let sent: unknown
    const server = mockApi(
      routes(harriet, {
        [REC]: ok(makeRec()),
        'POST /reconciliations/7/exceptions/2/confirm': ({ body }) => {
          sent = body
          return ok(makeRec())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Confirm match for row 4' }))
    const dialog = screen.getByRole('dialog', { name: 'Confirm proposed match' })
    expect(within(dialog).getByText(/PAY-UK-3302 dated 14 Oct 2026/)).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Confirm match' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter a reason')
    expect(sent).toBeUndefined()
    await user.type(within(dialog).getByLabelText(/^Reason/), 'abc')
    await user.click(within(dialog).getByRole('button', { name: 'Confirm match' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('at least 5 characters')
    expect(sent).toBeUndefined()
    await user.type(within(dialog).getByLabelText(/^Reason/), 'de bank reference transposed 3302 to 3320')
    await user.click(within(dialog).getByRole('button', { name: 'Confirm match' }))
    await waitFor(() => expect(sent).toEqual({ reason: 'abcde bank reference transposed 3302 to 3320' }))
    expect(await screen.findByText('Proposed match confirmed as a manual match.')).toBeInTheDocument()
    expect(server.calls.filter((call) => call === REC).length).toBeGreaterThanOrEqual(2)
  })

  it('rejects a proposal with a reason', async () => {
    let sent: unknown
    mockApi(
      routes(harriet, {
        [REC]: ok(makeRec()),
        'POST /reconciliations/7/exceptions/3/reject': ({ body }) => {
          sent = body
          return ok(makeRec())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject proposal for row 10' }))
    const dialog = screen.getByRole('dialog', { name: 'Reject proposed match' })
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Different customer')
    await user.click(within(dialog).getByRole('button', { name: 'Reject proposal' }))
    await waitFor(() => expect(sent).toEqual({ reason: 'Different customer' }))
  })

  it('blocks a manual match until the totals agree and a reason is typed, with running totals', async () => {
    let sent: unknown
    mockApi(
      routes(harriet, {
        [REC]: ok(makeRec()),
        'POST /reconciliations/7/manual-matches': ({ body }) => {
          sent = body
          return ok(makeRec())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    const create = await screen.findByRole('button', { name: 'Create manual match' })
    expect(create).toBeDisabled()
    expect(screen.getByTestId('match-blocker')).toHaveTextContent('Select at least one statement row and one ledger line.')

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select statement row 5 BT-1004' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select ledger line INV-UK-1179 dated 2026-10-31' }))
    expect(screen.getByTestId('match-totals')).toHaveTextContent('Statement rows £4,800.00, ledger lines £19,600.00. Difference -£14,800.00: the totals do not agree.')
    fireEvent.change(screen.getByLabelText(/^Reason for the match/), { target: { value: 'Looks like the same receipt' } })
    expect(create).toBeDisabled()
    expect(screen.getByTestId('match-blocker')).toHaveTextContent('The totals of the two sides must be equal.')

    // swap to a pair that agrees
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select statement row 5 BT-1004' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select ledger line INV-UK-1179 dated 2026-10-31' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select statement row 4 BT-1003' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select ledger line PAY-UK-3302 dated 2026-10-14' }))
    expect(screen.getByTestId('match-totals')).toHaveTextContent('Difference £0.00: the totals agree.')
    expect(create).toBeEnabled()
    await user.click(create)
    await waitFor(() => expect(sent).toEqual({ bank_transaction_ids: [104], ledger_entry_ids: [203], reason: 'Looks like the same receipt' }))
  })

  it('does not let matched or duplicate rows be selected', async () => {
    mockApi(routes(harriet, { [REC]: ok(makeRec()) }))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await screen.findByTestId('statement-rows')
    expect(screen.queryByRole('checkbox', { name: /Select statement row 1 / })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: /Select statement row 3 / })).not.toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Select statement row 10 / })).toBeInTheDocument()
  })

  it('undoes a manual match with a reason and keeps the reversed one visible', async () => {
    let sent: unknown
    const manual = {
      id: 9,
      match_type: 'manual' as const,
      rule: 'manual' as const,
      reason: 'bank reference transposed 3302 to 3320',
      status: 'active' as const,
      bank_transaction_ids: [104],
      ledger_entry_ids: [203],
      created_by: harrietRef,
      created_at: '2026-10-31T11:00:00Z',
      reversed_by: null,
      reversed_at: null,
      reversal_reason: null,
      allowed_actions: ['reverse' as const],
    }
    const reversed = { ...manual, id: 8, status: 'reversed' as const, reversed_by: harrietRef, reversed_at: '2026-10-31T10:00:00Z', reversal_reason: 'Wrong line', allowed_actions: [] }
    mockApi(
      routes(harriet, {
        [REC]: ok(makeRec({ matches: [...makeRec().matches, reversed, manual] })),
        'POST /reconciliations/7/matches/9/reverse': ({ body }) => {
          sent = body
          return ok(makeRec())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    const matches = await screen.findByRole('region', { name: 'Matches' })
    expect(within(matches).getByText('Reversed')).toBeInTheDocument()
    expect(within(matches).getByText(/Wrong line/)).toBeInTheDocument()
    expect(within(matches).getAllByRole('button', { name: /Undo/ })).toHaveLength(1)
    await user.click(within(matches).getByRole('button', { name: /Undo/ }))
    const dialog = screen.getByRole('dialog', { name: 'Undo match' })
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Matched the wrong line')
    await user.click(within(dialog).getByRole('button', { name: 'Undo match' }))
    await waitFor(() => expect(sent).toEqual({ reason: 'Matched the wrong line' }))
  })

  it('shows the journal lines before preparing a bank charges journal, and only prepares on confirmation', async () => {
    let sent: unknown
    const server = mockApi(
      routes(harriet, {
        [REC]: ok(makeRec()),
        'POST /reconciliations/7/adjustments': ({ body }) => {
          sent = body
          return ok(makeRec())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Propose bank charges journal' }))
    const dialog = screen.getByRole('dialog', { name: 'Propose bank charges journal' })
    const lines = within(within(dialog).getByRole('region', { name: 'Journal lines that will be prepared' })).getAllByRole('row')
    expect(lines).toHaveLength(5)
    expect(lines[1]).toHaveTextContent('6500 Bank charges')
    expect(lines[1]).toHaveTextContent('Dr')
    expect(lines[1]).toHaveTextContent('£50.00')
    expect(lines[1]).toHaveTextContent('BT-1006')
    expect(lines[2]).toHaveTextContent('1010 Bank - GBP operating account')
    expect(lines[2]).toHaveTextContent('Cr')
    expect(lines[4]).toHaveTextContent('BT-1010')
    expect(within(dialog).getByTestId('proposal-total')).toHaveTextContent('Total £140.00 debit and £140.00 credit.')
    expect(server.calls).not.toContain('POST /reconciliations/7/adjustments')
    await user.click(within(dialog).getByRole('button', { name: 'Prepare journal for approval' }))
    await waitFor(() => expect(sent).toEqual({ kind: 'bank_charges' }))
  })

  it('previews the suspense journal for an unidentified receipt as Dr bank / Cr suspense', async () => {
    mockApi(routes(harriet, { [REC]: ok(makeRec()) }))
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Propose suspense journal' }))
    const dialog = screen.getByRole('dialog', { name: 'Propose suspense journal' })
    const lines = within(within(dialog).getByRole('region', { name: 'Journal lines that will be prepared' })).getAllByRole('row')
    expect(lines).toHaveLength(3)
    expect(lines[1]).toHaveTextContent('1010')
    expect(lines[1]).toHaveTextContent('Dr')
    expect(lines[1]).toHaveTextContent('£4,800.00')
    expect(lines[2]).toHaveTextContent('2900 Suspense')
    expect(lines[2]).toHaveTextContent('Cr')
    expect(lines[2]).toHaveTextContent('BT-1004')
  })

  it('offers each person only the actions the server allows: preparer submits, approver approves journals and signs off', async () => {
    const pendingAdjustment = { ...adjustment, allowed_actions: ['approve' as const, 'reject' as const] }
    const preparerView = makeRec({ adjustments: [{ ...adjustment }], allowed_actions: ['run_matching', 'manual_match', 'submit'] })
    const approverView = makeRec({
      status: 'pending_signoff',
      figures: finalFigures,
      unreconciled_difference_minor: 0,
      adjustments: [pendingAdjustment],
      exceptions: [],
      submitted_by: harrietRef,
      submitted_at: '2026-10-31T12:00:00Z',
      allowed_actions: ['sign_off', 'reject_signoff'],
    })

    mockApi(routes(harriet, { [REC]: ok(preparerView) }))
    const first = renderApp('/bank/reconciliations/7?entity=MCUK')
    expect(await screen.findByRole('button', { name: 'Submit for sign-off' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign off' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject sign-off' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve and post' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject journal' })).not.toBeInTheDocument()
    first.unmount()

    mockApi(routes(richard, { [REC]: ok(approverView) }))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    expect(await screen.findByRole('button', { name: 'Sign off' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject sign-off' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve and post' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject journal' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit for sign-off' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.getByTestId('signoff-blockers')).toHaveTextContent('1 adjustment journal awaiting approval')
  })

  it('approves an adjustment journal after a confirmation that lists its lines', async () => {
    let approved = false
    const view = makeRec({ status: 'in_progress', adjustments: [{ ...adjustment, allowed_actions: ['approve', 'reject'] }], allowed_actions: [] })
    const server = mockApi(
      routes(richard, {
        [REC]: ok(view),
        'POST /reconciliations/7/adjustments/11/approve': () => {
          approved = true
          return ok(view)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve and post' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve and post journal' })
    expect(within(dialog).getByRole('region', { name: 'Journal lines to be posted' })).toBeInTheDocument()
    expect(server.calls).not.toContain('POST /reconciliations/7/adjustments/11/approve')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))
    await waitFor(() => expect(approved).toBe(true))
  })

  it('asks for sign-off confirmation naming the difference, signs off, then shows the closed reconciliation read-only', async () => {
    const pending = makeRec({
      status: 'pending_signoff',
      figures: finalFigures,
      unreconciled_difference_minor: 0,
      exceptions: [],
      submitted_by: harrietRef,
      submitted_at: '2026-10-31T12:00:00Z',
      allowed_actions: ['sign_off', 'reject_signoff'],
    })
    const closed = makeRec({
      status: 'closed',
      figures: { ...finalFigures, is_snapshot: true },
      unreconciled_difference_minor: 0,
      exceptions: [],
      submitted_by: harrietRef,
      submitted_at: '2026-10-31T12:00:00Z',
      signed_off_by: richardRef,
      signed_off_at: '2026-10-31T13:00:00Z',
      allowed_actions: [],
    })
    let signed = false
    const server = mockApi(
      routes(richard, {
        [REC]: () => ok(signed ? closed : pending),
        'POST /reconciliations/7/sign-off': () => {
          signed = true
          return ok(closed)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Sign off' }))
    const dialog = screen.getByRole('dialog', { name: 'Sign off reconciliation' })
    expect(dialog).toHaveTextContent('The unreconciled difference is £0.00.')
    expect(dialog).toHaveTextContent('cannot be changed afterwards')
    expect(server.calls).not.toContain('POST /reconciliations/7/sign-off')
    await user.click(within(dialog).getByRole('button', { name: 'Sign off' }))

    expect(await screen.findByTestId('closed-note')).toHaveTextContent('closed and read-only')
    expect(screen.getByTestId('closed-note')).toHaveTextContent('prepared by Harriet Lowe and signed off by Richard Ashworth on 31 Oct 2026, 13:00 UTC')
    expect(screen.queryByRole('button', { name: 'Sign off' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create manual match' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.getByTestId('figure-unreconciled_difference_minor')).toHaveTextContent('£0.00 (reconciled)')
    expect(screen.getByTestId('figure-auto_matched_pairs')).toHaveTextContent('5')
    expect(screen.getByTestId('figure-bank_fees')).toHaveTextContent('2 rows, £140.00')
    expect(await screen.findByText('REC-UK-2026-0001 signed off and closed.')).toBeInTheDocument()
  })

  it('requires a reason to reject a sign-off', async () => {
    let sent: unknown
    const pending = makeRec({ status: 'pending_signoff', figures: finalFigures, unreconciled_difference_minor: 0, exceptions: [], allowed_actions: ['sign_off', 'reject_signoff'] })
    mockApi(
      routes(richard, {
        [REC]: ok(pending),
        'POST /reconciliations/7/reject-signoff': ({ body }) => {
          sent = body
          return ok(pending)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject sign-off' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject sign-off' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/reason/i)
    expect(sent).toBeUndefined()
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Fee journal not yet posted')
    await user.click(within(dialog).getByRole('button', { name: 'Reject sign-off' }))
    await waitFor(() => expect(sent).toEqual({ reason: 'Fee journal not yet posted' }))
  })

  it('tells the preparer when sign-off was rejected', async () => {
    mockApi(routes(harriet, { [REC]: ok(makeRec({ signoff_rejection: { reason: 'Fee journal not yet posted', rejected_by: richardRef, rejected_at: '2026-10-31T14:00:00Z' } })) }))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    expect(await screen.findByTestId('signoff-rejection')).toHaveTextContent('Sign-off was rejected by Richard Ashworth')
    expect(screen.getByTestId('signoff-rejection')).toHaveTextContent('Fee journal not yet posted')
  })

  it('shows the restricted state, and makes no request, without bank.read', async () => {
    const server = mockApi(routes(noBank))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    const restricted = await screen.findByTestId('restricted-state')
    expect(restricted).toHaveTextContent('Access to reconciliations is restricted')
    expect(restricted).toHaveTextContent('bank.read')
    expect(server.calls.some((call) => call.includes('/reconciliations'))).toBe(false)
  })

  it('shows an error with retry when the reconciliation cannot load', async () => {
    let attempts = 0
    mockApi(
      routes(harriet, {
        [REC]: () => {
          attempts += 1
          return attempts === 1 ? fail(500, 'server_error', 'The bank service is busy.') : ok(makeRec())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations/7?entity=MCUK')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load reconciliation')
    await user.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('figure-statement_closing_balance_minor')).toBeInTheDocument()
  })

  it('does not show a reconciliation of another entity', async () => {
    mockApi(routes(harriet, { [REC]: ok(makeRec({ company_id: 2 })) }))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    expect(await screen.findByTestId('wrong-entity')).toHaveTextContent('This reconciliation belongs to another entity')
    expect(screen.queryByRole('button', { name: 'Submit for sign-off' })).not.toBeInTheDocument()
  })
})

// ---- Lists, accounts, group view ------------------------------------------------------------------------------

describe('bank pages', () => {
  it('asks for an entity in the group view', async () => {
    const group = makeMe(7, 'helen.carter', 'Helen Carter', ['bank.read'], true)
    const server = mockApi(routes(group))
    renderApp('/bank?entity=GROUP')
    expect(await screen.findByRole('heading', { name: 'Choose an entity' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /MIEG - Marrenby Europe/ })).toHaveAttribute('href', '/bank/accounts?entity=MIEG')
    expect(server.calls.some((call) => call.includes('/bank-accounts'))).toBe(false)
  })

  it('lists bank accounts with a synthetic label and their ledger balance', async () => {
    mockApi(routes(harriet, { 'GET /bank-accounts?company_id=1': ok(page([accountSummary])) }))
    renderApp('/bank?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'MCUK bank accounts' })
    expect(within(table).getByRole('link', { name: 'BA-UK-GBP-01' })).toHaveAttribute('href', '/bank/accounts/1?entity=MCUK')
    expect(table).toHaveTextContent('Synthetic Bank plc (demo)')
    expect(table).toHaveTextContent('SYN-****0481')
    expect(table).toHaveTextContent('£3,212,534.26')
    expect(table).toHaveTextContent('30 Sep 2026')
    expect(screen.getByText(/synthetic demonstration data/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Add a bank account' })).toBeInTheDocument()
  })

  it('shows empty and error states for bank accounts', async () => {
    mockApi(routes(harriet, { 'GET /bank-accounts?company_id=1': ok(page([])) }))
    const view = renderApp('/bank/accounts?entity=MCUK')
    expect(await screen.findByText('No bank accounts in MCUK yet')).toBeInTheDocument()
    view.unmount()
    mockApi(routes(harriet, { 'GET /bank-accounts?company_id=1': fail(500, 'server_error', 'busy') }))
    renderApp('/bank/accounts?entity=MCUK')
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load bank accounts')
  })

  it('shows the matching rules with this account\'s parameters, read-only, and the CSV mappings', async () => {
    mockApi(routes(harriet, { 'GET /bank-accounts/1': ok(accountDetail) }))
    renderApp('/bank/accounts/1?entity=MCUK')
    const rules = await screen.findByRole('list', { name: 'Matching rules R0 to R5' })
    expect(within(rules).getAllByRole('listitem')).toHaveLength(6)
    expect(screen.getByTestId('rule-tolerance')).toHaveTextContent('3 calendar days')
    expect(screen.getByTestId('rule-keywords')).toHaveTextContent('FEE, CHARGE')
    expect(rules).toHaveTextContent('6500 Bank charges')
    expect(rules).toHaveTextContent('2900 Suspense')
    expect(within(rules).queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: `Edit mapping ${mapping.name}` })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add a mapping' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Edit bank account' })).toBeInTheDocument()
  })

  it('hides mapping and edit controls when the server does not allow them', async () => {
    mockApi(routes(richard, { 'GET /bank-accounts/1': ok({ ...accountDetail, allowed_actions: [] }) }))
    renderApp('/bank/accounts/1?entity=MCUK')
    await screen.findByRole('list', { name: 'Matching rules R0 to R5' })
    expect(screen.queryByRole('button', { name: 'Add a mapping' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Edit bank account' })).not.toBeInTheDocument()
  })

  it('creates a CSV mapping with debit and credit columns', async () => {
    let sent: unknown
    mockApi(
      routes(harriet, {
        'GET /bank-accounts/1': ok(accountDetail),
        'POST /bank-accounts/1/mappings': ({ body }) => {
          sent = body
          return { status: 201, body: { ...mapping, id: 4 } }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/accounts/1?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Add a mapping' }))
    const dialog = screen.getByRole('dialog', { name: 'Add a CSV mapping' })
    await user.click(within(dialog).getByRole('button', { name: 'Save mapping' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter a name for the mapping.')
    await user.type(within(dialog).getByLabelText(/^Mapping name/), 'Split columns')
    await user.type(within(dialog).getByLabelText(/^Transaction ID column/), 'ID')
    await user.type(within(dialog).getByLabelText(/^Date column/), 'Posted')
    await user.type(within(dialog).getByLabelText(/^Reference column/), 'Narrative')
    await user.click(within(dialog).getByRole('radio', { name: /Separate debit and credit columns/ }))
    await user.type(within(dialog).getByLabelText(/^Debit column/), 'Paid out')
    await user.type(within(dialog).getByLabelText(/^Credit column/), 'Paid in')
    await user.click(within(dialog).getByRole('button', { name: 'Save mapping' }))
    await waitFor(() =>
      expect(sent).toEqual({
        name: 'Split columns',
        has_header: true,
        delimiter: ',',
        date_format: 'YYYY-MM-DD',
        col_bank_txn_id: 'ID',
        col_date: 'Posted',
        col_reference: 'Narrative',
        col_amount: null,
        col_debit: 'Paid out',
        col_credit: 'Paid in',
      }),
    )
  })

  it('lists statements with a start-reconciliation button where none has been started', async () => {
    const started = { ...statementSummary, id: 6, statement_reference: 'STMT-2026-09', reconciliation: { id: 4, session_number: 'REC-UK-2026-0000', status: 'closed' as const } }
    mockApi(routes(harriet, { 'GET /bank-statements?company_id=1&limit=25&offset=0': ok(page([statementSummary, started])) }))
    renderApp('/bank/statements?entity=MCUK')
    expect(await screen.findByRole('button', { name: 'Start reconciliation for STMT-2026-10' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'REC-UK-2026-0000' })).toHaveAttribute('href', '/bank/reconciliations/4?entity=MCUK')
    expect(screen.getByRole('link', { name: 'Import a statement' })).toBeInTheDocument()
  })

  it('lists reconciliations and filters by status', async () => {
    const summary = { ...makeRec(), rows: undefined }
    const server = mockApi(
      routes(richard, {
        'GET /reconciliations?company_id=1&limit=25&offset=0': ok(page([summary])),
        'GET /reconciliations?company_id=1&status=closed&limit=25&offset=0': ok(page([])),
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/reconciliations?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Reconciliations' })
    expect(within(table).getByRole('link', { name: 'REC-UK-2026-0001' })).toHaveAttribute('href', '/bank/reconciliations/7?entity=MCUK')
    expect(table).toHaveTextContent('In progress')
    expect(table).toHaveTextContent('£4,660.00')
    await user.selectOptions(screen.getByLabelText('Status'), 'closed')
    expect(await screen.findByText('No reconciliations with this status')).toBeInTheDocument()
    expect(server.calls).toContain('GET /reconciliations?company_id=1&status=closed&limit=25&offset=0')
  })
})

// ---- Suspense -----------------------------------------------------------------------------------------------------

const SUSPENSE = 'GET /suspense-items?company_id=1&limit=25&offset=0'

describe('suspense register', () => {
  it('lists items with their age and prepares a clearance that names an account, a date and a reason', async () => {
    let sent: unknown
    mockApi(
      routes(harriet, {
        [SUSPENSE]: ok(page([suspenseItem])),
        'POST /suspense-items/31/clearance': ({ body }) => {
          sent = body
          return ok({ ...suspenseItem, status: 'pending_clearance', allowed_actions: [] })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/suspense?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Suspense items' })
    expect(table).toHaveTextContent('BT-1004')
    expect(table).toHaveTextContent('17 days')
    expect(table).toHaveTextContent('£4,800.00')
    expect(table).toHaveTextContent('money in')
    expect(within(table).getByRole('link', { name: 'BK-UK-2026-10-0002' })).toHaveAttribute('href', '/gl/journals/950?entity=MCUK')

    await user.click(within(table).getByRole('button', { name: 'Clear to account for BT-1004' }))
    const dialog = screen.getByRole('dialog', { name: 'Clear BT-1004 to an account' })
    await user.type(within(dialog).getByLabelText(/^Account to clear to/), '2900')
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Payer identified from remittance')
    await user.click(within(dialog).getByRole('button', { name: 'Prepare clearance' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('other than 2900')
    expect(sent).toBeUndefined()

    await user.clear(within(dialog).getByLabelText(/^Account to clear to/))
    await user.type(within(dialog).getByLabelText(/^Account to clear to/), '1100')
    await user.click(within(dialog).getByRole('button', { name: 'Prepare clearance' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('customer code')
    await user.type(within(dialog).getByLabelText(/^Customer code/), 'CUS-UK-HARBOUR')
    await user.click(within(dialog).getByRole('button', { name: 'Prepare clearance' }))
    await waitFor(() => expect(sent).toEqual({ account_code: '1100', counterparty_type: 'customer', counterparty_code: 'CUS-UK-HARBOUR', gl_date: '2026-11-01', reason: 'Payer identified from remittance' }))
  })

  it('gives the approver approve and reject, not the preparer\'s clear action', async () => {
    let approved = false
    const pending = {
      ...suspenseItem,
      status: 'pending_clearance' as const,
      allowed_actions: ['approve_clearance' as const, 'reject_clearance' as const],
      clearance: {
        account: { id: 11, code: '1100', name: 'Trade receivables' },
        counterparty_type: 'customer' as const,
        counterparty_code: 'CUS-UK-HARBOUR',
        gl_date: '2026-11-01',
        reason: 'Payer identified from remittance',
        prepared_by: harrietRef,
        prepared_at: '2026-11-02T09:00:00Z',
        approved_by: null,
        approved_at: null,
        journal: null,
      },
    }
    mockApi(
      routes(richard, {
        [SUSPENSE]: ok(page([pending])),
        'POST /suspense-items/31/clearance/approve': () => {
          approved = true
          return ok({ ...pending, status: 'cleared', allowed_actions: [] })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/suspense?entity=MCUK')
    expect(await screen.findByRole('button', { name: 'Approve clearance of BT-1004' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject clearance of BT-1004' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Clear to account/ })).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Suspense items' })).toHaveTextContent('Prepared by Harriet Lowe')
    await user.click(screen.getByRole('button', { name: 'Approve clearance of BT-1004' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve clearance' })
    expect(dialog).toHaveTextContent('1100 Trade receivables')
    await user.click(within(dialog).getByRole('button', { name: 'Approve clearance' }))
    await waitFor(() => expect(approved).toBe(true))
  })

  it('says plainly when nothing is in suspense', async () => {
    mockApi(routes(harriet, { [SUSPENSE]: ok(page([])) }))
    renderApp('/bank/suspense?entity=MCUK')
    expect(await screen.findByText('Nothing in suspense in MCUK')).toBeInTheDocument()
  })
})

// ---- Balance sheet reconciliations ------------------------------------------------------------------------------

const PERIOD = companies[0]?.current_period?.id ?? 0
const BSR = `GET /balance-sheet-reconciliations?company_id=1&period_id=${PERIOD}`

const bsrRow = (code: string, name: string, extra: Partial<BsrRow> = {}): BsrRow => ({
  account: { id: Number(code), code, name, account_type: 'asset' },
  gl_balance_minor: 100000,
  support_source: 'manual',
  supporting_balance_minor: null,
  difference_minor: null,
  currency_code: 'GBP',
  support_note: null,
  reconciliation: null,
  allowed_actions: [],
  ...extra,
})

const prepared = (id: number, difference: number) => ({
  id,
  status: 'prepared' as const,
  gl_balance_minor: 100000,
  supporting_balance_minor: 100000 - difference,
  difference_minor: difference,
  explanation: 'Per the supporting schedule',
  prepared_by: harrietRef,
  prepared_at: '2026-11-03T09:00:00Z',
  reviewed_by: null,
  reviewed_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
})

const overview = (rows: BsrRow[]): BsrOverview => ({ company_id: 1, period: { id: PERIOD, name: 'Nov 2026', start_date: '2026-11-01', end_date: '2026-11-30', status: 'open' }, rows })

describe('balance sheet reconciliations', () => {
  const periodRoutes = { 'GET /financial-periods?company_id=1': ok(makePeriods(1, 2026)) }

  it('disables Review while the difference is not nil and enables it at nil', async () => {
    let reviewed: string | undefined
    mockApi(
      routes(richard, {
        ...periodRoutes,
        [BSR]: ok(
          overview([
            bsrRow('1300', 'Prepayments', { supporting_balance_minor: 95000, difference_minor: 5000, reconciliation: prepared(1, 5000), allowed_actions: ['review', 'reject'] }),
            bsrRow('1400', 'Accrued income', { supporting_balance_minor: 100000, difference_minor: 0, reconciliation: prepared(2, 0), allowed_actions: ['review', 'reject'] }),
          ]),
        ),
        'POST /balance-sheet-reconciliations/2/review': () => {
          reviewed = 'yes'
          return ok({ ...prepared(2, 0), status: 'reviewed' })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/balance-sheet?entity=MCUK')
    const off = await screen.findByRole('button', { name: 'Review reconciliation of 1300' })
    expect(off).toBeDisabled()
    expect(off).toHaveAccessibleDescription('Review needs a difference of £0.00.')
    expect(screen.getByTestId('difference-1300')).toHaveTextContent('£50.00')
    const on = screen.getByRole('button', { name: 'Review reconciliation of 1400' })
    expect(on).toBeEnabled()
    await user.click(on)
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Review' }))
    await waitFor(() => expect(reviewed).toBe('yes'))
  })

  it('prepares a manual-source reconciliation with a figure and an explanation', async () => {
    let sent: unknown
    mockApi(
      routes(harriet, {
        ...periodRoutes,
        [BSR]: ok(overview([bsrRow('1300', 'Prepayments', { allowed_actions: ['prepare'] }), bsrRow('1100', 'Trade receivables', { support_source: 'sub_ledger', supporting_balance_minor: 100000, difference_minor: 0, allowed_actions: ['prepare'] })])),
        'POST /balance-sheet-reconciliations': ({ body }) => {
          sent = body
          return { status: 201, body: prepared(3, 0) }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/bank/balance-sheet?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Prepare reconciliation of 1300' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Prepare for review' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter an amount.')
    await user.type(within(dialog).getByLabelText(/^Supporting balance/), '1,000.00')
    await user.type(within(dialog).getByLabelText(/^Explanation/), 'Insurance prepaid to March')
    await user.click(within(dialog).getByRole('button', { name: 'Prepare for review' }))
    await waitFor(() => expect(sent).toEqual({ company_id: 1, period_id: PERIOD, account_code: '1300', supporting_balance_minor: 100000, explanation: 'Insurance prepaid to March' }))
  })

  it('takes the supporting balance from the source for a sub-ledger account (no figure is typed)', async () => {
    mockApi(routes(harriet, { ...periodRoutes, [BSR]: ok(overview([bsrRow('1100', 'Trade receivables', { support_source: 'sub_ledger', supporting_balance_minor: 100000, difference_minor: 0, allowed_actions: ['prepare'] })])) }))
    const user = userEvent.setup()
    renderApp('/bank/balance-sheet?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Prepare reconciliation of 1100' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).queryByLabelText(/^Supporting balance/)).not.toBeInTheDocument()
    expect(dialog).toHaveTextContent('Supporting balance from sub-ledger')
  })

  it('shows a restricted state without any balance sheet permission', async () => {
    const server = mockApi(routes(noBank, periodRoutes))
    renderApp('/bank/balance-sheet?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
    expect(server.calls.some((call) => call.includes('balance-sheet-reconciliations'))).toBe(false)
  })
})

// ---- Accessibility: names contain visible text; restricted codes wrap ------------------------------------------

function expectNamesContainVisibleText(root: HTMLElement) {
  const buttons = Array.from(root.querySelectorAll('button[aria-label]'))
  expect(buttons.length).toBeGreaterThan(0)
  for (const button of buttons) {
    const visible = (button.textContent ?? '').trim().toLowerCase()
    const name = (button.getAttribute('aria-label') ?? '').toLowerCase()
    if (visible !== '') expect(name, `aria-label "${name}" must contain the visible text "${visible}"`).toContain(visible)
  }
}

describe('accessible names and wrapping', () => {
  it('workspace buttons have accessible names that contain their visible text', async () => {
    const manual = { ...makeRec().matches[0]!, id: 9, rule: 'manual' as const, match_type: 'manual' as const, reason: 'same receipt', allowed_actions: ['reverse' as const] }
    mockApi(routes(harriet, { [REC]: ok(makeRec({ matches: [...makeRec().matches, manual], adjustments: [adjustment] })) }))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    await screen.findByTestId('statement-rows')
    expectNamesContainVisibleText(document.body)
    expect(screen.getByRole('button', { name: 'Confirm match for row 4' })).toHaveTextContent('Confirm match')
    expect(screen.getByRole('button', { name: 'Reject proposal for row 4' })).toHaveTextContent('Reject proposal')
    expect(screen.getByRole('button', { name: 'Undo match 9, manual match' })).toHaveTextContent('Undo match')
  })

  it('suspense and balance sheet buttons have accessible names that contain their visible text', async () => {
    const pending = { ...suspenseItem, status: 'pending_clearance' as const, allowed_actions: ['prepare_clearance' as const, 'approve_clearance' as const, 'reject_clearance' as const] }
    mockApi(routes(richard, { [SUSPENSE]: ok(page([pending])) }))
    const view = renderApp('/bank/suspense?entity=MCUK')
    await screen.findByRole('button', { name: 'Clear to account for BT-1004' })
    expectNamesContainVisibleText(document.body)
    view.unmount()
    mockApi(
      routes(richard, {
        'GET /financial-periods?company_id=1': ok(makePeriods(1, 2026)),
        [BSR]: ok(overview([bsrRow('1300', 'Prepayments', { supporting_balance_minor: 100000, difference_minor: 0, reconciliation: prepared(1, 0), allowed_actions: ['prepare', 'review', 'reject'] })])),
      }),
    )
    renderApp('/bank/balance-sheet?entity=MCUK')
    await screen.findByRole('button', { name: 'Review reconciliation of 1300' })
    expectNamesContainVisibleText(document.body)
  })

  it('lets the restricted-state permission codes wrap, each in its own element', async () => {
    mockApi(routes(noBank, { 'GET /financial-periods?company_id=1': ok(makePeriods(1, 2026)) }))
    renderApp('/bank/balance-sheet?entity=MCUK')
    const restricted = await screen.findByTestId('restricted-state')
    const codes = Array.from(restricted.querySelectorAll('.code'))
    expect(codes.map((code) => code.textContent)).toEqual(['bank.read', 'gl.account_recs.prepare', 'gl.account_recs.review'])
    for (const code of codes) expect((code as HTMLElement).style.overflowWrap).toBe('anywhere')
    expect(restricted).toHaveTextContent('bank.read or gl.account_recs.prepare or gl.account_recs.review')
  })

  it('shows the row total when only a statement row is selected', async () => {
    mockApi(routes(harriet, { [REC]: ok(makeRec()) }))
    renderApp('/bank/reconciliations/7?entity=MCUK')
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Select statement row 5 BT-1004' }))
    expect(screen.getByTestId('match-totals')).toHaveTextContent('Statement rows £4,800.00, ledger lines £0.00. Difference £4,800.00: the totals do not agree.')
  })
})
