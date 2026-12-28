import type { CarryingFields } from '../../types/ap'
import { formatDate } from '../../services/format'
import { formatMoney } from '../../services/money'
import { useCompany, useCurrencyFor } from '../documents/documentCommon'
import { DetailList, Field } from '../documents/DocumentUi'

/**
 * A revaluation adjustment (signed, Dr +) in words, never by sign or colour alone. On the document line a debit is a
 * gain and a credit a loss, for an asset and a liability alike (CONVENTIONS section 5: asset gain Dr item, liability
 * gain Dr item).
 */
function adjustmentWords(minor: number, formatted: string): string {
  if (minor === 0) return 'No adjustment'
  return `${minor > 0 ? 'Gain' : 'Loss'} of ${formatted.replace(/^-/, '')} (${minor > 0 ? 'Dr' : 'Cr'})`
}

/** Carrying amount, carrying rate and the last posted revaluation of an open foreign-currency document (Day 5 AC4). */
export function CarryingSection({ carrying, heading }: { carrying: CarryingFields; heading: string }) {
  const functional = useCompany().functional_currency.code
  const currency = useCurrencyFor()(functional)
  const last = carrying.last_revaluation
  const words = (minor: number) => adjustmentWords(minor, formatMoney(Math.abs(minor), currency))
  return (
    <section aria-labelledby="carrying-heading" className="panel p-4 max-md:p-3" data-testid="carrying-section">
      <h2 id="carrying-heading">{heading}</h2>
      <DetailList>
        <Field term={`Carrying amount (${functional})`}>
          <span data-testid="carrying-amount">{formatMoney(carrying.carrying_amount_minor, currency)}</span>
        </Field>
        <Field term="Carrying rate (synthetic)">
          <span className="num" data-testid="carrying-rate">{carrying.carrying_rate}</span> {functional} per 1 unit of the document currency
        </Field>
        <Field term="Revaluation adjustments to date">
          <span data-testid="revaluation-adjustment">{words(carrying.revaluation_adjustment_minor)}</span>
        </Field>
        {last ? (
          <>
            <Field term="Last revaluation">
              <span data-testid="last-revaluation">
                <span className="code">{last.revaluation_number}</span>, {formatDate(last.revaluation_date)}
              </span>
            </Field>
            <Field term="Closing rate used (synthetic)">
              <span className="num">{last.closing_rate}</span>
            </Field>
            <Field term="Adjustment in that revaluation">
              <span data-testid="last-revaluation-adjustment">{words(last.adjustment_minor)}</span>
            </Field>
          </>
        ) : (
          <Field term="Last revaluation">
            <span className="meta">Not revalued: the carrying rate is the document rate.</span>
          </Field>
        )}
      </DetailList>
    </section>
  )
}
