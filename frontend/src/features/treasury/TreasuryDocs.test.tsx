import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { page } from '../../test/apFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { CustomerInvoiceSummary, CustomerSummary } from '../../types/ar'
import type { RealisedFxRegister } from '../../types/treasury'
import {
  approver,
  bankAccount,
  contract,
  contractSummary,
  felixRef,
  fxSummary,
  fxTransaction,
  gbpBank,
  gbpBank2,
  intercompany,
  noTreasury,
  readOnly,
  tessaRef,
  treasurer,
  usdBank,
} from './treasuryFixtures'

const today = new Date().toISOString().slice(0, 10)
const monthStart = `${today.slice(0, 7)}-01`

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

const currencies = [
  { code: 'GBP', name: 'Pound sterling', symbol: '£', minor_units: 2, functional_for: [] },
  { code: 'USD', name: 'US dollar', symbol: '$', minor_units: 2, functional_for: [] },
]

const customer: CustomerSummary = {
  id: 8,
  company_id: 1,
  code: 'CUS-DEMO',
  name: 'Demo Customer BV',
  country_code: 'NL',
  currency_code: 'USD',
  payment_terms_days: 30,
  credit_limit_minor: null,
  is_active: true,
  allowed_actions: [],
  created_at: '2025-01-01T00:00:00Z',
  updated_at: '2025-01-01T00:00:00Z',
}

const invoice = (id: number, number: string, gross: number, extra: Partial<CustomerInvoiceSummary> = {}) =>
  ({ id, company_id: 1, invoice_number: number, customer: { id: 8, code: 'CUS-DEMO', name: 'Demo Customer BV' }, invoice_date: '2025-07-01', currency_code: 'USD', gross_minor: gross, status: 'approved', ...extra }) as CustomerInvoiceSummary

// ---- Contracts -----------------------------------------------------------------------------------------------------------------

describe('contracts', () => {
  it('lists contracts with value, signing rate and milestones invoiced', async () => {
    mockApi(routes(readOnly, { 'GET /contracts?company_id=1&limit=25&offset=0': ok(page([contractSummary])) }))
    renderApp('/treasury/contracts?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Customer contracts' })
    expect(within(table).getByRole('link', { name: 'CT-UK-2025-900' })).toHaveAttribute('href', '/treasury/contracts/4?entity=MCUK')
    expect(table).toHaveTextContent('USD 10,000.00')
    expect(table).toHaveTextContent('0.7700')
    expect(table).toHaveTextContent('0 of 2')
    expect(screen.queryByRole('link', { name: /Register a contract/ })).not.toBeInTheDocument()
  })

  it('is empty in words', async () => {
    mockApi(routes(readOnly, { 'GET /contracts?company_id=1&limit=25&offset=0': ok(page([])) }))
    renderApp('/treasury/contracts?entity=MCUK')
    expect(await screen.findByText('No contracts yet')).toBeInTheDocument()
  })

  it('is restricted without contracts.read and never asks the server', async () => {
    const api = mockApi(routes(noTreasury))
    renderApp('/treasury/contracts?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('contracts.read')
    expect(api.calls.some((call) => call.startsWith('GET /contracts'))).toBe(false)
  })

  async function fillContract(user: ReturnType<typeof userEvent.setup>) {
    await user.type(await screen.findByLabelText(/^Contract number/), 'CT-UK-2025-901')
    await user.selectOptions(screen.getByLabelText(/^Customer/), '8')
    await user.type(screen.getByLabelText(/^Title/), 'Demo works')
    await user.type(screen.getByLabelText(/^Contract value/), '10,000.00')
    fireEvent.change(screen.getByLabelText(/^Signed on/), { target: { value: '2025-06-02' } })
    await user.type(screen.getByLabelText(/^Milestone 1 code/), 'A1')
    await user.type(screen.getByLabelText(/^Milestone 1 description/), 'First stage')
    await user.type(screen.getByLabelText(/^Milestone 1 share/), '40')
    await user.type(screen.getByLabelText(/^Milestone 1 amount/), '4,000.00')
    await user.click(screen.getByRole('button', { name: 'Add a milestone' }))
    await user.type(screen.getByLabelText(/^Milestone 2 code/), 'A2')
    await user.type(screen.getByLabelText(/^Milestone 2 description/), 'Second stage')
    await user.type(screen.getByLabelText(/^Milestone 2 share/), '50')
    await user.type(screen.getByLabelText(/^Milestone 2 amount/), '5,000.00')
  }

  const formRoutes = (extra: Record<string, Handler> = {}) =>
    routes(treasurer, {
      'GET /customers?company_id=1&limit=100&offset=0': ok(page([customer])),
      'GET /projects?company_id=1': ok([]),
      'GET /currencies': ok(currencies),
      ...extra,
    })

  it('shows running totals, refuses amounts or shares that do not add up, and sends nothing', async () => {
    const api = mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await fillContract(user)

    expect(screen.getByTestId('amounts-total')).toHaveTextContent('USD 9,000.00')
    expect(screen.getByTestId('amounts-total')).toHaveTextContent('they do not agree yet')
    expect(screen.getByTestId('shares-total')).toHaveTextContent('90.00%')
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('The milestone amounts must add up to the contract value.')
    expect(summary).toHaveTextContent('The milestone shares must add up to 100.00.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('registers the contract with milestones as minor units and 2 dp shares, then opens it', async () => {
    let body: Record<string, unknown> | undefined
    mockApi(
      formRoutes({
        'POST /contracts': ({ body: sent }) => {
          body = sent as Record<string, unknown>
          return { status: 201, body: contract }
        },
        'GET /contracts/4': ok(contract),
        [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(fxSummary),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await fillContract(user)
    await user.clear(screen.getByLabelText(/^Milestone 2 share/))
    await user.type(screen.getByLabelText(/^Milestone 2 share/), '60')
    await user.clear(screen.getByLabelText(/^Milestone 2 amount/))
    await user.type(screen.getByLabelText(/^Milestone 2 amount/), '6,000.00')
    expect(screen.getByTestId('amounts-total')).toHaveTextContent('they agree')
    await user.click(screen.getByRole('button', { name: 'Register contract' }))

    expect(await screen.findByTestId('contract-number')).toHaveTextContent('CT-UK-2025-900')
    expect(body).toEqual({
      company_id: 1,
      contract_number: 'CT-UK-2025-901',
      customer_id: 8,
      project_id: null,
      title: 'Demo works',
      currency_code: 'USD',
      contract_value_minor: 1_000_000,
      signed_on: '2025-06-02',
      billing_basis: 'milestones',
      retention_rate: '0.00',
      retention_release_1_share: '50.00',
      defects_period_months: 12,
      milestones: [
        { code: 'A1', description: 'First stage', share_percent: '40.00', amount_minor: 400_000 },
        { code: 'A2', description: 'Second stage', share_percent: '60.00', amount_minor: 600_000 },
      ],
    })
  })

  it('refuses a malformed contract number and a currency with too many decimals', async () => {
    const api = mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await user.type(await screen.findByLabelText(/^Contract number/), 'CT-7')
    await user.type(screen.getByLabelText(/^Contract value/), '10.005')
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Use the form CT-UK-2026-001')
    expect(summary).toHaveTextContent('Use at most 2 decimal places.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('shows all 17 figures labelled in plain English, each with its own test id, and states the unbilled movement is not posted', async () => {
    mockApi(routes(readOnly, { 'GET /contracts/4': ok({ ...contract, allowed_actions: [] }), [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(fxSummary) }))
    renderApp('/treasury/contracts/4?entity=MCUK')

    expect(await screen.findByTestId('fx-summary')).toBeInTheDocument()
    expect(document.querySelectorAll('[data-testid^="figure-"]')).toHaveLength(17)
    expect(screen.getByTestId('signing-rate')).toHaveTextContent('0.7700')
    const figure = (key: string) => screen.getByTestId(`figure-${key}`)
    expect(figure('contract_value_eur_minor')).toHaveTextContent('Contract value (USD)')
    expect(figure('contract_value_eur_minor')).toHaveTextContent('USD 1,111.00')
    expect(figure('contract_gbp_at_signing_reference_minor')).toHaveTextContent('£2,222.00')
    expect(figure('m1_invoiced_eur_minor')).toHaveTextContent('USD 3,333.00')
    expect(figure('m1_invoiced_gbp_minor')).toHaveTextContent('£4,444.00')
    expect(figure('receipt_eur_minor')).toHaveTextContent('USD 5,555.00')
    expect(figure('receipt_gbp_at_0_8710_minor')).toHaveTextContent('£6,666.00')
    expect(figure('debtor_cleared_at_carrying_rate_minor')).toHaveTextContent('£7,777.00')
    expect(figure('realised_fx_minor')).toHaveTextContent('Loss of £88.00')
    expect(figure('open_debtor_at_31_oct_eur_minor')).toHaveTextContent('USD 9,999.00')
    expect(figure('open_debtor_carrying_before_revaluation_minor')).toHaveTextContent('£1,010.10')
    expect(figure('open_debtor_revalued_at_0_8725_minor')).toHaveTextContent('£1,212.10')
    expect(figure('unrealised_fx_on_debtor_minor')).toHaveTextContent('Gain of £13.00')
    expect(figure('unbilled_contract_value_eur_minor')).toHaveTextContent('USD 1,414.00')
    expect(figure('unbilled_exposure_at_signing_rate_minor')).toHaveTextContent('£1,515.00')
    expect(figure('unbilled_exposure_at_closing_rate_minor')).toHaveTextContent('£1,616.00')
    const movement = figure('fx_movement_on_unbilled_exposure_since_signing_not_posted_minor')
    expect(movement).toHaveTextContent('Gain of £17.00')
    expect(movement).toHaveTextContent('Not posted: no journal line carries it')
    expect(figure('recognised_fx_from_contract_in_october_minor')).toHaveTextContent('Loss of £75.00')
    expect(screen.queryByRole('button', { name: /Link invoice/ })).not.toBeInTheDocument()
  })

  it('links an approved invoice of the same customer, currency and amount to a milestone', async () => {
    let linked: unknown
    let done = false
    const linkedContract = { ...contract, milestones_linked_count: 1, milestones: [{ ...(contract.milestones[0] as object), customer_invoice: { id: 55, invoice_number: 'INV-DEMO-0042', gross_minor: 400_000, status: 'approved' }, linked_by: tessaRef, linked_at: '2025-07-02T09:00:00Z' }, contract.milestones[1]] }
    mockApi(
      routes(treasurer, {
        'GET /contracts/4': () => ok(done ? linkedContract : contract),
        [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(fxSummary),
        'GET /customer-invoices?company_id=1&status=approved&customer_code=CUS-DEMO&limit=100&offset=0': ok(
          page([invoice(55, 'INV-DEMO-0042', 400_000), invoice(56, 'INV-DEMO-0043', 123_456), invoice(57, 'INV-DEMO-0044', 400_000, { currency_code: 'GBP' }), invoice(58, 'INV-OTHER-1', 400_000, { customer: { id: 9, code: 'CUS-OTHER', name: 'Other' } })]),
        ),
        'POST /contracts/4/milestones/41/link-invoice': ({ body }) => {
          linked = body
          done = true
          return ok(linkedContract)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/contracts/4?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Link invoice to milestone A1' }))
    const dialog = screen.getByRole('dialog', { name: 'Link an invoice to milestone A1' })
    const select = await within(dialog).findByLabelText(/^Invoice/)
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['Choose an invoice', 'INV-DEMO-0042, dated 01 Jul 2025'])
    await user.click(within(dialog).getByRole('button', { name: 'Link invoice' }))
    expect(await within(dialog).findByText('Choose the invoice to link.')).toBeInTheDocument()
    expect(linked).toBeUndefined()
    await user.selectOptions(select, '55')
    await user.click(within(dialog).getByRole('button', { name: 'Link invoice' }))
    await waitFor(() => expect(linked).toEqual({ customer_invoice_id: 55 }))
    expect(await screen.findByRole('link', { name: 'INV-DEMO-0042' })).toHaveAttribute('href', '/ar/invoices/55?entity=MCUK')
    expect(screen.queryByRole('button', { name: 'Link invoice to milestone A1' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Link invoice to milestone A2' })).toBeInTheDocument()
  })

  it('says so when no invoice matches the milestone', async () => {
    mockApi(
      routes(treasurer, {
        'GET /contracts/4': ok(contract),
        [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(fxSummary),
        'GET /customer-invoices?company_id=1&status=approved&customer_code=CUS-DEMO&limit=100&offset=0': ok(page([invoice(56, 'INV-DEMO-0043', 123_456)])),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/contracts/4?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Link invoice to milestone A2' }))
    expect(await screen.findByText(/No approved invoice of Demo Customer BV in USD matches the milestone amount/)).toBeInTheDocument()
  })

  it('names the missing rate when the summary cannot be worked out', async () => {
    mockApi(routes(readOnly, { 'GET /contracts/4': ok(contract), [`GET /contracts/4/fx-summary?as_at=${today}`]: fail(422, 'rate_not_found', 'No USDGBP rate for the as-at date.') }))
    renderApp('/treasury/contracts/4?entity=MCUK')
    expect(await screen.findByRole('alert')).toHaveTextContent('No USDGBP rate for the as-at date.')
  })
})

// ---- FX transactions ------------------------------------------------------------------------------------------------------------

describe('FX transactions list and register', () => {
  const register: RealisedFxRegister = {
    company_id: 1,
    date_from: monthStart,
    date_to: today,
    functional_currency: 'GBP',
    rows: [
      { journal: { id: 70, journal_number: 'AP-UK-2026-01-0003' }, journal_line_number: 3, gl_date: '2026-01-10', settlement_kind: 'ap_payment', settlement_id: 4, settlement_number: 'PAY-DEMO-1', document_number: 'DS-0042', counterparty_code: 'SUP-DEMO-9', currency_code: 'USD', transaction_amount_minor: 100_000, carrying_cleared_minor: 78_000, functional_settled_minor: 79_000, realised_fx_minor: -1_000, direction: 'loss', traced: true },
      { journal: { id: 71, journal_number: 'AR-UK-2026-01-0004' }, journal_line_number: 2, gl_date: '2026-01-11', settlement_kind: 'ar_receipt', settlement_id: 6, settlement_number: 'RCT-DEMO-2', document_number: 'INV-DEMO-0042', counterparty_code: 'CUS-DEMO', currency_code: 'USD', transaction_amount_minor: 50_000, carrying_cleared_minor: 38_500, functional_settled_minor: 39_000, realised_fx_minor: 500, direction: 'gain', traced: true },
    ],
    register_total_minor: -500,
    ledger_7100_movement_minor: -500,
    agrees: true,
  }
  const listRoutes = (reg: RealisedFxRegister) => ({
    'GET /fx-transactions?company_id=1&limit=25&offset=0': ok(page([{ ...fxTransaction, journal_lines: undefined }])),
    [`GET /fx-realised?company_id=1&date_from=${monthStart}&date_to=${today}`]: ok(reg),
  })

  it('lists transactions and shows the realised FX register with its total and the ledger 7100 check', async () => {
    mockApi(routes(readOnly, listRoutes(register)))
    renderApp('/treasury/transactions?entity=MCUK')

    const list = await screen.findByRole('region', { name: 'FX transactions' })
    expect(within(list).getByRole('link', { name: 'FXT-UK-2026-0900' })).toHaveAttribute('href', '/treasury/transactions/8?entity=MCUK')
    expect(list).toHaveTextContent('Loss of £50.00')
    expect(list).toHaveTextContent('Awaiting approval')
    const table = await screen.findByRole('region', { name: 'Realised FX register table' })
    expect(table).toHaveTextContent('Loss of £10.00')
    expect(table).toHaveTextContent('Gain of £5.00')
    expect(table).toHaveTextContent('Supplier payment')
    expect(within(table).getByRole('link', { name: 'RCT-DEMO-2' })).toHaveAttribute('href', '/ar/receipts/6?entity=MCUK')
    expect(screen.getByTestId('register-total')).toHaveTextContent('Loss of £5.00')
    expect(screen.getByTestId('ledger-7100')).toHaveTextContent('Loss of £5.00')
    expect(screen.getByTestId('register-check')).toHaveTextContent('The register agrees to the ledger.')
  })

  it('says plainly when the register does not agree to the ledger', async () => {
    mockApi(routes(readOnly, listRoutes({ ...register, ledger_7100_movement_minor: -900, agrees: false })))
    renderApp('/treasury/transactions?entity=MCUK')
    expect(await screen.findByTestId('register-check')).toHaveTextContent('does NOT agree')
  })
})

describe('new FX transaction', () => {
  const accountRoutes = (extra: Record<string, Handler> = {}) =>
    routes(treasurer, { 'GET /bank-accounts?company_id=1': ok(page([gbpBank, usdBank, gbpBank2, bankAccount(14, 'BA-UK-EUR-77', 'EUR', '1020', 0, { is_active: false })])), ...extra })
  const usdRate = `GET /exchange-rates?from=USD&to=GBP&date_from=${today}&date_to=${today}&limit=1&offset=0`
  const rateReply = (rate: string) => ok(page([{ id: 1, from_currency: 'USD', to_currency: 'GBP', rate_date: today, rate, rate_type: 'daily', source: 'synthetic_demo', is_synthetic: true, created_by: null }]))

  it('previews the journal and the realised FX in the browser, then prepares it', async () => {
    let body: unknown
    mockApi(
      accountRoutes({
        [usdRate]: rateReply('0.7850'),
        'POST /fx-transactions': ({ body: sent }) => {
          body = sent
          return { status: 201, body: fxTransaction }
        },
        'GET /fx-transactions/8': ok(fxTransaction),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/transactions/new?entity=MCUK')

    const sell = await screen.findByLabelText(/^Sell from/)
    expect(within(sell).queryByRole('option', { name: /BA-UK-EUR-77/ })).not.toBeInTheDocument() // inactive accounts are not offered
    await user.selectOptions(sell, '11')
    await user.type(screen.getByLabelText(/^Amount sold/), '7,900.00')
    await user.selectOptions(screen.getByLabelText(/^Buy into/), '12')
    await user.type(screen.getByLabelText(/^Amount bought/), '10,000.00')

    const preview = await screen.findByTestId('fxt-preview')
    const lines = within(preview).getByRole('region', { name: 'Previewed journal lines' })
    expect(lines).toHaveTextContent('10,000.00 USD @ 0.7850')
    expect(lines).toHaveTextContent('£7,850.00')
    expect(lines).toHaveTextContent('£7,900.00')
    expect(lines).toHaveTextContent('7100 Realised FX')
    expect(within(preview).getByTestId('fxt-preview-fx')).toHaveTextContent('Loss of £50.00')
    expect(within(preview).getByTestId('journal-totals')).toHaveTextContent('The journal balances.')
    expect(screen.getByText(/The server works out the real figures/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Prepare FX transaction' }))
    expect(await screen.findByTestId('fx-transaction-number')).toHaveTextContent('FXT-UK-2026-0900')
    expect(body).toEqual({ company_id: 1, trade_date: today, sell_bank_account_id: 11, sell_amount_minor: 790_000, buy_bank_account_id: 12, buy_amount_minor: 1_000_000, reference: null })
  })

  it('says which rate is missing and does not preview', async () => {
    mockApi(accountRoutes({ [usdRate]: ok(page([])) }))
    const user = userEvent.setup()
    renderApp('/treasury/transactions/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Sell from/), '12')
    await user.type(screen.getByLabelText(/^Amount sold/), '100.00')
    await user.selectOptions(screen.getByLabelText(/^Buy into/), '11')
    await user.type(screen.getByLabelText(/^Amount bought/), '78.00')
    expect(await screen.findByText(new RegExp(`no rate for USDGBP on ${today}`))).toBeInTheDocument()
    expect(screen.queryByTestId('fxt-preview')).not.toBeInTheDocument()
  })

  it('needs equal amounts between two accounts in the same currency and sends nothing otherwise', async () => {
    const api = mockApi(accountRoutes())
    const user = userEvent.setup()
    renderApp('/treasury/transactions/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Sell from/), '11')
    await user.type(screen.getByLabelText(/^Amount sold/), '100.00')
    await user.selectOptions(screen.getByLabelText(/^Buy into/), '13')
    await user.type(screen.getByLabelText(/^Amount bought/), '200.00')
    await user.click(screen.getByRole('button', { name: 'Prepare FX transaction' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('needs equal amounts')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('shows the server refusal when the sell account holds too little', async () => {
    mockApi(
      accountRoutes({
        [usdRate]: rateReply('0.7850'),
        'POST /fx-transactions': fail(422, 'insufficient_funds', 'BA-UK-GBP-09 holds less than the sell amount at the trade date.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/transactions/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Sell from/), '11')
    await user.type(screen.getByLabelText(/^Amount sold/), '7,900.00')
    await user.selectOptions(screen.getByLabelText(/^Buy into/), '12')
    await user.type(screen.getByLabelText(/^Amount bought/), '10,000.00')
    await user.click(screen.getByRole('button', { name: 'Prepare FX transaction' }))
    expect((await screen.findAllByText('BA-UK-GBP-09 holds less than the sell amount at the trade date.')).length).toBeGreaterThan(0)
  })

  it('is restricted without the prepare permission', async () => {
    mockApi(routes(approver))
    renderApp('/treasury/transactions/new?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('treasury.transactions.prepare')
  })
})

describe('FX transaction detail', () => {
  it('shows the journal lines and the realised FX, and the preparer cannot approve', async () => {
    mockApi(routes(treasurer, { 'GET /fx-transactions/8': ok({ ...fxTransaction, allowed_actions: [] }) }))
    renderApp('/treasury/transactions/8?entity=MCUK')
    expect(await screen.findByTestId('fx-transaction-number')).toHaveTextContent('FXT-UK-2026-0900')
    expect(screen.getByTestId('fx-transaction-fx')).toHaveTextContent('Loss of £50.00')
    expect(screen.getByRole('region', { name: 'FX transaction journal lines' })).toHaveTextContent('7100')
    expect(screen.getByTestId('sod-note')).toHaveTextContent('You prepared this transaction')
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('lets an approver approve after a confirmation that names the amounts and the realised FX', async () => {
    let approved = false
    mockApi(
      routes(approver, {
        'GET /fx-transactions/8': () => ok(approved ? { ...fxTransaction, status: 'posted', allowed_actions: [], journal: { id: 91, journal_number: 'FX-UK-2026-01-0002' }, approved_by: felixRef } : fxTransaction),
        'POST /fx-transactions/8/approve': () => {
          approved = true
          return ok({ ...fxTransaction, status: 'posted', journal: { id: 91, journal_number: 'FX-UK-2026-01-0002' } })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/transactions/8?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve FX transaction FXT-UK-2026-0900?' })
    expect(dialog).toHaveTextContent('£7,900.00 sold from BA-UK-GBP-09 for USD 10,000.00 bought into BA-UK-USD-09')
    expect(dialog).toHaveTextContent('a loss of £50.00')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))
    expect((await screen.findAllByText(/approved and posted as FX-UK-2026-01-0002/)).length).toBeGreaterThan(0)
    await waitFor(() => expect(screen.getByRole('link', { name: 'FX-UK-2026-01-0002' })).toBeInTheDocument())
  })
})

// ---- Intercompany --------------------------------------------------------------------------------------------------------------

describe('intercompany', () => {
  const posted = { ...intercompany, id: 4, ic_number: 'IC-2026-0901', status: 'posted' as const, agreement: { receivable_1300_minor: 250_000, payable_2300_minor: 250_000, difference_minor: 0, agrees: true } }
  const broken = { ...posted, id: 5, ic_number: 'IC-2026-0902', agreement: { receivable_1300_minor: 250_000, payable_2300_minor: 240_000, difference_minor: 10_000, agrees: false } }

  it('lists both sides of each transfer and whether 1300 agrees with 2300, in words', async () => {
    mockApi(routes(readOnly, { 'GET /intercompany-transactions?company_id=1&limit=25&offset=0': ok(page([intercompany, posted, broken])) }))
    renderApp('/treasury/intercompany?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Intercompany transfers' })
    expect(within(table).getByRole('link', { name: 'IC-2026-0900' })).toHaveAttribute('href', '/treasury/intercompany/3?entity=MCUK')
    expect(table).toHaveTextContent('Not posted yet, so not compared')
    expect(screen.getByTestId('agreement-IC-2026-0901')).toHaveTextContent('Agrees: 1300 USD 2,500.00 equals 2300 USD 2,500.00')
    expect(screen.getByTestId('agreement-IC-2026-0902')).toHaveTextContent('Does NOT agree')
    expect(screen.getByTestId('agreement-IC-2026-0902')).toHaveTextContent('difference USD 100.00')
    expect(table).toHaveTextContent('Lender (Dr 1300 receivable)')
    expect(table).toHaveTextContent('Borrower (Cr 2300 payable)')
    expect(table).toHaveTextContent('€2,280.00')
  })

  it('prepares a transfer: lender account, borrower entity and its accounts in the same currency', async () => {
    let body: unknown
    mockApi(
      routes(treasurer, {
        'GET /bank-accounts?company_id=1': ok(page([gbpBank, usdBank])),
        'GET /intercompany-transactions/counterparty-accounts?company_id=2': ok({ items: [{ id: 31, code: 'BA-EU-USD-09', name: 'USD account 31', currency_code: 'USD' }, { id: 32, code: 'BA-EU-GBP-09', name: 'GBP account 32', currency_code: 'GBP' }] }),
        'POST /intercompany-transactions': ({ body: sent }) => {
          body = sent
          return { status: 201, body: intercompany }
        },
        'GET /intercompany-transactions/3': ok(intercompany),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/intercompany/new?entity=MCUK')

    await user.selectOptions(await screen.findByLabelText(/^Currency/), 'USD')
    await user.selectOptions(screen.getByLabelText(/^Borrowing entity/), '2')
    const borrower = await screen.findByLabelText(/^Borrower bank account/)
    await waitFor(() => expect(within(borrower).getAllByRole('option')).toHaveLength(2))
    expect(within(borrower).queryByRole('option', { name: /BA-EU-GBP-09/ })).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText(/^Lender bank account/), '12')
    await user.selectOptions(borrower, '31')
    await user.type(screen.getByLabelText(/^Amount/), '2,500.00')
    await user.type(screen.getByLabelText(/^Description/), 'Demo funding')
    await user.click(screen.getByRole('button', { name: 'Prepare transfer' }))

    expect(await screen.findByTestId('ic-number')).toHaveTextContent('IC-2026-0900')
    expect(body).toMatchObject({ from_company_id: 1, to_company_id: 2, currency_code: 'USD', amount_minor: 250_000, from_bank_account_id: 12, to_bank_account_id: 31, description: 'Demo funding' })
  })

  it('refuses an incomplete transfer before sending', async () => {
    const api = mockApi(routes(treasurer, { 'GET /bank-accounts?company_id=1': ok(page([gbpBank, usdBank])) }))
    const user = userEvent.setup()
    renderApp('/treasury/intercompany/new?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Prepare transfer' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Choose the entity that receives the money.')
    expect(summary).toHaveTextContent('Enter an amount.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('shows both journals; an approver approves both after a confirmation naming both entities', async () => {
    let approved = false
    mockApi(
      routes(approver, {
        'GET /intercompany-transactions/3': () => ok(approved ? { ...posted, id: 3, allowed_actions: [] } : intercompany),
        'POST /intercompany-transactions/3/approve': () => {
          approved = true
          return ok(posted)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/intercompany/3?entity=MCUK')
    expect(await screen.findByRole('region', { name: 'MCUK journal lines' })).toHaveTextContent('1300')
    expect(screen.getByRole('region', { name: 'MIEG journal lines' })).toHaveTextContent('2300')
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve intercompany transfer IC-2026-0900?' })
    expect(dialog).toHaveTextContent('USD 2,500.00 from MCUK (BA-UK-USD-09) to MIEG (BA-EU-USD-09)')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post both' }))
    expect((await screen.findAllByText(/approved and posted in both entities/)).length).toBeGreaterThan(0)
    await waitFor(() => expect(screen.getByTestId('agreement-IC-2026-0901')).toHaveTextContent('Agrees'))
  })

  it('tells the preparer they cannot approve', async () => {
    mockApi(routes(treasurer, { 'GET /intercompany-transactions/3': ok({ ...intercompany, allowed_actions: [] }) }))
    renderApp('/treasury/intercompany/3?entity=MCUK')
    expect(await screen.findByTestId('sod-note')).toHaveTextContent('approval rights in both entities')
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('can be opened from the borrower entity too', async () => {
    mockApi(routes(approver, { 'GET /intercompany-transactions/3': ok(intercompany) }))
    renderApp('/treasury/intercompany/3?entity=MIEG')
    expect(await screen.findByTestId('ic-number')).toHaveTextContent('IC-2026-0900')
  })
})
