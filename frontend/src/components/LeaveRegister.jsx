// 43 A: the leave register. Each person's leave this year by type (HR: everyone in scope; a manager: their reports).
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Download, Loader2, Users } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useI18n } from '../i18n'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { Modal } from './salaryCommon'
import { downloadFile } from './taxCommon'

const PAGE = 50
const FLAGS = ['low', 'no_leave', 'lapse', 'encash']
const FLAG_STYLE = {
  low: 'bg-red-50 text-red-700 border-red-100',
  no_leave: 'bg-sky-50 text-sky-700 border-sky-100',
  lapse: 'bg-amber-50 text-amber-800 border-amber-100',
  encash: 'bg-emerald-50 text-emerald-700 border-emerald-100',
}
const clean = (o) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== '' && v != null))
const num = (n) => (Number.isInteger(n) ? n : +Number(n).toFixed(2))

function Flags({ flags, t }) {
  if (!flags?.length) return null
  return (
    <span className="flex flex-wrap gap-1 mt-1">
      {flags.map((f) => (
        <span key={f} className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${FLAG_STYLE[f]}`}
          data-testid={`leave-reg-flag-${f}`}>{t(`lv.reg.flag.${f}`)}</span>
      ))}
    </span>
  )
}

// One type's figures: available of entitled, then used / waiting / LOP and what lapses or can be encashed
function Cell({ c, t, total = false }) {
  if (!c) return <span className="text-xs text-slate-500">{t('lv.reg.no_type')}</span>
  const low = !total && c.entitled > 0 && c.available < 2
  return (
    <div className="min-w-[8rem]">
      <p className="tabular-nums">
        <span className={`text-base font-semibold ${low ? 'text-red-600' : 'text-slate-900'}`}>{num(c.available)}</span>
        <span className="ms-1 text-xs text-slate-500">{t('lv.reg.of', { n: num(c.entitled) })}</span>
      </p>
      <p className="text-xs text-slate-500 tabular-nums">
        {t('lv.reg.used', { n: num(c.used) })}
        {c.pending > 0 && <> · <span className="text-amber-700">{t('lv.reg.waiting', { n: num(c.pending) })}</span></>}
        {c.lop > 0 && <> · <span className="text-red-600">{t('lv.reg.lop', { n: num(c.lop) })}</span></>}
      </p>
      {c.lapse > 0 && <p className="text-xs text-amber-800">{t('lv.reg.lapse', { n: num(c.lapse) })}</p>}
      {c.encash > 0 && <p className="text-xs text-emerald-700">{t('lv.reg.encash', { n: num(c.encash) })}</p>}
    </div>
  )
}

export default function LeaveRegister({ typeLabel, renderPerson }) {
  const { t } = useI18n()
  const thisYear = new Date().getFullYear()
  const [f, setF] = useState({ year: thisYear, entity_id: '', location_id: '', department: '', leave_type: '', flag: '' })
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const id = setTimeout(() => { setQ(search.trim()); setPage(1) }, 300)
    return () => clearTimeout(id)
  }, [search])
  const filters = clean({ ...f, q })
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['leave-register', filters, page],
    queryFn: () => api.get('/api/leaves/register', { params: { ...filters, page, size: PAGE } }).then((r) => r.data),
    placeholderData: (prev) => prev,
  })
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setPage(1) }
  const cols = data?.columns || []
  const rows = data?.rows || []
  const opts = data?.options || {}
  const pages = Math.max(1, Math.ceil((data?.total || 0) / PAGE))
  const name = (c) => (typeLabel ? typeLabel(c.code) : c.label)

  const download = async () => {
    setBusy(true)
    const err = await downloadFile('/api/leaves/register.xlsx', filters, `leave_register_${f.year}.xlsx`, t('lv.reg.download_failed'))
    setBusy(false)
    if (err) toast.error(err)
  }

  const select = (id, label, value, onChange, options, all) => (
    <label className="block min-w-0">
      <span className="block text-xs font-medium text-slate-600 mb-1">{label}</span>
      <select id={id} className="input w-full" value={value} onChange={onChange} data-testid={id}>
        {all && <option value="">{all}</option>}
        {options}
      </select>
    </label>
  )

  return (
    <div className="space-y-4" data-testid="leave-register">
      <p className="text-sm text-slate-500">{t('lv.reg.hint')}</p>

      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 items-end">
        {select('leave-reg-year', t('lv.reg.year'), f.year, set('year'),
          [thisYear, thisYear - 1].map((y) => <option key={y} value={y}>{y}</option>))}
        {opts.entities?.length > 0 && select('leave-reg-entity', t('lv.reg.entity'), f.entity_id, set('entity_id'),
          opts.entities.map((x) => <option key={x.id} value={x.id}>{x.name}</option>), t('lv.reg.all_entities'))}
        {select('leave-reg-site', t('lv.reg.site'), f.location_id, set('location_id'),
          (opts.sites || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>), t('lv.reg.all_sites'))}
        {select('leave-reg-dept', t('lv.reg.department'), f.department, set('department'),
          (opts.departments || []).map((x) => <option key={x} value={x}>{x}</option>), t('lv.reg.all_departments'))}
        {select('leave-reg-type', t('lv.reg.type'), f.leave_type, set('leave_type'),
          (opts.types || []).map((c) => <option key={c.code} value={c.code}>{name(c)}</option>), t('lv.reg.all_types'))}
        <label className="block min-w-0 col-span-2 md:col-span-1">
          <span className="block text-xs font-medium text-slate-600 mb-1">{t('lv.reg.search')}</span>
          <input type="search" className="input w-full" value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder={t('lv.reg.search_hint')} maxLength={100} data-testid="leave-reg-search" />
        </label>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label={t('lv.reg.show')}>
          {['', ...FLAGS].map((k) => {
            const n = k ? data?.flag_counts?.[k] : null
            return (
              <button key={k || 'all'} type="button" aria-pressed={f.flag === k}
                onClick={() => { setF((x) => ({ ...x, flag: k })); setPage(1) }} data-testid={`leave-reg-show-${k || 'all'}`}
                className={`rounded-full border px-3 py-1.5 text-sm min-h-11 sm:min-h-0 ${f.flag === k
                  ? 'border-brand-600 bg-brand-50 text-brand-700 font-medium' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'}`}>
                {k ? t(`lv.reg.flag.${k}`) : t('lv.reg.everyone')}{n != null && !f.flag ? ` (${n})` : ''}
              </button>
            )
          })}
        </div>
        <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={download}
          disabled={busy || !data?.total} data-testid="leave-reg-download">
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />} {t('lv.reg.download')}
        </button>
      </div>

      {isLoading ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback={t('lv.reg.failed')} testId="leave-reg-error" />
      ) : !rows.length ? (
        <>
          <p className="text-sm text-slate-500" aria-live="polite" data-testid="leave-reg-count">{t('lv.reg.count', { n: data?.total ?? 0 })}</p>
          <EmptyState icon={Users} title={t('lv.reg.none')} compact testid="leave-reg-empty" />
        </>
      ) : (
        <>
          <p className="text-sm text-slate-500" aria-live="polite" data-testid="leave-reg-count">{t('lv.reg.count', { n: data.total })}</p>

          {/* computer: a table; phone: one card a person */}
          <div className="hidden md:block card overflow-x-auto">
            <table className="min-w-full text-sm" data-testid="leave-reg-table">
              <thead className="table-head">
                <tr>
                  <th scope="col" className="px-4 py-3 text-start font-medium sticky start-0 bg-slate-50">{t('lv.reg.person')}</th>
                  {cols.map((c) => <th key={c.code} scope="col" className="px-4 py-3 text-start font-medium">{name(c)}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r) => (
                  <tr key={r.employee_id} className="align-top hover:bg-slate-50" data-testid={`leave-reg-row-${r.employee_id}`}>
                    <td className="px-4 py-3 sticky start-0 bg-white max-w-[16rem]">
                      <button type="button" className="font-medium text-brand-700 hover:underline text-start [overflow-wrap:anywhere]"
                        onClick={() => setOpen(r)} data-testid={`leave-reg-open-${r.employee_id}`}>{r.name}</button>
                      <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
                        {[r.employee_code, r.department, r.site].filter(Boolean).join(' · ')}
                      </p>
                      {r.last_leave && <p className="text-xs text-slate-500">{t('lv.reg.last', { d: r.last_leave })}</p>}
                      <Flags flags={r.flags} t={t} />
                    </td>
                    {cols.map((c) => <td key={c.code} className="px-4 py-3"><Cell c={r.types[c.code]} t={t} /></td>)}
                  </tr>
                ))}
              </tbody>
              <tfoot className="border-t-2 border-slate-200 bg-slate-50" data-testid="leave-reg-totals">
                <tr className="align-top">
                  <th scope="row" className="px-4 py-3 text-start font-semibold sticky start-0 bg-slate-50">{t('lv.reg.total')}</th>
                  {cols.map((c) => <td key={c.code} className="px-4 py-3"><Cell c={data.totals[c.code]} t={t} total /></td>)}
                </tr>
              </tfoot>
            </table>
          </div>

          <ul className="md:hidden space-y-3" data-testid="leave-reg-cards">
            {rows.map((r) => (
              <li key={r.employee_id} className="card p-4" data-testid={`leave-reg-card-${r.employee_id}`}>
                <button type="button" className="font-medium text-brand-700 hover:underline text-start [overflow-wrap:anywhere] min-h-11"
                  onClick={() => setOpen(r)}>{r.name}</button>
                <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{[r.employee_code, r.department, r.site].filter(Boolean).join(' · ')}</p>
                <Flags flags={r.flags} t={t} />
                <dl className="mt-3 grid grid-cols-2 gap-3">
                  {cols.filter((c) => r.types[c.code]).map((c) => (
                    <div key={c.code} className="min-w-0">
                      <dt className="text-xs font-medium text-slate-600 [overflow-wrap:anywhere]">{name(c)}</dt>
                      <dd><Cell c={r.types[c.code]} t={t} /></dd>
                    </div>
                  ))}
                </dl>
              </li>
            ))}
          </ul>

          {pages > 1 && (
            <div className="flex items-center justify-end gap-2">
              <button type="button" className="btn-secondary px-2 py-1.5 min-h-11 sm:min-h-0" disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)} aria-label={t('lv.reg.prev')} data-testid="leave-reg-prev">
                <ChevronLeft size={16} className="rtl:rotate-180" />
              </button>
              <span className="text-sm text-slate-600" data-testid="leave-reg-page">{t('lv.reg.page', { p: page, n: pages })}</span>
              <button type="button" className="btn-secondary px-2 py-1.5 min-h-11 sm:min-h-0" disabled={page >= pages}
                onClick={() => setPage((p) => p + 1)} aria-label={t('lv.reg.next')} data-testid="leave-reg-next">
                <ChevronRight size={16} className="rtl:rotate-180" />
              </button>
            </div>
          )}
        </>
      )}

      {open && (
        <Modal title={t('lv.reg.detail', { name: open.name })} titleId="leave-reg-detail-title" wide onClose={() => setOpen(null)}
          testid="leave-reg-detail">
          <div className="space-y-5">{renderPerson(open.employee_id)}</div>
        </Modal>
      )}
    </div>
  )
}
