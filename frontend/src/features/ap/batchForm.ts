import { convertMinor } from '../../services/fxMath'
import type { FxDirection, PaymentBatchInput, PaymentDocument, PaymentProposal, ProposedPayment } from '../../types/ap'
import { fxDirectionOf } from '../documents/documentCommon'

/** A document in the proposal is identified by its kind and id (an invoice and a credit note can share an id). */
export const docKey = (document: Pick<PaymentDocument, 'kind' | 'id'>) => `${document.kind}:${document.id}`

export interface PaymentPreview {
  proposed: ProposedPayment
  invoices: PaymentDocument[]
  creditNotes: PaymentDocument[]
  /** Invoices less credit notes, in the payment currency. */
  amountMinor: number
  /** HALF_UP(amount x payment rate), in the functional currency. */
  functionalPaidMinor: number
  /** Net functional carrying amount of the selected documents. */
  carryingMinor: number
  /** Liability: carrying cleared - functional paid. Positive is a gain (CONVENTIONS section 5). */
  realisedFxMinor: number
  direction: FxDirection
  /** Why this payment cannot be created as selected, or null. */
  problem: string | null
}

/**
 * What the selection would pay, per counterparty. This is a preview on the same formula the server uses (the server
 * recalculates on create): functional paid = HALF_UP(amount x rate); realised FX = carrying cleared - functional paid.
 */
export function previewPayments(proposal: PaymentProposal, selected: ReadonlySet<string>): PaymentPreview[] {
  const previews: PaymentPreview[] = []
  for (const proposed of proposal.payments) {
    const invoices = proposed.invoices.filter((item) => selected.has(docKey(item)))
    const creditNotes = proposed.credit_notes.filter((item) => selected.has(docKey(item)))
    if (invoices.length === 0 && creditNotes.length === 0) continue
    const amountMinor = invoices.reduce((sum, item) => sum + item.amount_minor, 0) - creditNotes.reduce((sum, item) => sum + item.amount_minor, 0)
    const carryingMinor = invoices.reduce((sum, item) => sum + item.carrying_minor, 0) - creditNotes.reduce((sum, item) => sum + item.carrying_minor, 0)
    const functionalPaidMinor = convertMinor(amountMinor, proposed.payment_rate) ?? 0
    const realisedFxMinor = carryingMinor - functionalPaidMinor
    let problem: string | null = null
    if (invoices.length === 0) problem = 'Select at least one invoice: a payment cannot be made of credit notes alone.'
    else if (amountMinor <= 0) problem = 'The selected credit notes are more than the selected invoices, so there is nothing to pay.'
    previews.push({ proposed, invoices, creditNotes, amountMinor, functionalPaidMinor, carryingMinor, realisedFxMinor, direction: fxDirectionOf(realisedFxMinor), problem })
  }
  return previews
}

export interface BatchValidation {
  errors: Record<string, string>
  input: PaymentBatchInput | null
}

export function validateBatch(
  proposal: PaymentProposal,
  selected: ReadonlySet<string>,
  numbers: Record<string, string>,
  batchNumber: string,
  companyId: number,
  /** The bank account in force: its id (omitted from the request when null, so the server default applies) and a problem that blocks the batch. */
  bank: { id: number | null; problem?: string | null } = { id: null },
): BatchValidation {
  const errors: Record<string, string> = {}
  if (bank.problem) errors.bank_account_id = bank.problem
  const previews = previewPayments(proposal, selected)
  if (previews.length === 0) errors.documents = 'Select at least one document to pay.'
  for (const preview of previews) {
    if (preview.problem) errors[`payment.${preview.proposed.counterparty_code}`] = `${preview.proposed.counterparty_code}: ${preview.problem}`
    const number = (numbers[preview.proposed.counterparty_code] ?? '').trim()
    if (number.length > 50) errors[`number.${preview.proposed.counterparty_code}`] = 'The payment number can be at most 50 characters.'
  }
  if (batchNumber.trim().length > 50) errors.number = 'The batch number can be at most 50 characters.'
  if (Object.keys(errors).length > 0) return { errors, input: null }
  return {
    errors,
    input: {
      company_id: companyId,
      payment_date: proposal.payment_date,
      ...(bank.id !== null ? { bank_account_id: bank.id } : {}),
      ...(batchNumber.trim() !== '' ? { number: batchNumber.trim() } : {}),
      payments: previews.map((preview) => {
        const number = (numbers[preview.proposed.counterparty_code] ?? '').trim()
        return {
          counterparty_code: preview.proposed.counterparty_code,
          ...(number !== '' ? { payment_number: number } : {}),
          invoice_ids: preview.invoices.map((item) => item.id),
          credit_note_ids: preview.creditNotes.map((item) => item.id),
        }
      }),
    },
  }
}
