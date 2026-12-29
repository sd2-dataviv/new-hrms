import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CalendarClock, Download, FileCheck2, FileDown, Info, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import { plural } from '../services/plural'
import EmptyState from './EmptyState'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { ConfirmDialog } from './hiringCommon'

/* §79: Tax Administration Jamaica returns from the final payroll (pay HR, routers/jamaica.py).
 *   S01 a month (PAYE, NIS, NHT, Education Tax, HEART; due the 14th), S02 a year (due 31 March), P24 per person.
 * The files are uploaded on TAJ e-Services by hand (no public API). */
const COLS = [
  ['gross', 'Gross Pay'], ['statutory_income', 'Statutory Income'], ['nis_employee', 'NIS Employee'], ['nis_employer', 'NIS Employer'],
  ['nht_employee', 'NHT Employee'], ['nht_employer', 'NHT Employer'], ['edtax_employee', 'Ed. Tax Employee'], ['edtax_employer', 'Ed. Tax Employer'],
  ['paye', 'PAYE'], ['heart', 'HEART'], ['pension_employee', 'Pension'],
]
const MISSING = { trn: 'TRN', nis_number: 'NIS number' }
const num = (n) => new Intl.NumberFormat('en', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(n) || 0)
const day = (iso) => (iso ? new Date(`${String(iso).slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
const maskId = (v) => (!v ? '' : String(v).includes('•') ? v : `•••••${String(v).slice(-3)}`)
const okYear = (y) => Number.isInteger(Number(y)) && Number(y) >= 2000 && Number(y) <= 2100

// What the company pays TAJ for the return: each contribution's employee and employer share, PAYE and HEART
function dueTiles(t = {}) {
  const v = (k) => Number(t[k]) || 0
  const rows = [['PAYE', v('paye')], ['NIS', v('nis_employee') + v('nis_employer')], ['NHT', v('nht_employee') + v('nht_employer')],
    ['Education Tax', v('edtax_employee') + v('edtax_employer')], ['HEART', v('heart')]]
  return [...rows, ['Total to Pay', rows.reduce((s, [, x]) => s + x, 0)]]
}

function Tiles({ totals, testid }) {
  return (
    <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2" data-testid={testid}>
      {dueTiles(totals).map(([label, value], i, all) => (
        <div key={label} className={`rounded-lg px-3 py-2 ${i === all.length - 1 ? 'bg-brand-50' : 'bg-slate-50'}`}>
          <dt className="text-xs text-slate-500">{label}</dt>
          <dd className="font-semibold text-slate-900 tabular-nums [overflow-wrap:anywhere]" dir="ltr">{money(value, 'JMD')}</dd>
        </div>
      ))}
    </dl>
  )
}

function Missing({ people, testid }) {
  if (!people?.length) return null
  const shown = people.slice(0, 8)
  const item = (m) => (
    <li key={m.employee_id}>
      <Link to={`/employees/${m.employee_id}`} className="font-medium underline underline-offset-2 hover:no-underline"><bdi>{m.name}</bdi></Link>
      : {(m.missing || []).map((x) => MISSING[x] || x).join(' and ')}
    </li>
  )
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 space-y-1" data-testid={testid}>
      <p className="flex items-start gap-1.5 font-medium"><AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
        <span>{plural(people.length, 'person', 'people')} without a TRN or NIS number. TAJ needs both: add them on the person's page (Statutory &amp; Bank).</span></p>
      <ul className="ps-6 list-disc space-y-0.5 [overflow-wrap:anywhere]">{shown.map(item)}</ul>
      {people.length > shown.length && (
        <details className="ps-6"><summary className="cursor-pointer text-xs font-medium">{people.length - shown.length} more</summary>
          <ul className="list-disc ps-4 pt-1 space-y-0.5">{people.slice(shown.length).map(item)}</ul></details>
      )}
    </div>
  )
}

function ReturnTable({ rows, totals, testid, caption, action }) {
  return (
    <div className="overflow-x-auto scroll-thin rounded-lg border border-slate-200">
      <table className="min-w-full text-sm" data-testid={testid}>
        <caption className="sr-only">{caption}</caption>
        <thead className="table-head">
          <tr>
            <th scope="col" className="sticky start-0 z-[1] bg-slate-50 px-3 py-2 text-start font-medium">Employee</th>
            <th scope="col" className="px-3 py-2 text-start font-medium">TRN</th>
            <th scope="col" className="px-3 py-2 text-start font-medium whitespace-nowrap">NIS No.</th>
            {COLS.map(([k, label]) => <th key={k} scope="col" className="px-3 py-2 text-end font-medium whitespace-nowrap">{label}</th>)}
            {action && <th scope="col" className="px-3 py-2"><span className="sr-only">P24</span></th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r) => (
            <tr key={r.employee_id} data-testid={`${testid}-row-${r.employee_id}`}>
              <th scope="row" className="sticky start-0 bg-white px-3 py-2 text-start font-medium min-w-[9rem] max-w-[12rem] [overflow-wrap:break-word]">
                <Link to={`/employees/${r.employee_id}`} className="text-brand-700 hover:underline"><bdi>{r.name}</bdi></Link>
              </th>
              <td className="px-3 py-2 font-mono whitespace-nowrap" dir="ltr">{maskId(r.trn) || <span className="font-sans text-amber-800">Missing</span>}</td>
              <td className="px-3 py-2 font-mono whitespace-nowrap" dir="ltr">{maskId(r.nis_number) || <span className="font-sans text-amber-800">Missing</span>}</td>
              {COLS.map(([k]) => <td key={k} className="px-3 py-2 text-end tabular-nums whitespace-nowrap" dir="ltr">{num(r[k])}</td>)}
              {action && <td className="px-3 py-2 text-end">{action(r)}</td>}
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t border-slate-200 bg-slate-50 font-semibold text-slate-900" data-testid={`${testid}-totals`}>
            <th scope="row" colSpan={3} className="sticky start-0 bg-slate-50 px-3 py-2 text-start">Total ({plural(rows.length, 'person', 'people')})</th>
            {COLS.map(([k]) => <td key={k} className="px-3 py-2 text-end tabular-nums whitespace-nowrap" dir="ltr">{num(totals?.[k])}</td>)}
            {action && <td />}
          </tr>
        </tfoot>
      </table>
    </div>
  )
}

function FileButtons({ label, path, save, testid, disabled }) {
  const [busy, setBusy] = useState('')
  const get = async (fmt) => { setBusy(fmt); try { await save(`${path}&format=${fmt}`) } finally { setBusy('') } }
  return (
    <div className="flex flex-wrap gap-2">
      {[['xlsx', 'Excel'], ['csv', 'CSV']].map(([fmt, name]) => (
        <button key={fmt} type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" disabled={disabled || !!busy}
          aria-label={`Download ${label} (${name})`} onClick={() => get(fmt)} data-testid={`${testid}-${fmt}`}>
          {busy === fmt ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Download size={14} aria-hidden="true" />} {name}
        </button>
      ))}
    </div>
  )
}

function S01({ ent, ym, save }) {
  const ready = !!ent && okYear(ym.year)
  const q = `entity_id=${ent}&year=${ym.year}&month=${ym.month}`
  const s01 = useQuery({ queryKey: ['jm-s01', ent, ym.year, ym.month], queryFn: () => api.get(`/api/jamaica/s01?${q}`).then((r) => r.data), enabled: ready })
  const d = s01.data
  const month = new Date(ym.year, ym.month - 1, 15).toLocaleDateString('en', { month: 'long', year: 'numeric' })
  const heart = d?.heart_due
  return (
    <section className="card" aria-labelledby="jm-s01-title" data-testid="jm-s01">
      <div className="flex flex-wrap items-start gap-3 p-4 border-b border-slate-100">
        <FileDown size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
        <div className="min-w-[12rem] flex-1">
          <h3 id="jm-s01-title" className="font-semibold text-slate-900">S01 Monthly Return · {month}</h3>
          <p className="text-xs text-slate-500">PAYE, NIS, NHT, Education Tax and HEART from the month's final payslips. Amounts in JMD.</p>
          {d?.due_date && (
            <p className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-slate-700" data-testid="jm-s01-due">
              <CalendarClock size={13} aria-hidden="true" /> Due by {day(d.due_date)}</p>
          )}
        </div>
        <FileButtons label={`S01 for ${month}`} path={`/api/jamaica/s01/file?${q}`} save={save} testid="jm-s01" disabled={!d} />
      </div>
      <div className="p-4 space-y-3">
        {!ready ? <p className="text-sm text-slate-500">Choose a company and a month.</p>
          : s01.isLoading ? <LoadingSpinner />
            : s01.isError ? <LoadError error={s01.error} onRetry={s01.refetch} retrying={s01.isFetching} fallback="Could not load the S01" compact testId="jm-s01-error" />
              : (<>
                {d.drafts > 0 && (
                  <p className="flex items-start gap-1.5 rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-800" data-testid="jm-s01-drafts">
                    <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
                    <span>{plural(d.drafts, 'payslip')} for {month} {d.drafts === 1 ? 'is still a draft and is' : 'are still drafts and are'} not in this return. Finalise them on Payroll → Run Payroll first.</span>
                  </p>
                )}
                <Missing people={d.missing} testid="jm-s01-missing" />
                {d.rows.length === 0 ? (
                  <EmptyState compact icon={FileDown} title="No Final Payslips for This Month" testid="jm-s01-empty"
                    text={`Run and finalise ${month}'s payroll for this company, then the S01 fills in here.`} />
                ) : (<>
                  <Tiles totals={d.totals} testid="jm-s01-tiles" />
                  {heart != null && (
                    <p className="flex items-start gap-1.5 text-xs text-slate-600" data-testid="jm-s01-heart">
                      <Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
                      <span>{heart === false || heart === 0
                        ? "No HEART this month: the company's payroll for the month is at or under the HEART threshold (Organisation → the company's Country Rules)."
                        : `HEART of ${money(typeof heart === 'number' ? heart : d.totals?.heart, 'JMD')} is due with this return.`}</span>
                    </p>
                  )}
                  <ReturnTable rows={d.rows} totals={d.totals} testid="jm-s01-table" caption={`S01 lines for ${month}, in JMD`} />
                </>)}
              </>)}
      </div>
    </section>
  )
}

function Yearly({ ent, name, save }) {
  const qc = useQueryClient()
  const [year, setYear] = useState(() => new Date().getFullYear() - 1)
  const [asking, setAsking] = useState(false)
  const [made, setMade] = useState(null)
  const ready = !!ent && okYear(year)
  const q = `entity_id=${ent}&year=${year}`
  const s02 = useQuery({ queryKey: ['jm-s02', ent, year], queryFn: () => api.get(`/api/jamaica/s02?${q}`).then((r) => r.data), enabled: ready })
  const d = s02.data
  const p24 = useMutation({
    mutationFn: () => api.post(`/api/jamaica/p24?${q}`).then((r) => r.data),
    onSuccess: (r) => {
      setMade({ ...r, year }); setAsking(false)
      qc.invalidateQueries({ queryKey: ['jm-s02', ent, year] })
      toast.success(`${plural(r.made, 'P24')} made${r.skipped?.length ? `, ${r.skipped.length} skipped` : ''}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not make the P24s')),
  })
  const result = made && made.year === year ? made : null
  const p24File = (r) => (
    <button type="button" className="btn-secondary text-xs py-1 min-h-11 sm:min-h-0 whitespace-nowrap" aria-label={`Download the ${year} P24 of ${r.name}`}
      onClick={() => save(`/api/jamaica/p24/${r.employee_id}?year=${year}`)} data-testid={`jm-p24-${r.employee_id}`}>
      <FileCheck2 size={13} aria-hidden="true" /> P24
    </button>
  )
  return (
    <section className="card" aria-labelledby="jm-year-title" data-testid="jm-s02">
      <div className="flex flex-wrap items-start gap-3 p-4 border-b border-slate-100">
        <FileCheck2 size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
        <div className="min-w-[12rem] flex-1">
          <h3 id="jm-year-title" className="font-semibold text-slate-900">S02 Annual Return and P24 Certificates</h3>
          <p className="text-xs text-slate-500">The year's pay and deductions for TAJ, and a P24 for each person (they find it in My Documents).</p>
          {d?.due_date && (
            <p className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-slate-700" data-testid="jm-s02-due">
              <CalendarClock size={13} aria-hidden="true" /> Due by {day(d.due_date)}</p>
          )}
        </div>
        <div className="w-28"><label className="label text-xs" htmlFor="jm-s02-year">Year</label>
          <input id="jm-s02-year" type="number" inputMode="numeric" min="2000" max="2100" className="input py-1.5" value={year}
            onChange={(e) => setYear(e.target.value === '' ? '' : Number(e.target.value))} data-testid="jm-s02-year" /></div>
      </div>
      <div className="p-4 space-y-3">
        {!ready ? <p className="text-sm text-slate-500">Choose a company and a year (2000 to 2100).</p>
          : s02.isLoading ? <LoadingSpinner />
            : s02.isError ? <LoadError error={s02.error} onRetry={s02.refetch} retrying={s02.isFetching} fallback="Could not load the S02" compact testId="jm-s02-error" />
              : (<>
                <Missing people={d.missing} testid="jm-s02-missing" />
                {d.rows.length === 0 ? (
                  <EmptyState compact icon={FileCheck2} title={`No Final Payslips in ${year}`} testid="jm-s02-empty"
                    text="The S02 and the P24s come from the year's final payslips." />
                ) : (<>
                  <Tiles totals={d.totals} testid="jm-s02-tiles" />
                  <div className="flex flex-wrap items-center gap-2">
                    <FileButtons label={`S02 for ${year}`} path={`/api/jamaica/s02/file?${q}`} save={save} testid="jm-s02" />
                    <button type="button" className="btn-primary text-xs min-h-11 sm:min-h-0" onClick={() => setAsking(true)} disabled={p24.isPending} data-testid="jm-p24-make">
                      <FileCheck2 size={14} aria-hidden="true" /> Make P24s
                    </button>
                  </div>
                  <details data-testid="jm-s02-lines">
                    <summary className="cursor-pointer text-sm font-medium text-brand-700 min-h-11 sm:min-h-0 flex items-center">
                      Each Person's Lines and P24 ({plural(d.rows.length, 'person', 'people')})</summary>
                    <div className="pt-2">
                      <ReturnTable rows={d.rows} totals={d.totals} testid="jm-s02-table" caption={`S02 lines for ${year}, in JMD`} action={p24File} />
                    </div>
                  </details>
                </>)}
              </>)}
        {result && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900 space-y-1" role="status" data-testid="jm-p24-result">
            <p className="font-medium">{plural(result.made, 'P24')} made for {result.year} and published to each person's My Documents.</p>
            {result.skipped?.length > 0 && (
              <>
                <p className="text-amber-900">Skipped {plural(result.skipped.length, 'person', 'people')}:</p>
                <ul className="ps-6 list-disc space-y-0.5 text-amber-900 [overflow-wrap:anywhere]" data-testid="jm-p24-skipped">
                  {result.skipped.map((x) => (
                    <li key={x.employee_id}><Link to={`/employees/${x.employee_id}`} className="font-medium underline underline-offset-2 hover:no-underline"><bdi>{x.name}</bdi></Link>: {x.reason}</li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </div>
      {asking && (
        <ConfirmDialog title={`Make P24s for ${year}?`} confirmLabel="Make P24s" busy={p24.isPending} testid="jm-p24-confirm"
          onConfirm={() => p24.mutate()} onClose={() => !p24.isPending && setAsking(false)}>
          <p>A P24 certificate is made for each person {name ? <>at <bdi>{name}</bdi> </> : ''}paid in {year}, from the year's final payslips.</p>
          <p>Each one is published to that person's My Documents; nobody else sees it there.</p>
        </ConfirmDialog>
      )}
    </section>
  )
}

/* The company picker over the S01 (the page's month) and the year's S02 and P24s. */
export default function JamaicaReturns({ entities, ym, setYm, MonthPicker, save }) {
  const [picked, setPicked] = useState(null)
  const ent = entities.some((e) => e.id === picked) ? picked : entities[0]?.id
  const name = entities.find((e) => e.id === ent)?.name
  return (
    <div className="space-y-4" data-testid="jm-returns">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 flex-1 text-sm text-slate-500">Tax Administration Jamaica returns, from the final payroll. Download them and upload them on TAJ e-Services.</p>
        <div className="flex flex-wrap items-center gap-2">
          {entities.length > 1 ? (
            <select className="input w-auto max-w-[16rem]" aria-label="Company" value={ent ?? ''} onChange={(e) => setPicked(Number(e.target.value))} data-testid="jm-company">
              {entities.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </select>
          ) : <span className="text-sm font-medium text-slate-800 [overflow-wrap:anywhere]" data-testid="jm-company-name"><bdi>{name}</bdi></span>}
          <MonthPicker id="jm" value={ym} onChange={setYm} />
        </div>
      </div>
      <S01 ent={ent} ym={ym} save={save} />
      <Yearly key={ent} ent={ent} name={name} save={save} />
    </div>
  )
}
