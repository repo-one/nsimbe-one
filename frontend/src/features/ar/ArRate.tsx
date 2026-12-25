import type { ReactNode } from 'react'
import { useResource } from '../../hooks/useResource'
import { apApi } from '../../services/apApi'
import { isIsoDate } from '../../services/dates'
import { formatDate } from '../../services/format'
import { formatMoney } from '../../services/money'
import { useCurrencyFor } from '../documents/documentCommon'
import { ReadOnlyField } from '../documents/FormKit'
import { functionalEquivalent } from './invoiceForm'

/**
 * The synthetic rate for the document date (read only) and the functional equivalent of `amounts`, for a foreign-currency
 * customer. Rates are the synthetic table's; the server applies its own on save and its figures are final.
 */
export function ArRateField({
  currency,
  functional,
  date,
  amounts,
  noun,
  equivalentLabel,
}: {
  currency: string
  functional: string
  date: string
  /** Amounts converted one by one (invoice lines) or the single receipt amount; empty = nothing to convert yet. */
  amounts: number[]
  /** "invoice" or "receipt". */
  noun: string
  equivalentLabel: string
}) {
  const needed = currency !== '' && currency !== functional && isIsoDate(date)
  const rate = useResource(`ar-rate:${currency}:${functional}:${needed ? date : 'none'}`, (signal) =>
    needed ? apApi.exchangeRate(currency, functional, date, signal) : Promise.resolve(null),
  )
  const found = rate.status === 'success' ? (rate.data?.items[0] ?? null) : null
  const functionalCurrency = useCurrencyFor()(functional)
  const converted = found && amounts.length > 0 ? functionalEquivalent(amounts, found.rate) : null

  let body: ReactNode
  if (currency === '') body = <span className="meta">Choose a customer first.</span>
  else if (currency === functional) body = <span className="num">1.0000 (same currency, no conversion)</span>
  else if (!isIsoDate(date)) body = <span className="meta">Enter the {noun} date to see the rate.</span>
  else if (rate.status === 'loading') body = <span className="meta">Looking up the rate...</span>
  else if (rate.status === 'error' || rate.status === 'restricted') {
    body = (
      <span role="alert" className="text-danger-700">
        {rate.status === 'restricted'
          ? 'You cannot see exchange rates, so the rate for this date is not shown. The server still applies it when you save.'
          : rate.message}
      </span>
    )
  } else if (!found) {
    body = (
      <span role="alert" className="text-danger-700" data-testid="rate-not-found">
        No exchange rate for {currency} to {functional} on {date}. The {noun} cannot be saved on this date.
      </span>
    )
  } else {
    body = (
      <span data-testid="synthetic-rate">
        <span className="num">{found.rate}</span> {functional} per 1 {currency} on {formatDate(found.rate_date)}
      </span>
    )
  }
  return (
    <>
      <ReadOnlyField label="Synthetic rate" hint={`The rate for the ${noun} date, from the synthetic rate table. You cannot change it.`}>
        {body}
      </ReadOnlyField>
      {found && amounts.length > 0 ? (
        <ReadOnlyField label={`${equivalentLabel} (${functional})`} hint="A preview. The saved document carries the server's figure.">
          <span data-testid="functional-equivalent">{converted !== null ? formatMoney(converted, functionalCurrency) : '-'}</span>
        </ReadOnlyField>
      ) : null}
    </>
  )
}
