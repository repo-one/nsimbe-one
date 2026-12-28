import { useId, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { isIsoDate } from '../../services/dates'
import { formatDate, plural } from '../../services/format'
import { treasuryApi } from '../../services/treasuryApi'
import type { CurrencyInfo, FxRate, RateType } from '../../types/treasury'
import type { DetailResult } from '../documents/documentCommon'
import { Note, Pager, ResultNotice } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../documents/formState'
import { RowList, type RowColumn } from '../bank/bankUi'
import { EntityGate } from './TreasuryLayout'
import { EXACT_DATE_NOTE, PAGE_SIZE, RATE_SOURCE_LABEL, RATE_TYPE_LABEL } from './treasuryCommon'
import { parseRate } from './treasuryMath'
import { SyntheticNote } from './treasuryUi'

const RATE_TYPES: RateType[] = ['daily', 'closing']

function CurrenciesTable({ currencies }: { currencies: CurrencyInfo[] }) {
  const columns: RowColumn<CurrencyInfo>[] = [
    { key: 'code', header: 'Currency', rowHeader: true, cell: (row) => <span className="code">{row.code}</span> },
    { key: 'name', header: 'Name', cell: (row) => row.name },
    { key: 'precision', header: 'Decimal places', align: 'right', cell: (row) => row.minor_units },
    {
      key: 'functional',
      header: 'Functional currency of',
      cell: (row) => (row.functional_for && row.functional_for.length > 0 ? row.functional_for.map((entity) => entity.code).join(', ') : <span className="meta">No entity</span>),
    },
  ]
  return <RowList label="Currency list" rows={currencies} columns={columns} rowKey={(row) => row.code} />
}

interface AddRateProps {
  currencies: CurrencyInfo[]
  onAdded: (message: string) => void
}

function AddRateForm({ currencies, onAdded }: AddRateProps) {
  const base = useId()
  const submission = useSubmission()
  const [from, setFrom] = useState(currencies.find((currency) => currency.code === 'EUR')?.code ?? currencies[0]?.code ?? '')
  const [to, setTo] = useState(currencies.find((currency) => currency.code === 'GBP')?.code ?? currencies[1]?.code ?? '')
  const [date, setDate] = useState('')
  const [type, setType] = useState<RateType>('daily')
  const [rate, setRate] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const ids = { from: `${base}-from`, to: `${base}-to`, date: `${base}-date`, type: `${base}-type`, rate: `${base}-rate` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: FieldErrors = {}
    if (from === '') found.from = 'Choose the currency you convert from.'
    if (to === '') found.to = 'Choose the currency you convert to.'
    else if (to === from) found.to = 'Choose a different currency from the first.'
    if (!isIsoDate(date)) found.date = 'Enter the date the rate is for.'
    const parsed = parseRate(rate)
    if (!parsed.ok) found.rate = parsed.error
    setErrors(found)
    if (Object.keys(found).length > 0 || !parsed.ok) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        await treasuryApi.createRate({ from_currency: from, to_currency: to, rate_date: date, rate_type: type, rate: parsed.value })
        setRate('')
        setErrors({})
        onAdded(`Rate ${from} to ${to} for ${formatDate(date)} added: ${parsed.value}.`)
      },
      { codeToField: { rate_exists: 'date' } },
    )
  }

  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const items = summaryItems(
    [
      { key: 'from', label: 'From currency', id: ids.from },
      { key: 'to', label: 'To currency', id: ids.to },
      { key: 'date', label: 'Rate date', id: ids.date },
      { key: 'rate', label: 'Rate', id: ids.rate },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  const select = (id: string, value: string, set: (code: string) => void, props: object) => (
    <select {...props} id={id} className="field" value={value} onChange={(event) => set(event.target.value)}>
      {currencies.map((currency) => (
        <option key={currency.code} value={currency.code}>
          {currency.code}
        </option>
      ))}
    </select>
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4" aria-labelledby={`${base}-heading`}>
      <h2 id={`${base}-heading`}>Add a rate</h2>
      <p className="meta">A rate is entered once and can never be edited or deleted. A pair and date can only have one rate. It is stored with 4 decimal places and labelled Entered.</p>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <FormField id={ids.from} label="From currency" required error={submission.tried ? shown.from : undefined}>
          {(props) => select(ids.from, from, setFrom, props)}
        </FormField>
        <FormField id={ids.to} label="To currency" required error={submission.tried ? shown.to : undefined}>
          {(props) => select(ids.to, to, setTo, props)}
        </FormField>
        <FormField id={ids.date} label="Rate date" required error={submission.tried ? shown.date : undefined}>
          {(props) => <input {...props} type="date" className="field" value={date} onChange={(event) => setDate(event.target.value)} />}
        </FormField>
        <FormField id={ids.type} label="Rate type" required>
          {(props) => (
            <select {...props} className="field" value={type} onChange={(event) => setType(event.target.value as RateType)}>
              {RATE_TYPES.map((value) => (
                <option key={value} value={value}>
                  {RATE_TYPE_LABEL[value]}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={ids.rate} label="Rate" required hint={`${to} per 1 ${from}, for example 0.8650.`} error={submission.tried ? shown.rate : undefined}>
          {(props) => <input {...props} className="field" inputMode="decimal" maxLength={14} value={rate} onChange={(event) => setRate(event.target.value)} />}
        </FormField>
      </div>
      <FormActions busy={submission.busy} saveLabel="Add rate" />
    </form>
  )
}

function RatesTable({ rates }: { rates: FxRate[] }) {
  const columns: RowColumn<FxRate>[] = [
    { key: 'pair', header: 'Pair', rowHeader: true, cell: (row) => <span className="code">{`${row.from_currency} to ${row.to_currency}`}</span> },
    { key: 'date', header: 'Date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.rate_date)}</span> },
    { key: 'rate', header: 'Rate', align: 'right', cell: (row) => <span className="num">{row.rate}</span> },
    { key: 'type', header: 'Type', cell: (row) => RATE_TYPE_LABEL[row.rate_type] ?? row.rate_type },
    {
      key: 'source',
      header: 'Source',
      cell: (row) => (
        <>
          {RATE_SOURCE_LABEL[row.source] ?? row.source}
          {row.created_by ? <span className="meta"> by {row.created_by.full_name}</span> : null}
        </>
      ),
    },
  ]
  return <RowList label="Exchange rate list" rows={rates} columns={columns} rowKey={(row) => row.id} />
}

function RatesSection({ currencies }: { currencies: CurrencyInfo[] }) {
  const can = useCan()
  const ids = { from: useId(), to: useId(), dateFrom: useId(), dateTo: useId(), type: useId(), source: useId() }
  const [params, setParams] = useSearchParams()
  const [result, setResult] = useState<DetailResult>(null)
  const filter = {
    from: params.get('from') ?? '',
    to: params.get('to') ?? '',
    dateFrom: params.get('date_from') ?? '',
    dateTo: params.get('date_to') ?? '',
    rateType: params.get('rate_type') ?? '',
    source: params.get('source') ?? '',
  }
  const offset = Math.max(0, Number(params.get('offset') ?? '0') || 0)
  const validFrom = isIsoDate(filter.dateFrom) ? filter.dateFrom : ''
  const validTo = isIsoDate(filter.dateTo) ? filter.dateTo : ''
  const resource = useResource(`rates:${JSON.stringify(filter)}:${validFrom}:${validTo}:${offset}`, (signal) =>
    treasuryApi.rates({ from: filter.from, to: filter.to, dateFrom: validFrom, dateTo: validTo, rateType: filter.rateType, source: filter.source, limit: PAGE_SIZE, offset }, signal),
  )
  const update = (changes: Record<string, string | null>) =>
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      for (const [key, value] of Object.entries(changes)) {
        if (value === null || value === '') next.delete(key)
        else next.set(key, value)
      }
      return next
    })
  const filterChange = (key: string) => (event: { target: { value: string } }) => update({ [key]: event.target.value, offset: null })
  const currencyOptions = (
    <>
      <option value="">Any</option>
      {currencies.map((currency) => (
        <option key={currency.code} value={currency.code}>
          {currency.code}
        </option>
      ))}
    </>
  )
  const summary = resource.data ? (resource.data.total === 0 ? 'No exchange rates found.' : `${plural(resource.data.total, 'exchange rate')}.`) : null
  useAnnouncement(summary)
  return (
    <section aria-labelledby="rates-heading" className="space-y-3">
      <h2 id="rates-heading">Exchange rates</h2>
      <Note tone="info">{EXACT_DATE_NOTE}</Note>
      <ResultNotice result={result} />
      {can('fx.rates.manage') ? (
        <AddRateForm
          currencies={currencies}
          onAdded={(message) => {
            setResult({ tone: 'ok', message, focus: true })
            resource.retry()
          }}
        />
      ) : null}
      <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6" aria-label="Rate filters" onSubmit={(event) => event.preventDefault()}>
        <div>
          <label htmlFor={ids.from} className="label">
            From currency
          </label>
          <select id={ids.from} className="field" value={filter.from} onChange={filterChange('from')}>
            {currencyOptions}
          </select>
        </div>
        <div>
          <label htmlFor={ids.to} className="label">
            To currency
          </label>
          <select id={ids.to} className="field" value={filter.to} onChange={filterChange('to')}>
            {currencyOptions}
          </select>
        </div>
        <div>
          <label htmlFor={ids.dateFrom} className="label">
            Date from
          </label>
          <input id={ids.dateFrom} type="date" className="field" value={filter.dateFrom} onChange={filterChange('date_from')} />
        </div>
        <div>
          <label htmlFor={ids.dateTo} className="label">
            Date to
          </label>
          <input id={ids.dateTo} type="date" className="field" value={filter.dateTo} onChange={filterChange('date_to')} />
        </div>
        <div>
          <label htmlFor={ids.type} className="label">
            Rate type
          </label>
          <select id={ids.type} className="field" value={filter.rateType} onChange={filterChange('rate_type')}>
            <option value="">Any</option>
            {RATE_TYPES.map((value) => (
              <option key={value} value={value}>
                {RATE_TYPE_LABEL[value]}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor={ids.source} className="label">
            Source
          </label>
          <select id={ids.source} className="field" value={filter.source} onChange={filterChange('source')}>
            <option value="">Any</option>
            {Object.entries(RATE_SOURCE_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </form>
      <ResourceView resource={resource} what="exchange rates">
        {(page) =>
          page.total === 0 ? (
            <EmptyState title="No exchange rates match">Change the filters to see more. A pair with no rate on a date cannot be converted on that date.</EmptyState>
          ) : (
            <div className="space-y-3">
              <RatesTable rates={page.items} />
              <Pager total={page.total} offset={offset} limit={PAGE_SIZE} shown={page.items.length} what="exchange rates" onPage={(next) => update({ offset: next === 0 ? null : String(next) })} />
            </div>
          )
        }
      </ResourceView>
    </section>
  )
}

function RatesBody() {
  const currencies = useResource('treasury-currencies', (signal) => treasuryApi.currencies(signal))
  return (
    <ResourceView resource={currencies} what="currencies">
      {(list) => (
        <div className="space-y-6">
          <section aria-labelledby="currencies-heading" className="space-y-2">
            <h2 id="currencies-heading">Currencies</h2>
            <CurrenciesTable currencies={list} />
          </section>
          <RatesSection currencies={list} />
        </div>
      )}
    </ResourceView>
  )
}

export function RatesPage() {
  return (
    <EntityGate title="Currencies and rates" entryPath="/treasury/rates">
      <PageHeader title="Currencies and rates">The currencies in use, how many decimal places each has, and the exchange rates behind every conversion.</PageHeader>
      <SyntheticNote />
      <div className="mt-4">
        <RequirePermission permission={['fx.rates.read', 'fx.read']} what="currencies and rates">
          <RatesBody />
        </RequirePermission>
      </div>
    </EntityGate>
  )
}
